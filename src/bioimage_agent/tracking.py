"""Optional MLflow experiment tracking (the ``Tracker`` port).

Enabled only when ``BIA_MLFLOW_URI`` is set; MLflow itself is the optional
``tracking`` extra (``uv sync --extra tracking``) because it adds about fifty
packages (Flask, SQLAlchemy, pyarrow, scikit-learn, …) that the analysis does not
need. Every finished run becomes one MLflow run in the experiment
``bioimage-agent`` with the run's parameters, engine identity, object count and
stage timings as params and metrics, and ``overlay.png`` and ``manifest.json``
as artifacts; the tag ``bia.run_id`` links it back. An evaluation adds its
per-image F1/AP and the error overlay to each evaluated run's MLflow run and logs
one aggregate MLflow run with the report JSON and CSV.

Offline stores: MLflow 3.18 refuses the legacy ``file:`` store unless
``MLFLOW_ALLOW_FILE_STORE=true``; ``sqlite:///<path>/mlflow.db`` is the offline
default we document. For a SQLite store the experiment's artifacts go to the
``mlartifacts`` folder next to the database file.

Logging runs on one background thread so the compute worker never waits for
MLflow (its first connection creates the database tables and takes seconds);
``close`` flushes the queue. Failures are logged and never fail a run. A
process killed before its queue drained (a stdio MCP server whose client exits)
loses nothing for good: ``bia serve`` reconciles at start (``sync``) and logs
every stored run the experiment does not have yet; ``log_run`` is idempotent.
Reconciliation logs ``SYNC_BATCH`` runs per worker job and requeues the rest, so a
large backlog never holds up a status read or an evaluation for long.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit
from urllib.request import url2pathname

from .domain.types import (
    MLFLOW_EXPERIMENT,
    EvalReport,
    RunManifest,
    TrackingRecord,
    TrackingRun,
    TrackingStatus,
)
from .settings import Settings

__all__ = ["DisabledTracker", "MlflowTracker", "create_tracker"]

logger = logging.getLogger(__name__)

RUN_TAG: Final = "bia.run_id"
KIND_TAG: Final = "bia.kind"
EVAL_TAG: Final = "bia.eval_id"
FLUSH_TIMEOUT_S: Final = 120.0
SYNC_LIMIT: Final = 5000  # runs compared per reconciliation
SYNC_BATCH: Final = 10  # runs logged per worker job: status reads and evaluations queue between batches
_KEY_METRICS: Final = ("f1_iou50", "ap_iou50", "object_count", "duration_s")
_KEY_SUFFIXES: Final = (".f1_iou50", ".ap_iou50")  # per-engine metrics of an evaluation run


class DisabledTracker:
    """``BIA_MLFLOW_URI`` is unset: nothing is logged."""

    def __init__(self, reason: str = "Set BIA_MLFLOW_URI (for example sqlite:///C:/bia/mlflow.db) to log to MLflow."):
        self._reason = reason

    def status(self, limit: int) -> TrackingStatus:
        return TrackingStatus(enabled=False, available=False, reason=self._reason)

    def log_run(self, manifest: RunManifest, run_dir: Path) -> None:
        return None

    def log_evaluation(self, report: EvalReport, eval_dir: Path) -> TrackingRecord:
        return TrackingRecord(logged=False, error=self._reason)

    def sync(self, load: Callable[[], list[tuple[RunManifest, Path]]]) -> None:
        return None

    def close(self) -> None:
        return None


class MlflowTracker:
    """Logs to the MLflow tracking store at ``uri`` through ``MlflowClient`` on one worker thread."""

    def __init__(self, uri: str, *, ui_url: str | None = None, experiment: str = MLFLOW_EXPERIMENT) -> None:
        self.uri = uri
        self.ui_url = ui_url
        self.experiment = experiment
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="bia-mlflow")
        self._client: Any = None
        self._experiment_id: str | None = None
        self._error: str | None = None
        self._lock = threading.Lock()
        self._closed = False

    # -- Tracker port ---------------------------------------------------------------

    def status(self, limit: int) -> TrackingStatus:
        future = self._submit(self._recent, limit)
        try:
            runs = future.result(timeout=FLUSH_TIMEOUT_S) if future is not None else []
        except Exception as exc:
            if future is not None:
                future.cancel()  # a read nobody waits for any more is not run later
            return self._status(available=False, reason=_describe(exc))
        return self._status(available=self._experiment_id is not None, reason=self._error, runs=runs)

    def log_run(self, manifest: RunManifest, run_dir: Path) -> None:
        self._submit(self._log_run, manifest, run_dir)

    def sync(self, load: Callable[[], list[tuple[RunManifest, Path]]]) -> None:
        self._submit(self._sync, load)

    def log_evaluation(self, report: EvalReport, eval_dir: Path) -> TrackingRecord:
        future = self._submit(self._log_evaluation, report, eval_dir)
        if future is None:
            return TrackingRecord(logged=False, uri=self.uri, experiment=self.experiment, error="tracker closed")
        try:
            run_id = future.result(timeout=FLUSH_TIMEOUT_S)
        except TimeoutError:
            if future.cancel():
                error = f"MLflow did not take the evaluation within {FLUSH_TIMEOUT_S:.0f} s; it was not logged."
            else:
                error = f"MLflow logging was still running after {FLUSH_TIMEOUT_S:.0f} s; it may complete later."
            logger.warning("MLflow logging of %s: %s", report.eval_id, error)
            return TrackingRecord(logged=False, uri=self.uri, experiment=self.experiment, error=error)
        except Exception as exc:
            logger.warning("MLflow logging of %s failed", report.eval_id, exc_info=True)
            return TrackingRecord(logged=False, uri=self.uri, experiment=self.experiment, error=_describe(exc))
        return TrackingRecord(logged=True, uri=self.uri, experiment=self.experiment, mlflow_run_id=run_id)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._executor.shutdown(wait=True)

    # -- worker-thread operations ---------------------------------------------------

    def _submit(self, fn: Any, *args: Any) -> Future[Any] | None:
        with self._lock:
            if self._closed:
                return None
            return self._executor.submit(fn, *args)

    def _connect(self) -> tuple[Any, str]:
        if self._client is not None and self._experiment_id is not None:
            return self._client, self._experiment_id
        try:
            from mlflow.tracking import MlflowClient
        except ImportError as exc:
            self._error = (
                "MLflow is not installed: uv sync --extra tracking (or pip install 'bioimage-agent[tracking]')."
            )
            raise RuntimeError(self._error) from exc
        try:
            client = MlflowClient(tracking_uri=self.uri)
            existing = client.get_experiment_by_name(self.experiment)
            if existing is not None:
                experiment_id = existing.experiment_id
            else:
                experiment_id = client.create_experiment(self.experiment, artifact_location=_artifact_root(self.uri))
        except Exception as exc:
            self._error = _describe(exc)
            raise
        self._client, self._experiment_id, self._error = client, experiment_id, None
        logger.info("MLflow tracking at %s, experiment %s (%s)", self.uri, self.experiment, experiment_id)
        return client, experiment_id

    def _logged_run_ids(self, client: Any, experiment_id: str) -> set[str]:
        found = client.search_runs([experiment_id], filter_string=f"tags.`{KIND_TAG}` = 'run'", max_results=SYNC_LIMIT)
        return {run.data.tags[RUN_TAG] for run in found if RUN_TAG in run.data.tags}

    def _sync(self, load: Callable[[], list[tuple[RunManifest, Path]]]) -> None:
        try:
            client, experiment_id = self._connect()
            logged = self._logged_run_ids(client, experiment_id)
            missing = [(m, d) for m, d in load() if m.run_id not in logged]
        except Exception:
            logger.warning("MLflow reconciliation failed", exc_info=True)
            return
        self._sync_batch(missing, 0)

    def _sync_batch(self, missing: list[tuple[RunManifest, Path]], done: int) -> None:
        for manifest, run_dir in missing[:SYNC_BATCH]:
            self._log_run(manifest, run_dir)
        done += len(missing[:SYNC_BATCH])
        rest = missing[SYNC_BATCH:]
        if rest and self._submit(self._sync_batch, rest, done) is not None:
            return  # requeued behind the jobs submitted meanwhile
        for manifest, run_dir in rest:  # closing: flush the remainder on this thread
            self._log_run(manifest, run_dir)
        if done + len(rest):
            logger.info("MLflow reconciliation logged %d stored runs", done + len(rest))

    def _log_run(self, manifest: RunManifest, run_dir: Path) -> None:
        try:
            client, experiment_id = self._connect()
            existing = client.search_runs(
                [experiment_id], filter_string=f"tags.`{RUN_TAG}` = '{manifest.run_id}'", max_results=1
            )
            if existing:
                return  # idempotent: a run is logged once (reconciliation may meet a run logged meanwhile)
            engine = manifest.engine
            tags = {
                RUN_TAG: manifest.run_id,
                KIND_TAG: "run",
                "bia.engine": manifest.params.engine,
                "bia.status": manifest.status,
                "bia.ref": manifest.input.ref,
            }
            if manifest.parent_run:
                tags["bia.parent_run"] = manifest.parent_run
            run = client.create_run(
                experiment_id,
                run_name=manifest.run_id,
                start_time=_millis(manifest.created_at),
                tags=tags,
            )
            mlflow_id = run.info.run_id
            params = {f"params.{k}": v for k, v in manifest.params.model_dump(mode="json").items()}
            params |= {
                "input.ref": manifest.input.ref,
                "input.plane": f"t={manifest.input.plane.t} c={manifest.input.plane.c} "
                f"z={manifest.input.z_resolved} level={manifest.input.plane.level}",
                "input.array_sha256": manifest.input.array_sha256,
            }
            if engine is not None:
                params |= {
                    "engine.version": engine.version,
                    "engine.model_id": engine.model_id,
                    "engine.device": engine.device,
                }
                if engine.model is not None:
                    params |= {"engine.model.rdf_id": engine.model.rdf_id, "engine.model.version": engine.model.version}
            if manifest.parent_run:
                params["parent_run"] = manifest.parent_run
            _log_batch(client, mlflow_id, params, _run_metrics(manifest))
            for name in ("overlay.png", "manifest.json"):
                path = run_dir / name
                if path.is_file():
                    client.log_artifact(mlflow_id, str(path))
            client.set_terminated(
                mlflow_id, "FINISHED" if manifest.status == "succeeded" else "FAILED", _millis(manifest.finished_at)
            )
        except Exception:
            logger.warning("MLflow logging of run %s failed", manifest.run_id, exc_info=True)

    def _log_evaluation(self, report: EvalReport, eval_dir: Path) -> str:
        client, experiment_id = self._connect()
        for item in report.images:
            found = client.search_runs(
                [experiment_id], filter_string=f"tags.`{RUN_TAG}` = '{item.run_id}'", max_results=1
            )
            if not found:
                continue
            mlflow_id = found[0].info.run_id
            metrics = {
                "f1_iou50": item.f1_at_50,
                "ap_iou50": item.ap_at_50,
                "mean_matched_iou": item.mean_matched_iou,
                "eval_tp": item.tp,
                "eval_fp": item.fp,
                "eval_fn": item.fn,
            }
            _log_batch(client, mlflow_id, {}, metrics)
            client.set_tag(mlflow_id, EVAL_TAG, report.eval_id)
            overlay = eval_dir / item.overlay
            if overlay.is_file():
                client.log_artifact(mlflow_id, str(overlay), artifact_path="evaluation")
        run = client.create_run(
            experiment_id,
            run_name=report.eval_id,
            start_time=_millis(report.created_at),
            tags={KIND_TAG: "evaluation", EVAL_TAG: report.eval_id, "bia.ground_truth": report.ground_truth},
        )
        mlflow_id = run.info.run_id
        metrics: dict[str, float | None] = {}
        for engine in report.engines:
            for point in engine.thresholds:
                metrics[f"{engine.engine}.f1_iou{round(point.iou * 100)}"] = point.f1
                metrics[f"{engine.engine}.ap_iou{round(point.iou * 100)}"] = point.ap
            metrics[f"{engine.engine}.mean_matched_iou"] = engine.mean_matched_iou
        params = {
            "ground_truth": report.ground_truth,
            "images": str(len({i.image for i in report.images})),
            "matching": report.matching[:500],
            "gate.rule": report.gate.rule[:500],
            "gate.passed": str(report.gate.passed),
        }
        _log_batch(client, mlflow_id, params, metrics)
        for artifact in report.artifacts:
            if artifact.name.endswith(".csv"):
                client.log_artifact(mlflow_id, str(eval_dir / artifact.name))
        client.log_dict(mlflow_id, report.model_dump(mode="json", by_alias=True), "report.json")
        client.set_terminated(mlflow_id, "FINISHED")
        return str(mlflow_id)

    def _recent(self, limit: int) -> list[TrackingRun]:
        client, experiment_id = self._connect()
        found = client.search_runs([experiment_id], max_results=limit, order_by=["attributes.start_time DESC"])
        runs: list[TrackingRun] = []
        for run in found:
            tags = run.data.tags
            runs.append(
                TrackingRun(
                    mlflow_run_id=run.info.run_id,
                    name=run.info.run_name,
                    kind="evaluation" if tags.get(KIND_TAG) == "evaluation" else "run",
                    run_id=tags.get(RUN_TAG),
                    engine=tags.get("bia.engine"),
                    start_time=datetime.fromtimestamp(run.info.start_time / 1000, UTC) if run.info.start_time else None,
                    params={k: str(v) for k, v in run.data.params.items() if k.startswith("params.")},
                    metrics={
                        k: float(v)
                        for k, v in run.data.metrics.items()
                        if k in _KEY_METRICS or k.endswith(_KEY_SUFFIXES)
                    },
                )
            )
        return runs

    def _status(self, *, available: bool, reason: str | None, runs: list[TrackingRun] | None = None) -> TrackingStatus:
        ui_url = self.ui_url
        if ui_url and self._experiment_id:
            # The classic runs table: MLflow 3 opens an experiment in its GenAI view otherwise.
            ui_url = f"{ui_url.rstrip('/')}/#/experiments/{self._experiment_id}/runs?workflowType=machine_learning"
        return TrackingStatus(
            enabled=True,
            available=available,
            uri=self.uri,
            experiment=self.experiment,
            experiment_id=self._experiment_id,
            ui_url=ui_url,
            reason=reason,
            runs=runs or [],
        )


def create_tracker(settings: Settings) -> DisabledTracker | MlflowTracker:
    """The tracker the composition root binds: MLflow when ``BIA_MLFLOW_URI`` is set."""
    if not settings.mlflow_uri:
        return DisabledTracker()
    ui_url = settings.mlflow_ui_url
    if ui_url is None and settings.mlflow_uri.startswith(("http://", "https://")):
        ui_url = settings.mlflow_uri  # a tracking server serves its own UI
    return MlflowTracker(settings.mlflow_uri, ui_url=ui_url)


# --------------------------------------------------------------------------- helpers


def _artifact_root(uri: str) -> str | None:
    """``mlartifacts`` beside a SQLite database; other stores choose their own location."""
    parts = urlsplit(uri)
    if parts.scheme != "sqlite" or not parts.path or parts.path == "/:memory:":
        return None
    raw = parts.path[1:] if parts.path.startswith("/") else parts.path
    database = Path(url2pathname(raw)) if "\\" not in raw else Path(raw)
    root = database.resolve().parent / "mlartifacts"
    root.mkdir(parents=True, exist_ok=True)
    return root.as_uri()


def _run_metrics(manifest: RunManifest) -> dict[str, float | None]:
    metrics: dict[str, float | None] = {
        "object_count": manifest.object_count,
        "duration_s": max(0.0, (manifest.finished_at - manifest.created_at).total_seconds()),
    }
    for timing in manifest.timings:
        metrics[f"stage.{timing.stage}_s"] = timing.seconds
    return metrics


def _log_batch(client: Any, run_id: str, params: dict[str, Any], metrics: dict[str, float | int | None]) -> None:
    from mlflow.entities import Metric, Param

    now = _millis(datetime.now(UTC))
    client.log_batch(
        run_id,
        metrics=[Metric(k, float(v), now, 0) for k, v in metrics.items() if v is not None],
        params=[Param(k, "" if v is None else str(v)[:6000]) for k, v in params.items()],
    )


def _millis(moment: datetime) -> int:
    return int(moment.timestamp() * 1000)


def _describe(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {text}"[:400]

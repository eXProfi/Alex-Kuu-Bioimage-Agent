"""Training jobs (task_0015): one Cellpose fine-tuning worker process at a time per run store.

The App prepares a job directory under ``<runs_dir>/.models/training/<training_id>/``
(``spec.json`` and the exported ``.npy`` images and labels); :class:`TrainingManager`
starts :mod:`bioimage_agent.training_worker` there as a separate process with the
configured interpreter (``BIA_TRAINING_PYTHON``, default the server's own), reads
its ``BIA-EVENT`` lines from standard output, keeps the live :class:`TrainingJob`
(persisted to ``job.json``), publishes ``training.updated`` and
``training.finished`` events and passes the finished job to the App, which scores
the validation predictions and registers the candidate.

Pause and stop are requests written to ``control.json``; the worker honours them
at the next batch boundary (stop keeps a checkpoint and yields a ``stopped``
candidate). Communication uses files and pipes only, so a worker interpreter
that cannot open sockets (or runs on another device) still works; the same
directory layout is what a cluster target (task_0008) would ship.

An OS lock (``.active.lock``) is held while a worker runs, so the server and a
``bia train`` process on the same run store never train at the same time. A job
record whose owner process is gone is finished as ``failed`` ("server restart")
when the manager starts; its worker, if still alive, stops at its next event
because nobody reads its output.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .domain.errors import BiaError, ErrorCode, ErrorPayload
from .domain.types import EventType, ModelVersion, TrainingEpoch, TrainingJob
from .store import ProcessLock, replace_with_retry

logger = logging.getLogger(__name__)

WORKER_SCRIPT = Path(__file__).with_name("training_worker.py")
EVENT_PREFIX = "BIA-EVENT "
LOG_LINES = 200
TERMINAL: frozenset[str] = frozenset({"succeeded", "stopped", "failed"})
RESTART_MESSAGE = "server restart"
_STOP_GRACE_S = 30.0

FinishedFn = Callable[[TrainingJob, Path, dict[str, Any]], ModelVersion]
"""Called on the reader thread with the job, its directory and the worker's ``finished`` event;
returns the registered version (the App scores the validation predictions and registers the candidate)."""


def new_training_id() -> str:
    return f"train_{secrets.token_hex(6)}"


class TrainingManager:
    def __init__(
        self,
        root: Path,
        *,
        publish: Callable[[EventType, Any], None],
        owner_id: str,
        owner_alive: Callable[[str], bool],
    ) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._publish = publish
        self._owner_id = owner_id
        self._owner_alive = owner_alive
        self._lock = threading.RLock()
        self._active_lock = ProcessLock(self.root / ".active.lock")
        self._jobs: dict[str, TrainingJob] = {}
        self._process: subprocess.Popen[str] | None = None
        self._active: str | None = None
        self._finished = threading.Condition(self._lock)
        self._recover()

    # ------------------------------------------------------------------ reads

    def get(self, training_id: str) -> TrainingJob:
        with self._lock:
            job = self._jobs.get(training_id)
            if job is not None:
                return job.model_copy(deep=True)
        path = self._dir(training_id) / "job.json"
        try:
            return _load(path)[0]
        except (OSError, ValueError):
            raise BiaError(
                ErrorCode.JOB_NOT_FOUND,
                f"Training job {training_id!r} does not exist.",
                field="training_id",
                recovery="List training jobs with GET /api/training or bia models registry.",
            ) from None

    def list(self, limit: int = 20) -> list[TrainingJob]:
        found: dict[str, TrainingJob] = {}
        for path in self.root.glob("train_*/job.json"):
            try:
                job = _load(path)[0]
            except (OSError, ValueError):
                continue
            found[job.training_id] = job
        with self._lock:
            found.update({k: v.model_copy(deep=True) for k, v in self._jobs.items()})
        return sorted(found.values(), key=lambda j: j.created_at, reverse=True)[:limit]

    def active(self) -> TrainingJob | None:
        with self._lock:
            if self._active is None:
                return None
            return self._jobs[self._active].model_copy(deep=True)

    def directory(self, training_id: str) -> Path:
        return self._dir(training_id)

    # ------------------------------------------------------------------ lifecycle

    def create(self, job: TrainingJob) -> Path:
        """Reserve the single training slot for ``job`` and create its directory (``BUSY`` when taken)."""
        with self._lock:
            if self._active is not None:
                raise BiaError(
                    ErrorCode.BUSY,
                    f"Training job {self._active} is still running.",
                    field="training",
                    recovery="Wait for it, or stop it in the Training tab (its checkpoint: a stopped candidate).",
                    retry_after_s=30.0,
                )
            if not self._active_lock.try_acquire():
                raise BiaError(
                    ErrorCode.BUSY,
                    "Another process on this run store is training a model.",
                    field="training",
                    retry_after_s=30.0,
                )
            directory = self._dir(job.training_id)
            try:
                directory.mkdir(parents=True)
                (directory / "data").mkdir()
            except BaseException:
                self._active_lock.release()
                raise
            self._active = job.training_id
            self._jobs[job.training_id] = job
            self._persist(job)
        self._publish("training.updated", _event_data(job))
        return directory

    def launch(self, training_id: str, spec: dict[str, Any], python: str, on_finished: FinishedFn) -> TrainingJob:
        """Write ``spec.json`` and start the worker process for a created job."""
        directory = self._dir(training_id)
        try:
            (directory / "spec.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
            self._write_control(directory, "run")
            env = dict(os.environ)
            env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"})
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            process = subprocess.Popen(  # noqa: S603 - fixed argv: configured interpreter and the packaged worker
                [python, "-I", str(WORKER_SCRIPT), str(directory)],
                cwd=directory,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=flags,
            )
        except OSError as exc:
            self.abandon(training_id, f"The training interpreter {python!r} could not start: {exc}")
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"The training interpreter {python!r} could not start: {exc}",
                field="BIA_TRAINING_PYTHON",
                recovery="Set BIA_TRAINING_PYTHON to a Python with the pinned Cellpose and PyTorch.",
            ) from exc
        with self._lock:
            self._process = process
            job = self._jobs[training_id]
            job.state = "starting"
            job.started_at = datetime.now(UTC)
            self._persist(job)
        threading.Thread(
            target=self._read, args=(training_id, process, on_finished), name=f"training-{training_id}", daemon=True
        ).start()
        return self.get(training_id)

    def abandon(self, training_id: str, message: str, code: ErrorCode = ErrorCode.INTERNAL) -> None:
        """Fail a created job before or instead of its worker (export or launch failure)."""
        with self._lock:
            job = self._jobs.get(training_id)
            if job is None:
                return
            job.state = "failed"
            job.error = ErrorPayload(code=code, message=message)
            job.finished_at = datetime.now(UTC)
            self._release(training_id)
            self._persist(job)
        self._publish("training.finished", _event_data(job))

    def control(self, training_id: str, command: str) -> TrainingJob:
        """``pause``, ``resume`` or ``stop`` the running job (honoured at the next batch boundary)."""
        with self._lock:
            job = self._jobs.get(training_id)
            if job is None or training_id != self._active or job.state in TERMINAL:
                state = job.state if job is not None else self.get(training_id).state
                raise BiaError(
                    ErrorCode.INVALID_ARGUMENT,
                    f"Training job {training_id} is {state}; only a running job can be paused, resumed or stopped.",
                    field="action",
                )
            if command == "stop":
                job.stop_requested = True
                job.pause_requested = False
                self._write_control(self._dir(training_id), "stop")
            elif command == "pause":
                job.pause_requested = True
                self._write_control(self._dir(training_id), "pause")
            elif command == "resume":
                job.pause_requested = False
                self._write_control(self._dir(training_id), "run")
            else:
                raise BiaError(ErrorCode.INVALID_ARGUMENT, f"Unknown action {command!r}.", field="action")
            self._log(job, f"[control] {command} requested")
            self._persist(job)
        self._publish("training.updated", _event_data(job))
        return self.get(training_id)

    def wait(self, training_id: str, timeout_s: float) -> TrainingJob:
        deadline = time.monotonic() + timeout_s
        with self._finished:
            while True:
                job = self._jobs.get(training_id)
                if job is None or job.state in TERMINAL:
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._finished.wait(min(remaining, 1.0))
        return self.get(training_id)

    def close(self) -> None:
        """Stop a running worker (checkpoint kept) and wait briefly for it."""
        with self._lock:
            process, active = self._process, self._active
        if process is None or active is None or process.poll() is not None:
            return
        try:
            self._write_control(self._dir(active), "stop")
            process.wait(_STOP_GRACE_S)
        except subprocess.TimeoutExpired:
            logger.warning("training worker %s did not stop in time; terminating it", active)
            process.kill()
        except OSError:
            logger.debug("training worker already gone", exc_info=True)

    # ------------------------------------------------------------------ worker output

    def _read(self, training_id: str, process: subprocess.Popen[str], on_finished: FinishedFn) -> None:
        directory = self._dir(training_id)
        finished: dict[str, Any] | None = None
        error: ErrorPayload | None = None
        assert process.stdout is not None
        with (directory / "train.log").open("a", encoding="utf-8") as log_file:
            for raw in process.stdout:
                line = raw.rstrip("\r\n")
                if not line:
                    continue
                log_file.write(line + "\n")
                if not line.startswith(EVENT_PREFIX):
                    with self._lock:
                        self._log(self._jobs[training_id], line[:300])
                    continue
                try:
                    event = json.loads(line[len(EVENT_PREFIX) :])
                except ValueError:
                    continue
                kind = event.get("event")
                if kind == "finished":
                    finished = event
                    continue
                if kind == "error":
                    error = ErrorPayload(
                        code=ErrorCode(event.get("code", "INTERNAL"))
                        if event.get("code") in ErrorCode.__members__
                        else ErrorCode.INTERNAL,
                        message=str(event.get("message", "Training failed."))[:1000],
                    )
                    continue
                self._apply(training_id, event)
        code = process.wait()
        with self._lock:
            job = self._jobs[training_id]
            self._process = None
        if finished is not None and code == 0:
            with self._lock:
                job.state = "evaluating"
                self._log(job, f"[train] worker finished ({finished.get('status')}), scoring the validation images")
                self._persist(job)
            self._publish("training.updated", _event_data(job))
            try:
                result = on_finished(job.model_copy(deep=True), directory, finished)
            except BiaError as exc:
                error = exc.payload()
                result = None
            except Exception as exc:  # the job must reach a terminal state whatever the scoring does
                logger.exception("registering training job %s failed", training_id)
                error = ErrorPayload(code=ErrorCode.INTERNAL, message=f"{type(exc).__name__}: {exc}"[:1000])
                result = None
            with self._lock:
                if result is not None:
                    job.version = result.version
                    job.state = "stopped" if finished.get("status") == "stopped" else "succeeded"
                    self._log(job, f"[registry] registered {job.version} ({job.state})")
                else:
                    job.state, job.error = "failed", error
        else:
            with self._lock:
                job.state = "failed"
                job.error = error or ErrorPayload(
                    code=ErrorCode.INTERNAL, message=f"The training worker exited with code {code}; see train.log."
                )
        with self._lock:
            job.finished_at = datetime.now(UTC)
            job.eta_s = None
            self._release(training_id)
            self._persist(job)
            self._finished.notify_all()
        self._publish("training.finished", _event_data(job))

    def _apply(self, training_id: str, event: dict[str, Any]) -> None:
        kind = event.get("event")
        with self._lock:
            job = self._jobs[training_id]
            if kind == "started":
                job.state = "running"
                job.device = event.get("device")
                job.gpu_name = event.get("gpu_name")
                self._log(
                    job,
                    f"[train] start {training_id} on {job.device}"
                    + (f" ({job.gpu_name})" if job.gpu_name else "")
                    + f", cellpose {event.get('cellpose')}, torch {event.get('torch')}",
                )
            elif kind == "epoch":
                entry = TrainingEpoch(
                    epoch=int(event["epoch"]),
                    train_loss=float(event["train_loss"]),
                    val_loss=event.get("val_loss"),
                    learning_rate=float(event["learning_rate"]),
                    seconds=float(event["seconds"]),
                )
                job.history.append(entry)
                job.epoch = entry.epoch
                job.gpu_utilization = event.get("gpu_utilization")
                job.gpu_memory_mb = event.get("gpu_memory_mb")
                recent = [e.seconds for e in job.history[-10:]]
                job.eta_s = round(sum(recent) / len(recent) * max(0, job.hyperparameters.epochs - job.epoch), 1)
                val = f"{entry.val_loss:.4g}" if entry.val_loss is not None else "-"
                self._log(
                    job,
                    f"[train] epoch {entry.epoch}/{job.hyperparameters.epochs} loss {entry.train_loss:.4g} val {val}",
                )
            elif kind == "paused":
                job.state = "paused"
                self._log(job, f"[train] paused at epoch {job.epoch}")
            elif kind == "resumed":
                job.state = "running"
                self._log(job, "[train] resumed")
            elif kind == "checkpoint":
                self._log(job, f"[train] checkpoint at epoch {event.get('epoch')}")
            elif kind == "evaluating":
                job.state = "evaluating"
                self._log(job, f"[eval] predicting {event.get('images')} validation images with both models")
            else:
                return
            self._persist(job)
        self._publish("training.updated", _event_data(job))

    # ------------------------------------------------------------------ internals

    def _release(self, training_id: str) -> None:
        if self._active == training_id:
            self._active = None
            self._active_lock.release()

    def _log(self, job: TrainingJob, line: str) -> None:
        stamp = datetime.now(UTC).strftime("%H:%M:%S")
        job.log = [*job.log, f"{stamp} {line}"][-LOG_LINES:]

    def _dir(self, training_id: str) -> Path:
        if not training_id.startswith("train_") or not training_id[6:].isalnum() or len(training_id) != 18:
            raise BiaError(
                ErrorCode.JOB_NOT_FOUND, f"Training job {training_id!r} does not exist.", field="training_id"
            )
        return self.root / training_id

    def _persist(self, job: TrainingJob) -> None:
        path = self._dir(job.training_id) / "job.json"
        data = {"owner": self._owner_id, **job.model_dump(mode="json")}
        partial = path.with_name(f".job.{secrets.token_hex(4)}.partial")
        partial.write_text(json.dumps(data), encoding="utf-8")
        replace_with_retry(partial, path)

    @staticmethod
    def _write_control(directory: Path, command: str) -> None:
        path = directory / "control.json"
        partial = path.with_name(f".control.{secrets.token_hex(4)}.partial")
        partial.write_text(json.dumps({"command": command}), encoding="utf-8")
        replace_with_retry(partial, path)

    def _recover(self) -> None:
        for path in self.root.glob("train_*/job.json"):
            try:
                job, owner = _load(path)
            except (OSError, ValueError):
                continue
            if job.state in TERMINAL or self._owner_alive(owner):
                continue
            job.state = "failed"
            job.error = ErrorPayload(code=ErrorCode.CANCELLED, message=RESTART_MESSAGE)
            job.finished_at = datetime.now(UTC)
            partial = path.with_name(f".job.{secrets.token_hex(4)}.partial")
            partial.write_text(json.dumps({"owner": owner, **job.model_dump(mode="json")}), encoding="utf-8")
            replace_with_retry(partial, path)
            self._write_control(path.parent, "stop")


def _event_data(job: TrainingJob) -> dict[str, Any]:
    """Compact event payload: the job without its log and with only the newest epoch."""
    data = job.model_dump(mode="json", exclude={"log", "history"})
    data["history"] = [e.model_dump(mode="json") for e in job.history[-1:]]
    data["log"] = job.log[-1:]
    return data


def _load(path: Path) -> tuple[TrainingJob, str]:
    """A persisted job record and its owner instance (``ValueError``/``OSError`` when unreadable)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    owner = str(data.pop("owner", ""))
    try:
        return TrainingJob.model_validate(data), owner
    except ValidationError as exc:
        raise ValueError(str(exc)) from exc

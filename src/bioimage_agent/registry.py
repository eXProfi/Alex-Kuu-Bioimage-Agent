"""Model registry (task_0015): versions, statuses, the frozen promotion gate and rollback.

Layout under ``<runs_dir>/.models/`` (inside the run store, so the product never
writes outside ``BIA_RUNS_DIR``)::

    registry.json            bia.registry/1: revision, production, statuses, auto-train, history
    versions/<v>/version.json   bia.model/1 (append-only; ``status`` mirrors registry.json)
    versions/<v>/weights.pt     Cellpose state dict of a trained version
    versions/<v>/bioimageio/    exported bioimage.io package

``base`` is the pinned pretrained Cellpose ``nuclei`` model; it is registered
on first use and its weights stay in Cellpose's model directory. Every status
change names the registry revision it was decided on; a stale revision raises
``REVISION_CONFLICT`` with the current one. Writes hold an OS lock shared by all
processes on the same run store (server, CLI), so two writers cannot both pass
the revision check. Promotion and rollback change which version *new* runs use;
stored runs keep the ``engine.model_version`` they recorded.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import shutil
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from . import evaluation
from .domain.errors import BiaError, ErrorCode
from .domain.ports import TrainedWeights
from .domain.types import (
    BASE_VERSION,
    IOU_THRESHOLDS,
    ImageDelta,
    ModelAction,
    ModelMetrics,
    ModelStatus,
    ModelVersion,
    PromotionGate,
    RegistryEvent,
    RegistryState,
)
from .store import StoreLock, replace_with_retry

logger = logging.getLogger(__name__)

MODELS_DIR = ".models"
# Frozen before the first full training run (docs/evidence/training_task_0015.md).
GATE_MIN_IMPROVEMENT = 0.03
GATE_MAX_IMAGE_DROP = 0.02
GATE_RULE = (
    "Frozen before the first full training run: the candidate's F1 at IoU 0.5 on the validation images "
    f"(TP, FP, FN summed over images) must exceed the production model's by at least {GATE_MIN_IMPROVEMENT}, "
    f"and no validation image may drop by more than {GATE_MAX_IMAGE_DROP}."
)
PRODUCTION_MODEL = "nuclei"  # SegmentationParams.model of the cellpose engine: the registry's production version
_VERSION_RE = re.compile(r"^(base|v[1-9][0-9]*)$")
_LOCK_TIMEOUT_S = 10.0
_PROMOTABLE: frozenset[ModelStatus] = frozenset({"candidate", "stopped"})


def model_metrics(scores: Sequence[evaluation.ImageScore], splits: int, merges: int) -> ModelMetrics:
    """Set-level metrics: TP, FP and FN summed over images first, then F1 per IoU threshold."""
    curve: list[float | None] = []
    totals = [evaluation.Counts(0, 0, 0) for _ in IOU_THRESHOLDS]
    for score in scores:
        totals = [
            evaluation.Counts(t.tp + c.tp, t.fp + c.fp, t.fn + c.fn) for t, c in zip(totals, score.counts, strict=True)
        ]
    for threshold, counts in zip(IOU_THRESHOLDS, totals, strict=True):
        curve.append(evaluation.metrics(threshold, counts).f1)
    first = evaluation.metrics(IOU_THRESHOLDS[0], totals[0])
    return ModelMetrics(
        f1_at_50=first.f1,
        ap_at_50=first.ap,
        f1_curve=curve,
        tp=totals[0].tp,
        fp=totals[0].fp,
        fn=totals[0].fn,
        false_splits=splits,
        false_merges=merges,
    )


def promotion_gate(production: ModelMetrics, candidate: ModelMetrics, per_image: Sequence[ImageDelta]) -> PromotionGate:
    """Apply the frozen gate: set-level improvement ≥ 0.03 and no image dropping by more than 0.02."""
    reasons: list[str] = []
    improvement: float | None = None
    if production.f1_at_50 is not None and candidate.f1_at_50 is not None:
        improvement = round(candidate.f1_at_50 - production.f1_at_50, 6)
    if not per_image:
        reasons.append("No validation images: the gate needs at least one held-out corrected image.")
    if improvement is None:
        reasons.append("F1 at IoU 0.5 is undefined (no objects on the validation images).")
    elif improvement < GATE_MIN_IMPROVEMENT:
        reasons.append(f"F1@0.5 improves by {improvement:+.3f}; the gate needs at least +{GATE_MIN_IMPROVEMENT:.2f}.")
    worst = min((d for d in per_image if d.delta is not None), key=lambda d: (d.delta, d.key), default=None)
    worst_drop = worst is not None and worst.delta is not None and worst.delta < -GATE_MAX_IMAGE_DROP
    if worst_drop and worst is not None and worst.delta is not None:
        reasons.append(
            f"Worse on image {worst.image_name} by {worst.delta:+.3f} (tolerance -{GATE_MAX_IMAGE_DROP:.2f})."
        )
    return PromotionGate(
        rule=GATE_RULE,
        min_improvement=GATE_MIN_IMPROVEMENT,
        max_image_drop=GATE_MAX_IMAGE_DROP,
        passed=not reasons,
        improvement=improvement,
        images_better=sum(1 for d in per_image if d.delta is not None and d.delta > 0),
        images_total=len(per_image),
        worst_image=worst.key if worst is not None and worst.delta is not None and worst.delta < 0 else None,
        worst_delta=worst.delta if worst is not None else None,
        reasons=reasons,
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ModelRegistry:
    """Owner of ``<runs_dir>/.models``: the version records, ``registry.json`` and the status rules."""

    def __init__(self, runs_root: Path, *, base_factory: Callable[[], ModelVersion]) -> None:
        self.root = runs_root / MODELS_DIR
        self.versions_dir = self.root / "versions"
        self.versions_dir.mkdir(parents=True, exist_ok=True)
        self._lock = StoreLock(self.root / ".registry.lock")
        self._base_factory = base_factory

    # ------------------------------------------------------------------ reads

    def state(self) -> RegistryState:
        path = self.root / "registry.json"
        try:
            return RegistryState.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            return RegistryState(revision=0, production=BASE_VERSION, statuses={BASE_VERSION: "production"})
        except (OSError, ValidationError) as exc:
            raise BiaError(ErrorCode.INTERNAL, f"The model registry {path} cannot be read: {exc}") from exc

    def versions(self) -> list[ModelVersion]:
        """Every version, ``base`` first, then by number; statuses from ``registry.json``."""
        state = self.state()
        found = [self.get(BASE_VERSION, state)]
        numbered = sorted(
            (
                p.name
                for p in self.versions_dir.iterdir()
                if p.is_dir() and _VERSION_RE.match(p.name) and p.name != BASE_VERSION
            ),
            key=lambda name: int(name[1:]),
        )
        for name in numbered:
            try:
                found.append(self.get(name, state))
            except BiaError:
                logger.warning("model version %s has no readable record; skipped", name)
        return found

    def get(self, version: str, state: RegistryState | None = None) -> ModelVersion:
        state = state or self.state()
        if version == BASE_VERSION:
            record = self.versions_dir / BASE_VERSION / "version.json"
            base = self._read(record) if record.is_file() else self._base_factory()
            return base.model_copy(update={"status": state.statuses.get(BASE_VERSION, "production")})
        if not _VERSION_RE.match(version):
            raise _unknown(version)
        record = self.versions_dir / version / "version.json"
        if not record.is_file():
            raise _unknown(version)
        model = self._read(record)
        return model.model_copy(update={"status": state.statuses.get(version, model.status)})

    def weights_path(self, version: str) -> Path:
        return self.versions_dir / version / "weights.pt"

    def package_dir(self, version: str) -> Path:
        return self.versions_dir / version / "bioimageio"

    def resolve(self, model: str) -> TrainedWeights:
        """Weights for ``SegmentationParams.model`` of the cellpose engine.

        ``nuclei`` is the current production version; ``nuclei@<version>`` pins a version
        (reproductions of stored runs use it). ``base`` resolves without a path: the engine
        runs its pinned pretrained weights.
        """
        if model == PRODUCTION_MODEL:
            version = self.state().production
        elif model.startswith(PRODUCTION_MODEL + "@"):
            version = model.split("@", 1)[1]
        else:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The Cellpose engine runs the 'nuclei' model or a registry version 'nuclei@<version>'; got {model!r}.",
                field="params.model",
            )
        record = self.get(version)
        if version == BASE_VERSION:
            return TrainedWeights(version=BASE_VERSION, path=None, sha256=None, diam_labels=None)
        return TrainedWeights(
            version=version,
            path=self.weights_path(version),
            sha256=record.weights.sha256,
            diam_labels=record.diam_labels,
        )

    # ------------------------------------------------------------------ writes

    def next_version(self) -> str:
        numbers = [
            int(p.name[1:]) for p in self.versions_dir.iterdir() if p.is_dir() and re.match(r"^v[1-9][0-9]*$", p.name)
        ]
        return f"v{max(numbers, default=0) + 1}"

    def register(self, build: Callable[[str], ModelVersion], weights: Path, client: str | None) -> ModelVersion:
        """Store a new version (number assigned under the lock) with a copy of its weights."""
        with self._locked():
            version = self.next_version()
            record = build(version)
            directory = self.versions_dir / version
            partial = self.versions_dir / f".{version}.{secrets.token_hex(4)}.partial"
            partial.mkdir()
            try:
                shutil.copyfile(weights, partial / "weights.pt")
                (partial / "version.json").write_text(record.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
                partial.rename(directory)
            except BaseException:
                shutil.rmtree(partial, ignore_errors=True)
                raise
            state = self._ensure_base(self.state())
            state.statuses[version] = record.status
            self._append(state, "register", version, client, state.production)
            self._write_state(state)
        return record

    def set_status(
        self, action: ModelAction, version: str | None, expected_revision: int, client: str | None
    ) -> RegistryState:
        with self._locked():
            state = self._ensure_base(self.state())
            before = state.production
            if expected_revision != state.revision:
                raise BiaError(
                    ErrorCode.REVISION_CONFLICT,
                    f"The model registry is at revision {state.revision}; this change was decided on revision "
                    f"{expected_revision}.",
                    field="expected_revision",
                    recovery=f"Reload the registry (revision {state.revision}) and repeat the change if it applies.",
                )
            if action == "rollback":
                self._rollback(state)
            else:
                if version is None:
                    raise BiaError(ErrorCode.INVALID_ARGUMENT, f"{action} needs a version.", field="version")
                record = self.get(version, state)
                status = state.statuses.get(version, record.status)
                if action == "promote":
                    self._promote(state, record, status)
                elif status not in _PROMOTABLE:
                    raise BiaError(
                        ErrorCode.INVALID_ARGUMENT,
                        f"Only candidate or stopped versions can be rejected; {version} is {status}.",
                        field="version",
                    )
                else:
                    state.statuses[version] = "rejected"
            self._append(state, action, version if action != "rollback" else state.production, client, before)
            self._write_state(state)
            return state

    def set_auto_train(self, after: int | None, expected_revision: int, client: str | None) -> RegistryState:
        with self._locked():
            state = self._ensure_base(self.state())
            if expected_revision != state.revision:
                raise BiaError(
                    ErrorCode.REVISION_CONFLICT,
                    f"The model registry is at revision {state.revision}, not {expected_revision}.",
                    field="expected_revision",
                )
            state.auto_train_after = after
            self._append(state, "auto_train", None, client, state.production)
            self._write_state(state)
            return state

    def record_export(self, version: str, update: Callable[[ModelVersion], ModelVersion]) -> ModelVersion:
        """Rewrite a version record with its export information (the only field added after creation)."""
        with self._locked():
            path = self.versions_dir / version / "version.json"
            if version == BASE_VERSION or not path.is_file():
                raise _unknown(version)
            record = update(self._read(path))
            partial = path.with_name(f".version.{secrets.token_hex(4)}.partial")
            partial.write_text(record.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
            replace_with_retry(partial, path)
            return self.get(version)

    # ------------------------------------------------------------------ internals

    def _promote(self, state: RegistryState, record: ModelVersion, status: ModelStatus) -> None:
        version = record.version
        if status not in _PROMOTABLE:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Version {version} is {status}; only a candidate or stopped version can be promoted.",
                field="version",
            )
        gate = record.gate
        if gate is None or not gate.passed:
            reason = " ".join(gate.reasons) if gate is not None else "It has no comparison on validation images."
            worst = next((d for d in record.per_image if gate is not None and d.key == gate.worst_image), None)
            link = f" Inspect image {worst.image_name} (correction run {worst.correction_run})." if worst else ""
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Version {version} does not pass the promotion gate. {reason}{link}",
                field="version",
                recovery="Correct more images (Active learning lists the next ones) and teach the model again.",
            )
        previous = state.production
        state.statuses[previous] = "archived"
        state.statuses[version] = "production"
        state.production = version

    def _rollback(self, state: RegistryState) -> None:
        # Replay the history as a stack: a promotion pushes, a rollback pops. Rolling back twice
        # walks further back; it never re-promotes the version the first rollback removed.
        current = state.production
        stack = [BASE_VERSION]
        for event in state.history:
            if event.action == "promote":
                stack.append(event.production_after)
            elif event.action == "rollback" and len(stack) > 1:
                stack.pop()
        if len(stack) < 2:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"There is no earlier production model to roll back to; {current} is the first.",
                field="action",
            )
        restored = stack[-2]
        state.statuses[current] = "archived"
        state.statuses[restored] = "production"
        state.production = restored

    def _ensure_base(self, state: RegistryState) -> RegistryState:
        record = self.versions_dir / BASE_VERSION / "version.json"
        if not record.is_file():
            record.parent.mkdir(parents=True, exist_ok=True)
            partial = record.with_name(f".version.{secrets.token_hex(4)}.partial")
            partial.write_text(self._base_factory().model_dump_json(by_alias=True, indent=2), encoding="utf-8")
            replace_with_retry(partial, record)
        state.statuses.setdefault(BASE_VERSION, "production" if state.production == BASE_VERSION else "archived")
        return state

    def _append(self, state: RegistryState, action: str, version: str | None, client: str | None, before: str) -> None:
        state.revision += 1
        state.history.append(
            RegistryEvent(
                revision=state.revision,
                at=datetime.now(UTC),
                action=action,  # type: ignore[arg-type]
                version=version,
                production_before=before,
                production_after=state.production,
                client=client,
            )
        )

    def _write_state(self, state: RegistryState) -> None:
        path = self.root / "registry.json"
        partial = path.with_name(f".registry.{secrets.token_hex(4)}.partial")
        partial.write_text(state.model_dump_json(by_alias=True, indent=2), encoding="utf-8")
        replace_with_retry(partial, path)

    def _read(self, path: Path) -> ModelVersion:
        try:
            return ModelVersion.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            raise BiaError(ErrorCode.INTERNAL, f"Model record {path} cannot be read: {exc}") from exc

    def _locked(self) -> _Held:
        return _Held(self._lock)


class _Held:
    def __init__(self, lock: StoreLock) -> None:
        self._lock = lock

    def __enter__(self) -> None:
        if not self._lock.acquire(_LOCK_TIMEOUT_S):
            raise BiaError(ErrorCode.BUSY, "Another process is changing the model registry.", retry_after_s=2.0)

    def __exit__(self, *_exc: object) -> None:
        self._lock.release()


def _unknown(version: str) -> BiaError:
    return BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"Model version {version!r} is not in the registry.",
        field="version",
        recovery="List the versions with bia models registry (or the models tool).",
    )

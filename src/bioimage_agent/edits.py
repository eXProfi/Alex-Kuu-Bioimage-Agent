"""Manual label edits: an imported label image becomes a re-measured ``manual-edit`` child run.

The child keeps the parent's input record (same plane, same array SHA-256) and
segmentation parameters, stores the imported labels with their values kept
(so label 217 in the parent is label 217 in the child), recomputes the
measurement table and the overlay from the parent's raw analysis plane, and
records the imported file and a label-level edit summary in ``manifest.edit``, and the
editor's operation counts (merge, split, paint, erase) in ``manifest.edits`` when given.
The run is written under ``.partial`` and published with one directory rename
(``FsRunStore.commit``); the parent run is never touched.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np

from . import __version__, labels_io, measure
from .domain.errors import BiaError, ErrorCode
from .domain.types import (
    EDIT_LIST_MAX,
    EditSummary,
    EngineRecord,
    EnvironmentRecord,
    LabelEdit,
    LabelFileFormat,
    RunManifest,
    Stage,
    StageTiming,
)
from .pipeline import (
    MAX_OBJECTS,
    OVERLAY_MAX_SIDE,
    OverlayRenderer,
    RunLog,
    RunWriter,
    exports_ome_zarr,
    write_ome_zarr_export,
)

MANUAL_EDIT = "manual-edit"


@dataclass(frozen=True)
class LabelDiff:
    added: np.ndarray
    removed: np.ndarray
    changed: np.ndarray
    unchanged: int
    changed_pixels: int


@dataclass(frozen=True)
class ImportedFile:
    name: str
    format: LabelFileFormat
    bytes: int
    sha256: str


def diff_labels(parent: np.ndarray, child: np.ndarray) -> LabelDiff:
    """Compare two label images of one plane by label value.

    A label present in both is *changed* when its pixel set differs, which is
    exactly when it occurs at a pixel where the two images disagree.
    """
    if parent.shape != child.shape:
        raise BiaError(ErrorCode.INTERNAL, "Label images of different shapes cannot be compared.")
    parent_ids = np.unique(parent)
    child_ids = np.unique(child)
    parent_ids = parent_ids[parent_ids != 0]
    child_ids = child_ids[child_ids != 0]
    mismatch = parent != child
    touched = np.union1d(np.unique(parent[mismatch]), np.unique(child[mismatch]))
    common = np.intersect1d(parent_ids, child_ids)
    changed = np.intersect1d(common, touched)
    return LabelDiff(
        added=np.setdiff1d(child_ids, parent_ids),
        removed=np.setdiff1d(parent_ids, child_ids),
        changed=changed,
        unchanged=int(common.size - changed.size),
        changed_pixels=int(np.count_nonzero(mismatch)),
    )


def _ids(values: np.ndarray) -> list[int]:
    return [int(v) for v in values[:EDIT_LIST_MAX]]


class _Clock:
    def __init__(self) -> None:
        self.timings: list[StageTiming] = []

    def timed[T](self, stage: Stage, action: Callable[[], T]) -> T:
        started = time.perf_counter()
        try:
            return action()
        finally:
            self.timings.append(StageTiming(stage=stage, seconds=round(time.perf_counter() - started, 6)))


def write_manual_edit(
    *,
    writer: RunWriter,
    run_id: str,
    parent: RunManifest,
    parent_labels: np.ndarray,
    labels: np.ndarray,
    plane: np.ndarray,
    imported: ImportedFile,
    client: str | None,
    render_overlay: OverlayRenderer,
    environment: Callable[[], EnvironmentRecord],
    fetch_seconds: float,
    edits: EditSummary | None = None,
) -> RunManifest:
    """Measure ``labels`` on ``plane`` and commit the ``manual-edit`` child run ``run_id`` of ``parent``.

    ``labels`` must already match the parent's plane shape. Raises ``INVALID_ARGUMENT``
    when they equal the parent's labels and ``INPUT_TOO_LARGE`` above :data:`MAX_OBJECTS`.
    """
    created_at = datetime.now(UTC)
    clock = _Clock()
    clock.timings.append(StageTiming(stage="fetch", seconds=round(fetch_seconds, 6)))
    log = RunLog(run_id)
    log.add(
        "INFO",
        None,
        "manual edit imported",
        parent_run=parent.run_id,
        file_name=imported.name,
        file_format=imported.format,
        file_sha256=imported.sha256,
        client=client,
        edits=edits.model_dump() if edits is not None else None,
    )
    stored = labels_io.to_storage_dtype(labels)
    parent_stored = labels_io.to_storage_dtype(parent_labels)
    diff = diff_labels(parent_stored, stored)
    if diff.changed_pixels == 0:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"The imported labels equal the labels of run {parent.run_id}; there is no edit to save.",
            field="file",
            recovery="Edit the labels (paint, erase, merge or split) and save them before importing.",
        )
    count = int(np.count_nonzero(np.unique(stored)))
    if count > MAX_OBJECTS:
        raise BiaError(
            ErrorCode.INPUT_TOO_LARGE,
            f"The imported labels hold {count} objects; the limit is {MAX_OBJECTS}.",
            field="file",
        )
    edit = LabelEdit(
        file_name=imported.name[:255],
        file_format=imported.format,
        file_bytes=imported.bytes,
        file_sha256=imported.sha256,
        parent_labels_sha256=labels_io.labels_sha256(parent_stored),
        labels_sha256=labels_io.labels_sha256(stored),
        added_count=int(diff.added.size),
        removed_count=int(diff.removed.size),
        changed_count=int(diff.changed.size),
        unchanged_count=diff.unchanged,
        changed_pixels=diff.changed_pixels,
        added=_ids(diff.added),
        removed=_ids(diff.removed),
        changed=_ids(diff.changed),
    )
    log.add(
        "INFO",
        "postprocess",
        "labels compared with the parent",
        objects=count,
        added=edit.added_count,
        removed=edit.removed_count,
        changed=edit.changed_count,
        changed_pixels=edit.changed_pixels,
    )
    pixel_size = parent.input.pixel_size
    table = clock.timed("measure", lambda: measure.measure(stored, plane, pixel_size))
    log.add("INFO", "measure", "objects measured", rows=len(table), units=pixel_size is not None)
    base = parent.engine
    if base is not None and base.name == MANUAL_EDIT:  # an edit of an edit keeps the segmentation engine
        base_engine = base.effective_params.get("base_engine")
        base_model_id = base.effective_params.get("base_model_id")
    elif base is not None:
        base_engine, base_model_id = base.name, base.model_id
    else:
        base_engine, base_model_id = parent.params.engine, parent.params.model
    engine = EngineRecord(
        name=MANUAL_EDIT,
        version=__version__,
        model_id=MANUAL_EDIT,
        device="cpu",
        effective_params={
            "base_engine": base_engine,
            "base_model_id": base_model_id,
            **(
                {"normalization": base.effective_params["normalization"]}
                if base is not None and "normalization" in base.effective_params
                else {}
            ),
        },
    )
    draft = writer.begin(run_id)
    try:

        def write() -> None:
            labels_io.write_labels(draft.labels_path, stored, pixel_size)
            measure.write_csv(table, draft.measurements_path)
            params = parent.params
            overlay = render_overlay(
                plane, stored, low_pct=params.norm_low, high_pct=params.norm_high, max_side=OVERLAY_MAX_SIDE
            )
            if not isinstance(overlay, bytes | bytearray) or not overlay:
                raise BiaError(ErrorCode.INTERNAL, "The overlay renderer returned no PNG bytes.")
            draft.overlay_path.write_bytes(bytes(overlay))
            if exports_ome_zarr(parent.input):
                write_ome_zarr_export(draft, parent.input, plane, stored, engine)

        clock.timed("write", write)
        log.add("INFO", "write", "artifacts written", objects=count)
        log.write(draft.log_path)
        manifest = RunManifest(
            run_id=run_id,
            status="succeeded",
            created_at=created_at,
            finished_at=datetime.now(UTC),
            client=client,
            parent_run=parent.run_id,
            edit_source="manual-edit",
            input=parent.input.model_copy(deep=True),
            params=parent.params.model_copy(deep=True),
            engine=engine,
            environment=environment(),
            timings=clock.timings,
            object_count=count,
            artifacts=draft.artifacts(),
            edit=edit,
            edits=edits.model_copy() if edits is not None else None,
        )
        return writer.commit(run_id, manifest)
    except BaseException:
        writer.discard(run_id)
        raise

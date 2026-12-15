"""Versioned Home recipes backed by the shared Experiment metrics, and their time estimate."""

import os
import re
import statistics
from collections import Counter
from collections.abc import Sequence

from pydantic import ValidationError

from .domain.errors import BiaError, ErrorCode
from .domain.types import CustomQuickSettings, DetectedField, QuickPreset, RunEstimate, RunManifest, SegmentationParams
from .settings import Settings

ESTIMATE_RUNS = 20  # newest comparable runs in the basis
ESTIMATE_SCAN_LIMIT = 400  # newest run folders read at most per estimate
ESTIMATE_AREA_RATIO = 2.0  # comparable when the analysed area is within this factor of the fields' area
_RUN_DIR = re.compile(r"^run_\d{8}T\d{6}Z_[0-9a-f]{8}$")

QUICK_PRESETS = (
    QuickPreset(id="marker-positive", metric="positive_pct", requires_marker=True),
    QuickPreset(id="count-nuclei", metric="count", requires_marker=False),
    QuickPreset(id="nuclear-intensity", metric="marker_mean", requires_marker=True),
    QuickPreset(id="cell-ring", metric="marker_ratio", requires_marker=True),
    QuickPreset(id="custom", metric="count", requires_marker=False),
    QuickPreset(id="colocalization", metric="colocalization", requires_marker=True),
)


def quick_preset(name: str, custom: CustomQuickSettings | None = None) -> QuickPreset:
    if name == "custom":
        if custom is None:
            raise BiaError(ErrorCode.INVALID_ARGUMENT, "Select a metric for the custom preset.", field="custom")
        return QuickPreset(id="custom", metric=custom.metric, requires_marker=custom.metric not in {"count", "area"})
    if custom is not None:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Custom settings require the custom preset.", field="custom")
    for recipe in QUICK_PRESETS:
        if recipe.id == name:
            return recipe
    available = ", ".join(recipe.id for recipe in QUICK_PRESETS)
    raise BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"Unknown quick-analysis preset {name!r}.",
        field="preset",
        recovery=f"Choose one of: {available}.",
    )


def field_area(fields: Sequence[DetectedField]) -> int | None:
    """Median level-0 plane area (pixels) of the detected fields that report a size."""
    areas = sorted(f.size_y * f.size_x for f in fields if f.size_y and f.size_x)
    return areas[len(areas) // 2] if areas else None


def estimate_quick_run(settings: Settings, fields: int, area_px: int | None, params: SegmentationParams) -> RunEstimate:
    """Compute time of a quick analysis from the newest comparable runs of the run store.

    Read-only: run folders are listed newest first (their IDs start with the UTC
    time) and only ``manifest.json`` is read, so a dry-run creates no state. A run
    is comparable when it succeeded with the same engine, model and requested
    device (and ran on that device unless ``auto`` was requested), and its
    analysed plane (level 0) has an area within a factor of
    ``ESTIMATE_AREA_RATIO`` of ``area_px``. The estimate is the median duration
    of at most ``ESTIMATE_RUNS`` such runs times ``fields``; without one, or
    without a field area, it has no number.
    """
    empty = RunEstimate(fields=fields, engine=params.engine)
    if fields < 1 or not area_px:
        return empty
    try:
        names = sorted(
            (entry.name for entry in os.scandir(settings.resolved_runs_dir) if _RUN_DIR.match(entry.name)),
            reverse=True,
        )
    except OSError:
        return empty
    durations: list[float] = []
    devices: Counter[str] = Counter()
    for name in names[:ESTIMATE_SCAN_LIMIT]:
        try:
            text = (settings.resolved_runs_dir / name / "manifest.json").read_text(encoding="utf-8")
            manifest = RunManifest.model_validate_json(text)
        except (OSError, ValidationError, ValueError):
            continue
        engine = manifest.engine
        if (
            manifest.status != "succeeded"
            or engine is None
            or engine.name != params.engine
            or manifest.params.model != params.model
            or manifest.params.device != params.device
            or (params.device != "auto" and engine.device != params.device)
        ):
            continue
        height, width = manifest.input.shape
        area = height * width * manifest.input.downsample**2
        if not area_px / ESTIMATE_AREA_RATIO <= area <= area_px * ESTIMATE_AREA_RATIO:
            continue
        durations.append(max(0.0, (manifest.finished_at - manifest.created_at).total_seconds()))
        devices[engine.device] += 1
        if len(durations) >= ESTIMATE_RUNS:
            break
    if not durations:
        return empty
    per_field = statistics.median(durations)
    device = devices.most_common(1)[0][0]
    return empty.model_copy(
        update={
            "seconds": round(per_field * fields, 1),
            "per_field_seconds": round(per_field, 2),
            "runs": len(durations),
            "device": device,
        }
    )

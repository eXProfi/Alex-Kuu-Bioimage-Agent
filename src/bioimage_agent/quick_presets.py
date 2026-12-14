"""Versioned Home recipes backed by the shared Experiment metrics."""

from .domain.errors import BiaError, ErrorCode
from .domain.types import CustomQuickSettings, QuickPreset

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

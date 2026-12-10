"""napari view of one run (``bia view``; requirement R-12, journey J6).

Three named layers at the physical scale of the run's analysis pixel
(``manifest.input.pixel_size``, micrometres; 1 px when the run has none):

* ``image`` — the raw analysed plane (channel, Z, T and pyramid level of the
  run), contrast limits from the run's normalisation range; omitted with a
  warning when the source no longer yields the recorded plane;
* ``labels`` — ``labels.ome.tif`` with its label values;
* ``centroids`` — one point per object at ``(centroid_y_px, centroid_x_px)``
  carrying every measurement column as point features.

Edited labels are saved from napari (``File → Save Selected Layers`` as
``.tif``, or ``numpy.save``) and imported with ``bia import-labels``.
napari is imported lazily: it is an optional dependency.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bioimage_agent.domain.errors import BiaError, ErrorCode

if TYPE_CHECKING:
    from bioimage_agent.app import RunView

IMAGE_LAYER = "image"
LABELS_LAYER = "labels"
CENTROIDS_LAYER = "centroids"
POINT_SIZE_PX = 5.0
LABELS_OPACITY = 0.5
WINDOW_SIZE = (1600, 1000)  # window (width, height) of --screenshot


@dataclass(frozen=True)
class LayerInfo:
    name: str
    kind: str
    shape: list[int]
    scale: list[float]
    units: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ViewReport:
    run_id: str
    title: str
    layers: list[LayerInfo]
    warnings: list[str]
    screenshot: str | None = None


def _import_napari() -> Any:
    try:
        import napari
    except ImportError as exc:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"napari is not available: {exc}.",
            field="napari",
            recovery="Install the optional extra: uv sync --extra tracking --extra napari.",
        ) from exc
    return napari


def build_viewer(view: RunView, *, show: bool) -> tuple[Any, ViewReport]:
    """Create a napari viewer with the run's image, labels and centroids layers."""
    napari = _import_napari()
    manifest = view.manifest
    record = manifest.input
    pixel = record.pixel_size
    scale = [float(pixel.y), float(pixel.x)] if pixel is not None else [1.0, 1.0]
    units = "µm" if pixel is not None else "px"
    channel = record.channel_name or f"channel {record.plane.c}"
    z = record.z_resolved
    title = (
        f"{manifest.run_id} | {record.name} | {channel}, z {z}, t {record.plane.t}, level {record.plane.level}"
        f" | {manifest.engine.name if manifest.engine else manifest.params.engine}"
    )
    viewer = napari.Viewer(title=title, show=show)
    layer_units = ("um", "um") if pixel is not None else ("pixel", "pixel")
    layers: list[LayerInfo] = []
    warnings: list[str] = []
    common = {"scale": scale, "units": layer_units}
    if view.plane is not None:
        image_kwargs: dict[str, Any] = {"name": IMAGE_LAYER, "colormap": "gray", **common}
        if view.contrast is not None:
            image_kwargs["contrast_limits"] = list(view.contrast)
        viewer.add_image(
            view.plane,
            metadata={"channel": channel, "ref": record.ref, "array_sha256": record.array_sha256},
            **image_kwargs,
        )
        layers.append(
            LayerInfo(
                IMAGE_LAYER,
                "image",
                list(view.plane.shape),
                scale,
                units,
                {"channel": channel, "contrast_limits": list(view.contrast) if view.contrast else None},
            )
        )
    else:
        warnings.append(f"image layer omitted: {view.plane_reason}")
    viewer.add_labels(
        view.labels, name=LABELS_LAYER, opacity=LABELS_OPACITY, metadata={"run_id": manifest.run_id}, **common
    )
    layers.append(
        LayerInfo(
            LABELS_LAYER, "labels", list(view.labels.shape), scale, units, {"objects": manifest.object_count or 0}
        )
    )
    table = view.table
    coords = table[["centroid_y_px", "centroid_x_px"]].to_numpy(dtype=float) if len(table) else None
    viewer.add_points(
        coords if coords is not None else [],
        name=CENTROIDS_LAYER,
        features=table.reset_index(drop=True),
        size=POINT_SIZE_PX,
        face_color="#ffd400",
        border_width=0,
        **common,
    )
    layers.append(
        LayerInfo(
            CENTROIDS_LAYER,
            "points",
            [len(table), 2],
            scale,
            units,
            {"features": list(table.columns)},
        )
    )
    viewer.scale_bar.visible = True
    viewer.reset_view()
    return viewer, ViewReport(run_id=manifest.run_id, title=title, layers=layers, warnings=warnings)


def show(view: RunView) -> ViewReport:
    """Open the viewer window and block until it is closed."""
    napari = _import_napari()
    _, report = build_viewer(view, show=True)
    napari.run()
    return report


def screenshot(view: RunView, path: Path) -> ViewReport:
    """Open the viewer window, save a PNG of the whole window (layer list and canvas) at ``path``, close it.

    The window is shown briefly: hidden Qt windows render an empty OpenGL canvas on Windows,
    so this needs a desktop session like the interactive viewer.
    """
    viewer, report = build_viewer(view, show=True)
    try:
        from napari.qt import get_qapp

        viewer.window.resize(*WINDOW_SIZE)
        get_qapp().processEvents()
        viewer.reset_view()
        path.parent.mkdir(parents=True, exist_ok=True)
        viewer.screenshot(str(path), canvas_only=False, flash=False)
    finally:
        viewer.close()
    return ViewReport(
        run_id=report.run_id, title=report.title, layers=report.layers, warnings=report.warnings, screenshot=str(path)
    )

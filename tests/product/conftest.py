"""Shared fixtures and test doubles for product tests.

* ``bia_settings``: Settings rooted in a temporary home, offline, with every
  ``BIA_*`` environment variable removed.
* :class:`InMemorySource` / :class:`InMemoryCatalog`: an ``ImageSource`` over
  in-memory arrays (with a 2× strided pyramid) and its resolver/finder, so App
  tests do not need the ``sources`` module or the network.
* :data:`FAKE_RENDERER`: small but real PNG renderers standing in for ``render``.
* ``make_app``: builds Apps wired to these doubles and closes them afterwards.
"""

from __future__ import annotations

import io
import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import numpy as np
import pytest
from PIL import Image

from bioimage_agent.app import App, Renderer, build_app
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    ChannelInfo,
    ChannelRender,
    ImageFormat,
    ImageListItem,
    ImageMetadata,
    InputRecord,
    LabelTileMode,
    LevelInfo,
    PixelSize,
    PlaneSelection,
    RunManifest,
    SegmentationParams,
)
from bioimage_agent.environment import environment_record
from bioimage_agent.fixtures import F2_PIXEL_SIZE_UM, synthetic_nuclei
from bioimage_agent.render import display_window, render_crop, render_plane
from bioimage_agent.settings import Settings
from bioimage_agent.store import FsRunStore

F2_REF = "file:demo/f2_inmemory.ome.tif"


# --------------------------------------------------------------------------- image source double


class InMemorySource:
    """``ImageSource`` over a 5-D ``(t, c, z, y, x)`` array; level ``i`` is a ``2**i`` strided view."""

    def __init__(
        self,
        ref: str,
        data: np.ndarray,
        *,
        pixel_size: PixelSize | None,
        levels: int = 1,
        name: str | None = None,
        image_format: ImageFormat = "ome-tiff",
    ) -> None:
        if data.ndim == 2:
            data = data[None, None, None]
        assert data.ndim == 5
        self._ref = ref
        self._levels = [np.ascontiguousarray(data[..., :: 2**i, :: 2**i]) for i in range(levels)]
        self._pixel_size = pixel_size
        self._name = name or ref.rsplit("/", 1)[-1]
        self._format: ImageFormat = image_format
        self.closed = False
        self.plane_reads = 0

    @property
    def ref(self) -> str:
        return self._ref

    def metadata(self) -> ImageMetadata:
        base = self._levels[0]
        t, c, z, y, x = base.shape
        return ImageMetadata(
            ref=self._ref,
            name=self._name,
            source="file",
            format=self._format,
            original_axes="tczyx",
            size_t=t,
            size_c=c,
            size_z=z,
            size_y=y,
            size_x=x,
            dtype=str(base.dtype),
            levels=[
                LevelInfo(level=i, size_x=a.shape[4], size_y=a.shape[3], size_z=a.shape[2], downsample=float(2**i))
                for i, a in enumerate(self._levels)
            ],
            channels=[ChannelInfo(index=i, name=f"ch{i}", color="#00A0FF") for i in range(c)],
            pixel_size=self._pixel_size,
        )

    def read_plane(self, t: int, c: int, z: int | Literal["max"], level: int) -> np.ndarray:
        self.plane_reads += 1
        stack = self._levels[level][t, c]
        return stack.max(axis=0) if z == "max" else stack[z].copy()

    def read_region(self, t: int, c: int, z: int, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        return self._levels[level][t, c, z, max(y0, 0) : y1, max(x0, 0) : x1].copy()

    def close(self) -> None:
        self.closed = True


class InMemoryCatalog:
    """Resolver and finder over registered :class:`InMemorySource` objects."""

    def __init__(self) -> None:
        self.sources: dict[str, InMemorySource] = {}
        self.resolutions = 0

    def add(self, source: InMemorySource) -> InMemorySource:
        self.sources[source.ref] = source
        return source

    def resolve(self, ref: str, settings: Settings) -> InMemorySource:
        self.resolutions += 1
        if ref.startswith("zarr:"):
            raise BiaError(ErrorCode.SOURCE_FORBIDDEN, f"Host of {ref} is not allowed.", field="ref")
        source = self.sources.get(ref)
        if source is None:
            raise BiaError(ErrorCode.SOURCE_INVALID, f"No image at {ref}.", field="ref")
        return source

    def find(
        self, settings: Settings, *, query: str | None, folder: str | None, offset: int, limit: int
    ) -> tuple[list[ImageListItem], int]:
        names = sorted(self.sources)
        if query:
            names = [r for r in names if query.lower() in r.lower()]
        items = [ImageListItem(ref=r, name=self.sources[r].metadata().name, format="ome-tiff") for r in names]
        return items[offset : offset + limit], len(items)


# --------------------------------------------------------------------------- renderer doubles


def _png(rgb: np.ndarray, mode: str = "RGB") -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb), mode=mode).save(buffer, format="PNG")
    return buffer.getvalue()


def _gray8(plane: np.ndarray) -> np.ndarray:
    values = plane.astype(np.float64)
    low, high = float(values.min()), float(values.max())
    return ((values - low) / (high - low if high > low else 1.0) * 255).astype(np.uint8)


def fake_image_tile(
    source: Any, *, t: int, z: int, scale: int, tx: int, ty: int, channels: list[ChannelRender]
) -> bytes:
    plane = source.read_plane(t, channels[0].index, z, 0)
    tile = plane[ty * 256 * scale : (ty + 1) * 256 * scale : scale, tx * 256 * scale : (tx + 1) * 256 * scale : scale]
    if tile.size == 0:
        raise BiaError(ErrorCode.INVALID_ARGUMENT, "Tile outside the image.", field="x")
    gray = _gray8(tile)
    return _png(np.stack([gray] * 3, axis=-1))


def fake_label_tile(
    labels: np.ndarray,
    *,
    downsample: float,
    scale: int,
    tx: int,
    ty: int,
    mode: LabelTileMode,
    highlight: int | None,
) -> bytes:
    step = max(1, round(scale / downsample))
    tile = labels[::step, ::step][:256, :256]
    rgba = np.zeros((*tile.shape, 4), dtype=np.uint8)
    rgba[tile > 0] = (255, 0, 255, 110)
    if highlight is not None:
        rgba[tile == highlight] = (34, 211, 238, 140)
    return _png(rgba, mode="RGBA")


def fake_overlay(
    plane: np.ndarray, labels: np.ndarray, *, low_pct: float = 1.0, high_pct: float = 99.8, max_side: int = 1024
) -> bytes:
    gray = _gray8(plane)
    rgb = np.stack([gray] * 3, axis=-1)
    edges = np.zeros(labels.shape, dtype=bool)
    edges[:-1] |= labels[:-1] != labels[1:]
    edges[:, :-1] |= labels[:, :-1] != labels[:, 1:]
    rgb[edges & (labels > 0)] = (255, 64, 160)
    return _png(rgb)


FAKE_RENDERER = Renderer(
    image_tile=fake_image_tile,
    label_tile=fake_label_tile,
    overlay=fake_overlay,
    plane=render_plane,
    crop=render_crop,
    window=display_window,
)


# --------------------------------------------------------------------------- run helpers


def write_fake_run(
    store: FsRunStore,
    *,
    ref: str = F2_REF,
    status: Literal["succeeded", "failed"] = "succeeded",
    created_at: datetime | None = None,
    parent_run: str | None = None,
) -> RunManifest:
    """Commit a small synthetic run (no real segmentation) through the store's partial-write path.

    ``parent_run`` records a parameter re-run of that run (``edit_source`` "parameters").
    """
    run_id = store.reserve_run_id()
    draft = store.begin(run_id)
    draft.log_path.write_text('{"message":"synthetic run"}\n', encoding="utf-8")
    if status == "succeeded":
        draft.overlay_path.write_bytes(_png(np.zeros((4, 4, 3), dtype=np.uint8)))
    created = created_at or datetime.now(UTC)
    manifest = RunManifest(
        run_id=run_id,
        status=status,
        created_at=created,
        finished_at=created + timedelta(seconds=1),
        client="test",
        parent_run=parent_run,
        edit_source="parameters" if parent_run else None,
        input=InputRecord(
            ref=ref,
            name="synthetic",
            format="ome-tiff",
            plane=PlaneSelection(),
            z_resolved=0,
            shape=(4, 4),
            dtype="uint16",
            downsample=1.0,
            array_sha256="0" * 64,
        ),
        params=SegmentationParams(engine="baseline"),
        environment=environment_record(),
        object_count=0 if status == "succeeded" else None,
        artifacts=draft.artifacts(),
        error=BiaError(ErrorCode.INTERNAL, "synthetic failure").payload() if status == "failed" else None,
    )
    return store.commit(run_id, manifest)


# --------------------------------------------------------------------------- fixtures


@pytest.fixture
def bia_settings(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> Settings:
    for key in [k for k in os.environ if k.startswith("BIA_")]:
        monkeypatch.delenv(key)
    return Settings(home=tmp_path / "bia-home", offline=True)


@pytest.fixture(scope="session")
def f2_arrays() -> tuple[np.ndarray, np.ndarray]:
    image, labels = synthetic_nuclei()
    image.flags.writeable = False
    labels.flags.writeable = False
    return image, labels


@pytest.fixture
def f2_source(f2_arrays: tuple[np.ndarray, np.ndarray]) -> InMemorySource:
    return InMemorySource(
        F2_REF, f2_arrays[0], pixel_size=PixelSize(x=F2_PIXEL_SIZE_UM, y=F2_PIXEL_SIZE_UM), levels=2, name="F2"
    )


@pytest.fixture
def catalog(f2_source: InMemorySource) -> InMemoryCatalog:
    catalog = InMemoryCatalog()
    catalog.add(f2_source)
    return catalog


@pytest.fixture
def make_app(bia_settings: Settings, catalog: InMemoryCatalog) -> Iterator[Callable[..., App]]:
    """Factory of Apps wired to the in-memory catalog and fake renderers (real engines by default)."""
    apps: list[App] = []

    def factory(**kwargs: Any) -> App:
        settings = kwargs.pop("settings", bia_settings)
        kwargs.setdefault("source_resolver", catalog.resolve)
        kwargs.setdefault("image_finder", catalog.find)
        kwargs.setdefault("renderer", FAKE_RENDERER)
        app = build_app(settings, **kwargs)
        apps.append(app)
        return app

    yield factory
    for app in apps:
        app.close()

"""Read PNGs back to check pixel geometry, blending, contours and colours."""

from __future__ import annotations

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ChannelRender, ImageMetadata, LevelInfo
from bioimage_agent.render import label_color, render_image_tile, render_label_tile, render_overlay


class _ArrayTiles:
    """Instrumented in-memory consumer contract; file-backed tiles are checked in test_sources."""

    def __init__(self, *levels: np.ndarray) -> None:
        self.levels = levels
        self.used: list[int] = []

    @property
    def ref(self) -> str:
        return "file:memory.png"

    def metadata(self) -> ImageMetadata:
        count, height, width = self.levels[0].shape
        return ImageMetadata(
            ref=self.ref,
            name="Memory",
            source="file",
            format="png",
            original_axes="cyx",
            size_t=1,
            size_c=count,
            size_z=1,
            size_y=height,
            size_x=width,
            dtype="uint8",
            levels=[
                LevelInfo(
                    level=index,
                    size_z=1,
                    size_y=pixels.shape[1],
                    size_x=pixels.shape[2],
                    downsample=width / pixels.shape[2],
                )
                for index, pixels in enumerate(self.levels)
            ],
            channels=[],
        )

    def read_region(self, t: int, c: int, z: int, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        self.used.append(level)
        return self.levels[level][c, y0:y1, x0:x1]


def _read_png(payload: bytes, mode: str) -> np.ndarray:
    with Image.open(BytesIO(payload)) as image:
        assert image.mode == mode
        return np.array(image)


def test_image_edge_tile_pyramid_and_blending() -> None:
    base = np.zeros((2, 514, 518), dtype=np.uint8)
    reduced = np.empty((2, 257, 259), dtype=np.uint8)
    reduced[0] = 128
    reduced[1] = 255
    source = _ArrayTiles(base, reduced)
    channels = [
        ChannelRender(index=0, low=0, high=255, color="#FF0000"),
        ChannelRender(index=1, low=0, high=255, color="#FF00FF"),
    ]
    image = render_image_tile(source, t=0, z=0, scale=2, tx=1, ty=1, channels=channels)
    pixels = _read_png(image, "RGB")
    assert pixels.shape == (1, 3, 3)
    assert np.all(pixels == (255, 0, 255))
    assert source.used == [1, 1]
    assert image == render_image_tile(source, t=0, z=0, scale=2, tx=1, ty=1, channels=channels)


def test_area_mean_with_partial_edge_pixels() -> None:
    source = _ArrayTiles(np.array([[[0, 8, 24], [8, 16, 24], [32, 32, 32]]], dtype=np.uint8))
    channel = ChannelRender(index=0, low=0, high=32, color="#FFFFFF")
    pixels = _read_png(render_image_tile(source, t=0, z=0, scale=2, tx=0, ty=0, channels=[channel]), "RGB")
    np.testing.assert_array_equal(pixels[..., 0], [[64, 191], [255, 255]])


@pytest.mark.parametrize(
    ("scale", "tx", "ty", "field"), [(3, 0, 0, "scale"), (0, 0, 0, "scale"), (1, 1, 0, "tx"), (1, 0, -1, "ty")]
)
def test_tile_validation(scale: int, tx: int, ty: int, field: str) -> None:
    labels = np.zeros((11, 12), dtype=np.uint32)
    with pytest.raises(BiaError) as error:
        render_image_tile(_ArrayTiles(labels[None, ...]), t=0, z=0, scale=scale, tx=tx, ty=ty, channels=[])
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, field)
    with pytest.raises(BiaError) as error:
        render_label_tile(labels, downsample=1, scale=scale, tx=tx, ty=ty, mode="fill", highlight=None)
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, field)


def test_label_modes_and_highlight_with_halo() -> None:
    labels = np.zeros((20, 267), dtype=np.uint32)
    labels[3:17, 253:260] = 5
    labels[3:17, 261:265] = 2
    fill = _read_png(render_label_tile(labels, downsample=1, scale=1, tx=1, ty=0, mode="fill", highlight=None), "RGBA")
    contour = _read_png(
        render_label_tile(labels, downsample=1, scale=1, tx=1, ty=0, mode="contour", highlight=None), "RGBA"
    )
    focus = _read_png(render_label_tile(labels, downsample=1, scale=1, tx=1, ty=0, mode="contour", highlight=5), "RGBA")
    assert fill.shape == (20, 11, 4)
    assert tuple(fill[8, 0]) == (*label_color(5), 110)
    assert tuple(contour[8, 0]) == (0, 0, 0, 0)
    assert tuple(contour[8, 3]) == (*label_color(5), 255)
    assert tuple(focus[8, 0]) == (34, 211, 238, 140)
    assert tuple(focus[8, 3]) == (255, 255, 255, 255)
    assert tuple(focus[8, 5]) == (*label_color(2), 255)
    assert tuple(focus[8, 4]) == (0, 0, 0, 0)


def test_labels_sample_nearest_after_downsample() -> None:
    labels = np.array([[1, 2, 3]], dtype=np.uint16)
    pixels = _read_png(
        render_label_tile(labels, downsample=3, scale=2, tx=0, ty=0, mode="fill", highlight=None), "RGBA"
    )
    assert pixels.shape == (2, 5, 4)
    expected = [(*label_color(label), 110) for label in (1, 2, 2, 3, 3)]
    np.testing.assert_array_equal(pixels[0], expected)


def test_overlay_uses_first_channel_and_preserves_distinct_contours() -> None:
    first = np.tile(np.linspace(0, 1, 160), (80, 1))
    plane = np.stack((first, first[::-1, ::-1]))
    labels = np.zeros(first.shape, dtype=np.uint32)
    labels[20:40, 20:40] = 10
    labels[20:40, 55:85] = 112
    payload = render_overlay(plane, labels, low_pct=0, high_pct=100, max_side=40)
    assert payload == render_overlay(first, labels, low_pct=0, high_pct=100, max_side=40)
    pixels = _read_png(payload, "RGB")
    assert pixels.shape == (20, 40, 3)
    assert np.any(np.all(pixels == label_color(10), axis=-1))
    assert np.any(np.all(pixels == label_color(112), axis=-1))
    assert pixels[0, 1, 0] < pixels[0, -1, 0]
    assert tuple(pixels[7, 7]) == (pixels[7, 7, 0],) * 3
    assert label_color(0) == (0, 0, 0)
    assert len({label_color(label) for label in range(1, 33)}) == 32

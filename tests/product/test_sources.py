"""Offline source contracts over actual image files, not decoder substitutes."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from io import BytesIO
from pathlib import Path

import numpy as np
import pytest
import tifffile
import zarr
from PIL import Image

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ChannelRender
from bioimage_agent.render import render_image_tile
from bioimage_agent.settings import Settings
from bioimage_agent.sources import find_images, parse_ref, resolve_source
from bioimage_agent.sources.cache import save_json
from bioimage_agent.sources.idr import derive_study_key, resolve_idr


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    config = Settings(home=tmp_path, offline=True, max_plane_side=256)
    config.resolved_data_root.mkdir()
    return config


def _write_zarr(path: Path) -> np.ndarray:
    group = zarr.open_group(path, mode="w", zarr_format=2)
    base = np.arange(2 * 2 * 5 * 18 * 300, dtype=np.uint16).reshape(2, 2, 5, 18, 300)
    group.create_array("0", data=base, chunks=(1, 2, 2, 8, 24))
    group.create_array("1", data=base[..., ::2, ::2], chunks=(1, 1, 2, 5, 16))
    axes = [
        {"name": "t", "type": "time"},
        {"name": "c", "type": "channel"},
        {"name": "z", "type": "space", "unit": "millimeter"},
        {"name": "y", "type": "space", "unit": "nanometer"},
        {"name": "x", "type": "space", "unit": "micrometer"},
    ]
    datasets = [
        {"path": str(index), "coordinateTransformations": [{"type": "scale", "scale": scale}]}
        for index, scale in enumerate(((1, 1, 0.002, 250, 0.5), (1, 1, 0.002, 500, 1.0)))
    ]
    group.attrs.update(
        {
            "multiscales": [{"version": "0.4", "name": "NGFF sample", "axes": axes, "datasets": datasets}],
            "omero": {"channels": [{"label": "Nuclei", "color": "abc123", "window": {"start": 10, "end": 100}}]},
            "licence": "CC BY 4.0",
            "organism": "Test organism",
        }
    )
    return base


@pytest.mark.parametrize(
    ("ref", "canonical"),
    [
        ("idr:00062", "idr:62"),
        ("zarr:HTTPS://Example.org:443/a.zarr///", "zarr:https://example.org/a.zarr"),
        (r"file:demo\test.tiff", "file:demo/test.tiff"),
    ],
)
def test_reference_canonicalisation(ref: str, canonical: str) -> None:
    assert parse_ref(ref).canonical == canonical


@pytest.mark.parametrize(
    "ref",
    [
        "",
        "idr:",
        "idr:0",
        "idr:-1",
        "idr:+1",
        "idr:1e2",
        "file:",
        "x:y",
        "zarr:https://",
        "zarr:https://example.org/",
        "zarr:https://example.org/a?token=x",
    ],
)
def test_invalid_references(ref: str) -> None:
    with pytest.raises(BiaError) as error:
        parse_ref(ref)
    assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, "ref")


def test_confinement_and_missing(settings: Settings) -> None:
    outside = settings.home / "x.tif"
    outside.touch()
    for ref, code in [
        ("file:../x.tif", ErrorCode.SOURCE_FORBIDDEN),
        (f"file:{outside}", ErrorCode.SOURCE_FORBIDDEN),
        ("file:missing.png", ErrorCode.SOURCE_INVALID),
    ]:
        with pytest.raises(BiaError) as error:
            resolve_source(ref, settings)
        assert (error.value.code, error.value.field) == (code, "ref")


def test_symlink_escape(settings: Settings) -> None:
    outside = settings.home / "x.tif"
    outside.touch()
    link = settings.resolved_data_root / "link.tif"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation is not supported or permitted")
    with pytest.raises(BiaError) as error:
        resolve_source("file:link.tif", settings)
    assert (error.value.code, error.value.field) == (ErrorCode.SOURCE_FORBIDDEN, "ref")
    assert find_images(settings, query=None, folder=None, offset=0, limit=10) == ([], 0)


@pytest.mark.parametrize(
    "ref",
    [
        "zarr:http://example.org/a.zarr",
        "zarr:https://user:secret@example.org/a.zarr",
        "zarr:https://example.org/a.zarr",
        "zarr:https://127.0.0.1/a.zarr",
    ],
)
def test_remote_forbidden(settings: Settings, ref: str) -> None:
    with pytest.raises(BiaError) as error:
        resolve_source(ref, settings)
    assert (error.value.code, error.value.field) == (ErrorCode.SOURCE_FORBIDDEN, "ref")
    assert "secret" not in str(error.value)


@pytest.mark.parametrize("ref", ["idr:6001240", "zarr:https://idr.openmicroscopy.org/a.zarr"])
def test_offline(settings: Settings, ref: str) -> None:
    with pytest.raises(BiaError) as error:
        resolve_source(ref, settings)
    assert (error.value.code, error.value.message) == (ErrorCode.SOURCE_UNREACHABLE, "offline mode")


def test_ome_zarr_metadata_and_reads(settings: Settings) -> None:
    path = settings.resolved_data_root / "volume.zarr"
    base = _write_zarr(path)
    with closing(resolve_source(f"file:{path}", settings)) as source:
        assert source.ref == "file:volume.zarr"
        metadata = source.metadata()
        assert (metadata.name, metadata.original_axes, metadata.dtype) == ("NGFF sample", "tczyx", "uint16")
        assert (metadata.size_t, metadata.size_c, metadata.size_z, metadata.size_y, metadata.size_x) == base.shape
        assert [level.downsample for level in metadata.levels] == [1, 2]
        assert metadata.channels[0].model_dump() == {
            "index": 0,
            "name": "Nuclei",
            "color": "#ABC123",
            "window": (10, 100),
        }
        assert (metadata.channels[1].name, metadata.channels[1].color) == ("C1", "#FF3EA5")
        assert metadata.pixel_size is not None
        assert (metadata.pixel_size.x, metadata.pixel_size.y, metadata.pixel_size.z) == (0.5, 0.25, 2.0)
        assert (metadata.licence, metadata.organism) == ("CC BY 4.0", "Test organism")
        np.testing.assert_array_equal(source.read_plane(1, 1, 3, 1), base[1, 1, 3, ::2, ::2])
        np.testing.assert_array_equal(source.read_plane(0, 0, "max", 1), base[0, 0, :, ::2, ::2].max(axis=0))
        np.testing.assert_array_equal(source.read_region(1, 1, 0, 0, -5, 12, 21, 309), base[1, 1, 0, :12, 21:])
        with ThreadPoolExecutor(max_workers=2) as pool:
            planes = list(pool.map(lambda index: source.read_plane(0, 0, index, 1), (0, 4)))
        np.testing.assert_array_equal(planes[0], base[0, 0, 0, ::2, ::2])
        np.testing.assert_array_equal(planes[1], base[0, 0, 4, ::2, ::2])
        with pytest.raises(BiaError) as error:
            source.read_plane(0, 0, 0, 0)
        assert (error.value.code, error.value.field) == (ErrorCode.INPUT_TOO_LARGE, "plane.level")
        assert "level 1" in (error.value.recovery or "")
        for indices, axis in [((2, 0, 0, 1), "t"), ((0, -1, 0, 1), "c"), ((0, 0, 5, 1), "z"), ((0, 0, 0, 2), "level")]:
            with pytest.raises(BiaError) as error:
                source.read_plane(*indices)
            assert (error.value.code, error.value.field) == (ErrorCode.INVALID_ARGUMENT, f"plane.{axis}")
        with pytest.raises(BiaError) as error:
            source.read_region(0, 0, 0, 1, 6, 4, 0, 1)
        assert error.value.code is ErrorCode.INVALID_ARGUMENT


def test_ome_tiff(settings: Settings) -> None:
    data = np.arange(3 * 20 * 28, dtype=np.uint16).reshape(3, 20, 28)
    path = settings.resolved_data_root / "test.ome.tiff"
    tifffile.imwrite(
        path,
        data,
        ome=True,
        photometric="minisblack",
        rowsperstrip=5,
        metadata={
            "axes": "ZYX",
            "Name": "Test OME image",
            "PhysicalSizeX": 500,
            "PhysicalSizeXUnit": "nm",
            "PhysicalSizeY": 0.75,
            "PhysicalSizeYUnit": "µm",
            "PhysicalSizeZ": 0.002,
            "PhysicalSizeZUnit": "mm",
        },
    )
    with closing(resolve_source("file:test.ome.tiff", settings)) as source:
        metadata = source.metadata()
        assert (metadata.name, metadata.format, metadata.original_axes) == ("Test OME image", "ome-tiff", "zyx")
        assert metadata.pixel_size is not None
        assert (metadata.pixel_size.x, metadata.pixel_size.y, metadata.pixel_size.z) == (0.5, 0.75, 2.0)
        assert metadata.channels[0].color == "#FFFFFF"
        np.testing.assert_array_equal(source.read_region(0, 0, 1, 0, 3, 12, 4, 15), data[1, 3:12, 4:15])
        np.testing.assert_array_equal(source.read_plane(0, 0, "max", 0), data.max(axis=0))


def test_rgb_png(settings: Settings) -> None:
    rgb = np.arange(10 * 11 * 3, dtype=np.uint8).reshape(10, 11, 3)
    Image.fromarray(rgb).save(settings.resolved_data_root / "RGB.png")
    with closing(resolve_source("file:RGB.png", settings)) as source:
        metadata = source.metadata()
        assert (metadata.size_c, metadata.original_axes, metadata.pixel_size) == (3, "yxc", None)
        np.testing.assert_array_equal(source.read_plane(0, 2, 0, 0), rgb[..., 2])
        tile = render_image_tile(
            source, t=0, z=0, scale=1, tx=0, ty=0, channels=[ChannelRender(index=2, color="#FFFFFF", low=0, high=255)]
        )
        with Image.open(BytesIO(tile)) as image:
            np.testing.assert_array_equal(np.array(image)[..., 0], rgb[..., 2])


def test_tiff_pyramid(settings: Settings) -> None:
    base = np.arange(32 * 40, dtype=np.uint16).reshape(32, 40)
    reduced = base[::2, ::2]
    path = settings.resolved_data_root / "pyramid.tif"
    with tifffile.TiffWriter(path) as writer:
        writer.write(base, subifds=1, photometric="minisblack")
        writer.write(reduced, subfiletype=1, photometric="minisblack")
    with closing(resolve_source("file:pyramid.tif", settings)) as source:
        assert [level.downsample for level in source.metadata().levels] == [1, 2]
        np.testing.assert_array_equal(source.read_plane(0, 0, 0, 1), reduced)


def test_listing(settings: Settings) -> None:
    root = settings.resolved_data_root
    _write_zarr(root / "z.zarr")
    (root / "invalid.zarr").mkdir()
    (root / "Nested" / "Deep").mkdir(parents=True)
    (root / "Nested" / "Deep" / "ignore.png").touch()
    (root / "Nested" / "A.tif").touch()
    Image.new("L", (3, 3)).save(root / "b.png")
    page, total = find_images(settings, query=None, folder=None, offset=1, limit=1)
    assert (total, [item.ref for item in page]) == (3, ["file:b.png"])
    page, total = find_images(settings, query="nested/a", folder=None, offset=0, limit=10)
    assert (total, [item.ref for item in page]) == (1, ["file:Nested/A.tif"])
    page, total = find_images(settings, query="file:z.zarr", folder=None, offset=0, limit=10)
    assert (total, [item.name for item in page]) == (1, ["NGFF sample"])
    page, total = find_images(settings, query=None, folder="Nested", offset=0, limit=10)
    assert (total, [item.name for item in page]) == (2, ["A.tif", "ignore.png"])


@pytest.mark.parametrize(
    ("payload", "study"),
    [
        ({"data": {"dataset": {"Name": "idr0062-blin-nuclearsegmentation/experimentA"}}}, "idr0062A"),
        ({"data": {"Screen": {"Name": "IDR0042-example/screenC"}}}, "idr0042C"),
        ({"Name": "image", "Parents": [{"Name": "experimentD"}, {"Name": "idr0582-example"}]}, "idr0582D"),
        ({"Name": "image"}, None),
    ],
)
def test_idr_study_derivation(payload: object, study: str | None) -> None:
    assert derive_study_key(payload) == study


def test_cached_idr_mapping(settings: Settings) -> None:
    save_json(
        settings.resolved_cache_dir / "sources" / "idr-55.json",
        {
            "study": "idr0062A",
            "api": {"data": {"Name": "An image"}, "annotations": [["License", "CC0"]]},
        },
    )
    url, details = resolve_idr(parse_ref("idr:55"), settings)
    assert url.endswith("/idr0062A/55.zarr")
    assert details == {"study": "idr0062A", "name": "An image", "licence": "CC0"}


def test_idr_study_from_the_webclient_image_record(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    # The live JSON API record of 6001240 names no container; imgData does (2026-12-10).
    import bioimage_agent.sources.idr as idr

    responses = {
        "https://idr.openmicroscopy.org/api/v0/m/images/6001240/": {"data": {"Name": "B1_C1.tif"}},
        "https://idr.openmicroscopy.org/webclient/imgData/6001240/": {
            "meta": {"imageName": "B1_C1.tif", "projectName": "idr0062-blin-nuclearsegmentation/experimentA"}
        },
    }
    requested: list[str] = []

    def fake_get_json(url: str, *, missing_ok: bool = False) -> object:
        requested.append(url)
        return responses[url]

    monkeypatch.setattr(idr, "get_json", fake_get_json)
    url, details = resolve_idr(parse_ref("idr:6001240"), settings.model_copy(update={"offline": False}))
    assert url == "https://livingobjects.ebi.ac.uk/idr/zarr/v0.4/idr0062A/6001240.zarr"
    assert details["study"] == "idr0062A" and details["name"] == "B1_C1.tif"
    assert requested == list(responses)

"""Vendor microscope files through ``bioio`` (task_0014, ``sources.microscope``).

Zeiss CZI, Nikon ND2 and Leica LIF are decoded by the native ``bioio`` readers
(``bioio-czi``, ``bioio-nd2``, ``bioio-lif``). Olympus/Evident OIR and cellSens
VSI are decoded by Bio-Formats through ``bioio-bioformats``; Bio-Formats runs in
a Java virtual machine started once per process:

* Java comes from ``JAVA_HOME`` or the first ``java`` on ``PATH`` (Java 11 or
  newer). Nothing is downloaded: without Java an OIR or VSI file fails with
  ``READER_UNAVAILABLE`` and the install hint, while every other format keeps
  working.
* The Bio-Formats JAR (``ome:formats-gpl`` :data:`BIOFORMATS_VERSION`, GPL) is
  resolved once from Maven Central and the OME artifact repository into
  ``<cache_dir>/bioformats`` and reused offline afterwards.

The first scene (series) of a file is read; arrays are 5-D ``(t, c, z, y, x)``
with one plane per chunk, so the shared :class:`ArraySource` enforces the same
plane-size limits as every other source. The readers are an optional extra
(``uv sync --extra microscope``); without it these formats fail with
``READER_UNAVAILABLE`` instead of breaking the product.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import ChannelInfo, ImageFormat, ImageMetadata, PixelSize
from bioimage_agent.settings import Settings

from .array_source import PALETTE, ArrayLevel, ArraySource, default_channel, level_info

__all__ = [
    "BIOFORMATS_FORMATS",
    "BIOFORMATS_VERSION",
    "JAVA_HINT",
    "NATIVE_READERS",
    "find_java_home",
    "open_microscope",
    "well_id",
]

logger = logging.getLogger(__name__)

NATIVE_READERS: dict[str, str] = {"czi": "bioio_czi", "nd2": "bioio_nd2", "lif": "bioio_lif"}
BIOFORMATS_FORMATS = frozenset({"oir", "vsi"})
BIOFORMATS_VERSION = "8.5.0"
OME_MAVEN = "https://artifacts.openmicroscopy.org/artifactory/maven/"
VENDOR_NAMES: dict[str, str] = {
    "czi": "Zeiss CZI",
    "nd2": "Nikon ND2",
    "lif": "Leica LIF",
    "oir": "Olympus OIR",
    "vsi": "Olympus cellSens VSI",
}
EXTRA_HINT = "Install the microscope readers: uv sync --extra microscope (or pip install 'bioimage-agent[microscope]')."
JAVA_HINT = (
    "Olympus OIR and VSI files are read by Bio-Formats, which needs a Java runtime 11 or newer: install one "
    "(for example Eclipse Temurin 21 from https://adoptium.net) and set JAVA_HOME or put java on PATH, then "
    "restart the server. Zeiss CZI, Nikon ND2, Leica LIF and the other formats work without Java."
)
_JAVA_TIMEOUT_S = 20.0
_CZI_CHANNEL_ID = re.compile(r"^Channel:\d+(:\d+)?$")

# The vendor readers log a traceback for every optional metadata field a file lacks
# (stage position, binning, camera); those are expected and not product errors.
for _name in ("bioio", "bioio_base", "bioio_czi", "bioio_nd2", "bioio_lif", "bioio_bioformats", "jgo", "scyjava"):
    logging.getLogger(_name).setLevel(logging.CRITICAL)

_jvm_lock = threading.Lock()


def well_id(row: object, column: object) -> str | None:
    """``E01`` from a row (letter or 1-based number) and a 1-based column; ``None`` when not a plate well."""
    if row is None or column is None:
        return None
    text_row = str(row).strip().upper()
    if text_row.isdigit():
        number = int(text_row)
        text_row = chr(ord("A") + number - 1) if 1 <= number <= 16 else ""
    try:
        col = int(str(column).strip())
    except ValueError:
        return None
    if len(text_row) != 1 or not "A" <= text_row <= "P" or not 1 <= col <= 24:
        return None
    return f"{text_row}{col:02d}"


def find_java_home(env: dict[str, str] | None = None) -> Path | None:
    """The Java home Bio-Formats uses: ``JAVA_HOME`` when it holds a JVM, else the first ``java`` on ``PATH``.

    The ``java`` launcher on ``PATH`` may be a shim (Oracle's ``javapath``), so its
    real home is asked from the launcher itself (``java.home`` property).
    """
    env = dict(os.environ if env is None else env)
    home = env.get("JAVA_HOME")
    if home and _jvm_library(Path(home)) is not None:
        return Path(home)
    java = shutil.which("java", path=env.get("PATH"))
    if java is None:
        return None
    try:
        probe = subprocess.run(  # noqa: S603 - fixed arguments, launcher found on PATH
            [java, "-XshowSettings:properties", "-version"],
            capture_output=True,
            text=True,
            timeout=_JAVA_TIMEOUT_S,
            env=env,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"^\s*java\.home\s*=\s*(.+?)\s*$", probe.stderr + probe.stdout, re.MULTILINE)
    if match is None:
        return None
    candidate = Path(match.group(1))
    return candidate if _jvm_library(candidate) is not None else None


def _jvm_library(home: Path) -> Path | None:
    for relative in ("bin/server/jvm.dll", "lib/server/libjvm.so", "lib/server/libjvm.dylib", "jre/bin/server/jvm.dll"):
        candidate = home / relative
        if candidate.is_file():
            return candidate
    return None


def _reader_unavailable(message: str, recovery: str) -> BiaError:
    return BiaError(ErrorCode.READER_UNAVAILABLE, message, field="ref", recovery=recovery)


def _start_bioformats(settings: Settings) -> None:
    """Start the JVM with the pinned Bio-Formats once per process (the JVM cannot restart)."""
    try:
        import scyjava
    except ImportError:
        raise _reader_unavailable("The Bio-Formats bridge (scyjava) is not installed.", EXTRA_HINT) from None
    with _jvm_lock:
        if scyjava.jvm_started():
            return
        home = find_java_home()
        if home is None:
            raise _reader_unavailable("No Java runtime found for Bio-Formats (OIR, VSI).", JAVA_HINT)
        os.environ["JAVA_HOME"] = str(home)
        bin_dir = str(home / "bin")
        if not os.environ.get("PATH", "").startswith(bin_dir):
            # jgo locates java on PATH; a launcher shim first on PATH would hide the real home.
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")
        scyjava.config.set_java_constraints(fetch="never")
        scyjava.config.set_cache_dir(settings.resolved_cache_dir / "bioformats")
        scyjava.config.add_repositories({"ome.releases": OME_MAVEN})
        endpoint = f"ome:formats-gpl:{BIOFORMATS_VERSION}"
        if endpoint not in scyjava.config.endpoints:
            scyjava.config.endpoints.insert(0, endpoint)
        try:
            scyjava.start_jvm(["-Xmx1g", "-Djava.awt.headless=true"])
        except Exception as exc:  # resolver, network or JVM start failure
            logger.warning("Bio-Formats start failed: %s", exc)
            raise _reader_unavailable(
                f"Bio-Formats {BIOFORMATS_VERSION} could not start: {type(exc).__name__}: {str(exc)[:200]}",
                "The JAR is fetched once from Maven Central and artifacts.openmicroscopy.org into "
                f"{settings.resolved_cache_dir / 'bioformats'}; connect to the network once, or check the Java "
                "installation.",
            ) from None
        logger.info("Bio-Formats %s started on Java at %s", BIOFORMATS_VERSION, home)


@dataclass
class _Reader:
    name: str
    version: str
    factory: Any


def _reader(image_format: str, settings: Settings) -> _Reader:
    from importlib.metadata import PackageNotFoundError, version

    module_name = "bioio_bioformats" if image_format in BIOFORMATS_FORMATS else NATIVE_READERS[image_format]
    try:
        module = __import__(module_name)
        import bioio  # noqa: F401 - the BioImage front end
    except ImportError:
        raise _reader_unavailable(
            f"The {VENDOR_NAMES[image_format]} reader ({module_name.replace('_', '-')}) is not installed.",
            EXTRA_HINT,
        ) from None
    if image_format in BIOFORMATS_FORMATS:
        _start_bioformats(settings)
    package = module_name.replace("_", "-")
    try:
        package_version = version(package)
    except PackageNotFoundError:
        package_version = "unknown"
    if image_format in BIOFORMATS_FORMATS:
        package_version = f"{package_version}, Bio-Formats {BIOFORMATS_VERSION}"
    return _Reader(package, package_version, module.Reader)


class _PlaneArray:
    """A dask (t, c, z, y, x) array addressed one plane per chunk."""

    def __init__(self, data: Any) -> None:
        self._data = data
        self.shape = tuple(int(size) for size in data.shape)
        self.dtype = np.dtype(data.dtype)
        self.chunks = (1, 1, 1, self.shape[3], self.shape[4])

    def __getitem__(self, selection: tuple[slice, ...]) -> np.ndarray:
        return np.asarray(self._data[selection].compute(scheduler="synchronous"))


def _czi_channels(image: Any) -> list[tuple[str | None, str | None]]:
    """(name, #RRGGBB) per channel from the CZI XML display settings (bioio-czi reports channel IDs)."""
    try:
        root = image.metadata
        found: list[tuple[str | None, str | None]] = []
        display = {
            node.get("Id"): node for node in root.findall(".//DisplaySetting/Channels/Channel") if node.get("Id")
        }
        for node in root.findall(".//Information/Image/Dimensions/Channels/Channel"):
            shown = display.get(node.get("Id"))
            name = (shown.get("Name") if shown is not None else None) or node.get("Name") or node.findtext("Fluor")
            argb = node.findtext("Color") or (shown.findtext("Color") if shown is not None else None)
            color = f"#{argb[-6:]}" if argb and re.fullmatch(r"#[0-9A-Fa-f]{8}", argb) else None
            found.append((name, color))
        return found
    except Exception:  # metadata is optional; names fall back to the reader's
        return []


def _channels(image: Any, image_format: str, count: int) -> list[ChannelInfo]:
    channels = [default_channel(index, count) for index in range(count)]
    try:
        names = [str(name) for name in (image.channel_names or [])]
    except Exception:
        names = []
    extra = _czi_channels(image) if image_format == "czi" else []
    for index, channel in enumerate(channels):
        name = names[index].strip() if index < len(names) else ""
        if index < len(extra) and (not name or _CZI_CHANNEL_ID.match(name)):
            name = (extra[index][0] or "").strip() or name
        if name:
            channel.name = name
        if index < len(extra) and extra[index][1] and count > 1:
            color = extra[index][1].upper()
            channel.color = color if color not in {"#000000"} else PALETTE[index % len(PALETTE)]
    return channels


def _size(value: object) -> float | None:
    try:
        size = abs(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return size if np.isfinite(size) and size > 0 else None


def _well(image: Any) -> str | None:
    try:
        meta = image.standard_metadata
        return well_id(meta.row, meta.column)
    except Exception:
        return None


def open_microscope(path: Path, ref: str, settings: Settings, image_format: ImageFormat) -> ArraySource:
    """Open the first scene of a vendor file; ``READER_UNAVAILABLE`` when its reader cannot run."""
    reader = _reader(image_format, settings)
    from bioio import BioImage

    try:
        image = BioImage(path, reader=reader.factory)
        if image.scenes:
            image.set_scene(image.scenes[0])
        data = image.get_image_dask_data("TCZYX")
        array = _PlaneArray(data)
        base = ArrayLevel(array, "tczyx")
        sizes = image.physical_pixel_sizes
        x, y, z = _size(sizes.X), _size(sizes.Y), _size(sizes.Z)
        pixel_size = PixelSize(x=x, y=y, z=z if base.size("z") > 1 else None) if x and y else None
        dims = getattr(image.dims, "order", "TCZYX")
        metadata = ImageMetadata(
            ref=ref,
            name=path.name,
            source="file",
            format=image_format,
            original_axes=str(dims).lower(),
            size_t=base.size("t"),
            size_c=base.size("c"),
            size_z=base.size("z"),
            size_y=base.size("y"),
            size_x=base.size("x"),
            dtype=array.dtype.name,
            levels=level_info([base]),
            channels=_channels(image, image_format, base.size("c")),
            pixel_size=pixel_size,
            url=str(path),
            well=_well(image),
            reader=f"{reader.name} {reader.version}",
        )
    except BiaError:
        raise
    except Exception as exc:
        logger.info("cannot read %s with %s: %s", path, reader.name, exc)
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{VENDOR_NAMES[image_format]} file could not be read by {reader.name}: {type(exc).__name__}.",
            field="ref",
            recovery="Check that the file is complete; companion folders (VSI) must sit beside the file.",
        ) from None
    return ArraySource(settings, metadata, [base])

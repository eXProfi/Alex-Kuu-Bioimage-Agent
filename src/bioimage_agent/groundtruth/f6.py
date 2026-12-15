"""Fixture F6 (task_0013): public nuclei z-stacks for the best-focus check.

BBBC006 v1 (CC0, Broad Bioimage Benchmark Collection) stores one ZIP archive per
focal plane (``z_00`` … ``z_33``, 2 µm apart), each about 800 MB. F6 reads only
the Hoechst (``w1``) image of five pinned fields out of every plane archive with
HTTP range requests (the same reader as the ground-truth sets), checks every
member against its committed size and SHA-256 and writes each field losslessly
as one ``stacks/<name>.ome.tif`` (axes ZYX, 34 planes). The pixel size written
is derived from the dataset page (6.45 µm camera pixel, 20x objective, 2x
binning → 0.645 µm; 2 µm between planes).

The dataset documents z = 16 as the laser-autofocus optimum and z = 11–23 as
in focus by expert review; ``documented_focus`` in the pin file records this.
Hosts are fixed in ``f6_bbbc006.json``, never taken from user input.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import ssl
import zipfile
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any, Final

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.types import GroundTruthInfo
from ..settings import Settings
from . import _RangeFile

__all__ = ["STACK_FOLDER", "f6_info", "fetch_f6"]

PIN_FILE: Final = "f6_bbbc006.json"
STACK_FOLDER: Final = "stacks"
SOURCES_FILE: Final = "SOURCES.txt"
_TIMEOUT_S: Final = 120.0
_BUFFER_BYTES: Final = 512 * 1024  # one member is about 0.5 MB; the archives are about 800 MB each
_MAX_MEMBER_BYTES: Final = 8 * 1024 * 1024

Progress = Callable[[str], None]


@cache
def _pins() -> dict[str, Any]:
    return json.loads(Path(__file__).with_name(PIN_FILE).read_text(encoding="utf-8"))


def _root(settings: Settings) -> Path:
    return settings.resolved_data_root / _pins()["directory"]


def _stack_file(field: dict[str, Any]) -> str:
    return f"{STACK_FOLDER}/{field['name']}.ome.tif"


def f6_info(settings: Settings) -> GroundTruthInfo:
    """Presence of the five stacks under the data root."""
    pins = _pins()
    root = _root(settings)
    fields = pins["fields"]
    present = sum(1 for field in fields if (root / _stack_file(field)).is_file())
    return GroundTruthInfo(
        id=pins["id"],
        name=pins["name"],
        description=f"{pins['description']}. Documented focus: {pins['documented_focus']}.",
        licence=pins["licence"],
        citation=pins["citation"],
        source=pins["page"],
        images=len(fields),
        present=present,
        ready=present == len(fields),
        directory=str(root),
        refs=[f"file:{pins['directory']}/{_stack_file(field)}" for field in fields],
        fetch_command=f"bia fixtures fetch {pins['id']}",
    )


def fetch_f6(settings: Settings, progress: Progress | None = None) -> GroundTruthInfo:
    """Download and verify missing stacks; ``SOURCE_UNREACHABLE`` offline or on network failure."""
    report = progress or (lambda _text: None)
    pins = _pins()
    root = _root(settings)
    missing = [field for field in pins["fields"] if not (root / _stack_file(field)).is_file()]
    if not missing:
        report("f6: all z-stacks present")
        return f6_info(settings)
    if settings.offline:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            f"{len(missing)} F6 z-stacks are missing and the server runs in offline mode.",
            field="fixture",
            recovery="Unset BIA_OFFLINE and repeat.",
        )
    import httpx  # loaded on use
    import truststore

    planes: dict[str, list[np.ndarray]] = {field["name"]: [] for field in missing}
    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        with httpx.Client(verify=context, timeout=_TIMEOUT_S, follow_redirects=False) as client:
            for z, archive in enumerate(pins["archives"]):
                report(f"f6: plane {z + 1}/{len(pins['archives'])}: reading {len(missing)} images from {archive}")
                with zipfile.ZipFile(io.BufferedReader(_RangeFile(client, archive), _BUFFER_BYTES)) as bundle:
                    for field in missing:
                        planes[field["name"]].append(_read_plane(bundle, field["planes"][z]))
    except httpx.HTTPError as exc:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            f"Downloading F6 failed: {type(exc).__name__}: {exc}",
            field="fixture",
            recovery="Check the network connection and repeat.",
        ) from exc
    for field in missing:
        _write_stack(root / _stack_file(field), field["name"], np.stack(planes[field["name"]]), pins)
        report(f"f6: {_stack_file(field)} written ({len(pins['archives'])} verified planes)")
    _write_text(root / SOURCES_FILE, _sources_text(pins))
    return f6_info(settings)


def _read_plane(bundle: zipfile.ZipFile, pin: dict[str, Any]) -> np.ndarray:
    import tifffile

    try:
        entry = bundle.getinfo(pin["member"])
    except KeyError:
        raise BiaError(
            ErrorCode.SOURCE_INVALID, f"The archive has no member {pin['member']}.", field="fixture"
        ) from None
    if entry.file_size != pin["bytes"] or entry.file_size > _MAX_MEMBER_BYTES:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{pin['member']} has {entry.file_size} bytes; the pin says {pin['bytes']}.",
            field="fixture",
        )
    data = bundle.read(entry)
    if len(data) != pin["bytes"] or hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{pin['member']} does not match its SHA-256 pin; nothing was written.",
            field="fixture",
            recovery="The upstream archive changed; report it instead of replacing the pin.",
        )
    plane = tifffile.imread(io.BytesIO(data))
    if plane.ndim != 2:
        raise BiaError(ErrorCode.SOURCE_INVALID, f"{pin['member']} is not a single 2-D plane.", field="fixture")
    return plane


def _write_stack(target: Path, name: str, stack: np.ndarray, pins: dict[str, Any]) -> None:
    import tifffile

    size = pins["pixel_size_um"]
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.part")
    try:
        tifffile.imwrite(
            partial,
            stack,
            ome=True,
            photometric="minisblack",
            metadata={
                "axes": "ZYX",
                "Name": name,
                "PhysicalSizeX": size["x"],
                "PhysicalSizeXUnit": "µm",
                "PhysicalSizeY": size["y"],
                "PhysicalSizeYUnit": "µm",
                "PhysicalSizeZ": size["z"],
                "PhysicalSizeZUnit": "µm",
                "Channel": {"Name": [pins["channel"]]},
            },
        )
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def _sources_text(pins: dict[str, Any]) -> str:
    lines = [
        "Fixture F6 (bia fixtures fetch f6)",
        "",
        f"{STACK_FOLDER}/: {pins['name']}",
        f"  licence: {pins['licence']}",
        f"  citation: {pins['citation']}",
        f"  source: {pins['page']} ({len(pins['archives'])} plane archives; every member SHA-256 pinned)",
        f"  selection: {pins['selection']}",
        f"  documented focus: {pins['documented_focus']}",
        "  pixel size: 0.645 um derived from the page (6.45 um camera pixel, 20x, 2x binning); 2 um between planes",
    ]
    return "\n".join(lines) + "\n"


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.{secrets.token_hex(4)}.part")
    try:
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)

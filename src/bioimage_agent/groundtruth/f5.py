"""Fixture F5 (task_0014): a public 96-well plate with conditions and one sample per vendor format.

* **Plate** — BBBC013 v1 (CC BY 3.0, Ilya Ravkin): U2OS cells with FKHR-EGFP,
  4 replicate rows of 9-point dose curves of Wortmannin (rows A–D, nM) and
  LY294002 (rows E–H, µM). The pinned BMP archive is downloaded once, checked
  against its size and SHA-256 and every member against its own pin; the two
  channel files of a well (``Channel1-NN-R-CC.BMP`` = FKHR-EGFP,
  ``Channel2-…`` = DNA) are stored losslessly as one two-channel OME-TIFF
  ``plate/BBBC013-NN-R-CC.ome.tif`` with the channel names (the file names
  keep the instrument's well pattern; no pixel size is published).
* **Layout** — ``layout.csv`` (``well,condition,compound,concentration,unit,replicate``)
  is derived from the pinned published plate map ``BBBC013_v1_platemap_all.txt``:
  dose 0 → condition ``No drug``; otherwise ``<compound> <dose> <unit>``;
  replicate = row within the drug's four rows.
* **Vendor samples** — one public file per format (CZI, ND2, LIF, OIR, VSI with
  its companion folder) from ``downloads.openmicroscopy.org`` (CC BY 4.0
  each), size and SHA-256 pinned, stored under ``vendor/<format>/``.
  ``SOURCES.txt`` records licence, credit and source of every file.

Hosts are fixed in ``f5_plate.json``, never taken from user input.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import secrets
import ssl
import zipfile
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any, Final

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken
from ..domain.types import FixtureFile, PlateFixtureInfo
from ..settings import Settings

__all__ = ["PLATE_FOLDER", "f5_info", "fetch_f5", "layout_rows", "plate_download_bytes", "plate_ready"]

PIN_FILE: Final = "f5_plate.json"
PLATE_FOLDER: Final = "plate"
LAYOUT_FILE: Final = "layout.csv"
SOURCES_FILE: Final = "SOURCES.txt"
_TIMEOUT_S: Final = 120.0
_MEMBER = re.compile(r"Channel(?P<channel>[12])-(?P<index>\d{2})-(?P<row>[A-H])-(?P<col>\d{2})\.BMP$")
# Published plate map: rows A–D Wortmannin in nM, rows E–H LY294002 in µM.
_DRUGS: Final = (("Wortmannin", "nM", "ABCD"), ("LY294002", "µM", "EFGH"))

Progress = Callable[[str], None]
Received = Callable[[int], None]  # bytes received so far by the current fetch


@cache
def _pins() -> dict[str, Any]:
    return json.loads(Path(__file__).with_name(PIN_FILE).read_text(encoding="utf-8"))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _root(settings: Settings) -> Path:
    return settings.resolved_data_root / _pins()["directory"]


def _plate_files(pins: dict[str, Any]) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """Output file name → (channel 1 pin, channel 2 pin)."""
    pairs: dict[str, dict[str, dict[str, Any]]] = {}
    for member in pins["plate"]["members"]:
        match = _MEMBER.search(member["member"])
        if match is None:
            raise BiaError(ErrorCode.INTERNAL, f"Unexpected F5 member {member['member']}.")
        name = f"BBBC013-{match['index']}-{match['row']}-{match['col']}.ome.tif"
        pairs.setdefault(name, {})[match["channel"]] = member
    return {name: (pair["1"], pair["2"]) for name, pair in sorted(pairs.items())}


def layout_rows(platemap: str) -> list[tuple[str, str, str, str, str, int]]:
    """Layout CSV rows (legend order) from the published plate map text."""
    values = [line.strip() for line in platemap.splitlines()[1:] if line.strip()]
    if len(values) != 96:
        raise BiaError(ErrorCode.SOURCE_INVALID, f"The BBBC013 plate map has {len(values)} doses, not 96.")
    rows: list[tuple[str, str, str, str, str, int, float]] = []
    for index, text in enumerate(values):
        row, column = "ABCDEFGH"[index // 12], index % 12 + 1
        dose = float(text)
        compound, unit, block = next(d for d in _DRUGS if row in d[2])
        replicate = block.index(row) + 1
        well = f"{row}{column:02d}"
        if dose == 0:
            rows.append((well, "No drug", "", "0", "", replicate, -1.0))
        else:
            rows.append((well, f"{compound} {dose:g} {unit}", compound, f"{dose:g}", unit, replicate, dose))
    drug_order = {"": 0, "Wortmannin": 1, "LY294002": 2}
    rows.sort(key=lambda r: (drug_order[r[2]], r[6], r[0]))
    return [r[:6] for r in rows]


def f5_info(settings: Settings) -> PlateFixtureInfo:
    pins = _pins()
    root = _root(settings)
    plate = pins["plate"]
    present = sum(1 for name in _plate_files(pins) if (root / PLATE_FOLDER / name).is_file())
    samples = [
        FixtureFile(
            format=s["format"],
            ref=f"file:{pins['directory']}/vendor/{s['file']}",
            licence=s["licence"],
            credit=s["credit"],
            source=s["source"],
            present=_size(root / "vendor" / s["file"]) == s["bytes"],
        )
        for s in pins["samples"]
    ]
    expected = len(_plate_files(pins))
    return PlateFixtureInfo(
        name=plate["name"],
        licence=plate["licence"],
        citation=plate["citation"],
        source=plate["page"],
        directory=str(root),
        plate_folder=f"{pins['directory']}/{PLATE_FOLDER}",
        plate_images=present,
        plate_expected=expected,
        layout_csv=f"{pins['directory']}/{LAYOUT_FILE}",
        samples=samples,
        ready=present == expected and (root / LAYOUT_FILE).is_file() and all(s.present for s in samples),
    )


def plate_download_bytes() -> int:
    """Bytes of the pinned plate archive and plate map: what fetching the plate alone downloads."""
    plate = _pins()["plate"]
    return int(plate["archive_bytes"]) + int(plate["platemap_bytes"])


def plate_ready(settings: Settings) -> bool:
    """Every plate image and the layout CSV are present (the vendor samples are not needed)."""
    info = f5_info(settings)
    return info.plate_images == info.plate_expected and (_root(settings) / LAYOUT_FILE).is_file()


def fetch_f5(
    settings: Settings,
    progress: Progress | None = None,
    *,
    samples: bool = True,
    cancel: CancelToken | None = None,
    received: Received | None = None,
) -> PlateFixtureInfo:
    """Download and verify everything missing; ``SOURCE_UNREACHABLE`` offline or on network failure.

    ``samples=False`` fetches only the plate and its layout. ``cancel`` is checked
    between download blocks and converted images (``CANCELLED``; verified files
    are kept). ``received`` gets the bytes received so far by this call.
    """
    report = progress or (lambda _text: None)
    pins = _pins()
    root = _root(settings)
    info = f5_info(settings)
    if info.ready or (not samples and plate_ready(settings)):
        report("f5: plate, layout and vendor samples present" if samples else "f5: plate and layout present")
        return info
    token = cancel or CancelToken()
    done = 0  # bytes of the downloads finished by this call

    def download(client: Any, url: str, size: int, digest: str) -> bytes:
        nonlocal done

        def block(count: int) -> None:
            if received is not None:
                received(done + count)

        data = _download(client, url, size, digest, token, block)
        done += len(data)
        return data

    if settings.offline:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            "F5 files are missing and the server runs in offline mode.",
            field="fixture",
            recovery="Unset BIA_OFFLINE and repeat.",
        )
    import httpx
    import truststore

    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        with httpx.Client(verify=context, timeout=_TIMEOUT_S, follow_redirects=False) as client:
            plate = pins["plate"]
            if info.plate_images < info.plate_expected or not (root / LAYOUT_FILE).is_file():
                platemap = download(client, plate["platemap"], plate["platemap_bytes"], plate["platemap_sha256"])
                _write(root / LAYOUT_FILE, _layout_csv(platemap.decode("ascii")))
                report(f"f5: {LAYOUT_FILE} written from the published plate map")
            if info.plate_images < info.plate_expected:
                report(f"f5: downloading {plate['archive']} ({plate['archive_bytes']} bytes)")
                archive = download(client, plate["archive"], plate["archive_bytes"], plate["archive_sha256"])
                _convert_plate(archive, pins, root / PLATE_FOLDER, report, token)
            for sample in pins["samples"] if samples else ():
                target = root / "vendor" / sample["file"]
                if _size(target) == sample["bytes"] and _sha256(target.read_bytes()) == sample["sha256"]:
                    continue
                report(f"f5: downloading {sample['format']} sample {sample['file']}")
                _write_bytes(target, download(client, sample["url"], sample["bytes"], sample["sha256"]))
    except httpx.HTTPError as exc:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            f"Downloading F5 failed: {type(exc).__name__}: {exc}",
            field="fixture",
            recovery="Check the network connection and repeat; verified files are kept.",
        ) from exc
    _write(root / SOURCES_FILE, _sources_text(pins))
    return f5_info(settings)


def _download(
    client: Any, url: str, size: int, digest: str, cancel: CancelToken, received: Callable[[int], None]
) -> bytes:
    data = bytearray()
    with client.stream("GET", url) as response:
        response.raise_for_status()
        for block in response.iter_bytes(1 << 20):
            cancel.raise_if_cancelled()
            data.extend(block)
            received(len(data))
            if len(data) > size:
                break
    if len(data) != size or _sha256(bytes(data)) != digest:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{url} does not match its size and SHA-256 pin; nothing was written.",
            field="fixture",
            recovery="The upstream file changed; report it instead of replacing the pin.",
        )
    return bytes(data)


def _convert_plate(archive: bytes, pins: dict[str, Any], folder: Path, report: Progress, cancel: CancelToken) -> None:
    import tifffile
    from PIL import Image

    channels = pins["plate"]["channels"]
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        for name, members in _plate_files(pins).items():
            cancel.raise_if_cancelled()
            target = folder / name
            if target.is_file():
                continue
            planes = []
            for member in members:
                data = bundle.read(member["member"])
                if len(data) != member["bytes"] or _sha256(data) != member["sha256"]:
                    raise BiaError(
                        ErrorCode.SOURCE_INVALID, f"{member['member']} does not match its SHA-256 pin.", field="fixture"
                    )
                with Image.open(io.BytesIO(data)) as image:
                    planes.append(np.asarray(image.convert("L")))
            stack = np.stack(planes)
            folder.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.part")
            try:
                tifffile.imwrite(
                    partial,
                    stack,
                    ome=True,
                    photometric="minisblack",
                    metadata={"axes": "CYX", "Name": name.removesuffix(".ome.tif"), "Channel": {"Name": channels}},
                )
                os.replace(partial, target)
            finally:
                partial.unlink(missing_ok=True)
    report(f"f5: {len(_plate_files(pins))} plate images verified and written to {folder}")


def _layout_csv(platemap: str) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("well", "condition", "compound", "concentration", "unit", "replicate"))
    writer.writerows(layout_rows(platemap))
    return out.getvalue()


def _sources_text(pins: dict[str, Any]) -> str:
    plate = pins["plate"]
    lines = [
        "Fixture F5 (bia fixtures fetch f5)",
        "",
        f"plate/ and layout.csv: {plate['name']}",
        f"  licence: {plate['licence']}",
        f"  citation: {plate['citation']}",
        f"  source: {plate['page']} ({plate['archive']}, sha256 {plate['archive_sha256']})",
        f"  plate map: {plate['platemap']} (sha256 {plate['platemap_sha256']})",
        "",
    ]
    for sample in pins["samples"]:
        lines += [
            f"vendor/{sample['file']} ({sample['format'].upper()})",
            f"  licence: {sample['licence']}; credit: {sample['credit']}",
            f"  source: {sample['url']} (sha256 {sample['sha256']}); readme {sample['source']}",
        ]
    return "\n".join(lines) + "\n"


def _write(path: Path, text: str) -> None:
    _write_bytes(path, text.encode("utf-8"))


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.{secrets.token_hex(4)}.part")
    try:
        partial.write_bytes(data)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None

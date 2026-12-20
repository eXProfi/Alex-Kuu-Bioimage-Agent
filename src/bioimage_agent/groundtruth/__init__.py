"""Annotated ground-truth sets and their pinned download.

F3 is the evaluation set, b20 the batch proof, F4 the training set, and f3b and
f3h the building and held-out sets of the object classifier (task_0015).

A set is defined by a committed JSON pin file next to this module: the source
archives, licence, citation and, for every image and mask, the ZIP member name,
size and SHA-256. ``fetch`` reads only the pinned members out of the remote
ZIP archives with HTTP range requests (a few MB instead of the whole 78 MB
archive), verifies every file against its pin and moves it into
``<data_root>/<directory>/``. Nothing is written when a hash differs.

Images land in ``images/`` and are analysed through the ordinary ``file:``
source; masks land in ``ground_truth/`` and are decoded by :func:`read_mask`.
The pinned download hosts are fixed in the pin file (like the Cellpose weights
host), never taken from user input.

Composite masks (F4, BBBC038): the archive stores one PNG per object under
``<id>/masks/``. An item whose ``mask_member`` ends with ``/`` is composed from
every PNG under that prefix in name order (object ``i`` = the ``i``-th file,
later files win where objects overlap) into a ``uint16`` label image, saved as
``ground_truth/<name>.npy``; the pin is the SHA-256 of that ``.npy`` file and
``mask_count`` the number of member files, so a changed member is detected.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import secrets
import ssl
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Final

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.types import GroundTruthInfo
from ..settings import Settings

__all__ = [
    "GROUND_TRUTH_SETS",
    "GroundTruthItem",
    "GroundTruthSet",
    "fetch",
    "info",
    "load_set",
    "read_mask",
    "verify_item",
]

logger = logging.getLogger(__name__)

GROUND_TRUTH_SETS: Final[dict[str, str]] = {
    "f3": "f3_bbbc039.json",
    "b20": "b20_bbbc039.json",
    "f4": "f4_bbbc038.json",
    "f3b": "f3b_bbbc039.json",
    "f3h": "f3h_bbbc039.json",
}
IMAGES_DIR: Final = "images"
MASKS_DIR: Final = "ground_truth"
_BUFFER_BYTES: Final = 2 * 1024 * 1024
_TIMEOUT_S: Final = 60.0
_MAX_MEMBER_BYTES: Final = 64 * 1024 * 1024


@dataclass(frozen=True)
class GroundTruthItem:
    """One image and its instance mask, pinned by ZIP member, size and SHA-256."""

    name: str
    image_member: str
    image_bytes: int
    image_sha256: str
    mask_member: str
    mask_bytes: int
    mask_sha256: str
    mask_count: int | None = None  # member files of a composite mask (mask_member ends with "/")

    @property
    def composite(self) -> bool:
        return self.mask_member.endswith("/")

    @property
    def image_file(self) -> str:
        return f"{IMAGES_DIR}/{self.name}{Path(self.image_member).suffix or '.tif'}"

    @property
    def mask_file(self) -> str:
        return f"{MASKS_DIR}/{self.name}.npy" if self.composite else f"{MASKS_DIR}/{self.name}.png"


@dataclass(frozen=True)
class GroundTruthSet:
    id: str
    name: str
    description: str
    licence: str
    citation: str
    page: str
    image_archive: str
    mask_archive: str
    directory: str
    selection: str
    mask_encoding: str
    pixel_size_um: float | None
    items: tuple[GroundTruthItem, ...]

    def ref(self, item: GroundTruthItem) -> str:
        return f"file:{self.directory}/{item.image_file}"


def load_set(set_id: str) -> GroundTruthSet:
    """The pinned definition of a ground-truth set; unknown IDs raise ``INVALID_ARGUMENT``."""
    file_name = GROUND_TRUTH_SETS.get(set_id)
    if file_name is None:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"Unknown ground-truth set {set_id!r}.",
            field="ground_truth",
            recovery="Use one of: " + ", ".join(GROUND_TRUTH_SETS) + ".",
        )
    return _load(file_name)


@cache
def _load(file_name: str) -> GroundTruthSet:
    data: dict[str, Any] = json.loads((Path(__file__).with_name(file_name)).read_text(encoding="utf-8"))
    items = tuple(GroundTruthItem(**item) for item in data.pop("items"))
    data.pop("schema", None)
    return GroundTruthSet(items=items, **data)


def info(gt: GroundTruthSet, settings: Settings) -> GroundTruthInfo:
    """Presence of the set's files under the data root (size check; hashes are verified on use)."""
    root = settings.resolved_data_root / gt.directory
    present = sum(
        1
        for item in gt.items
        if _size(root / item.image_file) == item.image_bytes and _size(root / item.mask_file) == item.mask_bytes
    )
    return GroundTruthInfo(
        id=gt.id,
        name=gt.name,
        description=gt.description,
        licence=gt.licence,
        citation=gt.citation,
        source=gt.page,
        images=len(gt.items),
        present=present,
        ready=present == len(gt.items),
        directory=str(root),
        refs=[gt.ref(item) for item in gt.items],
        fetch_command=f"bia fixtures fetch {gt.id}",
    )


def verify_item(gt: GroundTruthSet, item: GroundTruthItem, settings: Settings) -> tuple[Path, Path]:
    """Paths of an item's image and mask after checking both SHA-256 pins (``SOURCE_INVALID`` otherwise)."""
    root = settings.resolved_data_root / gt.directory
    paths = (root / item.image_file, root / item.mask_file)
    for path, digest in zip(paths, (item.image_sha256, item.mask_sha256), strict=True):
        if not path.is_file():
            raise BiaError(
                ErrorCode.SOURCE_INVALID,
                f"Ground-truth file {path} is missing.",
                field="ground_truth",
                recovery=f"Run bia fixtures fetch {gt.id}.",
            )
        if _sha256(path.read_bytes()) != digest:
            raise BiaError(
                ErrorCode.SOURCE_INVALID,
                f"Ground-truth file {path} does not match its SHA-256 pin.",
                field="ground_truth",
                recovery=f"Delete it and run bia fixtures fetch {gt.id}.",
            )
    return paths


def read_mask(path: Path) -> np.ndarray:
    """Decode a BBBC039 mask PNG into an instance label image (``int32``, 0 = background).

    The masks store objects in the first (red) channel as small non-zero values
    such that touching nuclei carry different values. Instances are the
    8-connected components of equal non-zero value (the decoding of the dataset
    authors' published example).
    """
    from PIL import Image  # loaded on use
    from skimage.measure import label

    if path.suffix == ".npy":  # composite instance mask (F4), written by compose_mask
        return np.asarray(np.load(path, allow_pickle=False), dtype=np.int32)
    with Image.open(path) as image:
        array = np.asarray(image)
    if array.ndim == 3:
        array = array[..., 0]
    if array.ndim != 2:
        raise BiaError(ErrorCode.SOURCE_INVALID, f"Mask {path} is not a 2-D image.", field="ground_truth")
    return np.asarray(label(array, background=0, connectivity=2), dtype=np.int32)


# --------------------------------------------------------------------------- download


Progress = Callable[[str], None]


def fetch(gt: GroundTruthSet, settings: Settings, progress: Progress | None = None) -> GroundTruthInfo:
    """Download missing or mismatching files of ``gt``, verify every SHA-256 pin, return the new state.

    Offline mode → ``SOURCE_UNREACHABLE``; a network failure → ``SOURCE_UNREACHABLE``;
    a file that does not match its pin → ``SOURCE_INVALID`` (nothing is written for it).
    """
    report = progress or (lambda _text: None)
    root = settings.resolved_data_root / gt.directory
    wanted: list[tuple[str, str, int, str, Path]] = []
    composites: list[GroundTruthItem] = []
    for item in gt.items:
        if item.composite and not (
            _size(root / item.mask_file) == item.mask_bytes
            and _sha256((root / item.mask_file).read_bytes()) == item.mask_sha256
        ):
            composites.append(item)
        for archive, member, size, digest, target in (
            (gt.image_archive, item.image_member, item.image_bytes, item.image_sha256, root / item.image_file),
            (gt.mask_archive, item.mask_member, item.mask_bytes, item.mask_sha256, root / item.mask_file),
        ):
            if member.endswith("/"):
                continue  # composite masks are built below from their member files
            if _size(target) == size and _sha256(target.read_bytes()) == digest:
                continue
            wanted.append((archive, member, size, digest, target))
    if not wanted and not composites:
        report(f"{gt.id}: all {len(gt.items)} images and masks present and verified")
        return info(gt, settings)
    if settings.offline:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            f"{len(wanted)} files of {gt.id} are missing and the server runs in offline mode.",
            field="ground_truth",
            recovery="Unset BIA_OFFLINE and repeat, or copy the pinned files into " + str(root) + ".",
        )
    import httpx  # loaded on use
    import truststore

    context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        with httpx.Client(verify=context, timeout=_TIMEOUT_S, follow_redirects=False) as client:
            for archive in dict.fromkeys(a for a, *_ in wanted):
                members = [w for w in wanted if w[0] == archive]
                report(f"{gt.id}: reading {len(members)} files from {archive}")
                with zipfile.ZipFile(io.BufferedReader(_RangeFile(client, archive), _BUFFER_BYTES)) as bundle:
                    for _, member, size, digest, target in members:
                        _extract(bundle, member, size, digest, target)
                        report(f"{gt.id}: {target.relative_to(root).as_posix()} verified")
            if composites:
                report(f"{gt.id}: composing {len(composites)} masks from {gt.mask_archive}")
                with zipfile.ZipFile(io.BufferedReader(_RangeFile(client, gt.mask_archive), _BUFFER_BYTES)) as bundle:
                    for item in composites:
                        data = compose_mask(bundle, item)
                        _write_verified(
                            data, item.mask_bytes, item.mask_sha256, item.mask_member, root / item.mask_file
                        )
                        report(f"{gt.id}: {item.mask_file} verified")
    except httpx.HTTPError as exc:
        raise BiaError(
            ErrorCode.SOURCE_UNREACHABLE,
            f"Downloading {gt.id} failed: {type(exc).__name__}: {exc}",
            field="ground_truth",
            recovery="Check the network connection and repeat; verified files are kept.",
        ) from exc
    return info(gt, settings)


def compose_mask(bundle: zipfile.ZipFile, item: GroundTruthItem) -> bytes:
    """The ``.npy`` bytes of a composite instance mask (see the module notes)."""
    from PIL import Image  # loaded on use

    members = sorted(n for n in bundle.namelist() if n.startswith(item.mask_member) and n.endswith(".png"))
    if item.mask_count is not None and len(members) != item.mask_count:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{item.mask_member} holds {len(members)} masks; the pin says {item.mask_count}.",
            field="ground_truth",
        )
    labels: np.ndarray | None = None
    for index, member in enumerate(members, start=1):
        with Image.open(io.BytesIO(bundle.read(member))) as image:
            mask = np.asarray(image)
        if mask.ndim == 3:
            mask = mask[..., 0]
        if labels is None:
            labels = np.zeros(mask.shape, dtype=np.uint16)
        labels[mask > 0] = index
    if labels is None:
        raise BiaError(ErrorCode.SOURCE_INVALID, f"{item.mask_member} holds no masks.", field="ground_truth")
    buffer = io.BytesIO()
    np.save(buffer, labels, allow_pickle=False)
    return buffer.getvalue()


def _write_verified(data: bytes, size: int, digest: str, member: str, target: Path) -> None:
    if len(data) != size or _sha256(data) != digest:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{member} does not match its SHA-256 pin; nothing was written.",
            field="ground_truth",
            recovery="The upstream archive changed; report it instead of replacing the pin.",
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.part")
    try:
        partial.write_bytes(data)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def _extract(bundle: zipfile.ZipFile, member: str, size: int, digest: str, target: Path) -> None:
    try:
        entry = bundle.getinfo(member)
    except KeyError:
        raise BiaError(ErrorCode.SOURCE_INVALID, f"The archive has no member {member}.", field="ground_truth") from None
    if entry.file_size != size or size > _MAX_MEMBER_BYTES:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{member} has {entry.file_size} bytes; the pin says {size}.",
            field="ground_truth",
        )
    data = bundle.read(entry)
    if len(data) != size or _sha256(data) != digest:
        raise BiaError(
            ErrorCode.SOURCE_INVALID,
            f"{member} does not match its SHA-256 pin; nothing was written.",
            field="ground_truth",
            recovery="The upstream archive changed; report it instead of replacing the pin.",
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.part")
    try:
        partial.write_bytes(data)
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


class _RangeFile(io.RawIOBase):
    """A seekable read-only view of a remote file through HTTP range requests (wrap it in a buffer)."""

    def __init__(self, client: Any, url: str) -> None:
        self._client = client
        self._url = url
        self._pos = 0
        head = client.head(url)
        head.raise_for_status()
        self._size = int(head.headers["content-length"])
        if head.headers.get("accept-ranges", "").lower() != "bytes":
            raise BiaError(ErrorCode.SOURCE_INVALID, f"{url} does not accept range requests.", field="ground_truth")

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self._size}[whence]
        self._pos = max(0, base + offset)
        return self._pos

    def readinto(self, buffer: Any) -> int:
        want = min(len(buffer), self._size - self._pos)
        if want <= 0:
            return 0
        response = self._client.get(self._url, headers={"Range": f"bytes={self._pos}-{self._pos + want - 1}"})
        response.raise_for_status()
        if response.status_code != 206:
            raise BiaError(ErrorCode.SOURCE_INVALID, f"{self._url} ignored the range request.", field="ground_truth")
        data = response.content[:want]
        buffer[: len(data)] = data
        self._pos += len(data)
        return len(data)


def _size(path: Path) -> int | None:
    try:
        return path.stat().st_size
    except OSError:
        return None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

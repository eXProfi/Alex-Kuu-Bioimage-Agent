"""Fixture F2: a deterministic synthetic nuclei image with exact ground-truth labels.

The generator is the committed source of F2 (specification, fixtures): equal
``seed`` and ``size`` always give the same image and labels with the same NumPy
major version. It needs no network and no model, so offline CI, the demo data
written by ``bia demo-data`` and the engine tests all use it.

Image model, in detector counts (uint16):

* background: a smooth linear gradient (about 280 to 520 counts);
* nuclei: non-overlapping rotated ellipses (semi-axes 5 to 11 px, aspect 0.6 to
  1.0) with individual brightness (700 to 1800 counts above background) and a
  mild dome profile, separated by at least two background pixels;
* optics and detector: Gaussian blur (sigma 1 px) followed by Poisson noise.

Ground-truth labels are the rasterised ellipses, numbered 1..N in placement order.
"""

from __future__ import annotations

import math
import os
import secrets
from collections.abc import Callable
from pathlib import Path

import numpy as np
import tifffile

F2_PIXEL_SIZE_UM = 0.5
F2_TARGET_NUCLEI = (28, 37)  # inclusive-exclusive range of the requested count
_MAX_PLACEMENT_ATTEMPTS = 4000
_MIN_GAP_PX = 2


def synthetic_nuclei(seed: int = 7, size: int = 256) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(image, labels)``: a ``uint16`` nuclei image and its ``uint16`` ground truth."""
    if size < 64:
        raise ValueError("size must be at least 64 pixels")
    from scipy import ndimage  # loaded only when a fixture is generated
    from skimage.draw import ellipse

    rng = np.random.default_rng(seed)
    scale = size / 256.0
    target = int(rng.integers(*F2_TARGET_NUCLEI) * scale * scale)

    labels = np.zeros((size, size), dtype=np.uint16)
    occupied = np.zeros((size, size), dtype=bool)  # nuclei grown by the minimum gap
    signal = np.zeros((size, size), dtype=np.float64)
    gap = np.ones((2 * _MIN_GAP_PX + 1, 2 * _MIN_GAP_PX + 1), dtype=bool)

    count = 0
    for _ in range(_MAX_PLACEMENT_ATTEMPTS):
        if count >= target:
            break
        semi_major = rng.uniform(5.0, 11.0)
        semi_minor = semi_major * rng.uniform(0.6, 1.0)
        angle = rng.uniform(-math.pi / 2, math.pi / 2)
        margin = semi_major + 3.0
        cy = rng.uniform(margin, size - margin)
        cx = rng.uniform(margin, size - margin)
        rr, cc = ellipse(cy, cx, semi_minor, semi_major, shape=labels.shape, rotation=angle)
        if rr.size == 0 or occupied[rr, cc].any():
            continue
        count += 1
        labels[rr, cc] = count
        y0, y1 = max(int(rr.min()) - _MIN_GAP_PX, 0), min(int(rr.max()) + _MIN_GAP_PX + 1, size)
        x0, x1 = max(int(cc.min()) - _MIN_GAP_PX, 0), min(int(cc.max()) + _MIN_GAP_PX + 1, size)
        mask = np.zeros((y1 - y0, x1 - x0), dtype=bool)
        mask[rr - y0, cc - x0] = True
        occupied[y0:y1, x0:x1] |= ndimage.binary_dilation(mask, structure=gap)

        brightness = rng.uniform(700.0, 1800.0)
        # Dome profile: 0.8 at the rim rising to 1.0 at the innermost pixel (distance to the edge).
        depth = ndimage.distance_transform_edt(np.pad(mask, 1))[1:-1, 1:-1]
        dome = 0.8 + 0.2 * depth / max(float(depth.max()), 1.0)
        signal[rr, cc] = brightness * dome[rr - y0, cc - x0]

    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64) / size
    background = 280.0 + 160.0 * xx + 80.0 * yy
    expected = ndimage.gaussian_filter(background + signal, sigma=1.0)
    noisy = rng.poisson(expected).astype(np.float64)
    image = np.clip(noisy, 0, np.iinfo(np.uint16).max).astype(np.uint16)
    return image, labels


def write_synthetic(path: Path, seed: int = 7) -> Path:
    """Write the F2 image (not its labels) as an OME-TIFF with 0.5 µm pixels and return ``path``."""
    path = Path(path)
    image, _ = synthetic_nuclei(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    tifffile.imwrite(
        path,
        image,
        ome=True,
        photometric="minisblack",
        compression="zlib",
        metadata={
            "axes": "YX",
            "Name": f"F2 synthetic nuclei (seed {seed})",
            "Creator": "bioimage-agent",
            # Fixed per seed so the file bytes, and their SHA-256, are reproducible.
            "UUID": f"urn:uuid:00000000-0000-4000-8000-{seed % 10**12:012d}",
            "PhysicalSizeX": F2_PIXEL_SIZE_UM,
            "PhysicalSizeXUnit": "µm",
            "PhysicalSizeY": F2_PIXEL_SIZE_UM,
            "PhysicalSizeYUnit": "µm",
            "Channel": {"Name": ["nuclei"]},
        },
    )
    return path


# --------------------------------------------------------------------------- F2-XL: dense synthetic nuclei

F2XL_PIXEL_SIZE_UM = 0.65
F2XL_SIZE = 4096  # the default plane limit (BIA_MAX_PLANE_SIDE)
F2XL_PITCH_PX = 18.35  # 223 × 223 = 49 729 nuclei on a 4096 px side, under the 50 000-object run limit


def dense_synthetic_nuclei(
    seed: int = 11, size: int = F2XL_SIZE, pitch: float = F2XL_PITCH_PX
) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(image, labels)`` of a dense nuclei field for table-scale tests (fixture F2-XL).

    One nucleus per cell of a square grid with spacing ``pitch``: a rotated
    ellipse (semi-major axis 3.8 to 6.4 px, aspect 0.55 to 1.0) jittered by up
    to 1.5 px, so neighbours keep at least two background pixels between them
    (``2 × (6.4 + 1.5) + 2 ≤ 17.8``). Brightness, dome profile, background,
    blur and Poisson noise follow F2. Labels (``uint32``) are numbered in row-major
    grid order and are the exact rasterised ellipses. Deterministic per seed.
    """
    if pitch < 2 * (6.4 + 1.5) + 2:
        raise ValueError("pitch must keep two background pixels between neighbouring nuclei")
    from scipy import ndimage  # loaded only when a fixture is generated

    rng = np.random.default_rng(seed)
    cells = int(size // pitch)
    offset = (size - cells * pitch) / 2.0
    labels = np.zeros((size, size), dtype=np.uint32)
    signal = np.zeros((size, size), dtype=np.float64)
    count = cells * cells
    semi_major = rng.uniform(3.8, 6.4, count)
    semi_minor = semi_major * rng.uniform(0.55, 1.0, count)
    angle = rng.uniform(-math.pi / 2, math.pi / 2, count)
    jitter = rng.uniform(-1.5, 1.5, (count, 2))
    brightness = rng.uniform(700.0, 1800.0, count)
    reach = 8  # covers semi-major + jitter
    window = np.arange(-reach, reach + 1, dtype=np.float64)
    for index in range(count):
        row, col = divmod(index, cells)
        cy = offset + (row + 0.5) * pitch + jitter[index, 0]
        cx = offset + (col + 0.5) * pitch + jitter[index, 1]
        y0, x0 = round(cy) - reach, round(cx) - reach
        dy = (y0 + reach + window)[:, None] - cy
        dx = (x0 + reach + window)[None, :] - cx
        cos, sin = math.cos(angle[index]), math.sin(angle[index])
        u = (dx * cos + dy * sin) / semi_major[index]
        v = (-dx * sin + dy * cos) / semi_minor[index]
        r2 = u * u + v * v
        inside = r2 <= 1.0
        if not inside.any():
            continue
        ys, xs = np.nonzero(inside)
        labels[y0 + ys, x0 + xs] = index + 1
        # Dome profile: 1.0 at the centre falling to 0.8 at the rim.
        signal[y0 + ys, x0 + xs] = brightness[index] * (1.0 - 0.2 * r2[inside])

    yy, xx = np.mgrid[0:size, 0:size].astype(np.float64) / size
    background = 280.0 + 160.0 * xx + 80.0 * yy
    expected = ndimage.gaussian_filter(background + signal, sigma=1.0)
    noisy = rng.poisson(expected).astype(np.float64)
    image = np.clip(noisy, 0, np.iinfo(np.uint16).max).astype(np.uint16)
    return image, labels


def write_dense_synthetic(image_path: Path, labels_path: Path | None = None, seed: int = 11) -> int:
    """Write F2-XL as an OME-TIFF (0.65 µm pixels) and optionally its ground truth; return the nuclei count."""
    image, labels = dense_synthetic_nuclei(seed)
    for path, data, name in ((image_path, image, "image"), (labels_path, labels, "ground-truth labels")):
        if path is None:
            continue
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tifffile.imwrite(
            path,
            data,
            ome=True,
            photometric="minisblack",
            compression="zlib",
            tile=(512, 512),
            metadata={
                "axes": "YX",
                "Name": f"F2-XL dense synthetic nuclei {name} (seed {seed})",
                "Creator": "bioimage-agent",
                "UUID": f"urn:uuid:00000000-0000-4000-9000-{seed % 10**12:012d}",
                "PhysicalSizeX": F2XL_PIXEL_SIZE_UM,
                "PhysicalSizeXUnit": "µm",
                "PhysicalSizeY": F2XL_PIXEL_SIZE_UM,
                "PhysicalSizeYUnit": "µm",
                "Channel": {"Name": ["nuclei"]},
            },
        )
    return int(labels.max())


# --------------------------------------------------------------------------- synthetic plate (Home example)

SYNTHETIC_PLATE_WELLS = ("A01", "A02", "A03", "B01", "B02", "B03")  # a complete 6-well plate, one field per well
SYNTHETIC_PLATE_CHANNELS = ("nuclei", "marker")
# Plate column → (condition, share of marker-positive nuclei); rows A and B are replicates.
SYNTHETIC_PLATE_CONDITIONS = (("Control", 0.0), ("Low", 0.3), ("High", 0.7))
_SYNTHETIC_PLATE_SEED = 100


def synthetic_plate_field(well: str) -> np.ndarray:
    """``(2, 256, 256)`` ``uint16`` field of the synthetic plate: F2 nuclei and a nuclear marker.

    Channel 0 is the F2 image with seed ``100 + well index``. Channel 1 puts a
    bright marker (900 to 1800 counts) into the column's share of those nuclei
    and a dim one (40 to 120 counts) into the rest, over a gradient background,
    with the blur and Poisson noise of F2. Deterministic per well.
    """
    from scipy import ndimage

    index = SYNTHETIC_PLATE_WELLS.index(well)
    seed = _SYNTHETIC_PLATE_SEED + index
    nuclei, labels = synthetic_nuclei(seed)
    share = SYNTHETIC_PLATE_CONDITIONS[int(well[1:]) - 1][1]
    rng = np.random.default_rng(seed + 1000)
    count = int(labels.max())
    level = np.zeros(count + 1, dtype=np.float64)
    level[1:] = rng.uniform(40.0, 120.0, count)
    positive = rng.permutation(count)[: round(share * count)] + 1
    level[positive] = rng.uniform(900.0, 1800.0, positive.size)
    size = labels.shape[0]
    xx = np.mgrid[0:size, 0:size][1].astype(np.float64) / size
    expected = ndimage.gaussian_filter(150.0 + 60.0 * xx + level[labels], sigma=1.0)
    marker = np.clip(rng.poisson(expected), 0, np.iinfo(np.uint16).max).astype(np.uint16)
    return np.stack([nuclei, marker])


def synthetic_plate_layout() -> str:
    """Layout CSV of the synthetic plate (``well,condition,compound,concentration,unit,replicate``)."""
    lines = ["well,condition,compound,concentration,unit,replicate"]
    for well in SYNTHETIC_PLATE_WELLS:
        condition = SYNTHETIC_PLATE_CONDITIONS[int(well[1:]) - 1][0]
        lines.append(f"{well},{condition},,,,{'AB'.index(well[0]) + 1}")
    return "\n".join(lines) + "\n"


def write_synthetic_plate(folder: Path, layout: Path) -> list[Path]:
    """Write the six synthetic plate fields (``synthetic_<well>.ome.tif``) and the layout CSV.

    Present files are kept; every file is written to a hidden partial file first
    and renamed into place, so a reader never sees a half-written image.
    """

    def write_atomically(target: Path, write: Callable[[Path], None]) -> None:
        if target.is_file():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f".{target.name}.{secrets.token_hex(4)}.part")
        try:
            write(partial)
            os.replace(partial, target)
        finally:
            partial.unlink(missing_ok=True)

    paths = []
    for index, well in enumerate(SYNTHETIC_PLATE_WELLS):
        target = Path(folder) / f"synthetic_{well}.ome.tif"

        def write_field(path: Path, well: str = well, index: int = index) -> None:
            tifffile.imwrite(
                path,
                synthetic_plate_field(well),
                ome=True,
                photometric="minisblack",
                compression="zlib",
                metadata={
                    "axes": "CYX",
                    "Name": f"Synthetic plate {well}",
                    "Creator": "bioimage-agent",
                    "UUID": f"urn:uuid:00000000-0000-4000-a000-{_SYNTHETIC_PLATE_SEED + index:012d}",
                    "PhysicalSizeX": F2_PIXEL_SIZE_UM,
                    "PhysicalSizeXUnit": "µm",
                    "PhysicalSizeY": F2_PIXEL_SIZE_UM,
                    "PhysicalSizeYUnit": "µm",
                    "Channel": {"Name": list(SYNTHETIC_PLATE_CHANNELS)},
                },
            )

        write_atomically(target, write_field)
        paths.append(target)
    write_atomically(Path(layout), lambda path: path.write_text(synthetic_plate_layout(), encoding="utf-8"))
    return paths

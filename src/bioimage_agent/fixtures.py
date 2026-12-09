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

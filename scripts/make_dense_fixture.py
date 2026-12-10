"""Write fixture F2-XL: a 4096 × 4096 dense synthetic nuclei image with exact ground truth.

Usage::

    python scripts/make_dense_fixture.py <data_root>/f2xl [--seed 11]

Writes ``f2xl_nuclei.ome.tif`` (uint16, 0.65 µm pixels) and
``f2xl_ground_truth.ome.tif`` (uint32 labels, 49 729 nuclei for the default
seed) into the directory. Inside the data root the image is the product
reference ``file:f2xl/f2xl_nuclei.ome.tif``; ``bia segment`` with the
baseline engine turns it into a run of about 50 000 objects, the scale proof
of the Measurements tab (task_0012). See ``tests/fixtures/README.md``.
"""

from __future__ import annotations

import argparse
import hashlib
import time
from pathlib import Path

from bioimage_agent.fixtures import write_dense_synthetic


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    image = args.directory / "f2xl_nuclei.ome.tif"
    truth = args.directory / "f2xl_ground_truth.ome.tif"
    started = time.perf_counter()
    count = write_dense_synthetic(image, truth, seed=args.seed)
    for path in (image, truth):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        print(f"{path}  {path.stat().st_size} bytes  sha256 {digest}")
    print(f"{count} nuclei, seed {args.seed}, {time.perf_counter() - started:.1f} s")


if __name__ == "__main__":
    main()

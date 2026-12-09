# Dependency coupling: cellpose 3.1, numpy, tifffile and zarr

Verified 2026-12-09 in this project's locked environment.

- `cellpose` 3.1.1.3 (the specification pins `>=3.1,<4` for the `nuclei` model) resolves with `numpy` 2.0.2.
- `tifffile` releases newer than 2026.4.11 require `numpy>=2.1`, so the lock stays at `tifffile` 2026.4.11.
- `tifffile` 2026.4.11 `TiffPageSeries.aszarr()` imports `zarr.core.chunk_grids.RegularChunkGrid`, which exists in `zarr` 3.1.x and was removed by 3.2.0. With `zarr` 3.4.2 every TIFF open failed with "zarr 3.4.2 < 3 is not supported".
- Decision: `pyproject.toml` pins `zarr>=3.1,<3.2` (locked 3.1.6). Source tests (`tests/product/test_sources.py`, `test_render.py`) pass with it.

Upgrade trigger: moving to Cellpose 4 or another release that allows `numpy>=2.1` lets `tifffile` and `zarr` move together; re-run the source tests.

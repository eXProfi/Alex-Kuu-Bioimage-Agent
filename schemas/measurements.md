# `bia.measurements/1` — per-object measurement table

Every successful run stores `measurements.csv` beside `labels.ome.tif`: one row
per segmented object. The same columns, in the same order, appear in the REST
`MeasurementsPage` (`GET /api/runs/{run_id}/measurements`), the MCP
`measurements` tool and `bia show`. The authoritative column list is
`MEASUREMENT_COLUMNS` in `src/bioimage_agent/domain/types.py`;
`scripts/export_schemas.py` fails when a column is missing from this document.

## File encoding

| Property | Value |
|---|---|
| Encoding | UTF-8 without byte-order mark |
| Separator | comma (`,`) |
| Decimal mark | dot (`.`) |
| Header | one header row with the column names below, in this order |
| Line ending | LF |
| Missing value | empty field (no `NaN`, `NA` or `null` text) |
| Number format | integers without decimals; floats in shortest round-trip form |
| Row order | ascending `label` |
| Units | carried by the column-name suffix: `_px` pixels (pixels² for `area_px`), `_um` micrometres, `_um2` square micrometres; no suffix = unitless, radians or raw intensity units |

Readers: pandas `read_csv`, R `read.csv`, Excel (Data → From Text/CSV, UTF-8),
Fiji's results table import. A run with zero objects has the header row only.

## Coordinate convention

* `*_px` columns are measured on the **analysis plane**: the 2-D plane the run
  segmented, at the pyramid level recorded in the manifest
  (`input.plane.level`, `input.downsample`). This is exactly the pixel grid of
  `labels.ome.tif`, so values match what napari or Fiji show for the labels file.
* Positions are pixel indices: x is the column, y is the row, the origin is the
  top-left pixel, and the centre of the first pixel is `0` (scikit-image and
  napari convention). Bounding boxes are half-open: `bbox_max_*` is one past the
  last object pixel.
* The viewer and the API (`label-at`, object contours, QC boxes, tiles) use
  **level-0 full-resolution pixels**. With `d = input.downsample`, analysis pixel
  `i` covers level-0 pixels `[i·d, (i+1)·d)` along each axis; for level 0,
  `d = 1` and both spaces coincide.
* Physical (`_um`, `_um2`) values use the analysis pixel size recorded in the
  manifest (`input.pixel_size`, the level-0 size multiplied by `d`).

## Missing physical units

When the image has no physical pixel size, every `_um` and `_um2` column is
empty for every row, `MeasurementsPage.units_available` is `false`, and a filter
or sort on such a column fails with `UNITS_UNAVAILABLE` (recovery: use the
`_px` column or set the pixel size). Pixel columns are always present.

## Columns

| Column | Unit | Type | Definition |
|---|---|---|---|
| `label` | — | integer | Object label in `labels.ome.tif` (≥ 1; 0 is background). |
| `centroid_x_px` | px | float | Mean x (column index) of the object's pixels. |
| `centroid_y_px` | px | float | Mean y (row index) of the object's pixels. |
| `centroid_x_um` | µm | float | `centroid_x_px × pixel_size.x`. Empty without pixel size. |
| `centroid_y_um` | µm | float | `centroid_y_px × pixel_size.y`. Empty without pixel size. |
| `area_px` | px² | integer | Number of object pixels. |
| `area_um2` | µm² | float | `area_px × pixel_size.x × pixel_size.y`, exactly. Empty without pixel size. |
| `perimeter_px` | px | float | Boundary length estimate of scikit-image `regionprops.perimeter` (4-connected contour). |
| `perimeter_um` | µm | float | `perimeter_px × √(pixel_size.x × pixel_size.y)` (exact for square pixels). Empty without pixel size. |
| `equivalent_diameter_px` | px | float | Diameter of the circle with the same area: `√(4 × area_px / π)`. |
| `equivalent_diameter_um` | µm | float | `√(4 × area_um2 / π)`. Empty without pixel size. |
| `major_axis_px` | px | float | Major axis length of the ellipse with the same normalised second central moments (scikit-image `axis_major_length`). |
| `minor_axis_px` | px | float | Minor axis length of that ellipse (scikit-image `axis_minor_length`). |
| `major_axis_um` | µm | float | `major_axis_px × √(pixel_size.x × pixel_size.y)`. Empty without pixel size. |
| `minor_axis_um` | µm | float | `minor_axis_px × √(pixel_size.x × pixel_size.y)`. Empty without pixel size. |
| `eccentricity` | — | float | Eccentricity of that ellipse, in [0, 1); 0 is a circle. |
| `solidity` | — | float | `area_px` divided by the pixel area of the object's convex hull, in (0, 1]. |
| `circularity` | — | float | `4π × area_px / perimeter_px²`; 0 when the perimeter is 0. Not clipped: very small objects can exceed 1 because of the discrete perimeter. |
| `orientation_rad` | rad | float | Angle in [−π/2, π/2] between the image row axis (y) and the major axis (scikit-image `orientation`). |
| `bbox_min_x_px` | px | integer | Smallest x (column) of the object. |
| `bbox_min_y_px` | px | integer | Smallest y (row) of the object. |
| `bbox_max_x_px` | px | integer | Largest x + 1 (exclusive bound). |
| `bbox_max_y_px` | px | integer | Largest y + 1 (exclusive bound). |
| `mean_intensity` | intensity | float | Mean raw value of the object's pixels in the analysed channel (the source plane before normalisation, in its native units). |
| `min_intensity` | intensity | float | Minimum raw value over the object. |
| `max_intensity` | intensity | float | Maximum raw value over the object. |
| `integrated_intensity` | intensity × px² | float | Sum of the raw values over the object (`mean_intensity × area_px`). |
| `touches_border` | — | integer | `1` when any object pixel lies on the outermost row or column of the analysis plane, otherwise `0`. |

## Filter grammar `bia.filter/1`

One closed grammar selects rows everywhere: the MCP `measurements` tool
(`filter`), the REST table, summary, check and CSV export endpoints, the CLI
(`bia show --filter`), saved filters and the Studio's Measurements tab. The
parser is `parse_filter` in `src/bioimage_agent/filters.py`; nothing else
evaluates filter text, and no expression is ever executed.

```text
filter  := clause ( AND clause )*
clause  := column op number
AND     := white space, the word "and" in any letter case, white space
column  := a column name of this contract (any letter case)
op      := ">" | ">=" | "<" | "<=" | "==" | "!="
number  := [+-]? ( digits [ "." digits? ] | "." digits ) ( [eE] [+-]? digits )?
```

| Rule | Behaviour |
|---|---|
| Joining | Clauses are joined by AND only; a row matches when every clause holds. There is no `or`, `not`, parentheses or column-to-column comparison. |
| Columns | Any column of the table above, case-insensitive (`AREA_UM2` is `area_um2`). |
| Numbers | Finite decimals with optional sign and exponent (`30`, `-0.25`, `.5`, `1e2`). `nan`, `inf` and values that overflow (`1e400`) are rejected. |
| Missing values | An empty field (NaN) never matches any clause, including `!=`. |
| Physical units | A `_um`/`_um2` column in a run without pixel size → `UNITS_UNAVAILABLE` (field `filter`); use the `_px` column. |
| Characters | Digits and white space are ASCII only (white space is space, tab and line breaks); `area_px > ３０` or an ideographic space is rejected as an unreadable clause. |
| Limits | At most 1024 characters and 16 clauses (REST routes accept up to 4096 characters, so longer text gets the same grammar error everywhere). |
| Empty text | Blank or absent text means "no filter": every row matches. |
| Canonical form | Lower-case column names, one space around each operator, ` and ` between clauses; integers without a decimal point, other numbers in shortest round-trip form (`AREA_UM2>30.0 AND solidity>.9` → `area_um2 > 30 and solidity > 0.9`). Results echo the canonical text in `filter`. |

Errors use the structured error of the transport (REST body, MCP tool error,
CLI exit code 2/3): `INVALID_ARGUMENT` with field `filter` for unreadable
clauses, unknown columns, bad numbers and exceeded limits, `UNITS_UNAVAILABLE`
for micrometre columns without pixel size. `GET
/api/runs/{run_id}/measurements/check?filter=` validates text without failing:
it answers `FilterCheck` with `ok`, the canonical `filter`, the parsed
`clauses` and the `matched` count, or with `error` and `span`, the `[start,
end)` character offsets of the first offending clause in the submitted text
(no span for the length and clause-count limits).

| Input | Result |
|---|---|
| `area_um2 > 30 AND solidity > 0.9` | canonical `area_um2 > 30 and solidity > 0.9` |
| `touches_border == 0 and circularity >= 0.8` | border objects excluded, round objects kept |
| `area_px >= 20.5 and area_px < 1e3` | a closed-open range on one column (the Studio's histogram brush writes `>=` and `<=`) |
| `area_um2 > 30 or solidity > 0.9` | `INVALID_ARGUMENT`; `or` is not a separator, so the span covers the whole text as one unreadable clause |
| `label > 1 and solidity >> 0.9` | `INVALID_ARGUMENT`, span `[14, 29)` (`solidity >> 0.9`) |
| `area > 30` | `INVALID_ARGUMENT`: unknown column `area` |
| `area_px = 3` | `INVALID_ARGUMENT`: `=` is not an operator |
| `area_um2 > 30` without pixel size | `UNITS_UNAVAILABLE` |

## Table views for the Studio

These endpoints serve the Measurements tab; the browser never loads every row
of a large run (tested with 50 000 objects) to draw charts.

| Endpoint | Result |
|---|---|
| `GET /api/runs/{run_id}/measurements?filter=&sort=&descending=&columns=&limit=&offset=` | `MeasurementsPage`; `offset` starts the page at a row index of the filtered, sorted table (instead of `cursor`), so a virtualised table fetches only the visible blocks; `limit` ≤ 5000 |
| `GET /api/runs/{run_id}/measurements/summary?filter=&histogram=&x=&y=&bins=&sample=` | `MeasurementSummary`: `total`, `matched`, `stats` (min, max, mean, median over matching rows of the charted columns and `touches_border`), `histogram` (`edges` over the finite values of **all** objects, so they stay fixed while the filter changes, with `all` and `matched` counts per bin; `bins` ≤ 200, default 40) and `scatter` (`points` `[x, y, label]` of matching objects with finite values; above `sample` (default 2000, ≤ 10 000) a seeded random subset, `sampled: true`, `available` = all such objects). `histogram` and `x` default to `area_um2` (`area_px` without pixel size), `y` to `mean_intensity` |
| `GET /api/runs/{run_id}/measurements.csv?filter=&sort=&descending=&columns=` | The matching rows streamed as CSV in this file's encoding; without `columns` every column in contract order, so the file is itself a `bia.measurements/1` table of a subset of rows (default row order: ascending `label`). File name `<run_id>_measurements_filtered.csv` (`<run_id>_measurements.csv` without a filter); headers `X-BIA-Rows` (row count) and `X-BIA-Filter` (canonical filter) |

## Saved filters `bia.saved-filters/1`

Named filters belong to a run but are user state, so they live outside the
immutable run directory in `<runs_dir>/.filters/<run_id>.json`:

```json
{"schema": "bia.saved-filters/1", "run_id": "run_…", "items": [
  {"name": "Large solid", "filter": "area_um2 > 30 and solidity > 0.9",
   "created_at": "2026-12-10T12:00:00Z", "updated_at": "2026-12-10T12:00:00Z"}]}
```

`GET /api/runs/{run_id}/filters` lists them; `PUT
/api/runs/{run_id}/filters/{name}` with `{"filter": "…"}` creates or replaces
one (the text is validated against the run and stored canonical; the name is
trimmed, inner white space collapsed, 1–60 printable characters, no `/` or `\`, not `.` or `..` (it is one URL path segment); at most 50
per run); `DELETE /api/runs/{run_id}/filters/{name}` removes one (idempotent).
Each call returns the whole list. Every write replaces the file atomically.

## Versioning

The contract name is `bia.measurements/1`; `MeasurementsPage.schema` carries
it. Within version 1 columns are only appended, never renamed, reordered or
redefined; any other change creates `bia.measurements/2`.

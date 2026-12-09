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

## Versioning

The contract name is `bia.measurements/1`; `MeasurementsPage.schema` carries
it. Within version 1 columns are only appended, never renamed, reordered or
redefined; any other change creates `bia.measurements/2`.

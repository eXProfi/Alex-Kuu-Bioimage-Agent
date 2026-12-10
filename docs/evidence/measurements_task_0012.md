# Measurements tab evidence — task_0012

Recorded 2026-12-10 on the development workstation (Windows 10, CPU only,
installed Google Chrome through `BIA_E2E_CHANNEL=chrome`). Every number below
comes from the commands shown. Nothing is mocked. The run store and data root
were a scratch `BIA_HOME` outside the repository, served by `bia serve` on
`127.0.0.1:8791` with `BIA_OFFLINE=1`. The durable results are the files
listed at the end.

## Data: a legitimate 50 000-row run

* **Image:** fixture F2-XL (see `tests/fixtures/README.md`).
  * It was written by `python scripts/make_dense_fixture.py <data root>/f2xl`
    with seed 11 in 13.2 s.
  * The file is a 4096 × 4096 px OME-TIFF with 0.65 µm pixels and 49 729
    ground-truth nuclei.
  * Image SHA-256: `eb8518425cbd4f4f592c10df0e9e58cc265ff15cf44805b85586adedd722011e`.
* **Run:** `run_20261210T112212Z_24a4b69e`.
  * It was produced by the product `segment` operation with the `baseline`
    engine (otsu-watershed) on `file:f2xl/f2xl_nuclei.ome.tif`.
  * It holds **49 516 objects**, under the 50 000-object run limit.
  * Its `measurements.csv` has 49 516 rows and the 28 `MEASUREMENT_COLUMNS`.

## Acceptance

| Item | Result | Proof |
|---|---|---|
| `area_um2 > 30 AND solidity > 0.9` built in the UI gives the MCP count and the pandas count | **14 990 = 14 990 = 14 990** | The Playwright builder flow gives 14 990 in the Objects line. A stdio MCP `measurements` call gives `matched` 14 990 of `total` 49 516. pandas `((area_um2 > 30) & (solidity > 0.9)).sum()` on the run CSV gives 14 990. The five largest objects are the same through MCP and pandas: 38216, 44421, 5772, 33730, 9551 |
| Brushing the histogram updates the table | `solidity > 0.9 and area_um2 >= 35.76 and area_um2 <= 48.3` gives **7 326** rows | A mouse drag across the Distribution chart replaces the `area_um2` clauses. The Objects line shows the REST count for that text. The first visible row's area lies inside the brushed range |
| Selecting a row selects the object in the viewer | Object #4 is selected in the table, the inspector and the viewer | Keyboard selection in the table (ArrowDown, Enter) is followed by **Show in viewer**. That switches to Images, opens "Selected object #4" in the inspector and zooms the viewer to 692 % on the object (`measurements_task_0012_viewer.png`). The spec asserts a zoom above 100 % |
| The exported filtered CSV opens in pandas with the same rows | **14 990** rows, value-equal | The downloaded `<run>_measurements_filtered.csv` was read with `pandas.read_csv`. It was compared, column by column over the 8 visible columns, with the pandas-filtered run CSV: equal labels and equal values (`np.allclose`, rtol 1e-12) |

The machine-readable record is in `measurements_task_0012_parity.json`.

## Commands and results

```
# Studio flow (installed Chrome; server PID known and stopped afterwards)
$ cd web
$ BIA_URL=http://127.0.0.1:8791 BIA_E2E_CHANNEL=chrome BIA_E2E_OUTPUT=<scratch>/e2e \
  BIA_E2E_MEASURE_RUN=run_20261210T112212Z_24a4b69e pnpm exec playwright test e2e/measurements.spec.ts
  ok 1 Measurements tab: builder parity, brushing, linked selection, export, saved filters (20.8s)
  ok 2 Measurements tab in Russian (9.1s)
  2 passed (33.5s)

# Real stdio MCP consumer (MCP SDK client, `bia mcp --transport stdio`, bridged to the same server)
$ BIA_HOME=<scratch>/home BIA_PORT=8791 python <scratch>/mcp_parity_probe.py ...
  initialize + tools/list: 8 product tools
  tools/call measurements {"filter": "area_um2 > 30 AND solidity > 0.9", "sort": "area_um2", "descending": true}
    -> is_error false, total 49516, matched 14990, filter "area_um2 > 30 and solidity > 0.9"
  tools/call measurements {"filter": "area_um2 >> 30"}
    -> is_error true, INVALID_ARGUMENT, field filter, "Cannot read the clause 'area_um2 >> 30'."
  pandas on measurements.csv: 14990; exported CSV equal to pandas: true
```

The Playwright flow covers these steps in order:

1. Jump to the middle and the end of the 49 516-row table; only the visible
   200-row blocks load.
2. Build the filter with the builder rows. The preview equals the canonical
   text.
3. Switch to text mode and type `solidity >> 0.9`. The clause is marked inline
   with the server message, and Apply is refused.
4. Restore the text and switch back to the builder.
5. Save the filter as "Large solid", clear it, and re-apply it from the saved
   list.
6. Export the CSV and check its header and row count.
7. Brush the histogram.
8. Add "Major axis (µm)" with the column chooser.
9. Select a row by keyboard.
10. Run an axe check (no serious or critical WCAG 2.1 A/AA violation).
11. Press Show in viewer.

The Russian test opens the same view with `locale: ru` and the saved filter
applied, and runs axe again.

## Latency on the 49 516-row run

| Operation | Measured |
|---|---|
| Table jump to the middle / the end until every visible row is filled (browser, includes Playwright polling) | 151 ms / 190 ms |
| `GET …/measurements/summary` response end in the browser (histogram 40 bins, scatter sample 2 000, stats) | 39–52 ms; 19–30 ms in an earlier run without a concurrent Cellpose job |
| stdio MCP `measurements` call with the filter, sorted, 5 rows (client side) | 32–47 ms |
| App, warm (embedded probe): filtered and sorted 200-row page at offset 25 000 / summary / filter check | about 21 ms / 15 ms / 1.4 ms |
| App, cold table load (CSV to typed frame) | 78 ms |
| Streamed CSV export of the 14 990 matching rows, all 28 columns | about 0.7 s |

## Visual review against the Overview Measurements block

The reference is `docs/design/workspace_overview_v1.png`, bottom row
("Measurements" table, "Area distribution" histogram and "Area vs. mean
intensity" scatter). The full-width tab keeps that block's language and gives it
the tab's space:

* **Table:** dense monospace rows, a magenta primary-selection row with an
  outline, and sortable headers.
* **Histogram:** magenta bars for the matching objects over grey bars for all
  objects, plus a dashed median marker and a cyan marker for the selected
  object.
* **Scatter:** cyan points, and the selected object as a magenta ring.
* **KPI tiles:** in the concept's colours (cyan count, magenta median, green
  mean, amber border objects).

The filter panel is the expanded form of the block's one-line filter field. It
has builder rows, the canonical text and saved filters. Screenshots:

* `measurements_task_0012.png`: English, brushed filter, a column added and
  row #4 selected.
* `measurements_task_0012_ru.png`: Russian, with the saved filter "Large solid"
  applied.
* `measurements_task_0012_viewer.png`: Images after Show in viewer, with #4
  in the inspector and the viewer zoomed onto it.

## Verifier findings fixed

Re-run after the verification round (same F2-XL run, 49 516 objects):

* **One grammar everywhere.** The server patterns are ASCII-only (`re.ASCII`),
  so `area_um2 > ３０` is rejected as in the Studio. Every REST filter
  parameter accepts up to 4096 characters, so text over 1024 characters gets the
  grammar's own error. The parity probe gave identical code, field and message
  on page, check, summary, CSV and stdio MCP for all 16 invalid filters, and
  identical counts and labels for all 20 valid ones.
* **The Studio parser mirrors the server.** It enforces 1024 characters and 16
  clauses, accepts only ASCII digits and white space, and spells numbers as
  Python `repr` does (`5e-05`, `1e+16`). The Measurements tab sends the applied
  text unchanged. A filter the server rejects shows its error, the objects
  line reads "Filter not applied" and Export is disabled. A µm filter carried
  over to a run without pixel size opens in text mode with the localised
  units error.
* **Filter panel.** Builder has at most 16 rows, the Builder toggle refuses
  unreadable text (also from the keyboard), and "Add condition" moves focus to
  the new row. Enter in the saved-filter name field saves. Names with `/` or
  `\`, and `.` and `..`, are rejected. Parse errors are localised. A new
  filter or sort scrolls the table to row 1.
* **Export streaming.** CSV is written in 1000-row chunks. On this host each
  10 000-row `to_csv` held the interpreter lock for about 0.7 s. Three runs
  each with one or two exports streaming:

  | Measure | 10 000-row chunks | 1000-row chunks |
  |---|---|---|
  | Worst summary latency, one export | 300–360 ms | 140–170 ms |
  | Worst sorted 200-row page latency, two exports | 800–1260 ms | 390–490 ms |
  | Time to first byte | 850–990 ms | 380–570 ms |
  | Median summary latency, one export | about 20 ms | about 100 ms |

  The median summary latency rises, but no request now stalls behind a long
  chunk.

`e2e/measurements.spec.ts` passed again with the fixed Studio (both tests), and
the three screenshots were refreshed.

## Files

* `docs/evidence/measurements_task_0012.md`: this record.
* `docs/evidence/measurements_task_0012_parity.json`: the MCP, pandas, export
  and Studio counts and timings.
* `docs/evidence/measurements_task_0012.png`, `measurements_task_0012_ru.png`
  and `measurements_task_0012_viewer.png`.

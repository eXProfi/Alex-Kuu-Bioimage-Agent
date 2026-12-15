# task_0013 — W6 on F5 in Home (acceptance 1–5), folder drop and design check

Workstation scenario W6 ran end to end in the installed Chrome (Playwright,
`BIA_E2E_CHANNEL=chrome`, 1920 × 1080) against `bia serve` on
`127.0.0.1:8851`. The server used a scratch copy of the pinned F5 `BIA_HOME`
(BBBC013 plate, 96 single-plane OME-TIFF fields; `bia fixtures fetch f5`
ready) with `BIA_OFFLINE=1` and Cellpose 3.1.1.3 on CPU. The spec is
`web/e2e/home.spec.ts`. Date: 2026-12-15.

## Runs

| Test | Result |
|---|---|
| Home previews the F5 plate and rejects folders outside the data root | passed (12 s) |
| Home finds a picked or dropped folder in the data root by its name and file listing | passed (7 s) |
| Home W6 on F5: scan, confirm with a channel override, layout, whole-plate analysis | passed (53.1 min) |
| Home W6 results equal the Experiment tab and REST; reports and Methods | passed (17 s) |

Each test asserts zero serious or critical axe-core findings (WCAG 2.1 A/AA)
on the English view, and the preview, locate and results tests also assert zero on the
Russian view. Each test also asserts that the page logged no console error and
no uncaught page error. The single expected failed resource is the intended 403 for `../outside`.

## W6 steps (test "Home W6 on F5")

1. The user enters `f5/plate` and selects **Scan folder**. The stepper moves to
   *Check detection*. Auto-detection reports 96 OME-TIFF fields in a 96-well
   plate with one field per well and one Z plane. It assigns DNA (DRAQ) to
   nuclei with high confidence and FKHR-EGFP to marker with high confidence.
   It flags the missing pixel size in amber.
2. **Confirm detection** saves the Experiment as revision 1, named *F5 W6 Home*,
   with preset *Marker-positive nuclei*. The stepper moves to *Choose analysis*.
3. **Override.** In *Review and change detected values*, the user swaps the
   channels so nuclei becomes channel 1 and the marker becomes channel 2.
   *Analyze whole experiment* is disabled until **Save channels** is selected.
   Saving creates revision 2 and REST reports `nuclear_channel 0` and
   `marker_channel 1`.
   **Undo channel change** creates revision 3 and restores the detected values,
   `nuclear_channel 1` and `marker_channel 0`. The override therefore exists
   as a stored revision and the undo is also a stored revision.
4. The user imports the layout `f5/layout.csv` with **Import layout CSV…**,
   which creates revision 4 with 20 conditions. *Reference condition* shows
   *No drug*, and REST returns the same reference.
5. **Analyze whole experiment** creates revision 5, which links the batch.
   Batch `batch_20261214T235134Z_a0446040` ran 96 Cellpose CPU fields from
   23:51:34Z to 00:44:01Z, about 52.5 min. All 96 succeeded and none failed.
   Home showed the progress bar and the stepper moved to *Results*.
   No finished runs were reused. A new Experiment receives a new idempotency
   key, and the Batch reuses runs only within the same experiment, for example
   through the watch folder. The whole plate was therefore segmented again.
6. Results summary, figure, example wells, condition table and Auto report
   appear. Screenshot: [run, English](home_task_0013_w6_run_en.png). That
   screenshot was taken before the layout control was restyled; the browser
   still showed its native file input, see "Design comparison".

## Numbers (test "Home W6 results")

These are the REST results for Experiment `exp_20261214T235133Z_2fee1184`.
The readout is `positive_pct` with threshold 69.27, the 95th percentile of the
reference wells. The test is Kruskal–Wallis followed by Dunn with Holm
correction. Kruskal–Wallis gives H = 81.1, df = 19, p = 1.19 × 10⁻⁹. Home
shows 19,754 nuclei, *No drug 4.87 → LY294002 10 µM 61.3*, *Kruskal–Wallis
p < 0.001* and *QC: 3 wells flagged*.

| Condition | Wells | Median % positive |
|---|---|---|
| No drug | 16 | 4.86964 |
| Wortmannin 0.98 nM | 4 | 6.407 |
| Wortmannin 1.95 nM | 4 | 10.0868 |
| Wortmannin 3.91 nM | 4 | 17.3536 |
| Wortmannin 7.81 nM | 4 | 25.7428 |
| Wortmannin 15.63 nM | 4 | 55.5123 |
| Wortmannin 31.25 nM | 4 | 60.8153 |
| Wortmannin 62.5 nM | 4 | 57.5984 |
| Wortmannin 125 nM | 4 | 53.3061 |
| Wortmannin 150 nM | 4 | 57.8305 |
| Wortmannin 250 nM | 4 | 50.9068 |
| LY294002 0.31 µM | 4 | 10.3428 |
| LY294002 0.63 µM | 4 | 8.12154 |
| LY294002 1.25 µM | 4 | 15.4905 |
| LY294002 2.5 µM | 4 | 18.5906 |
| LY294002 5 µM | 4 | 47.1478 |
| LY294002 10 µM | 4 | 61.3021 |
| LY294002 20 µM | 4 | 54.9192 |
| LY294002 40 µM | 4 | 48.8715 |
| LY294002 80 µM | 8 | 53.5677 |

- **Home equals REST.** Every row of the Home table *Results by condition*
  matches `stats.groups` exactly: name, number of wells and median, formatted
  with `Intl.NumberFormat('en', {maximumFractionDigits: 2})`. The *nuclei*
  tile equals the sum of the non-excluded well counts in
  `/api/experiments/{id}/wells`.
- **Home equals the Experiment tab.** The test opens the Experiment tab on the
  same project with readout *% marker-positive* and test *Kruskal–Wallis +
  Dunn*. The tab shows the 19 comparisons, and each *median difference* cell
  equals the REST `median_difference`. Each REST difference equals the Home
  condition median minus the Home *No drug* median. The largest deviation is
  6 × 10⁻⁵, which comes from REST rounding values to 6 significant digits.
- **Same as the CLI.** The earlier `bia quick f5/plate --preset
  marker-positive` project, `exp_20261212T014624Z_5c847f0b`, made on the
  original F5 home, gives identical per-well counts in all 96 wells. Its 20
  condition medians and its omnibus p are also identical, so Cellpose on CPU is
  deterministic on this plate.
- **Repeated layout import.** Importing the same layout CSV again through the
  localized button is a no-op edit. The revision and the batch are unchanged,
  and the statistics stay equal.

## Report and Methods (acceptance 5)

- The Home *Methods* paragraph equals REST `methods_text`. After **Copy**
  (accessible name *Copy the Methods text*), `navigator.clipboard.readText()`
  returns exactly the same text. The paragraph names the reader (ome-tiff), the
  engine, model and version (cellpose 3.1.1.3, nuclei, torch 2.15.0+cpu), the
  estimated diameter and all segmentation parameters. It also names the preset
  (*marker-positive v1*), the unit of analysis (the well, 96 wells in 20
  conditions), the threshold rule, the test and correction, and IC50 fits for
  both compounds.
- **Export PDF** downloads `exp_…_report.pdf`, a 240 KB file with the `%PDF-`
  header, 6 page objects and 4 embedded images. **Export HTML** downloads
  `exp_…_report.html`, a 1.29 MB file. The HTML contains 4 figures, the
  project name, *Methods*, *Kruskal*, *cellpose 3.1.1.3*,
  *marker-positive v1*, *unit of analysis* and the template version.

## OS folder drop and Choose folder (test "picked or dropped")

- **Choose folder…** is a real button. The test focuses it and presses Enter,
  which opens the native directory chooser through the `filechooser` event.
  It receives the local plate folder. `POST /api/quick/locate` answers
  `{status: found, folder: f5/plate}`, and the confined scanner then reports
  96 detected.
- A drop event with File and Directory Entries API doubles exercises the same
  walk code as a real `FileSystemDirectoryEntry`. Playwright cannot drag from
  the desktop, so the doubles stand in for it. The test checks three drops:
  - A loose file gives *Drop a folder, not individual files.* and sends no
    request.
  - The same name with one file size changed returns `not_found`. Home shows
    *No folder named plate with the same 96 files is in the Studio data root…*
    and opens the server folder browser. The test checks this in English and
    Russian.
  - The real listing returns `found` and Home scans `f5/plate`.
- Backend guarantees are covered by `tests/product/test_quick_locate.py`
  (15 tests):
  - The search stays within the data root and does not follow links or
    junctions.
  - Requests are limited to a 2 MiB body and 5000 files, and the search to
    20,000 directories at depth 8.
  - Two matching folders return `ambiguous`.
  - An invalid listing returns 422.
- Web unit tests in `web/src/lib/folderDrop.test.ts` cover nested walks,
  batches of entries, the problem cases and the picker listing.

## Design comparison (`docs/design/panel_home_wizard_v2.png`)

I viewed the screenshots region by region:
[detection, English](home_task_0013_w6_detect_en.png),
[detection, Russian](home_task_0013_w6_detect_ru.png),
[results, English](home_task_0013_w6_en.png),
[results, Russian](home_task_0013_w6_ru.png),
[report and bottom row, English](home_task_0013_w6_report_en.png) and
[report and bottom row, Russian](home_task_0013_w6_report_ru.png).

| Region | Matches | Differences |
|---|---|---|
| Quick analysis stepper | 4 numbered steps with check marks and the current step highlighted | none |
| Drop zone | Dashed zone, format chips, *Choose folder…* | The watch toggle sits in the Watch folder panel because a watch needs a confirmed experiment |
| Auto-detection | Check or amber row per item: format, plate, fields per well, Z with best focus, channel → role, pixel size, nucleus diameter; amber warning box | The design's "3 wells out of focus" is a QC result, shown after analysis in the QC tile |
| Preset cards | 3 × 2 radio cards with inputs and outputs; selected card highlighted | No time estimate line, because no measured basis exists |
| Results summary | Tiles for nuclei, reference → most shifted condition, p value and QC; condition figure; 3 example wells; condition table | The figure is the shared box plot of the Experiment reports, not a bar chart |
| Auto report | Report card with figure, Methods, Copy, Export PDF, Export HTML, figure SVGs | none |
| Recent projects | Table of project, date (UTC) and status with status dot | none |
| Watch folder | Folder, settle time, start and stop, status | none |
| Help | Ask box and three suggested questions that open the Assistant | none |

The comparison found real mismatches, which were fixed and then
re-screenshotted:

- The layout control showed the browser's native file input, with text in the
  operating-system language ("Выберите файл") in the English UI. It is now a
  localized **Import layout CSV…** button with a status line *20 conditions
  assigned*.
- The *Seconds without file changes* field overflowed the Watch folder panel.
- The condition table stretched three columns over the full width.
- The detection summary did not show the nucleus diameter row that the design
  has. It now shows *automatic, estimated per field*, or the chosen value in
  px.
- After *Copy*, the button read *Copied* while its accessible name stayed
  *Copy the Methods text*. axe reported this as serious
  (`label-content-name-mismatch`). The shared `CopyButton` now names its copied
  state.

Known: the server-generated figures in the report are labelled in English in
both UI languages, as in the Experiment tab.

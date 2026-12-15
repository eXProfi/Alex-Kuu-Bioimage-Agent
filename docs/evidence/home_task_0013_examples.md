# task_0013 — Home empty state with two example projects and preset time estimates

Scope items of the card: "Web: Home tab S13 and the empty state with two example
projects" and the preset-card time estimate of `panel_home_wizard_v2.png`
("≈ … min" on every preset card; corrected in the specification to "computed
per preset from the plan, not one fixed value"). The design's watch toggle in
the drop zone is not built: Watch needs a confirmed experiment and stays in its
own panel. Date: 2026-12-15.

## Setup

Installed Chrome (Playwright, `BIA_E2E_CHANNEL=chrome`, 1920 × 1080) against two
`bia serve` processes of this checkout, spec `web/e2e/home-examples.spec.ts`:

| Server | `BIA_HOME` | Contents |
|---|---|---|
| `127.0.0.1:8851` (`BIA_URL`) | new empty scratch directory, network allowed | no experiments, no runs, no data |
| `127.0.0.1:8852` (`BIA_E2E_RUNS_URL`) | scratch copy of the F5 W6 store | one saved experiment, the F5 plate and layout, 96 finished Cellpose 3.1.1.3 CPU runs on 640 × 640 fields |

| Test | Result |
|---|---|
| Home empty state offers the two example projects (en, ru) | passed (5 s) |
| with saved experiments the examples stay reachable and the F5 example opens with an estimate | passed (11 s) |
| the synthetic example opens by keyboard in the scan and confirm flow and is analysed | passed (1.1 min) |

Every test asserts zero serious or critical axe-core findings (WCAG 2.1 A/AA)
on each checked view and no console error or uncaught page error.

## Empty state (server 8851)

With no saved experiment, *Recent projects* shows "No saved experiments yet.
Start with an example project or scan your own folder." and, instead of an empty
table, two example cards. *Auto-detection* adds a one-line pointer to them.

* **Synthetic 6-well plate** — offline; data "generated on this computer, no
  download"; layout `demo/plate_layout.csv`; button **Create and open**.
* **BBBC013 drug plate** — data "32.4 MB download from the Broad Bioimage
  Benchmark Collection"; licence link **CC BY 3.0** to
  `https://bbbc.broadinstitute.org/BBBC013` (citation in its title); layout
  `f5/layout.csv`; button **Download 32.4 MB and open**. The size and licence
  are visible before anything is fetched. Russian: "Скачать 32,4 МБ и открыть".

![Empty state, English](home_task_0013_examples_en.png)
![Empty state, Russian](home_task_0013_examples_ru.png)

Compared with the design: the design draws only the populated Home; S13 in the
specification defines the empty state as the drop zone plus two example
projects. The cards reuse the preset-card style (raised panel, cyan icon, rule
between description and facts).

## Offline example by keyboard, real detection and analysis (server 8851)

Focus starts on the Home tab; Tab reaches **Create and open**, Enter activates
it. `POST /api/quick/examples/synthetic-plate/prepare` wrote six two-channel
OME-TIFF fields and the layout CSV under `<data_root>/demo` in the request.
Home then filled `demo/plate` into *Folder in the data root*, moved focus there,
and the real detection (`POST /api/quick/detect`) reported 6 OME-TIFF fields,
a complete 6-well plate, one field per well, one Z plane, channel `nuclei` →
nuclei and `marker` → marker (both high confidence), 0.5 × 0.5 µm pixels and no
warning. Every preset card showed "No time estimate yet: no comparable finished
runs in this store." **Confirm detection** saved the experiment, and **Analyze
whole experiment** finished "6 of 6 fields complete, 0 failed" with Cellpose
CPU.

![Synthetic example detected, English](home_task_0013_examples_detected_en.png)

Per-well results of that run (REST `wells`): 30–34 nuclei per well; median
nuclear marker mean 241 and 247 (Control, 0 % positive), 262 and 256 (Low,
30 %, median nucleus still negative), 1 201 and 1 085 (High, 70 %). Run durations:
23.0 s for the first field (model load), then 7.1–8.1 s. Reopening the example
afterwards (via **Examples**) showed the measured estimate on every preset card,
"from your recent runs on CPU (n = 6)"; REST returned `{"fields": 6,
"seconds": 46.1, "per_field_seconds": 7.68, "runs": 6, "device": "cpu"}`.

## Saved experiments, F5 example and estimate (server 8852)

*Recent projects* lists the saved experiment and has an **Examples** toggle
button (`aria-pressed`), operated with Enter. The BBBC013 card then reads
"present in f5/plate" with the CC BY 3.0 link; **Open example** (Enter)
scanned `f5/plate`: 96 detected, 96-well plate. Each preset card shows
"**about 57 min** · from your recent runs on CPU (n = 20)": the median
35.62 s of the newest 20 comparable runs × 96 fields = 3 419.6 s. The same
number is printed by
`bia quick f5/plate --preset marker-positive --dry-run` on that store:
"Estimated time: about 57 min (median 35.62 s per field from your last 20 runs
on CPU)." Russian: "около 57 мин · по вашим недавним запускам на CPU (n = 20)".

![Preset estimates, English](home_task_0013_examples_estimate_en.png)
![Preset estimates, Russian](home_task_0013_examples_estimate_ru.png)

## Background download, progress and cancellation

The BBBC013 download was not run against the network in this proof (its data was
already present in the copied store). `tests/product/test_quick_examples.py`
drives it through REST with pinned test data served by an in-process HTTP
transport: the prepare call returns 202 with `state: running` while the archive
is still pending; a repeated prepare returns the same running preparation;
progress reaches `bytes_done == bytes_total` and `progress 1.0`; only the plate,
layout and `SOURCES.txt` are written (no vendor samples requested). Cancel
during the download ends in `cancelled` with error `CANCELLED` and no plate
image; a new prepare then succeeds. Offline mode refuses with 502
`SOURCE_UNREACHABLE` and writes nothing.

## Live BBBC013 download (lead check, 2026-12-15)

The download path above was also run against the real network, not only the
mock transport. In a fresh scratch `BIA_HOME`, `build_app()` then
`App.prepare_quick_example("bbbc013")` started the background download, and
`App.quick_examples()` was polled until it finished. The download took 9.2 s
and moved 32,405,205 of 32,405,205 bytes through the `download` and `convert`
stages; the state was `succeeded`, `ready` true. The plate was written to
`f5/plate`, with `f5/layout.csv`. `App.scan_folder("f5/plate")` then detected
96 fields on a 96-well plate.

# Experiment statistics evidence — task_0014

Recorded 2026-12-10 on the development workstation (Windows 10, CPU only,
Cellpose 3.1.1.3 `nuclei`, Oracle JDK 21.0.8 for Bio-Formats). Every number
below comes from the commands shown, run against the worktree code with a
scratch `BIA_HOME` outside the repository; nothing is mocked. The files named
`experiment_task_0014_*` next to this page are the durable outputs.

## Data: fixture F5

```
$ bia fixtures fetch f5
```

* **Plate**: BBBC013 v1 (U2OS FKHR-EGFP cytoplasm-to-nucleus translocation,
  CC BY 3.0, Ilya Ravkin), 96 wells, converted locally to two-channel
  OME-TIFF `f5/plate/BBBC013-NN-R-CC.ome.tif` (channel 0 FKHR-EGFP, channel 1
  DNA (DRAQ), 640 × 640, no pixel size in the source). The layout CSV
  `f5/layout.csv` ([copy](experiment_task_0014_f5_layout.csv)) is derived from the published plate
  map: No drug (16 wells), Wortmannin 0.98–250 nM (10 concentrations × 4),
  LY294002 0.31–80 µM (9 concentrations × 4, 80 µM × 8).
* **Vendor samples**: one CC BY 4.0 OME sample per format (`f5/vendor/*`,
  creators in `SOURCES.txt`). Pins in `src/bioimage_agent/groundtruth/f5_plate.json`.

## Acceptance 1 — vendor formats, with and without Java

`bia inspect REF --json` on each sample, once with Java on PATH and once with
`JAVA_HOME` unset and every Java entry removed from PATH
([readers.json](experiment_task_0014_readers.json)):

| Format | Reader | T, C, Z | Channels | Pixel size x/y, z (µm) | Well | Without Java |
|---|---|---|---|---|---|---|
| CZI | bioio-czi 5.0.1 | 1, 3, 21 | TagYFP, mRFP1.2, TL DIC | 0.2048, 0.35 | E01 (Zeiss metadata) | opens (exit 0) |
| ND2 | bioio-nd2 2.5.0 | 13, 1, 1 | pdt-405 | 0.37, — | — | opens (exit 0) |
| LIF | bioio-lif 3.2.0 | 2, 2, 3 | Green, Red | 3.968, 6.228 | — | opens (exit 0) |
| OIR | bioio-bioformats 1.3.2, Bio-Formats 8.5.0 | 32, 1, 1 | CH3 | 1.243, — | — | `READER_UNAVAILABLE`, exit 3 |
| VSI | bioio-bioformats 1.3.2, Bio-Formats 8.5.0 | 5, 2, 18 | 488/640_50um_1x (×2) | 0.065, 0.2 | — | `READER_UNAVAILABLE`, exit 3 |

Without Java the message is "No Java runtime found for Bio-Formats (OIR,
VSI)." with the recovery "… install one (for example Eclipse Temurin 21 from
https://adoptium.net) and set JAVA_HOME or put java on PATH, then restart the
server. Zeiss CZI, Nikon ND2, Leica LIF and the other formats work without
Java." `tests/product/test_microscope.py` asserts the same values
(`BIA_TEST_F5_HOME=<scratch home>`: 2 passed).

## W7 on F5 from the command line (Cellpose)

```
$ bia experiment create "BBBC013 FKHR-GFP translocation (plate 1)"      revision 1
$ bia experiment layout EXP --import f5/layout.csv                      revision 2: 20 conditions, 96 wells, reference No drug
$ bia experiment images EXP --folder f5/plate --confirm                 revision 3: 96/96 wells from file names
$ bia experiment analyze EXP --nuclear 1 --marker 0                     revision 4: batch_20261210T123557Z_fa7371ce
96 images: 96 done, 0 failed, 0 cancelled, 0 running, 0 queued          (35.4 s per image on CPU)
```

Full log: [f5_analyze.txt](experiment_task_0014_f5_analyze.txt). The first `bia experiment stats` flagged
three wells as nuclei-count outliers (Tukey far-out fence 3 × IQR; focus and
edge effect passed):

```
QC count_outliers: warn; Median 200 nuclei per well; 3 of 96 wells outside. [A01, G01, H01]
$ bia experiment exclude EXP A01 G01 H01                                 exit 2: Missing option '--reason'
$ bia experiment exclude EXP A01 G01 H01 --reason "QC nuclei-count outlier: above the Tukey 3xIQR fence of the plate"
                                                                         revision 5
$ bia experiment stats EXP --out f5_kd
$ bia experiment stats EXP --test welch_games_howell --out f5_wgh
```

Result (Kruskal–Wallis + Dunn, Holm; nuclear/cytoplasmic FKHR-EGFP ratio per
well; [full table](experiment_task_0014_f5_stats_kruskal_dunn.txt),
[JSON](experiment_task_0014_f5_stats_kruskal_dunn.json)):

* 93 of 96 wells analysed; Kruskal–Wallis H = 84.63, df 19, p = 2.92 × 10⁻¹⁰.
* Wortmannin ≥ 31.25 nM and LY294002 ≥ 10 µM differ from No drug after Holm
  (adjusted p 3.3 × 10⁻⁶ … 0.0041); all lower doses are `ns`.
* Wortmannin IC50 = 11.07 nM (95 % CI 10.26–11.94), Hill −3.54, R² 0.986;
  LY294002 IC50 = 4.695 µM (95 % CI 4.41–5.00), Hill −3.06, R² 0.991
  (38 wells: G01 and H01 excluded).
* Welch ANOVA + Games–Howell: F = 408.6, df 19, p = 8.5 × 10⁻²⁵
  ([table](experiment_task_0014_f5_stats_welch_games_howell.txt),
  [JSON](experiment_task_0014_f5_stats_welch_games_howell.json)).

## Acceptance 3 — exclusions need a reason, which reaches the exports

* CLI without `--reason`: exit 2, nothing written; the domain op rejects a
  reason shorter than 3 characters after trimming whitespace
  (`INVALID_ARGUMENT`), and the Studio's
  Exclude button stays disabled until a reason is typed (Playwright).
* The reason appears in [per_well.csv](experiment_task_0014_f5_per_well.csv) and
  [tidy.csv](experiment_task_0014_f5_tidy.csv) (`excluded=true`,
  `exclusion_reason`), in the Methods text
  ([methods.txt](experiment_task_0014_f5_methods.txt): "3 wells were excluded
  before analysis: A01 (QC nuclei-count outlier: …); G01 (…); H01 (…)"), in
  `StatsResult.exclusions` and in the Studio's QC banner.

## Acceptance 4 and 5 — statistics and IC50 equal an independent script

`scripts/stats_parity.py` reads only `per_well.csv` and `result.json` and
recomputes with scipy (`kruskal`, `mannwhitneyu`), scikit-posthocs 0.19.0
(`posthoc_dunn`, `posthoc_games_howell`), statsmodels 0.15.0 (Holm,
`anova_oneway`) and its own `least_squares` 4PL fit:

```
$ python scripts/stats_parity.py f5_kd  --report experiment_task_0014_parity_kruskal_dunn.json         166/166 checks passed
$ python scripts/stats_parity.py f5_wgh --report experiment_task_0014_parity_welch_games_howell.json   167/167 checks passed
```

Checked per condition: n wells, median, tested; per comparison: n wells
(condition and reference), median difference, raw p, adjusted p, Cliff's
delta; omnibus statistic and p (Welch df2); per compound: fit wells, IC50,
CI low, CI high (tolerance 1 %). Largest relative difference over all float
checks: 4.7 × 10⁻⁶. Conditions with fewer than 3 wells are descriptive only,
and cell-level values are never tested ("Unit of analysis: the well (not the
cell), to avoid pseudoreplication" in the result notes, the UI and the Methods
text). `tests/product/test_experiments.py` repeats the parity on synthetic
data (KW/Dunn/Holm, Welch/Games–Howell, Cliff's delta, 4PL within 1 %).

## Acceptance 6 — SVG in Inkscape, PNG at 300 dpi, tidy table in pandas and R

* PNG: Pillow reports `dpi = (299.9994, 299.9994)` (pHYs 11811 px/m) for
  [conditions](experiment_task_0014_f5_conditions.png) (3750 × 1080),
  [dose_response](experiment_task_0014_f5_dose_response.png) (2160 × 960) and
  [heatmap](experiment_task_0014_f5_heatmap.png) (1992 × 1278).
* SVG: Inkscape 1.4.3 (Debian package in the official `r-base:4.5.2` Docker
  image; files copied in with `docker cp` to a named volume) opened all four
  SVGs, listed their objects (`--query-all`: 590, 480, 158, 337) and exported
  them to PNG; text stays text (47, 40, 30, 29 `<text>` elements).
  [Inkscape's rendering of dose_response.svg](experiment_task_0014_f5_dose_response_inkscape.png).
* R 4.5.2 `read.csv(fileEncoding = "UTF-8")` and pandas 3.1.2 read
  `tidy.csv` (480 rows × 15 columns `experiment_id, revision, well, row,
  column, condition, compound, concentration, unit, replicate, excluded,
  exclusion_reason, metric, value, n_objects`) and `per_well.csv` (96 × 18);
  µ survives in condition names ([log](experiment_task_0014_r_inkscape_pandas.txt)).

## Acceptance 7 — MCP `experiment_stats`

```
$ python scripts/mcp_smoke.py --offline --stdio-cmd "python -m bioimage_agent mcp --transport stdio" \
    --experiment exp_20261210T123501Z_67be06b1 --out experiment_task_0014_mcp.json
PASS tools_list                          8009 B   (nine tools, budget 8192)
PASS experiment_stats_kruskal_dunn      13997 B   (budget 16384)
PASS experiment_stats_welch_games_howell 14045 B
PASS experiment_resources                per_well.csv as text, conditions.png as blob (300 dpi)
... every J1 and batch step PASS; PASSED
```

The `StatsResult` in the transcript ([mcp.json](experiment_task_0014_mcp.json))
is identical, key for key, to the CLI's `result.json` for both test families
(null fields dropped on both sides); the REST endpoint and the CLI call the
same `App.experiment_stats` (`test_plate_experiment_end_to_end` compares App,
REST and MCP).

## Acceptance 2 — painting equals CSV import, undo, stale revision (Studio)

`web/e2e/experiment.spec.ts` against `bia serve --port 8831` (scratch home,
data root with F5), installed Chrome (`BIA_E2E_CHANNEL=chrome`), 1920 × 1080
([log](experiment_task_0014_playwright.txt)):

```
ok 1 Experiment: painting equals the layout CSV import and Ctrl+Z undoes (7.6s)
ok 2 Experiment W7 on F5: import, analysis, statistics, exclusion with reason, exports and a stale revision (3.9m)
```

1. Two conditions added in the Conditions table and dragged onto A01–B03 and
   C01–C03, a mistaken stroke D01–D06, Ctrl+Z → revision 7 equals revision 5;
   a second experiment imports the same layout as a UTF-8 CSV with BOM →
   conditions (IDs, colours), wells and replicates equal the painted document.
2. W7 with the baseline engine (minutes instead of an hour): layout CSV
   import, folder preview (96 files, 96 mapped) and confirmation, analysis,
   statistics table rows = comparisons, both test families, exclusion of H12
   (disabled without reason; with reason the banner, the well label, the tidy
   table and the Methods text carry it), SVG download, PNG with pHYs 11811.
3. Another client renames the experiment (`POST /edit` with the shown
   revision): the banner "Revision N+1 was saved elsewhere." appears while the
   document stays on revision N; painting on it returns `REVISION_CONFLICT`
   (409, nothing written: the server stays at N+1), the banner "This
   experiment was changed elsewhere; your edit was not saved." offers Reload,
   which shows revision N+1.
4. axe-core: no serious or critical violation in English and Russian.

Screenshots: [studio](experiment_task_0014_studio.png),
[full height](experiment_task_0014_studio-full.png),
[conflict](experiment_task_0014_studio-conflict.png),
[Russian](experiment_task_0014_studio-ru.png). Compared with
`docs/design/panel_experiment_stats_v2.png` region by region: plate layout
with legend (two columns for 20 conditions), conditions & groups, import,
results by condition (server SVGs), statistics with the unit-of-analysis
note, per-well heatmap with excluded wells hatched, QC sparklines with the
exclusion banner, figures (SVG/PNG 300 dpi), Methods text with copy, data
export and sample gallery are all present. Differences: figures are rendered
by matplotlib on white (publication export) rather than on the dark theme,
and QC detail sentences and the Methods text come from the server in English
in both locales.

## Unit and suite results

`BIA_TEST_F5_HOME=<scratch home> pytest tests/product -p no:cacheprovider`:
393 passed (8 min 14 s), including `test_experiments.py` (17) and
`test_microscope.py` (2); `pytest tests/test_product_architecture.py
tests/test_entrypoints.py`: 21 passed; web: lint, typecheck, 157 unit tests and
build pass; `bia export-schemas --check`, `scripts/check_architecture.py`,
`web/scripts/check-catalogs.mjs` (1014 keys in en and ru) and
`scripts/validate_tasks.py` pass.

## Review fixes (verifiers stats-parity and studio-w7)

Re-run on a copy of the F5 home (`exp_20261210T123501Z_67be06b1`, A01, G01
and H01 excluded), `bia serve` on port 8835, stats cache emptied:

- **F5 numbers unchanged.** Kruskal–Wallis/Dunn and Welch/Games–Howell:
  omnibus, all comparisons (median difference, Cliff's delta, p, adjusted p,
  verdict) and both IC50 fits are identical to the parity reviewer's REST
  capture of the same data.
- **All wells identical** (`positive_threshold` 1e12, metric `positive_pct`):
  `omnibus: null`, no comparisons, the note "Kruskal–Wallis is undefined: all
  wells have the same value …", and no p-value in the Methods text, for both
  test families (was H = 0, p = 0, "p < 0.0001"). Stats results are keyed by a
  rule version, so results computed before the fix are recomputed.
- **Many conditions.** 31 conditions × 3 wells: REST 200 with all 31 groups
  and 30 comparisons (17,945 B); with 21 more conditions without wells: REST
  200, 52 groups (22,765 B); was 413 `INPUT_TOO_LARGE`. Over MCP stdio the same
  calls are 16,011 B and 15,757 B on the wire (`truncated: true`, the
  reference kept, a note naming `files.uri` + `result.json`); reading that
  resource returns all 31 (52) groups.
- **Non-finite numbers.** `concentration: Infinity` and
  `positive_threshold: NaN` → 422 `INVALID_ARGUMENT` naming the field; nothing
  written.
- **Undo across the analysis.** Restoring revision 3 keeps the analysis block
  (nuclear 1, marker 0, the batch); `marker_ratio` statistics stay available.
- **QC.** With the flagged wells excluded, `count_outliers` passes and its
  detail says "Already excluded: A01, G01, H01."; the Studio writes wells
  zero-padded.
- **Studio (Chrome, Playwright).** Results by condition use dark on-screen
  SVGs ([results](experiment_task_0014_review_results.png)); compounds get one
  hue with concentration shades ([plate](experiment_task_0014_review_palette.png));
  the gallery shows the overlay cropped around a median-size nucleus
  ([gallery](experiment_task_0014_review_gallery.png)); "Nuclei counted" for
  No drug is 3,092 = `n_objects`; IC50 uses three significant digits; the
  Confirm button is disabled when the preview equals the stored mapping; the
  plate and heatmap grids have one tab stop each, arrow keys move, Shift+arrows
  span A2–C3 and Enter painted those six wells; Russian shows "4 против 15";
  axe-core: no serious or critical issue in English and Russian; no console
  errors.

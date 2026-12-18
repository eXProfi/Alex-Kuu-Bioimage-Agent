# Batch jobs evidence — task_0007

Recorded 2026-12-10 on the development workstation (Windows 10, CPU only,
Cellpose 3.1.1.3 `nuclei`). Every number below comes from the commands shown;
nothing is mocked. The run store and data root were a scratch `BIA_HOME`
outside the repository; the durable results are the files listed at the end.

## Data

* **b20**: BBBC039 v1 (U2OS nuclei, Hoechst, CC0), test images 11–30 of
  `metadata/test.txt`, disjoint from the 10 F3 images. Pinned by size and
  SHA-256 in `src/bioimage_agent/groundtruth/b20_bbbc039.json` and fetched with
  HTTP range reads from the public archives:

  ```
  $ bia fixtures fetch b20          (14.8 s)
  b20: images/IXMtest_D01_s1_w181AE787C-B5EE-4150-A90E-2FE43165C32E.tif verified
  ...
  id   name                                                             present  ready  licence
  b20  BBBC039 v1 nuclei, test images 11-30 (batch fixture, 20 images)  20/20    yes    CC0 1.0
  ```

* **proof20**: the 20 b20 images copied to `<data root>/proof20`, with item 3
  (`IXMtest_D08_s7_w1F476A544-…tif`) truncated to its first 1024 bytes on
  purpose (SHA-256 `4ec433e7…a84841` instead of the pinned `6d403228…28794`).
* **IDR idr0062 experimentA** (project 801, dataset 7754 "Blastocysts",
  11 images), browsed live through the IDR JSON API.

## 1. 20 images, one unreadable: 19 runs and one structured error

### Run A — start, then cancel from a second process

```
$ bia batch --folder proof20 --engine cellpose --idempotency-key proof-b20-k1 \
    --summary-csv runA_summary.csv --summary-json runA_summary.json
batch_20261210T064636Z_c4e0203a: 20 images, 20 to run (key proof-b20-k1)
[1/20] IXMtest_D01_s1_w1…tif: succeeded 94 objects in 23.6 s
[2/20] IXMtest_D06_s8_w1…tif: succeeded 157 objects in 9.3 s
[3/20] IXMtest_D08_s7_w1…tif: failed SOURCE_INVALID: Invalid or unsupported TIFF image.
[4/20] IXMtest_D10_s2_w1…tif: succeeded 134 objects in 7.0 s
[5/20] IXMtest_D20_s3_w1…tif: succeeded 163 objects in 7.7 s
[6/20] IXMtest_E07_s1_w1…tif: running
```

At 06:47:34.026Z, while item 6 was running (started 06:47:25Z), a second
process asked for the cancel:

```
$ bia batch --cancel batch_20261210T064636Z_c4e0203a      (exit 0; marker file read by the owner between items)
```

Run A then finished the running item and stopped at the boundary:

```
[6/20] IXMtest_E07_s1_w1…tif: succeeded 153 objects in 13.0 s
[7/20] IXMtest_F03_s5_w1…tif: cancelled
...
[20/20] IXMtest_J17_s1_w1…tif: cancelled
20 images: 5 done, 1 failed, 14 cancelled, 0 running, 0 queued        exit 5
```

Run store after run A: **5 runs** (`run_…064637Z_415dcef2`, `…064701Z_a094c885`,
`…064710Z_d4be5ab9`, `…064717Z_080b5ca1`, `…064725Z_c8a4122e`).

### Run B — the same command and key resumes only the missing items

```
$ bia batch --folder proof20 --engine cellpose --idempotency-key proof-b20-k1 ...
batch_20261210T064636Z_c4e0203a: 20 images, 15 to run (key proof-b20-k1)
[3/20] IXMtest_D08_s7_w1…tif: failed SOURCE_INVALID: Invalid or unsupported TIFF image.
[7/20] IXMtest_F03_s5_w1…tif: running
...
[20/20] IXMtest_J17_s1_w1…tif: succeeded 77 objects in 4.6 s
20 images: 19 done, 1 failed, 0 cancelled, 0 running, 0 queued       exit 3 (SOURCE_INVALID)
```

* Same batch ID, `resumes: 1`; **15 items ran** (14 not processed + 1 failed).
* Run store after run B: **19 runs**. The five runs of run A keep their run
  IDs, `started_at`/`finished_at` (e.g. item 1: 06:46:36.816Z–06:47:01.075Z)
  and `attempts: 1`; their `manifest.json` modification times are byte-for-byte
  the same as after run A. Item 3 has `attempts: 2`, no run, and the structured
  error `{"code": "SOURCE_INVALID", "message": "Invalid or unsupported TIFF image.",
  "field": "ref", "recovery": "Check that the reference points to a readable
  OME-Zarr, TIFF or PNG image."}`.
* 2153 objects over the 19 runs (6 to 197 per image), 176.2 s of job runtime.
* Summary: `batch_task_0007_b20_summary.json` (`bia.batch/1`, state `partial`)
  and `batch_task_0007_b20_summary.csv` (header + 20 rows). Areas are in `px`
  because BBBC039 TIFFs carry no pixel size.

### Same flow through REST and the event bus (`bia serve`)

`POST /api/batches {"folder": "b20/images", "params": {"engine": "cellpose"},
"idempotency_key": "proof-rest-k2"}` → 202 `batch_20261210T065742Z_a62308be`;
`POST /api/batches/{id}/cancel` after two items (item 3 running,
`cancel_requested: true`) → `wait` → `cancelled`, 3 succeeded, 17 not
processed; the same `POST` again → 202, `resumes: 1`, 17 queued → `succeeded`
20/20. The 3 earlier items kept `run_id` and `finished_at`; the same key with
`engine: baseline` → 422 `INVALID_ARGUMENT` field `idempotency_key`;
`summary.csv` → 200 `text/csv; charset=utf-8`,
`attachment; filename="batch_20261210T065742Z_a62308be_summary.csv"`, 21 lines.
The WebSocket `/api/events` delivered 67 `batch.*` events (`batch.created`,
`batch.updated` per item change, two `batch.finished`), each without `items`
and `request`.

### W5 walked in the Studio

`web/e2e/batch.spec.ts` test 4 (`BIA_E2E_WALK_FOLDER=b20/images`) drives the
real Studio: Data root → folder `b20/images` → Start batch (Cellpose, generated
key `batch-2dc8c9fa87825475`) → after two DONE items, *Cancel at next item*
with the keyboard → `Cancelled`, 3 done and 17 NOT PROCESSED → *Resume missing*
→ `resumed ×1` → `Succeeded`, 20 DONE; the three first run IDs are still in the
summary table. Screenshots: `batch_task_0007_walk_running.png`,
`batch_task_0007_walk_cancelled.png`, `batch_task_0007_walk_resumed.png`.

## 2. Paging with an opaque cursor; stale and edited cursors

```
$ bia find idr-study:idr0062
idr-project:801  idr0062-blin-nuclearsegmentation/experimentA  project  children 5      1 of 1
$ bia find idr-project:801
idr-dataset:7753 Acini 3 · 7754 Blastocysts 11 · 7755 E75 3 · 7756 E875 4 · 7757 Neural 1      5 of 5
$ bia find idr-dataset:7754 --limit 5
idr:6001240 B1_C1.tif ome-zarr 1x2x236x275x271 … idr:6001244 B3.tif      5 of 11
next page: --cursor eyJvIjo1LCJxIjoiYjRjZGFjYTNjOTY3NTYxNCJ9
$ bia find idr-dataset:7754 --limit 5 --cursor eyJvIjo1…
idr:6001245 … idr:6001249      5 of 11      next page: --cursor eyJvIjoxMCwi…
$ bia find idr-dataset:7754 --limit 5 --cursor eyJvIjoxMCwi…
idr:6001250 B5_C3.tif      1 of 11
$ bia find idr-dataset:7755 --limit 5 --cursor eyJvIjo1…           # cursor of another dataset
error CURSOR_EXPIRED: The cursor belongs to different query arguments or an older snapshot.   exit 2
$ bia find idr-dataset:7754 --limit 5 --cursor eyJvIjo2LCJxIjoiYjRjZGFjYTNjOTY3NTYxNCJ9   # offset edited 5 → 6
error CURSOR_EXPIRED ...   field: cursor   recovery: Repeat the call without cursor.     exit 2
$ bia find --folder proof20 --limit 3
3 of 20   next page: --cursor eyJvIjozLCJxIjoiZmY0Y2EzMGRmMGVlMjFhYyJ9
```

The MCP smoke (`mcp_smoke_task_0007.json`, offline, stdio, a data root with
the demo image and the 20 proof images) adds `find_images_paging` (the data
root at limit 1 followed through 21 server-issued cursors: pages disjoint, union
= `total` 21; an issued cursor sent with another query and a forged cursor →
`CURSOR_EXPIRED`; online it also pages `idr-project:801` at limit 2) and
`segment_batch_partial`, `segment_batch_resume`, `segment_batch_cursor_expired`,
`segment_batch_cancel`; all 23 steps pass; `tools/list` is 7831 bytes (budget
8192), the largest batch result 745 bytes (budget 16 KiB). Over MCP stdio
against live IDR, forged cursors on `idr-dataset:7754` with offsets 10^18,
10^30, 50 and 10^6 all return `CURSOR_EXPIRED` (field `cursor`); before the fix
the huge offsets reached IDR and came back as `SOURCE_UNREACHABLE` (HTTP 500).

## 3. IDR batch: per-item `SOURCE_UNREACHABLE`, the batch completes

```
$ bia batch --dataset 7754 --engine cellpose --idempotency-key proof-idr7754      (47.8 s)
batch_20261210T065142Z_dcd2bfdf: 11 images, 11 to run (key proof-idr7754)
[1/11] B1_C1.tif: failed SOURCE_UNREACHABLE: Could not reach uk1s3.embassy.ebi.ac.uk.
...
[11/11] B5_C3.tif: failed SOURCE_UNREACHABLE: Could not reach uk1s3.embassy.ebi.ac.uk.
11 images: 0 done, 11 failed, 0 cancelled, 0 running, 0 queued       exit 3
```

TCP probe at 06:52:35Z: `uk1s3.embassy.ebi.ac.uk:443` → `ConnectionRefusedError
[WinError 10061]`; `idr.openmicroscopy.org:443` → connected. The listing comes
from the IDR JSON API (reachable); the pixels of every IDR image live on the
EMBL-EBI S3 endpoint (refused from this network). Summary:
`batch_task_0007_idr7754_summary.json`; Studio view:
`batch_task_0007_idr_unreachable.png`.

**Former external gate (resolved 2026-12-18, see the live re-run below).** A
20-image batch whose pixels come from IDR (the card's literal "20-image batch
from one IDR dataset") could not run here: every pixel read was refused by
`uk1s3.embassy.ebi.ac.uk`. Owner: network path to
EMBL-EBI S3. Retry signal: the TCP probe above connects; then
`bia batch --dataset 7754` (11 images) or `--query idr-dataset:<id>` on a
dataset with ≥ 20 images. idr0062 experimentA has no dataset with 20 images
(3/11/3/4/1), so the 20-image acceptance uses the pinned BBBC039 b20 set.

### Live re-run 2026-12-18 on the new EMBL-EBI host

EMBL-EBI now serves the IDR bucket from `livingobjects.ebi.ac.uk` under the
same keys; `uk1s3.embassy.ebi.ac.uk` still refuses TCP 443, also from an
independent network, so the outage was on the server side (details in the
[fixture register](../../tests/fixtures/README.md#f1-idr-image-6001240)). With
the product pointed at the new host:

```
$ bia batch --dataset 7754 --engine cellpose --idempotency-key live-idr7754-20261218 --json   (36 s, exit 3)
batch_20261218T173519Z_a6a56218: state partial, 11 items: 2 succeeded, 9 failed
idr:6001240  succeeded  11 objects  16.4 s
idr:6001247  succeeded   6 objects   1.1 s
idr:6001241 … 6001250 (9 items)  failed  SOURCE_INVALID "IDR image has no public OME-Zarr; use a zarr: URL"
```

The same command again (same key, 7 s) returns the same batch ID with the
same counts; the two succeeded items keep their run IDs and no new run is
written. Summary: `batch_task_0007_idr7754_live_summary.json`.

**What IDR holds.** The IDR object store carries OME-Zarr only for selected
images, not whole datasets: 2 of the 11 images of dataset 7754 answer at
`v0.4/idr0062A/<id>.zarr`, and none of the first images of datasets 6664
(idr0052A, 3 images), 6651 (idr0052B, 5) and 15101 (idr0101A, 4). The IDR
OME-NGFF sample catalogue lists at most three images per study. No IDR dataset
therefore offers 20 images with public pixels, so the card's 20-image part
stays proven on the pinned b20 set (section 1), and the IDR part is proven
live above: listing, per-item structured errors, completion and resume.

## 4. Studio: Batch & Jobs upper half against `panel_batch_deploy_v1.png`

`pnpm exec playwright test e2e/batch.spec.ts` with `BIA_E2E_CHANNEL=chrome`,
1920 × 1080: 4 passed (browser tree, grid, summary, CSV, charts, keyboard and
axe; IDR batch; Russian; W5 walk). axe-core: no serious or critical WCAG 2.1
A/AA violation. Screenshot: `batch_task_0007_studio.png` (English),
`batch_task_0007_studio_ru.png` (Russian).

| Region of the concept | Studio (`batch_task_0007_studio.png`) | Match |
|---|---|---|
| IDR browser tree: Study → Screen/Project → Dataset (20) → images n/20 | Study idr0062 → project `idr0062-blin-nuclearsegmentation/experimentA` (5 datasets) → Blastocysts (11) selected → images 6001240 … with `n/11`, paged ("Load more"); IDR / Data root switch and a search field | Same structure, live data; the real dataset has 11 images, not 20 |
| OME-Zarr metadata table (axes, levels, channels, pixel size, licence, size) | Image metadata: image, format · axes · dtype, t c z y x size, pyramid levels, channels with colours, pixel size, licence (when present); IDR images show the listing shape when pixels are unreachable | Same fields; the shown image is a BBBC039 TIFF (one level, uncalibrated) |
| Selected image thumbnail with scale bar | Selected image: segmentation overlay of the item's run, or the coarsest-level plane rendered by the tile endpoint | Thumbnail present; no scale bar (BBBC039 has no pixel size) |
| Batch run header: batch id · engine · diameter · idempotency key; progress 14/20; Cancel at next item, Resume missing, Export summary CSV | Same line and three actions with disabled reasons as tooltips; state chip; progress counts processed items; plus a Start-batch row (selection, engine, diameter, key) and a batch selector | Same, plus start controls |
| 5-column grid with DONE · N objs / RUNNING % / QUEUED / FAILED code badges | 5-column grid, overlay thumbnails, DONE · N objs, RUNNING · % (from the item's job), QUEUED, FAILED + code, NOT PROCESSED | Same; scrolls after three rows at 1080 px |
| Batch summary table (# / Image ID / Status / Objects / Median area / Runtime / Error code, footer counts, View full log) | Same columns plus Run (opens the run in Images); footer counts; CSV export in the header | Same; "View full log" is in the lower half (task_0008) |
| Objects per image bar chart; Nucleus area per image box plot | ECharts bar chart (gaps for failed items) and box plot (min, quartiles, median, max per image, µm² or px) | Same |
| Lower half (Deploy, CI, telemetry, queue, logs) | Not part of task_0007 | Deferred to task_0008 |

## 5. 3-D stacks

Out of scope for task_0007 beyond the existing plane selection: a batch item
analyses one 2-D plane (`--z` index, `mid` by default, or `max` projection) of
each image within the working-set limits. The idr0062 stacks (Z ≈ 140–297) are
listed with their `t c z y x` shape; volumetric segmentation is not attempted.

## Decisions

* One coordinator thread per App submits one item at a time through
  `App.start_segmentation`, so a batch never has more than one remote read in
  flight and every item is an ordinary job and run (provenance, events,
  measurements, napari, evaluation all work unchanged).
* Validation failures (unreadable source) fail the item without a run; engine
  failures keep the failed run ID. Cancel lets the running item finish.
* The idempotency key is scoped to the run store and the canonical request
  (selection, plane, parameters); a stopped batch with the same key and request
  is resumed, a different request is `INVALID_ARGUMENT`.
* Batch records persist under `<runs_dir>/.batches`, so `bia batch --cancel`
  and `--status` work across processes and a resume survives restarts.
* The record on disk is the truth for every batch a process is not running;
  create-by-key, resume, cancel and dead-owner recovery are claims made under
  the OS lock `<runs_dir>/.batches/.claim.lock` after re-reading the record.
  Proof (real processes, one run store): two simultaneous `bia batch --folder
  proof --idempotency-key new-k5` print the same batch ID, one record, 19 runs
  (before: two batches, every image segmented twice); with `bia serve` holding a
  stopped batch and a CLI resuming it, the server's GET reports `running`
  (resumes 1), its POST with the same key returns the running batch, a REST
  cancel reaches the CLI through the marker, and no image is segmented twice
  and no run is left without its item (before: stale `cancelled`, a second
  resume in the server, duplicate and orphan runs).
* A server killed (TerminateProcess) after an item's run was committed but
  before the item was recorded recovers the item from the run manifest
  (`object_count` 99, `duration_s`, `finished_at` filled, CSV row complete); one
  killed while the item's job still ran ends the item `cancelled` without the
  reserved `run_id` (the run is 404, the CSV `run_id` is empty). Cancelled
  batches carry `stop_reason` (`cancel_requested`, `server_restart`,
  `internal_error`), which the Studio localizes (en/ru).
* Cursors carry `sha256(offset:digest)`, so an edited offset is rejected like a
  stale snapshot.

## Files

`batch_task_0007_b20_summary.json`, `batch_task_0007_b20_summary.csv`,
`batch_task_0007_idr7754_summary.json`, `batch_task_0007_idr7754_live_summary.json`,
`mcp_smoke_task_0007.json`,
`batch_task_0007_studio.png`, `batch_task_0007_studio_ru.png`,
`batch_task_0007_idr_unreachable.png`, `batch_task_0007_walk_running.png`,
`batch_task_0007_walk_cancelled.png`, `batch_task_0007_walk_resumed.png`.

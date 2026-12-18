# task_0007 — Batch an IDR dataset with cancel and resume

## Status
done

## Goal
Segment many images as one bounded job with per-item status, partial-failure
reporting, cancellation and idempotent resume.

## Requirements
R-13; capability rows "Find images" (IDR datasets, paging) and "Batch a
dataset"; journey J5; depends on task_0002.

## Scope
`bia batch`, MCP tool `segment_batch`, `find_images` paging over IDR datasets,
batch summary CSV, optional 3D stack support within the working-set limit;
web: Images tab and the Batch tab upper half of
`docs/design/panel_batch_deploy_v1.png` (IDR browser tree, OME-Zarr metadata,
selected image, batch grid with status badges, batch header actions, batch
summary table, objects-per-image and area-per-image charts).

## Acceptance
A 20-image batch from one IDR dataset, with one item made unreadable on
purpose, finishes with 19 runs and one structured error in the summary.
Cancelling mid-batch stops at the next item boundary; repeating the call with
the same idempotency key processes only the missing items. `find_images`
pages with a cursor; a stale cursor returns `CURSOR_EXPIRED`.

## Contracts
`bia.batch/1` summary; idempotency scope rules from the specification.

## Checks
MCP smoke extension for paging, batch, cancel and resume.
UI work: original `panel_batch_deploy_v1.png` viewed; W5 walked in the
Studio; screenshot compared with the upper half of the concept.

## Risks
IDR rate limits; keep concurrency at one remote read at a time.

## Result
Active since 2026-12-10. Delivered: `BatchManager` (one coordinator thread,
items submitted one at a time as ordinary jobs and runs, so at most one remote
read is in flight), `bia.batch/1` summary JSON and CSV, `bia batch`, REST
`/api/batches*`, MCP `segment_batch` (tools/list 7831 B of 8192 B, pages within
16 KiB), `batch.*` events, `find_images` cursors bound to offset and query
(`CURSOR_EXPIRED` for stale or edited cursors), live IDR browsing
(`idr-study:`, `idr-project:`, `idr-dataset:`), and the Batch & Jobs upper half
(IDR tree, metadata, grid with badges, header actions, summary, objects and
area charts; en/ru; compared region by region with `panel_batch_deploy_v1.png`).
3D stacks stay out of scope: every item analyses one 2D plane.

Evidence (`docs/evidence/batch_task_0007.md`) on b20, 20 pinned BBBC039 test
images disjoint from F3 (`bia fixtures fetch b20`), with item 3 truncated: a
cross-process cancel while item 6 ran ended 5 done, 1 `SOURCE_INVALID`, 14
cancelled; the same key then ran only the 15 missing items and ended 19 runs
plus one structured error, first five manifests untouched. Live IDR: dataset
7754 pages 5 + 5 + 1; a batch over it completes with 11 structured
`SOURCE_UNREACHABLE` items. MCP smoke 23/23. Verifiers found ten defects,
all fixed: the disk record is the source of truth across processes, a file
lock (`StoreLock`) makes key lookup and creation atomic across processes,
crash recovery reconciles committed runs and releases reserved run IDs,
localized stop reasons, notification badge contrast. Gate: `build_product.py`
9/9 (pytest 354, vitest 114).

Blocked 2026-12-10 on the same external cause as task_0002: the acceptance
names a 20-image batch from one IDR dataset, and IDR pixel data on
`uk1s3.embassy.ebi.ac.uk:443` refuses TCP from this network (IDR metadata API
works). Owner: EMBL-EBI. Retry signal: TCP 443 accepted; then run
`bia batch --dataset` with the ID of an IDR dataset with at least 20 images (idr0062
experimentA datasets hold 3, 11, 3, 4 and 1 images, so pick another study),
with one forbidden ref added, and record the summary here.
NO_PRIMARY_PROGRESS_CYCLES: 0

Unblocked and closed 2026-12-18 (`docs/evidence/batch_task_0007.md`, "Live
re-run 2026-12-18"). The IDR pixel host moved to `livingobjects.ebi.ac.uk`,
and the product now reads from it. Live run: `bia batch --dataset 7754`
completes as `partial` with 2 runs (11 and 6 objects) and 9 structured
`SOURCE_INVALID` items ("no public OME-Zarr"); the same idempotency key
returns the same batch and runs nothing new. Acceptance deviation, recorded:
the IDR object store holds OME-Zarr only for selected images (2 of 11 in
dataset 7754, none in the other datasets probed), so no IDR dataset offers 20
readable images. The 20-item, cancel and resume acceptance therefore stays
proven on the pinned b20 set, and the IDR part on dataset 7754.


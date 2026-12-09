# task_0007 — Batch an IDR dataset with cancel and resume

## Status
planned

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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0

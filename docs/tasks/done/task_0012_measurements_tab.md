# task_0012 — Measurements tab: filter builder, full table and linked charts

## Status
done

## Goal
Give the scientist a full Measurements tab for the current run: every object
in a virtualised table with a column chooser, a filter builder using the same
closed grammar as the MCP `measurements` tool, linked histograms and scatter
plots, and CSV export of the filtered set.

## Requirements
R-20; capability row "Inspect objects and measurements"; tab "Measurements"
in the tab row of design set v1 (no separate concept: reuse the Measurements
block of `docs/design/workspace_overview_v1.png` at full width); depends on
task_0002.

## Scope
Web tab with the full table (up to 50 000 rows), column chooser, filter builder
(`column op value` joined by AND), saved filters per run, histogram and scatter
with brushing that filters the table, selection linked to the viewer and
inspector, export of the filtered CSV. Backend: filter grammar shared with MCP.

## Acceptance
A filter `area_um2 > 30 AND solidity > 0.9` built in the UI returns the same
count as the MCP call with the same filter and as pandas; brushing the
histogram updates the table; selecting a row selects the object in the
Overview viewer; the filtered CSV opens in pandas with the same rows.

## Contracts
Filter grammar `bia.filter/1` documented in `schemas/measurements.md`.

## Checks
Grammar unit tests including invalid input; Playwright flow; parity test
against MCP; screenshot reviewed against the Overview Measurements block style.

## Risks
Large tables: virtualise rows and compute summaries on the server.

## Result
Done 2026-12-10 (`docs/evidence/measurements_task_0012.md`, parity JSON and
three screenshots viewed against the Overview Measurements block). The closed
grammar in `filters.py` is the only parser and is documented as `bia.filter/1`
in `schemas/measurements.md`; the server validates every filter the UI sends.
Scale fixture F2-XL (`scripts/make_dense_fixture.py`, documented in
`tests/fixtures/README.md`) gives a 49 516-object baseline run. Acceptance:
`area_um2 > 30 AND solidity > 0.9` built in the UI, MCP `measurements` over
stdio and pandas on the run CSV all give 14 990; brushing the histogram
rewrites the filter and the table (7 326 rows); a table row selects and zooms
the object in the Images viewer; the exported CSV equals the pandas-filtered
rows (rtol 1e-12). Server-side paging, sorting, summaries (histograms, fixed-seed
scatter sample) and streamed CSV export: a 200-row page at offset 25 000 in
about 21 ms, summary about 15 ms, export of 14 990 rows x 28 columns about
0.7 s. Saved filters live in `runs/.filters/` outside the immutable run
directories. Verifiers found fourteen defects, all fixed (builder shows server
rejections and caps at 16 clauses, client limits match the grammar, one error
shape for over-long filters on every route, ASCII-only digits and whitespace,
save-name Enter, scroll reset on filter change, localized parse errors, focus
after Add condition, saved-filter name path safety, canonical number text).
Gate: pytest 402, vitest 182, lint, catalogs, schemas, architecture.
NO_PRIMARY_PROGRESS_CYCLES: 0

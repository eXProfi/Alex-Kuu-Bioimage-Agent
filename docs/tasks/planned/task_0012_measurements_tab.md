# task_0012 — Measurements tab: filter builder, full table and linked charts

## Status
planned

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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0

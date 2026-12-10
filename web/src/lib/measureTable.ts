/**
 * Pure logic of the Measurements tab (task_0012): column sets, the block
 * paging of the virtualised table, filter-builder rows and the clauses that
 * chart brushing writes. Every filter text produced here is canonical
 * `bia.filter/1` (see `filterText.ts`).
 */

import { MEASUREMENT_COLUMNS, type MeasurementColumn } from '../api/types';
import { BUILDER_OPS, type FilterClause, type FilterOp, formatClause, isMicronColumn, NUMBER_RE, parseFilter } from './filterText';

/** Catalog key of a column's display name (`columns.*` in the locale catalogs). */
export function columnKey(column: string): `columns.${MeasurementColumn}` {
  return `columns.${column as MeasurementColumn}`;
}

/** Rows per table request; the table fetches only the blocks it shows. */
export const TABLE_BLOCK = 200;

export function defaultTableColumns(unitsAvailable: boolean): string[] {
  const area = unitsAvailable ? 'area_um2' : 'area_px';
  const perimeter = unitsAvailable ? 'perimeter_um' : 'perimeter_px';
  return ['label', area, perimeter, 'eccentricity', 'solidity', 'circularity', 'mean_intensity', 'touches_border'];
}

/** Columns the run can show: micrometre columns only with a pixel size. */
export function availableColumns(unitsAvailable: boolean): string[] {
  return MEASUREMENT_COLUMNS.filter((c) => unitsAvailable || !isMicronColumn(c));
}

/** A charted column: the chosen one when the run has it, otherwise `fallback`. */
export function chartColumn(chosen: string | null, unitsAvailable: boolean, fallback: string): string {
  return chosen !== null && (MEASUREMENT_COLUMNS as readonly string[]).includes(chosen) && (unitsAvailable || !isMicronColumn(chosen)) ? chosen : fallback;
}

/** The chosen columns that exist for this run, in contract order, always starting with `label`. */
export function tableColumns(chosen: readonly string[] | null, unitsAvailable: boolean): string[] {
  if (chosen === null) return defaultTableColumns(unitsAvailable);
  const allowed = new Set(availableColumns(unitsAvailable));
  const wanted = new Set(chosen);
  const kept = MEASUREMENT_COLUMNS.filter((c) => c !== 'label' && allowed.has(c) && wanted.has(c));
  return ['label', ...kept];
}

/** Toggles one column of the chooser (label stays); returns the new explicit column list. */
export function toggleColumn(current: readonly string[], column: string): string[] {
  if (column === 'label') return [...current];
  return current.includes(column) ? current.filter((c) => c !== column) : [...current, column];
}

/** Block indices covering rows `first..last` (inclusive) of a table with `count` rows. */
export function blocksForRange(first: number, last: number, count: number, block = TABLE_BLOCK): number[] {
  if (count <= 0 || last < first) return [];
  const lo = Math.max(0, Math.floor(first / block));
  const hi = Math.min(Math.floor((count - 1) / block), Math.floor(last / block));
  const out: number[] = [];
  for (let b = lo; b <= hi; b += 1) out.push(b);
  return out;
}

/**
 * A brushed bound rounded outward to about three significant digits of the
 * brushed span, so the clause stays readable and still contains the brushed objects.
 */
export function roundBound(value: number, span: number, direction: 'down' | 'up'): number {
  if (!Number.isFinite(value)) return value;
  const width = Math.abs(span) > 0 && Number.isFinite(span) ? Math.abs(span) : Math.abs(value) || 1;
  const decimals = Math.max(0, Math.min(12, Math.ceil(-Math.log10(width / 1000))));
  const factor = 10 ** decimals;
  const scaled = value * factor;
  // Snap away float noise (12.30000000001 → 12.3) before rounding outward.
  const snapped = Math.abs(scaled - Math.round(scaled)) < 1e-6 ? Math.round(scaled) : scaled;
  const rounded = (direction === 'down' ? Math.floor(snapped) : Math.ceil(snapped)) / factor;
  return Number(rounded.toFixed(decimals));
}

const RANGE_OPS: readonly FilterOp[] = ['>', '>=', '<', '<='];

/**
 * Replaces the range clauses (`> >= < <=`) of `column` with `column >= lo and column <= hi`,
 * keeping every other clause. Invalid current text is replaced by the range alone.
 */
export function withRange(text: string, column: string, lo: number, hi: number, unitsAvailable: boolean): string {
  const parsed = parseFilter(text, { unitsAvailable });
  const kept = parsed.ok ? parsed.clauses.filter((c) => !(c.column === column && RANGE_OPS.includes(c.op))) : [];
  const [a, b] = lo <= hi ? [lo, hi] : [hi, lo];
  const range: FilterClause[] = [
    { column, op: '>=', value: a },
    { column, op: '<=', value: b },
  ];
  return [...kept, ...range].map(formatClause).join(' and ');
}

/** One editable row of the filter builder; `value` is the text typed by the user. */
export interface BuilderRow {
  id: number;
  column: string;
  op: FilterOp;
  value: string;
}

let nextRowId = 1;

export function newBuilderRow(column: string, op: FilterOp = '>', value = ''): BuilderRow {
  nextRowId += 1;
  return { id: nextRowId, column, op, value };
}

/** Builder rows of a filter text; an empty or unreadable text gives no rows. */
export function rowsFromFilter(text: string, unitsAvailable: boolean): BuilderRow[] {
  const parsed = parseFilter(text, { unitsAvailable });
  if (!parsed.ok) return [];
  return parsed.clauses.map((c) => newBuilderRow(c.column, c.op, String(c.value)));
}

export type RowsResult = { ok: true; text: string } | { ok: false; invalid: number[] };

/** Canonical filter text of the builder rows, or the IDs of rows whose value is not a grammar number. */
export function filterFromRows(rows: readonly BuilderRow[]): RowsResult {
  const invalid = rows.filter((r) => !NUMBER_RE.test(r.value.trim()) || !Number.isFinite(Number(r.value.trim()))).map((r) => r.id);
  if (invalid.length > 0) return { ok: false, invalid };
  return { ok: true, text: rows.map((r) => formatClause({ column: r.column, op: r.op, value: Number(r.value.trim()) })).join(' and ') };
}

export function isBuilderOp(value: string): value is FilterOp {
  return (BUILDER_OPS as readonly string[]).includes(value);
}

/** Parts of `text` before, inside and after `span` (for marking the offending clause inline). */
export function splitAtSpan(text: string, span: readonly [number, number] | null | undefined): [string, string, string] | null {
  if (!span) return null;
  const start = Math.max(0, Math.min(text.length, span[0]));
  const end = Math.max(start, Math.min(text.length, span[1]));
  return [text.slice(0, start), text.slice(start, end), text.slice(end)];
}

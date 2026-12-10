/**
 * Client-side helpers for the measurement filter grammar `bia.filter/1` owned
 * by the server (`filters.py`, documented in `schemas/measurements.md`):
 * clauses `<column> <op> <number>` joined by `and` (case-insensitive);
 * ops `> >= < <= == !=`; column in MEASUREMENT_COLUMNS (case-insensitive).
 * A micrometre column in a run without pixel size is UNITS_UNAVAILABLE.
 *
 * The server stays authoritative (`/measurements/check`); this module gives
 * immediate feedback and builds clauses from UI actions (builder rows,
 * brushing), always in the grammar's canonical spelling. It mirrors the
 * server exactly: ASCII digits and white space only, the same length and
 * clause limits, and Python's `repr` spelling of numbers.
 */

import { MEASUREMENT_COLUMNS } from '../api/types';

export const FILTER_OPS = ['>=', '<=', '==', '!=', '>', '<'] as const;
/** Operators in the order the filter builder offers them. */
export const BUILDER_OPS = ['>', '>=', '<', '<=', '==', '!='] as const;
/** A grammar number: optional sign, decimals, optional exponent (`\d` is ASCII-only in JavaScript). */
export const NUMBER_RE = /^[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?$/;
/** Limits of the grammar (`filters.py` MAX_FILTER_LENGTH, MAX_CLAUSES). */
export const MAX_FILTER_LENGTH = 1024;
export const MAX_CLAUSES = 16;
export type FilterOp = (typeof FILTER_OPS)[number];

export interface FilterClause {
  column: string;
  op: FilterOp;
  value: number;
}

export type FilterIssueKind = 'syntax' | 'column' | 'units' | 'length' | 'clauses';

export interface FilterIssue {
  kind: FilterIssueKind;
  /** The offending clause text, trimmed (empty for the length and clause-count limits). */
  clause: string;
  column?: string;
  /** Pixel column to use instead of a micrometre column. */
  suggestion?: string;
}

export type FilterParseResult =
  | { ok: true; clauses: FilterClause[]; normalized: string }
  | { ok: false; issue: FilterIssue };

// White space is ASCII only, as in the server's re.ASCII patterns (JavaScript's \s would also match Unicode spaces).
const CLAUSE_RE =
  /^([A-Za-z_][A-Za-z0-9_]*)[ \t\n\r\f\v]*(>=|<=|==|!=|>|<)[ \t\n\r\f\v]*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)$/;
const AND_RE = /[ \t\n\r\f\v]+and[ \t\n\r\f\v]+/i;
const EDGE_SPACE_RE = /^[ \t\n\r\f\v]+|[ \t\n\r\f\v]+$/g;

function trimAscii(text: string): string {
  return text.replace(EDGE_SPACE_RE, '');
}

export function isMicronColumn(column: string): boolean {
  return column.endsWith('_um') || column.endsWith('_um2');
}

/** The pixel column corresponding to a micrometre column, if any. */
export function pixelColumnFor(column: string): string | undefined {
  let candidate: string | undefined;
  if (column.endsWith('_um2')) candidate = `${column.slice(0, -4)}_px`;
  else if (column.endsWith('_um')) candidate = `${column.slice(0, -3)}_px`;
  return candidate !== undefined && (MEASUREMENT_COLUMNS as readonly string[]).includes(candidate)
    ? candidate
    : undefined;
}

/**
 * Canonical number text of the server (`filters.format_number`): integers below 1e15 without a
 * decimal point, other values as Python's `repr` (shortest round-trip digits; exponent form below
 * 1e-4 and from 1e16, with a signed exponent of at least two digits, e.g. `5e-05`, `1e+16`).
 */
export function formatFilterNumber(value: number): string {
  if (Number.isInteger(value) && Math.abs(value) < 1e15) return String(value === 0 ? 0 : value);
  const [mantissa = '', exp = '0'] = value.toExponential().split('e');
  const exponent = Number(exp);
  if (exponent < -4 || exponent >= 16) {
    const sign = exponent < 0 ? '-' : '+';
    return `${mantissa}e${sign}${String(Math.abs(exponent)).padStart(2, '0')}`;
  }
  // Fixed notation: JavaScript prints the same shortest digits; Python adds ".0" to integral values.
  const fixed = String(value);
  return Number.isInteger(value) ? `${fixed}.0` : fixed;
}

export function formatClause(clause: FilterClause): string {
  return `${clause.column} ${clause.op} ${formatFilterNumber(clause.value)}`;
}

export function parseFilter(
  text: string,
  options: { unitsAvailable: boolean; columns?: readonly string[] },
): FilterParseResult {
  const columns = options.columns ?? MEASUREMENT_COLUMNS;
  const trimmed = trimAscii(text);
  if (trimmed === '') return { ok: true, clauses: [], normalized: '' };
  // The server counts code points of the untrimmed text.
  if (text.length > MAX_FILTER_LENGTH && Array.from(text).length > MAX_FILTER_LENGTH) {
    return { ok: false, issue: { kind: 'length', clause: '' } };
  }
  const parts = trimmed.split(AND_RE);
  if (parts.length > MAX_CLAUSES) return { ok: false, issue: { kind: 'clauses', clause: '' } };
  const clauses: FilterClause[] = [];
  for (const raw of parts) {
    const part = trimAscii(raw);
    const match = CLAUSE_RE.exec(part);
    if (!match) return { ok: false, issue: { kind: 'syntax', clause: part } };
    const [, rawColumn = '', op = '', num = ''] = match;
    const column = rawColumn.toLowerCase();
    if (!columns.includes(column)) return { ok: false, issue: { kind: 'column', clause: part, column } };
    if (isMicronColumn(column) && !options.unitsAvailable) {
      return { ok: false, issue: { kind: 'units', clause: part, column, suggestion: pixelColumnFor(column) } };
    }
    const value = Number(num);
    if (!Number.isFinite(value)) return { ok: false, issue: { kind: 'syntax', clause: part } };
    clauses.push({ column, op: op as FilterOp, value });
  }
  return { ok: true, clauses, normalized: clauses.map(formatClause).join(' and ') };
}

/** Adds or replaces the clause for the same column and operator, keeping other clauses. */
export function upsertClause(text: string, clause: FilterClause, unitsAvailable: boolean): string {
  const parsed = parseFilter(text, { unitsAvailable });
  const existing = parsed.ok ? parsed.clauses : [];
  const kept = existing.filter((c) => !(c.column === clause.column && c.op === clause.op));
  return [...kept, clause].map(formatClause).join(' and ');
}

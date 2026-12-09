/**
 * Client-side helpers for the measurement filter grammar owned by the server
 * (`filters.py`): clauses `<column> <op> <number>` joined by `and`
 * (case-insensitive); ops `> >= < <= == !=`; column in MEASUREMENT_COLUMNS.
 * A micrometre column in a run without pixel size is UNITS_UNAVAILABLE.
 *
 * The server stays authoritative; this module gives immediate, specific
 * feedback before a request is sent and builds clauses from UI actions.
 */

import { MEASUREMENT_COLUMNS } from '../api/types';

export const FILTER_OPS = ['>=', '<=', '==', '!=', '>', '<'] as const;
export type FilterOp = (typeof FILTER_OPS)[number];

export interface FilterClause {
  column: string;
  op: FilterOp;
  value: number;
}

export type FilterIssueKind = 'syntax' | 'column' | 'units';

export interface FilterIssue {
  kind: FilterIssueKind;
  /** The offending clause text, trimmed. */
  clause: string;
  column?: string;
  /** Pixel column to use instead of a micrometre column. */
  suggestion?: string;
}

export type FilterParseResult =
  | { ok: true; clauses: FilterClause[]; normalized: string }
  | { ok: false; issue: FilterIssue };

const CLAUSE_RE =
  /^([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=|==|!=|>|<)\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)$/;
const AND_RE = /\s+and\s+/i;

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

export function formatClause(clause: FilterClause): string {
  return `${clause.column} ${clause.op} ${String(clause.value)}`;
}

export function parseFilter(
  text: string,
  options: { unitsAvailable: boolean; columns?: readonly string[] },
): FilterParseResult {
  const columns = options.columns ?? MEASUREMENT_COLUMNS;
  const trimmed = text.trim();
  if (trimmed === '') return { ok: true, clauses: [], normalized: '' };
  const clauses: FilterClause[] = [];
  for (const raw of trimmed.split(AND_RE)) {
    const part = raw.trim();
    const match = CLAUSE_RE.exec(part);
    if (!match) return { ok: false, issue: { kind: 'syntax', clause: part } };
    const [, column = '', op = '', num = ''] = match;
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

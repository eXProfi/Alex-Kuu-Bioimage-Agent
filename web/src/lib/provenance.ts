/**
 * Pure helpers of the Runs & Provenance tab: history filtering, key-parameter
 * summaries, the lineage graph layout and the line model of the manifest diff.
 */

import type { Lineage, RunHistoryItem, RunSummary, SegmentationParams } from '../api/types';

export type HistoryFilter = 'all' | 'succeeded' | 'failed' | 'cancelled';

export const HISTORY_FILTERS: readonly HistoryFilter[] = ['all', 'succeeded', 'failed', 'cancelled'];

export function historyCounts(items: readonly RunHistoryItem[]): Record<HistoryFilter, number> {
  const counts: Record<HistoryFilter, number> = { all: items.length, succeeded: 0, failed: 0, cancelled: 0 };
  for (const item of items) counts[item.status] += 1;
  return counts;
}

/** Key parameters of a run as compact text, e.g. `diameter=17, flow=0.4`. */
export function keyParams(params: SegmentationParams | null | undefined): string {
  if (!params) return '—';
  const diameter = params.diameter_px == null ? 'auto' : String(params.diameter_px);
  if (params.engine === 'cellpose') return `diameter=${diameter}, flow=${params.flow_threshold}`;
  if (params.engine === 'bioimageio') return `model=${params.model}, overlap=${params.tile_overlap}`;
  return `diameter=${diameter}, min_size=${params.min_size_px}`;
}

/** Case-insensitive search over run ID, image, engine, model, parameters, parent and error code. */
export function filterHistory(items: readonly RunHistoryItem[], filter: HistoryFilter, text: string): RunHistoryItem[] {
  const needle = text.trim().toLowerCase();
  return items.filter((item) => {
    if (filter !== 'all' && item.status !== filter) return false;
    if (!needle) return true;
    const hay = [item.run_id, item.image_name, item.ref, item.engine, item.model_id, keyParams(item.params), item.parent_run, item.error_code, item.client]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();
    return hay.includes(needle);
  });
}

/** Object counts of the succeeded runs of one image, oldest first (object count drift). */
export function driftSeries(items: readonly RunHistoryItem[], ref: string): { runId: string; count: number; createdAt: string }[] {
  return items
    .filter((item) => item.ref === ref && item.status === 'succeeded' && item.object_count != null)
    .sort((a, b) => (a.created_at < b.created_at ? -1 : a.created_at > b.created_at ? 1 : 0))
    .map((item) => ({ runId: item.run_id, count: item.object_count as number, createdAt: item.created_at }));
}

// ----------------------------------------------------------------------------- lineage layout

export type LineageRole = 'parent' | 'current' | 'derived' | 'manual' | 'other';

export interface LineageNode {
  run: RunSummary;
  col: number;
  row: number;
  role: LineageRole;
}

export interface LineageLink {
  parent: string;
  child: string;
  label: string;
  role: LineageRole;
}

export interface LineageLayout {
  nodes: LineageNode[];
  links: LineageLink[];
  cols: number;
  rows: number;
}

/**
 * Tree layout of a run family: columns are generations (roots at 0), the first
 * child continues its parent's row and every further child opens a new row.
 * Roles: ancestors of `current` are parents, its descendants derived, manual
 * edits keep their own colour.
 */
export function layoutLineage(lineage: Lineage, current: string): LineageLayout {
  const byId = new Map(lineage.nodes.map((n) => [n.run_id, n]));
  const children = new Map<string, string[]>();
  for (const edge of lineage.edges) {
    if (!byId.has(edge.parent) || !byId.has(edge.child)) continue;
    const list = children.get(edge.parent) ?? [];
    list.push(edge.child);
    children.set(edge.parent, list);
  }
  for (const list of children.values()) list.sort((a, b) => (byId.get(a)!.created_at < byId.get(b)!.created_at ? -1 : 1));

  const ancestors = new Set<string>();
  let cursor = byId.get(current)?.parent_run ?? null;
  while (cursor && byId.has(cursor) && !ancestors.has(cursor)) {
    ancestors.add(cursor);
    cursor = byId.get(cursor)?.parent_run ?? null;
  }
  const descendants = new Set<string>();
  const stack = [...(children.get(current) ?? [])];
  while (stack.length) {
    const id = stack.pop() as string;
    if (descendants.has(id)) continue;
    descendants.add(id);
    stack.push(...(children.get(id) ?? []));
  }
  const roleOf = (id: string): LineageRole => {
    if (id === current) return 'current';
    if (byId.get(id)?.edit_source === 'manual-edit') return 'manual';
    if (ancestors.has(id)) return 'parent';
    if (descendants.has(id)) return 'derived';
    return 'other';
  };

  const placed = new Map<string, LineageNode>();
  let nextRow = 0;
  let cols = 0;
  const place = (id: string, col: number, row: number) => {
    const run = byId.get(id);
    if (!run || placed.has(id)) return;
    placed.set(id, { run, col, row, role: roleOf(id) });
    cols = Math.max(cols, col + 1);
    (children.get(id) ?? []).forEach((child, index) => place(child, col + 1, index === 0 ? row : ++nextRow));
  };
  const roots = lineage.roots.filter((id) => byId.has(id));
  roots.forEach((root, index) => place(root, 0, index === 0 ? 0 : ++nextRow));
  // Runs whose parent is outside the family (not stored) still appear, each on its own row.
  for (const node of lineage.nodes) if (!placed.has(node.run_id)) place(node.run_id, 0, placed.size === 0 ? 0 : ++nextRow);

  const links = lineage.edges
    .filter((e) => placed.has(e.parent) && placed.has(e.child))
    .map((e) => ({ parent: e.parent, child: e.child, label: e.change, role: roleOf(e.child) }));
  return { nodes: [...placed.values()], links, cols, rows: placed.size === 0 ? 0 : nextRow + 1 };
}

// ----------------------------------------------------------------------------- manifest diff lines

export interface JsonLine {
  /** Indented JSON text of the line. */
  text: string;
  /** Dotted path of the value the line opens or holds (`''` for the root braces). */
  path: string;
  changed: boolean;
}

/**
 * Pretty-prints `value` as two-space-indented JSON lines, marking every line
 * whose dotted path is one of `changed` or lies below one of them.
 */
export function jsonLines(value: unknown, changed: ReadonlySet<string>): JsonLine[] {
  const lines: JsonLine[] = [];
  const isChanged = (path: string) => {
    if (!path) return false;
    for (const key of changed) if (path === key || path.startsWith(`${key}.`)) return true;
    return false;
  };
  const visit = (node: unknown, path: string, indent: string, prefix: string, comma: string) => {
    const mark = isChanged(path);
    if (node !== null && typeof node === 'object') {
      const isArray = Array.isArray(node);
      const entries: [string, unknown][] = isArray ? (node as unknown[]).map((v, i) => [String(i), v]) : Object.entries(node as object);
      const [open, close] = isArray ? ['[', ']'] : ['{', '}'];
      if (entries.length === 0) {
        lines.push({ text: `${indent}${prefix}${open}${close}${comma}`, path, changed: mark });
        return;
      }
      lines.push({ text: `${indent}${prefix}${open}`, path, changed: mark });
      entries.forEach(([key, child], index) => {
        const childPath = path ? `${path}.${key}` : key;
        const childPrefix = isArray ? '' : `${JSON.stringify(key)}: `;
        visit(child, childPath, `${indent}  `, childPrefix, index < entries.length - 1 ? ',' : '');
      });
      lines.push({ text: `${indent}${close}${comma}`, path, changed: mark });
      return;
    }
    lines.push({ text: `${indent}${prefix}${JSON.stringify(node ?? null)}${comma}`, path, changed: mark });
  };
  visit(value, '', '', '', '');
  return lines;
}

/** Compact JSON text of one diff value (`—` when the key is absent). */
export function diffValue(value: unknown): string {
  if (value === undefined) return '—';
  return JSON.stringify(value);
}

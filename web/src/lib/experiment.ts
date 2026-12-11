/**
 * Pure helpers of the Experiment tab (task_0014): plate geometry, well ranges,
 * the per-session undo stack, heatmap colours and statistics formatting.
 */

import type { Condition, Experiment, PlateFormat, StatsMetric, WellAssignment, WellRow } from '../api/types';

/** Rows × columns of each plate format (ANSI/SLAS). */
export const PLATE_SHAPES: Record<PlateFormat, [number, number]> = {
  6: [2, 3],
  12: [3, 4],
  24: [4, 6],
  48: [6, 8],
  96: [8, 12],
  384: [16, 24],
};

export function rowLetter(index: number): string {
  return String.fromCharCode(65 + index);
}

export function wellId(row: number, col: number): string {
  return `${rowLetter(row)}${String(col + 1).padStart(2, '0')}`;
}

export function wellPosition(well: string): [number, number] {
  return [well.charCodeAt(0) - 65, Number.parseInt(well.slice(1), 10) - 1];
}

export function plateWells(format: PlateFormat): string[] {
  const [rows, cols] = PLATE_SHAPES[format];
  const wells: string[] = [];
  for (let r = 0; r < rows; r += 1) for (let c = 0; c < cols; c += 1) wells.push(wellId(r, c));
  return wells;
}

/** Wells of the rectangle spanned by two wells (drag painting). */
export function wellRect(a: string, b: string): string[] {
  const [r0, c0] = wellPosition(a);
  const [r1, c1] = wellPosition(b);
  const wells: string[] = [];
  for (let r = Math.min(r0, r1); r <= Math.max(r0, r1); r += 1) {
    for (let c = Math.min(c0, c1); c <= Math.max(c0, c1); c += 1) wells.push(wellId(r, c));
  }
  return wells;
}

/** `A01` → `A1`: the short label used in ranges. */
export function shortWell(well: string): string {
  return `${well[0]}${Number.parseInt(well.slice(1), 10)}`;
}

/**
 * Compact text of a set of wells: column-major runs inside one rectangle are
 * written as `A1–H3`, anything else as a comma list (at most `limit` items).
 */
export function wellRanges(wells: readonly string[], limit = 4): string {
  if (wells.length === 0) return '—';
  const sorted = [...wells].sort((a, b) => {
    const [ra, ca] = wellPosition(a);
    const [rb, cb] = wellPosition(b);
    return ca - cb || ra - rb;
  });
  const positions = sorted.map(wellPosition);
  const rows = positions.map((p) => p[0]);
  const cols = positions.map((p) => p[1]);
  const [rMin, rMax, cMin, cMax] = [Math.min(...rows), Math.max(...rows), Math.min(...cols), Math.max(...cols)];
  if ((rMax - rMin + 1) * (cMax - cMin + 1) === wells.length) {
    return wells.length === 1 ? shortWell(sorted[0] as string) : `${shortWell(wellId(rMin, cMin))}–${shortWell(wellId(rMax, cMax))}`;
  }
  const shown = sorted.slice(0, limit).map(shortWell).join(', ');
  return sorted.length > limit ? `${shown}, …` : shown;
}

export function wellsByCondition(wells: readonly WellAssignment[]): Map<string, WellAssignment[]> {
  const map = new Map<string, WellAssignment[]>();
  for (const w of wells) {
    const list = map.get(w.condition) ?? [];
    list.push(w);
    map.set(w.condition, list);
  }
  return map;
}

/** Number of replicate levels recorded for a condition (distinct replicate numbers). */
export function replicateCount(wells: readonly WellAssignment[]): number {
  return new Set(wells.map((w) => w.replicate)).size;
}

export function concentrationText(c: Condition, locale: string): string {
  if (c.concentration == null || (!c.compound && c.concentration === 0)) return '—';
  const value = new Intl.NumberFormat(locale, { maximumSignificantDigits: 4 }).format(c.concentration);
  return c.unit ? `${value} ${c.unit}` : value;
}

/**
 * Undo within this browser session: each accepted edit pushes the revision it
 * replaced; undo restores the top revision (as a new revision) and pops it.
 */
export interface UndoStack {
  experimentId: string | null;
  revisions: number[];
}

export function pushUndo(stack: UndoStack, experimentId: string, replaced: number): UndoStack {
  const revisions = stack.experimentId === experimentId ? stack.revisions : [];
  return { experimentId, revisions: [...revisions, replaced] };
}

export function popUndo(stack: UndoStack, experimentId: string): { revision: number | null; stack: UndoStack } {
  if (stack.experimentId !== experimentId || stack.revisions.length === 0) return { revision: null, stack };
  const revisions = stack.revisions.slice(0, -1);
  return { revision: stack.revisions[stack.revisions.length - 1] as number, stack: { experimentId, revisions } };
}

/** Value of a per-well readout. */
export function metricValue(row: WellRow, metric: StatsMetric): number | null {
  const value = row[metric];
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

/** Cyan → violet → magenta ramp of the heatmap (`t` in 0…1). */
export function heatColor(t: number): string {
  const stops: [number, [number, number, number]][] = [
    [0, [34, 211, 238]],
    [0.5, [139, 92, 246]],
    [1, [255, 62, 165]],
  ];
  const x = Math.min(1, Math.max(0, t));
  for (let i = 1; i < stops.length; i += 1) {
    const [p1, c1] = stops[i] as [number, [number, number, number]];
    const [p0, c0] = stops[i - 1] as [number, [number, number, number]];
    if (x <= p1) {
      const f = (x - p0) / (p1 - p0);
      const rgb = c0.map((v, k) => Math.round(v + f * ((c1[k] as number) - v)));
      return `rgb(${rgb.join(', ')})`;
    }
  }
  return 'rgb(255, 62, 165)';
}

export function valueRange(values: readonly (number | null)[]): [number, number] | null {
  const finite = values.filter((v): v is number => v !== null);
  if (finite.length === 0) return null;
  const lo = Math.min(...finite);
  const hi = Math.max(...finite);
  return [lo, hi === lo ? lo + 1 : hi];
}

/** p-value text: `< 0.001` style is avoided; small values use scientific notation with 2 digits. */
export function formatP(p: number, locale: string): string {
  // p underflows to 0 only below the smallest double: say so instead of printing 0.0 × 10⁰
  if (p <= 0) return `< 1 × 10${superscript(-300)}`;
  if (p >= 0.001) return new Intl.NumberFormat(locale, { maximumSignificantDigits: 3 }).format(p);
  const [mantissa, exponent] = p.toExponential(1).split('e');
  return `${mantissa?.replace('.', locale.startsWith('ru') ? ',' : '.')} × 10${superscript(Number(exponent))}`;
}

const SUPERSCRIPT: Record<string, string> = { '-': '⁻', '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴', '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹' };

function superscript(n: number): string {
  return String(n)
    .split('')
    .map((ch) => SUPERSCRIPT[ch] ?? ch)
    .join('');
}

/** Gallery picks: the reference, then the highest concentration of each compound, then other conditions. */
export function galleryConditions(doc: Experiment, limit = 4): Condition[] {
  const assigned = new Set(doc.wells.map((w) => w.condition));
  const available = doc.conditions.filter((c) => assigned.has(c.id));
  const picks: Condition[] = [];
  const reference = available.find((c) => c.id === doc.reference_condition);
  if (reference) picks.push(reference);
  const top = new Map<string, Condition>();
  for (const c of available) {
    if (!c.compound || c === reference) continue;
    const current = top.get(c.compound);
    if (!current || (c.concentration ?? 0) > (current.concentration ?? 0)) top.set(c.compound, c);
  }
  for (const c of top.values()) if (picks.length < limit) picks.push(c);
  for (const c of available) if (picks.length < limit && !picks.includes(c)) picks.push(c);
  return picks;
}

/** Text file name for an export link. */
export function downloadName(experimentId: string, name: string): string {
  return `${experimentId}_${name}`;
}

/**
 * Keyboard movement in a plate grid (roving focus): arrows move one well,
 * Home/End go to the first/last well of the row, Ctrl+Home/Ctrl+End to A01 and
 * the last well. Returns null for other keys.
 */
export function moveWell(well: string, key: string, ctrl: boolean, format: PlateFormat): string | null {
  const [rows, cols] = PLATE_SHAPES[format];
  const [r, c] = wellPosition(well);
  const clamp = (v: number, max: number) => Math.min(max - 1, Math.max(0, v));
  switch (key) {
    case 'ArrowUp':
      return wellId(clamp(r - 1, rows), c);
    case 'ArrowDown':
      return wellId(clamp(r + 1, rows), c);
    case 'ArrowLeft':
      return wellId(r, clamp(c - 1, cols));
    case 'ArrowRight':
      return wellId(r, clamp(c + 1, cols));
    case 'Home':
      return ctrl ? wellId(0, 0) : wellId(r, 0);
    case 'End':
      return ctrl ? wellId(rows - 1, cols - 1) : wellId(r, cols - 1);
    default:
      return null;
  }
}

/** Zero-padded well list for QC text (`A01, B07, …`), at most `limit` wells. */
export function wellList(wells: readonly string[], limit = 6): string {
  const shown = wells.slice(0, limit).join(', ');
  return wells.length > limit ? `${shown}, …` : shown;
}

/** A representative nucleus of a run: median area among the objects not touching the border. */
export function representativeObject(
  columns: readonly string[],
  rows: readonly (readonly (number | string | null)[])[],
): { x: number; y: number; diameter: number } | null {
  const at = (name: string) => columns.indexOf(name);
  const [ia, ix, iy, ib] = [at('area_px'), at('centroid_x_px'), at('centroid_y_px'), at('touches_border')];
  if (ia < 0 || ix < 0 || iy < 0) return null;
  const inner = rows.filter((row) => ib < 0 || row[ib] !== 1).filter((row) => typeof row[ia] === 'number');
  const pool = inner.length ? inner : rows.filter((row) => typeof row[ia] === 'number');
  if (pool.length === 0) return null;
  const sorted = [...pool].sort((a, b) => (a[ia] as number) - (b[ia] as number));
  const median = sorted[Math.floor(sorted.length / 2)] as readonly (number | string | null)[];
  return { x: Number(median[ix]), y: Number(median[iy]), diameter: 2 * Math.sqrt((median[ia] as number) / Math.PI) };
}

/**
 * CSS background geometry that shows a square window of `size` image pixels
 * centred on (x, y) of a `width` × `height` image (window clamped to the image).
 */
export function cropBackground(x: number, y: number, size: number, width: number, height: number): { size: string; position: string } {
  const side = Math.max(1, Math.min(size, width, height));
  const left = Math.min(Math.max(0, x - side / 2), width - side);
  const top = Math.min(Math.max(0, y - side / 2), height - side);
  const px = width > side ? (100 * left) / (width - side) : 0;
  const py = height > side ? (100 * top) / (height - side) : 0;
  return { size: `${(100 * width) / side}% ${(100 * height) / side}%`, position: `${px}% ${py}%` };
}

/** Whether two image mappings hold the same (well, ref, field) entries, in any order. */
export function sameImages(
  a: readonly { well: string; ref: string; field?: number | null }[],
  b: readonly { well: string; ref: string; field?: number | null }[],
): boolean {
  if (a.length !== b.length) return false;
  const key = (i: { well: string; ref: string; field?: number | null }) => `${i.well}|${i.field ?? 1}|${i.ref}`;
  const left = new Set(a.map(key));
  return b.every((i) => left.has(key(i)));
}

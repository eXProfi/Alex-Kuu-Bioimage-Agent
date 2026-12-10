/**
 * Label correction model of the Segmentation workbench (task_0011): an editable
 * copy of a run's label plane with a bounded undo history. Every operation is
 * stored as a pixel patch (indices with their values before and after), so undo
 * and redo restore exactly what changed. The history keeps the newest
 * `HISTORY_LIMIT` operations; older ones stay applied and keep counting.
 *
 * Each label keeps a bounding box (grown as pixels take the label, never
 * shrunk, so it always covers the label): merge, delete, split and the
 * highlight repaint scan those boxes instead of the whole plane, which keeps a
 * 4096² plane responsive.
 *
 * Operation counts follow the manifest `edits` summary: brush, fill and polygon
 * are `paint`; eraser and delete are `erase`; merge and split count as
 * themselves; ignoring a QC finding records a history entry without pixels.
 */

import type { EditSummary } from '../api/types';
import type { LabelArray } from './npy';

export const HISTORY_LIMIT = 50;
/** A split fragment smaller than this share of the object (or 4 px) is cut debris, not a new object. */
const SPLIT_DEBRIS_FRACTION = 0.02;

export type EditKind = 'paint' | 'erase' | 'fill' | 'polygon' | 'merge' | 'split' | 'delete' | 'ignore';

export interface Bounds {
  x0: number;
  y0: number;
  /** Exclusive. */
  x1: number;
  y1: number;
}

export interface Point {
  x: number;
  y: number;
}

interface Patch {
  index: Uint32Array;
  before: Uint32Array;
  after: Uint32Array;
}

export interface HistoryEntry {
  id: number;
  kind: EditKind;
  /** Labels the operation acted on or produced (for its description). */
  labels: number[];
  /** Milliseconds since the epoch. */
  ts: number;
  patch: Patch | null;
  bounds: Bounds | null;
}

export type EditFailure =
  | 'no-labels'
  | 'unchanged'
  | 'cut-incomplete'
  | 'fill-open-region'
  | 'polygon-too-small'
  | 'out-of-bounds';

export type EditResult = { ok: true; entry: HistoryEntry } | { ok: false; reason: EditFailure };

const COUNTED: Record<EditKind, keyof EditSummary | null> = {
  paint: 'paint',
  fill: 'paint',
  polygon: 'paint',
  erase: 'erase',
  delete: 'erase',
  merge: 'merge',
  split: 'split',
  ignore: null,
};

function emptyCounts(): EditSummary {
  return { merge: 0, split: 0, paint: 0, erase: 0 };
}

/** Collects changed pixels while an operation runs; the first recorded value is the "before" value. */
class PatchBuilder {
  private readonly before = new Map<number, number>();

  constructor(private readonly data: Uint32Array) {}

  set(index: number, value: number): void {
    const current = this.data[index]!;
    if (current === value) return;
    if (!this.before.has(index)) this.before.set(index, current);
    this.data[index] = value;
  }

  get size(): number {
    return this.before.size;
  }

  /** The patch of pixels whose final value differs from their first one, or null. */
  build(width: number): { patch: Patch; bounds: Bounds } | null {
    const kept: number[] = [];
    for (const [index, value] of this.before) if (this.data[index] !== value) kept.push(index);
    if (kept.length === 0) return null;
    kept.sort((a, b) => a - b);
    const index = Uint32Array.from(kept);
    const before = new Uint32Array(index.length);
    const after = new Uint32Array(index.length);
    let x0 = Infinity;
    let y0 = Infinity;
    let x1 = -Infinity;
    let y1 = -Infinity;
    for (let i = 0; i < index.length; i += 1) {
      const at = index[i]!;
      before[i] = this.before.get(at)!;
      after[i] = this.data[at]!;
      const x = at % width;
      const y = (at - x) / width;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    return { patch: { index, before, after }, bounds: { x0, y0, x1: x1 + 1, y1: y1 + 1 } };
  }

  /** Restores every recorded pixel (an operation that turned out to be invalid). */
  revert(): void {
    for (const [index, value] of this.before) this.data[index] = value;
    this.before.clear();
  }
}

interface Stroke {
  kind: 'paint' | 'erase';
  label: number;
  radius: number;
  last: Point;
  builder: PatchBuilder;
}

/** Editable label plane with a 50-step patch history. */
export class LabelDraft {
  readonly width: number;
  readonly height: number;
  /** Current label values (row-major); mutate only through the operations. */
  readonly data: Uint32Array;
  private readonly entriesList: HistoryEntry[] = [];
  private position = 0;
  private droppedCounts = emptyCounts();
  private droppedChanges = 0;
  private nextId = 1;
  private top: number;
  private stroke: Stroke | null = null;
  /** Area changed since the last `takeDirty` (the whole plane at first). */
  private dirtyArea: Bounds | null;
  /** Per label, a box covering all its pixels (exclusive max; may be larger than the label after edits). */
  private readonly boxes = new Map<number, Bounds>();

  constructor(labels: LabelArray) {
    this.width = labels.width;
    this.height = labels.height;
    this.data = Uint32Array.from(labels.data);
    this.dirtyArea = { x0: 0, y0: 0, x1: this.width, y1: this.height };
    let top = 0;
    const { width, data, boxes } = this;
    for (let y = 0, i = 0; y < this.height; y += 1) {
      let run = 0; // label of the current horizontal run, extended once per run
      for (let x = 0; x < width; x += 1, i += 1) {
        const v = data[i]!;
        if (v === run || v === 0) {
          run = v;
          continue;
        }
        run = v;
        if (v > top) top = v;
        let end = x + 1;
        while (end < width && data[i + end - x] === v) end += 1;
        const box = boxes.get(v);
        if (!box) boxes.set(v, { x0: x, y0: y, x1: end, y1: y + 1 });
        else {
          if (x < box.x0) box.x0 = x;
          if (end > box.x1) box.x1 = end;
          if (y + 1 > box.y1) box.y1 = y + 1;
        }
      }
    }
    this.top = top;
  }

  /** A box covering every pixel of `label` (possibly larger), or null when the label never existed. */
  boxOf(label: number): Bounds | null {
    const box = this.boxes.get(label);
    return box ? { ...box } : null;
  }

  /** Grows the box of `value` to cover pixel `index`. */
  private cover(index: number, value: number): void {
    if (value === 0) return;
    const x = index % this.width;
    const y = (index - x) / this.width;
    const box = this.boxes.get(value);
    if (!box) {
      this.boxes.set(value, { x0: x, y0: y, x1: x + 1, y1: y + 1 });
      return;
    }
    if (x < box.x0) box.x0 = x;
    if (x >= box.x1) box.x1 = x + 1;
    if (y < box.y0) box.y0 = y;
    if (y >= box.y1) box.y1 = y + 1;
  }

  /** Calls `visit` with each pixel index inside the boxes of `labels` (each box once; boxes may overlap). */
  private scanBoxes(labels: Iterable<number>, visit: (index: number) => void): void {
    for (const label of labels) {
      const box = this.boxes.get(label);
      if (!box) continue;
      for (let y = box.y0; y < box.y1; y += 1) {
        const row = y * this.width;
        for (let x = box.x0; x < box.x1; x += 1) visit(row + x);
      }
    }
  }

  /** Returns the plane area changed since the previous call (for repainting) and resets it. */
  takeDirty(): Bounds | null {
    const area = this.dirtyArea;
    this.dirtyArea = null;
    return area;
  }

  private markDirty(bounds: Bounds | null): void {
    if (bounds) this.dirtyArea = unionBounds(this.dirtyArea, bounds);
  }

  // --------------------------------------------------------------------------- history

  get entries(): readonly HistoryEntry[] {
    return this.entriesList;
  }

  /** Number of entries applied (the history cursor). */
  get cursor(): number {
    return this.position;
  }

  get canUndo(): boolean {
    return this.position > 0 && this.stroke === null;
  }

  get canRedo(): boolean {
    return this.position < this.entriesList.length && this.stroke === null;
  }

  /** True when the applied operations changed at least one pixel (the draft differs from the run). */
  get dirty(): boolean {
    if (this.droppedChanges > 0) return true;
    return this.entriesList.slice(0, this.position).some((e) => e.patch !== null);
  }

  /** Operation counts of the applied operations, including those dropped from the history. */
  counts(): EditSummary {
    const counts = { ...this.droppedCounts };
    for (const entry of this.entriesList.slice(0, this.position)) {
      const key = COUNTED[entry.kind];
      if (key) counts[key] += 1;
    }
    return counts;
  }

  /** Undoes the newest applied entry; returns it, or null when there is nothing to undo. */
  undo(): HistoryEntry | null {
    if (!this.canUndo) return null;
    this.position -= 1;
    const entry = this.entriesList[this.position]!;
    if (entry.patch) this.write(entry.patch.index, entry.patch.before);
    this.markDirty(entry.bounds);
    return entry;
  }

  /** Re-applies the next undone entry; returns it, or null when there is nothing to redo. */
  redo(): HistoryEntry | null {
    if (!this.canRedo) return null;
    const entry = this.entriesList[this.position]!;
    if (entry.patch) this.write(entry.patch.index, entry.patch.after);
    this.markDirty(entry.bounds);
    this.position += 1;
    return entry;
  }

  private write(index: Uint32Array, values: Uint32Array): void {
    for (let i = 0; i < index.length; i += 1) {
      this.data[index[i]!] = values[i]!;
      this.cover(index[i]!, values[i]!);
    }
  }

  private commit(kind: EditKind, labels: number[], built: { patch: Patch; bounds: Bounds } | null): HistoryEntry {
    // A new operation discards the undone entries after the cursor.
    this.entriesList.splice(this.position);
    const entry: HistoryEntry = {
      id: this.nextId,
      kind,
      labels,
      ts: Date.now(),
      patch: built?.patch ?? null,
      bounds: built?.bounds ?? null,
    };
    this.nextId += 1;
    if (entry.patch) for (let i = 0; i < entry.patch.index.length; i += 1) this.cover(entry.patch.index[i]!, entry.patch.after[i]!);
    this.markDirty(entry.bounds);
    this.entriesList.push(entry);
    this.position = this.entriesList.length;
    while (this.entriesList.length > HISTORY_LIMIT) {
      const dropped = this.entriesList.shift()!;
      this.position -= 1;
      const key = COUNTED[dropped.kind];
      if (key) this.droppedCounts[key] += 1;
      if (dropped.patch) this.droppedChanges += 1;
    }
    return entry;
  }

  // --------------------------------------------------------------------------- queries

  /** Label at plane pixel (x, y), or 0 outside the plane. */
  labelAt(x: number, y: number): number {
    const xi = Math.floor(x);
    const yi = Math.floor(y);
    if (xi < 0 || yi < 0 || xi >= this.width || yi >= this.height) return 0;
    return this.data[yi * this.width + xi]!;
  }

  /** A label ID not used in the plane. */
  nextLabel(): number {
    return this.top + 1;
  }

  /** Number of distinct non-zero labels. */
  objectCount(): number {
    const seen = new Set<number>();
    for (let i = 0; i < this.data.length; i += 1) if (this.data[i]) seen.add(this.data[i]!);
    return seen.size;
  }

  /** Bounding box of the given labels, or null when none is present. */
  boundsOf(labels: readonly number[]): Bounds | null {
    const wanted = new Set(labels.filter((l) => l > 0));
    if (wanted.size === 0) return null;
    let x0 = Infinity;
    let y0 = Infinity;
    let x1 = -Infinity;
    let y1 = -Infinity;
    const { width, data } = this;
    this.scanBoxes(wanted, (i) => {
      if (!wanted.has(data[i]!)) return;
      const x = i % width;
      const y = (i - x) / width;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    });
    return x1 < 0 ? null : { x0, y0, x1: x1 + 1, y1: y1 + 1 };
  }

  private use(label: number): void {
    if (label > this.top) this.top = label;
  }

  // --------------------------------------------------------------------------- object operations

  /** Merges the labels into the smallest of them (one operation). */
  merge(labels: readonly number[]): EditResult {
    const present = this.presentLabels(labels);
    if (present.length < 2) return { ok: false, reason: 'no-labels' };
    const target = present[0]!;
    const others = new Set(present.slice(1));
    const builder = new PatchBuilder(this.data);
    this.scanBoxes(others, (i) => {
      if (others.has(this.data[i]!)) builder.set(i, target);
    });
    return { ok: true, entry: this.commit('merge', present, builder.build(this.width)) };
  }

  /** Sets the labels to background (one operation). */
  deleteLabels(labels: readonly number[]): EditResult {
    const present = new Set(this.presentLabels(labels));
    if (present.size === 0) return { ok: false, reason: 'no-labels' };
    const builder = new PatchBuilder(this.data);
    this.scanBoxes(present, (i) => {
      if (present.has(this.data[i]!)) builder.set(i, 0);
    });
    return { ok: true, entry: this.commit('delete', [...present], builder.build(this.width)) };
  }

  /** Records that a QC finding was reviewed and left as it is (no pixel change). */
  ignore(labels: readonly number[]): EditResult {
    return { ok: true, entry: this.commit('ignore', [...labels], null) };
  }

  /**
   * Splits `label` along the cut polyline: the cut pixels separate the object
   * into 4-connected parts; the largest keeps the label, every other part gets
   * a new one, and the cut pixels join the part next to them. Fails when the
   * cut does not separate the object into two parts of meaningful size.
   */
  split(label: number, cut: readonly Point[]): EditResult {
    if (label <= 0 || cut.length < 2) return { ok: false, reason: 'cut-incomplete' };
    const box = this.boundsOf([label]);
    if (!box) return { ok: false, reason: 'no-labels' };
    const { width } = this;
    const onCut = new Set<number>();
    for (let i = 1; i < cut.length; i += 1) {
      for (const p of rasterLine(cut[i - 1]!, cut[i]!)) {
        if (p.x < box.x0 || p.y < box.y0 || p.x >= box.x1 || p.y >= box.y1) continue;
        const at = p.y * width + p.x;
        if (this.data[at] === label) onCut.add(at);
      }
    }
    // 4-connected parts of the object without the cut pixels.
    const part = new Map<number, number>();
    const sizes: number[] = [];
    let area = 0;
    for (let y: number = box.y0; y < box.y1; y += 1) {
      for (let x: number = box.x0; x < box.x1; x += 1) {
        const at = y * width + x;
        if (this.data[at] !== label) continue;
        area += 1;
        if (onCut.has(at) || part.has(at)) continue;
        const id = sizes.length;
        let size = 0;
        const stack = [at];
        part.set(at, id);
        while (stack.length) {
          const cur = stack.pop()!;
          size += 1;
          const cx = cur % width;
          const cy = (cur - cx) / width;
          for (const [nx, ny] of [
            [cx - 1, cy],
            [cx + 1, cy],
            [cx, cy - 1],
            [cx, cy + 1],
          ] as const) {
            if (nx < box.x0 || ny < box.y0 || nx >= box.x1 || ny >= box.y1) continue;
            const n = ny * width + nx;
            if (this.data[n] !== label || onCut.has(n) || part.has(n)) continue;
            part.set(n, id);
            stack.push(n);
          }
        }
        sizes.push(size);
      }
    }
    const minimum = Math.max(4, Math.ceil(area * SPLIT_DEBRIS_FRACTION));
    const kept = sizes.map((size, id) => ({ size, id })).filter((p) => p.size >= minimum).sort((a, b) => b.size - a.size || a.id - b.id);
    if (kept.length < 2) return { ok: false, reason: 'cut-incomplete' };
    const newLabel = new Map<number, number>();
    newLabel.set(kept[0]!.id, label);
    let next = this.nextLabel();
    for (const p of kept.slice(1)) {
      newLabel.set(p.id, next);
      next += 1;
    }
    // Cut pixels and debris join a neighbouring kept part, growing outwards until all are assigned.
    const assigned = new Map<number, number>();
    let pending: number[] = [];
    for (const [at, id] of part) {
      const value = newLabel.get(id);
      if (value === undefined) pending.push(at);
      else assigned.set(at, value);
    }
    pending.push(...onCut);
    while (pending.length) {
      const rest: number[] = [];
      const grown: Array<[number, number]> = [];
      for (const at of pending) {
        const x = at % width;
        const neighbours = [x > 0 ? at - 1 : -1, x < width - 1 ? at + 1 : -1, at - width, at + width];
        const value = neighbours.map((n) => (n >= 0 ? assigned.get(n) : undefined)).find((v) => v !== undefined);
        if (value === undefined) rest.push(at);
        else grown.push([at, value]);
      }
      if (grown.length === 0) {
        // Isolated pixels (no kept neighbour at all) stay with the original label.
        for (const at of rest) assigned.set(at, label);
        break;
      }
      for (const [at, value] of grown) assigned.set(at, value);
      pending = rest;
    }
    const builder = new PatchBuilder(this.data);
    for (const [at, value] of assigned) builder.set(at, value);
    const created = kept.slice(1).map((p) => newLabel.get(p.id)!);
    for (const value of created) this.use(value);
    return { ok: true, entry: this.commit('split', [label, ...created], builder.build(this.width)) };
  }

  // --------------------------------------------------------------------------- painting

  /** Starts a brush or eraser stroke at `point` with a disk of `diameter` plane pixels. */
  beginStroke(kind: 'paint' | 'erase', label: number, point: Point, diameter: number): void {
    this.cancelStroke(); // a stroke left open (its pointer-up never arrived) must not keep unrecorded pixels
    this.stroke = { kind, label: kind === 'erase' ? 0 : label, radius: Math.max(0.5, diameter / 2), last: point, builder: new PatchBuilder(this.data) };
    this.stamp(point);
  }

  /** Continues the stroke to `point`; returns the bounds painted by this segment, or null. */
  strokeTo(point: Point): Bounds | null {
    const stroke = this.stroke;
    if (!stroke) return null;
    const { last, radius } = stroke;
    const distance = Math.hypot(point.x - last.x, point.y - last.y);
    const steps = Math.max(1, Math.ceil(distance / Math.max(0.5, radius / 2)));
    for (let i = 1; i <= steps; i += 1) {
      this.stamp({ x: last.x + ((point.x - last.x) * i) / steps, y: last.y + ((point.y - last.y) * i) / steps });
    }
    stroke.last = point;
    return clampBounds(
      {
        x0: Math.floor(Math.min(last.x, point.x) - radius),
        y0: Math.floor(Math.min(last.y, point.y) - radius),
        x1: Math.ceil(Math.max(last.x, point.x) + radius) + 1,
        y1: Math.ceil(Math.max(last.y, point.y) + radius) + 1,
      },
      this.width,
      this.height,
    );
  }

  get stroking(): boolean {
    return this.stroke !== null;
  }

  /** Ends the stroke as one history entry; a stroke that changed nothing is not recorded. */
  endStroke(): EditResult {
    const stroke = this.stroke;
    if (!stroke) return { ok: false, reason: 'unchanged' };
    this.stroke = null;
    const built = stroke.builder.build(this.width);
    if (!built) return { ok: false, reason: 'unchanged' };
    if (stroke.label > 0) this.use(stroke.label);
    return { ok: true, entry: this.commit(stroke.kind, stroke.label > 0 ? [stroke.label] : [], built) };
  }

  /** Abandons the stroke and restores its pixels. */
  cancelStroke(): Bounds | null {
    const stroke = this.stroke;
    if (!stroke) return null;
    this.stroke = null;
    const built = stroke.builder.build(this.width);
    stroke.builder.revert();
    this.markDirty(built?.bounds ?? null);
    return built?.bounds ?? null;
  }

  private stamp(center: Point): void {
    const stroke = this.stroke!;
    const r = stroke.radius;
    const x0 = Math.max(0, Math.floor(center.x - r));
    const x1 = Math.min(this.width - 1, Math.ceil(center.x + r));
    const y0 = Math.max(0, Math.floor(center.y - r));
    const y1 = Math.min(this.height - 1, Math.ceil(center.y + r));
    const r2 = r * r;
    if (x1 >= x0 && y1 >= y0) this.markDirty({ x0, y0, x1: x1 + 1, y1: y1 + 1 });
    for (let y = y0; y <= y1; y += 1) {
      const dy = y + 0.5 - center.y;
      for (let x = x0; x <= x1; x += 1) {
        const dx = x + 0.5 - center.x;
        if (dx * dx + dy * dy <= r2) stroke.builder.set(y * this.width + x, stroke.label);
      }
    }
    // The pixel under the pointer is always painted, even when a small disk misses its centre.
    const cx = Math.floor(center.x);
    const cy = Math.floor(center.y);
    if (cx >= 0 && cy >= 0 && cx < this.width && cy < this.height) stroke.builder.set(cy * this.width + cx, stroke.label);
  }

  /**
   * Flood-fills the 4-connected region under `point` with `label`. Filling the
   * background region that reaches the plane edge is refused (it is not a hole).
   */
  fill(point: Point, label: number): EditResult {
    const x = Math.floor(point.x);
    const y = Math.floor(point.y);
    if (x < 0 || y < 0 || x >= this.width || y >= this.height) return { ok: false, reason: 'out-of-bounds' };
    const { width, height, data } = this;
    const start = y * width + x;
    const source = data[start]!;
    if (source === label) return { ok: false, reason: 'unchanged' };
    const region: number[] = [];
    const seen = new Uint8Array(width * height);
    const stack = [start];
    seen[start] = 1;
    let open = false;
    while (stack.length) {
      const cur = stack.pop()!;
      region.push(cur);
      const cx = cur % width;
      const cy = (cur - cx) / width;
      if (cx === 0 || cy === 0 || cx === width - 1 || cy === height - 1) open = true;
      if (open && source === 0) return { ok: false, reason: 'fill-open-region' };
      if (cx > 0) visit(cur - 1);
      if (cx < width - 1) visit(cur + 1);
      if (cy > 0) visit(cur - width);
      if (cy < height - 1) visit(cur + width);
    }
    const builder = new PatchBuilder(this.data);
    for (const at of region) builder.set(at, label);
    this.use(label);
    return { ok: true, entry: this.commit('fill', [label], builder.build(width)) };

    function visit(n: number): void {
      if (seen[n] || data[n] !== source) return;
      seen[n] = 1;
      stack.push(n);
    }
  }

  /** Fills the closed polygon (pixel centres inside, even-odd rule) with `label`. */
  polygon(points: readonly Point[], label: number): EditResult {
    if (points.length < 3) return { ok: false, reason: 'polygon-too-small' };
    const box = clampBounds(
      {
        x0: Math.floor(Math.min(...points.map((p) => p.x))),
        y0: Math.floor(Math.min(...points.map((p) => p.y))),
        x1: Math.ceil(Math.max(...points.map((p) => p.x))) + 1,
        y1: Math.ceil(Math.max(...points.map((p) => p.y))) + 1,
      },
      this.width,
      this.height,
    );
    if (!box) return { ok: false, reason: 'out-of-bounds' };
    const builder = new PatchBuilder(this.data);
    for (let y = box.y0; y < box.y1; y += 1) {
      for (let x = box.x0; x < box.x1; x += 1) {
        if (insidePolygon(x + 0.5, y + 0.5, points)) builder.set(y * this.width + x, label);
      }
    }
    const built = builder.build(this.width);
    if (!built) return { ok: false, reason: 'unchanged' };
    this.use(label);
    return { ok: true, entry: this.commit('polygon', [label], built) };
  }

  private presentLabels(labels: readonly number[]): number[] {
    const present: number[] = [];
    for (const label of new Set(labels.filter((l) => l > 0))) {
      const box = this.boxes.get(label);
      if (!box) continue;
      search: for (let y = box.y0; y < box.y1; y += 1) {
        const row = y * this.width;
        for (let x = box.x0; x < box.x1; x += 1) {
          if (this.data[row + x] === label) {
            present.push(label);
            break search;
          }
        }
      }
    }
    return present.sort((a, b) => a - b);
  }
}

/** Integer pixels of the segment from `a` to `b` (Bresenham, 8-connected). */
export function rasterLine(a: Point, b: Point): Point[] {
  let x0 = Math.floor(a.x);
  let y0 = Math.floor(a.y);
  const x1 = Math.floor(b.x);
  const y1 = Math.floor(b.y);
  const dx = Math.abs(x1 - x0);
  const dy = -Math.abs(y1 - y0);
  const sx = x0 < x1 ? 1 : -1;
  const sy = y0 < y1 ? 1 : -1;
  let err = dx + dy;
  const out: Point[] = [];
  for (;;) {
    out.push({ x: x0, y: y0 });
    if (x0 === x1 && y0 === y1) break;
    const e2 = 2 * err;
    if (e2 >= dy) {
      err += dy;
      x0 += sx;
    }
    if (e2 <= dx) {
      err += dx;
      y0 += sy;
    }
  }
  return out;
}

/** Even-odd point-in-polygon test. */
export function insidePolygon(x: number, y: number, points: readonly Point[]): boolean {
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
    const pi = points[i]!;
    const pj = points[j]!;
    if (pi.y > y !== pj.y > y && x < ((pj.x - pi.x) * (y - pi.y)) / (pj.y - pi.y) + pi.x) inside = !inside;
  }
  return inside;
}

/** `bounds` clipped to the plane, or null when nothing is left. */
export function clampBounds(bounds: Bounds, width: number, height: number): Bounds | null {
  const x0 = Math.max(0, bounds.x0);
  const y0 = Math.max(0, bounds.y0);
  const x1 = Math.min(width, bounds.x1);
  const y1 = Math.min(height, bounds.y1);
  return x1 > x0 && y1 > y0 ? { x0, y0, x1, y1 } : null;
}

/** Union of two bounds (either may be null). */
export function unionBounds(a: Bounds | null, b: Bounds | null): Bounds | null {
  if (!a) return b;
  if (!b) return a;
  return { x0: Math.min(a.x0, b.x0), y0: Math.min(a.y0, b.y0), x1: Math.max(a.x1, b.x1), y1: Math.max(a.y1, b.y1) };
}

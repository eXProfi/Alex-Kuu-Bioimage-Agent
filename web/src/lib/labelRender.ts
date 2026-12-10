/**
 * RGBA rendering of label planes for the Segmentation workbench canvases
 * (task_0011). Every function repaints only a rectangle of a full-plane RGBA
 * buffer, so an edit redraws just the pixels it touched (plus a one-pixel rim
 * for the contours around them).
 */

import type { CompareObjects } from '../api/types';
import type { Bounds } from './labelDraft';
import { Palette } from './labelColors';

export interface LabelStyle {
  /** Fill opacity of object interiors (0–255); 0 draws contours only. */
  fillAlpha: number;
  /** Draw object boundaries opaque. */
  contours: boolean;
  /** Labels drawn with a white boundary. */
  highlight: ReadonlySet<number>;
}

/** Difference-mode categories (Compare runs). */
export type DiffCategory = 'added' | 'removed' | 'merged' | 'split';

/** Difference legend colours (RGB) shared by the canvas and the legend swatches. */
export const DIFF_COLORS: Record<DiffCategory, [number, number, number]> = {
  added: [47, 224, 138],
  removed: [240, 72, 160],
  merged: [240, 180, 50],
  split: [150, 110, 255],
};

const MATCHED_BOUNDARY: [number, number, number] = [150, 160, 175];
const HIGHLIGHT: [number, number, number] = [255, 255, 255];

/** True when pixel `i` at (x, y) has a 4-neighbour inside the plane with another value. */
function isBoundary(labels: Uint32Array, width: number, height: number, x: number, y: number, i: number): boolean {
  const v = labels[i]!;
  return (
    (x > 0 && labels[i - 1] !== v) ||
    (x < width - 1 && labels[i + 1] !== v) ||
    (y > 0 && labels[i - width] !== v) ||
    (y < height - 1 && labels[i + width] !== v)
  );
}

/** The rectangle grown by one pixel (boundaries of neighbouring pixels change with an edit), clipped to the plane. */
export function withRim(bounds: Bounds, width: number, height: number): Bounds {
  return {
    x0: Math.max(0, bounds.x0 - 1),
    y0: Math.max(0, bounds.y0 - 1),
    x1: Math.min(width, bounds.x1 + 1),
    y1: Math.min(height, bounds.y1 + 1),
  };
}

/** Paints `labels` in their palette colours into `out` (RGBA, full plane) inside `bounds`. */
export function paintLabels(
  out: Uint8ClampedArray,
  labels: Uint32Array,
  width: number,
  height: number,
  bounds: Bounds,
  style: LabelStyle,
  palette: Palette,
): void {
  for (let y = bounds.y0; y < bounds.y1; y += 1) {
    for (let x = bounds.x0; x < bounds.x1; x += 1) {
      const i = y * width + x;
      const o = 4 * i;
      const v = labels[i]!;
      if (v === 0) {
        out[o + 3] = 0;
        continue;
      }
      const edge = style.contours && isBoundary(labels, width, height, x, y, i);
      if (style.highlight.has(v) && edge) {
        out[o] = HIGHLIGHT[0];
        out[o + 1] = HIGHLIGHT[1];
        out[o + 2] = HIGHLIGHT[2];
        out[o + 3] = 255;
        continue;
      }
      const c = palette.packed(v);
      out[o] = (c >> 16) & 255;
      out[o + 1] = (c >> 8) & 255;
      out[o + 2] = c & 255;
      out[o + 3] = edge ? 255 : style.fillAlpha;
    }
  }
}

/** Per-label lookups of a `compare/objects` report. */
export interface DiffIndex {
  /** Category of each label of run B that is not one-to-one matched. */
  b: Map<number, DiffCategory>;
  /** Labels of run A without any counterpart in B. */
  removed: Set<number>;
}

export function diffIndex(report: CompareObjects): DiffIndex {
  const b = new Map<number, DiffCategory>();
  for (const label of report.added) b.set(label, 'added');
  for (const group of report.split) for (const label of group.b) b.set(label, 'split');
  for (const group of report.merged) b.set(group.b, 'merged');
  return { b, removed: new Set(report.removed) };
}

/**
 * Difference mode: added, split and merged objects of B filled in their
 * category colour, removed objects of A in magenta, matched objects of B
 * outlined in grey.
 */
export function paintDifference(
  out: Uint8ClampedArray,
  a: Uint32Array,
  b: Uint32Array,
  width: number,
  height: number,
  bounds: Bounds,
  index: DiffIndex,
  fillAlpha: number,
): void {
  for (let y = bounds.y0; y < bounds.y1; y += 1) {
    for (let x = bounds.x0; x < bounds.x1; x += 1) {
      const i = y * width + x;
      const o = 4 * i;
      const vb = b[i]!;
      const va = a[i]!;
      let rgb: [number, number, number] | null = null;
      let alpha = 0;
      const category = vb ? index.b.get(vb) : undefined;
      if (category) {
        rgb = DIFF_COLORS[category];
        alpha = isBoundary(b, width, height, x, y, i) ? 255 : fillAlpha;
      } else if (va && index.removed.has(va)) {
        rgb = DIFF_COLORS.removed;
        alpha = isBoundary(a, width, height, x, y, i) ? 255 : fillAlpha;
      } else if (vb && isBoundary(b, width, height, x, y, i)) {
        rgb = MATCHED_BOUNDARY;
        alpha = 200;
      }
      if (!rgb) {
        out[o + 3] = 0;
        continue;
      }
      out[o] = rgb[0];
      out[o + 1] = rgb[1];
      out[o + 2] = rgb[2];
      out[o + 3] = alpha;
    }
  }
}

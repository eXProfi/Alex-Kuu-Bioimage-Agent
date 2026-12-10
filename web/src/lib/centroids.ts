/**
 * Centroid overlay geometry (control C4, "Centroids"): maps the run's
 * `centroid_x_px` / `centroid_y_px` measurements, which are pixel-centre
 * indices of the analysis level, to level-0 viewer coordinates, the frame of
 * the label tiles, object contours and `label_at`. Analysis pixel `c` spans
 * level-0 `[c × downsample, (c + 1) × downsample)`, so its centre sits at
 * `(c + 0.5) × downsample`.
 */

import type { MeasurementsPage } from '../api/types';

/** Columns the centroid overlay requests from `GET /api/runs/{id}/measurements`. */
export const CENTROID_COLUMNS = ['label', 'centroid_x_px', 'centroid_y_px'] as const;

export interface CentroidPoint {
  label: number;
  /** Level-0 pixel coordinates. */
  x: number;
  y: number;
}

/** Level-0 centroid of every row with finite coordinates; empty when the page lacks the columns. */
export function centroidPoints(page: Pick<MeasurementsPage, 'columns' | 'rows'> | undefined, downsample: number): CentroidPoint[] {
  if (!page) return [];
  const li = page.columns.indexOf('label');
  const xi = page.columns.indexOf('centroid_x_px');
  const yi = page.columns.indexOf('centroid_y_px');
  if (li < 0 || xi < 0 || yi < 0) return [];
  const factor = Number.isFinite(downsample) && downsample > 0 ? downsample : 1;
  const points: CentroidPoint[] = [];
  for (const row of page.rows) {
    const label = row[li];
    const cx = row[xi];
    const cy = row[yi];
    if (typeof label !== 'number' || typeof cx !== 'number' || typeof cy !== 'number') continue;
    if (!Number.isFinite(cx) || !Number.isFinite(cy)) continue;
    points.push({ label, x: (cx + 0.5) * factor, y: (cy + 0.5) * factor });
  }
  return points;
}

/**
 * One SVG path of zero-length subpaths, one per point. With a round line cap
 * and `vector-effect: non-scaling-stroke` each subpath renders as a dot of
 * constant screen size, so a thousand markers stay a single DOM node.
 */
export function centroidPath(points: readonly CentroidPoint[], include?: (label: number) => boolean): string {
  let d = '';
  for (const p of points) {
    if (include && !include(p.label)) continue;
    d += `M${round(p.x)} ${round(p.y)}h0`;
  }
  return d;
}

function round(v: number): number {
  return Math.round(v * 100) / 100;
}

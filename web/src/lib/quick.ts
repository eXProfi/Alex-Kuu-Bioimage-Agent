/**
 * Home quick-analysis helpers (task_0013): the field area sent for a time
 * estimate, the shown minutes and download sizes.
 */

import type { DetectedField } from '../api/types';

/** Median level-0 plane area of the fields that report a size (the server's `field_area`), or null. */
export function medianFieldArea(fields: readonly Pick<DetectedField, 'size_y' | 'size_x'>[]): number | null {
  const areas = fields
    .flatMap((field) => (field.size_y && field.size_x ? [field.size_y * field.size_x] : []))
    .sort((a, b) => a - b);
  return areas.length ? areas[Math.floor(areas.length / 2)] ?? null : null;
}

/** Whole minutes of an estimate, at least one (the CLI dry-run rounds the same way). */
export function estimateMinutes(seconds: number): number {
  return Math.max(1, Math.round(seconds / 60));
}

/** A byte count in megabytes with one decimal, in the user's locale (e.g. "32.4 MB", "32,4 МБ"). */
export function formatMegabytes(bytes: number, locale: string): string {
  return new Intl.NumberFormat(locale, { style: 'unit', unit: 'megabyte', maximumFractionDigits: 1 }).format(bytes / 1e6);
}

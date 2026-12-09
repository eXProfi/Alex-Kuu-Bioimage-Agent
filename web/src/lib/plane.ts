/**
 * Plane selection helpers (control C2) and pyramid level choices.
 */

import type { ImageMetadata, InputRecord, LevelInfo } from '../api/types';

export interface PlaneState {
  t: number;
  c: number;
  z: number;
  level: number;
}

/** Clamps an index into 0..size-1; non-finite input falls back to 0. */
export function clampIndex(value: number, size: number): number {
  if (!(size >= 1)) return 0;
  if (!Number.isFinite(value)) return 0;
  return Math.min(size - 1, Math.max(0, Math.round(value)));
}

/** Keyboard step for plane sliders: arrows ±1, PageUp/PageDown ±10, Home/End to the ends. */
export function stepIndex(current: number, size: number, key: string): number | null {
  switch (key) {
    case 'ArrowRight':
    case 'ArrowUp':
      return clampIndex(current + 1, size);
    case 'ArrowLeft':
    case 'ArrowDown':
      return clampIndex(current - 1, size);
    case 'PageUp':
      return clampIndex(current + 10, size);
    case 'PageDown':
      return clampIndex(current - 10, size);
    case 'Home':
      return 0;
    case 'End':
      return clampIndex(size - 1, size);
    default:
      return null;
  }
}

export function middleZ(sizeZ: number): number {
  return clampIndex(Math.floor(sizeZ / 2), sizeZ);
}

/** Server defaults for one analysed plane (Settings.max_plane_side, max_plane_bytes as float32). */
export const DEFAULT_MAX_PLANE_SIDE = 4096;
export const DEFAULT_MAX_PLANE_BYTES = 64 * 1024 * 1024;

export function levelFits(level: LevelInfo, maxSide = DEFAULT_MAX_PLANE_SIDE, maxBytes = DEFAULT_MAX_PLANE_BYTES): boolean {
  return level.size_x <= maxSide && level.size_y <= maxSide && level.size_x * level.size_y * 4 <= maxBytes;
}

/**
 * Default analysis level: the finest level whose longest side is <= 2048 px,
 * so CPU segmentation stays interactive; the coarsest level if none is.
 */
export function defaultAnalysisLevel(levels: readonly LevelInfo[]): number {
  const sorted = [...levels].sort((a, b) => a.level - b.level);
  const pick = sorted.find((l) => Math.max(l.size_x, l.size_y) <= 2048) ?? sorted[sorted.length - 1];
  return pick?.level ?? 0;
}

/** Level used for display histograms: finest level with longest side <= 2048 px, else the coarsest. */
export function histogramLevel(levels: readonly LevelInfo[]): number {
  return defaultAnalysisLevel(levels);
}

export function defaultPlane(meta: ImageMetadata): PlaneState {
  return { t: 0, c: 0, z: middleZ(meta.size_z), level: defaultAnalysisLevel(meta.levels) };
}

/** Clamps a persisted plane to an image's dimensions; levels that do not exist fall back to the default. */
export function sanitizePlane(plane: PlaneState | null | undefined, meta: ImageMetadata): PlaneState {
  if (!plane) return defaultPlane(meta);
  const levelExists = meta.levels.some((l) => l.level === plane.level);
  return {
    t: clampIndex(plane.t, meta.size_t),
    c: clampIndex(plane.c, meta.size_c),
    z: clampIndex(plane.z, meta.size_z),
    level: levelExists ? plane.level : defaultAnalysisLevel(meta.levels),
  };
}

/**
 * True when a run's labels belong to the displayed plane: the same T, and the
 * same Z unless the run analysed a maximum projection (valid for every Z).
 */
export function runMatchesPlane(input: Pick<InputRecord, 'plane' | 'z_resolved'>, plane: PlaneState): boolean {
  if (input.plane.t !== plane.t) return false;
  return input.z_resolved === 'max' || input.z_resolved === plane.z;
}

/** The plane that shows a run's labels: its T, C, analysis level and resolved Z (the current Z for a projection). */
export function planeForRun(input: Pick<InputRecord, 'plane' | 'z_resolved'>, current: PlaneState | null, meta: ImageMetadata): PlaneState {
  const base = sanitizePlane(current, meta);
  const z = input.z_resolved === 'max' ? base.z : input.z_resolved;
  return sanitizePlane({ t: input.plane.t, c: input.plane.c, z, level: input.plane.level }, meta);
}

import { describe, expect, it } from 'vitest';
import type { ImageMetadata, LevelInfo } from '../api/types';
import { clampIndex, defaultAnalysisLevel, defaultPlane, levelFits, middleZ, planeForRun, runMatchesPlane, sanitizePlane, stepIndex } from './plane';

function level(levelIndex: number, size: number): LevelInfo {
  return { level: levelIndex, size_x: size, size_y: size, scale: 2 ** levelIndex } as unknown as LevelInfo;
}

const LEVELS = [level(0, 16384), level(1, 8192), level(2, 4096), level(3, 2048), level(4, 1024)];

function meta(partial: Partial<ImageMetadata>): ImageMetadata {
  return { size_t: 1, size_c: 2, size_z: 169, levels: LEVELS, ...partial } as ImageMetadata;
}

describe('plane indices', () => {
  it('clamps into range and rounds', () => {
    expect(clampIndex(-3, 10)).toBe(0);
    expect(clampIndex(12, 10)).toBe(9);
    expect(clampIndex(4.6, 10)).toBe(5);
    expect(clampIndex(Number.NaN, 10)).toBe(0);
    expect(clampIndex(3, 0)).toBe(0);
  });

  it('steps by keyboard: arrows 1, PageUp/PageDown 10, Home/End to the ends', () => {
    expect(stepIndex(84, 169, 'ArrowRight')).toBe(85);
    expect(stepIndex(84, 169, 'ArrowDown')).toBe(83);
    expect(stepIndex(84, 169, 'PageUp')).toBe(94);
    expect(stepIndex(5, 169, 'PageDown')).toBe(0);
    expect(stepIndex(165, 169, 'PageUp')).toBe(168);
    expect(stepIndex(84, 169, 'Home')).toBe(0);
    expect(stepIndex(84, 169, 'End')).toBe(168);
    expect(stepIndex(84, 169, 'Enter')).toBeNull();
  });

  it('starts at the middle Z plane', () => {
    expect(middleZ(169)).toBe(84);
    expect(middleZ(1)).toBe(0);
    expect(middleZ(2)).toBe(1);
  });
});

describe('levels', () => {
  it('checks the default plane limits', () => {
    expect(levelFits(level(2, 4096))).toBe(true);
    expect(levelFits(level(1, 8192))).toBe(false);
  });

  it('picks the finest level with the longest side at most 2048 px', () => {
    expect(defaultAnalysisLevel(LEVELS)).toBe(3);
    expect(defaultAnalysisLevel([level(0, 900)])).toBe(0);
    expect(defaultAnalysisLevel([level(1, 5000), level(0, 10000)])).toBe(1);
    expect(defaultAnalysisLevel([])).toBe(0);
  });

  it('builds and sanitises planes against metadata', () => {
    const m = meta({});
    expect(defaultPlane(m)).toEqual({ t: 0, c: 0, z: 84, level: 3 });
    expect(sanitizePlane(null, m)).toEqual({ t: 0, c: 0, z: 84, level: 3 });
    expect(sanitizePlane({ t: 4, c: 7, z: 500, level: 9 }, m)).toEqual({ t: 0, c: 1, z: 168, level: 3 });
    expect(sanitizePlane({ t: 0, c: 1, z: 10, level: 4 }, m)).toEqual({ t: 0, c: 1, z: 10, level: 4 });
  });
});

describe('run planes', () => {
  const input = { plane: { t: 0, c: 1, z: null, level: 1 }, z_resolved: 84 as number | 'max' };

  it('matches labels to the displayed T and Z', () => {
    expect(runMatchesPlane(input, { t: 0, c: 0, z: 84, level: 0 })).toBe(true);
    expect(runMatchesPlane(input, { t: 0, c: 1, z: 85, level: 1 })).toBe(false);
    expect(runMatchesPlane({ ...input, plane: { ...input.plane, t: 1 } }, { t: 0, c: 1, z: 84, level: 1 })).toBe(false);
  });

  it('accepts every Z for a maximum projection', () => {
    expect(runMatchesPlane({ ...input, z_resolved: 'max' }, { t: 0, c: 0, z: 3, level: 0 })).toBe(true);
  });

  it('moves to the plane of a run', () => {
    const m = meta({ size_c: 2 });
    expect(planeForRun(input, { t: 0, c: 0, z: 10, level: 0 }, m)).toEqual({ t: 0, c: 1, z: 84, level: 1 });
    expect(planeForRun({ ...input, z_resolved: 'max' }, { t: 0, c: 0, z: 10, level: 0 }, m)).toEqual({ t: 0, c: 1, z: 10, level: 1 });
  });
});

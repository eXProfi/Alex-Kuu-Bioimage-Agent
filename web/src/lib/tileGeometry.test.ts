import { describe, expect, it } from 'vitest';
import {
  TILE_SIZE,
  encodeChannels,
  formatParamNumber,
  nextPowerOfTwo,
  scaleForLevel,
  scaleToFit,
  tileCount,
  tileLevels,
  tileRect,
  tilesCoveringRect,
} from './tileGeometry';

describe('tile levels', () => {
  it('maps the finest OpenSeadragon level to scale 1 and stops when one tile covers the image', () => {
    const { maxLevel, minLevel } = tileLevels(1000, 600);
    expect(maxLevel).toBe(10);
    expect(scaleForLevel(maxLevel, maxLevel)).toBe(1);
    // At the coarsest level one 256 px tile covers the 1000 px side.
    const coarsest = scaleForLevel(minLevel, maxLevel);
    expect(TILE_SIZE * coarsest).toBeGreaterThanOrEqual(1000);
    expect(TILE_SIZE * (coarsest / 2)).toBeLessThan(1000);
    expect(tileCount(1000, 600, coarsest)).toEqual({ nx: 1, ny: 1 });
  });

  it('handles exact powers of two and tiny images', () => {
    expect(tileLevels(1024, 1024)).toEqual({ maxLevel: 10, minLevel: 8 });
    expect(tileLevels(1, 1)).toEqual({ maxLevel: 0, minLevel: 0 });
    expect(tileLevels(256, 100)).toEqual({ maxLevel: 8, minLevel: 8 });
  });

  it('rejects invalid dimensions and levels', () => {
    expect(() => tileLevels(0, 10)).toThrow(RangeError);
    expect(() => tileLevels(10.5, 10)).toThrow(RangeError);
    expect(() => scaleForLevel(11, 10)).toThrow(RangeError);
    expect(() => tileCount(10, 10, 3)).toThrow(RangeError);
  });

  it('rounds up to powers of two', () => {
    expect(nextPowerOfTwo(0.3)).toBe(1);
    expect(nextPowerOfTwo(1)).toBe(1);
    expect(nextPowerOfTwo(3.9)).toBe(4);
    expect(nextPowerOfTwo(4)).toBe(4);
    expect(scaleToFit(2048, 256)).toBe(8);
    expect(scaleToFit(100, 256)).toBe(1);
  });
});

describe('tile rectangles', () => {
  it('clips edge tiles and reports the PNG size the server returns', () => {
    // 1000 x 600 at scale 2: span 512 level-0 px, tiles 2 x 2.
    expect(tileCount(1000, 600, 2)).toEqual({ nx: 2, ny: 2 });
    expect(tileRect(1000, 600, 2, 0, 0)).toEqual({ x0: 0, y0: 0, x1: 512, y1: 512, outWidth: 256, outHeight: 256 });
    expect(tileRect(1000, 600, 2, 1, 1)).toEqual({ x0: 512, y0: 512, x1: 1000, y1: 600, outWidth: 244, outHeight: 44 });
  });

  it('rounds partial output pixels up', () => {
    // 1001 px wide at scale 4: last tile covers 1001 - 0 = 1001 px -> ceil(1001 / 4) = 251.
    expect(tileRect(1001, 10, 4, 0, 0)).toMatchObject({ x1: 1001, outWidth: 251, outHeight: 3 });
  });

  it('rejects tiles outside the grid', () => {
    expect(() => tileRect(1000, 600, 2, 2, 0)).toThrow(RangeError);
    expect(() => tileRect(1000, 600, 2, -1, 0)).toThrow(RangeError);
  });

  it('lists the tiles intersecting a rectangle, clipped to the image', () => {
    expect(tilesCoveringRect(1000, 600, 1, { x0: 250, y0: 10, x1: 260, y1: 20 })).toEqual([
      { tx: 0, ty: 0 },
      { tx: 1, ty: 0 },
    ]);
    expect(tilesCoveringRect(1000, 600, 1, { x0: 990, y0: 590, x1: 5000, y1: 5000 })).toEqual([{ tx: 3, ty: 2 }]);
    expect(tilesCoveringRect(1000, 600, 1, { x0: 1200, y0: 0, x1: 1300, y1: 10 })).toEqual([]);
    // Edges exactly on a tile boundary do not pull in the next tile.
    expect(tilesCoveringRect(1000, 600, 1, { x0: 0, y0: 0, x1: 256, y1: 256 })).toEqual([{ tx: 0, ty: 0 }]);
  });
});

describe('render parameters', () => {
  it('formats numbers compactly', () => {
    expect(formatParamNumber(0)).toBe('0');
    expect(formatParamNumber(172)).toBe('172');
    expect(formatParamNumber(3820.123456789)).toBe('3820.12');
    expect(formatParamNumber(0.000123456789)).toBe('0.000123457');
    expect(() => formatParamNumber(Number.NaN)).toThrow(RangeError);
  });

  it('encodes channels as index:RRGGBB:low:high joined by semicolons', () => {
    expect(
      encodeChannels([
        { index: 0, color: '#22c55e', low: 172, high: 3820 },
        { index: 2, color: 'ff3ea5', low: 0.5, high: 1 },
      ]),
    ).toBe('0:22C55E:172:3820;2:FF3EA5:0.5:1');
  });

  it('rejects invalid colours and empty ranges', () => {
    expect(() => encodeChannels([{ index: 0, color: '#12345', low: 0, high: 1 }])).toThrow(RangeError);
    expect(() => encodeChannels([{ index: 0, color: '#123456', low: 5, high: 5 }])).toThrow(RangeError);
  });
});

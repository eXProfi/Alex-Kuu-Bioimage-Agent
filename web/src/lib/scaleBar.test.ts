import { describe, expect, it } from 'vitest';
import { computeScaleBar, niceLength, scaleUnitKey } from './scaleBar';

describe('niceLength', () => {
  it('picks the largest 1, 2 or 5 x 10^n not above the limit', () => {
    expect(niceLength(19.5)).toBe(10);
    expect(niceLength(25)).toBe(20);
    expect(niceLength(7)).toBe(5);
    expect(niceLength(1)).toBe(1);
    expect(niceLength(0.3)).toBe(0.2);
    expect(niceLength(5000)).toBe(5000);
  });

  it('rejects non-positive limits', () => {
    expect(() => niceLength(0)).toThrow(RangeError);
    expect(() => niceLength(Number.POSITIVE_INFINITY)).toThrow(RangeError);
  });
});

describe('computeScaleBar', () => {
  it('uses micrometres when the pixel size is known', () => {
    const bar = computeScaleBar(0.1625, 1, 120);
    expect(bar).not.toBeNull();
    expect(bar?.unit).toBe('µm');
    expect(bar?.value).toBe(10);
    expect(bar?.lengthPx).toBeCloseTo(61.538, 2);
  });

  it('follows the zoom', () => {
    expect(computeScaleBar(0.1625, 0.1, 120)).toMatchObject({ unit: 'µm', value: 100 });
  });

  it('switches to nanometres and millimetres at the ends of the range', () => {
    expect(computeScaleBar(0.01, 10, 120)).toMatchObject({ unit: 'nm', value: 100 });
    expect(computeScaleBar(0.01, 10, 120)?.lengthPx).toBeCloseTo(100, 6);
    expect(computeScaleBar(10, 0.01, 120)).toMatchObject({ unit: 'mm', value: 100 });
  });

  it('falls back to image pixels without a pixel size', () => {
    expect(computeScaleBar(null, 2, 120)).toEqual({ lengthPx: 100, value: 50, unit: 'px' });
    expect(computeScaleBar(undefined, 200, 120)).toEqual({ lengthPx: 200, value: 1, unit: 'px' });
  });

  it('never exceeds the maximum length', () => {
    for (const zoom of [0.013, 0.07, 0.5, 1.3, 4, 17]) {
      const bar = computeScaleBar(0.65, zoom, 120);
      expect(bar?.lengthPx).toBeLessThanOrEqual(120 + 1e-9);
    }
  });

  it('returns null for an invalid zoom', () => {
    expect(computeScaleBar(0.1, 0)).toBeNull();
    expect(computeScaleBar(0.1, Number.NaN)).toBeNull();
  });

  it('maps units to catalog keys', () => {
    expect(scaleUnitKey('µm')).toBe('um');
    expect(scaleUnitKey('nm')).toBe('nm');
    expect(scaleUnitKey('px')).toBe('px');
  });
});

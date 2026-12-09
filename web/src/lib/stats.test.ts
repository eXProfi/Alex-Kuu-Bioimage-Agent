import { describe, expect, it } from 'vitest';
import { binIndex, binValues, finiteValues, mean, median, suggestedBinCount } from './stats';

describe('summary statistics', () => {
  it('drops non-finite values', () => {
    expect(finiteValues([1, null, undefined, Number.NaN, Number.POSITIVE_INFINITY, 2])).toEqual([1, 2]);
  });

  it('computes median and mean', () => {
    expect(median([])).toBeNull();
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 3, 2])).toBe(2.5);
    expect(mean([])).toBeNull();
    expect(mean([1, 2, 3, 6])).toBe(3);
  });
});

describe('histogram bins', () => {
  it('bins equal widths with the last bin closed', () => {
    const { edges, counts } = binValues([0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 5);
    expect(edges).toEqual([0, 2, 4, 6, 8, 10]);
    expect(counts).toEqual([2, 2, 2, 2, 3]);
    expect(counts.reduce((a, b) => a + b, 0)).toBe(11);
  });

  it('handles constant and empty input', () => {
    expect(binValues([7, 7, 7], 10)).toEqual({ edges: [6.5, 7.5], counts: [3] });
    expect(binValues([], 10)).toEqual({ edges: [], counts: [] });
    expect(binValues([1, 2], 0)).toEqual({ edges: [], counts: [] });
  });

  it('finds the bin of a value', () => {
    const edges = [0, 2, 4, 6];
    expect(binIndex(edges, 0)).toBe(0);
    expect(binIndex(edges, 3.9)).toBe(1);
    expect(binIndex(edges, 6)).toBe(2);
    expect(binIndex(edges, 6.1)).toBe(-1);
    expect(binIndex(edges, Number.NaN)).toBe(-1);
    expect(binIndex([1], 1)).toBe(-1);
  });

  it('suggests a readable bin count', () => {
    expect(suggestedBinCount(0)).toBe(1);
    expect(suggestedBinCount(10)).toBe(10);
    expect(suggestedBinCount(412)).toBe(20);
    expect(suggestedBinCount(1e9)).toBe(40);
  });
});

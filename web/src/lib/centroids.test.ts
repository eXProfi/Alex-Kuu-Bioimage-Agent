import { describe, expect, it } from 'vitest';
import { centroidPath, centroidPoints } from './centroids';

describe('centroidPoints', () => {
  it('maps analysis-pixel centres to level-0 coordinates', () => {
    const page = {
      columns: ['label', 'centroid_x_px', 'centroid_y_px'],
      rows: [
        [1, 0, 0],
        [2, 10.25, 3],
      ],
    };
    expect(centroidPoints(page, 1)).toEqual([
      { label: 1, x: 0.5, y: 0.5 },
      { label: 2, x: 10.75, y: 3.5 },
    ]);
    // Analysis level 1 of a pyramid with downsample 2: pixel 0 spans level-0 [0, 2).
    expect(centroidPoints(page, 2)).toEqual([
      { label: 1, x: 1, y: 1 },
      { label: 2, x: 21.5, y: 7 },
    ]);
  });

  it('follows the column order the server returns', () => {
    const page = { columns: ['centroid_y_px', 'label', 'centroid_x_px'], rows: [[4, 7, 2]] };
    expect(centroidPoints(page, 1)).toEqual([{ label: 7, x: 2.5, y: 4.5 }]);
  });

  it('skips rows without finite coordinates and pages without the columns', () => {
    const page = {
      columns: ['label', 'centroid_x_px', 'centroid_y_px'],
      rows: [
        [1, null, 2],
        [2, 3, Number.NaN],
        [3, 1, 1],
      ],
    };
    expect(centroidPoints(page, 1)).toEqual([{ label: 3, x: 1.5, y: 1.5 }]);
    expect(centroidPoints({ columns: ['label', 'area_px'], rows: [[1, 5]] }, 1)).toEqual([]);
    expect(centroidPoints(undefined, 1)).toEqual([]);
  });

  it('treats an invalid downsample as 1', () => {
    const page = { columns: ['label', 'centroid_x_px', 'centroid_y_px'], rows: [[1, 1, 1]] };
    expect(centroidPoints(page, 0)).toEqual([{ label: 1, x: 1.5, y: 1.5 }]);
  });
});

describe('centroidPath', () => {
  const points = [
    { label: 1, x: 1.5, y: 2.5 },
    { label: 2, x: 10.123, y: 4 },
  ];

  it('emits one zero-length subpath per point', () => {
    expect(centroidPath(points)).toBe('M1.5 2.5h0M10.12 4h0');
    expect(centroidPath([])).toBe('');
  });

  it('filters by label', () => {
    expect(centroidPath(points, (l) => l === 2)).toBe('M10.12 4h0');
  });
});

import { describe, expect, it } from 'vitest';
import type { Experiment } from '../api/types';
import {
  cropBackground,
  formatP,
  moveWell,
  representativeObject,
  wellList,
  galleryConditions,
  heatColor,
  plateWells,
  popUndo,
  pushUndo,
  replicateCount,
  valueRange,
  wellRanges,
  wellRect,
} from './experiment';

describe('plate geometry', () => {
  it('lists wells row by row with two-digit columns', () => {
    const wells = plateWells(96);
    expect(wells).toHaveLength(96);
    expect(wells.slice(0, 2)).toEqual(['A01', 'A02']);
    expect(wells.at(-1)).toBe('H12');
    expect(plateWells(384).at(-1)).toBe('P24');
  });

  it('spans a drag rectangle in either direction', () => {
    expect(wellRect('B03', 'A02')).toEqual(['A02', 'A03', 'B02', 'B03']);
  });

  it('writes rectangles as ranges and other sets as lists', () => {
    const block = ['A01', 'B01', 'C01', 'A02', 'B02', 'C02', 'A03', 'B03', 'C03'];
    expect(wellRanges(block)).toBe('A1–C3');
    expect(wellRanges(['B05'])).toBe('B5');
    expect(wellRanges(['A01', 'C04', 'H12'])).toBe('A1, C4, H12');
    expect(wellRanges(['A01', 'B02', 'C03', 'D04', 'E05'])).toBe('A1, B2, C3, D4, …');
    expect(wellRanges([])).toBe('—');
  });

  it('counts replicate levels', () => {
    expect(replicateCount([{ well: 'A01', condition: 'x', replicate: 1 }, { well: 'A02', condition: 'x', replicate: 2 }, { well: 'A03', condition: 'x', replicate: 2 }])).toBe(2);
  });
});

describe('undo stack', () => {
  it('restores the revisions this session replaced, newest first', () => {
    let stack = { experimentId: null as string | null, revisions: [] as number[] };
    stack = pushUndo(stack, 'exp', 1);
    stack = pushUndo(stack, 'exp', 2);
    const first = popUndo(stack, 'exp');
    expect(first.revision).toBe(2);
    const second = popUndo(first.stack, 'exp');
    expect(second.revision).toBe(1);
    expect(popUndo(second.stack, 'exp').revision).toBeNull();
  });

  it('starts over for another experiment', () => {
    const stack = pushUndo(pushUndo({ experimentId: null, revisions: [] }, 'a', 3), 'b', 7);
    expect(stack).toEqual({ experimentId: 'b', revisions: [7] });
    expect(popUndo(stack, 'a').revision).toBeNull();
  });
});

describe('formatting', () => {
  it('formats p-values', () => {
    expect(formatP(0.138, 'en')).toBe('0.138');
    expect(formatP(3.2e-6, 'en')).toBe('3.2 × 10⁻⁶');
    expect(formatP(1.1e-8, 'ru')).toBe('1,1 × 10⁻⁸');
  });

  it('maps the heat ramp ends and middle', () => {
    expect(heatColor(0)).toBe('rgb(34, 211, 238)');
    expect(heatColor(0.5)).toBe('rgb(139, 92, 246)');
    expect(heatColor(2)).toBe('rgb(255, 62, 165)');
  });

  it('widens a flat range', () => {
    expect(valueRange([null, 2, 2])).toEqual([2, 3]);
    expect(valueRange([null])).toBeNull();
  });
});

describe('gallery', () => {
  it('shows the reference and the top dose of each compound', () => {
    const doc = {
      reference_condition: 'dmso',
      conditions: [
        { id: 'dmso', name: 'DMSO', color: '#000000' },
        { id: 'a1', name: 'A 1', compound: 'A', concentration: 1, color: '#000000' },
        { id: 'a10', name: 'A 10', compound: 'A', concentration: 10, color: '#000000' },
        { id: 'b5', name: 'B 5', compound: 'B', concentration: 5, color: '#000000' },
        { id: 'empty', name: 'Unused', color: '#000000' },
      ],
      wells: ['dmso', 'a1', 'a10', 'b5'].map((condition, i) => ({ well: `A0${i + 1}`, condition, replicate: 1 })),
    } as unknown as Experiment;
    expect(galleryConditions(doc).map((c) => c.id)).toEqual(['dmso', 'a10', 'b5', 'a1']);
  });
});

describe('review regressions', () => {
  it('moves keyboard focus inside the plate and clamps at the edges', () => {
    expect(moveWell('A01', 'ArrowRight', false, 96)).toBe('A02');
    expect(moveWell('A01', 'ArrowUp', false, 96)).toBe('A01');
    expect(moveWell('H12', 'ArrowDown', false, 96)).toBe('H12');
    expect(moveWell('C05', 'Home', false, 96)).toBe('C01');
    expect(moveWell('C05', 'End', true, 384)).toBe('P24');
    expect(moveWell('C05', 'Enter', false, 96)).toBeNull();
  });

  it('writes QC wells zero-padded like the API', () => {
    expect(wellList(['A01', 'B07'])).toBe('A01, B07');
  });

  it('never shows an underflowed p as 0 × 10⁰', () => {
    expect(formatP(0, 'en')).not.toContain('10⁰');
    expect(formatP(0, 'en')).toContain('<');
  });

  it('picks the median-area inner nucleus and crops around it', () => {
    const columns = ['label', 'area_px', 'centroid_x_px', 'centroid_y_px', 'touches_border'];
    const rows = [
      [1, 10, 5, 5, 1],
      [2, 100, 50, 60, 0],
      [3, 50, 20, 30, 0],
      [4, 400, 90, 90, 0],
    ];
    expect(representativeObject(columns, rows)).toMatchObject({ x: 50, y: 60 });
    expect(cropBackground(50, 60, 40, 200, 100)).toEqual({ size: '500% 250%', position: '18.75% 66.66666666666667%' });
    expect(cropBackground(0, 0, 40, 200, 100).position).toBe('0% 0%');
  });
});

import { describe, expect, it } from 'vitest';
import { HISTORY_LIMIT, insidePolygon, LabelDraft, rasterLine } from './labelDraft';
import { DIFF_COLORS, diffIndex, paintDifference, paintLabels } from './labelRender';
import { Palette } from './labelColors';

/** A plane from rows of digits ('.' = background). */
function plane(rows: string[]): LabelDraft {
  const height = rows.length;
  const width = rows[0]!.length;
  const data = new Uint32Array(width * height);
  rows.forEach((row, y) => [...row].forEach((ch, x) => (data[y * width + x] = ch === '.' ? 0 : Number(ch))));
  return new LabelDraft({ width, height, data });
}

function rows(draft: LabelDraft): string[] {
  const out: string[] = [];
  for (let y = 0; y < draft.height; y += 1) {
    let row = '';
    for (let x = 0; x < draft.width; x += 1) {
      const v = draft.data[y * draft.width + x]!;
      row += v === 0 ? '.' : v.toString(36);
    }
    out.push(row);
  }
  return out;
}

const CLUSTER = ['........', '.11.22..', '.11.22..', '........', '.33.....', '.33.....', '........'];

describe('label draft history', () => {
  it('merges three labels into the smallest, undoes and redoes exactly', () => {
    const draft = plane(CLUSTER);
    const original = rows(draft);
    expect(draft.objectCount()).toBe(3);
    const result = draft.merge([3, 2, 1]);
    expect(result.ok).toBe(true);
    expect(draft.objectCount()).toBe(1);
    expect(rows(draft)).toEqual(['........', '.11.11..', '.11.11..', '........', '.11.....', '.11.....', '........']);
    expect(draft.counts()).toEqual({ merge: 1, split: 0, paint: 0, erase: 0 });
    expect(draft.dirty).toBe(true);

    expect(draft.undo()?.kind).toBe('merge');
    expect(rows(draft)).toEqual(original);
    expect(draft.dirty).toBe(false);
    expect(draft.counts().merge).toBe(0);
    expect(draft.canRedo).toBe(true);

    expect(draft.redo()?.kind).toBe('merge');
    expect(draft.objectCount()).toBe(1);
    expect(draft.counts().merge).toBe(1);
    expect(draft.canRedo).toBe(false);
  });

  it('refuses a merge of fewer than two present labels', () => {
    const draft = plane(CLUSTER);
    expect(draft.merge([1])).toEqual({ ok: false, reason: 'no-labels' });
    expect(draft.merge([1, 9])).toEqual({ ok: false, reason: 'no-labels' });
    expect(draft.entries).toHaveLength(0);
  });

  it('drops redo entries after a new operation and keeps at most 50 entries', () => {
    const draft = plane(CLUSTER);
    draft.merge([1, 2]);
    draft.undo();
    draft.deleteLabels([3]);
    expect(draft.entries.map((e) => e.kind)).toEqual(['delete']);
    expect(draft.canRedo).toBe(false);

    for (let i = 0; i < HISTORY_LIMIT + 5; i += 1) draft.ignore([1]);
    expect(draft.entries).toHaveLength(HISTORY_LIMIT);
    expect(draft.cursor).toBe(HISTORY_LIMIT);
    // The delete fell out of the history but stays applied and counted.
    expect(draft.counts()).toEqual({ merge: 0, split: 0, paint: 0, erase: 1 });
    expect(draft.dirty).toBe(true);
    for (let i = 0; i < HISTORY_LIMIT; i += 1) draft.undo();
    expect(draft.canUndo).toBe(false);
    expect(draft.labelAt(1, 4)).toBe(0);
  });

  it('records ignore without pixels or counts', () => {
    const draft = plane(CLUSTER);
    const result = draft.ignore([2]);
    expect(result.ok && result.entry.patch).toBeNull();
    expect(draft.dirty).toBe(false);
    expect(draft.counts()).toEqual({ merge: 0, split: 0, paint: 0, erase: 0 });
  });
});

describe('label draft tools', () => {
  it('splits an object along a cut into the largest part and a new label', () => {
    const draft = plane(['..........', '.11111111.', '.11111111.', '.11111111.', '..........']);
    const result = draft.split(1, [
      { x: 5.5, y: 0 },
      { x: 5.5, y: 4.9 },
    ]);
    expect(result.ok).toBe(true);
    expect(draft.objectCount()).toBe(2);
    expect(draft.counts().split).toBe(1);
    if (result.ok) expect(result.entry.labels).toEqual([1, 2]);
    // Every former pixel of 1 is 1 or 2; the cut column joined a side.
    const values = new Set([...draft.data].filter((v) => v));
    expect([...values].sort()).toEqual([1, 2]);
    expect(rows(draft)[1]!.slice(1, 9)).toMatch(/^1+2+$|^2+1+$/);
    draft.undo();
    expect(draft.objectCount()).toBe(1);
  });

  it('refuses a cut that does not cross the object', () => {
    const draft = plane(['..........', '.11111111.', '.11111111.', '.11111111.', '..........']);
    expect(draft.split(1, [{ x: 5.5, y: 0 }, { x: 5.5, y: 2.2 }])).toEqual({ ok: false, reason: 'cut-incomplete' });
    expect(draft.entries).toHaveLength(0);
    expect(rows(draft)[2]).toBe('.11111111.');
  });

  it('paints and erases strokes as one entry each, with the brush diameter', () => {
    const draft = plane(['.........', '.........', '.........', '.........', '.........']);
    draft.beginStroke('paint', 5, { x: 1.5, y: 2.5 }, 1);
    draft.strokeTo({ x: 7.5, y: 2.5 });
    const painted = draft.endStroke();
    expect(painted.ok).toBe(true);
    expect(rows(draft)[2]).toBe('.5555555.');
    expect(rows(draft)[1]).toBe('.........');

    draft.beginStroke('erase', 0, { x: 4.5, y: 2.5 }, 3);
    draft.endStroke();
    expect(rows(draft)[2]).toBe('.55...55.');
    expect(draft.counts()).toEqual({ merge: 0, split: 0, paint: 1, erase: 1 });
    expect(draft.nextLabel()).toBe(6);
    draft.undo();
    expect(rows(draft)[2]).toBe('.5555555.');
  });

  it('cancels a stroke without a history entry', () => {
    const draft = plane(['....', '....']);
    draft.beginStroke('paint', 1, { x: 1.5, y: 0.5 }, 1);
    expect(draft.canUndo).toBe(false);
    draft.cancelStroke();
    expect(rows(draft)).toEqual(['....', '....']);
    expect(draft.entries).toHaveLength(0);
  });

  it('fills holes and objects but not the open background', () => {
    const draft = plane(['.......', '.11111.', '.1...1.', '.11111.', '.......']);
    expect(draft.fill({ x: 0.5, y: 0.5 }, 2)).toEqual({ ok: false, reason: 'fill-open-region' });
    expect(draft.fill({ x: 3.5, y: 2.5 }, 1).ok).toBe(true);
    expect(rows(draft)[2]).toBe('.11111.');
    expect(draft.fill({ x: 1.5, y: 1.5 }, 4).ok).toBe(true);
    expect(draft.objectCount()).toBe(1);
    expect(draft.labelAt(3, 2)).toBe(4);
    expect(draft.counts().paint).toBe(2);
  });

  it('fills a polygon by pixel centres', () => {
    const draft = plane(['......', '......', '......', '......', '......']);
    const result = draft.polygon(
      [
        { x: 1, y: 1 },
        { x: 4, y: 1 },
        { x: 4, y: 4 },
        { x: 1, y: 4 },
      ],
      7,
    );
    expect(result.ok).toBe(true);
    expect(rows(draft)).toEqual(['......', '.777..', '.777..', '.777..', '......']);
    expect(draft.polygon([{ x: 0, y: 0 }, { x: 1, y: 1 }], 7)).toEqual({ ok: false, reason: 'polygon-too-small' });
  });

  it('paints the pixel under the pointer with a 1 px brush wherever the pointer is inside it', () => {
    for (const offset of [0.1, 0.5, 0.9]) {
      const draft = plane(['....', '....', '....']);
      draft.beginStroke('paint', 4, { x: 2 + offset, y: 1 + (1 - offset) }, 1);
      expect(draft.endStroke().ok).toBe(true);
      expect(rows(draft)).toEqual(['....', '..4.', '....']);
    }
  });

  it('drops the pixels of a stroke left open when the next stroke begins', () => {
    const draft = plane(['......', '......']);
    draft.beginStroke('paint', 1, { x: 0.5, y: 0.5 }, 1); // its pointer-up never arrived
    draft.beginStroke('paint', 2, { x: 4.5, y: 0.5 }, 1);
    expect(draft.endStroke().ok).toBe(true);
    expect(rows(draft)).toEqual(['....2.', '......']);
    expect(draft.canUndo).toBe(true);
    draft.undo();
    expect(rows(draft)).toEqual(['......', '......']);
  });

  it('keeps label boxes covering every label through edits, undo and redo', () => {
    const draft = plane(['1...2', '1...2', '.....', '33...']);
    expect(draft.boxOf(1)).toEqual({ x0: 0, y0: 0, x1: 1, y1: 2 });
    expect(draft.boxOf(2)).toEqual({ x0: 4, y0: 0, x1: 5, y1: 2 });
    expect(draft.boxOf(3)).toEqual({ x0: 0, y0: 3, x1: 2, y1: 4 });
    expect(draft.merge([1, 2]).ok).toBe(true);
    expect(draft.boxOf(1)).toEqual({ x0: 0, y0: 0, x1: 5, y1: 2 });
    draft.beginStroke('paint', 3, { x: 4.5, y: 3.5 }, 1);
    draft.endStroke();
    expect(draft.boxOf(3)).toEqual({ x0: 0, y0: 3, x1: 5, y1: 4 });
    draft.undo();
    draft.undo();
    expect(rows(draft)).toEqual(['1...2', '1...2', '.....', '33...']);
    // Boxes only grow, so after undo they still cover the labels; operations stay exact.
    expect(draft.boundsOf([2])).toEqual({ x0: 4, y0: 0, x1: 5, y1: 2 });
    expect(draft.deleteLabels([2]).ok).toBe(true);
    expect(rows(draft)).toEqual(['1....', '1....', '.....', '33...']);
    expect(draft.merge([2, 3])).toEqual({ ok: false, reason: 'no-labels' });
  });

  it('deletes labels as an erase operation', () => {
    const draft = plane(CLUSTER);
    expect(draft.deleteLabels([2, 3]).ok).toBe(true);
    expect(draft.objectCount()).toBe(1);
    expect(draft.counts().erase).toBe(1);
    expect(draft.boundsOf([1])).toEqual({ x0: 1, y0: 1, x1: 3, y1: 3 });
  });
});

describe('geometry helpers', () => {
  it('rasterises lines without gaps', () => {
    expect(rasterLine({ x: 0, y: 0 }, { x: 3, y: 1 })).toHaveLength(4);
    expect(rasterLine({ x: 2.7, y: 2.2 }, { x: 2.1, y: 2.9 })).toEqual([{ x: 2, y: 2 }]);
  });

  it('tests points against a polygon', () => {
    const square = [
      { x: 0, y: 0 },
      { x: 2, y: 0 },
      { x: 2, y: 2 },
      { x: 0, y: 2 },
    ];
    expect(insidePolygon(1, 1, square)).toBe(true);
    expect(insidePolygon(3, 1, square)).toBe(false);
  });
});

describe('label rendering', () => {
  it('fills interiors and draws boundaries opaque, highlighted labels in white', () => {
    const draft = plane(['....', '.11.', '.11.', '....']);
    const out = new Uint8ClampedArray(4 * 16);
    paintLabels(out, draft.data, 4, 4, { x0: 0, y0: 0, x1: 4, y1: 4 }, { fillAlpha: 100, contours: true, highlight: new Set([1]) }, new Palette());
    const pixel = (x: number, y: number) => [...out.subarray(4 * (y * 4 + x), 4 * (y * 4 + x) + 4)];
    expect(pixel(0, 0)[3]).toBe(0);
    expect(pixel(1, 1)).toEqual([255, 255, 255, 255]);
  });

  it('colours Difference categories from a compare/objects report', () => {
    const a = plane(['1...2', '1...2', '.....']).data;
    const b = plane(['3...2', '3...2', '..5..']).data;
    const index = diffIndex({ run_a: 'a', run_b: 'b', iou_threshold: 0.5, matched: [[2, 2]], split: [], merged: [], added: [3, 5], removed: [1] });
    const out = new Uint8ClampedArray(4 * 15);
    paintDifference(out, a, b, 5, 3, { x0: 0, y0: 0, x1: 5, y1: 3 }, index, 120);
    expect([...out.subarray(0, 3)]).toEqual(DIFF_COLORS.added);
    expect([...out.subarray(4 * 12, 4 * 12 + 3)]).toEqual(DIFF_COLORS.added);
    expect(out[4 * 4 + 3]).toBe(200); // matched object 2 is outlined in grey
    const onlyRemoved = paintOnly(a, plane(['.....', '.....', '.....']).data, index);
    expect([...onlyRemoved.subarray(0, 3)]).toEqual(DIFF_COLORS.removed);
  });
});

function paintOnly(a: Uint32Array, b: Uint32Array, index: ReturnType<typeof diffIndex>): Uint8ClampedArray {
  const out = new Uint8ClampedArray(4 * 15);
  paintDifference(out, a, b, 5, 3, { x0: 0, y0: 0, x1: 5, y1: 3 }, index, 120);
  return out;
}

import { describe, expect, it } from 'vitest';
import type { Lineage, RunHistoryItem, RunSummary } from '../api/types';
import { diffValue, driftSeries, filterHistory, historyCounts, jsonLines, keyParams, layoutLineage } from './provenance';

function item(run_id: string, status: RunHistoryItem['status'], patch: Partial<RunHistoryItem> = {}): RunHistoryItem {
  return {
    run_id,
    status,
    created_at: `2026-12-10T0${run_id.slice(-1)}:00:00Z`,
    ref: 'file:a.tif',
    image_name: 'a.tif',
    engine: 'cellpose',
    duration_s: 1,
    params: {
      engine: 'cellpose',
      model: 'nuclei',
      diameter_px: 17,
      flow_threshold: 0.4,
      cellprob_threshold: 0,
      min_size_px: 15,
      norm_low: 1,
      norm_high: 99.8,
      tile_overlap: 0.1,
      device: 'auto',
    },
    object_count: 10,
    ...patch,
  };
}

function summary(run_id: string, parent_run: string | null = null, edit_source: RunSummary['edit_source'] = null): RunSummary {
  return {
    run_id,
    status: 'succeeded',
    created_at: `2026-12-10T00:00:0${run_id.slice(-1)}Z`,
    finished_at: '2026-12-10T00:01:00Z',
    ref: 'file:a.tif',
    image_name: 'a.tif',
    plane: { t: 0, c: 0, z: null, level: 0 },
    z_resolved: 0,
    engine: 'cellpose',
    parent_run,
    edit_source,
    duration_s: 1,
  };
}

describe('run history', () => {
  const items = [item('r1', 'succeeded'), item('r2', 'failed', { error_code: 'ENGINE_FAILED' }), item('r3', 'cancelled', { params: null }), item('r4', 'succeeded', { ref: 'file:b.tif', image_name: 'b.tif' })];

  it('counts statuses and filters by status and text', () => {
    expect(historyCounts(items)).toEqual({ all: 4, succeeded: 2, failed: 1, cancelled: 1 });
    expect(filterHistory(items, 'failed', '').map((i) => i.run_id)).toEqual(['r2']);
    expect(filterHistory(items, 'all', 'engine_failed').map((i) => i.run_id)).toEqual(['r2']);
    expect(filterHistory(items, 'succeeded', 'B.TIF').map((i) => i.run_id)).toEqual(['r4']);
    expect(filterHistory(items, 'all', 'diameter=17').length).toBe(3);
  });

  it('summarises key parameters per engine', () => {
    expect(keyParams(items[0]?.params)).toBe('diameter=17, flow=0.4');
    expect(keyParams(null)).toBe('—');
    expect(keyParams({ ...items[0]!.params!, engine: 'baseline', model: 'otsu-watershed', diameter_px: null })).toBe('diameter=auto, min_size=15');
    expect(keyParams({ ...items[0]!.params!, engine: 'bioimageio', model: 'affable-shark' })).toBe('model=affable-shark, overlap=0.1');
  });

  it('builds the drift series of one image oldest first', () => {
    const series = driftSeries([item('r3', 'succeeded', { object_count: 12 }), ...items], 'file:a.tif');
    expect(series.map((p) => [p.runId, p.count])).toEqual([
      ['r1', 10],
      ['r3', 12],
    ]);
  });
});

describe('lineage layout', () => {
  // r1 → r2 → r3 (current) → r5 ; r2 → r4 (manual edit, branch)
  const lineage: Lineage = {
    run_id: 'r3',
    roots: ['r1'],
    nodes: [summary('r1'), summary('r2', 'r1'), summary('r3', 'r2'), summary('r4', 'r2', 'manual-edit'), summary('r5', 'r3')],
    edges: [
      { parent: 'r1', child: 'r2', change: 'diameter_px 17→25' },
      { parent: 'r2', child: 'r3', change: 'flow_threshold 0.4→0.5' },
      { parent: 'r2', child: 'r4', change: 'manual edit', edit_source: 'manual-edit' },
      { parent: 'r3', child: 'r5', change: 'engine cellpose→bioimageio' },
    ],
  };

  it('places generations in columns and branches on new rows', () => {
    const layout = layoutLineage(lineage, 'r3');
    const at = Object.fromEntries(layout.nodes.map((n) => [n.run.run_id, [n.col, n.row, n.role]]));
    expect(at).toEqual({
      r1: [0, 0, 'parent'],
      r2: [1, 0, 'parent'],
      r3: [2, 0, 'current'],
      r5: [3, 0, 'derived'],
      r4: [2, 1, 'manual'],
    });
    expect(layout.cols).toBe(4);
    expect(layout.rows).toBe(2);
    expect(layout.links.find((l) => l.child === 'r2')?.label).toBe('diameter_px 17→25');
  });

  it('keeps a node whose parent is not stored', () => {
    const orphan: Lineage = { run_id: 'r2', roots: ['r1'], nodes: [summary('r1'), summary('r2', 'r9')], edges: [] };
    const layout = layoutLineage(orphan, 'r2');
    expect(layout.nodes.map((n) => [n.run.run_id, n.row])).toEqual([
      ['r1', 0],
      ['r2', 1],
    ]);
  });
});

describe('manifest diff lines', () => {
  it('pretty-prints JSON and marks changed paths and their children', () => {
    const lines = jsonLines({ run_id: 'r1', params: { diameter_px: 17, model: 'nuclei' }, tags: [], parent_run: null }, new Set(['params.diameter_px', 'parent_run']));
    expect(lines.map((l) => l.text)).toEqual([
      '{',
      '  "run_id": "r1",',
      '  "params": {',
      '    "diameter_px": 17,',
      '    "model": "nuclei"',
      '  },',
      '  "tags": [],',
      '  "parent_run": null',
      '}',
    ]);
    expect(lines.filter((l) => l.changed).map((l) => l.path)).toEqual(['params.diameter_px', 'parent_run']);
    const nested = jsonLines({ engine: { effective_params: { a: 1 } } }, new Set(['engine.effective_params']));
    expect(nested.filter((l) => l.changed).map((l) => l.text.trim())).toEqual(['"effective_params": {', '"a": 1', '}']);
    expect(diffValue(undefined)).toBe('—');
    expect(diffValue({ a: 1 })).toBe('{"a":1}');
  });
});

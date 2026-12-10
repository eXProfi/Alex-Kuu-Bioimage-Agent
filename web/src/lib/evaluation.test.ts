import { describe, expect, it } from 'vitest';
import type { EvalReport, ImageEvaluation, TrackingStatus } from '../api/types';
import { f1Color, heatmap, shortImageName, trackingRows } from './evaluation';

function image(name: string, engine: ImageEvaluation['engine'], f1: number | null): ImageEvaluation {
  return { image: name, ref: `file:f3/images/${name}.tif`, engine, run_id: `run_${name}_${engine}`, gt_objects: 10, pred_objects: 10, tp: 9, fp: 1, fn: 1, f1_at_50: f1, overlay: `overlay_${engine}_${name}.png` };
}

const report = {
  schema: 'bia.eval/1',
  eval_id: 'eval_20261210T000000Z_00000000',
  created_at: '2026-12-10T00:00:00Z',
  ground_truth: 'f3',
  ground_truth_name: 'F3',
  licence: 'CC0 1.0',
  matching: '',
  thresholds: [0.5],
  engines: [
    { engine: 'cellpose', images: 2, runs: [], gt_objects: 20, pred_objects: 20, thresholds: [] },
    { engine: 'baseline', images: 1, runs: [], gt_objects: 10, pred_objects: 10, thresholds: [] },
  ],
  images: [image('IXMtest_A09_s1_w1abc', 'cellpose', 0.9), image('IXMtest_B12_s3_w1def', 'cellpose', 0.8), image('IXMtest_A09_s1_w1abc', 'baseline', 0.7)],
  missing: [],
  gate: { rule: '', floor_engine: 'baseline', candidate_engine: 'cellpose' },
  artifacts: [],
} satisfies EvalReport;

describe('evaluation helpers', () => {
  it('builds the engine × image matrix in the concept order with row means', () => {
    const matrix = heatmap(report);
    expect(matrix.images).toEqual(['IXMtest_A09_s1_w1abc', 'IXMtest_B12_s3_w1def']);
    expect(matrix.rows.map((r) => r.engine)).toEqual(['baseline', 'cellpose']);
    expect(matrix.rows[0]?.cells[1]).toBeNull();
    expect(matrix.rows[0]?.mean).toBeCloseTo(0.7);
    expect(matrix.rows[1]?.mean).toBeCloseTo(0.85);
  });

  it('maps F1 to a bounded colour scale', () => {
    expect(f1Color(null)).toBe('transparent');
    expect(f1Color(0.2)).toBe('rgba(255, 176, 32, 0.38)');
    expect(f1Color(1)).toBe('rgba(34, 197, 94, 0.38)');
    expect(f1Color(0.75)).toBe('rgba(139, 92, 246, 0.38)');
  });

  it('shortens BBBC039 image names to well and site', () => {
    expect(shortImageName('IXMtest_A09_s1_w1E37D1B5B-0C5E-4E67-B7A4-49E0A4D5B1E7')).toBe('A09 s1');
    expect(shortImageName('img_a')).toBe('img_a');
  });

  it('builds MLflow rows for runs and evaluations with engine-aware key parameters', () => {
    const logged = (engine: string, extra: Record<string, string>) => ({
      'params.engine': engine,
      'params.model': engine === 'baseline' ? 'otsu-watershed' : 'nuclei',
      'params.diameter_px': '',
      'params.flow_threshold': '0.4',
      'params.min_size_px': '15',
      'params.tile_overlap': '0.1',
      'params.device': 'cpu',
      ...extra,
    });
    const status: TrackingStatus = {
      enabled: true,
      available: true,
      experiment: 'bioimage-agent',
      runs: [
        { mlflow_run_id: 'm1', name: 'run_x', kind: 'run', run_id: 'run_x', params: logged('cellpose', { 'params.diameter_px': '25.0' }), metrics: { f1_iou50: 0.9, ap_iou50: 0.8 } },
        { mlflow_run_id: 'm2', name: 'eval_y', kind: 'evaluation', params: {}, metrics: { 'cellpose.f1_iou50': 0.94, 'baseline.f1_iou50': 0.88 } },
        { mlflow_run_id: 'm3', name: 'run_z', kind: 'run', run_id: 'run_z', params: logged('baseline', { 'params.min_size_px': '200' }), metrics: {} },
        { mlflow_run_id: 'm4', name: 'run_w', kind: 'run', run_id: 'run_w', params: logged('bioimageio', {}), metrics: {} },
      ],
    };
    const rows = trackingRows(status);
    expect(rows[0]).toMatchObject({ label: 'run_x', runId: 'run_x', f1: 0.9, ap: 0.8, params: 'diameter=25, flow=0.4' });
    expect(rows[1]).toMatchObject({ kind: 'evaluation', f1: 0.94, ap: null, params: '' });
    // The same formatter as the run history: baseline shows min_size, bioimage.io its model and tile overlap.
    expect(rows[2]).toMatchObject({ f1: null, params: 'diameter=auto, min_size=200' });
    expect(rows[3]?.params).toBe('model=nuclei, overlap=0.1');
  });
});

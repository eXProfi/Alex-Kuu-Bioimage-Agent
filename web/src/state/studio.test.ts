import { describe, expect, it } from 'vitest';
import { DEFAULT_STUDIO, INSPECTOR_MAX, INSPECTOR_MIN, MAX_SELECTION, clampInspectorWidth, sanitizePersisted, useStudio } from './studio';

describe('sanitizePersisted', () => {
  it('falls back to the defaults for missing or foreign data', () => {
    expect(sanitizePersisted(null)).toEqual(DEFAULT_STUDIO);
    expect(sanitizePersisted('x')).toEqual(DEFAULT_STUDIO);
    expect(sanitizePersisted({})).toEqual(DEFAULT_STUDIO);
  });

  it('restores well-formed presentation state', () => {
    const restored = sanitizePersisted({
      tab: 'mcp',
      ref: 'idr:6001240',
      plane: { t: 0, c: 1, z: 84, level: 2 },
      runId: 'run_20261215T101501Z_3fa2c19b',
      viewer: { ref: 'idr:6001240', x: 0.5, y: 0.25, zoom: 3.2 },
      layers: { image: true, labels: false, contours: true, centroids: true },
      labelOpacity: 0.55,
      selection: [217, 219],
      table: { sort: 'area_um2', descending: true, filter: 'area_um2 > 30' },
      inspectorWidth: 420,
      locale: 'ru',
      showEngineering: false,
      analysis: { engine: 'baseline', diameter: '17' },
      jobFilter: 'failed',
      mcpFilter: { text: 'segment', errorsOnly: true },
      recentRefs: ['idr:6001240'],
    });
    expect(restored).toMatchObject({
      tab: 'mcp',
      ref: 'idr:6001240',
      plane: { t: 0, c: 1, z: 84, level: 2 },
      runId: 'run_20261215T101501Z_3fa2c19b',
      viewer: { ref: 'idr:6001240', x: 0.5, y: 0.25, zoom: 3.2 },
      layers: { image: true, labels: false, contours: true, centroids: true },
      labelOpacity: 0.55,
      selection: [217, 219],
      table: { sort: 'area_um2', descending: true, filter: 'area_um2 > 30' },
      inspectorWidth: 420,
      locale: 'ru',
      showEngineering: false,
      analysis: { engine: 'baseline', diameter: '17' },
      jobFilter: 'failed',
      mcpFilter: { text: 'segment', errorsOnly: true },
    });
  });

  it('drops invalid values field by field', () => {
    const restored = sanitizePersisted({
      tab: 'nowhere',
      ref: '',
      plane: { t: 0, c: 0, z: 1, level: 0 },
      runId: 'run_x',
      viewer: { ref: 'idr:1', x: 0, y: 0, zoom: 0 },
      labelOpacity: 7,
      selection: [0, -1, 2.5, 'a', 5],
      inspectorWidth: 9000,
      locale: 'de',
      jobFilter: 'some',
      layers: { image: false, labels: true, contours: true },
    });
    // Layers saved before the centroid toggle existed keep their values; centroids start off.
    expect(restored.layers).toEqual({ image: false, labels: true, contours: true, centroids: false });
    expect(restored.tab).toBe('images');
    expect(restored.ref).toBeNull();
    // Plane and run belong to an image; without one they are dropped.
    expect(restored.plane).toBeNull();
    expect(restored.runId).toBeNull();
    expect(restored.viewer).toBeNull();
    expect(restored.labelOpacity).toBe(1);
    expect(restored.selection).toEqual([5]);
    expect(restored.inspectorWidth).toBe(INSPECTOR_MAX);
    expect(restored.locale).toBeNull();
    expect(restored.jobFilter).toBe('all');
  });

  it('bounds the selection', () => {
    const many = Array.from({ length: 80 }, (_, i) => i + 1);
    expect(sanitizePersisted({ selection: many }).selection).toHaveLength(MAX_SELECTION);
  });
});

describe('clampInspectorWidth', () => {
  it('keeps the inspector between its limits', () => {
    expect(clampInspectorWidth(100)).toBe(INSPECTOR_MIN);
    expect(clampInspectorWidth(361.6)).toBe(362);
    expect(clampInspectorWidth(Number.NaN)).toBe(360);
  });
});

describe('opening runs', () => {
  it('marks a newly opened run for plane alignment until it is applied', () => {
    useStudio.setState({ ref: 'idr:1', runId: null, runToAlign: null, selection: [3] });
    useStudio.getState().openRun('run_a');
    expect(useStudio.getState()).toMatchObject({ ref: 'idr:1', runId: 'run_a', runToAlign: 'run_a', selection: [] });
    useStudio.getState().runAligned();
    expect(useStudio.getState().runToAlign).toBeNull();
    useStudio.getState().openRun('run_a');
    expect(useStudio.getState().runToAlign).toBeNull();
  });

  it('switches the image for a run of another reference', () => {
    useStudio.setState({ ref: 'idr:1', runId: 'run_a', runToAlign: null, plane: { t: 0, c: 0, z: 5, level: 0 } });
    useStudio.getState().openRun('run_b', 'idr:2');
    expect(useStudio.getState()).toMatchObject({ ref: 'idr:2', runId: 'run_b', runToAlign: 'run_b', plane: null });
  });

  it('closes the image for a run whose image is not known yet', () => {
    useStudio.setState({ ref: 'idr:1', runId: null, runToAlign: null, plane: { t: 0, c: 0, z: 5, level: 0 } });
    useStudio.getState().openRun('run_c', null);
    expect(useStudio.getState()).toMatchObject({ ref: null, runId: 'run_c', runToAlign: 'run_c', plane: null });
  });
});

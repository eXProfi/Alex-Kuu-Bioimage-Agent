import { describe, expect, it } from 'vitest';
import type { ModelVersionSummary, TrainingJob, TrainingSet } from '../api/types';
import { defaultCompared, etaParts, examplesPerClass, lineage, projectOf, teachSteps, toggleExample } from './training';

function version(v: string, status: ModelVersionSummary['status'], base: string | null, created: string, gate: boolean | null = null): ModelVersionSummary {
  return {
    version: v,
    status,
    base_version: base,
    base_model: 'Cellpose 3.1.1.3 nuclei',
    cellpose_version: '3.1.1.3',
    created_at: created,
    training_set_hash: base ? `hash-${v}` : null,
    images: base ? 14 : 0,
    f1_at_50: null,
    gate_passed: gate,
    runs: 0,
    exported: false,
  };
}

const ready = { ready: true } as TrainingSet;

describe('projectOf', () => {
  it('takes the first folder of a file reference', () => {
    expect(projectOf('file:f4/images/a.png')).toBe('f4');
    expect(projectOf('file:a.png')).toBeNull();
    expect(projectOf('idr:6001240')).toBeNull();
    expect(projectOf(null)).toBeNull();
  });
});

describe('teachSteps', () => {
  it('waits for corrections first', () => {
    expect(teachSteps({ ready: false } as TrainingSet, null, null)).toEqual({ collect: 'active', train: 'todo', compare: 'todo', promote: 'todo' });
  });
  it('shows a running job as the active train step', () => {
    expect(teachSteps(ready, { state: 'running' } as TrainingJob, null).train).toBe('active');
  });
  it('blocks promotion of a candidate that fails the gate', () => {
    const steps = teachSteps(ready, { state: 'succeeded' } as TrainingJob, version('v1', 'candidate', 'base', '2026-12-10T10:00:00Z', false));
    expect(steps).toEqual({ collect: 'done', train: 'done', compare: 'done', promote: 'blocked' });
  });
  it('marks a promoted version as done', () => {
    expect(teachSteps(ready, null, version('v2', 'production', 'base', '2026-12-10T10:00:00Z', true)).promote).toBe('done');
  });
});

describe('registry helpers', () => {
  const versions = [
    version('base', 'archived', null, '2020-12-01T00:00:00Z'),
    version('v1', 'production', 'base', '2026-12-10T10:00:00Z', true),
    version('v2', 'rejected', 'v1', '2026-12-10T11:00:00Z', false),
    version('v3', 'candidate', 'v1', '2026-12-10T12:00:00Z', true),
  ];
  it('compares the newest open candidate, else production', () => {
    expect(defaultCompared(versions, 'v1')).toBe('v3');
    expect(defaultCompared(versions.slice(0, 3), 'v1')).toBe('v1');
  });
  it('follows base_version links from the tip to the base model', () => {
    expect(lineage(versions, 'v3').map((n) => n.version)).toEqual(['base', 'v1', 'v3']);
    expect(lineage(versions, null)).toEqual([]);
  });
});

describe('etaParts', () => {
  it('splits seconds into minutes and seconds', () => {
    expect(etaParts(160)).toEqual({ m: 2, s: 40 });
    expect(etaParts(null)).toBeNull();
    expect(etaParts(-1)).toBeNull();
  });
});

describe('toggleExample', () => {
  const a = { run_id: 'r', label: 3, class_name: 'single', x: 1, y: 2 };
  it('adds, re-classes and removes clicked objects', () => {
    const one = toggleExample([], a);
    expect(one).toEqual([a]);
    const changed = toggleExample(one, { ...a, class_name: 'merged' });
    expect(changed).toEqual([{ ...a, class_name: 'merged' }]);
    expect(toggleExample(changed, { ...a, class_name: 'merged' })).toEqual([]);
    expect(examplesPerClass(changed, ['single', 'merged'])).toEqual([0, 1]);
  });
});

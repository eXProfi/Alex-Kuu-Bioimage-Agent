import { describe, expect, it } from 'vitest';
import type { JobInfo } from '../api/types';
import { jobLogLines } from './jobLog';

const base: JobInfo = {
  job_id: 'job_1',
  kind: 'segment',
  state: 'queued',
  progress: 0,
  run_id: 'run_1',
  ref: 'idr:1',
  plane: { t: 0, c: 0, z: 0, level: 0 },
  engine: 'cellpose',
  created_at: '2026-12-10T10:00:00Z',
  cancel_requested: false,
  timings: [],
  tiles: null,
};

describe('job log lines', () => {
  it('follows a job from queue to success', () => {
    const ts = '2026-12-10T10:00:01Z';
    expect(jobLogLines(undefined, base, ts).map((l) => l.kind)).toEqual(['queued']);
    const fetching: JobInfo = { ...base, state: 'running', stage: 'fetch' };
    expect(jobLogLines(base, fetching, ts).map((l) => l.kind)).toEqual(['started', 'stage']);
    const segmenting: JobInfo = {
      ...fetching,
      stage: 'segment',
      timings: [
        { stage: 'fetch', seconds: 0.5 },
        { stage: 'normalize', seconds: 0.1 },
      ],
      tiles: { done: 4, total: 36, rows: 6, cols: 6 },
    };
    const lines = jobLogLines(fetching, segmenting, ts);
    expect(lines.map((l) => [l.kind, l.stage])).toEqual([
      ['stageDone', 'fetch'],
      ['stageDone', 'normalize'],
      ['stage', 'segment'],
      ['tiles', 'segment'],
    ]);
    expect(lines[3]!.params).toEqual({ done: 4, total: 36 });
    const done: JobInfo = { ...segmenting, state: 'succeeded', object_count: 412 };
    expect(jobLogLines(segmenting, done, ts).map((l) => l.kind)).toEqual(['succeeded']);
  });

  it('reports failures with their code', () => {
    const failed: JobInfo = { ...base, state: 'failed', error: { code: 'BUSY', message: 'Queue full' } };
    const lines = jobLogLines(base, failed, 'x');
    expect(lines).toHaveLength(1);
    expect(lines[0]!.params.code).toBe('BUSY');
  });
});

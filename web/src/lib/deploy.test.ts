import { describe, expect, it } from 'vitest';
import type { CiJob, LogRecord, StoreUsage } from '../api/types';
import { axisMax, ciStages, ciTone, latest, levelTone, logLine, niceCeiling, scaleSeries, sparkArea, sparkPath, storeShares, sumSeries } from './deploy';

function job(name: string, patch: Partial<CiJob> = {}): CiJob {
  return { name, status: 'completed', conclusion: 'success', duration_s: 10, html_url: null, ...patch };
}

describe('series helpers', () => {
  it('reads the newest measured value and treats null as a gap', () => {
    expect(latest([1, 2, null])).toBe(2);
    expect(latest([null, null])).toBeNull();
    expect(latest([])).toBeNull();
  });

  it('rounds axis maxima up to 1, 2 or 5 times a power of ten', () => {
    expect(niceCeiling(0.3)).toBe(1);
    expect(niceCeiling(73.6)).toBe(100);
    expect(niceCeiling(140)).toBe(200);
    expect(niceCeiling(4.2)).toBe(5);
    expect(niceCeiling(0, 1)).toBe(1);
    expect(axisMax([10, 180, null], null)).toBe(200);
    expect(axisMax([10, 180], 24)).toBe(24);
  });

  it('sums and scales series without inventing zeros', () => {
    expect(sumSeries([1, null, null], [2, 3, null])).toEqual([3, 3, null]);
    expect(scaleSeries([1024, null], 1024)).toEqual([1, null]);
  });
});

describe('sparklines', () => {
  it('draws a line scaled to the axis and clamps out-of-range values', () => {
    expect(sparkPath([0, 50, 100], 100, 100, 30)).toBe('M0 30L50 15L100 0');
    expect(sparkPath([200], 100, 100, 30)).toBe('M100 0');
    expect(sparkPath([], 100)).toBe('');
    expect(sparkPath([1, 2], 0)).toBe('');
  });

  it('breaks the line and the area at missing samples', () => {
    expect(sparkPath([10, null, 10, 20], 20, 30, 20)).toBe('M0 10M20 10L30 0');
    expect(sparkArea([10, null, 10, 20], 20, 30, 20)).toBe('M20 20L20 10L30 0L30 20Z');
    expect(sparkArea([10], 20)).toBe('');
  });
});

describe('CI pipeline', () => {
  it('gives each job state a tone', () => {
    expect(ciTone({ status: 'completed', conclusion: 'success' })).toBe('green');
    expect(ciTone({ status: 'completed', conclusion: 'failure' })).toBe('magenta');
    expect(ciTone({ status: 'completed', conclusion: 'skipped' })).toBe('dim');
    expect(ciTone({ status: 'completed', conclusion: 'action_required' })).toBe('amber');
    expect(ciTone({ status: 'in_progress', conclusion: null })).toBe('violet');
    expect(ciTone({ status: 'queued', conclusion: null })).toBe('amber');
  });

  it('merges matrix legs into one stage with the worst tone and the longest leg', () => {
    const stages = ciStages({
      jobs: [
        job('lint', { duration_s: 12 }),
        job('test (ubuntu-latest)', { duration_s: 100 }),
        job('test (windows-latest)', { duration_s: 136, conclusion: 'failure' }),
        job('docker build', { status: 'in_progress', conclusion: null, duration_s: null }),
      ],
    });
    expect(stages.map((s) => [s.name, s.legs, s.tone, s.duration_s])).toEqual([
      ['lint', [], 'green', 12],
      ['test', ['ubuntu-latest', 'windows-latest'], 'magenta', 136],
      ['docker build', [], 'violet', null],
    ]);
  });
});

describe('run store and logs', () => {
  it('expresses store kinds as shares of the disk', () => {
    const usage: StoreUsage = {
      runs_dir: '/runs',
      run_count: 3,
      total_bytes: 30,
      runs_bytes: 20,
      logs_bytes: 5,
      other_bytes: 5,
      disk_total_bytes: 200,
      disk_free_bytes: 150,
    };
    expect(storeShares(usage)).toEqual({ runs: 10, logs: 2.5, other: 2.5, used: 25 });
    expect(storeShares({ ...usage, disk_total_bytes: 0, disk_free_bytes: 0 }).runs).toBe(100);
  });

  it('prints a log record as the compact JSON line of the concept, without tracebacks', () => {
    const record: LogRecord = {
      seq: 7,
      ts: '2026-12-10T09:12:05.123Z',
      level: 'WARNING',
      logger: 'bioimage_agent.jobs',
      message: 'retry in 30s',
      fields: { job_id: 'job_1', exc: 'Traceback…', stack: 'stack…' },
    };
    expect(logLine(record)).toBe('{"t":"09:12:05","msg":"retry in 30s","logger":"bioimage_agent.jobs","job_id":"job_1"}');
    expect(levelTone('WARNING')).toBe('amber');
    expect(levelTone('ERROR')).toBe('magenta');
    expect(levelTone('INFO')).toBe('green');
    expect(levelTone('DEBUG')).toBe('dim');
  });
});

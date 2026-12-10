import { describe, expect, it } from 'vitest';
import type { BatchInfo, BatchItem, JobInfo } from '../api/types';
import { areaBoxes, batchProgress, canResume, formatShape, itemLabel, itemPercent, objectSeries, resumeRequest, selectionRequest } from './batch';

function item(index: number, patch: Partial<BatchItem> = {}): BatchItem {
  return { index, ref: `idr:${6001240 + index}`, name: `img${index}`, state: 'queued', attempts: 0, ...patch };
}

const counts = { total: 20, queued: 0, running: 0, succeeded: 14, failed: 1, cancelled: 5 };

describe('batch progress and resume', () => {
  it('counts processed items, not the ones a cancel skipped', () => {
    expect(batchProgress(counts)).toEqual({ done: 15, total: 20, fraction: 0.75 });
    expect(batchProgress({ ...counts, succeeded: 19, cancelled: 0 })).toEqual({ done: 20, total: 20, fraction: 1 });
    expect(batchProgress({ total: 0, queued: 0, running: 0, succeeded: 0, failed: 0, cancelled: 0 }).fraction).toBe(0);
  });

  it('resumes only stopped batches with unfinished items, with the stored key', () => {
    expect(canResume({ state: 'cancelled', counts })).toBe(true);
    expect(canResume({ state: 'running', counts })).toBe(false);
    expect(canResume({ state: 'succeeded', counts: { ...counts, succeeded: 20, failed: 0, cancelled: 0 } })).toBe(false);
    const info = { request: { query: 'idr-dataset:7754', params: { engine: 'cellpose' as const } }, idempotency_key: 'batch-k' } as Pick<BatchInfo, 'request' | 'idempotency_key'>;
    expect(resumeRequest(info)).toEqual({ query: 'idr-dataset:7754', params: { engine: 'cellpose' }, idempotency_key: 'batch-k' });
  });
});

describe('batch items', () => {
  it('labels IDR images by ID and files by stem', () => {
    expect(itemLabel(item(0))).toBe('6001240');
    expect(itemLabel({ ref: 'file:b20/images/IXMtest_A02_s1_w1.tif', name: 'IXMtest_A02_s1_w1.tif' })).toBe('IXMtest_A02_s1_w1');
    expect(itemLabel({ ref: 'file:p/x.tif', name: 'IXMtest_D01_s1_w181AE787C-B5EE-4150-A90E-2FE43165C32E.tif' })).toBe('IXMtest_D01_s1_w1');
    expect(itemLabel({ ref: 'file:p/x.tif', name: '81AE787C-B5EE-4150-A90E-2FE43165C32E.tif' })).toBe('81AE787C-B5EE-4150-A90E-2FE43165C32E');
  });

  it('reads the running job progress', () => {
    const jobs = [{ job_id: 'job_1', progress: 0.674 } as JobInfo];
    expect(itemPercent(item(0, { state: 'running', job_id: 'job_1' }), jobs)).toBe(67);
    expect(itemPercent(item(0, { state: 'succeeded', job_id: 'job_1' }), jobs)).toBeNull();
    expect(itemPercent(item(0, { state: 'running', job_id: 'job_2' }), jobs)).toBeNull();
  });

  it('leaves gaps for items without results', () => {
    const items = [
      item(0, { state: 'succeeded', object_count: 486, area: { unit: 'µm²', min: 10, q1: 30, median: 41.3, q3: 50, max: 90 } }),
      item(1, { state: 'failed', error: { code: 'SOURCE_UNREACHABLE', message: 'x' } }),
      item(2, { state: 'succeeded', object_count: 0, area: { unit: 'px', min: 1, q1: 2, median: 3, q3: 4, max: 5 } }),
    ];
    expect(objectSeries(items)).toEqual([486, null, 0]);
    expect(areaBoxes(items)).toEqual({ unit: 'µm²', rows: [[10, 30, 41.3, 50, 90], [], []] });
    expect(areaBoxes([item(0)])).toEqual({ unit: null, rows: [[]] });
  });
});

describe('browser selection', () => {
  it('selects datasets and folders, not projects', () => {
    expect(selectionRequest({ kind: 'dataset', item: { ref: 'idr-dataset:7754', name: 'Blastocysts', kind: 'dataset' } })).toEqual({ query: 'idr-dataset:7754' });
    expect(selectionRequest({ kind: 'dataset', item: { ref: 'idr-project:801', name: 'p', kind: 'project' } })).toBeNull();
    expect(selectionRequest({ kind: 'folder', folder: ' b20/images ' })).toEqual({ folder: 'b20/images' });
    expect(selectionRequest({ kind: 'folder', folder: ' ' })).toBeNull();
    expect(formatShape([1, 2, 236, 275, 271])).toBe('1 × 2 × 236 × 275 × 271');
    expect(formatShape(null)).toBeNull();
  });
});

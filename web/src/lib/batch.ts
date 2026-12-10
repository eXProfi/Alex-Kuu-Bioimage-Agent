/**
 * Pure helpers of the Batch & Jobs tab (task_0007): progress, item badges,
 * resume eligibility, chart series and the browser's batch selection.
 */

import type { AreaBox, BatchCounts, BatchInfo, BatchItem, BatchItemState, BatchRequest, BatchState, ImageListItem, JobInfo } from '../api/types';

export type Tone = 'default' | 'cyan' | 'magenta' | 'amber' | 'violet' | 'green';

export function isActive(state: BatchState): boolean {
  return state === 'queued' || state === 'running';
}

/** Items processed (succeeded or failed) and their share of the batch; items not processed after a cancel do not count. */
export function batchProgress(counts: BatchCounts): { done: number; total: number; fraction: number } {
  const done = counts.succeeded + counts.failed;
  return { done, total: counts.total, fraction: counts.total > 0 ? done / counts.total : 0 };
}

/** A stopped batch with items that did not succeed can be resumed with its key. */
export function canResume(info: Pick<BatchInfo, 'state' | 'counts'>): boolean {
  return !isActive(info.state) && info.counts.succeeded < info.counts.total;
}

/** The request that resumes a batch: the stored request with its idempotency key. */
export function resumeRequest(info: Pick<BatchInfo, 'request' | 'idempotency_key'>): BatchRequest {
  return { ...info.request, idempotency_key: info.idempotency_key };
}

export function itemTone(state: BatchItemState): Tone {
  switch (state) {
    case 'succeeded':
      return 'green';
    case 'running':
      return 'cyan';
    case 'failed':
      return 'magenta';
    case 'cancelled':
      return 'amber';
    default:
      return 'default';
  }
}

export function batchTone(state: BatchState): Tone {
  switch (state) {
    case 'succeeded':
      return 'green';
    case 'running':
      return 'cyan';
    case 'failed':
      return 'magenta';
    case 'partial':
    case 'cancelled':
      return 'amber';
    default:
      return 'default';
  }
}

const UUID_SUFFIX = /[-_]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Short display ID of an image reference: the IDR image ID, else the file name
 * without extension and without a trailing UUID (instrument file names such as
 * BBBC039's `IXMtest_D01_s1_w1<UUID>.tif` stay distinguishable by their prefix).
 */
export function itemLabel(item: Pick<BatchItem, 'ref' | 'name'>): string {
  if (item.ref.startsWith('idr:')) return item.ref.slice(4);
  const base = item.name || item.ref.split(/[\\/]/).pop() || item.ref;
  const stem = base.replace(/\.(ome\.)?(tiff?|png|zarr)$/i, '');
  return stem.replace(UUID_SUFFIX, '') || stem;
}

/** Progress (0–100) of a running item from its job, when the job is known. */
export function itemPercent(item: BatchItem, jobs: readonly JobInfo[] | undefined): number | null {
  if (item.state !== 'running' || !item.job_id || !jobs) return null;
  const job = jobs.find((j) => j.job_id === item.job_id);
  return job ? Math.round(Math.max(0, Math.min(1, job.progress)) * 100) : null;
}

/** Objects per item: a number for succeeded items, null otherwise (a gap in the bar chart). */
export function objectSeries(items: readonly BatchItem[]): Array<number | null> {
  return items.map((i) => (i.state === 'succeeded' ? (i.object_count ?? 0) : null));
}

/**
 * Box-plot rows [min, q1, median, q3, max] per item in one unit. Items in
 * another unit than the first measured item, or without areas, give an empty
 * row (no box) so the x axis stays aligned with the item index.
 */
export function areaBoxes(items: readonly BatchItem[]): { unit: AreaBox['unit'] | null; rows: number[][] } {
  const unit = items.find((i) => i.area)?.area?.unit ?? null;
  const rows = items.map((i) => (i.area && i.area.unit === unit ? [i.area.min, i.area.q1, i.area.median, i.area.q3, i.area.max] : []));
  return { unit, rows };
}

/** What a browser node selects for a batch, or null when it is not a batch target. */
export function selectionRequest(node: { kind: 'dataset'; item: ImageListItem } | { kind: 'folder'; folder: string }): Pick<BatchRequest, 'query' | 'folder'> | null {
  if (node.kind === 'folder') {
    const folder = node.folder.trim();
    return folder ? { folder } : null;
  }
  return node.item.kind === 'dataset' ? { query: node.item.ref } : null;
}

/** "t × c × z × y × x" of an IDR listing shape. */
export function formatShape(shape: readonly number[] | null | undefined): string | null {
  return shape && shape.length === 5 ? shape.join(' × ') : null;
}

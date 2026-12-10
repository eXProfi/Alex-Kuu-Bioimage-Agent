/**
 * Live log lines of a segmentation job, derived from consecutive `JobInfo`
 * snapshots of the event stream (job.created / job.updated / job.finished):
 * start, stage changes, finished stages with their seconds, network tiles and
 * the outcome. The run's own `run.log.jsonl` is the durable record.
 */

import type { JobInfo, Stage } from '../api/types';

export type JobLogKind = 'queued' | 'started' | 'stage' | 'stageDone' | 'tiles' | 'succeeded' | 'failed' | 'cancelled';

export interface JobLogLine {
  ts: string;
  kind: JobLogKind;
  stage: Stage | null;
  params: Record<string, string | number>;
}

export function jobLogLines(prev: JobInfo | undefined, next: JobInfo, ts: string): JobLogLine[] {
  const lines: JobLogLine[] = [];
  const add = (kind: JobLogKind, stage: Stage | null, params: Record<string, string | number> = {}) => lines.push({ ts, kind, stage, params });
  if (!prev) add(next.state === 'queued' ? 'queued' : 'started', null, { engine: next.engine });
  else if (prev.state === 'queued' && next.state === 'running') add('started', null, { engine: next.engine });
  const doneBefore = prev?.timings.length ?? 0;
  for (const timing of next.timings.slice(doneBefore)) add('stageDone', timing.stage, { seconds: timing.seconds.toFixed(2) });
  if (next.stage && next.stage !== prev?.stage && next.state === 'running') add('stage', next.stage);
  const tiles = next.tiles;
  if (tiles && tiles.done !== prev?.tiles?.done) add('tiles', 'segment', { done: tiles.done, total: tiles.total });
  if (next.state !== prev?.state) {
    if (next.state === 'succeeded') add('succeeded', null, { objects: next.object_count ?? 0 });
    else if (next.state === 'failed') add('failed', null, { code: next.error?.code ?? 'INTERNAL', message: next.error?.message ?? '' });
    else if (next.state === 'cancelled') add('cancelled', null);
  }
  return lines;
}

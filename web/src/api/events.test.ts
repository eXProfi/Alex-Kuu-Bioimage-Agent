import { QueryClient } from '@tanstack/react-query';
import { describe, expect, it } from 'vitest';
import { connectionPlan, isNewEvent, parseEvent } from './events';
import { forgetRuns, qk } from './queries';

const frame = (patch: Record<string, unknown> = {}) =>
  JSON.stringify({ schema: 'bia.events/1', seq: 7, ts: '2026-12-15T10:15:01Z', type: 'job.created', data: { job_id: 'job_1' }, ...patch });

describe('parseEvent', () => {
  it('accepts a bia.events/1 frame', () => {
    expect(parseEvent(frame())).toMatchObject({ seq: 7, type: 'job.created', data: { job_id: 'job_1' } });
  });

  it('rejects malformed frames', () => {
    expect(parseEvent('not json')).toBeNull();
    expect(parseEvent('null')).toBeNull();
    expect(parseEvent(frame({ schema: 'bia.events/2' }))).toBeNull();
    expect(parseEvent(frame({ seq: 0 }))).toBeNull();
    expect(parseEvent(frame({ seq: 1.5 }))).toBeNull();
    expect(parseEvent(frame({ ts: 'yesterday' }))).toBeNull();
    expect(parseEvent(frame({ type: 'job.exploded' }))).toBeNull();
    expect(parseEvent(frame({ data: [] }))).toBeNull();
    expect(parseEvent(frame({ data: null }))).toBeNull();
  });
});

describe('isNewEvent', () => {
  it('accepts higher sequence numbers', () => {
    expect(isNewEvent({ seq: 8, ts: '2026-12-15T10:15:00Z' }, { seq: 7, ts: '2026-12-15T10:15:01Z' })).toBe(true);
  });

  it('skips events already applied', () => {
    expect(isNewEvent({ seq: 7, ts: '2026-12-15T10:15:01Z' }, { seq: 7, ts: '2026-12-15T10:15:01Z' })).toBe(false);
    expect(isNewEvent({ seq: 3, ts: '2026-12-15T10:14:00Z' }, { seq: 7, ts: '2026-12-15T10:15:01Z' })).toBe(false);
  });

  it('accepts a restarted sequence when the event is newer', () => {
    expect(isNewEvent({ seq: 1, ts: '2026-12-15T11:00:00Z' }, { seq: 7, ts: '2026-12-15T10:15:01Z' })).toBe(true);
    expect(isNewEvent({ seq: 1, ts: '2026-12-15T11:00:00Z' }, { seq: 0, ts: null })).toBe(true);
  });
});

describe('connectionPlan', () => {
  it('asks for live events only on the first connection', () => {
    expect(connectionPlan(0, null)).toEqual({ since: null, historyBefore: null });
  });

  it('resumes after the last applied event', () => {
    expect(connectionPlan(57, 1_000)).toEqual({ since: 57, historyBefore: null });
  });

  it('replays everything but skips pre-page history when nothing was applied yet', () => {
    expect(connectionPlan(0, 1_000)).toEqual({ since: 0, historyBefore: 1_000 });
  });
});

describe('run.deleted', () => {
  it('is a known event type', () => {
    expect(parseEvent(frame({ type: 'run.deleted', data: { run_ids: ['run_a'] } }))).toMatchObject({ type: 'run.deleted' });
  });

  it('drops every cached view of the deleted runs and keeps the others', () => {
    const client = new QueryClient();
    for (const id of ['run_a', 'run_b']) {
      client.setQueryData(qk.run(id), { run_id: id });
      client.setQueryData(qk.measurements(id, { limit: 100 }), { rows: [] });
      client.setQueryData(qk.qc(id), []);
      client.setQueryData(qk.labels(id), 'npy');
      client.setQueryData(qk.runLog(id), []);
      client.setQueryData(qk.object(id, 3), { label: 3 });
      client.setQueryData(qk.lineage(id), { nodes: [] });
    }
    client.setQueryData(qk.runHistory, [{ run_id: 'run_a' }, { run_id: 'run_b' }]);
    forgetRuns(client, ['run_a']);
    const cached = (id: string) =>
      [qk.run(id), qk.measurements(id, { limit: 100 }), qk.qc(id), qk.labels(id), qk.runLog(id), qk.object(id, 3), qk.lineage(id)].map((key) => client.getQueryData(key) !== undefined);
    expect(cached('run_a')).toEqual([false, false, false, false, false, false, false]);
    expect(cached('run_b')).toEqual([true, true, true, true, true, true, true]);
    expect(client.getQueryData(qk.runHistory)).toEqual([{ run_id: 'run_b' }]);
  });
});

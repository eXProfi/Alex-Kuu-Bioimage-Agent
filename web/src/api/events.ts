/**
 * The single WebSocket client for `WS /api/events` (`bia.events/1`). Events
 * update or invalidate TanStack Query caches, feed the activity log and
 * notifications, and make the Studio follow new runs of the open image.
 *
 * Replay boundary: the first connection of a page asks for live events only
 * (no `since`) and then resynchronises its REST snapshots, as the server
 * protocol prescribes, so nothing that happened before the page opened is
 * replayed as live. A reconnection asks for `since=<last applied seq>`, so
 * every event it receives happened while this page was open. Before any event
 * was applied a reconnection asks for `since=0` (the whole buffer, which after
 * a server restart holds only the new process's events) and skips the events
 * stamped before the page first connected: nothing happened between that
 * moment and the disconnection, or it would have been applied. A gap in `seq`
 * or a restarted server can only be observed right after a (re)connection, and
 * every connection resynchronises the snapshots on open.
 */

import type { QueryClient } from '@tanstack/react-query';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';
import { shortJobId, shortRunId } from '../lib/format';
import { jobLogLines } from '../lib/jobLog';
import { useSession } from '../state/session';
import { useStudio } from '../state/studio';
import { urls } from './client';
import { forgetRuns, qk, upsertJob, upsertTraining } from './queries';
import type { BatchEventData, BiaEvent, Experiment, ExperimentEventData, EventType, JobInfo, McpCallRecord, RegistryState, RunsDeleted, RunSummary, StatusInfo, TrainingJob } from './types';

const EVENT_TYPES: readonly EventType[] = [
  'job.created',
  'job.updated',
  'job.finished',
  'run.created',
  'run.deleted',
  'mcp.call',
  'mcp.client',
  'status.changed',
  'batch.created',
  'batch.updated',
  'batch.finished',
  'experiment.updated',
  'training.updated',
  'training.finished',
  'registry.changed',
];

const MCP_CACHE_LIMIT = 2000;
const RECONNECT_MIN_MS = 1000;
const RECONNECT_MAX_MS = 15_000;
const CLIENTS_REFRESH_MS = 1000;

let clientsRefresh: ReturnType<typeof setTimeout> | null = null;

/**
 * Every call changes its session's `calls` and `last_seen`, which only the
 * server counts exactly (it also counts requests that are not logged calls):
 * refetch the connected clients at most once per second while calls arrive.
 */
function refreshClientsSoon(client: QueryClient): void {
  if (clientsRefresh !== null) return;
  clientsRefresh = setTimeout(() => {
    clientsRefresh = null;
    void client.invalidateQueries({ queryKey: qk.mcpClients });
  }, CLIENTS_REFRESH_MS);
}

/** Parses and validates one event frame; returns null for anything that is not a `bia.events/1` event. */
export function parseEvent(text: string): BiaEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch {
    return null;
  }
  if (typeof value !== 'object' || value === null) return null;
  const v = value as Record<string, unknown>;
  if (v.schema !== 'bia.events/1') return null;
  if (typeof v.seq !== 'number' || !Number.isInteger(v.seq) || v.seq < 1) return null;
  if (typeof v.ts !== 'string' || Number.isNaN(Date.parse(v.ts))) return null;
  if (typeof v.type !== 'string' || !(EVENT_TYPES as readonly string[]).includes(v.type)) return null;
  if (typeof v.data !== 'object' || v.data === null || Array.isArray(v.data)) return null;
  return value as BiaEvent;
}

/**
 * Decides whether an event was already applied. Sequence numbers restart when
 * the server restarts, so a lower `seq` with a newer timestamp is accepted.
 */
export function isNewEvent(event: Pick<BiaEvent, 'seq' | 'ts'>, last: { seq: number; ts: string | null }): boolean {
  if (event.seq > last.seq) return true;
  if (last.ts === null) return true;
  return Date.parse(event.ts) > Date.parse(last.ts);
}

/**
 * The `since` to connect with and the time before which replayed events are
 * history: live only on the first connection, the last applied seq after one,
 * and a full replay that skips pre-page events when nothing was applied yet.
 */
export function connectionPlan(lastSeq: number, firstOpenedAt: number | null): { since: number | null; historyBefore: number | null } {
  if (lastSeq > 0) return { since: lastSeq, historyBefore: null };
  if (firstOpenedAt === null) return { since: null, historyBefore: null };
  return { since: 0, historyBefore: firstOpenedAt };
}

function applyEvent(event: BiaEvent, client: QueryClient): void {
  const session = useSession.getState();
  const studio = useStudio.getState();
  const id = `${event.seq}-${event.ts}`;
  switch (event.type) {
    case 'job.created':
    case 'job.updated':
    case 'job.finished': {
      const job = event.data as unknown as JobInfo;
      const previous = client.getQueryData<JobInfo[]>(qk.jobs)?.find((j) => j.job_id === job.job_id);
      session.appendJobLog(job.job_id, jobLogLines(previous, job, event.ts));
      upsertJob(client, job);
      if (event.type === 'job.updated') break;
      void client.invalidateQueries({ queryKey: qk.status });
      const params = { job: shortJobId(job.job_id), ref: job.ref, client: job.client ?? '—' };
      if (event.type === 'job.created') {
        session.addActivity({ id, ts: event.ts, kind: 'job.created', params, ref: job.ref }, false);
        break;
      }
      if (job.state === 'succeeded') {
        session.addActivity(
          { id, ts: event.ts, kind: 'job.succeeded', params: { ...params, objects: job.object_count ?? 0 }, runId: job.run_id, ref: job.ref },
          true,
        );
        void client.invalidateQueries({ queryKey: qk.runs });
        if (job.ref === studio.ref) studio.openRun(job.run_id);
      } else if (job.state === 'failed') {
        session.addActivity({ id, ts: event.ts, kind: 'job.failed', params: { ...params, code: job.error?.code ?? 'INTERNAL' }, ref: job.ref }, true);
        void client.invalidateQueries({ queryKey: qk.runs });
      } else if (job.state === 'cancelled') {
        session.addActivity({ id, ts: event.ts, kind: 'job.cancelled', params, ref: job.ref }, false);
      }
      break;
    }
    case 'run.created': {
      const run = event.data as unknown as RunSummary;
      void client.invalidateQueries({ queryKey: qk.runs });
      const params = {
        run: shortRunId(run.run_id),
        runId: run.run_id,
        image: run.image_name,
        objects: run.object_count ?? 0,
        client: run.client ?? '—',
        code: run.error_code ?? '',
      };
      if (run.status === 'succeeded') {
        session.addActivity({ id, ts: event.ts, kind: 'run.created', params, runId: run.run_id, ref: run.ref }, false);
        if (run.ref === studio.ref) studio.openRun(run.run_id);
      } else {
        session.addActivity({ id, ts: event.ts, kind: 'run.failed', params, runId: run.run_id, ref: run.ref }, false);
      }
      break;
    }
    case 'run.deleted': {
      const { run_ids: runIds } = event.data as unknown as RunsDeleted;
      if (!Array.isArray(runIds)) break;
      forgetRuns(client, runIds);
      if (studio.runId !== null && runIds.includes(studio.runId)) studio.openRun(null);
      break;
    }
    case 'mcp.call': {
      const call = event.data as unknown as McpCallRecord;
      client.setQueryData<McpCallRecord[]>(qk.mcpCalls, (old) => {
        const list = old ?? [];
        if (list.some((c) => c.call_id === call.call_id)) return list;
        return [call, ...list].slice(0, MCP_CACHE_LIMIT);
      });
      refreshClientsSoon(client);
      break;
    }
    case 'mcp.client': {
      const info = event.data as { client?: string | null; transport?: string };
      void client.invalidateQueries({ queryKey: qk.mcpClients });
      void client.invalidateQueries({ queryKey: qk.status });
      session.addActivity({ id, ts: event.ts, kind: 'mcp.client', params: { client: info.client ?? '—', transport: info.transport ?? '' } }, true);
      break;
    }
    case 'status.changed':
      client.setQueryData<StatusInfo>(qk.status, event.data as unknown as StatusInfo);
      break;
    case 'experiment.updated': {
      const data = event.data as unknown as ExperimentEventData;
      void client.invalidateQueries({ queryKey: qk.experimentList });
      const shown = client.getQueryData<Experiment>(qk.experiment(data.experiment_id));
      // The shown document is never swapped under the user: a newer revision is announced for an explicit reload.
      if (shown && data.revision > shown.revision) {
        const known = client.getQueryData<number | null>(qk.experimentRemote(data.experiment_id)) ?? 0;
        if (data.revision > known) client.setQueryData(qk.experimentRemote(data.experiment_id), data.revision);
      }
      break;
    }
    case 'batch.created':
    case 'batch.updated':
    case 'batch.finished': {
      const batch = event.data as unknown as BatchEventData;
      void client.invalidateQueries({ queryKey: qk.batchList });
      void client.invalidateQueries({ queryKey: qk.batch(batch.batch_id) });
      if (event.type === 'batch.finished') {
        const { counts } = batch;
        session.addActivity(
          {
            id,
            ts: event.ts,
            kind: 'batch.finished',
            params: { batch: batch.batch_id, state: batch.state, succeeded: counts.succeeded, failed: counts.failed, cancelled: counts.cancelled, total: counts.total },
          },
          true,
        );
      }
      break;
    }
    case 'training.updated':
    case 'training.finished': {
      const job = event.data as unknown as TrainingJob;
      upsertTraining(client, job);
      if (event.type === 'training.finished') {
        void client.invalidateQueries({ queryKey: qk.trainingJob(job.training_id) });
        void client.invalidateQueries({ queryKey: qk.models });
        session.addActivity(
          { id, ts: event.ts, kind: 'training.finished', params: { training: job.training_id, state: job.state, version: job.version ?? '—' } },
          true,
        );
      }
      break;
    }
    case 'registry.changed': {
      const state = event.data as unknown as RegistryState;
      void client.invalidateQueries({ queryKey: qk.models });
      void client.invalidateQueries({ queryKey: ['models', 'version'] });
      session.addActivity({ id, ts: event.ts, kind: 'registry.changed', params: { production: state.production, revision: state.revision } }, false);
      break;
    }
  }
}

class EventStream {
  private socket: WebSocket | null = null;
  private timer: number | null = null;
  private delay = RECONNECT_MIN_MS;
  private stopped = false;
  private lastSeq = 0;
  private lastTs: string | null = null;
  /** When the first connection opened (ms); later openings are reconnections. */
  private firstOpenedAt: number | null = null;
  private readonly client: QueryClient;

  constructor(client: QueryClient) {
    this.client = client;
  }

  start(): void {
    this.stopped = false;
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    if (this.timer !== null) window.clearTimeout(this.timer);
    this.timer = null;
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = null;
      socket.onclose = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.close();
    }
  }

  private connect(): void {
    if (this.stopped) return;
    useSession.getState().setConnection('connecting');
    const { since, historyBefore } = connectionPlan(this.lastSeq, this.firstOpenedAt);
    let socket: WebSocket;
    try {
      socket = new WebSocket(urls.events(since));
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.socket = socket;
    socket.onopen = () => {
      const reconnected = this.firstOpenedAt !== null;
      if (this.firstOpenedAt === null) this.firstOpenedAt = Date.now();
      this.delay = RECONNECT_MIN_MS;
      useSession.getState().setConnection('open');
      // Resynchronise snapshots that may have changed before the subscription existed or while disconnected.
      for (const key of [qk.jobs, qk.status, qk.mcpCalls, qk.mcpClients, qk.runs, qk.batches]) {
        void this.client.invalidateQueries({ queryKey: key });
      }
      if (reconnected) {
        // A restarted server may have a different run store or image files: revalidate the open run and image.
        const { runId, ref } = useStudio.getState();
        if (runId) void this.client.invalidateQueries({ queryKey: qk.run(runId) });
        if (ref) void this.client.invalidateQueries({ queryKey: qk.metadata(ref) });
      }
    };
    socket.onmessage = (message: MessageEvent) => {
      if (typeof message.data !== 'string') return;
      const event = parseEvent(message.data);
      if (!event || !isNewEvent(event, { seq: this.lastSeq, ts: this.lastTs })) return;
      this.lastSeq = event.seq;
      this.lastTs = event.ts;
      useSession.getState().setLastSeq(event.seq);
      if (historyBefore !== null && Date.parse(event.ts) < historyBefore) return;
      applyEvent(event, this.client);
    };
    socket.onerror = () => {
      socket.close();
    };
    socket.onclose = () => {
      if (this.socket === socket) this.socket = null;
      useSession.getState().setConnection('closed');
      this.scheduleReconnect();
    };
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.timer !== null) return;
    const delay = this.delay;
    this.delay = Math.min(RECONNECT_MAX_MS, this.delay * 2);
    this.timer = window.setTimeout(() => {
      this.timer = null;
      this.connect();
    }, delay);
  }
}

/** Mounts the single event stream for the application lifetime. */
export function useEventBridge(): void {
  const client = useQueryClient();
  useEffect(() => {
    const stream = new EventStream(client);
    stream.start();
    return () => stream.stop();
  }, [client]);
}

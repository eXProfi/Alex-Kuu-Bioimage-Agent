/**
 * Session-only client state fed by the event stream: recent activity,
 * notifications and the event connection status. Not persisted; the server's
 * event replay repopulates it after a reload.
 */

import { create } from 'zustand';
import type { JobLogLine } from '../lib/jobLog';

export type ActivityKind =
  | 'job.created'
  | 'job.succeeded'
  | 'job.failed'
  | 'job.cancelled'
  | 'run.created'
  | 'run.failed'
  | 'mcp.client'
  | 'image.opened'
  | 'batch.finished'
  | 'training.finished'
  | 'registry.changed';

export interface ActivityEntry {
  id: string;
  ts: string;
  kind: ActivityKind;
  /** Translation parameters for the entry's message. */
  params: Record<string, string | number>;
  runId?: string;
  ref?: string;
}

export interface Notification extends ActivityEntry {
  read: boolean;
}

export type ConnectionState = 'connecting' | 'open' | 'closed';

/** A request for the viewer to show a level-0 rectangle; `nonce` makes repeated requests distinct. */
export interface FocusRequest {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  nonce: number;
}

const ACTIVITY_LIMIT = 200;
const NOTIFICATION_LIMIT = 30;
/** Live log lines kept per job, and jobs kept (Segmentation workbench Log). */
const JOB_LOG_LINES = 200;
const JOB_LOG_JOBS = 20;

interface SessionState {
  activity: ActivityEntry[];
  notifications: Notification[];
  connection: ConnectionState;
  lastSeq: number;
  focusRequest: FocusRequest | null;
  paletteOpen: boolean;
  /** Live log lines per job ID, oldest first, derived from job events seen by this page. */
  jobLog: Record<string, JobLogLine[]>;
  /** MCP call shown in the Tool call inspector; null follows the newest tool call. */
  inspectCallId: string | null;
  addActivity: (entry: ActivityEntry, notify: boolean) => void;
  markAllRead: () => void;
  setConnection: (state: ConnectionState) => void;
  setLastSeq: (seq: number) => void;
  requestFocus: (rect: Omit<FocusRequest, 'nonce'>) => void;
  setPaletteOpen: (open: boolean) => void;
  appendJobLog: (jobId: string, lines: JobLogLine[]) => void;
  setInspectCallId: (callId: string | null) => void;
}

export const useSession = create<SessionState>()((set) => ({
  activity: [],
  notifications: [],
  connection: 'connecting',
  lastSeq: 0,
  focusRequest: null,
  paletteOpen: false,
  jobLog: {},
  inspectCallId: null,
  setInspectCallId: (inspectCallId) => set({ inspectCallId }),
  addActivity: (entry, notify) =>
    set((s) => {
      if (s.activity.some((a) => a.id === entry.id)) return {};
      const activity = [entry, ...s.activity]
        .sort((a, b) => (a.ts < b.ts ? 1 : a.ts > b.ts ? -1 : 0))
        .slice(0, ACTIVITY_LIMIT);
      const notifications = notify
        ? [{ ...entry, read: false }, ...s.notifications].slice(0, NOTIFICATION_LIMIT)
        : s.notifications;
      return { activity, notifications };
    }),
  markAllRead: () => set((s) => ({ notifications: s.notifications.map((n) => ({ ...n, read: true })) })),
  setConnection: (connection) => set({ connection }),
  setLastSeq: (lastSeq) => set({ lastSeq }),
  requestFocus: (rect) => set((s) => ({ focusRequest: { ...rect, nonce: (s.focusRequest?.nonce ?? 0) + 1 } })),
  setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
  appendJobLog: (jobId, lines) =>
    set((s) => {
      if (lines.length === 0) return {};
      const merged = [...(s.jobLog[jobId] ?? []), ...lines].slice(-JOB_LOG_LINES);
      const others = Object.keys(s.jobLog).filter((id) => id !== jobId);
      const kept = others.slice(-(JOB_LOG_JOBS - 1));
      const jobLog: Record<string, JobLogLine[]> = {};
      for (const id of kept) jobLog[id] = s.jobLog[id]!;
      jobLog[jobId] = merged;
      return { jobLog };
    }),
}));

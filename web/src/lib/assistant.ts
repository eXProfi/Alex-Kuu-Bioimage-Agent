/**
 * Pure helpers of the Assistant and MCP Console tabs (task_0009): answer text
 * with ungrounded numbers marked, tool-call card summaries, the child run a
 * turn created, byte budgets per call, the error table and per-session last
 * calls of the traffic log.
 */

import type { AssistantTurn, McpBudgets, McpCallRecord, NumberCheck, ToolCallCard } from '../api/types';

/**
 * How a number of the answer is marked: `ungrounded` — no tool argument or
 * result holds it; `question` — only the user's question holds it; `uncited` —
 * grounded, but the answer names no source.
 */
export type NumberMark = 'ungrounded' | 'question' | 'uncited';

export interface AnswerSegment {
  text: string;
  mark?: NumberMark;
}

export function numberMark(n: NumberCheck): NumberMark | null {
  if (!n.grounded) return n.in_question ? 'question' : 'ungrounded';
  return n.cited === false ? 'uncited' : null;
}

/** Splits the answer so marked numbers can be shown; offsets come from the server's check. */
export function answerSegments(answer: string, numbers: readonly NumberCheck[]): AnswerSegment[] {
  const marks = numbers
    .map((n) => ({ n, mark: numberMark(n) }))
    .filter(({ n, mark }) => mark !== null && n.start >= 0 && n.end <= answer.length && n.start < n.end)
    .sort((a, b) => a.n.start - b.n.start);
  const segments: AnswerSegment[] = [];
  let at = 0;
  for (const { n, mark } of marks) {
    if (n.start < at || mark === null) continue;
    if (n.start > at) segments.push({ text: answer.slice(at, n.start) });
    segments.push({ text: answer.slice(n.start, n.end), mark });
    at = n.end;
  }
  if (at < answer.length || segments.length === 0) segments.push({ text: answer.slice(at) });
  return segments;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

function text(value: unknown): string {
  if (value === null || value === undefined) return '—';
  return typeof value === 'string' ? value : JSON.stringify(value);
}

/** Translation key and parameters of a card's one-line summary. */
export type CardSummaryKey = `assistant.summary.${'error' | 'overview' | 'inspect' | 'segment' | 'job' | 'jobObjects' | 'measurements'}`;

export interface CardSummary {
  key: CardSummaryKey;
  params: Record<string, string | number>;
}

export function cardSummary(card: ToolCallCard): CardSummary | null {
  if (card.state === 'running') return null;
  if (card.error) return { key: 'assistant.summary.error', params: { code: card.error.code, message: card.error.message } };
  const r = record(card.result);
  if (!r) return null;
  switch (card.tool) {
    case 'overview':
      return { key: 'assistant.summary.overview', params: { runs: Array.isArray(r.recent_runs) ? r.recent_runs.length : 0 } };
    case 'inspect_image': {
      const pixel = record(r.pixel_size);
      const channels = Array.isArray(r.channels) ? r.channels.length : 0;
      return { key: 'assistant.summary.inspect', params: { channels, z: text(r.size_z), pixel: text(pixel?.x) } };
    }
    case 'segment':
      return { key: 'assistant.summary.segment', params: { job: text(r.job_id), run: text(r.run_id) } };
    case 'job':
      return {
        key: r.object_count !== undefined && r.object_count !== null ? 'assistant.summary.jobObjects' : 'assistant.summary.job',
        params: { state: text(r.state), stage: text(r.stage), objects: text(r.object_count) },
      };
    case 'measurements':
      return {
        key: 'assistant.summary.measurements',
        params: { matched: text(r.matched), total: text(r.total), filter: r.filter ? text(r.filter) : '—' },
      };
    default:
      return null;
  }
}

/** The run a turn created as a child of another run (segment with `parent_run`). */
export function childRun(turn: AssistantTurn): { runId: string; parent: string } | null {
  for (const card of turn.tool_calls) {
    if (card.tool !== 'segment' || card.state !== 'ok') continue;
    const parent = card.arguments.parent_run;
    const runId = record(card.result)?.run_id;
    if (typeof parent === 'string' && typeof runId === 'string') return { runId, parent };
  }
  return null;
}

/**
 * Byte budget of one recorded response (specification "Byte budgets"), or
 * null when the wire message has none: a `resources/read` carries a manifest,
 * a CSV (bounded by its own size cap) or an overlay PNG whose budget the server
 * applies to the PNG bytes before base64, so its wire size is not comparable.
 */
export function budgetFor(call: Pick<McpCallRecord, 'method' | 'tool'>, budgets: McpBudgets): number | null {
  if (call.method === 'initialize') return budgets.initialize;
  if (call.method === 'tools/list') return budgets.tools_list;
  if (call.method === 'tools/call' && call.tool === 'overview') return budgets.overview;
  if (call.method === 'tools/call' && (call.tool === 'inspect_image' || call.tool === 'compare_runs')) return budgets.inspect_image;
  if (call.method === 'resources/read') return null;
  return budgets.result;
}

/**
 * Top and tick step (KB) of the byte budget chart's value axis: 0–20 in steps
 * of 4, so the 16 KB budget line sits on a tick; above that a 1-2-5 step.
 */
export function budgetAxis(peakKib: number): { min: number; max: number; interval: number } {
  if (!(peakKib > 20)) return { min: 0, max: 20, interval: 4 };
  const raw = peakKib / 5;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? 10 * power;
  return { min: 0, max: step * Math.ceil(peakKib / step), interval: step };
}

/** What a note the server sent back to the model asked for (`AssistantTurn.checks`; fixed English prefixes). */
export type CheckKind = 'unmeasured' | 'sources' | 'again';

export function checkKind(note: string): CheckKind {
  if (note.startsWith('Your last reply had no answer text')) return 'again';
  if (note.startsWith('Check:') && note.includes('no Sources line')) return 'sources';
  return 'unmeasured';
}

/** CLI command that runs the same App operation as an MCP tool. */
export const CLI_EQUIVALENT: Readonly<Record<string, string>> = {
  overview: 'bia overview',
  find_images: 'bia find QUERY',
  inspect_image: 'bia inspect REF',
  segment: 'bia segment REF',
  job: 'bia jobs',
  measurements: 'bia show RUN_ID --filter EXPR',
  segment_batch: 'bia batch',
  compare_runs: 'bia compare RUN_A RUN_B',
};

export interface ErrorRow {
  code: string;
  message: string;
  recovery: string;
  count: number;
  lastTs: string;
  tool: string;
  client: string;
}

/** Failed calls grouped by code and message, most recent first. */
export function errorRows(calls: readonly McpCallRecord[]): ErrorRow[] {
  const rows = new Map<string, ErrorRow>();
  for (const call of calls) {
    if (call.ok) continue;
    const code = call.error_code ?? 'ERROR';
    const message = call.error_message ?? '';
    const key = `${code}\u0000${message}`;
    const row = rows.get(key);
    if (row) {
      row.count += 1;
      if (call.ts > row.lastTs) Object.assign(row, { lastTs: call.ts, tool: call.tool ?? call.method, client: call.client ?? '—' });
    } else {
      rows.set(key, { code, message, recovery: call.recovery ?? '', count: 1, lastTs: call.ts, tool: call.tool ?? call.method, client: call.client ?? '—' });
    }
  }
  return [...rows.values()].sort((a, b) => (a.lastTs < b.lastTs ? 1 : a.lastTs > b.lastTs ? -1 : 0));
}

/** Newest recorded call of each MCP session. */
export function lastCallBySession(calls: readonly McpCallRecord[]): Map<string, McpCallRecord> {
  const last = new Map<string, McpCallRecord>();
  for (const call of calls) {
    if (!call.session_id) continue;
    const seen = last.get(call.session_id);
    if (!seen || call.ts > seen.ts) last.set(call.session_id, call);
  }
  return last;
}

/**
 * A JSON-RPC message for reading: indented, with each tool result's
 * `content[].text` that holds JSON shown as that JSON (byte sizes still count
 * the message as sent). Other text is returned unchanged.
 */
export function prettyMcpJson(value: string): string {
  let message: unknown;
  try {
    message = JSON.parse(value);
  } catch {
    return value;
  }
  const content = (message as { result?: { content?: unknown } } | null)?.result?.content;
  if (Array.isArray(content)) {
    for (const block of content as Array<Record<string, unknown>>) {
      if (block?.type !== 'text' || typeof block.text !== 'string') continue;
      try {
        block.text = JSON.parse(block.text) as unknown;
      } catch {
        // plain text stays a string
      }
    }
  }
  return JSON.stringify(message, null, 2);
}

export function prettyJson(value: string): string {
  try {
    return JSON.stringify(JSON.parse(value), null, 2);
  } catch {
    return value;
  }
}

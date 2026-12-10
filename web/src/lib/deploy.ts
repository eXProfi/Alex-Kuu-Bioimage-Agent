/**
 * Pure helpers of the Deploy & CI tab (task_0008): sparkline geometry, scales,
 * CI stage tones, run-store shares and the compact JSON shown per log line.
 */

import type { CiJob, CiRun, LogRecord, StoreUsage } from '../api/types';

export const GIB = 1024 ** 3;
export const MIB = 1024 ** 2;

/** The newest measured value of a series (null samples are gaps, not zeros). */
export function latest(values: readonly (number | null)[]): number | null {
  for (let i = values.length - 1; i >= 0; i -= 1) {
    const v = values[i];
    if (v != null && Number.isFinite(v)) return v;
  }
  return null;
}

/** 1, 2 or 5 times a power of ten, at least `value` (and at least `floor`). */
export function niceCeiling(value: number, floor = 1): number {
  const target = Math.max(value, floor);
  if (!Number.isFinite(target) || target <= 0) return floor;
  const power = 10 ** Math.floor(Math.log10(target));
  for (const step of [1, 2, 5, 10]) {
    if (step * power >= target) return step * power;
  }
  return 10 * power;
}

/** Upper bound of a series' axis: a fixed `max` (percent, total memory) or the nice ceiling of its peak. */
export function axisMax(values: readonly (number | null)[], fixed?: number | null, floor = 1): number {
  if (fixed != null && fixed > 0) return fixed;
  let peak = 0;
  for (const v of values) if (v != null && Number.isFinite(v) && v > peak) peak = v;
  return niceCeiling(peak, floor);
}

/**
 * SVG path (viewBox `0 0 width height`) through the series, scaled to `[0, max]`.
 * A null sample breaks the line, so a gap is never drawn as zero.
 */
export function sparkPath(values: readonly (number | null)[], max: number, width = 100, height = 30): string {
  if (values.length === 0 || max <= 0) return '';
  const step = values.length > 1 ? width / (values.length - 1) : 0;
  let path = '';
  let pen = false;
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      pen = false;
      return;
    }
    const x = values.length > 1 ? i * step : width;
    const y = height - (Math.min(Math.max(v, 0), max) / max) * height;
    path += `${pen ? 'L' : 'M'}${round(x)} ${round(y)}`;
    pen = true;
  });
  return path;
}

/** Closed area under the line segments of {@link sparkPath} (one polygon per unbroken run). */
export function sparkArea(values: readonly (number | null)[], max: number, width = 100, height = 30): string {
  const runs: [number, number][][] = [];
  let current: [number, number][] = [];
  const step = values.length > 1 ? width / (values.length - 1) : 0;
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v) || max <= 0) {
      if (current.length) runs.push(current);
      current = [];
      return;
    }
    current.push([values.length > 1 ? i * step : width, height - (Math.min(Math.max(v, 0), max) / max) * height]);
  });
  if (current.length) runs.push(current);
  return runs
    .filter((r) => r.length > 1)
    .map((r) => `M${round(r[0]![0])} ${height}` + r.map(([x, y]) => `L${round(x)} ${round(y)}`).join('') + `L${round(r[r.length - 1]![0])} ${height}Z`)
    .join('');
}

function round(v: number): number {
  return Math.round(v * 100) / 100;
}

/** Element-wise sum of two series; null only where both are null. */
export function sumSeries(a: readonly (number | null)[], b: readonly (number | null)[]): (number | null)[] {
  return a.map((v, i) => {
    const w = b[i] ?? null;
    if (v == null && w == null) return null;
    return (v ?? 0) + (w ?? 0);
  });
}

export function scaleSeries(values: readonly (number | null)[], divisor: number): (number | null)[] {
  return values.map((v) => (v == null ? null : v / divisor));
}

export type Tone = 'green' | 'magenta' | 'amber' | 'violet' | 'dim';

/** Tone of a GitHub job or run: success green, failure magenta, running violet, skipped/cancelled dim. */
export function ciTone(item: Pick<CiJob, 'status' | 'conclusion'>): Tone {
  if (item.status !== 'completed') return item.status === 'queued' || item.status === 'waiting' ? 'amber' : 'violet';
  switch (item.conclusion) {
    case 'success':
      return 'green';
    case 'failure':
    case 'timed_out':
    case 'startup_failure':
      return 'magenta';
    case 'cancelled':
    case 'skipped':
    case 'neutral':
      return 'dim';
    default:
      return 'amber';
  }
}

/** Matrix legs of one job (`test (ubuntu-latest)`, `test (windows-latest)`) become one stage. */
export interface CiStage {
  name: string;
  legs: string[];
  tone: Tone;
  duration_s: number | null;
  url: string | null;
}

const TONE_RANK: Record<Tone, number> = { magenta: 4, violet: 3, amber: 2, green: 1, dim: 0 };

export function ciStages(run: Pick<CiRun, 'jobs'>): CiStage[] {
  const stages = new Map<string, CiStage>();
  for (const job of run.jobs) {
    const match = /^(.*?) \((.*)\)$/.exec(job.name);
    const name = match ? match[1]! : job.name;
    const tone = ciTone(job);
    const stage = stages.get(name);
    if (!stage) {
      stages.set(name, { name, legs: match ? [match[2]!] : [], tone, duration_s: job.duration_s ?? null, url: job.html_url ?? null });
      continue;
    }
    if (match) stage.legs.push(match[2]!);
    if (TONE_RANK[tone] > TONE_RANK[stage.tone]) stage.tone = tone;
    if (job.duration_s != null) stage.duration_s = Math.max(stage.duration_s ?? 0, job.duration_s);
  }
  return [...stages.values()];
}

/** Shares of the run store for the stacked bar, in percent of the disk. */
export function storeShares(usage: StoreUsage): { runs: number; logs: number; other: number; used: number } {
  const total = usage.disk_total_bytes > 0 ? usage.disk_total_bytes : 1;
  const pct = (v: number) => Math.min(100, (100 * v) / total);
  return { runs: pct(usage.runs_bytes), logs: pct(usage.logs_bytes), other: pct(usage.other_bytes), used: pct(usage.disk_total_bytes - usage.disk_free_bytes) };
}

/** The log line as the concept shows it: `{"t":"HH:MM:SS","msg":"…",…fields}`. */
export function logLine(record: LogRecord): string {
  const time = record.ts.length >= 19 ? record.ts.slice(11, 19) : record.ts;
  const { exc, stack, ...fields } = record.fields as Record<string, unknown> & { exc?: unknown; stack?: unknown };
  void exc;
  void stack;
  return JSON.stringify({ t: time, msg: record.message, logger: record.logger, ...fields });
}

export function levelTone(level: LogRecord['level']): Tone {
  if (level === 'ERROR' || level === 'CRITICAL') return 'magenta';
  if (level === 'WARNING') return 'amber';
  if (level === 'DEBUG') return 'dim';
  return 'green';
}

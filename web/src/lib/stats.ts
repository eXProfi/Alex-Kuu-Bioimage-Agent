/**
 * Small numeric helpers for the measurement charts and KPI tiles.
 */

export function finiteValues(values: Iterable<number | null | undefined>): number[] {
  const out: number[] = [];
  for (const v of values) if (typeof v === 'number' && Number.isFinite(v)) out.push(v);
  return out;
}

export function median(values: readonly number[]): number | null {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = sorted.length >> 1;
  return sorted.length % 2 === 1 ? (sorted[mid] as number) : ((sorted[mid - 1] as number) + (sorted[mid] as number)) / 2;
}

export function mean(values: readonly number[]): number | null {
  if (values.length === 0) return null;
  let sum = 0;
  for (const v of values) sum += v;
  return sum / values.length;
}

export interface Binned {
  /** Bin edges, counts.length + 1 values. */
  edges: number[];
  counts: number[];
}

/**
 * Equal-width histogram with `binCount` bins over [min, max]. The last bin is
 * closed on the right. Constant input gives one bin of width 1 centred on the value.
 */
export function binValues(values: readonly number[], binCount: number): Binned {
  const finite = finiteValues(values);
  if (finite.length === 0 || !(binCount >= 1)) return { edges: [], counts: [] };
  let lo = Infinity;
  let hi = -Infinity;
  for (const v of finite) {
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  if (hi === lo) return { edges: [lo - 0.5, lo + 0.5], counts: [finite.length] };
  const n = Math.max(1, Math.floor(binCount));
  const width = (hi - lo) / n;
  const edges = Array.from({ length: n + 1 }, (_, i) => (i === n ? hi : lo + i * width));
  const counts = new Array<number>(n).fill(0);
  for (const v of finite) {
    const idx = Math.min(n - 1, Math.floor((v - lo) / width));
    counts[idx] = (counts[idx] ?? 0) + 1;
  }
  return { edges, counts };
}

/** Index of the bin containing `value`, or -1 when outside the edges. */
export function binIndex(edges: readonly number[], value: number): number {
  if (edges.length < 2 || !Number.isFinite(value)) return -1;
  const first = edges[0] as number;
  const last = edges[edges.length - 1] as number;
  if (value < first || value > last) return -1;
  for (let i = 0; i < edges.length - 1; i += 1) {
    if (value < (edges[i + 1] as number)) return i;
  }
  return edges.length - 2;
}

/** Sturges-like bin count bounded to a readable range. */
export function suggestedBinCount(n: number): number {
  if (n <= 1) return 1;
  return Math.min(40, Math.max(8, Math.ceil(Math.log2(n) + 1) * 2));
}

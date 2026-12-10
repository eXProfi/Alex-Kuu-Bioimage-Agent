/**
 * Pure helpers of the Evaluation tab: engine order and colours, the per-image
 * F1 heatmap matrix and its colour scale, and the MLflow table rows.
 */

import type { EngineName, EvalReport, ImageEvaluation, SegmentationParams, TrackingRun, TrackingStatus } from '../api/types';
import { keyParams } from './provenance';

export const ENGINE_ORDER: readonly EngineName[] = ['baseline', 'cellpose', 'bioimageio'];

/** Series colours of the concept: baseline amber, Cellpose cyan, bioimage.io magenta. */
export const ENGINE_COLORS: Record<EngineName, string> = {
  baseline: '#ffb020',
  cellpose: '#22d3ee',
  bioimageio: '#ff3ea5',
};

export interface HeatmapRow {
  engine: EngineName;
  cells: (ImageEvaluation | null)[];
  mean: number | null;
}

export interface Heatmap {
  images: string[];
  rows: HeatmapRow[];
}

/** Engines × images matrix of per-image scores; images in report order, missing cells null. */
export function heatmap(report: EvalReport): Heatmap {
  const images: string[] = [];
  for (const item of report.images) if (!images.includes(item.image)) images.push(item.image);
  const engines = ENGINE_ORDER.filter((e) => report.engines.some((x) => x.engine === e));
  const rows = engines.map((engine) => {
    const cells = images.map((image) => report.images.find((i) => i.engine === engine && i.image === image) ?? null);
    const values = cells.map((c) => c?.f1_at_50).filter((v): v is number => v != null);
    const mean = values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
    return { engine, cells, mean };
  });
  return { images, rows };
}

/**
 * Background of a heatmap cell: amber (low) through violet to green (high)
 * over the F1 range `[low, 1]`, with alpha high enough for readable text.
 */
export function f1Color(value: number | null | undefined, low = 0.5): string {
  if (value == null || !Number.isFinite(value)) return 'transparent';
  const t = Math.min(1, Math.max(0, (value - low) / (1 - low)));
  const stops: [number, number, number][] = [
    [255, 176, 32],
    [139, 92, 246],
    [34, 197, 94],
  ];
  const scaled = t * (stops.length - 1);
  const i = Math.min(stops.length - 2, Math.floor(scaled));
  const f = scaled - i;
  const [a, b] = [stops[i] as [number, number, number], stops[i + 1] as [number, number, number]];
  const mix = a.map((v, k) => Math.round(v + (b[k] as number - v) * f));
  return `rgba(${mix[0]}, ${mix[1]}, ${mix[2]}, 0.38)`;
}

/** Short label of an image name for column headers (BBBC039 names share a long prefix). */
export function shortImageName(name: string): string {
  const match = /_([A-P]\d{2})_(s\d+)/i.exec(name);
  return match ? `${match[1]} ${match[2]}` : name.length > 10 ? `…${name.slice(-9)}` : name;
}

export interface TrackingRow {
  mlflowRunId: string;
  label: string;
  runId: string | null;
  kind: TrackingRun['kind'];
  f1: number | null;
  ap: number | null;
  params: string;
}

/**
 * Segmentation parameters of an MLflow run, rebuilt from its `params.*` values
 * (MLflow stores strings; an automatic value is the empty string). Null when the
 * run carries no engine (evaluation runs).
 */
export function trackedParams(params: Record<string, string>): SegmentationParams | null {
  const value = (key: string) => params[`params.${key}`];
  const engine = value('engine');
  if (engine !== 'baseline' && engine !== 'cellpose' && engine !== 'bioimageio') return null;
  const num = (key: string) => {
    const raw = value(key);
    return raw == null || raw === '' ? null : Number(raw);
  };
  return {
    engine,
    model: value('model') ?? '',
    diameter_px: num('diameter_px'),
    flow_threshold: num('flow_threshold') ?? 0.4,
    cellprob_threshold: num('cellprob_threshold') ?? 0,
    min_size_px: num('min_size_px') ?? 15,
    norm_low: num('norm_low') ?? 1,
    norm_high: num('norm_high') ?? 99.8,
    tile_overlap: num('tile_overlap') ?? 0.1,
    device: (value('device') as SegmentationParams['device'] | undefined) ?? 'cpu',
  };
}

/** Rows of the MLflow experiment table: runs with their F1/AP once evaluated, evaluations with the candidate engine. */
export function trackingRows(status: TrackingStatus, candidate: EngineName = 'cellpose'): TrackingRow[] {
  return status.runs.map((run) => {
    const metric = (name: string) => run.metrics[name] ?? run.metrics[`${candidate}.${name}`] ?? null;
    const tracked = trackedParams(run.params);
    const params = tracked ? keyParams(tracked) : '';
    return {
      mlflowRunId: run.mlflow_run_id,
      label: run.name ?? run.mlflow_run_id,
      runId: run.run_id ?? null,
      kind: run.kind,
      f1: metric('f1_iou50'),
      ap: metric('ap_iou50'),
      params,
    };
  });
}

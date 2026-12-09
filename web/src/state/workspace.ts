/**
 * Derived view of the current image workspace: metadata, plane, display
 * channels with resolved ranges, the open run and its units. Combines the
 * persisted presentation state with server data; owns no state itself.
 */

import { useMemo } from 'react';
import { useHistograms, useMetadata, useRun, type HistogramPlane } from '../api/queries';
import type { ChannelRender, Histogram, ImageMetadata, RunManifest } from '../api/types';
import { histogramLevel, planeForRun, runMatchesPlane, sanitizePlane, type PlaneState } from '../lib/plane';
import { type ChannelDisplay, useStudio } from './studio';

/** Most channels composed into one viewer tile. */
export const MAX_VISIBLE_CHANNELS = 6;

export interface ResolvedChannel {
  index: number;
  name: string;
  color: string;
  visible: boolean;
  /** Effective display range, or null while unknown. */
  low: number | null;
  high: number | null;
  /** True while the range follows the histogram percentiles. */
  auto: boolean;
  histogram: Histogram | null;
}

export function dtypeRange(dtype: string): [number, number] {
  const d = dtype.toLowerCase();
  if (d.includes('uint8') || d === 'u1' || d === '|u1') return [0, 255];
  if (d.includes('int8')) return [-128, 127];
  if (d.includes('uint16') || d.includes('u2')) return [0, 65535];
  if (d.includes('int16') || d.includes('i2')) return [-32768, 32767];
  if (d.includes('uint32') || d.includes('u4')) return [0, 4294967295];
  return [0, 1];
}

/**
 * Initial display of one channel. Up to four channels with distinct colours open as
 * the composite their metadata describes; otherwise (more channels, or repeated
 * colours such as all-white OME-Zarr defaults, which add up to a washed-out grey)
 * only the analysis channel is shown and the others stay one click away.
 */
export function defaultChannelDisplay(meta: ImageMetadata, index: number, analysisChannel: number): ChannelDisplay {
  const info = meta.channels.find((c) => c.index === index);
  const colors = meta.channels.map((c) => c.color.toUpperCase());
  const composite = meta.size_c <= 4 && new Set(colors).size === colors.length;
  const visible = composite || index === analysisChannel;
  return { visible, color: info?.color ?? '#FFFFFF', low: null, high: null };
}

function orderedRange(low: number, high: number): [number, number] {
  if (high > low) return [low, high];
  return [low, low + Math.max(1e-6, Math.abs(low) * 1e-6)];
}

export interface Workspace {
  ref: string | null;
  meta: ImageMetadata | null;
  metaError: unknown;
  metaLoading: boolean;
  plane: PlaneState | null;
  histogramLevel: number;
  channels: ResolvedChannel[];
  /** Channels for tile requests, or null while a range is still loading (keep the current tiles). */
  renderChannels: ChannelRender[] | null;
  analysisHistogram: { data: Histogram | null; error: unknown; loading: boolean };
  runId: string | null;
  run: RunManifest | null;
  runError: unknown;
  /** Succeeded run of the displayed image: its objects, measurements and details are available. */
  labelRunId: string | null;
  /** The same run when its labels belong to the displayed plane, so the viewer can draw and pick them. */
  overlayRunId: string | null;
  /** Plane of the open run when the displayed plane differs from it (its labels are hidden meanwhile). */
  runPlane: PlaneState | null;
  unitsAvailable: boolean;
  /** Level-0 micrometres per pixel for the scale bar. */
  umPerPixel: number | null;
}

export function useWorkspace(): Workspace {
  const ref = useStudio((s) => s.ref);
  const storedPlane = useStudio((s) => s.plane);
  const runId = useStudio((s) => s.runId);
  const display = useStudio((s) => s.display);

  const metaQuery = useMetadata(ref);
  const meta = metaQuery.data ?? null;
  const plane = useMemo(() => (meta ? sanitizePlane(storedPlane, meta) : null), [meta, storedPlane]);
  const level = meta ? histogramLevel(meta.levels) : 0;

  const displayFor = useMemo(() => {
    const own = display && meta && display.ref === meta.ref ? display.channels : {};
    return (index: number): ChannelDisplay => {
      const base = meta && plane ? defaultChannelDisplay(meta, index, plane.c) : { visible: false, color: '#FFFFFF', low: null, high: null };
      return { ...base, ...own[String(index)] };
    };
  }, [display, meta, plane]);

  const visibleIndices = useMemo(() => {
    if (!meta) return [];
    return [...meta.channels]
      .sort((a, b) => a.index - b.index)
      .filter((c) => displayFor(c.index).visible)
      .slice(0, MAX_VISIBLE_CHANNELS)
      .map((c) => c.index);
  }, [meta, displayFor]);

  const histPlanes: HistogramPlane[] = useMemo(() => {
    if (!plane) return [];
    const indices = Array.from(new Set([plane.c, ...visibleIndices]));
    return indices.map((c) => ({ t: plane.t, c, z: plane.z, level }));
  }, [plane, visibleIndices, level]);

  const histQueries = useHistograms(ref, histPlanes);

  // Derived per render: a handful of channels, cheaper than tracking query identities.
  const histState = new Map<number, { data: Histogram | null; placeholder: boolean; error: unknown; loading: boolean }>();
  histPlanes.forEach((p, i) => {
    const q = histQueries[i];
    histState.set(p.c, {
      data: q?.data ?? null,
      placeholder: Boolean(q?.isPlaceholderData),
      error: q?.error ?? null,
      loading: Boolean(q?.isPending || q?.isPlaceholderData),
    });
  });

  const channels: ResolvedChannel[] = !meta
    ? []
    : (() => {
    const [dLow, dHigh] = dtypeRange(meta.dtype);
    return [...meta.channels]
      .sort((a, b) => a.index - b.index)
      .map((info) => {
        const d = displayFor(info.index);
        const h = histState.get(info.index);
        const hist = h?.data ?? null;
        const manual = d.low !== null && d.high !== null;
        let low: number | null = null;
        let high: number | null = null;
        if (manual) {
          [low, high] = orderedRange(d.low as number, d.high as number);
        } else if (hist) {
          [low, high] = orderedRange(hist.p1, hist.p99_8);
        } else if (h && h.error && info.window) {
          [low, high] = orderedRange(info.window[0], info.window[1]);
        } else if (h && h.error) {
          [low, high] = [dLow, dHigh];
        }
        return {
          index: info.index,
          name: info.name,
          color: d.color,
          visible: visibleIndices.includes(info.index),
          low,
          high,
          auto: !manual,
          histogram: hist,
        };
      });
  })();

  const visibleChannels = channels.filter((c) => c.visible);
  const rangesPending = visibleChannels.some((c) => {
    if (c.low === null || c.high === null) return true;
    return c.auto && Boolean(histState.get(c.index)?.placeholder);
  });
  const renderChannels: ChannelRender[] | null = rangesPending
    ? null
    : visibleChannels.map((c) => ({ index: c.index, color: c.color, low: c.low as number, high: c.high as number }));

  const analysisHist = plane ? histState.get(plane.c) : undefined;

  const runQuery = useRun(runId);
  const run = runQuery.data && runQuery.data.run_id === runId ? runQuery.data : null;
  // Labels are shown only once the manifest proves they belong to this image and plane; a failed run has none.
  const runOnImage = run !== null && run.status === 'succeeded' && meta !== null && run.input.ref === meta.ref;
  const labelRunId = runOnImage ? run.run_id : null;
  const runPlane = runOnImage && meta && plane && !runMatchesPlane(run.input, plane) ? planeForRun(run.input, plane, meta) : null;
  const overlayRunId = runOnImage && runPlane === null ? run.run_id : null;

  const unitsAvailable = run ? run.input.pixel_size != null : meta?.pixel_size != null;

  return {
    ref,
    meta,
    metaError: metaQuery.error,
    metaLoading: metaQuery.isPending && ref !== null,
    plane,
    histogramLevel: level,
    channels,
    renderChannels,
    analysisHistogram: {
      data: analysisHist?.data ?? null,
      error: analysisHist?.error ?? null,
      loading: analysisHist?.loading ?? false,
    },
    runId,
    run,
    runError: runQuery.error,
    labelRunId,
    overlayRunId,
    runPlane,
    unitsAvailable,
    umPerPixel: meta?.pixel_size?.x ?? null,
  };
}

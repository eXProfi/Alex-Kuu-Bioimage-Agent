/**
 * Thin Apache ECharts host. One chart instance per mount; option changes are
 * merged into the existing instance (no remount, no blank frame); the chart
 * follows its container size. With `brush`, dragging selects a range
 * (`lineX`) or a rectangle (`rect`) in data coordinates and reports it once
 * through `onBrushEnd`; the drawn brush is then cleared.
 */

import {
  BarChart,
  BoxplotChart,
  LineChart,
  PieChart,
  ScatterChart,
  type BarSeriesOption,
  type BoxplotSeriesOption,
  type LineSeriesOption,
  type PieSeriesOption,
  type ScatterSeriesOption,
} from 'echarts/charts';
import {
  BrushComponent,
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
  type BrushComponentOption,
  type GridComponentOption,
  type MarkLineComponentOption,
  type TooltipComponentOption,
} from 'echarts/components';
import { type ComposeOption, type ECElementEvent, type EChartsType, init, use as registerEChartsModules } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useEffect, useEffectEvent, useRef } from 'react';

registerEChartsModules([BarChart, BoxplotChart, LineChart, PieChart, ScatterChart, GridComponent, TooltipComponent, MarkLineComponent, BrushComponent, CanvasRenderer]);

export type ChartOption = ComposeOption<
  | BarSeriesOption
  | BoxplotSeriesOption
  | LineSeriesOption
  | PieSeriesOption
  | ScatterSeriesOption
  | GridComponentOption
  | BrushComponentOption
  | TooltipComponentOption
  | MarkLineComponentOption
>;

/** Shared visual tokens for charts (palette and density from the specification). */
export const CHART = {
  text: '#9fb0cc',
  axis: '#1d3a6b',
  split: 'rgba(29, 58, 107, 0.45)',
  cyan: '#22d3ee',
  magenta: '#ff3ea5',
  amber: '#ffb020',
  violet: '#8b5cf6',
  green: '#22c55e',
  font: 'Inter, "Segoe UI", system-ui, sans-serif',
  mono: '"JetBrains Mono", Consolas, monospace',
} as const;

/** Shared axis styling; with a locale, value-axis labels use that locale's number format. */
export function axisStyle(locale?: string) {
  const format = locale ? new Intl.NumberFormat(locale, { maximumFractionDigits: 2 }) : null;
  return {
    axisLine: { lineStyle: { color: CHART.axis } },
    axisTick: { lineStyle: { color: CHART.axis } },
    axisLabel: {
      color: CHART.text,
      fontSize: 10,
      fontFamily: CHART.font,
      ...(format ? { formatter: (value: number) => format.format(value) } : {}),
    },
    splitLine: { lineStyle: { color: CHART.split } },
    nameTextStyle: { color: CHART.text, fontSize: 10, fontFamily: CHART.font },
  };
}

/** Axis styling for category axes, whose labels are the category names themselves. */
export function categoryAxisStyle() {
  const {
    axisLabel: { color, fontSize, fontFamily },
    ...rest
  } = axisStyle();
  return { ...rest, axisLabel: { color, fontSize, fontFamily } };
}

/** A brushed range in data coordinates: `x` always, `y` for rectangles. */
export interface BrushRange {
  x: [number, number];
  y?: [number, number];
}

export type BrushType = 'lineX' | 'rect';

interface EChartProps {
  option: ChartOption;
  label: string;
  className?: string;
  onClick?: (event: ECElementEvent) => void;
  /** Active brush tool; the option must declare `brush` with the axes it applies to. */
  brush?: BrushType | null;
  onBrushEnd?: (range: BrushRange) => void;
}

interface BrushEndEvent {
  areas?: { brushType?: string; coordRange?: unknown }[];
}

function pair(value: unknown): [number, number] | null {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const [a, b] = value as unknown[];
  return typeof a === 'number' && typeof b === 'number' && Number.isFinite(a) && Number.isFinite(b) ? [Math.min(a, b), Math.max(a, b)] : null;
}

/** The data range of a `brushEnd` event, or null when nothing was brushed. */
export function brushRange(event: unknown): BrushRange | null {
  const area = (event as BrushEndEvent | null)?.areas?.[0];
  if (!area) return null;
  const range = area.coordRange;
  if (area.brushType === 'rect' && Array.isArray(range)) {
    const x = pair(range[0]);
    const y = pair(range[1]);
    return x && y ? { x, y } : null;
  }
  const x = pair(range);
  return x ? { x } : null;
}

export function EChart({ option, label, className, onClick, brush = null, onBrushEnd }: EChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  // Reads the latest handlers without re-creating the chart instance.
  const handleClick = useEffectEvent((event: ECElementEvent) => onClick?.(event));
  const handleBrushEnd = useEffectEvent((event: unknown) => {
    const range = brushRange(event);
    chart.current?.dispatchAction({ type: 'brush', areas: [] });
    if (range) onBrushEnd?.(range);
  });

  useEffect(() => {
    if (!host.current) return;
    const instance = init(host.current, undefined, { renderer: 'canvas' });
    chart.current = instance;
    instance.on('click', (e) => handleClick(e as ECElementEvent));
    instance.on('brushEnd', (e) => handleBrushEnd(e));
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    const instance = chart.current;
    if (!instance) return;
    instance.setOption(option, { replaceMerge: ['series'] });
    // The brush cursor belongs to the option's brush component; take it again after each update.
    if (option.brush === undefined) return;
    instance.dispatchAction({ type: 'takeGlobalCursor', key: 'brush', brushOption: brush ? { brushType: brush, brushMode: 'single' } : { brushType: false } });
  }, [option, brush]);

  return <div ref={host} className={`echart${className ? ` ${className}` : ''}`} role="img" aria-label={label} />;
}

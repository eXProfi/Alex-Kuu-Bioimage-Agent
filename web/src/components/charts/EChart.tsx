/**
 * Thin Apache ECharts host. One chart instance per mount; option changes are
 * merged into the existing instance (no remount, no blank frame); the chart
 * follows its container size.
 */

import {
  BarChart,
  BoxplotChart,
  LineChart,
  ScatterChart,
  type BarSeriesOption,
  type BoxplotSeriesOption,
  type LineSeriesOption,
  type ScatterSeriesOption,
} from 'echarts/charts';
import {
  GridComponent,
  MarkLineComponent,
  TooltipComponent,
  type GridComponentOption,
  type MarkLineComponentOption,
  type TooltipComponentOption,
} from 'echarts/components';
import { type ComposeOption, type ECElementEvent, type EChartsType, init, use as registerEChartsModules } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useEffect, useEffectEvent, useRef } from 'react';

registerEChartsModules([BarChart, BoxplotChart, LineChart, ScatterChart, GridComponent, TooltipComponent, MarkLineComponent, CanvasRenderer]);

export type ChartOption = ComposeOption<
  | BarSeriesOption
  | BoxplotSeriesOption
  | LineSeriesOption
  | ScatterSeriesOption
  | GridComponentOption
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

interface EChartProps {
  option: ChartOption;
  label: string;
  className?: string;
  onClick?: (event: ECElementEvent) => void;
}

export function EChart({ option, label, className, onClick }: EChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const chart = useRef<EChartsType | null>(null);
  // Reads the latest onClick without re-creating the chart instance.
  const handleClick = useEffectEvent((event: ECElementEvent) => onClick?.(event));

  useEffect(() => {
    if (!host.current) return;
    const instance = init(host.current, undefined, { renderer: 'canvas' });
    chart.current = instance;
    instance.on('click', (e) => handleClick(e as ECElementEvent));
    const observer = new ResizeObserver(() => instance.resize());
    observer.observe(host.current);
    return () => {
      observer.disconnect();
      instance.dispose();
      chart.current = null;
    };
  }, []);

  useEffect(() => {
    chart.current?.setOption(option, { replaceMerge: ['series'], lazyUpdate: true });
  }, [option]);

  return <div ref={host} className={`echart${className ? ` ${className}` : ''}`} role="img" aria-label={label} />;
}

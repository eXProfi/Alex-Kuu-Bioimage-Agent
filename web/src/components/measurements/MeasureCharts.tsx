/**
 * Charts of the Measurements tab, drawn from the server summary: histogram of
 * one column (all objects grey, matching objects magenta, median and selected
 * objects marked) and a scatter of a matching-object sample with the selected
 * objects highlighted. Selection arrives as primitive keys so the options only
 * change when the shown values do.
 */

import type { ECElementEvent } from 'echarts/core';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { MeasurementSummary } from '../../api/types';
import { formatMeasure } from '../../lib/format';
import { columnKey } from '../../lib/measureTable';
import { type BrushRange, CHART, EChart, axisStyle, type ChartOption } from '../charts/EChart';

const TOOLTIP = { backgroundColor: '#0c1328', borderColor: '#1d3a6b', textStyle: { color: '#e6edf7', fontSize: 11 } } as const;

interface HistogramProps {
  summary: MeasurementSummary | undefined;
  histColumn: string;
  /** Values of the selected objects joined by ';'. */
  selectedHist: string;
  label: string;
  onBrush: (range: BrushRange) => void;
}

export function HistogramChart({ summary, histColumn, selectedHist, label, onBrush }: HistogramProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const histOption = useMemo<ChartOption>(() => {
    const h = summary?.histogram;
    const edges = h?.edges ?? [];
    const centre = (i: number) => ((edges[i] ?? 0) + (edges[i + 1] ?? 0)) / 2;
    const stat = summary?.stats.find((s) => s.column === histColumn);
    const selectedValues = selectedHist === '' ? [] : selectedHist.split(';').map(Number);
    return {
      animation: false,
      grid: { left: 52, right: 14, top: 20, bottom: 34 },
      tooltip: { trigger: 'axis', ...TOOLTIP, axisPointer: { type: 'shadow' } },
      brush: { xAxisIndex: 0, brushStyle: { color: 'rgba(34, 211, 238, 0.15)', borderColor: CHART.cyan, borderWidth: 1 }, outOfBrush: { colorAlpha: 0.4 } },
      xAxis: {
        type: 'value',
        name: t(columnKey(histColumn)),
        nameLocation: 'middle',
        nameGap: 20,
        min: edges[0],
        max: edges[edges.length - 1],
        ...axisStyle(lang),
        axisLabel: { ...axisStyle(lang).axisLabel, showMinLabel: false, showMaxLabel: false },
        splitLine: { show: false },
      },
      yAxis: { type: 'value', name: t('measurements.countAxis'), ...axisStyle(lang) },
      series: [
        {
          type: 'bar',
          name: t('measureTab.allObjects'),
          barGap: '-100%',
          barWidth: '92%',
          data: (h?.all ?? []).map((c, i) => [centre(i), c]),
          itemStyle: { color: 'rgba(159, 176, 204, 0.28)' },
        },
        {
          type: 'bar',
          name: t('measureTab.matching'),
          barWidth: '92%',
          data: (h?.matched ?? []).map((c, i) => [centre(i), c]),
          itemStyle: { color: CHART.magenta },
          markLine: {
            symbol: 'none',
            silent: true,
            animation: false,
            data: [
              ...(stat?.median != null
                ? [{ xAxis: stat.median, lineStyle: { color: '#e6edf7', type: 'dashed' as const }, label: { formatter: t('measurements.median', { value: formatMeasure(stat.median, lang) }), color: '#e6edf7', fontSize: 10 } }]
                : []),
              ...selectedValues.map((v) => ({ xAxis: v, lineStyle: { color: CHART.cyan, width: 2 }, label: { show: false } })),
            ],
          },
        },
      ],
    };
  }, [summary, histColumn, selectedHist, t, lang]);
  return <EChart option={histOption} label={label} className="mtab-chart" brush="lineX" onBrushEnd={onBrush} />;
}

interface ScatterProps {
  summary: MeasurementSummary | undefined;
  xColumn: string;
  yColumn: string;
  /** "x,y,label" of the selected objects joined by ';'. */
  selectedPoints: string;
  label: string;
  brush: boolean;
  onBrush: (range: BrushRange) => void;
  onPoint: (event: ECElementEvent) => void;
}

export function ScatterChart({ summary, xColumn, yColumn, selectedPoints, label, brush, onBrush, onPoint }: ScatterProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const scatterOption = useMemo<ChartOption>(() => {
    const points = summary?.scatter.points ?? [];
    const selected = selectedPoints === '' ? [] : selectedPoints.split(';').map((p) => p.split(',').map(Number));
    return {
      animation: false,
      grid: { left: 58, right: 14, top: 14, bottom: 34 },
      tooltip: {
        trigger: 'item',
        ...TOOLTIP,
        formatter: (p: unknown) => {
          const v = (p as { value: [number, number, number] }).value;
          return `#${v[2]}<br/>${formatMeasure(v[0], lang)} · ${formatMeasure(v[1], lang)}`;
        },
      },
      brush: { xAxisIndex: 0, yAxisIndex: 0, brushStyle: { color: 'rgba(34, 211, 238, 0.15)', borderColor: CHART.cyan, borderWidth: 1 }, outOfBrush: { colorAlpha: 0.3 } },
      xAxis: { type: 'value', name: t(columnKey(xColumn)), nameLocation: 'middle', nameGap: 20, scale: true, ...axisStyle(lang) },
      yAxis: { type: 'value', name: t(columnKey(yColumn)), nameLocation: 'middle', nameGap: 44, scale: true, ...axisStyle(lang) },
      series: [
        { type: 'scatter', id: 'matching', data: points, symbolSize: 4, itemStyle: { color: CHART.cyan, opacity: 0.55 }, large: points.length > 2000 },
        { type: 'scatter', id: 'selected', data: selected, symbolSize: 11, z: 3, itemStyle: { color: 'rgba(255, 62, 165, 0.25)', borderColor: CHART.magenta, borderWidth: 2 } },
      ],
    };
  }, [summary, selectedPoints, xColumn, yColumn, t, lang]);
  return <EChart option={scatterOption} label={label} className="mtab-chart" onClick={onPoint} brush={brush ? 'rect' : null} onBrushEnd={onBrush} />;
}

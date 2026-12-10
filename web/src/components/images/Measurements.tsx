/**
 * S6 measurements block: virtualised preview table (8 visible rows) with
 * server-side sort and filter, area histogram, area vs. mean intensity
 * scatter and KPI tiles. Selection is linked both ways: clicking a row or a
 * point selects the object; selecting in the viewer highlights and scrolls to
 * the row. A run without pixel size uses px columns and shows a warning badge.
 */

import { createColumnHelper, tableFeatures, useTable } from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';
import type { ECElementEvent } from 'echarts/core';
import { ArrowDown, ArrowUp, Boxes, ChartNoAxesColumn, Funnel, Sigma, TriangleExclamationPoint, X } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { MEASUREMENT_ROW_LIMIT, useMeasurements } from '../../api/queries';
import type { MeasurementsPage } from '../../api/types';
import { parseFilter } from '../../lib/filterText';
import { formatMeasure, formatNumber } from '../../lib/format';
import { binIndex, binValues, finiteValues, median, suggestedBinCount } from '../../lib/stats';
import { useStudio } from '../../state/studio';
import type { Workspace } from '../../state/workspace';
import { CHART, EChart, axisStyle, type ChartOption } from '../charts/EChart';
import { ErrorNote, IconButton, Panel, Tooltip, useSyncedDraft } from '../ui';

const ROW_HEIGHT = 22;
const VISIBLE_ROWS = 8;

export interface UnitColumns {
  area: string;
  perimeter: string;
  areaUnit: 'um2' | 'px2';
  lengthUnit: 'um' | 'px';
}

export function unitColumns(unitsAvailable: boolean): UnitColumns {
  return unitsAvailable
    ? { area: 'area_um2', perimeter: 'perimeter_um', areaUnit: 'um2', lengthUnit: 'um' }
    : { area: 'area_px', perimeter: 'perimeter_px', areaUnit: 'px2', lengthUnit: 'px' };
}

export function requestColumns(units: UnitColumns): string[] {
  return ['label', units.area, units.perimeter, 'eccentricity', 'solidity', 'mean_intensity', 'touches_border', 'centroid_x_px', 'centroid_y_px'];
}

interface MRow {
  n: number;
  label: number;
  values: Record<string, number | null>;
}

const features = tableFeatures({});
const helper = createColumnHelper<typeof features, MRow>();

export function toRows(page: MeasurementsPage | undefined): MRow[] {
  if (!page) return [];
  const labelIdx = page.columns.indexOf('label');
  return page.rows.map((r, i) => {
    const values: Record<string, number | null> = {};
    page.columns.forEach((c, j) => {
      values[c] = r[j] ?? null;
    });
    return { n: i + 1, label: Number(r[labelIdx] ?? 0), values };
  });
}

function SortIcon({ active, descending }: { active: boolean; descending: boolean }) {
  if (!active) return null;
  return descending ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />;
}

function FilterField({ unitsAvailable }: { unitsAvailable: boolean }) {
  const { t } = useTranslation();
  const filter = useStudio((s) => s.table.filter);
  const setTable = useStudio((s) => s.setTable);
  const [draft, setDraft] = useSyncedDraft(filter);
  const [issue, setIssue] = useState<string | null>(null);
  const id = useId();
  const helpId = useId();

  const apply = () => {
    const parsed = parseFilter(draft, { unitsAvailable });
    if (!parsed.ok) {
      const i = parsed.issue;
      setIssue(
        i.kind === 'syntax'
          ? t('measurements.syntax', { clause: i.clause })
          : i.kind === 'column'
            ? t('measurements.unknownColumn', { column: i.column ?? '' })
            : i.suggestion
              ? t('measurements.units', { column: i.column ?? '', suggestion: i.suggestion })
              : t('measurements.unitsNoSuggestion', { column: i.column ?? '' }),
      );
      return;
    }
    setIssue(null);
    setTable({ filter: parsed.normalized });
  };

  return (
    <form
      className="filter-form"
      onSubmit={(e) => {
        e.preventDefault();
        apply();
      }}
    >
      <label htmlFor={id} className="visually-hidden">
        {t('measurements.filter')}
      </label>
      <Funnel size={14} aria-hidden="true" className="dim" />
      <input
        id={id}
        className="input mono filter-input"
        value={draft}
        placeholder={t('measurements.filterPlaceholder')}
        spellCheck={false}
        autoComplete="off"
        aria-invalid={issue ? true : undefined}
        aria-describedby={helpId}
        onChange={(e) => {
          setDraft(e.target.value);
          setIssue(null);
        }}
      />
      <IconButton label={t('measurements.applyFilter')} icon={<Funnel size={14} aria-hidden="true" />} type="submit" />
      <IconButton
        label={t('measurements.clearFilter')}
        icon={<X size={14} aria-hidden="true" />}
        disabledReason={draft === '' && filter === '' ? t('measurements.clearFilter') : null}
        onClick={() => {
          setDraft('');
          setIssue(null);
          setTable({ filter: '' });
        }}
      />
      <span id={helpId} className={issue ? 'field-error inline' : 'visually-hidden'} role={issue ? 'alert' : undefined}>
        {issue ?? t('measurements.filterHelp')}
      </span>
    </form>
  );
}

function MeasurementTable({ rows, units, selection, onSelect }: { rows: MRow[]; units: UnitColumns; selection: number[]; onSelect: (label: number, additive: boolean) => void }) {
  const { t, i18n } = useTranslation();
  const table = useStudio((s) => s.table);
  const setTable = useStudio((s) => s.setTable);
  const scrollRef = useRef<HTMLDivElement>(null);
  const lang = i18n.language;

  const columns = useMemo(
    () =>
      helper.columns([
        helper.accessor((r) => r.n, { id: '#', header: () => t('measurements.rowNumber') }),
        helper.accessor((r) => r.label, { id: 'label', header: () => t('measurements.label'), cell: (c) => `#${c.getValue()}` }),
        helper.accessor((r) => r.values[units.area] ?? null, {
          id: units.area,
          header: () => t('measurements.area', { unit: t(`units.${units.areaUnit}`) }),
          cell: (c) => formatMeasure(c.getValue(), lang),
        }),
        helper.accessor((r) => r.values[units.perimeter] ?? null, {
          id: units.perimeter,
          header: () => t('measurements.perimeter', { unit: t(`units.${units.lengthUnit}`) }),
          cell: (c) => formatMeasure(c.getValue(), lang),
        }),
        helper.accessor((r) => r.values.eccentricity ?? null, { id: 'eccentricity', header: () => t('measurements.eccentricity'), cell: (c) => formatMeasure(c.getValue(), lang) }),
        helper.accessor((r) => r.values.solidity ?? null, { id: 'solidity', header: () => t('measurements.solidity'), cell: (c) => formatMeasure(c.getValue(), lang) }),
        helper.accessor((r) => r.values.mean_intensity ?? null, { id: 'mean_intensity', header: () => t('measurements.meanIntensity'), cell: (c) => formatMeasure(c.getValue(), lang) }),
      ]),
    [t, lang, units],
  );

  const tableInstance = useTable({ features, columns, data: rows, getRowId: (r) => String(r.label) });
  const modelRows = tableInstance.getRowModel().rows;
  // The Studio is not built with React Compiler, so the compiler's skip notice for TanStack Virtual does not apply.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: modelRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: 8,
    getItemKey: (i) => modelRows[i]?.id ?? i,
  });

  const primary = selection.length > 0 ? selection[selection.length - 1] : undefined;
  useEffect(() => {
    if (primary === undefined) return;
    const idx = rows.findIndex((r) => r.label === primary);
    if (idx >= 0) virtualizer.scrollToIndex(idx, { align: 'auto' });
    // Scroll only when the selected object changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [primary, rows]);

  const toggleSort = (id: string) => {
    if (id === '#') return;
    if (table.sort !== id) setTable({ sort: id, descending: false });
    else if (!table.descending) setTable({ descending: true });
    else setTable({ sort: null, descending: false });
  };

  const items = virtualizer.getVirtualItems();
  const headerGroup = tableInstance.getHeaderGroups()[0];
  return (
    <div className="mtable" role="table" aria-label={t('measurements.table')} aria-rowcount={rows.length + 1}>
      <div className="mtable-head" role="rowgroup">
        <div className="mtable-row" role="row" aria-rowindex={1}>
          {headerGroup?.headers.map((h) => {
            const active = table.sort === h.id;
            const sortable = h.id !== '#';
            return (
              <div
                key={h.id}
                role="columnheader"
                className={`mtable-cell col-${h.id.replace(/[^a-z0-9]/gi, '')}`}
                aria-sort={active ? (table.descending ? 'descending' : 'ascending') : sortable ? 'none' : undefined}
              >
                {sortable ? (
                  <button type="button" className="sort-btn" onClick={() => toggleSort(h.id)}>
                    <tableInstance.FlexRender header={h} />
                    <SortIcon active={active} descending={table.descending} />
                  </button>
                ) : (
                  <tableInstance.FlexRender header={h} />
                )}
              </div>
            );
          })}
        </div>
      </div>
      <div className="mtable-body" ref={scrollRef} style={{ height: ROW_HEIGHT * VISIBLE_ROWS }} role="rowgroup">
        <div style={{ height: virtualizer.getTotalSize(), position: 'relative' }}>
          {items.map((item) => {
            const row = modelRows[item.index];
            if (!row) return null;
            const selected = selection.includes(row.original.label);
            return (
              <div
                key={row.id}
                role="row"
                aria-rowindex={item.index + 2}
                aria-selected={selected}
                tabIndex={0}
                className={`mtable-row${selected ? ' selected' : ''}${row.original.label === primary ? ' primary' : ''}`}
                style={{ transform: `translateY(${item.start}px)`, height: ROW_HEIGHT }}
                onClick={(e) => onSelect(row.original.label, e.shiftKey)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelect(row.original.label, e.shiftKey);
                  } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
                    e.preventDefault();
                    const next = (e.currentTarget.parentElement?.querySelector(`[aria-rowindex="${item.index + 2 + (e.key === 'ArrowDown' ? 1 : -1)}"]`) ?? null) as HTMLElement | null;
                    if (next) next.focus();
                    else virtualizer.scrollToIndex(Math.max(0, Math.min(modelRows.length - 1, item.index + (e.key === 'ArrowDown' ? 1 : -1))));
                  }
                }}
              >
                {row.getAllCells().map((cell) => (
                  <div key={cell.id} role="cell" className={`mtable-cell mono col-${cell.column.id.replace(/[^a-z0-9]/gi, '')}`}>
                    <tableInstance.FlexRender cell={cell} />
                  </div>
                ))}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function Kpi({ icon, value, label, tone }: { icon: React.ReactNode; value: string; label: string; tone: 'cyan' | 'magenta' | 'amber' | 'green' }) {
  return (
    <div className={`kpi kpi-${tone}`}>
      <span className="kpi-icon" aria-hidden="true">
        {icon}
      </span>
      <span className="kpi-text">
        <span className="kpi-value mono">{value}</span>
        <span className="kpi-label">{label}</span>
      </span>
    </div>
  );
}

export function MeasurementsBlock({ workspace }: { workspace: Workspace }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const table = useStudio((s) => s.table);
  const selection = useStudio((s) => s.selection);
  const select = useStudio((s) => s.select);
  const runId = workspace.run?.status === 'succeeded' ? workspace.run.run_id : null;
  const units = unitColumns(workspace.unitsAvailable);
  const parsed = parseFilter(table.filter, { unitsAvailable: workspace.unitsAvailable });
  const sortValid = table.sort === null || table.sort === 'label' || requestColumns(units).includes(table.sort);
  const query = useMeasurements(
    runId,
    {
      filter: parsed.ok ? parsed.normalized || null : null,
      sort: sortValid ? table.sort : null,
      descending: table.descending,
      columns: requestColumns(units),
      limit: MEASUREMENT_ROW_LIMIT,
    },
    workspace.run !== null,
  );
  const page = query.data && query.data.run_id === runId ? query.data : undefined;
  const rows = useMemo(() => toRows(page), [page]);

  const areas = useMemo(() => finiteValues(rows.map((r) => r.values[units.area])), [rows, units.area]);
  const intensities = useMemo(() => finiteValues(rows.map((r) => r.values.mean_intensity)), [rows]);
  const complete = page ? !page.next_cursor && page.rows.length >= page.matched : false;
  const summary = (col: string) => page?.summary.find((s) => s.column === col);
  const medianArea = summary(units.area)?.median ?? median(areas);
  const meanIntensity = summary('mean_intensity')?.mean ?? (intensities.length ? intensities.reduce((a, b) => a + b, 0) / intensities.length : null);
  const borderRows = rows.filter((r) => r.values.touches_border === 1).length;
  const borderSummary = summary('touches_border');
  const borderCount = complete || !borderSummary?.mean || !page ? borderRows : Math.round(borderSummary.mean * page.matched);
  const primary = selection.length > 0 ? selection[selection.length - 1] : undefined;
  const primaryRow = rows.find((r) => r.label === primary);
  const areaUnit = t(`units.${units.areaUnit}`);

  const histOption = useMemo<ChartOption>(() => {
    const binned = binValues(areas, suggestedBinCount(areas.length));
    const selectedBin = primaryRow ? binIndex(binned.edges, primaryRow.values[units.area] ?? NaN) : -1;
    const data = binned.counts.map((c, i) => ({
      value: [((binned.edges[i] ?? 0) + (binned.edges[i + 1] ?? 0)) / 2, c],
      itemStyle: { color: i === selectedBin ? CHART.cyan : CHART.magenta },
    }));
    const med = median(areas);
    return {
      animation: false,
      grid: { left: 40, right: 12, top: 18, bottom: 30 },
      tooltip: { trigger: 'item', backgroundColor: '#0c1328', borderColor: '#1d3a6b', textStyle: { color: '#e6edf7', fontSize: 11 } },
      xAxis: {
        type: 'value',
        name: t('measurements.areaAxis', { unit: areaUnit }),
        nameLocation: 'middle',
        nameGap: 18,
        min: binned.edges[0],
        max: binned.edges[binned.edges.length - 1],
        ...axisStyle(lang),
        axisLabel: { ...axisStyle(lang).axisLabel, showMinLabel: false, showMaxLabel: false },
        splitLine: { show: false },
      },
      yAxis: { type: 'value', name: t('measurements.countAxis'), ...axisStyle(lang) },
      series: [
        {
          // On a value axis the band is the smallest gap between bin centres, i.e. one bin.
          type: 'bar',
          barWidth: '92%',
          barCategoryGap: '0%',
          data,
          encode: { x: 0, y: 1 },
          barMinWidth: 1,
          barMaxWidth: 60,
          markLine:
            med === null
              ? undefined
              : {
                  symbol: 'none',
                  silent: true,
                  animation: false,
                  data: [{ xAxis: med, lineStyle: { color: '#e6edf7', type: 'dashed' }, label: { formatter: t('measurements.median', { value: `${formatMeasure(med, lang)} ${areaUnit}` }), color: '#e6edf7', fontSize: 10 } }],
                },
        },
      ],
    };
  }, [areas, primaryRow, units.area, t, lang, areaUnit]);

  const scatterOption = useMemo<ChartOption>(() => {
    const points = rows
      .filter((r) => r.values[units.area] != null && r.values.mean_intensity != null)
      .map((r) => [r.values[units.area] as number, r.values.mean_intensity as number, r.label]);
    const selectedSet = new Set(selection);
    const selected = points.filter((p) => selectedSet.has(p[2] as number));
    return {
      animation: false,
      grid: { left: 48, right: 12, top: 12, bottom: 30 },
      tooltip: {
        trigger: 'item',
        backgroundColor: '#0c1328',
        borderColor: '#1d3a6b',
        textStyle: { color: '#e6edf7', fontSize: 11 },
        formatter: (p: unknown) => {
          const v = (p as { value: [number, number, number] }).value;
          return `#${v[2]}<br/>${formatMeasure(v[0], lang)} ${areaUnit} · ${formatMeasure(v[1], lang)} ${t('units.au')}`;
        },
      },
      xAxis: { type: 'value', name: t('measurements.areaAxis', { unit: areaUnit }), nameLocation: 'middle', nameGap: 18, scale: true, ...axisStyle(lang) },
      yAxis: { type: 'value', name: t('measurements.intensityAxis'), nameLocation: 'middle', nameGap: 36, scale: true, ...axisStyle(lang) },
      series: [
        { type: 'scatter', id: 'all', data: points, symbolSize: 4, itemStyle: { color: CHART.cyan, opacity: 0.55 }, large: points.length > 2000 },
        { type: 'scatter', id: 'selected', data: selected, symbolSize: 11, z: 3, itemStyle: { color: 'rgba(255, 62, 165, 0.25)', borderColor: CHART.magenta, borderWidth: 2 } },
      ],
    };
  }, [rows, units.area, selection, t, lang, areaUnit]);

  const onPointClick = (e: ECElementEvent) => {
    const v = e.value as [number, number, number] | undefined;
    const raw = e.event?.event as { shiftKey?: boolean } | undefined;
    if (v && Number.isInteger(v[2])) select(v[2], Boolean(raw?.shiftKey));
  };

  const headerActions = (
    <>
      {!workspace.unitsAvailable && workspace.run ? (
        <Tooltip text={t('measurements.pxUnitsTitle')}>
          <span className="chip chip-amber" tabIndex={0}>
            <TriangleExclamationPoint size={14} aria-hidden="true" />
            {t('measurements.pxUnits')}
          </span>
        </Tooltip>
      ) : null}
      {page ? <span className="muted small">{t('measurements.matched', { matched: formatNumber(page.matched, lang), total: formatNumber(page.total, lang) })}</span> : null}
    </>
  );

  if (!workspace.run || workspace.run.status !== 'succeeded') {
    return (
      <Panel title={t('measurements.title')} className="measure-panel">
        <p className="muted pad">{t('measurements.noRun')}</p>
      </Panel>
    );
  }

  return (
    <div className="measure-row">
      <Panel title={t('measurements.title')} actions={headerActions} className="measure-panel" bodyClassName="measure-body">
        <FilterField unitsAvailable={workspace.unitsAvailable} />
        {query.error ? <ErrorNote error={toErrorPayload(query.error)} compact /> : null}
        {page && page.matched > rows.length ? <p className="muted small">{t('measurements.truncated', { count: formatNumber(rows.length, lang) })}</p> : null}
        {page && rows.length === 0 ? <p className="muted pad">{t('measurements.noObjects')}</p> : null}
        <MeasurementTable rows={rows} units={units} selection={selection} onSelect={select} />
      </Panel>
      <Panel title={t('measurements.areaDistribution')} className="chart-panel">
        <EChart option={histOption} label={t('measurements.areaDistribution')} className="chart-fill" />
      </Panel>
      <Panel title={t('measurements.areaVsIntensity')} className="chart-panel">
        <EChart option={scatterOption} label={t('measurements.areaVsIntensity')} className="chart-fill" onClick={onPointClick} />
      </Panel>
      <section className="kpi-column" aria-label={t('measurements.kpi')}>
        <Kpi tone="cyan" icon={<Boxes size={20} />} value={page ? formatNumber(page.matched, lang) : '—'} label={t('measurements.objects')} />
        <Kpi tone="magenta" icon={<ChartNoAxesColumn size={20} />} value={medianArea != null ? `${formatMeasure(medianArea, lang)} ${areaUnit}` : '—'} label={t('measurements.medianArea')} />
        <Kpi tone="green" icon={<Sigma size={20} />} value={meanIntensity != null ? formatMeasure(meanIntensity, lang) : '—'} label={t('measurements.meanIntensityKpi')} />
        <Kpi tone="amber" icon={<TriangleExclamationPoint size={20} />} value={page ? formatNumber(borderCount, lang) : '—'} label={t('measurements.borderObjects')} />
      </section>
    </div>
  );
}

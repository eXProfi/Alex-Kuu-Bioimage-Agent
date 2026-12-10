/**
 * Measurements tab (task_0012, R-20): the S6 Measurements block of the
 * Overview concept at full width. Filter builder and saved filters, KPI tiles,
 * the full virtualised table with column chooser and CSV export, a histogram
 * (all vs. matching objects) and a scatter plot computed on the server.
 * Brushing a chart writes `>=`/`<=` clauses into the shared filter; sort,
 * filter and selection are shared with the Images tab, so a selected row is
 * the selected object of the Images viewer and inspector.
 */

import { useQueryClient } from '@tanstack/react-query';
import type { ECElementEvent } from 'echarts/core';
import { Boxes, ChartNoAxesColumn, Columns3, Crosshair, Download, Funnel, Sigma, SquareDashed, TriangleExclamationPoint } from 'lucide-react';
import { useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload, urls } from '../../api/client';
import { qk, useMeasurementSummary, useObjectDetails } from '../../api/queries';
import type { ObjectDetail } from '../../api/types';
import { formatMeasure, formatNumber } from '../../lib/format';
import { availableColumns, chartColumn, columnKey, roundBound, tableColumns, toggleColumn, withRange } from '../../lib/measureTable';
import { contourBounds } from '../../state/actions';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { useWorkspace } from '../../state/workspace';
import type { BrushRange } from '../charts/EChart';
import { Menu, MenuGroupLabel, MenuItem, MenuSeparator } from '../Menu';
import { Button, ErrorNote, IconButton, Panel, Tooltip } from '../ui';
import { FilterBuilder } from './FilterBuilder';
import { HistogramChart, ScatterChart } from './MeasureCharts';
import { ObjectsTable } from './ObjectsTable';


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

function ColumnSelect({ label, value, columns, onChange }: { label: string; value: string; columns: string[]; onChange: (column: string) => void }) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <span className="chart-select">
      <label htmlFor={id} className="field-label">
        {label}
      </label>
      <select id={id} className="select" value={value} onChange={(e) => onChange(e.target.value)}>
        {columns.map((c) => (
          <option key={c} value={c}>
            {t(columnKey(c))}
          </option>
        ))}
      </select>
    </span>
  );
}

/** Keyboard equivalent of brushing: a from/to range on one column. */
function RangeForm({ column, onRange }: { column: string; onRange: (lo: number, hi: number) => void }) {
  const { t } = useTranslation();
  const [lo, setLo] = useState('');
  const [hi, setHi] = useState('');
  const loId = useId();
  const hiId = useId();
  const a = Number(lo.replace(',', '.'));
  const b = Number(hi.replace(',', '.'));
  const ok = lo.trim() !== '' && hi.trim() !== '' && Number.isFinite(a) && Number.isFinite(b);
  return (
    <form
      className="range-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (ok) onRange(a, b);
      }}
    >
      <label htmlFor={loId} className="field-label">
        {t('measureTab.rangeFrom')}
      </label>
      <input id={loId} className="input mono" inputMode="decimal" value={lo} onChange={(e) => setLo(e.target.value)} />
      <label htmlFor={hiId} className="field-label">
        {t('measureTab.rangeTo')}
      </label>
      <input id={hiId} className="input mono" inputMode="decimal" value={hi} onChange={(e) => setHi(e.target.value)} />
      <Button type="submit" className="btn-xs" icon={<Funnel size={12} aria-hidden="true" />} disabledReason={ok ? null : t('measureTab.rangeNeedsValues')}>
        {t('measureTab.addRange', { column })}
      </Button>
    </form>
  );
}

export function MeasurementsTab() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const workspace = useWorkspace();
  const table = useStudio((s) => s.table);
  const setTable = useStudio((s) => s.setTable);
  const selection = useStudio((s) => s.selection);
  const select = useStudio((s) => s.select);
  const setTab = useStudio((s) => s.setTab);
  const chosenColumns = useStudio((s) => s.measureColumns);
  const setMeasureColumns = useStudio((s) => s.setMeasureColumns);
  const charts = useStudio((s) => s.measureCharts);
  const setCharts = useStudio((s) => s.setMeasureCharts);
  const requestFocus = useSession((s) => s.requestFocus);
  const queryClient = useQueryClient();
  const [scatterBrush, setScatterBrush] = useState(false);
  const [showError, setShowError] = useState<string | null>(null);

  const run = workspace.run;
  const runId = run?.status === 'succeeded' ? run.run_id : null;
  const units = workspace.unitsAvailable;
  const area = units ? 'area_um2' : 'area_px';
  const allowed = availableColumns(units);
  const histColumn = chartColumn(charts.histogram, units, area);
  const xColumn = chartColumn(charts.x, units, area);
  const yColumn = chartColumn(charts.y, units, 'mean_intensity');
  const columns = tableColumns(chosenColumns, units);
  // The applied text goes to the server unchanged: it validates every request, and its error is shown
  // instead of silently dropping a filter the client parser rejects (e.g. µm clauses on a run without pixel size).
  const filter = table.filter.trim() || null;
  const sort = table.sort !== null && allowed.includes(table.sort) ? table.sort : null;

  const summaryQuery = useMeasurementSummary(runId, { filter, histogram: histColumn, x: xColumn, y: yColumn, bins: 40, sample: 2000 });
  const summary = summaryQuery.data && summaryQuery.data.run_id === runId && !summaryQuery.error ? summaryQuery.data : undefined;
  const filterError = summaryQuery.error ? toErrorPayload(summaryQuery.error) : null;
  const details = useObjectDetails(runId, selection)
    .map((q) => q.data)
    .filter((d): d is ObjectDetail => Boolean(d));
  // Selected objects as primitive keys, so the chart options change only when the selection's values do.
  const selectedHist = details.map((d) => d.values[histColumn]).filter((v): v is number => typeof v === 'number').join(';');
  const selectedPoints = details
    .filter((d) => typeof d.values[xColumn] === 'number' && typeof d.values[yColumn] === 'number')
    .map((d) => `${d.values[xColumn]},${d.values[yColumn]},${d.label}`)
    .join(';');
  const primary = selection.length > 0 ? selection[selection.length - 1] : undefined;

  const applyFilter = (text: string) => setTable({ filter: text });
  const brushTo = (column: string, lo: number, hi: number) => {
    const span = Math.abs(hi - lo);
    setTable({ filter: withRange(table.filter, column, roundBound(Math.min(lo, hi), span, 'down'), roundBound(Math.max(lo, hi), span, 'up'), units) });
  };
  const onSort = (column: string) => {
    if (table.sort !== column) setTable({ sort: column, descending: false });
    else if (!table.descending) setTable({ descending: true });
    else setTable({ sort: null, descending: false });
  };
  const showInViewer = async (label: number) => {
    if (!runId) return;
    select(label, false);
    try {
      const detail = await queryClient.fetchQuery({ queryKey: qk.object(runId, label), queryFn: ({ signal }) => api.object(runId, label, signal), staleTime: Infinity });
      const bounds = contourBounds(detail);
      if (bounds) requestFocus(bounds);
      setTab('images');
    } catch (error) {
      setShowError(toErrorPayload(error).message);
    }
  };

  if (!runId) {
    return (
      <div className="mtab">
        <Panel title={t('measurements.title')}>
          <p className="muted pad">{t('measureTab.noRun')}</p>
        </Panel>
      </div>
    );
  }

  const stat = (c: string) => summary?.stats.find((s) => s.column === c);
  const border = stat('touches_border');
  const borderCount = summary && border?.mean != null ? Math.round(border.mean * summary.matched) : null;
  const count = summary?.matched ?? 0;
  const exportHref = urls.measurementsCsv(runId, { filter, sort, descending: table.descending, columns });
  const onPoint = (e: ECElementEvent) => {
    const v = e.value as [number, number, number] | undefined;
    const raw = e.event?.event as { shiftKey?: boolean } | undefined;
    if (v && Number.isInteger(v[2])) select(v[2], Boolean(raw?.shiftKey));
  };

  const tableActions = (
    <>
      {!units ? (
        <Tooltip text={t('measurements.pxUnitsTitle')}>
          <span className="chip chip-amber" tabIndex={0}>
            <TriangleExclamationPoint size={14} aria-hidden="true" />
            {t('measurements.pxUnits')}
          </span>
        </Tooltip>
      ) : null}
      <span className={filterError ? 'field-error inline small' : 'muted small'} aria-live="polite">
        {summary
          ? t('measurements.matched', { matched: formatNumber(summary.matched, lang), total: formatNumber(summary.total, lang) })
          : filterError
            ? t('measureTab.filterRejected')
            : t('measureTab.loadingRow')}
      </span>
      <Button
        variant="ghost"
        className="btn-xs"
        icon={<Crosshair size={14} aria-hidden="true" />}
        disabledReason={primary === undefined ? t('measureTab.showNeedsSelection') : null}
        onClick={() => {
          if (primary !== undefined) void showInViewer(primary);
        }}
      >
        {t('measureTab.showInViewer')}
      </Button>
      <Menu
        label={t('measureTab.columnsMenu')}
        trigger={(p) => (
          <Button variant="ghost" className="btn-xs" icon={<Columns3 size={14} aria-hidden="true" />} {...p}>
            {t('measureTab.columns', { count: columns.length })}
          </Button>
        )}
        className="columns-menu"
      >
        {(close) => (
          <>
            <MenuGroupLabel>{t('measureTab.columnsMenu')}</MenuGroupLabel>
            {allowed
              .filter((c) => c !== 'label')
              .map((c) => (
                <MenuItem key={c} role="menuitemcheckbox" checked={columns.includes(c)} close={close} onSelect={() => setMeasureColumns(toggleColumn(columns, c))}>
                  {t(columnKey(c))}
                </MenuItem>
              ))}
            <MenuSeparator />
            <MenuItem close={close} onSelect={() => setMeasureColumns(null)}>
              {t('measureTab.resetColumns')}
            </MenuItem>
            <MenuItem close={close} onSelect={() => setMeasureColumns(allowed)}>
              {t('measureTab.allColumns')}
            </MenuItem>
          </>
        )}
      </Menu>
      {summary ? (
        <a className="btn btn-xs btn-primary" href={exportHref} download aria-label={t('measureTab.exportLabel', { count: formatNumber(count, lang) })} title={t('measureTab.exportTitle')}>
          <Download size={14} aria-hidden="true" />
          <span>{t('measureTab.export')}</span>
        </a>
      ) : (
        <Button variant="primary" className="btn-xs" icon={<Download size={14} aria-hidden="true" />} disabledReason={filterError ? t('measureTab.exportUnavailable') : t('measureTab.loadingRow')}>
          {t('measureTab.export')}
        </Button>
      )}
    </>
  );

  return (
    <div className="mtab">
      <Panel title={t('measureTab.filterTitle')} className="mtab-filter">
        <FilterBuilder runId={runId} unitsAvailable={units} applied={table.filter} onApply={applyFilter} defaultColumn={area} />
      </Panel>
      <section className="mtab-kpis" aria-label={t('measurements.kpi')}>
        <Kpi tone="cyan" icon={<Boxes size={20} />} value={summary ? formatNumber(summary.matched, lang) : '—'} label={t('measureTab.kpiObjects', { total: summary ? formatNumber(summary.total, lang) : '—' })} />
        <Kpi tone="magenta" icon={<ChartNoAxesColumn size={20} />} value={formatMeasure(stat(histColumn)?.median ?? null, lang)} label={t('measureTab.kpiMedian', { column: t(columnKey(histColumn)) })} />
        <Kpi tone="green" icon={<Sigma size={20} />} value={formatMeasure(stat(yColumn)?.mean ?? null, lang)} label={t('measureTab.kpiMean', { column: t(columnKey(yColumn)) })} />
        <Kpi tone="amber" icon={<TriangleExclamationPoint size={20} />} value={borderCount !== null ? formatNumber(borderCount, lang) : '—'} label={t('measurements.borderObjects')} />
      </section>
      <Panel title={t('measureTab.tableTitle')} actions={tableActions} className="mtab-table" bodyClassName="mtab-table-body">
        {filterError ? <ErrorNote error={filterError} compact /> : null}
        {showError ? <p className="field-error inline">{showError}</p> : null}
        {summary && count === 0 ? <p className="muted pad">{t('measurements.noObjects')}</p> : null}
        <ObjectsTable
          runId={runId}
          columns={columns}
          filter={filter}
          sort={sort}
          descending={table.descending}
          count={count}
          selection={selection}
          onSelect={select}
          onShow={(label) => void showInViewer(label)}
          onSort={onSort}
        />
      </Panel>
      <div className="mtab-charts">
        <Panel
          title={t('measureTab.histogramTitle')}
          className="chart-panel"
          bodyClassName="mtab-chart-body"
          actions={<ColumnSelect label={t('measureTab.histogramColumn')} value={histColumn} columns={allowed} onChange={(c) => setCharts({ histogram: c })} />}
        >
          <HistogramChart summary={summary} histColumn={histColumn} selectedHist={selectedHist} label={t('measureTab.histogramLabel', { column: histColumn })} onBrush={(r: BrushRange) => brushTo(histColumn, r.x[0], r.x[1])} />
          <p className="muted small">{t('measureTab.brushHint')}</p>
          <RangeForm column={histColumn} onRange={(lo, hi) => brushTo(histColumn, lo, hi)} />
        </Panel>
        <Panel
          title={t('measureTab.scatterTitle')}
          className="chart-panel"
          bodyClassName="mtab-chart-body"
          actions={
            <>
              <ColumnSelect label={t('measureTab.xColumn')} value={xColumn} columns={allowed} onChange={(c) => setCharts({ x: c })} />
              <ColumnSelect label={t('measureTab.yColumn')} value={yColumn} columns={allowed} onChange={(c) => setCharts({ y: c })} />
              <IconButton label={t('measureTab.scatterBrush')} icon={<SquareDashed size={14} aria-hidden="true" />} pressed={scatterBrush} onClick={() => setScatterBrush((v) => !v)} />
            </>
          }
        >
          <ScatterChart
            summary={summary}
            xColumn={xColumn}
            yColumn={yColumn}
            selectedPoints={selectedPoints}
            label={t('measureTab.scatterLabel', { x: xColumn, y: yColumn })}
            onPoint={onPoint}
            brush={scatterBrush}
            onBrush={(r: BrushRange) => {
              if (!r.y) return;
              const sx = Math.abs(r.x[1] - r.x[0]);
              const sy = Math.abs(r.y[1] - r.y[0]);
              const withX = withRange(table.filter, xColumn, roundBound(r.x[0], sx, 'down'), roundBound(r.x[1], sx, 'up'), units);
              setTable({ filter: withRange(withX, yColumn, roundBound(r.y[0], sy, 'down'), roundBound(r.y[1], sy, 'up'), units) });
              setScatterBrush(false);
            }}
          />
          <p className="muted small">
            {summary?.scatter.sampled
              ? t('measureTab.sampled', { shown: formatNumber(summary.scatter.points.length, lang), available: formatNumber(summary.scatter.available, lang) })
              : t('measureTab.scatterHint')}
          </p>
        </Panel>
      </div>
    </div>
  );
}

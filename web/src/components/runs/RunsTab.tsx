/**
 * Runs & Provenance tab (S11, J4): run history with status filters and search,
 * the lineage graph of the selected run, the manifest diff against its parent
 * (or any chosen run), the reproducibility check with the environment, the
 * object-count drift of the image and the area distribution comparison.
 */

import { ArrowRight, CircleCheck, CircleX, ExternalLink, RotateCcw, Search } from 'lucide-react';
import { useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useCompare, useJobs, useReproduce, useReproduceReport, useRun, useRunHistory } from '../../api/queries';
import type { CompareReport, RunHistoryItem, RunManifest } from '../../api/types';
import { formatDuration, formatNumber, shortRunId } from '../../lib/format';
import { diffValue, driftSeries, filterHistory, HISTORY_FILTERS, historyCounts, type HistoryFilter, jsonLines, keyParams } from '../../lib/provenance';
import { useNavigation } from '../../state/actions';
import { useStudio } from '../../state/studio';
import { axisStyle, CHART, categoryAxisStyle, type ChartOption, EChart } from '../charts/EChart';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';
import { LineageGraph, LineageLegend } from './LineageGraph';

const STATUS_DOT: Record<RunHistoryItem['status'], string> = {
  succeeded: 'dot-green',
  failed: 'dot-magenta',
  cancelled: 'dot-amber',
};

// ----------------------------------------------------------------------------- history

interface HistoryProps {
  items: RunHistoryItem[];
  loading: boolean;
  selected: string | null;
  onSelect: (runId: string) => void;
}

function RunHistoryPanel({ items, loading, selected, onSelect }: HistoryProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [filter, setFilter] = useState<HistoryFilter>('all');
  const [text, setText] = useState('');
  const searchId = useId();
  const counts = useMemo(() => historyCounts(items), [items]);
  const shown = useMemo(() => filterHistory(items, filter, text), [items, filter, text]);

  const actions = (
    <div className="history-filters" role="group" aria-label={t('runs.filterLabel')}>
      {HISTORY_FILTERS.map((f) => (
        <button key={f} type="button" className={`filter-chip filter-${f}`} aria-pressed={filter === f} onClick={() => setFilter(f)}>
          {f !== 'all' ? <span className={`dot ${f === 'succeeded' ? 'dot-green' : f === 'failed' ? 'dot-magenta' : 'dot-amber'}`} aria-hidden="true" /> : null}
          {t(`runs.filters.${f}`, { count: counts[f] })}
        </button>
      ))}
      <label htmlFor={searchId} className="visually-hidden">
        {t('runs.search')}
      </label>
      <span className="search-box">
        <Search size={14} aria-hidden="true" />
        <input id={searchId} className="input" type="search" placeholder={t('runs.search')} value={text} onChange={(e) => setText(e.target.value)} />
      </span>
    </div>
  );

  return (
    <Panel title={t('runs.historyTitle')} actions={actions} className="history-panel" bodyClassName="history-body" scrollable>
      {loading ? <p className="muted pad">{t('common.loading')}</p> : null}
      {!loading && items.length === 0 ? <p className="muted pad">{t('runs.historyEmpty')}</p> : null}
      {items.length > 0 ? (
        <table className="dtable history-table">
          <caption className="visually-hidden">{t('runs.historyCaption', { shown: shown.length, total: items.length })}</caption>
          <thead>
            <tr>
              <th scope="col">{t('runs.cols.run')}</th>
              <th scope="col">{t('runs.cols.image')}</th>
              <th scope="col">{t('runs.cols.engine')}</th>
              <th scope="col">{t('runs.cols.params')}</th>
              <th scope="col" className="num">
                {t('runs.cols.objects')}
              </th>
              <th scope="col">{t('runs.cols.status')}</th>
              <th scope="col" className="num">
                {t('runs.cols.duration')}
              </th>
              <th scope="col">{t('runs.cols.device')}</th>
              <th scope="col">{t('runs.cols.parent')}</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((item) => {
              const isSelected = item.run_id === selected;
              const selectable = item.status !== 'cancelled';
              return (
                <tr key={item.run_id} className={isSelected ? 'selected' : undefined}>
                  <td className="mono">
                    <span className={`dot ${STATUS_DOT[item.status]}`} aria-hidden="true" />{' '}
                    {selectable ? (
                      <button type="button" className="link-btn mono" aria-pressed={isSelected} onClick={() => onSelect(item.run_id)}>
                        {item.run_id}
                      </button>
                    ) : (
                      <span className="dim">{item.run_id}</span>
                    )}
                  </td>
                  <td className="ellipsis" title={item.ref}>
                    {item.image_name}
                  </td>
                  <td>
                    {t(`engines.${item.engine}`)} / {item.model_id ?? item.params?.model ?? '—'}
                  </td>
                  <td className="mono">{keyParams(item.params)}</td>
                  <td className="mono num">{formatNumber(item.object_count, lang, 0)}</td>
                  <td>
                    <span className={`dot ${STATUS_DOT[item.status]}`} aria-hidden="true" /> {t(`runs.status.${item.status}`)}
                    {item.error_code && item.error_code !== 'CANCELLED' ? <code className="error-code small-code">{item.error_code}</code> : null}
                  </td>
                  <td className="mono num">{formatDuration(item.duration_s, lang)}</td>
                  <td className="mono">{item.device?.toUpperCase() ?? '—'}</td>
                  <td className="mono">
                    {item.parent_run ? (
                      <button type="button" className="link-btn mono" onClick={() => onSelect(item.parent_run as string)} aria-label={t('runs.openParent', { run: item.parent_run })}>
                        {shortRunId(item.parent_run)}
                      </button>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- manifest diff

function DiffPane({ manifest, role, report }: { manifest: RunManifest | undefined; role: 'a' | 'b'; report: CompareReport }) {
  const { t } = useTranslation();
  const runId = role === 'a' ? report.run_a : report.run_b;
  const sign = role === 'a' ? '−' : '+';
  const identity: [string, unknown][] = manifest
    ? [
        ['run_id', manifest.run_id],
        ['input.ref', manifest.input.ref],
        ['engine.name', manifest.engine?.name ?? manifest.params.engine],
        ['engine.model_id', manifest.engine?.model_id ?? manifest.params.model],
        ['object_count', manifest.object_count ?? null],
      ]
    : [];
  const changedKeys = new Set(report.manifest_diff.map((c) => c.key));
  const lines = [
    ...identity.filter(([key]) => !changedKeys.has(key)).map(([key, value]) => ({ key, value, changed: false })),
    ...report.manifest_diff.map((c) => ({ key: c.key, value: role === 'a' ? c.a : c.b, changed: true })),
  ];
  return (
    <section className="diff-pane" aria-label={t(role === 'a' ? 'runs.diffA' : 'runs.diffB', { run: runId })}>
      <h3 className="diff-head">
        {t(role === 'a' ? 'runs.diffA' : 'runs.diffB', { run: shortRunId(runId) })} <span className="muted">· bia.run/1</span>
      </h3>
      <ol className="code-lines mono">
        <li className="code-line">
          <span className="code-sign" aria-hidden="true" />
          {'{'}
        </li>
        {lines.map((line, index) => (
          <li key={line.key} className={`code-line${line.changed ? ` changed-${role}` : ''}`}>
            <span className="code-sign" aria-hidden="true">
              {line.changed ? sign : ''}
            </span>
            {line.changed ? <span className="visually-hidden">{t('runs.changed')} </span> : null}
            {`  ${JSON.stringify(line.key)}: ${diffValue(line.value)}${index < lines.length - 1 ? ',' : ''}`}
          </li>
        ))}
        <li className="code-line">
          <span className="code-sign" aria-hidden="true" />
          {'}'}
        </li>
      </ol>
    </section>
  );
}

function FullManifest({ manifest, changed, role }: { manifest: RunManifest; changed: ReadonlySet<string>; role: 'a' | 'b' }) {
  const lines = useMemo(() => jsonLines(manifest, changed), [manifest, changed]);
  return (
    <ol className="code-lines mono full-manifest">
      {lines.map((line, index) => (
        <li key={index} className={`code-line${line.changed ? ` changed-${role}` : ''}`}>
          {line.text}
        </li>
      ))}
    </ol>
  );
}

function ManifestDiffPanel({ current, base, onBaseChange, candidates }: { current: string | null; base: string | null; onBaseChange: (runId: string | null) => void; candidates: RunHistoryItem[] }) {
  const { t } = useTranslation();
  const compare = useCompare(base, current);
  const manifestA = useRun(base);
  const manifestB = useRun(current);
  const selectId = useId();
  const report = compare.data;
  const changed = useMemo(() => new Set(report?.manifest_diff.map((c) => c.key) ?? []), [report]);

  const actions = (
    <div className="diff-actions">
      <label htmlFor={selectId} className="field-label">
        {t('runs.compareWith')}
      </label>
      <select id={selectId} className="select" value={base ?? ''} onChange={(e) => onBaseChange(e.target.value || null)}>
        <option value="">{t('runs.compareNone')}</option>
        {candidates
          .filter((c) => c.run_id !== current && c.status !== 'cancelled')
          .map((c) => (
            <option key={c.run_id} value={c.run_id}>
              {c.run_id} · {keyParams(c.params)}
            </option>
          ))}
      </select>
    </div>
  );

  const title = (
    <>
      {t('runs.diffTitle')}{' '}
      {manifestB.data?.schema === 'bia.run/1' ? (
        <Chip tone="green" icon={<CircleCheck size={12} aria-hidden="true" />}>
          {t('runs.schemaValid')}
        </Chip>
      ) : null}
    </>
  );

  return (
    <Panel title={title} actions={actions} className="diff-panel">
      {!current ? <p className="muted pad">{t('runs.selectRun')}</p> : null}
      {current && !base ? <p className="muted pad">{t('runs.diffNoBase')}</p> : null}
      {compare.error ? <ErrorNote error={toErrorPayload(compare.error)} compact /> : null}
      {report ? (
        <>
          <p className="small diff-summary">
            {t(`runs.relation.${report.relation}`)} · {t('runs.changedKeys', { count: report.manifest_diff.length })}
            {report.diff_truncated ? ` · ${t('runs.diffTruncated')}` : ''}
          </p>
          <div className="diff-grid">
            <DiffPane manifest={manifestA.data} role="a" report={report} />
            <DiffPane manifest={manifestB.data} role="b" report={report} />
          </div>
          <details className="unchanged">
            <summary>{t('runs.unchangedKeys', { count: report.unchanged_keys })}</summary>
            <div className="diff-grid">
              {manifestA.data ? <FullManifest manifest={manifestA.data} changed={changed} role="a" /> : <span />}
              {manifestB.data ? <FullManifest manifest={manifestB.data} changed={changed} role="b" /> : <span />}
            </div>
          </details>
        </>
      ) : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- reproducibility and environment

function ReproducePanel({ runId, onSelect }: { runId: string | null; onSelect: (runId: string) => void }) {
  const { t } = useTranslation();
  const reproduce = useReproduce();
  const jobs = useJobs();
  const [started, setStarted] = useState<{ run: string; job: string } | null>(null);
  const active = started && started.run === runId ? started : null;
  const job = active ? jobs.data?.find((j) => j.job_id === active.job) : undefined;
  const newRun = job?.state === 'succeeded' ? job.run_id : null;
  const report = useReproduceReport(active ? active.run : null, newRun);
  const command = runId ? `bia reproduce ${runId}` : 'bia reproduce <run_id>';

  const start = () => {
    if (!runId) return;
    reproduce.mutate(runId, { onSuccess: (j) => setStarted({ run: runId, job: j.job_id }) });
  };

  return (
    <Panel title={t('runs.reproTitle')} className="repro-panel">
      <div className="repro-flow">
        <div className="repro-step">
          <code className="cmd mono">&gt; {command}</code>
          <CopyButton text={command} label={`${t('common.copy')} ${command}`} />
        </div>
        <ArrowRight size={16} aria-hidden="true" className="dim" />
        <div className="repro-step" aria-live="polite">
          {!active ? (
            <Button icon={<RotateCcw size={14} aria-hidden="true" />} onClick={start} disabledReason={!runId ? t('runs.selectRun') : reproduce.isPending ? t('common.loading') : undefined}>
              {t('runs.reproduce')}
            </Button>
          ) : newRun ? (
            <button type="button" className="link-btn mono" onClick={() => onSelect(newRun)}>
              {newRun}
            </button>
          ) : (
            <span className="muted">{t('runs.reproJob', { state: job ? t(`jobState.${job.state}`) : t('jobState.queued') })}</span>
          )}
        </div>
        <ArrowRight size={16} aria-hidden="true" className="dim" />
        <div className="repro-step" aria-live="polite">
          {report.data ? (
            report.data.identical ? (
              <Chip tone="green" icon={<CircleCheck size={14} aria-hidden="true" />}>
                {t('runs.reproIdentical')}
              </Chip>
            ) : (
              <Chip tone="magenta" icon={<CircleX size={14} aria-hidden="true" />}>
                {t('runs.reproDifferent')}
              </Chip>
            )
          ) : job && (job.state === 'failed' || job.state === 'cancelled') ? (
            <Chip tone="magenta">{t(`jobState.${job.state}`)}</Chip>
          ) : (
            <span className="muted">{t('runs.reproPending')}</span>
          )}
        </div>
      </div>
      {reproduce.error ? <ErrorNote error={toErrorPayload(reproduce.error)} compact /> : null}
      {report.data ? (
        <p className="small mono repro-hashes">
          sha256 {report.data.original_labels_sha256.slice(0, 16)}… → {report.data.new_labels_sha256.slice(0, 16)}…
        </p>
      ) : (
        <p className="muted small">{t('runs.reproHint')}</p>
      )}
    </Panel>
  );
}

function EnvironmentPanel({ manifest }: { manifest: RunManifest | undefined }) {
  const { t } = useTranslation();
  const rows: [string, string][] = manifest
    ? [
        ['python', manifest.environment.python],
        ...Object.entries(manifest.environment.packages),
        ['device', manifest.engine?.device ?? '—'],
        ['platform', manifest.environment.platform],
      ]
    : [];
  return (
    <Panel title={t('runs.envTitle')} className="env-panel" scrollable>
      {!manifest ? (
        <p className="muted pad">{t('runs.selectRun')}</p>
      ) : (
        <table className="dtable env-table">
          <caption className="visually-hidden">{t('runs.envTitle')}</caption>
          <tbody>
            {rows.map(([name, value]) => (
              <tr key={name}>
                <th scope="row" className="mono">
                  {name}
                </th>
                <td className="mono ellipsis" title={value}>
                  {value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- charts

function DriftPanel({ items, current }: { items: RunHistoryItem[]; current: RunHistoryItem | undefined }) {
  const { t, i18n } = useTranslation();
  const series = useMemo(() => (current ? driftSeries(items, current.ref) : []), [items, current]);
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 44, right: 14, top: 14, bottom: 34 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: { type: 'category', data: series.map((_, i) => String(i + 1)), name: t('runs.driftX'), nameLocation: 'middle', nameGap: 22, ...categoryAxisStyle() },
      yAxis: { type: 'value', scale: true, name: t('runs.driftY'), ...axisStyle(i18n.language) },
      series: [
        {
          type: 'line',
          name: t('runs.driftY'),
          data: series.map((p) =>
            p.runId === current?.run_id
              ? { value: p.count, symbolSize: 11, itemStyle: { color: CHART.magenta, borderColor: '#fff', borderWidth: 1 } }
              : { value: p.count },
          ),
          symbolSize: 6,
          lineStyle: { color: CHART.cyan, width: 1.5 },
          itemStyle: { color: CHART.cyan },
        },
      ],
    }),
    [series, current, t, i18n.language],
  );
  return (
    <Panel title={t('runs.driftTitle')} className="chart-panel drift-panel">
      {series.length === 0 ? (
        <p className="muted pad">{t('runs.selectRun')}</p>
      ) : (
        <EChart option={option} label={t('runs.driftLabel', { count: series.length, image: current?.image_name ?? '' })} className="runs-chart" />
      )}
    </Panel>
  );
}

function AreaPanel({ report }: { report: CompareReport | undefined }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const area = report?.area ?? null;
  const option = useMemo<ChartOption | null>(() => {
    const edges = area?.bin_edges ?? [];
    if (!area?.counts_a?.length || !area.counts_b) return null;
    const labels = area.counts_a.map((_, i) => formatNumber(((edges[i] ?? 0) + (edges[i + 1] ?? 0)) / 2, lang, 1));
    return {
      animation: false,
      grid: { left: 40, right: 10, top: 10, bottom: 34 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: { type: 'category', data: labels, name: t('runs.areaX', { unit: area.unit }), nameLocation: 'middle', nameGap: 22, ...categoryAxisStyle() },
      yAxis: { type: 'value', name: t('runs.areaY'), ...axisStyle(lang) },
      series: [
        { type: 'bar', name: shortRunId(report!.run_a), data: area.counts_a, itemStyle: { color: 'rgba(139, 92, 246, 0.75)' }, barGap: '-100%', barCategoryGap: '10%' },
        { type: 'bar', name: shortRunId(report!.run_b), data: area.counts_b, itemStyle: { color: 'rgba(34, 211, 238, 0.5)' } },
      ],
    };
  }, [area, report, t, lang]);
  const actions = area ? (
    <Chip tone="cyan">{t('runs.wasserstein', { value: formatNumber(area.wasserstein, lang, 3), unit: area.unit })}</Chip>
  ) : null;
  return (
    <Panel title={t('runs.areaTitle')} actions={actions} className="chart-panel area-panel">
      {!report || !option ? (
        <p className="muted pad">{t('runs.areaEmpty')}</p>
      ) : (
        <>
          <span className="chart-legend small">
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: 'rgba(139, 92, 246, 0.75)' }} aria-hidden="true" />
              {t('runs.areaA', { run: shortRunId(report.run_a) })}
            </span>
            <span className="legend-item">
              <span className="legend-swatch" style={{ background: 'rgba(34, 211, 238, 0.5)' }} aria-hidden="true" />
              {t('runs.areaB', { run: shortRunId(report.run_b) })}
            </span>
          </span>
          <EChart option={option} label={t('runs.areaLabel', { a: report.run_a, b: report.run_b })} className="runs-chart" />
          {report.matching ? (
            <p className="small mono">
              {t('runs.matching', {
                matched: report.matching.matched,
                onlyA: report.matching.only_a,
                onlyB: report.matching.only_b,
                iou: formatNumber(report.matching.mean_iou, lang, 3),
              })}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function RunsTab() {
  const { t } = useTranslation();
  const history = useRunHistory();
  const studioRun = useStudio((s) => s.runId);
  const nav = useNavigation();
  const items = useMemo(() => history.data ?? [], [history.data]);
  const [picked, setPicked] = useState<string | null>(null);
  const [basePick, setBasePick] = useState<{ for: string; base: string | null } | null>(null);

  const fallback = items.find((i) => i.run_id === studioRun && i.status !== 'cancelled')?.run_id ?? items.find((i) => i.status === 'succeeded')?.run_id ?? null;
  const current = picked && items.some((i) => i.run_id === picked) ? picked : fallback;
  const currentItem = items.find((i) => i.run_id === current);
  const base = basePick && basePick.for === current ? basePick.base : (currentItem?.parent_run ?? null);
  const compare = useCompare(base, current);
  const manifest = useRun(current);

  const select = (runId: string) => setPicked(runId);

  return (
    <div className="runs-grid">
      {history.error && !history.data ? <ErrorNote error={toErrorPayload(history.error)} /> : null}
      <RunHistoryPanel items={items} loading={history.isPending} selected={current} onSelect={select} />
      <Panel
        title={t('runs.lineageTitle')}
        actions={
          <>
            <LineageLegend />
            {current ? (
              <Button variant="ghost" className="btn-xs" icon={<ExternalLink size={12} aria-hidden="true" />} onClick={() => void nav.openRun(current)}>
                {t('runs.openInImages')}
              </Button>
            ) : null}
          </>
        }
        className="lineage-panel"
      >
        <LineageGraph runId={current} onSelect={select} />
      </Panel>
      <ManifestDiffPanel current={current} base={base} onBaseChange={(b) => current && setBasePick({ for: current, base: b })} candidates={items} />
      <div className="runs-row repro-row">
        <ReproducePanel runId={currentItem?.status === 'succeeded' ? current : null} onSelect={select} />
        <EnvironmentPanel manifest={manifest.data} />
      </div>
      <div className="runs-row chart-row">
        <DriftPanel items={items} current={currentItem} />
        <AreaPanel report={compare.data} />
      </div>
    </div>
  );
}

import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  AlertTriangle, Brackets, Check, CheckCircle2, CircleDot, Clock, Code2, Download, ExternalLink, FlaskConical, Folder,
  FolderOpen, FolderSearch, Grid3x3, HelpCircle, Layers, Percent, Play, Send, Sparkles, Activity, Upload, WifiOff,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload, urls } from '../../api/client';
import { plateWells } from '../../lib/experiment';
import { formatDateTimeUtc } from '../../lib/format';
import { estimateMinutes, formatMegabytes, medianFieldArea } from '../../lib/quick';
import { FolderDropError, droppedEntries, folderFromEntries, folderFromFileList, type FolderDropProblem } from '../../lib/folderDrop';
import { qk, useAnalyzeExperiment, useCancelBatch, useExperiment, useExperiments } from '../../api/queries';
import {
  LOCATE_MAX_FILES, PLATE_FORMATS, STATS_METRICS, type BatchInfo, type DetectionReport, type Experiment, type ExperimentOp,
  type LocateFolderRequest, type PlateFormat, type QuickExample, type QuickPresetId, type RunEstimate, type StatsMetric,
  type StatsResult,
} from '../../api/types';
import { useAssistantDraft } from '../../state/assistantDraft';
import { useStudio } from '../../state/studio';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';
import './home.css';

const FOLDER_DRAG_TYPE = 'application/x-bia-data-folder';
const FORMAT_CHIPS = ['.czi', '.nd2', '.lif', '.oir', '.vsi', '.tif', '.ome.tiff', '.ome.zarr'] as const;
const PRESET_ORDER: readonly QuickPresetId[] = ['count-nuclei', 'marker-positive', 'nuclear-intensity', 'cell-ring', 'colocalization', 'custom'];
const PRESET_ICONS: Record<QuickPresetId, ReactNode> = {
  'count-nuclei': <CircleDot size={18} aria-hidden="true" />,
  'marker-positive': <Percent size={18} aria-hidden="true" />,
  'nuclear-intensity': <Activity size={18} aria-hidden="true" />,
  'cell-ring': <Brackets size={18} aria-hidden="true" />,
  colocalization: <Layers size={18} aria-hidden="true" />,
  custom: <Code2 size={18} aria-hidden="true" />,
};
const HELP_QUESTIONS = ['positive', 'focus', 'export'] as const;
type ReportWithDigest = DetectionReport & { preview_digest: string };

// ----------------------------------------------------------------------------- stepper

function Stepper({ step }: { step: 1 | 2 | 3 | 4 }) {
  const { t } = useTranslation();
  const steps = ['addData', 'checkDetection', 'chooseAnalysis', 'results'] as const;
  return (
    <nav aria-label={t('home.steps')}>
      <ol className="home-stepper">
        {steps.map((key, index) => {
          const number = index + 1;
          const done = number < step;
          return (
            <li key={key} className={done ? 'done' : number === step ? 'current' : undefined} aria-current={number === step ? 'step' : undefined}>
              <span className="home-step-number" aria-hidden="true">{number}</span>
              <span>{t(`home.step.${key}`)}</span>
              {done ? <><Check size={16} aria-hidden="true" className="home-step-check" /><span className="visually-hidden"> ({t('home.stepDone')})</span></> : null}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

// ----------------------------------------------------------------------------- watch folder

function WatchFolder({ experiment, initialFolder }: { experiment: Experiment; initialFolder: string }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const id = experiment.experiment_id;
  const [folder, setFolder] = useState(initialFolder);
  const [settle, setSettle] = useState('30');
  const key = ['experiment-watch', id] as const;
  const status = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => api.watchStatus(id, signal),
    refetchInterval: ({ state }) => state.data?.active ? 1500 : false,
  });
  const change = useMutation({
    mutationFn: (active: boolean) => active
      ? api.startWatch(id, { folder: folder.trim(), settle_seconds: Number(settle) })
      : api.stopWatch(id),
    onSuccess: (value) => client.setQueryData(key, value),
  });
  const revision = status.data?.experiment_revision;
  useEffect(() => {
    if (revision != null && revision > experiment.revision) {
      void client.invalidateQueries({ queryKey: qk.experiment(id) });
    }
  }, [client, experiment.revision, id, revision]);
  const error = status.error ?? change.error;
  const active = status.data?.active ?? false;
  return (
    <>
      <form className="home-watch" onSubmit={(event) => {
        event.preventDefault();
        if (!change.isPending && (active || folder.trim())) change.mutate(!active);
      }}>
        <label className="home-channel-field">{t('home.watchPath')}
          <span className="home-path-input">
            <Folder size={15} aria-hidden="true" />
            <input className="input" value={active ? status.data?.folder ?? folder : folder}
              onChange={(event) => setFolder(event.target.value)} disabled={active || change.isPending} required maxLength={1024} />
          </span>
        </label>
        <label className="home-channel-field">{t('home.watchSettle')}
          <input className="input" type="number" min={1} max={600} step="any" value={settle}
            onChange={(event) => setSettle(event.target.value)} disabled={active || change.isPending} required />
        </label>
        <Button type="submit" variant={active ? 'default' : 'primary'} pressed={active} disabledReason={
          change.isPending ? t('home.watchUpdating') : !active && !folder.trim() ? t('home.folderHint') : undefined
        }>{t(active ? 'home.stopWatch' : 'home.startWatch')}</Button>
      </form>
      <p role="status" className="home-watch-state">
        <span className={`home-dot${active ? ' on' : ''}`} aria-hidden="true" />
        {active ? t('home.watchPending', { count: status.data?.pending ?? 0 }) : t('home.watchInactive')}
      </p>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {status.data?.error ? <p role="alert">{status.data.error}</p> : null}
      {status.data?.skipped.length ? (
        <ul className="home-compact-list">{status.data.skipped.map((item) => <li key={item.path}>{item.path} · {item.reason}</li>)}</ul>
      ) : null}
    </>
  );
}

function WatchPanel({ experimentId, initialFolder }: { experimentId: string | null; initialFolder: string }) {
  const { t } = useTranslation();
  const project = useExperiment(experimentId);
  return (
    <Panel title={t('home.watchFolder')} className="home-area-watch" bodyClassName="home-body">
      {project.data ? (
        <WatchFolder key={project.data.experiment_id} experiment={project.data} initialFolder={initialFolder} />
      ) : <p className="muted">{t('home.watchNeedsExperiment')}</p>}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- results summary and report

function ResultTiles({ experiment, stats, nuclei }: { experiment: Experiment; stats: StatsResult | undefined; nuclei: number | null }) {
  const { t, i18n } = useTranslation();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2 });
  const groups = stats?.groups.filter((group) => group.median != null) ?? [];
  const reference = groups.find((group) => group.condition === (stats?.reference ?? experiment.reference_condition));
  const shifted = reference
    ? groups.filter((group) => group !== reference)
      .sort((a, b) => Math.abs((b.median ?? 0) - (reference.median ?? 0)) - Math.abs((a.median ?? 0) - (reference.median ?? 0)))[0]
    : undefined;
  const flagged = stats?.qc.filter((check) => check.status === 'warn') ?? [];
  const flaggedWells = new Set(flagged.flatMap((check) => check.wells));
  const p = stats?.omnibus?.p_value;
  return (
    <ul className="home-tiles" aria-label={t('home.resultTiles')}>
      <li className="home-tile cyan"><Layers size={22} aria-hidden="true" />
        <span><strong>{nuclei == null ? '—' : number.format(nuclei)}</strong> {t('home.nucleiTile')}</span>
      </li>
      {stats && reference && shifted ? (
        <li className="home-tile magenta"><Percent size={22} aria-hidden="true" />
          <span>{t(`home.metrics.${stats.metric}`)}: {reference.name} <strong>{number.format(reference.median ?? 0)}</strong> → {shifted.name} <strong>{number.format(shifted.median ?? 0)}</strong></span>
        </li>
      ) : null}
      {stats ? (
        <li className="home-tile violet"><FlaskConical size={22} aria-hidden="true" />
          <span>{p == null ? t('home.noTest') : t('home.pTile', {
            test: t(`home.tests.${stats.omnibus?.test ?? 'kruskal_wallis'}`),
            p: p < 0.001 ? '< 0.001' : `= ${new Intl.NumberFormat(i18n.language, { maximumSignificantDigits: 2 }).format(p)}`,
          })}</span>
        </li>
      ) : null}
      {stats ? (
        <li className={`home-tile ${flagged.length ? 'amber' : 'green'}`}>
          {flagged.length ? <AlertTriangle size={22} aria-hidden="true" /> : <CheckCircle2 size={22} aria-hidden="true" />}
          <span>{flagged.length ? t('home.qcTile', { count: flaggedWells.size }) : t('home.qcPass')}</span>
        </li>
      ) : null}
    </ul>
  );
}

function figureFile(stats: StatsResult, name: string): string | null {
  if (stats.files.screen?.includes(`screen_${name}.svg`)) return `screen_${name}.svg`;
  return stats.files.figures.includes(`${name}.svg`) ? `${name}.svg` : null;
}

function PlateResults({ experiment, info }: { experiment: Experiment; info?: BatchInfo | undefined }) {
  const { t, i18n } = useTranslation();
  const batchId = experiment.analysis.batch_id;
  const active = info?.state === 'queued' || info?.state === 'running';
  const projections = info?.items.filter((item) => item.state === 'succeeded' && item.focus_z === 'max').length ?? 0;
  const cancel = useCancelBatch();
  const wells = useQuery({
    queryKey: qk.experimentWells(experiment.experiment_id, experiment.revision, info?.counts.succeeded ?? 0),
    queryFn: ({ signal }) => api.experimentWells(experiment.experiment_id, signal),
    enabled: Boolean(info && !active && info.counts.succeeded > 0),
  });
  const table = wells.data?.revision === experiment.revision && wells.data.batch_id === batchId ? wells.data : undefined;
  const primary = experiment.analysis.preset?.metric ?? (experiment.analysis.marker_channel == null ? 'count' : 'positive_pct');
  const needsThreshold = primary === 'positive_pct' && table?.positive_threshold == null;
  const metric = needsThreshold ? 'marker_mean' : primary;
  const stats = useQuery({
    queryKey: qk.experimentStats(experiment.experiment_id, experiment.revision, info?.counts.succeeded ?? 0, metric, 'kruskal_dunn'),
    queryFn: ({ signal }) => api.experimentStats(experiment.experiment_id, { metric, test_family: 'kruskal_dunn' }, signal),
    enabled: table !== undefined,
  });
  const result = stats.data?.revision === experiment.revision && stats.data.batch_id === batchId ? stats.data : undefined;
  const groups = result?.groups;
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 2 });
  const format = (value: number | null | undefined) => value == null ? '—' : number.format(value);
  const conditions = new Map(experiment.conditions.map((condition) => [condition.id, condition.name]));
  const error = cancel.error ?? wells.error ?? stats.error;
  const progress = info && info.counts.total ? Math.round((100 * (info.counts.succeeded + info.counts.failed)) / info.counts.total) : 0;
  const nuclei = table ? table.rows.reduce((sum, row) => sum + (row.excluded ? 0 : row.count ?? 0), 0) : null;
  // One example field per condition (at most three), from the batch that produced these results.
  const wellOf = new Map(experiment.images.map((image) => [image.ref, image.well]));
  const conditionOf = new Map(experiment.wells.map((well) => [well.well, well.condition]));
  const examples: { name: string; runId: string; label: string }[] = [];
  const seen = new Set<string>();
  for (const item of info?.items ?? []) {
    if (examples.length >= 3 || item.state !== 'succeeded' || !item.run_id) continue;
    const well = wellOf.get(item.ref);
    const condition = well ? conditionOf.get(well) ?? '' : '';
    if (seen.has(condition)) continue;
    seen.add(condition);
    examples.push({ name: item.name, runId: item.run_id, label: [well, conditions.get(condition)].filter(Boolean).join(' · ') || item.name });
  }
  const conditionsFigure = result ? figureFile(result, 'conditions') : null;

  if (!batchId) return null;
  return (
    <>
      <Panel title={t('home.resultsSummary')} className="home-area-results" bodyClassName="home-body" actions={
        info ? <span className="small muted">{t(`batch.state.${info.state}`)}</span> : null
      }>
        {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
        {info ? (
          <div className="home-progress-row">
            <span className="progress" role="progressbar" aria-label={t('home.plateProgressLabel')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
              <span className={`progress-fill${active ? ' fill-running' : ''}`} style={{ width: `${progress}%` }} />
            </span>
            <p role="status">{t('home.plateProgress', { done: info.counts.succeeded, total: info.counts.total, failed: info.counts.failed })}</p>
            {active ? <Button type="button" onClick={() => cancel.mutate(info.batch_id)} disabledReason={
              cancel.isPending ? t('home.cancellingPlate') : undefined
            }>{t('batch.cancel')}</Button> : null}
          </div>
        ) : null}
        {wells.isFetching && !table ? <p role="status">{t('home.readingPlateResults')}</p> : null}
        {projections > 0 ? <p role="status">{t('home.focusFallbackCount', { count: projections })}</p> : null}
        {table ? <ResultTiles experiment={experiment} stats={result} nuclei={nuclei} /> : null}
        {table && needsThreshold ? <p>{t('home.thresholdRequired')}</p> : null}
        {table ? (
          <div className="home-results-grid">
            <figure className="home-figure">
              <figcaption>{t('home.conditionFigure', { metric: t(`home.metrics.${metric}`) })}</figcaption>
              {result && conditionsFigure ? (
                <img src={urls.experimentFile(result.files.url, conditionsFigure)} alt={t('home.conditionFigure', { metric: t(`home.metrics.${metric}`) })} />
              ) : <p className="muted">{t('home.readingPlateResults')}</p>}
            </figure>
            <figure className="home-figure">
              <figcaption>{t('home.exampleWells')}</figcaption>
              <ul className="home-examples">
                {examples.map((example) => (
                  <li key={example.runId}>
                    <span className="home-example-label">{example.label}</span>
                    <img src={urls.artifact(example.runId, 'overlay.png')} alt={t('home.overlay', { name: example.name })} loading="lazy" />
                  </li>
                ))}
              </ul>
            </figure>
          </div>
        ) : null}
        {groups?.length ? (
          <table className="dtable home-condition-table">
            <caption>{t('home.conditionResults')}</caption>
            <thead><tr>
              <th scope="col">{t('home.condition')}</th>
              <th scope="col" className="num">{t('home.wellsAnalysed')}</th>
              <th scope="col" className="num">{t('home.conditionMedian', { metric: t(`home.metrics.${metric}`) })}</th>
            </tr></thead>
            <tbody>{groups.map((group) => (
              <tr key={group.condition}><th scope="row">{group.name}</th>
                <td className="num">{format(group.n_wells)}</td><td className="num">{format(group.median)}</td>
              </tr>
            ))}</tbody>
          </table>
        ) : null}
        {table ? (
          <details className="home-details">
            <summary>{t('home.wellResultsCount', { count: table.rows.length })}</summary>
            <div className="home-field-scroll" tabIndex={0} role="group" aria-label={t('home.wellResults')}>
              <table className="dtable">
                <thead><tr>
                  <th scope="col">{t('home.well')}</th>
                  <th scope="col">{t('home.condition')}</th>
                  <th scope="col">{t('home.fieldsAnalysed')}</th>
                  <th scope="col" className="num">{t('home.objects')}</th>
                  {primary !== 'count' ? <th scope="col" className="num">{t(`home.metrics.${primary}`)}</th> : null}
                  {needsThreshold ? <th scope="col" className="num">{t('home.metrics.marker_mean')}</th> : null}
                </tr></thead>
                <tbody>{table.rows.map((row) => (
                  <tr key={row.well}>
                    <th scope="row">{row.well}</th>
                    <td>{row.condition ? conditions.get(row.condition) ?? row.condition : '—'}</td>
                    <td>{row.excluded ? t('home.excluded') : `${format(row.analysed_images)} / ${format(row.images)}`}</td>
                    <td className="num">{format(row.count)}</td>
                    {primary !== 'count' ? <td className="num">{format(row[primary])}</td> : null}
                    {needsThreshold ? <td className="num">{format(row.marker_mean)}</td> : null}
                  </tr>
                ))}</tbody>
              </table>
            </div>
          </details>
        ) : null}
      </Panel>
      {result ? <AutoReport experiment={experiment} result={result} /> : null}
    </>
  );
}

function AutoReport({ experiment, result }: { experiment: Experiment; result: StatsResult }) {
  const { t } = useTranslation();
  const figure = figureFile(result, 'conditions');
  const svgs = result.files.figures.filter((name) => name.endsWith('.svg'));
  return (
    <Panel title={t('home.autoReport')} className="home-area-report" bodyClassName="home-report">
      <article className="home-report-card" aria-label={t('home.analysisReport')}>
        <h3>{experiment.name}</h3>
        <p className="muted small">{t('home.analysisReport')}</p>
        {figure ? <img src={urls.experimentFile(result.files.url, figure)} alt="" /> : null}
        <p className="small">{t('home.reportContents')}</p>
      </article>
      <div className="home-methods">
        <h3>{t('home.methods')}</h3>
        <p className="home-methods-text">{result.methods_text}</p>
        <div className="home-actions">
          <CopyButton text={result.methods_text} label={t('experiment.copyMethods')} />
          <a className="btn btn-default" href={urls.experimentFile(result.files.url, 'report.pdf', true)}>
            <Download size={15} aria-hidden="true" />{t('home.downloadReportPdf')}
          </a>
          <a className="btn btn-default" href={urls.experimentFile(result.files.url, 'report.html', true)}>
            <Download size={15} aria-hidden="true" />{t('home.downloadReportHtml')}
          </a>
          {svgs.map((name) => (
            <a key={name} className="btn btn-default" href={urls.experimentFile(result.files.url, name, true)}>
              <Download size={15} aria-hidden="true" />{t('home.exportFigure', { name: name.replace(/\.svg$/, '').replace(/_/g, ' ') })}
            </a>
          ))}
        </div>
      </div>
    </Panel>
  );
}

function PlateLayout({ experiment, disabled }: { experiment: Experiment; disabled: boolean }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const layout = useMutation({
    mutationFn: async (change: File | ExperimentOp) => api.editExperiment(experiment.experiment_id, {
      expected_revision: experiment.revision,
      ops: [change instanceof File ? { op: 'import_layout', csv: await change.text() } : change],
    }),
    onSuccess: (doc) => {
      queryClient.setQueryData(qk.experiment(doc.experiment_id), doc);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
    },
  });
  const picker = useRef<HTMLInputElement>(null);
  const labelId = useId();
  return (
    <div className="home-form">
      <div className="home-channel-field" role="group" aria-labelledby={labelId}>
        <span id={labelId}>{t('home.plateLayout')}</span>
        <Button type="button" icon={<Upload size={15} aria-hidden="true" />} onClick={() => picker.current?.click()}
          disabledReason={layout.isPending ? t('home.confirming') : disabled ? t('home.plateInProgress') : undefined}>
          {t('home.importLayout')}
        </Button>
        {/* The native input shows browser-language text; the button above is its accessible control. */}
        <input ref={picker} type="file" accept=".csv,text/csv" className="visually-hidden" tabIndex={-1} aria-hidden="true"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) layout.mutate(file);
            event.target.value = '';
          }} />
        <span className="muted small">{experiment.conditions.length
          ? t('home.layoutConditions', { count: experiment.conditions.length }) : t('home.noLayout')}</span>
      </div>
      {experiment.conditions.length ? (
        <label className="home-channel-field">{t('home.referenceCondition')}
          <select className="input" value={experiment.reference_condition ?? ''} disabled={disabled || layout.isPending}
            onChange={(event) => layout.mutate({ op: 'set_reference', condition: event.target.value })}>
            <option value="" disabled>{t('home.chooseReference')}</option>
            {experiment.conditions.map((condition) => <option value={condition.id} key={condition.id}>{condition.name}</option>)}
          </select>
        </label>
      ) : null}
      {layout.error ? <ErrorNote error={toErrorPayload(layout.error)} compact /> : null}
    </div>
  );
}

// ----------------------------------------------------------------------------- auto-detection

function SummaryRow({ ok, label, children }: { ok: boolean; label: string; children: ReactNode }) {
  return (
    <div className={`home-summary-row${ok ? '' : ' amber'}`}>
      <dt>{ok ? <CheckCircle2 size={15} aria-hidden="true" /> : <AlertTriangle size={15} aria-hidden="true" />}{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

function DetectionSummary({ report, channels, diameter }: {
  report: DetectionReport;
  channels: DetectionReport['fields'][number]['channels'];
  diameter: number | null;
}) {
  const { t, i18n } = useTranslation();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 4 });
  const perWell = new Map<string, number>();
  for (const field of report.fields) if (field.well) perWell.set(field.well, (perWell.get(field.well) ?? 0) + 1);
  const fieldCounts = [...new Set(perWell.values())].sort((a, b) => a - b);
  const depth = Math.max(...report.fields.map((field) => field.size_z));
  const sizes = [...new Set(report.fields.map((field) => field.pixel_size ? `${number.format(field.pixel_size.x)} × ${number.format(field.pixel_size.y)} µm` : ''))];
  const unmapped = report.fields.filter((field) => !field.well).length;
  return (
    <dl className="home-summary-list">
      <SummaryRow ok label={t('home.summary.format')}>
        {Object.entries(report.formats).map(([format, count]) => `${format} · ${number.format(count)}`).join(', ')}
      </SummaryRow>
      <SummaryRow ok={report.plate_format != null} label={t('home.summary.plate')}>
        {report.plate_format ? t('home.plate', { count: report.plate_format }) : t('home.summary.plateUnknown')}
      </SummaryRow>
      <SummaryRow ok={!unmapped} label={t('home.summary.fieldsPerWell')}>
        {fieldCounts.length ? fieldCounts.map((count) => number.format(count)).join('–') : '—'}
        {unmapped ? ` · ${t('home.summary.unmapped', { count: unmapped })}` : ''}
      </SummaryRow>
      <SummaryRow ok label={t('home.summary.z')}>
        {depth > 1 ? t('home.summary.zFocus', { count: depth }) : number.format(depth)}
      </SummaryRow>
      {channels.map((channel) => (
        <SummaryRow key={channel.index} ok={channel.confidence === 'high'} label={channel.name}>
          → {t(`home.roles.${channel.role}`)}{channel.confidence === 'high' ? '' : ` (${t('home.lowConfidence')})`}
        </SummaryRow>
      ))}
      <SummaryRow ok={!sizes.includes('')} label={t('home.summary.pixelSize')}>
        {sizes.filter(Boolean).join(', ') || t('home.summary.pixelMissing')}
        {sizes.includes('') && sizes.length > 1 ? ` · ${t('home.summary.pixelMissing')}` : ''}
      </SummaryRow>
      <SummaryRow ok label={t('home.summary.diameter')}>
        {diameter == null ? t('home.summary.diameterAuto') : `${number.format(diameter)} px`}
      </SummaryRow>
      {report.skipped.length ? (
        <SummaryRow ok={false} label={t('home.skipped')}>{number.format(report.skipped.length)}</SummaryRow>
      ) : null}
    </dl>
  );
}

function DetectionTable({ report }: { report: DetectionReport }) {
  const { t, i18n } = useTranslation();
  const number = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 4 });
  return (
    <>
      <details className="home-details">
        <summary>{t('home.detectedImages', { count: report.fields.length })}</summary>
        {report.fields.length > 0 ? (
          <div className="home-field-scroll" tabIndex={0} role="group" aria-label={t('home.detectedImagesTable')}>
            <table className="dtable">
              <thead>
                <tr>
                  <th scope="col">{t('home.image')}</th>
                  <th scope="col">{t('home.format')}</th>
                  <th scope="col">{t('home.well')}</th>
                  <th scope="col">{t('home.channels')}</th>
                  <th scope="col">{t('home.pixelSize')}</th>
                  <th scope="col" className="num">{t('home.planes')}</th>
                </tr>
              </thead>
              <tbody>
                {report.fields.map((field) => (
                  <tr key={field.ref}>
                    <th scope="row" title={field.ref}>{field.name}</th>
                    <td>{field.format}</td>
                    <td className="mono">{field.well ?? '—'}</td>
                    <td>
                      <ul className="home-channel-list">
                        {field.channels.map((channel) => (
                          <li key={channel.index}>
                            <span>{channel.name}</span>
                            <Chip tone={channel.confidence === 'low' ? 'amber' : 'cyan'} title={channel.reason}>
                              {t(`home.roles.${channel.role}`)}
                              {channel.confidence === 'low' ? <span className="visually-hidden"> ({t('home.lowConfidence')})</span> : null}
                            </Chip>
                          </li>
                        ))}
                      </ul>
                    </td>
                    <td className="mono">{field.pixel_size ? [number.format(field.pixel_size.x), number.format(field.pixel_size.y)].join(' × ') + ' µm' : '—'}</td>
                    <td className="num">{number.format(field.size_z)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : <p className="muted">{t('home.empty')}</p>}
      </details>
      {report.skipped.length > 0 ? (
        <details className="home-details">
          <summary>{t('home.skipped')} ({number.format(report.skipped.length)})</summary>
          <ul className="home-compact-list">
            {report.skipped.map((file) => <li key={file.path}><span className="mono">{file.path}</span> · {file.reason}</li>)}
          </ul>
        </details>
      ) : null}
    </>
  );
}

// ----------------------------------------------------------------------------- confirm, preset and analysis

/** "about 57 min · from your recent runs on CPU (n = 20)", or a neutral text without comparable runs. */
function EstimateText({ estimate, pending }: { estimate: RunEstimate | undefined; pending: boolean }) {
  const { t } = useTranslation();
  if (pending) return <span className="muted">{t('home.estimate.loading')}</span>;
  if (estimate?.seconds == null || !estimate.device) return <span className="muted">{t('home.estimate.none')}</span>;
  return (
    <span>
      <strong>{t('home.estimate.about', { count: estimateMinutes(estimate.seconds) })}</strong>
      {' · '}{t('home.estimate.basis', { count: estimate.runs, device: t(`home.estimate.devices.${estimate.device}`) })}
    </span>
  );
}

function QuickControls({ report, onExperiment }: { report: ReportWithDigest; onExperiment: (id: string) => void }) {
  const { t } = useTranslation();
  const channelId = useId();
  const queryClient = useQueryClient();
  const channels = (report.fields[0]?.channels ?? []).filter((channel) =>
    report.fields.every((field) => field.channels.some((entry) => entry.index === channel.index)),
  );
  function suggested(role: 'nuclei' | 'marker') {
    const matches = channels.filter((channel) => report.fields.every((field) =>
      field.channels.some((entry) => entry.index === channel.index && entry.role === role && entry.confidence === 'high'),
    ));
    const [match, second] = matches;
    return match && !second ? String(match.index) : '';
  }
  const [name, setName] = useState(() => report.folder.split(/[\\/]/).filter(Boolean).at(-1)?.slice(0, 120) ?? '');
  const [nuclei, setNuclei] = useState(() => suggested('nuclei'));
  const [marker, setMarker] = useState(() => suggested('marker'));
  const [secondMarker, setSecondMarker] = useState('');
  const [plate, setPlate] = useState<PlateFormat | ''>(report.plate_format ?? '');
  const [wellOverrides, setWellOverrides] = useState<Record<string, string>>({});
  const availableWells = plate ? plateWells(plate) : [];
  const allMapped = report.fields.every((field) => availableWells.includes(wellOverrides[field.ref] ?? field.well ?? ''));
  const [presetId, setPresetId] = useState<QuickPresetId>('marker-positive');
  const [customMetric, setCustomMetric] = useState<StatsMetric>('count');
  const [diameter, setDiameter] = useState('');
  const [zMode, setZMode] = useState<'focus' | 'middle' | 'max' | 'fixed'>('focus');
  const [fixedZ, setFixedZ] = useState('0');
  const hasStack = report.fields.some((field) => field.size_z > 1);
  const lastCommonZ = report.fields.reduce((last, field) => Math.min(last, field.size_z - 1), Infinity);
  const estimate = useMutation({ mutationFn: api.estimateDiameter });
  const estimatedDiameter = estimate.variables?.plane?.c === Number(nuclei) && nuclei ? estimate.data : undefined;
  const [ring, setRing] = useState('5');
  const [threshold, setThreshold] = useState('');
  const catalog = useQuery({ queryKey: ['quick-presets'], queryFn: ({ signal }) => api.quickPresets(signal), staleTime: Infinity });
  const [undo, setUndo] = useState<Experiment['analysis']>();
  const confirm = useMutation({
    mutationFn: api.confirmQuickDetection,
    onSuccess: (doc) => {
      queryClient.setQueryData(qk.experiment(doc.experiment_id), doc);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
      onExperiment(doc.experiment_id);
    },
  });
  const trial = useMutation({
    mutationFn: ({ experiment_id, revision }: { experiment_id: string; revision: number }) =>
      api.startQuickTrial(experiment_id, revision),
  });
  const edit = useMutation({
    mutationFn: ({ experiment, restore }: { experiment: Experiment; restore?: Experiment['analysis'] }) =>
      api.editExperiment(experiment.experiment_id, {
        expected_revision: experiment.revision,
        ops: [{
          op: 'set_analysis',
          nuclear_channel: restore?.nuclear_channel ?? Number(nuclei),
          marker_channel: requiresMarker ? (restore ? restore.marker_channel ?? null : Number(marker)) : null,
          clear_marker: !requiresMarker,
        }],
      }),
    onSuccess: (experiment, variables) => {
      setUndo(variables.restore ? undefined : variables.experiment.analysis);
      setNuclei(String(experiment.analysis.nuclear_channel));
      setMarker(experiment.analysis.marker_channel == null ? '' : String(experiment.analysis.marker_channel));
      trial.reset();
      queryClient.setQueryData(qk.experiment(experiment.experiment_id), experiment);
      void queryClient.invalidateQueries({ queryKey: qk.experimentList });
    },
  });
  const project = useExperiment(confirm.data?.experiment_id ?? null);
  const experiment = project.data ?? confirm.data;
  const preset = experiment?.analysis.preset ?? catalog.data?.find((recipe) => recipe.id === presetId);
  const custom = !experiment && presetId === 'custom';
  const requiresMarker = custom ? !['count', 'area'].includes(customMetric) : preset?.requires_marker ?? true;
  const plateAnalysis = useMutation({
    mutationFn: (doc: Experiment) => api.analyzeExperiment(doc.experiment_id, {
      expected_revision: doc.revision,
      nuclear_channel: doc.analysis.nuclear_channel,
      marker_channel: doc.analysis.marker_channel ?? null,
      z: doc.analysis.z ?? null,
      best_focus: doc.analysis.best_focus ?? false,
      params: doc.analysis.params,
    }),
    onSuccess: async (info, doc) => {
      queryClient.setQueryData(qk.batch(info.batch_id), info);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: qk.experiment(doc.experiment_id) }),
        queryClient.invalidateQueries({ queryKey: qk.experimentList }),
        queryClient.invalidateQueries({ queryKey: qk.batchList }),
      ]);
    },
  });
  const plateBatch = useQuery({
    queryKey: qk.batch(experiment?.analysis.batch_id ?? ''),
    queryFn: ({ signal }) => api.batch(experiment!.analysis.batch_id!, signal),
    enabled: Boolean(experiment?.analysis.batch_id),
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const plateActive = ['queued', 'running'].includes(plateBatch.data?.state ?? '');
  const twoMarkers = preset?.metric === 'colocalization';
  const secondary = experiment ? String(experiment.analysis.second_marker_channel ?? '') : secondMarker;
  const choicesValid = Boolean(preset && nuclei && (!requiresMarker || (marker && nuclei !== marker)) &&
    (!twoMarkers || (secondary && secondary !== nuclei && secondary !== marker)));
  const channelsChanged = experiment != null &&
    (nuclei !== String(experiment.analysis.nuclear_channel) ||
      (requiresMarker && marker !== String(experiment.analysis.marker_channel)));
  const batchId = trial.data?.batch_id;
  const batch = useQuery({
    queryKey: ['home-quick-trial', batchId],
    queryFn: ({ signal }) => api.batch(batchId!, signal),
    enabled: Boolean(batchId),
    initialData: trial.data,
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const error = edit.error ?? confirm.error ?? trial.error ?? batch.error ?? project.error ?? plateAnalysis.error ?? plateBatch.error ?? catalog.error;
  const presets = PRESET_ORDER.filter((id) => catalog.data?.some((recipe) => recipe.id === id));
  const selectedPreset = experiment?.analysis.preset?.id ?? presetId;
  const fieldArea = medianFieldArea(report.fields);
  const timing = useQuery({
    queryKey: ['quick-estimate', report.fields.length, fieldArea],
    queryFn: ({ signal }) => api.quickEstimate(report.fields.length, fieldArea ?? 1, signal),
    enabled: report.fields.length > 0 && fieldArea != null,
    staleTime: 60_000,
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!choicesValid || confirm.isPending || edit.isPending || trial.isPending || plateAnalysis.isPending || plateActive) return;
    if (experiment) {
      if (channelsChanged) edit.mutate({ experiment });
      return;
    }
    if (!name.trim() || !plate || !allMapped) return;
    confirm.mutate({
      folder: report.folder, name: name.trim(), preview_digest: report.preview_digest,
      nuclear_channel: Number(nuclei), marker_channel: requiresMarker ? Number(marker) : null,
      second_marker_channel: twoMarkers ? Number(secondMarker) : null,
      plate_format: plate, preset: presetId,
      well_overrides: wellOverrides,
      diameter_px: diameter === '' ? null : Number(diameter),
      z: zMode === 'fixed' ? Number(fixedZ) : zMode === 'focus' ? null : zMode,
      ...(custom ? { custom: {
        metric: customMetric,
        diameter_px: null,
        ring_px: Number(ring),
        positive_threshold: customMetric === 'positive_pct' && threshold !== '' ? Number(threshold) : null,
      } } : {}),
    });
  }

  const submitReason = confirm.isPending || edit.isPending ? t('home.confirming') : trial.isPending ? t('home.startingTrial')
    : plateAnalysis.isPending || plateActive ? t('home.plateInProgress')
    : !choicesValid ? t(twoMarkers ? 'home.chooseThreeChannels' : requiresMarker ? 'home.chooseDistinct' : 'home.chooseNuclei') : experiment
      ? (!channelsChanged ? t('home.changeChannels') : undefined)
      : (!name.trim() || !plate ? t('home.completeSetup') : !allMapped ? t('home.assignAllWells') : undefined);

  return (
    <>
      <form className="home-contents" onSubmit={submit}>
        <Panel title={t('home.detectionTitle')} className="home-area-detect" bodyClassName="home-body">
          <DetectionSummary report={report} channels={channels}
            diameter={experiment ? experiment.analysis.params.diameter_px ?? null : diameter === '' ? null : Number(diameter)} />
          {report.warnings.length > 0 ? (
            <ul className="home-detection-warnings">
              {report.warnings.map((warning) => (
                <li key={warning.code}><AlertTriangle size={15} aria-hidden="true" />{t(`home.warnings.${warning.code}`)}</li>
              ))}
            </ul>
          ) : null}
          <DetectionTable report={report} />
          {!report.fields.length || !channels.length ? <p className="muted">{t('home.needsMapping')}</p> : (
            <details className="home-details" open={!experiment || undefined}>
              <summary>{t('home.reviewDetection')}</summary>
              <div className="home-form">
                {experiment ? null : (
                  <>
                    <label className="home-channel-field">{t('home.experimentName')}
                      <input className="input" value={name} onChange={(event) => setName(event.target.value)} maxLength={120} required />
                    </label>
                    <label className="home-channel-field">{t('home.plateFormat')}
                      <select className="input" value={plate} onChange={(event) => setPlate(PLATE_FORMATS.find((format) => format === Number(event.target.value)) ?? '')} required>
                        <option value="">{t('home.selectPlate')}</option>
                        {PLATE_FORMATS.map((format) => <option key={format} value={format}>{format}</option>)}
                      </select>
                    </label>
                  </>
                )}
                {([
                  ['nuclei', nuclei, setNuclei],
                  ['marker', marker, setMarker],
                ] as const).filter(([role]) => role === 'nuclei' || requiresMarker).map(([role, value, setValue]) => (
                  <div className="home-channel-field" key={role}>
                    <label htmlFor={`${channelId}-${role}`}>{t(`home.channelLabels.${role}`)}</label>
                    <select id={`${channelId}-${role}`} className="input" value={value} onChange={(event) => setValue(event.target.value)} required>
                      <option value="">{t('home.selectChannel')}</option>
                      {channels.map((channel) => <option key={channel.index} value={channel.index}>{channel.index + 1} · {channel.name}</option>)}
                    </select>
                  </div>
                ))}
                {twoMarkers ? (
                  <label className="home-channel-field">{t('home.secondMarker')}
                    <select className="input" value={secondary} onChange={(event) => setSecondMarker(event.target.value)} required disabled={Boolean(experiment)}>
                      <option value="">{t('home.selectChannel')}</option>
                      {channels.map((channel) => <option key={channel.index} value={channel.index}>{channel.index + 1} · {channel.name}</option>)}
                    </select>
                  </label>
                ) : null}
              </div>
              {!experiment ? (
                <div className="home-form">
                  <label className="home-channel-field">{t('home.customDiameter')}
                    <input className="input" type="number" min={3} max={300} step="any" value={diameter}
                      onChange={(event) => setDiameter(event.target.value)} />
                  </label>
                  <Button type="button" disabledReason={estimate.isPending ? t('home.estimatingDiameter') : !nuclei ? t('home.chooseNuclei') : undefined}
                    onClick={() => {
                      const first = report.fields[0];
                      if (first && nuclei) estimate.mutate({ ref: first.ref, plane: { c: Number(nuclei), z: null } });
                    }}>{t('home.estimateDiameter')}</Button>
                  {estimatedDiameter ? (
                    <Button type="button" onClick={() => setDiameter(String(estimatedDiameter.suggested_px))}>
                      {t('home.useDiameter', { value: estimatedDiameter.suggested_px })}
                    </Button>
                  ) : null}
                  {estimate.error ? <ErrorNote error={toErrorPayload(estimate.error)} compact /> : null}
                  {hasStack ? (
                    <>
                      <label className="home-channel-field" htmlFor={`${channelId}-z-mode`}>{t('home.zMode')}
                        <select id={`${channelId}-z-mode`} className="input" value={zMode} onChange={(event) => {
                          const mode = event.target.value;
                          if (mode === 'focus' || mode === 'middle' || mode === 'max' || mode === 'fixed') setZMode(mode);
                        }}>
                          <option value="focus">{t('home.zFocus')}</option>
                          <option value="middle">{t('home.zMiddle')}</option>
                          <option value="max">{t('home.zMax')}</option>
                          <option value="fixed">{t('home.zFixed')}</option>
                        </select>
                      </label>
                      {zMode === 'fixed' ? (
                        <label className="home-channel-field">{t('home.zIndex')}
                          <input className="input" type="number" value={fixedZ} min={0} max={lastCommonZ} step={1} required
                            onChange={(event) => setFixedZ(event.target.value)} />
                        </label>
                      ) : null}
                    </>
                  ) : null}
                </div>
              ) : null}
              {!experiment && plate ? (
                <details className="home-well-overrides" open={!allMapped || undefined}>
                  <summary>{t('home.reviewWells')}</summary>
                  <datalist id={`${channelId}-wells`}>
                    {availableWells.map((value) => <option value={value} key={value} />)}
                  </datalist>
                  <div className="home-field-scroll">
                    {report.fields.map((field) => {
                      const well = wellOverrides[field.ref] ?? field.well ?? '';
                      return (
                        <label className="home-form" key={field.ref}>
                          {field.name}
                          <input className="input" list={`${channelId}-wells`} value={well} required maxLength={3}
                            onChange={(event) => {
                              const selected = event.target.value.trim().toUpperCase();
                              setWellOverrides((current) => {
                                const next = { ...current };
                                if (selected === field.well) delete next[field.ref];
                                else next[field.ref] = selected;
                                return next;
                              });
                            }} placeholder={t('home.chooseWell')} />
                        </label>
                      );
                    })}
                  </div>
                </details>
              ) : null}
              {experiment ? (
                <div className="home-actions">
                  <Button type="submit" disabledReason={submitReason}>{t('home.saveChannels')}</Button>
                  {undo ? (
                    <Button type="button" onClick={() => edit.mutate({ experiment, restore: undo })}
                      disabledReason={edit.isPending ? t('home.confirming') : trial.isPending ? t('home.startingTrial')
                        : plateAnalysis.isPending || plateActive ? t('home.plateInProgress') : undefined}>
                      {t('home.undoChannels')}
                    </Button>
                  ) : null}
                </div>
              ) : null}
            </details>
          )}
          {experiment ? <p role="status" className="home-saved"><CheckCircle2 size={15} aria-hidden="true" />{t('home.saved', { name: experiment.name, revision: experiment.revision })}</p> : null}
        </Panel>

        <Panel title={t('home.chooseAnalysis')} className="home-area-analysis" bodyClassName="home-body">
          <fieldset className="home-presets" disabled={Boolean(experiment) || !catalog.data}>
            <legend className="visually-hidden">{t('home.analysisPreset')}</legend>
            {presets.map((id) => (
              <label key={id} className={`home-preset${selectedPreset === id ? ' selected' : ''}`}>
                <input type="radio" name={`${channelId}-preset`} value={id} checked={selectedPreset === id}
                  onChange={() => setPresetId(id)} />
                <span className="home-preset-title">{PRESET_ICONS[id]}{t(`home.presets.${id}`)}</span>
                <span className="home-preset-line"><Download size={14} aria-hidden="true" />{t('home.presetInputs')}: {t(`home.presetDetails.${id}.inputs`)}</span>
                <span className="home-preset-line"><Sparkles size={14} aria-hidden="true" />{t('home.presetOutputs')}: {t(`home.presetDetails.${id}.outputs`)}</span>
                <span className="home-preset-line"><Clock size={14} aria-hidden="true" /><EstimateText estimate={timing.data} pending={timing.isPending && timing.fetchStatus !== 'idle'} /></span>
              </label>
            ))}
          </fieldset>
          {custom ? (
            <div className="home-form">
              <label className="home-channel-field">{t('home.customMetric')}
                <select className="input" value={customMetric} onChange={(event) => {
                  const metric = STATS_METRICS.find((item) => item === event.target.value);
                  if (metric) setCustomMetric(metric);
                }}>
                  {STATS_METRICS.map((metric) => <option key={metric} value={metric}>{t(`home.metrics.${metric}`)}</option>)}
                </select>
              </label>
              {requiresMarker ? (
                <label className="home-channel-field">{t('home.customRing')}
                  <input className="input" type="number" min={1} max={50} step={1} value={ring} required onChange={(event) => setRing(event.target.value)} />
                </label>
              ) : null}
              {customMetric === 'positive_pct' ? (
                <label className="home-channel-field">{t('home.customThreshold')}
                  <input className="input" type="number" step="any" value={threshold} onChange={(event) => setThreshold(event.target.value)} />
                </label>
              ) : null}
            </div>
          ) : null}
          {experiment ? (
            <>
              {experiment.analysis.params.diameter_px != null ? <p>{t('home.savedDiameter', { value: experiment.analysis.params.diameter_px })}</p> : null}
              {experiment.analysis.best_focus ? <p>{t('home.bestFocus')}</p> : null}
              <PlateLayout experiment={experiment} disabled={edit.isPending || plateAnalysis.isPending || plateActive} />
            </>
          ) : null}
          <div className="home-actions home-primary-actions">
            {experiment ? (
              <>
                <Button type="button" variant="primary" icon={<Play size={16} aria-hidden="true" />} onClick={() => plateAnalysis.mutate(experiment)} disabledReason={
                  plateAnalysis.isPending || plateActive ? t('home.plateInProgress') : edit.isPending ? t('home.confirming')
                    : channelsChanged ? t('home.saveChannelsFirst') : undefined
                }>{plateBatch.data && ['failed', 'partial', 'cancelled'].includes(plateBatch.data.state)
                  ? t('batch.resume') : t('home.analyzePlate')}</Button>
                <Button type="button" icon={<FlaskConical size={16} aria-hidden="true" />} onClick={() => trial.mutate(experiment)} disabledReason={
                  trial.isPending ? t('home.startingTrial') : edit.isPending ? t('home.confirming')
                    : channelsChanged ? t('home.saveChannelsFirst') : report.fields.length < 3 ? t('home.needsThree') : undefined
                }>{t('home.tryThree')}</Button>
              </>
            ) : (
              <Button type="submit" variant="primary" icon={<Check size={16} aria-hidden="true" />} disabledReason={submitReason}>
                {t('home.confirmDetection')}
              </Button>
            )}
            <p className="muted home-recorded"><Clock size={14} aria-hidden="true" />{t('home.recorded')}</p>
          </div>
          {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
          {batch.data ? (
            <ul className="home-trial-fields" aria-label={t('home.trialResults')}>
              {batch.data.items.map((item) => (
                <li key={item.index}>
                  <strong>{item.name}</strong> · {t(`batch.itemState.${item.state}`)}
                  {item.state === 'succeeded' && item.focus_z === 'max' ? <p>{t('home.focusFallback')}</p> : null}
                  {item.error ? <ErrorNote error={item.error} compact /> : null}
                  {item.state === 'succeeded' && item.run_id ? (
                    <img src={urls.artifact(item.run_id, 'overlay.png')} alt={t('home.overlay', { name: item.name })} />
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </Panel>
      </form>
      {experiment ? <PlateResults experiment={experiment} info={plateBatch.data} /> : null}
    </>
  );
}

// ----------------------------------------------------------------------------- saved experiment

function SavedExperiment({ id }: { id: string }) {
  const { t } = useTranslation();
  const project = useExperiment(id);
  const experiment = project.data;
  const batchId = experiment?.analysis.batch_id;
  const batch = useQuery({
    queryKey: qk.batch(batchId ?? ''),
    queryFn: ({ signal }) => api.batch(batchId!, signal),
    enabled: Boolean(batchId),
    refetchInterval: ({ state }) => ['queued', 'running'].includes(state.data?.state ?? '') ? 1000 : false,
  });
  const analyze = useAnalyzeExperiment();
  const active = ['queued', 'running'].includes(batch.data?.state ?? '');
  const resumable = ['partial', 'failed', 'cancelled'].includes(batch.data?.state ?? '');
  const error = project.error ?? batch.error ?? analyze.error;
  if (!experiment) return error ? <ErrorNote error={toErrorPayload(error)} compact /> : null;
  return (
    <>
      <Panel title={experiment.name} className="home-area-detect" bodyClassName="home-body">
        {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
        <p className="muted">{experiment.analysis.preset ? t(`home.presets.${experiment.analysis.preset.id}`) : null}</p>
        <PlateLayout experiment={experiment} disabled={active || analyze.isPending} />
        <div className="home-actions home-primary-actions">
          <Button type="button" variant="primary" icon={<Play size={16} aria-hidden="true" />} onClick={() => analyze.mutate({
            id, body: {
              expected_revision: experiment.revision,
              z: experiment.analysis.z ?? null,
              best_focus: experiment.analysis.best_focus ?? false,
              params: experiment.analysis.params,
            },
          })} disabledReason={
            active || analyze.isPending ? t('home.plateInProgress')
              : !experiment.images.length ? t('home.needsMapping') : undefined
          }>{t(resumable ? 'batch.resume' : 'home.analyzePlate')}</Button>
        </div>
      </Panel>
      <PlateResults experiment={experiment} info={batch.data} />
    </>
  );
}

// ----------------------------------------------------------------------------- recent projects and help

const EXAMPLE_ICONS: Record<QuickExample['id'], ReactNode> = {
  'synthetic-plate': <Grid3x3 size={18} aria-hidden="true" />,
  bbbc013: <FlaskConical size={18} aria-hidden="true" />,
};

function ExampleCard({ example, busy, onOpen, onCancel }: {
  example: QuickExample;
  busy: boolean;
  onOpen: () => void;
  onCancel: () => void;
}) {
  const { t, i18n } = useTranslation();
  const headingId = useId();
  const preparation = example.preparation;
  const running = preparation?.state === 'running' || preparation?.state === 'queued';
  const size = formatMegabytes(example.download_bytes, i18n.language);
  const percent = Math.round(100 * (preparation?.progress ?? 0));
  const label = example.ready ? t('home.examples.open')
    : example.network ? t('home.examples.download', { size }) : t('home.examples.create');
  return (
    <li className="home-example-card">
      <article aria-labelledby={headingId}>
        <h3 id={headingId} className="home-example-title">{EXAMPLE_ICONS[example.id]}{t(`home.examples.${example.id}.title`)}</h3>
        <p className="muted small">{t(`home.examples.${example.id}.description`)}</p>
        <dl className="home-example-facts">
          <div><dt>{t('home.examples.dataLabel')}</dt><dd>
            {example.ready ? t('home.examples.present', { folder: example.folder })
              : example.network ? t('home.examples.downloadSize', { size }) : t('home.examples.offlineData')}
          </dd></div>
          <div><dt>{t('home.examples.licenceLabel')}</dt><dd>
            {example.source ? (
              <a href={example.source} target="_blank" rel="noreferrer" title={example.citation ?? undefined}>
                {example.licence}<ExternalLink size={12} aria-hidden="true" /><span className="visually-hidden"> ({t('home.examples.newTab')})</span>
              </a>
            ) : t('home.examples.generatedLicence')}
          </dd></div>
          {example.layout_csv ? <div><dt>{t('home.examples.layoutLabel')}</dt><dd className="mono">{example.layout_csv}</dd></div> : null}
        </dl>
        {running && preparation ? (
          <div className="home-progress-row">
            <span className="progress" role="progressbar" aria-label={t('home.examples.progressLabel', { name: t(`home.examples.${example.id}.title`) })}
              aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
              <span className="progress-fill fill-running" style={{ width: `${percent}%` }} />
            </span>
            <p role="status" className="small">{preparation.cancel_requested ? t('home.examples.cancelling')
              : preparation.stage === 'convert' ? t('home.examples.converting')
              : t('home.examples.downloaded', {
                done: formatMegabytes(preparation.bytes_done, i18n.language),
                total: formatMegabytes(preparation.bytes_total, i18n.language),
              })}</p>
          </div>
        ) : null}
        {preparation?.state === 'cancelled' ? <p className="muted small" role="status">{t('home.examples.cancelled')}</p> : null}
        {preparation?.state === 'failed' && preparation.error ? <ErrorNote error={preparation.error} compact /> : null}
        <div className="home-actions">
          <Button type="button" variant={example.ready ? 'primary' : 'default'}
            icon={example.unavailable && !example.ready ? <WifiOff size={15} aria-hidden="true" /> : <FolderOpen size={15} aria-hidden="true" />}
            onClick={onOpen} disabledReason={
              running ? t('home.examples.preparing') : busy ? t('home.scanning')
                : example.unavailable && !example.ready ? t('home.examples.offline') : undefined
            }>{label}</Button>
          {running ? (
            <Button type="button" onClick={onCancel} disabledReason={preparation?.cancel_requested ? t('home.examples.cancelling') : undefined}>
              {t('batch.cancel')}
            </Button>
          ) : null}
        </div>
      </article>
    </li>
  );
}

/** The two example projects: prepare the data (written at once or downloaded as a background task), then scan it. */
function ExampleProjects({ busy, onReady }: { busy: boolean; onReady: (folder: string) => void }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  // The example whose download this component started: it is scanned once the download succeeds.
  const pending = useRef<QuickExample['id'] | null>(null);
  const examples = useQuery({
    queryKey: ['quick-examples'],
    queryFn: ({ signal }) => api.quickExamples(signal),
    refetchInterval: ({ state }) => state.data?.some((example) => ['queued', 'running'].includes(example.preparation?.state ?? '')) ? 1000 : false,
  });
  const prepare = useMutation({
    mutationFn: api.prepareQuickExample,
    onSuccess: (example) => {
      client.setQueryData<QuickExample[]>(['quick-examples'], (list) => list?.map((item) => item.id === example.id ? example : item));
      pending.current = example.ready ? null : example.id;
      if (example.ready) onReady(example.folder);
    },
  });
  const cancel = useMutation({
    mutationFn: api.cancelQuickExample,
    onSuccess: (example) => client.setQueryData<QuickExample[]>(['quick-examples'], (list) => list?.map((item) => item.id === example.id ? example : item)),
  });
  useEffect(() => {
    const waiting = examples.data?.find((example) => example.id === pending.current);
    const state = waiting?.preparation?.state;
    if (!waiting || state === 'running' || state === 'queued') return;
    pending.current = null;
    if (waiting.ready && state === 'succeeded') onReady(waiting.folder);
  }, [examples.data, onReady]);
  const error = examples.error ?? prepare.error ?? cancel.error;
  return (
    <section className="home-example-projects" aria-labelledby="home-examples-heading">
      <h3 id="home-examples-heading" className="home-subtitle">{t('home.examples.title')}</h3>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {examples.data ? (
        <ul className="home-example-list">
          {examples.data.map((example) => (
            <ExampleCard key={example.id} example={example} busy={busy || prepare.isPending}
              onOpen={() => prepare.mutate(example.id)} onCancel={() => cancel.mutate(example.id)} />
          ))}
        </ul>
      ) : examples.isPending ? <p className="muted" role="status">{t('home.examples.loading')}</p> : null}
    </section>
  );
}

function RecentProjects({ picked, onPick, scanning, onExample }: {
  picked: string;
  onPick: (id: string) => void;
  scanning: boolean;
  onExample: (folder: string) => void;
}) {
  const { t } = useTranslation();
  const experiments = useExperiments();
  const [showExamples, setShowExamples] = useState(false);
  const rows = [...(experiments.data ?? [])].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 8);
  const empty = experiments.isSuccess && rows.length === 0;
  return (
    <Panel title={t('home.recentProjects')} className="home-area-recent" bodyClassName="home-body"
      actions={(picked || rows.length) ? (
        <>
          {rows.length ? (
            <Button type="button" className="btn-xs" pressed={showExamples} onClick={() => setShowExamples(!showExamples)}>
              {t('home.examples.toggle')}
            </Button>
          ) : null}
          {picked ? <Button type="button" className="btn-xs" onClick={() => onPick('')}>{t('home.newAnalysis')}</Button> : null}
        </>
      ) : null}>
      {experiments.error ? <ErrorNote error={toErrorPayload(experiments.error)} compact /> : null}
      {empty ? <p className="muted">{t('home.noProjectsExamples')}</p> : null}
      {empty || (showExamples && rows.length) ? <ExampleProjects busy={scanning} onReady={onExample} /> : null}
      {rows.length ? (
        <table className="dtable home-recent">
          <thead><tr>
            <th scope="col">{t('home.project')}</th>
            <th scope="col">{t('home.dateUtc')}</th>
            <th scope="col">{t('home.status')}</th>
          </tr></thead>
          <tbody>{rows.map((doc) => (
            <tr key={doc.experiment_id} aria-current={doc.experiment_id === picked ? 'true' : undefined}>
              <th scope="row">
                <button type="button" className="home-link" onClick={() => onPick(doc.experiment_id)}>
                  <FolderOpen size={14} aria-hidden="true" />{doc.name}
                </button>
              </th>
              <td className="mono">{formatDateTimeUtc(doc.updated_at)}</td>
              <td><span className={`home-dot${doc.batch_id ? ' on' : ''}`} aria-hidden="true" />{t(doc.batch_id ? 'home.statusAnalysed' : 'home.statusSetup')}</td>
            </tr>
          ))}</tbody>
        </table>
      ) : null}
    </Panel>
  );
}

function HelpPanel() {
  const { t } = useTranslation();
  const setTab = useStudio((s) => s.setTab);
  const setDraft = useAssistantDraft((s) => s.setDraft);
  const [question, setQuestion] = useState('');
  const inputId = useId();
  function ask(text: string) {
    if (!text.trim()) return;
    setDraft(text.trim());
    setTab('assistant');
  }
  return (
    <Panel title={t('home.help')} className="home-area-help" bodyClassName="home-body">
      <form className="home-ask" onSubmit={(event) => { event.preventDefault(); ask(question); }}>
        <label htmlFor={inputId} className="visually-hidden">{t('home.askLabel')}</label>
        <Sparkles size={16} aria-hidden="true" />
        <input id={inputId} className="input" value={question} onChange={(event) => setQuestion(event.target.value)}
          placeholder={t('home.askPlaceholder')} maxLength={4000} />
        <Button type="submit" variant="ghost" aria-label={t('home.ask')} icon={<Send size={16} aria-hidden="true" />}
          disabledReason={question.trim() ? undefined : t('home.askEmpty')}>{null}</Button>
      </form>
      <ul className="home-questions">
        {HELP_QUESTIONS.map((key) => (
          <li key={key}>
            <button type="button" className="home-question" onClick={() => ask(t(`home.questions.${key}`))}>
              <HelpCircle size={15} aria-hidden="true" />{t(`home.questions.${key}`)}
            </button>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- Home

export function HomeTab() {
  const { t } = useTranslation();
  const [folder, setFolder] = useState('');
  const [browse, setBrowse] = useState<string | null>(null);
  const folders = useQuery({
    queryKey: ['quick-folders', browse],
    queryFn: ({ signal }) => api.quickFolders(browse ?? '.', signal),
    enabled: browse !== null,
  });
  const [picked, setPicked] = useState('');
  const [confirmed, setConfirmed] = useState<string | null>(null);
  const input = useId();
  const hint = useId();
  const picker = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [dropProblem, setDropProblem] = useState<{ problem: FolderDropProblem } | null>(null);
  const scan = useMutation({ mutationFn: api.detectFolder });
  const locate = useMutation({
    mutationFn: api.locateQuickFolder,
    onSuccess: (result) => {
      if (result.status === 'found' && result.folder) scanFolder(result.folder);
      else setBrowse((current) => current ?? '.');
    },
  });
  const resultIsCurrent = scan.variables === folder.trim();
  const report = resultIsCurrent && scan.data && !scan.isPending ? scan.data : undefined;
  const activeId = picked || confirmed;
  const active = useExperiment(activeId);
  const experiments = useExperiments();
  const step = activeId ? (active.data?.analysis.batch_id ? 4 : 3) : report ? 2 : 1;

  function detect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (folder.trim() && !scan.isPending) {
      setConfirmed(null);
      scan.mutate(folder.trim());
    }
  }

  function scanFolder(path: string) {
    if (!path || path.length > 1024 || scan.isPending) return;
    setFolder(path);
    setBrowse(null);
    setConfirmed(null);
    setPicked('');
    scan.mutate(path);
  }

  function locateListing(listing: Promise<LocateFolderRequest> | LocateFolderRequest) {
    setDropProblem(null);
    locate.reset();
    Promise.resolve(listing).then(
      (request) => locate.mutate(request),
      (error: unknown) => setDropProblem({ problem: error instanceof FolderDropError ? error.problem : 'unreadable' }),
    );
  }

  function openExample(path: string) {
    scanFolder(path);
    folderInput.current?.focus({ preventScroll: true });
    folderInput.current?.closest('.panel')?.scrollIntoView({ block: 'nearest' });
  }

  const located = locate.data;
  const locateMessage = located && located.status !== 'found' && locate.variables
    ? t(`home.locate.${located.status}`, {
      name: locate.variables.name,
      count: locate.variables.files.length,
      folders: located.candidates.join(', '),
    })
    : null;

  return (
    <div className="home-page">
      <header className="home-head">
        <h1 className="home-title">{t('home.title')}</h1>
        <Stepper step={step} />
      </header>
      <div className="home-grid">
        <Panel title={t('home.dataTitle')} className="home-area-data" bodyClassName="home-body">
          <div className={`home-drop${dragging ? ' dragging' : ''}`}
            onDragEnter={(event) => {
              if (event.dataTransfer.types.includes('Files') || event.dataTransfer.types.includes(FOLDER_DRAG_TYPE)) setDragging(true);
            }}
            onDragLeave={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
            }}
            onDragOver={(event) => {
              const types = event.dataTransfer.types;
              if (!types.includes(FOLDER_DRAG_TYPE) && !types.includes('Files')) return;
              event.preventDefault();
              event.dataTransfer.dropEffect = scan.isPending || locate.isPending ? 'none' : 'copy';
            }}
            onDrop={(event) => {
              const types = event.dataTransfer.types;
              if (!types.includes(FOLDER_DRAG_TYPE) && !types.includes('Files')) return;
              event.preventDefault();
              setDragging(false);
              if (types.includes(FOLDER_DRAG_TYPE)) {
                scanFolder(event.dataTransfer.getData(FOLDER_DRAG_TYPE));
                return;
              }
              // Entries must be taken before the handler returns; the walk itself is asynchronous.
              locateListing(folderFromEntries(droppedEntries(event.dataTransfer.items)));
            }}>
            <FolderOpen size={40} aria-hidden="true" className="home-drop-icon" />
            <p className="home-drop-title">{t('home.dropTitle')}</p>
            <ul className="home-format-chips" aria-label={t('home.formatsLabel')}>
              {FORMAT_CHIPS.map((format) => <li key={format}>{format}</li>)}
            </ul>
            <div className="home-actions">
              <Button type="button" icon={<FolderOpen size={16} aria-hidden="true" />} onClick={() => picker.current?.click()}
                disabledReason={locate.isPending ? t('home.locating') : scan.isPending ? t('home.scanning') : undefined}>
                {t('home.chooseFolder')}
              </Button>
              <Button type="button" onClick={() => setBrowse(browse === null ? '.' : null)} pressed={browse !== null}>
                {t(browse === null ? 'home.browseFolders' : 'home.closeFolders')}
              </Button>
            </div>
            <input ref={picker} type="file" className="visually-hidden" tabIndex={-1} aria-hidden="true"
              {...{ webkitdirectory: '', directory: '' }} multiple onChange={(event) => {
                const files = event.target.files;
                if (files?.length) {
                  try {
                    locateListing(folderFromFileList(files));
                  } catch (error) {
                    setDropProblem({ problem: error instanceof FolderDropError ? error.problem : 'unreadable' });
                  }
                } else {
                  setDropProblem({ problem: 'empty' });
                }
                event.target.value = '';
              }} />
            <p className="muted small">{t('home.chooseFolderHint')}</p>
          </div>
          {locate.isPending ? <p role="status">{t('home.locating')}</p> : null}
          {dropProblem ? <p role="alert" className="home-alert"><AlertTriangle size={15} aria-hidden="true" />
            {t(`home.dropProblem.${dropProblem.problem}`, { count: LOCATE_MAX_FILES })}</p> : null}
          {locateMessage ? <p role="alert" className="home-alert"><AlertTriangle size={15} aria-hidden="true" />{locateMessage}</p> : null}
          {locate.error ? <ErrorNote error={toErrorPayload(locate.error)} compact /> : null}
          <form className="home-form home-folder-form" onSubmit={detect}>
            <div className="home-folder-field">
              <label htmlFor={input}>{t('home.folder')}</label>
              <input ref={folderInput} className="input" id={input} value={folder} onChange={(event) => setFolder(event.target.value)} aria-describedby={hint} maxLength={1024} required />
            </div>
            <Button type="submit" variant="primary" icon={<FolderSearch size={16} aria-hidden="true" />} disabledReason={scan.isPending ? t('home.scanning') : !folder.trim() ? t('home.folderHint') : undefined}>
              {t('home.detect')}
            </Button>
          </form>
          <p id={hint} className="muted small">{t('home.folderHint')} {t('home.dragFolderHint')}</p>
          {report ? (
            <p className="home-selected"><CheckCircle2 size={15} aria-hidden="true" />
              <span className="mono">{report.folder}</span> · {t('home.detectedCount', { count: report.fields.length })}
              {report.skipped.length ? ` · ${t('home.skippedCount', { count: report.skipped.length })}` : ''}
            </p>
          ) : null}
          {browse !== null ? (
            <div className="home-browser" role="group" aria-label={t('home.browseFolders')}>
              {folders.error ? <ErrorNote error={toErrorPayload(folders.error)} compact /> : null}
              {folders.data ? (
                <>
                  <p className="mono">{folders.data.folder}</p>
                  <div className="home-form">
                    {folders.data.parent !== null ? (
                      <Button type="button" onClick={() => setBrowse(folders.data?.parent ?? '.')}>{t('home.parentFolder')}</Button>
                    ) : null}
                    <Button type="button" disabledReason={scan.isPending ? t('home.scanning') : undefined} onClick={() => {
                      if (!folders.data) return;
                      scanFolder(folders.data.folder);
                    }}>{t('home.scanThisFolder')}</Button>
                  </div>
                  {folders.data.children.length ? (
                    <ul className="home-folder-list">{folders.data.children.map((child) => (
                      <li key={child} draggable onDragStart={(event) => {
                        event.dataTransfer.effectAllowed = 'copy';
                        event.dataTransfer.setData(FOLDER_DRAG_TYPE, child);
                      }}><Button type="button" icon={<Folder size={14} aria-hidden="true" />} onClick={() => setBrowse(child)}>{child.split('/').at(-1)}</Button></li>
                    ))}</ul>
                  ) : null}
                </>
              ) : null}
            </div>
          ) : null}
        </Panel>
        {picked ? <SavedExperiment key={picked} id={picked} /> : report ? (
          <QuickControls key={report.preview_digest} report={report} onExperiment={setConfirmed} />
        ) : (
          <Panel title={t('home.detectionTitle')} className="home-area-detect" bodyClassName="home-body">
            {scan.isPending ? <p className="muted" role="status">{t('home.scanning')}</p> : null}
            {resultIsCurrent && scan.error ? <ErrorNote error={toErrorPayload(scan.error)} compact /> : null}
            {!scan.isPending && !(resultIsCurrent && scan.error) ? <p className="muted">{t('home.prompt')}</p> : null}
            {!scan.isPending && experiments.isSuccess && !experiments.data.length ? <p className="muted">{t('home.promptExamples')}</p> : null}
          </Panel>
        )}
        <div className="home-bottom">
          <RecentProjects picked={picked} onPick={(id) => { setPicked(id); }} scanning={scan.isPending} onExample={openExample} />
          <WatchPanel experimentId={activeId} initialFolder={picked ? '' : report?.folder ?? ''} />
          <HelpPanel />
        </div>
      </div>
    </div>
  );
}

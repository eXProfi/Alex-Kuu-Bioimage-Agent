/**
 * Training tab (S15, J9, J10, W8, controls C21–C23; design `panel_training_v2.png`):
 * Teach the model, Training data with the split, Active learning, the live
 * Training run, Compare with the production model and the frozen promotion
 * gate, the Model registry with promote, reject, roll back and export, the
 * Object classifier, Model lineage, Compute and the Training log.
 *
 * The training project is the data-root folder of the open image (projects
 * arrive with task_0013). Registry writes carry the revision this page saw; a
 * REVISION_CONFLICT reloads the registry and says so.
 */

import { ArrowRight, Check, Cpu, Download, ExternalLink, Pause, Play, RotateCcw, Server, Square, X } from 'lucide-react';
import { useEffect, useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, api, toErrorPayload, urls } from '../../api/client';
import {
  useActiveLearning,
  useApplyClassifier,
  useClassFractions,
  useClassifiers,
  useExportModel,
  useModels,
  useModelVersion,
  useRun,
  useSetAutoTrain,
  useSetModelStatus,
  useStartTraining,
  useTrainClassifier,
  useTrainingControl,
  useTrainingJob,
  useTrainingSet,
} from '../../api/queries';
import {
  CLASSIFIER_MIN_EXAMPLES,
  type ActiveSuggestion,
  type ClassifierVersion,
  type ModelsPage,
  type ModelVersion,
  type ModelVersionSummary,
  type RunManifest,
  type TrainingJob,
  type TrainingSet,
} from '../../api/types';
import { formatDateTimeUtc, formatNumber, formatScore, shortRunId } from '../../lib/format';
import {
  type ClickedExample,
  defaultCompared,
  etaParts,
  examplesPerClass,
  isTrainingActive,
  lineage,
  projectOf,
  type StepState,
  teachSteps,
  toggleExample,
} from '../../lib/training';
import { useNavigation } from '../../state/actions';
import { useStudio } from '../../state/studio';
import { axisStyle, CHART, categoryAxisStyle, type ChartOption, EChart } from '../charts/EChart';
import { Button, Chip, ErrorNote, Panel, Switch } from '../ui';

const AUTO_TRAIN_AFTER = 10;
const IOU_THRESHOLDS = [0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95];
const CLASS_COLORS = [CHART.cyan, CHART.magenta, CHART.amber] as const;
const DEFAULT_CLASSES = ['', '', ''];

const STATUS_TONE: Record<ModelVersion['status'], 'green' | 'cyan' | 'amber' | 'default' | 'magenta'> = {
  production: 'green',
  candidate: 'cyan',
  stopped: 'amber',
  archived: 'default',
  rejected: 'magenta',
};

/** Explanation shown under a registry write refused because another writer changed the registry first. */
function conflictText(error: unknown, message: string): string | null {
  return error instanceof ApiError && error.code === 'REVISION_CONFLICT' ? message : null;
}

// ----------------------------------------------------------------------------- teach the model

function StepBox({ index, label, detail, state }: { index: number; label: string; detail?: string; state: StepState }) {
  const { t } = useTranslation();
  return (
    <li className={`teach-step step-${state}`} aria-current={state === 'active' ? 'step' : undefined}>
      <span className="step-index" aria-hidden="true">
        {index}
      </span>
      <span className="step-text">
        <span className="step-label">
          {label}
          {state === 'done' ? <Check size={14} className="c-green" aria-label={t('training.teach.done')} /> : null}
        </span>
        {detail ? <span className="muted small">{detail}</span> : null}
      </span>
    </li>
  );
}

function TeachPanel({
  set,
  models,
  job,
  compared,
  project,
}: {
  set: TrainingSet | undefined;
  models: ModelsPage | undefined;
  job: TrainingJob | null;
  compared: ModelVersionSummary | null;
  project: string | null;
}) {
  const { t, i18n } = useTranslation();
  const start = useStartTraining();
  const autoTrain = useSetAutoTrain();
  const [epochs, setEpochs] = useState(100);
  const epochsId = useId();
  const steps = teachSteps(set, job, compared);
  const active = isTrainingActive(job);
  const objects = set?.objects ?? 0;
  const reason = !set
    ? t('training.loading')
    : !set.ready
      ? t('training.teach.needImages', { count: set.images.length, min: set.min_images ?? 3 })
      : active
        ? t('training.teach.running')
        : start.isPending
          ? t('training.teach.starting')
          : undefined;
  const autoOn = models?.auto_train_after !== null && models?.auto_train_after !== undefined;
  return (
    <Panel title={t('training.teach.title')} className="teach-panel">
      <ol className="teach-steps">
        <StepBox
          index={1}
          label={t('training.teach.collect')}
          detail={t('training.teach.collectDetail', { images: set?.images.length ?? 0, objects: formatNumber(objects, i18n.language, 0) })}
          state={steps.collect}
        />
        <ArrowRight size={16} className="muted" aria-hidden="true" />
        <StepBox index={2} label={t('training.teach.train')} detail={job ? t(`training.state.${job.state}`) : undefined} state={steps.train} />
        <ArrowRight size={16} className="muted" aria-hidden="true" />
        <StepBox index={3} label={t('training.teach.compare')} detail={compared && compared.version !== 'base' ? compared.version : undefined} state={steps.compare} />
        <ArrowRight size={16} className="muted" aria-hidden="true" />
        <StepBox index={4} label={t('training.teach.promote')} detail={steps.promote === 'blocked' ? t('training.teach.gateFailed') : undefined} state={steps.promote} />
      </ol>
      <div className="teach-actions">
        <Button
          variant="primary"
          icon={<Play size={14} aria-hidden="true" />}
          disabledReason={reason}
          onClick={() => start.mutate({ project, hyperparameters: { epochs } })}
        >
          {t('training.teach.button')}
        </Button>
        <label htmlFor={epochsId} className="field-label">
          {t('training.teach.epochs')}
        </label>
        <input
          id={epochsId}
          className="input num-input"
          type="number"
          min={1}
          max={2000}
          value={epochs}
          onChange={(e) => setEpochs(Math.max(1, Math.min(2000, Number(e.target.value) || 1)))}
        />
        <Switch
          checked={autoOn}
          label={t('training.teach.autoTrain', { count: models?.auto_train_after ?? AUTO_TRAIN_AFTER })}
          onChange={(on) => models && autoTrain.mutate({ after: on ? AUTO_TRAIN_AFTER : null, revision: models.revision })}
        />
        <span className="muted small">{t('training.teach.project', { project: project ?? t('training.allProjects') })}</span>
      </div>
      {start.error ? <ErrorNote error={toErrorPayload(start.error)} compact /> : null}
      {autoTrain.error ? <ErrorNote error={toErrorPayload(autoTrain.error)} compact>{conflictText(autoTrain.error, t('training.registry.conflict'))}</ErrorNote> : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- training data

function SplitDonut({ set }: { set: TrainingSet }) {
  const { t, i18n } = useTranslation();
  const total = Math.max(1, set.train_count + set.val_count);
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      series: [
        {
          type: 'pie',
          radius: ['62%', '82%'],
          silent: true,
          label: { show: false },
          data: [
            { value: set.train_count, name: 'train', itemStyle: { color: CHART.green } },
            { value: set.val_count, name: 'val', itemStyle: { color: CHART.violet } },
          ],
        },
      ],
    }),
    [set.train_count, set.val_count],
  );
  const pct = (n: number) => formatNumber((100 * n) / total, i18n.language, 1);
  return (
    <div className="split-donut">
      <div className="donut-wrap">
        <EChart option={option} label={t('training.data.splitLabel', { train: set.train_count, val: set.val_count })} className="donut-chart" />
        <span className="donut-center mono" aria-hidden="true">
          <span>train</span>
          <span>
            {set.train_count} / val {set.val_count}
          </span>
        </span>
      </div>
      <ul className="donut-legend small">
        <li>
          <span className="legend-swatch" style={{ background: CHART.green }} aria-hidden="true" />
          {t('training.data.trainShare', { count: set.train_count, pct: pct(set.train_count) })}
        </li>
        <li>
          <span className="legend-swatch" style={{ background: CHART.violet }} aria-hidden="true" />
          {t('training.data.valShare', { count: set.val_count, pct: pct(set.val_count) })}
        </li>
      </ul>
    </div>
  );
}

function TrainingDataPanel({ set, error }: { set: TrainingSet | undefined; error: unknown }) {
  const { t } = useTranslation();
  const nav = useNavigation();
  return (
    <Panel title={t('training.data.title')} className="training-data-panel" bodyClassName="training-data-body">
      {error && !set ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      <div className="training-data-table" tabIndex={0} role="group" aria-label={t('training.data.table')}>
        <table className="dtable">
          <caption className="visually-hidden">{t('training.data.table')}</caption>
          <thead>
            <tr>
              <th scope="col" className="num">
                #
              </th>
              <th scope="col">{t('training.data.image')}</th>
              <th scope="col">{t('training.data.sourceRun')}</th>
              <th scope="col" className="num">
                {t('training.data.objects')}
              </th>
              <th scope="col" className="num">
                {t('training.data.edits')}
              </th>
              <th scope="col">{t('training.data.split')}</th>
            </tr>
          </thead>
          <tbody>
            {(set?.images ?? []).map((image, index) => (
              <tr key={image.key}>
                <td className="num mono">{index + 1}</td>
                <td className="ellipsis" title={image.ref}>
                  <button type="button" className="link-btn" onClick={() => void nav.openRun(image.correction_run, 'segmentation')}>
                    {image.image_name}
                  </button>
                </td>
                <td className="mono small">{image.source_run}</td>
                <td className="num mono">{image.objects}</td>
                <td className="num mono">{image.edits}</td>
                <td>
                  <Chip tone={image.split === 'train' ? 'green' : 'violet'}>{image.split}</Chip>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {set && set.images.length === 0 ? <p className="muted pad">{t('training.data.empty')}</p> : null}
      </div>
      {set ? <SplitDonut set={set} /> : null}
      <p className="muted small data-note">{t('training.data.note')}</p>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- active learning

function SuggestionCard({ item }: { item: ActiveSuggestion }) {
  const { t, i18n } = useTranslation();
  const nav = useNavigation();
  return (
    <li className="al-card">
      <div className="al-head mono">
        <span>#{item.rank}</span>
        <span>{t('training.active.uncertainty', { value: formatScore(item.uncertainty, i18n.language, 2) })}</span>
      </div>
      <img className="al-thumb" src={urls.artifact(item.run_id, 'overlay.png')} alt={t('training.active.thumbAlt', { image: item.image_name })} loading="lazy" />
      <div className="al-reasons">
        {item.reasons.length ? item.reasons.map((r) => <Chip key={r} tone="magenta">{t(`training.active.reasons.${r}`)}</Chip>) : <Chip>{t('training.active.reasons.none')}</Chip>}
      </div>
      <span className="small ellipsis" title={item.ref}>
        {item.image_name}
      </span>
      <Button icon={<ExternalLink size={13} aria-hidden="true" />} onClick={() => void nav.openRun(item.run_id, 'segmentation')}>
        {t('training.active.open')}
      </Button>
    </li>
  );
}

function ActiveLearningPanel({ project }: { project: string | null }) {
  const { t } = useTranslation();
  const page = useActiveLearning(project, 6);
  return (
    <Panel title={t('training.active.title')} className="active-panel" actions={page.data ? <span className="muted small">{t('training.active.considered', { count: page.data.considered })}</span> : null}>
      {page.error ? <ErrorNote error={toErrorPayload(page.error)} compact /> : null}
      {page.data && page.data.items.length === 0 ? <p className="muted pad">{t('training.active.empty')}</p> : null}
      <ol className="al-list">
        {(page.data?.items ?? []).map((item) => (
          <SuggestionCard key={item.run_id} item={item} />
        ))}
      </ol>
      {page.data ? <p className="muted small">{page.data.rule}</p> : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- training run

function LossChart({ job }: { job: TrainingJob }) {
  const { t, i18n } = useTranslation();
  const history = job.history;
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 52, right: 16, top: 24, bottom: 34 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: {
        type: 'value',
        min: 0,
        max: job.hyperparameters.epochs ?? 100,
        name: t('training.run.epochAxis'),
        nameLocation: 'middle',
        nameGap: 22,
        ...axisStyle(i18n.language),
      },
      yAxis: { type: 'log', name: t('training.run.lossAxis'), nameLocation: 'middle', nameGap: 38, ...axisStyle() },
      series: [
        {
          type: 'line',
          name: t('training.run.trainLoss'),
          showSymbol: false,
          data: (history ?? []).map((e) => [e.epoch, Math.max(e.train_loss, 1e-6)]),
          lineStyle: { color: CHART.cyan, width: 2 },
          itemStyle: { color: CHART.cyan },
          markLine:
            history && history.length > 0
              ? {
                  symbol: 'none',
                  silent: true,
                  lineStyle: { color: CHART.text, type: 'dashed' },
                  label: { color: CHART.text, formatter: String(job.epoch ?? 0) },
                  data: [{ xAxis: job.epoch ?? 0 }],
                }
              : undefined,
        },
        {
          type: 'line',
          name: t('training.run.valLoss'),
          showSymbol: false,
          data: (history ?? []).filter((e) => e.val_loss !== null && e.val_loss !== undefined).map((e) => [e.epoch, Math.max(e.val_loss as number, 1e-6)]),
          lineStyle: { color: CHART.magenta, width: 2 },
          itemStyle: { color: CHART.magenta },
        },
      ],
    }),
    [history, job.epoch, job.hyperparameters.epochs, t, i18n.language],
  );
  return (
    <div className="loss-wrap">
      <span className="chart-legend small">
        <span className="legend-item">
          <span className="legend-line" style={{ background: CHART.cyan }} aria-hidden="true" /> {t('training.run.trainLoss')}
        </span>
        <span className="legend-item">
          <span className="legend-line" style={{ background: CHART.magenta }} aria-hidden="true" /> {t('training.run.valLoss')}
        </span>
      </span>
      <EChart option={option} label={t('training.run.chartLabel', { epoch: job.epoch ?? 0, epochs: job.hyperparameters.epochs ?? 100 })} className="loss-chart" />
    </div>
  );
}

function TrainingRunPanel({ job, models }: { job: TrainingJob | null; models: ModelsPage | undefined }) {
  const { t, i18n } = useTranslation();
  const control = useTrainingControl();
  const lang = i18n.language;
  if (!job) {
    return (
      <Panel title={t('training.run.title')} className="run-panel">
        <p className="muted pad">{t('training.run.none')}</p>
      </Panel>
    );
  }
  const active = isTrainingActive(job);
  const eta = etaParts(job.eta_s);
  const last = job.history?.[job.history.length - 1];
  const hp = job.hyperparameters;
  const gpu = job.device === 'cuda' ? `${job.gpu_name ?? 'CUDA'}${job.gpu_utilization !== null && job.gpu_utilization !== undefined ? ` · ${formatNumber(job.gpu_utilization, lang, 0)} %` : ''}` : t('training.run.cpu');
  const pausing = job.state === 'paused' || job.pause_requested;
  return (
    <Panel title={t('training.run.title')} className="run-panel" bodyClassName="run-body" actions={<Chip tone={active ? 'cyan' : job.state === 'failed' ? 'magenta' : 'default'}>{t(`training.state.${job.state}`)}</Chip>}>
      <LossChart job={job} />
      <div className="run-side">
        <dl className="kv run-kv">
          <dt>{t('training.run.epoch')}</dt>
          <dd className="mono">
            {job.epoch ?? 0}/{hp.epochs ?? 100}
          </dd>
          <dt>{t('training.run.gpu')}</dt>
          <dd className="mono">
            {gpu}
            {job.gpu_memory_mb ? <span className="muted"> · {formatNumber(job.gpu_memory_mb, lang, 0)} MB</span> : null}
          </dd>
          <dt>{t('training.run.eta')}</dt>
          <dd className="mono">{eta ? t('training.run.etaValue', { m: eta.m, s: eta.s }) : '—'}</dd>
          <dt>{t('training.run.baseModel')}</dt>
          <dd>{job.base_version === 'base' ? (models?.versions.find((v) => v.version === 'base')?.base_model ?? 'base') : job.base_version}</dd>
          <dt>{t('training.run.learningRate')}</dt>
          <dd className="mono">{last ? last.learning_rate.toPrecision(2) : (hp.learning_rate ?? 0.005)}</dd>
          <dt>{t('training.run.batchSize')}</dt>
          <dd className="mono">{hp.batch_size ?? 8}</dd>
          <dt>{t('training.run.split')}</dt>
          <dd className="mono">
            {job.train_images} / {job.val_images}
          </dd>
        </dl>
        <div className="run-actions">
          <Button
            icon={pausing ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}
            disabledReason={!active || job.state === 'evaluating' || job.state === 'starting' ? t('training.run.notRunning') : undefined}
            onClick={() => control.mutate({ trainingId: job.training_id, action: pausing ? 'resume' : 'pause' })}
          >
            {pausing ? t('training.run.resume') : t('training.run.pause')}
          </Button>
          <Button
            icon={<Square size={14} aria-hidden="true" />}
            disabledReason={!active || job.state === 'evaluating' || job.stop_requested ? t('training.run.notRunning') : undefined}
            onClick={() => control.mutate({ trainingId: job.training_id, action: 'stop' })}
          >
            {t('training.run.stop')}
          </Button>
        </div>
        {job.error ? <ErrorNote error={job.error} compact /> : null}
        {control.error ? <ErrorNote error={toErrorPayload(control.error)} compact /> : null}
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- compare

function CompareChart({ version }: { version: ModelVersion }) {
  const { t, i18n } = useTranslation();
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 44, right: 12, top: 16, bottom: 34 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: { type: 'category', data: IOU_THRESHOLDS.map((v) => v.toFixed(2)), name: 'IoU', nameLocation: 'middle', nameGap: 22, ...categoryAxisStyle() },
      yAxis: { type: 'value', min: 0, max: 1, name: 'F1', ...axisStyle(i18n.language) },
      series: [
        { type: 'line', name: t('training.compare.candidate'), data: version.candidate_metrics?.f1_curve ?? [], lineStyle: { color: CHART.cyan, width: 2 }, itemStyle: { color: CHART.cyan } },
        { type: 'line', name: t('training.compare.production'), data: version.production_metrics?.f1_curve ?? [], lineStyle: { color: CHART.magenta, width: 2 }, itemStyle: { color: CHART.magenta } },
      ],
    }),
    [version, t, i18n.language],
  );
  return (
    <div className="compare-chart-wrap">
      <span className="chart-legend small">
        <span className="legend-item">
          <span className="legend-line" style={{ background: CHART.cyan }} aria-hidden="true" /> {t('training.compare.candidateNamed', { version: version.version })}
        </span>
        <span className="legend-item">
          <span className="legend-line" style={{ background: CHART.magenta }} aria-hidden="true" /> {t('training.compare.productionNamed', { version: version.base_version ?? 'base' })}
        </span>
      </span>
      <EChart option={option} label={t('training.compare.chartLabel')} className="compare-chart" />
    </div>
  );
}

function ComparePanel({ version, models, error }: { version: ModelVersion | undefined; models: ModelsPage | undefined; error: unknown }) {
  const { t, i18n } = useTranslation();
  const nav = useNavigation();
  const status = useSetModelStatus();
  const lang = i18n.language;
  if (!version || !version.candidate_metrics || !version.production_metrics) {
    return (
      <Panel title={t('training.compare.title')} className="compare-panel">
        {error ? <ErrorNote error={toErrorPayload(error)} compact /> : <p className="muted pad">{t('training.compare.none')}</p>}
      </Panel>
    );
  }
  const p = version.production_metrics;
  const c = version.candidate_metrics;
  const gate = version.gate;
  const open = version.status === 'candidate' || version.status === 'stopped';
  const maxAbs = Math.max(0.05, ...(version.per_image ?? []).map((d) => Math.abs(d.delta ?? 0)));
  const change = (a: number, b: number) => (a ? ` (${b - a >= 0 ? '+' : ''}${formatNumber((100 * (b - a)) / a, lang, 0)} %)` : '');
  const rows: [string, string, string, string][] = [
    ['F1@0.5', formatScore(p.f1_at_50, lang, 2), formatScore(c.f1_at_50, lang, 2), ''],
    ['AP@0.5', formatScore(p.ap_at_50, lang, 2), formatScore(c.ap_at_50, lang, 2), ''],
    [t('training.compare.falseSplits'), String(p.false_splits), String(c.false_splits), change(p.false_splits, c.false_splits)],
    [t('training.compare.falseMerges'), String(p.false_merges), String(c.false_merges), change(p.false_merges, c.false_merges)],
  ];
  const promoteReason = !open
    ? t('training.compare.notCandidate', { status: t(`training.status.${version.status}`) })
    : !gate?.passed
      ? t('training.compare.gateBlocks')
      : !models
        ? t('training.loading')
        : undefined;
  return (
    <Panel title={t('training.compare.titleVersion', { version: version.version })} className="compare-panel" bodyClassName="compare-body">
      <CompareChart version={version} />
      <div className="compare-metrics">
        <table className="dtable">
          <caption className="visually-hidden">{t('training.compare.metricsCaption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('training.compare.metric')}</th>
              <th scope="col" className="num">
                {t('training.compare.production')}
              </th>
              <th scope="col" aria-hidden="true" />
              <th scope="col" className="num">
                {t('training.compare.candidate')}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, a, b, d]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                <td className="num mono">{a}</td>
                <td aria-hidden="true">→</td>
                <td className="num mono c-green">
                  {b}
                  <span className="muted">{d}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {gate ? (
          <p className={`gate-chip ${gate.passed ? 'gate-pass' : 'gate-fail'}`} role="note">
            {gate.passed ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />}
            {t('training.compare.betterOn', { better: gate.images_better, total: gate.images_total })} · {gate.passed ? t('training.compare.gatePassed') : t('training.compare.gateFailedShort')}
          </p>
        ) : null}
      </div>
      <div className="compare-deltas">
        <h3 className="sub-title">{t('training.compare.perImage')}</h3>
        <ul className="delta-list">
          {(version.per_image ?? []).map((d) => {
            const worse = (d.delta ?? 0) < -(gate?.max_image_drop ?? 0.02);
            const width = `${Math.round((50 * Math.abs(d.delta ?? 0)) / maxAbs)}%`;
            return (
              <li key={d.key} className={worse ? 'worse' : undefined}>
                <span className="ellipsis delta-name" title={d.ref}>
                  {d.image_name}
                </span>
                <span className="mono delta-value">
                  {(d.delta ?? 0) >= 0 ? '+' : ''}
                  {formatScore(d.delta, lang, 2)}
                </span>
                <span className="delta-track" aria-hidden="true">
                  <span className={`delta-bar ${(d.delta ?? 0) >= 0 ? 'pos' : 'neg'}`} style={{ width }} />
                </span>
                {worse ? <Chip tone="magenta">{t('training.compare.worseOn', { image: d.image_name })}</Chip> : null}
                <button type="button" className="link-btn" onClick={() => void nav.openRun(d.correction_run, 'segmentation')} aria-label={t('training.compare.inspectImage', { image: d.image_name })}>
                  {t('training.compare.inspect')}
                </button>
              </li>
            );
          })}
        </ul>
        {gate && !gate.passed ? (
          <ul className="gate-reasons small">
            {(gate.reasons ?? []).map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        ) : null}
        <div className="compare-actions">
          <Button
            variant="primary"
            icon={<Play size={14} aria-hidden="true" />}
            disabledReason={promoteReason}
            onClick={() => models && status.mutate({ action: 'promote', version: version.version, expected_revision: models.revision })}
          >
            {t('training.compare.promote')}
          </Button>
          <Button
            icon={<X size={14} aria-hidden="true" />}
            disabledReason={!open ? t('training.compare.notCandidate', { status: t(`training.status.${version.status}`) }) : undefined}
            onClick={() => models && status.mutate({ action: 'reject', version: version.version, expected_revision: models.revision })}
          >
            {t('training.compare.reject')}
          </Button>
        </div>
        {status.error ? <ErrorNote error={toErrorPayload(status.error)} compact>{conflictText(status.error, t('training.registry.conflict'))}</ErrorNote> : null}
        <p className="muted small">{gate?.rule}</p>
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- registry

function RegistryPanel({ models, selected, onSelect }: { models: ModelsPage | undefined; selected: string | null; onSelect: (v: string) => void }) {
  const { t, i18n } = useTranslation();
  const status = useSetModelStatus();
  const exporter = useExportModel();
  const picked = models?.versions.find((v) => v.version === selected) ?? null;
  const lang = i18n.language;
  const name = useId();
  // The base model is never re-promoted, so a production version other than base always has a predecessor.
  const canRollback = models ? models.production !== 'base' : false;
  return (
    <Panel title={t('training.registry.title')} className="registry-panel" bodyClassName="registry-body" actions={models ? <span className="muted small mono">{t('training.registry.revision', { revision: models.revision })}</span> : null}>
      <div className="registry-table">
        <table className="dtable">
          <caption className="visually-hidden">{t('training.registry.caption')}</caption>
          <thead>
            <tr>
              <th scope="col">
                <span className="visually-hidden">{t('training.registry.select')}</span>
              </th>
              <th scope="col">{t('training.registry.version')}</th>
              <th scope="col">{t('training.registry.baseModel')}</th>
              <th scope="col">{t('training.registry.dataHash')}</th>
              <th scope="col" className="num">
                {t('training.registry.images')}
              </th>
              <th scope="col" className="num">
                F1@0.5
              </th>
              <th scope="col" className="num">
                {t('training.registry.runs')}
              </th>
              <th scope="col">{t('training.registry.created')}</th>
              <th scope="col">{t('training.registry.status')}</th>
            </tr>
          </thead>
          <tbody>
            {(models?.versions ?? []).map((v) => (
              <tr key={v.version} className={v.version === selected ? 'selected' : undefined}>
                <td>
                  <input type="radio" name={name} checked={v.version === selected} onChange={() => onSelect(v.version)} aria-label={t('training.registry.selectVersion', { version: v.version })} />
                </td>
                <td className="mono">{v.version}</td>
                <td className="ellipsis" title={v.base_model}>
                  {v.base_version ? t('training.registry.fineTuned', { base: v.base_version }) : v.base_model}
                </td>
                <td className="mono small">{v.training_set_hash ? v.training_set_hash.slice(0, 10) : '—'}</td>
                <td className="num mono">{v.images || '—'}</td>
                <td className="num mono">{formatScore(v.f1_at_50, lang, 2)}</td>
                <td className="num mono">{v.runs}</td>
                <td className="mono small">{formatDateTimeUtc(v.created_at)}</td>
                <td>
                  <Chip tone={STATUS_TONE[v.status]}>{t(`training.status.${v.status}`)}</Chip>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="registry-actions">
        <Button
          icon={<Download size={14} aria-hidden="true" />}
          disabledReason={!picked || !picked.base_version ? t('training.registry.exportNeedsTrained') : exporter.isPending ? t('training.registry.exporting') : undefined}
          onClick={() => picked && exporter.mutate(picked.version)}
        >
          {t('training.registry.export')}
        </Button>
        {picked?.exported ? (
          <a className="btn btn-default" href={urls.modelPackage(picked.version)} download>
            <Download size={14} aria-hidden="true" />
            <span>{t('training.registry.download', { version: picked.version })}</span>
          </a>
        ) : null}
        <Button
          icon={<RotateCcw size={14} aria-hidden="true" />}
          disabledReason={!canRollback ? t('training.registry.nothingToRollBack') : undefined}
          onClick={() => {
            if (!models) return;
            if (selected) onSelect(selected);
            status.mutate({ action: 'rollback', version: null, expected_revision: models.revision });
          }}
        >
          {t('training.registry.rollback')}
        </Button>
        {exporter.data ? (
          <p className="small" role="status">
            {t('training.registry.exported', { validation: exporter.data.validation, test: exporter.data.self_test.status, mismatched: exporter.data.self_test.mismatched_elements })}
          </p>
        ) : null}
        {exporter.error ? <ErrorNote error={toErrorPayload(exporter.error)} compact /> : null}
        {status.error ? <ErrorNote error={toErrorPayload(status.error)} compact>{conflictText(status.error, t('training.registry.conflict'))}</ErrorNote> : null}
        <p className="muted small">{t('training.registry.newRunsOnly')}</p>
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- object classifier

function ClassifierViewer({ run, classes, current, examples, onClick }: { run: RunManifest; classes: string[]; current: number; examples: ClickedExample[]; onClick: (x: number, y: number) => void }) {
  const { t } = useTranslation();
  const [height, width] = run.input.shape;
  return (
    <div className="clf-viewer">
      <button
        type="button"
        className="clf-image-btn"
        aria-label={t('training.classifier.viewerLabel', { image: run.input.name, cls: classes[current] ?? '' })}
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          if (e.clientX === 0 && e.clientY === 0) return; // keyboard activation has no point
          onClick(((e.clientX - box.left) / box.width) * width, ((e.clientY - box.top) / box.height) * height);
        }}
      >
        <img src={urls.artifact(run.run_id, 'overlay.png')} alt="" draggable={false} />
        <svg className="clf-marks" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          {examples
            .filter((e) => e.run_id === run.run_id)
            .map((e) => (
              <circle key={e.label} cx={e.x} cy={e.y} r={Math.max(width, height) / 90} fill="none" stroke={CLASS_COLORS[classes.indexOf(e.class_name)] ?? CHART.text} strokeWidth={Math.max(width, height) / 300} />
            ))}
        </svg>
      </button>
    </div>
  );
}

function ConfusionMatrix({ result }: { result: ClassifierVersion }) {
  const { t, i18n } = useTranslation();
  return (
    <div className="clf-confusion">
      <h3 className="sub-title">
        {t('training.classifier.confusion')}{' '}
        <Chip tone={result.passed ? 'green' : 'magenta'}>
          {t('training.classifier.accuracy', { value: formatNumber(100 * result.accuracy, i18n.language, 1), threshold: formatNumber(100 * result.threshold, i18n.language, 0) })}
        </Chip>
      </h3>
      <table className="dtable confusion">
        <caption className="visually-hidden">{t('training.classifier.confusionCaption', { count: result.held_out })}</caption>
        <thead>
          <tr>
            <th scope="col">{t('training.classifier.trueVsPredicted')}</th>
            {result.classes.map((c) => (
              <th key={c} scope="col" className="num">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.confusion.map((row, i) => (
            <tr key={result.classes[i]}>
              <th scope="row">{result.classes[i]}</th>
              {row.map((n, j) => (
                <td key={result.classes[j]} className={`num mono${i === j ? ' diag' : ''}`}>
                  {n}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ClassifierPanel() {
  const { t, i18n } = useTranslation();
  const runId = useStudio((s) => s.runId);
  const run = useRun(runId);
  const classifiers = useClassifiers();
  const train = useTrainClassifier();
  const apply = useApplyClassifier();
  const [names, setNames] = useState<string[]>(DEFAULT_CLASSES);
  const [current, setCurrent] = useState(0);
  const [examples, setExamples] = useState<ClickedExample[]>([]);
  const [clickError, setClickError] = useState<unknown>(null);
  const classes = names.map((n, i) => n.trim() || t('training.classifier.defaultClass', { n: i + 1 }));
  const counts = examplesPerClass(examples, classes);
  const latest = train.data ?? classifiers.data?.[0] ?? null;
  const fractions = useClassFractions(runId && latest ? [runId] : []);
  const manifest = run.data && run.data.status === 'succeeded' ? run.data : null;
  const lang = i18n.language;
  const short = classes.filter((_, i) => (counts[i] ?? 0) < CLASSIFIER_MIN_EXAMPLES);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.isContentEditable)) return;
      if (useStudio.getState().tab !== 'training') return;
      if (e.key === '1' || e.key === '2' || e.key === '3') setCurrent(Number(e.key) - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const click = async (x: number, y: number) => {
    if (!manifest) return;
    try {
      const at = await api.labelAt(manifest.run_id, x, y);
      setClickError(null);
      if (at.label > 0) setExamples((old) => toggleExample(old, { run_id: manifest.run_id, label: at.label, class_name: classes[current] as string, x, y }));
    } catch (error) {
      setClickError(error);
    }
  };

  return (
    <Panel title={t('training.classifier.title')} className="classifier-panel" bodyClassName="classifier-body">
      <div className="clf-classes">
        <table className="dtable">
          <caption className="visually-hidden">{t('training.classifier.classesCaption')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('training.classifier.class')}</th>
              <th scope="col" className="num">
                {t('training.classifier.clicks')}
              </th>
            </tr>
          </thead>
          <tbody>
            {classes.map((name, i) => (
              <tr key={i} className={i === current ? 'selected' : undefined}>
                <td>
                  <span className="clf-class-cell">
                    <button type="button" className="clf-key mono" aria-pressed={i === current} onClick={() => setCurrent(i)} aria-label={t('training.classifier.pick', { n: i + 1, name })}>
                      <span className="dot" style={{ background: CLASS_COLORS[i] }} aria-hidden="true" />
                      {i + 1}
                    </button>
                    <input
                      className="input clf-name"
                      value={names[i]}
                      placeholder={name}
                      aria-label={t('training.classifier.nameLabel', { n: i + 1 })}
                      onChange={(e) => {
                        const next = [...names];
                        next[i] = e.target.value;
                        setNames(next);
                        setExamples((old) => old.map((ex) => (ex.class_name === classes[i] ? { ...ex, class_name: e.target.value.trim() || t('training.classifier.defaultClass', { n: i + 1 }) } : ex)));
                      }}
                    />
                  </span>
                </td>
                <td className={`num mono${(counts[i] ?? 0) < CLASSIFIER_MIN_EXAMPLES ? ' c-amber' : ''}`}>{counts[i]}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small">{t('training.classifier.hint', { min: CLASSIFIER_MIN_EXAMPLES })}</p>
        <div className="clf-actions">
          <Button
            variant="primary"
            disabledReason={short.length ? t('training.classifier.needExamples', { min: CLASSIFIER_MIN_EXAMPLES, classes: short.join(', ') }) : train.isPending ? t('training.classifier.training') : undefined}
            onClick={() => train.mutate({ name: classes.join(' / '), classes, examples: examples.map(({ run_id, label, class_name }) => ({ run_id, label, class_name })) })}
          >
            {t('training.classifier.train')}
          </Button>
          <Button disabledReason={examples.length === 0 ? t('training.classifier.noExamples') : undefined} onClick={() => setExamples([])}>
            {t('training.classifier.clear')}
          </Button>
          <Button
            disabledReason={!latest ? t('training.classifier.noClassifier') : !manifest ? t('training.classifier.noRun') : undefined}
            onClick={() => latest && manifest && apply.mutate({ classifier_id: latest.classifier_id, run_ids: [manifest.run_id] })}
          >
            {t('training.classifier.apply')}
          </Button>
        </div>
      </div>
      <div className="clf-importance">
        <h3 className="sub-title">{t('training.classifier.importance')}</h3>
        {latest ? (
          <ul className="importance-list">
            {latest.feature_importance.slice(0, 6).map((f) => (
              <li key={f.feature}>
                <span className="ellipsis mono small">{f.feature}</span>
                <span className="imp-track" aria-hidden="true">
                  <span className="imp-bar" style={{ width: `${Math.round(100 * f.importance)}%` }} />
                </span>
                <span className="mono small">{formatScore(f.importance, lang, 2)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted small">{t('training.classifier.noClassifier')}</p>
        )}
      </div>
      {latest ? <ConfusionMatrix result={latest} /> : <div className="clf-confusion muted small">{t('training.classifier.confusionEmpty')}</div>}
      <div className="clf-examples">
        <h3 className="sub-title">
          {t('training.classifier.examples')} <span className="muted small">{manifest ? manifest.input.name : ''}</span>
        </h3>
        {manifest ? <ClassifierViewer run={manifest} classes={classes} current={current} examples={examples} onClick={(x, y) => void click(x, y)} /> : <p className="muted small">{t('training.classifier.noRun')}</p>}
        {clickError ? <ErrorNote error={toErrorPayload(clickError)} compact /> : null}
        {train.error ? <ErrorNote error={toErrorPayload(train.error)} compact /> : null}
        {apply.error ? <ErrorNote error={toErrorPayload(apply.error)} compact /> : null}
        {fractions.data?.[0] ? (
          <p className="small" role="status">
            {t('training.classifier.fractions', {
              run: shortRunId(fractions.data[0].run_id),
              values: fractions.data[0].class_names.map((n, i) => `${n} ${formatNumber(100 * (fractions.data?.[0]?.fractions[i] ?? 0), lang, 1)} %`).join(', '),
            })}
          </p>
        ) : null}
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- lineage, compute, log

function LineagePanel({ models, tip }: { models: ModelsPage | undefined; tip: string | null }) {
  const { t } = useTranslation();
  const chain = lineage(models?.versions ?? [], tip);
  return (
    <Panel title={t('training.lineage.title')} className="lineage-panel">
      {chain.length === 0 ? <p className="muted pad">{t('training.lineage.empty')}</p> : null}
      <ol className="model-lineage">
        {chain.map((node, i) => (
          <li key={node.version} className="lineage-node">
            {i > 0 ? <ArrowRight size={14} className="muted" aria-hidden="true" /> : null}
            <span className="lineage-col">
              <span className={`lineage-box status-${node.status}`}>
                <span className="mono">{node.version}</span>
                <span className="small muted">{node.version === 'base' ? t('training.lineage.base') : t(`training.status.${node.status}`)}</span>
              </span>
              {node.trainingHash ? (
                <span className="lineage-data small mono" title={node.trainingHash}>
                  {t('training.lineage.trainData')} {node.trainingHash.slice(0, 8)}…
                </span>
              ) : null}
            </span>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function ComputePanel({ job }: { job: TrainingJob | null }) {
  const { t, i18n } = useTranslation();
  const gpu = job?.device === 'cuda' ? job.gpu_name : null;
  return (
    <Panel title={t('training.compute.title')} className="compute-panel">
      <ul className="compute-options">
        <li className="compute-option selected">
          <input type="radio" checked readOnly aria-label={t('training.compute.local')} />
          <span>
            <span className="compute-name">
              <Cpu size={14} aria-hidden="true" /> {t('training.compute.local')}
            </span>
            <span className="muted small">
              {gpu ? t('training.compute.gpu', { name: gpu }) : t('training.compute.auto')}
              {job?.gpu_utilization !== null && job?.gpu_utilization !== undefined ? ` · ${t('training.compute.utilization', { value: formatNumber(job.gpu_utilization, i18n.language, 0) })}` : ''}
            </span>
            {job ? <span className="muted small mono ellipsis" title={job.worker_python}>{job.worker_python}</span> : null}
          </span>
        </li>
        <li className="compute-option disabled">
          <input type="radio" disabled aria-label={t('training.compute.cluster')} />
          <span>
            <span className="compute-name">
              <Server size={14} aria-hidden="true" /> {t('training.compute.cluster')}
            </span>
            <span className="muted small">{t('training.compute.clusterPlanned')}</span>
          </span>
        </li>
      </ul>
    </Panel>
  );
}

function LogPanel({ job }: { job: TrainingJob | null }) {
  const { t } = useTranslation();
  const lines = job?.log ?? [];
  return (
    <Panel title={t('training.log.title')} className="log-panel" bodyClassName="training-log-body" scrollable actions={job ? <span className="chip mono small">{`${job.epoch ?? 0} / ${job.hyperparameters.epochs ?? 100}`}</span> : null}>
      {lines.length === 0 ? <p className="muted small">{t('training.log.empty')}</p> : null}
      <ol className="training-log mono small" aria-live="off">
        {lines.slice(-60).map((line, i) => (
          <li key={`${i}-${line}`}>
            <span className="dot" aria-hidden="true" />
            {line}
          </li>
        ))}
      </ol>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function TrainingTab() {
  const { t } = useTranslation();
  const ref = useStudio((s) => s.ref);
  const project = projectOf(ref);
  const set = useTrainingSet(project);
  const models = useModels();
  const [picked, setPicked] = useState<string | null>(null);
  const versions = models.data?.versions ?? [];
  const selected = picked && versions.some((v) => v.version === picked) ? picked : models.data ? defaultCompared(versions, models.data.production) : null;
  const selectedSummary = versions.find((v) => v.version === selected) ?? null;
  const version = useModelVersion(selected);
  const job = useTrainingJob(models.data?.training?.training_id ?? null);
  const liveJob = job.data ?? models.data?.training ?? null;

  if (models.error && !models.data) return <ErrorNote error={toErrorPayload(models.error)} />;

  return (
    <div className="training-grid">
      <div className="training-row row-teach">
        <TeachPanel set={set.data} models={models.data} job={liveJob} compared={selectedSummary} project={project} />
      </div>
      <div className="training-row row-data">
        <TrainingDataPanel set={set.data} error={set.error} />
      </div>
      <ActiveLearningPanel project={project} />
      <TrainingRunPanel job={liveJob} models={models.data} />
      <ComparePanel version={version.data} models={models.data} error={version.error} />
      <RegistryPanel models={models.data} selected={selected} onSelect={setPicked} />
      <ClassifierPanel />
      <div className="training-row row-bottom">
        <LineagePanel models={models.data} tip={selected} />
        <ComputePanel job={liveJob} />
        <LogPanel job={liveJob} />
      </div>
      <p className="muted small training-footnote">{t('training.footnote')}</p>
    </div>
  );
}

/**
 * Evaluation tab (S11, J4, R-11): runs scored against the F3 ground truth —
 * F1 versus IoU threshold, the metrics table, the per-image F1 heatmap, the
 * TP/FP/FN error overlay, the gate frozen before the first run, the MLflow
 * experiment table and the report exports. Without the ground truth it shows
 * how to attach F3.
 */

import { Database, Download, ExternalLink, Info, Play } from 'lucide-react';
import { useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload, urls } from '../../api/client';
import { useEvaluate, useEvaluation, useEvaluations, useGroundTruth, useTracking } from '../../api/queries';
import type { EngineName, EvalReport, GroundTruthInfo, ImageEvaluation, TrackingStatus } from '../../api/types';
import { ENGINE_COLORS, ENGINE_ORDER, f1Color, heatmap, shortImageName, trackingRows } from '../../lib/evaluation';
import { formatBytes, formatDateTimeUtc, formatScore, shortRunId } from '../../lib/format';
import { useNavigation } from '../../state/actions';
import { axisStyle, categoryAxisStyle, type ChartOption, EChart } from '../charts/EChart';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';

const GROUND_TRUTH = 'f3';

function engineOrder(report: EvalReport) {
  return [...report.engines].sort((a, b) => ENGINE_ORDER.indexOf(a.engine) - ENGINE_ORDER.indexOf(b.engine));
}

function EngineDot({ engine }: { engine: EngineName }) {
  return <span className="dot" style={{ background: ENGINE_COLORS[engine] }} aria-hidden="true" />;
}

// ----------------------------------------------------------------------------- empty state

function AttachGroundTruth({ gt }: { gt: GroundTruthInfo | undefined }) {
  const { t } = useTranslation();
  const fetchCommand = gt?.fetch_command ?? `bia fixtures fetch ${GROUND_TRUTH}`;
  const evalCommand = `bia eval --gt ${GROUND_TRUTH} --segment-missing`;
  return (
    <Panel title={t('evaluation.attachTitle')} className="attach-panel">
      <div className="attach-body">
        <Database size={28} aria-hidden="true" className="c-cyan" />
        <div>
          <p>{t('evaluation.attachText', { name: gt?.name ?? 'F3', images: gt?.images ?? 10 })}</p>
          {gt ? (
            <p className="muted small">
              {t('evaluation.attachState', { present: gt.present, images: gt.images, directory: gt.directory })} · {gt.licence}
            </p>
          ) : null}
          <ol className="attach-steps">
            <li>
              <span className="field-label">{t('evaluation.stepFetch')}</span>
              <code className="cmd mono">{fetchCommand}</code>
              <CopyButton text={fetchCommand} label={`${t('common.copy')} ${fetchCommand}`} />
            </li>
            <li>
              <span className="field-label">{t('evaluation.stepEval')}</span>
              <code className="cmd mono">{evalCommand}</code>
              <CopyButton text={evalCommand} label={`${t('common.copy')} ${evalCommand}`} />
            </li>
          </ol>
          {gt ? (
            <p className="small">
              <a className="link-btn" href={gt.source} target="_blank" rel="noreferrer">
                {gt.source}
              </a>
            </p>
          ) : null}
        </div>
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- metrics

function F1Chart({ report }: { report: EvalReport }) {
  const { t, i18n } = useTranslation();
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 46, right: 14, top: 26, bottom: 36 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: {
        type: 'category',
        data: report.thresholds.map((v) => v.toFixed(2)),
        name: t('evaluation.iouAxis'),
        nameLocation: 'middle',
        nameGap: 22,
        ...categoryAxisStyle(),
      },
      yAxis: { type: 'value', min: 0, max: 1, name: t('evaluation.f1Axis'), ...axisStyle(i18n.language) },
      series: engineOrder(report).map((e) => ({
        type: 'line' as const,
        name: t(`engines.${e.engine}`),
        data: report.thresholds.map((iou) => e.thresholds.find((p) => Math.abs(p.iou - iou) < 1e-6)?.f1 ?? null),
        symbolSize: 6,
        lineStyle: { color: ENGINE_COLORS[e.engine], width: 2 },
        itemStyle: { color: ENGINE_COLORS[e.engine] },
      })),
    }),
    [report, t, i18n.language],
  );
  return (
    <Panel title={t('evaluation.f1Title')} className="chart-panel f1-panel">
      <span className="chart-legend small">
        {engineOrder(report).map((e) => (
          <span key={e.engine} className="legend-item">
            <EngineDot engine={e.engine} /> {t(`engines.${e.engine}`)} {e.model_id ? <span className="muted">({e.model_id})</span> : null}
          </span>
        ))}
      </span>
      <EChart option={option} label={t('evaluation.f1Label')} className="eval-chart" />
    </Panel>
  );
}

function MetricsTable({ report }: { report: EvalReport }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const engines = engineOrder(report);
  const best = Math.max(...engines.map((e) => e.f1_at_50 ?? -1));
  const fmt = (v: number | null | undefined) => formatScore(v, lang, 3);
  return (
    <Panel title={t('evaluation.metricsTitle')} className="metrics-panel">
      <table className="dtable metrics-table">
        <caption className="visually-hidden">{t('evaluation.metricsCaption', { name: report.ground_truth_name })}</caption>
        <thead>
          <tr>
            <th scope="col">{t('evaluation.cols.engine')}</th>
            <th scope="col" className="num">
              AP@0.5
            </th>
            <th scope="col" className="num">
              AP@0.75
            </th>
            <th scope="col" className="num">
              F1@0.5
            </th>
            <th scope="col" className="num">
              {t('evaluation.cols.precision')}
            </th>
            <th scope="col" className="num">
              {t('evaluation.cols.recall')}
            </th>
            <th scope="col" className="num">
              {t('evaluation.cols.miou')}
            </th>
            <th scope="col" className="num">
              {t('evaluation.cols.objects')}
            </th>
          </tr>
        </thead>
        <tbody>
          {engines.map((e) => (
            <tr key={e.engine}>
              <th scope="row">
                <EngineDot engine={e.engine} /> {t(`engines.${e.engine}`)} <span className="muted mono small">{e.model_id}</span>
              </th>
              <td className="mono num">{fmt(e.ap_at_50)}</td>
              <td className="mono num">{fmt(e.ap_at_75)}</td>
              <td className={`mono num f1-cell${e.f1_at_50 === best ? ' best' : ''}`}>{fmt(e.f1_at_50)}</td>
              <td className="mono num">{fmt(e.precision_at_50)}</td>
              <td className="mono num">{fmt(e.recall_at_50)}</td>
              <td className="mono num">{fmt(e.mean_matched_iou)}</td>
              <td className="mono num">
                {e.pred_objects} / {e.gt_objects}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small matching-note">
        {t('evaluation.matchingRules')}
      </p>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- per image

function HeatmapPanel({ report, selected, onSelect }: { report: EvalReport; selected: ImageEvaluation | null; onSelect: (item: ImageEvaluation) => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const matrix = useMemo(() => heatmap(report), [report]);
  return (
    <Panel title={t('evaluation.heatmapTitle', { count: matrix.images.length })} className="heatmap-panel" scrollable>
      <table className="dtable heatmap">
        <caption className="visually-hidden">{t('evaluation.heatmapCaption')}</caption>
        <thead>
          <tr>
            <th scope="col">{t('evaluation.cols.engine')}</th>
            {matrix.images.map((image) => (
              <th key={image} scope="col" className="num" title={image}>
                {shortImageName(image)}
              </th>
            ))}
            <th scope="col" className="num">
              {t('evaluation.mean')}
            </th>
          </tr>
        </thead>
        <tbody>
          {matrix.rows.map((row) => (
            <tr key={row.engine}>
              <th scope="row">
                <EngineDot engine={row.engine} /> {t(`engines.${row.engine}`)}
              </th>
              {row.cells.map((cell, index) => (
                <td key={matrix.images[index]} className="heat-cell num" style={{ background: f1Color(cell?.f1_at_50) }}>
                  {cell ? (
                    <button
                      type="button"
                      className="heat-btn mono"
                      aria-pressed={selected?.overlay === cell.overlay}
                      aria-label={t('evaluation.cellLabel', { engine: t(`engines.${row.engine}`), image: cell.image, f1: formatScore(cell.f1_at_50, lang, 2) })}
                      onClick={() => onSelect(cell)}
                    >
                      {formatScore(cell.f1_at_50, lang, 2)}
                    </button>
                  ) : (
                    '—'
                  )}
                </td>
              ))}
              <td className="heat-cell num mono" style={{ background: f1Color(row.mean) }}>
                {formatScore(row.mean, lang, 2)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function OverlayPanel({ report, item }: { report: EvalReport; item: ImageEvaluation | null }) {
  const { t, i18n } = useTranslation();
  const nav = useNavigation();
  const lang = i18n.language;
  return (
    <Panel title={t('evaluation.overlayTitle')} className="overlay-panel">
      {!item ? (
        <p className="muted pad">{t('evaluation.overlayEmpty')}</p>
      ) : (
        <div className="overlay-body">
          <figure className="overlay-figure">
            <img
              src={urls.evalArtifact(report.eval_id, item.overlay)}
              alt={t('evaluation.overlayAlt', { engine: t(`engines.${item.engine}`), image: item.image, tp: item.tp, fp: item.fp, fn: item.fn })}
            />
            <figcaption className="small mono">
              {t(`engines.${item.engine}`)} · {item.image} · F1 {formatScore(item.f1_at_50, lang, 3)} ·{' '}
              <button type="button" className="link-btn mono" onClick={() => void nav.openRun(item.run_id)} aria-label={t('evaluation.openRun', { run: item.run_id })}>
                {shortRunId(item.run_id)}
              </button>
            </figcaption>
          </figure>
          <ul className="overlay-legend small">
            <li>
              <span className="legend-swatch tp" aria-hidden="true" />
              {t('evaluation.tp', { count: item.tp })}
            </li>
            <li>
              <span className="legend-swatch fp" aria-hidden="true" />
              {t('evaluation.fp', { count: item.fp })}
            </li>
            <li>
              <span className="legend-swatch fn" aria-hidden="true" />
              {t('evaluation.fn', { count: item.fn })}
            </li>
          </ul>
        </div>
      )}
    </Panel>
  );
}

function GateNote({ report }: { report: EvalReport }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const gate = report.gate;
  const verdict = gate.passed === true ? 'passed' : gate.passed === false ? 'failed' : 'undecided';
  return (
    <div className={`gate-note gate-${verdict}`} role="note">
      <Info size={16} aria-hidden="true" />
      <span>
        {t('evaluation.gate', {
          candidate: t(`engines.${gate.candidate_engine}`),
          floor: t(`engines.${gate.floor_engine}`),
          floorF1: formatScore(gate.floor_f1, lang, 3),
        })}
      </span>
      <Chip tone={verdict === 'passed' ? 'green' : verdict === 'failed' ? 'magenta' : 'amber'}>
        {t(`evaluation.gateVerdict.${verdict}`, { value: formatScore(gate.candidate_f1, lang, 3) })}
      </Chip>
      {report.missing.length > 0 ? <span className="muted small">{t('evaluation.missing', { count: report.missing.length })}</span> : null}
    </div>
  );
}

// ----------------------------------------------------------------------------- tracking and exports

function MlflowPanel({ status, error, current }: { status: TrackingStatus | undefined; error: unknown; current: EvalReport }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const rows = useMemo(() => (status ? trackingRows(status, current.gate.candidate_engine) : []), [status, current]);
  const evaluated = new Set(current.images.map((i) => i.run_id));
  const link = status?.ui_url ?? null;
  return (
    <Panel title={t('evaluation.mlflowTitle', { experiment: status?.experiment ?? 'bioimage-agent' })} className="mlflow-panel" bodyClassName="mlflow-body">
      {error && !status ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {status && !status.enabled ? <p className="muted pad">{t('evaluation.mlflowDisabled')}</p> : null}
      {status?.enabled && !status.available ? <p className="muted pad">{t('evaluation.mlflowUnavailable', { reason: status.reason ?? '' })}</p> : null}
      {status?.enabled && status.available ? (
        <div className="mlflow-scroll" tabIndex={0} role="group" aria-label={t('evaluation.mlflowTable')}>
          <table className="dtable mlflow-table">
            <caption className="visually-hidden">{t('evaluation.mlflowTable')}</caption>
            <thead>
              <tr>
                <th scope="col">{t('evaluation.cols.run')}</th>
                <th scope="col" className="num">
                  F1@0.5
                </th>
                <th scope="col" className="num">
                  AP@0.5
                </th>
                <th scope="col">{t('evaluation.cols.params')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.mlflowRunId} className={row.runId && evaluated.has(row.runId) ? 'evaluated' : undefined}>
                  <td className="mono" title={row.label}>
                    {row.kind === 'evaluation' ? <Chip tone="violet">{t('evaluation.evalRun')}</Chip> : null} {row.runId ? shortRunId(row.runId) : row.label}
                  </td>
                  <td className="mono num">{formatScore(row.f1, lang, 3)}</td>
                  <td className="mono num">{formatScore(row.ap, lang, 3)}</td>
                  <td className="mono ellipsis">{row.params || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {link ? (
        <a className="btn btn-default mlflow-link" href={link} target="_blank" rel="noreferrer">
          <ExternalLink size={14} aria-hidden="true" />
          <span>{t('evaluation.openMlflow')}</span>
        </a>
      ) : (
        <Button icon={<ExternalLink size={14} aria-hidden="true" />} disabledReason={t('evaluation.mlflowNoUi')}>
          {t('evaluation.openMlflow')}
        </Button>
      )}
      {current.tracking?.logged ? <p className="muted small mono">{t('evaluation.mlflowLogged', { run: current.tracking.mlflow_run_id })}</p> : null}
    </Panel>
  );
}

function ExportsPanel({ report }: { report: EvalReport }) {
  const { t, i18n } = useTranslation();
  const csv = report.artifacts.find((a) => a.name === 'report.csv');
  return (
    <Panel title={t('evaluation.exportsTitle')} className="eval-exports">
      <ul className="export-list">
        <li>
          <a className="btn btn-default" href={urls.evalArtifact(report.eval_id, 'report.json')} download={`${report.eval_id}_report.json`}>
            <Download size={14} aria-hidden="true" />
            <span>{t('evaluation.exportJson')}</span>
          </a>
        </li>
        {csv ? (
          <li>
            <a className="btn btn-default" href={urls.evalArtifact(report.eval_id, csv.name)} download={`${report.eval_id}_${csv.name}`}>
              <Download size={14} aria-hidden="true" />
              <span>{t('evaluation.exportCsv')}</span>
            </a>
            <span className="muted small">{formatBytes(csv.bytes, i18n.language)}</span>
          </li>
        ) : null}
      </ul>
      <p className="muted small">{t('evaluation.exportsHint', { count: report.images.length })}</p>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function EvaluationTab() {
  const { t } = useTranslation();
  const sets = useGroundTruth();
  const evaluations = useEvaluations();
  const evaluate = useEvaluate();
  const selectId = useId();
  const [picked, setPicked] = useState<string | null>(null);
  const [overlayPick, setOverlayPick] = useState<{ eval: string; overlay: string } | null>(null);
  const gt = sets.data?.find((g) => g.id === GROUND_TRUTH);
  const list = useMemo(() => (evaluations.data ?? []).filter((e) => e.ground_truth === GROUND_TRUTH), [evaluations.data]);
  const evalId = picked && list.some((e) => e.eval_id === picked) ? picked : (list[0]?.eval_id ?? null);
  const report = useEvaluation(evalId);
  const tracking = useTracking(report.data !== undefined);
  const data = report.data;
  const overlayItem =
    data && overlayPick?.eval === data.eval_id
      ? (data.images.find((i) => i.overlay === overlayPick.overlay) ?? null)
      : (data?.images.find((i) => i.engine === data.gate.candidate_engine) ?? data?.images[0] ?? null);

  const run = () =>
    evaluate.mutate({ ground_truth: GROUND_TRUTH }, { onSuccess: (r) => setPicked(r.eval_id) });

  const header = (
    <div className="eval-header">
      <h2 className="eval-title">{t('evaluation.title')}</h2>
      <Chip tone="cyan" icon={<Database size={12} aria-hidden="true" />}>
        {gt ? t('evaluation.setChip', { name: gt.name, images: gt.images }) : 'F3'}
      </Chip>
      {list.length > 0 ? (
        <>
          <label htmlFor={selectId} className="field-label">
            {t('evaluation.report')}
          </label>
          <select id={selectId} className="select" value={evalId ?? ''} onChange={(e) => setPicked(e.target.value)}>
            {list.map((e) => (
              <option key={e.eval_id} value={e.eval_id}>
                {formatDateTimeUtc(e.created_at)} · {e.eval_id}
              </option>
            ))}
          </select>
        </>
      ) : null}
      <span className="spacer" />
      <Button
        variant="primary"
        icon={<Play size={14} aria-hidden="true" />}
        onClick={run}
        disabledReason={!gt?.ready ? t('evaluation.needGroundTruth') : evaluate.isPending ? t('evaluation.running') : undefined}
      >
        {t('evaluation.run')}
      </Button>
    </div>
  );

  if (sets.error && !sets.data) return <ErrorNote error={toErrorPayload(sets.error)} />;

  return (
    <div className="eval-grid">
      {header}
      {evaluate.error ? <ErrorNote error={toErrorPayload(evaluate.error)} compact /> : null}
      {sets.data && !gt?.ready ? <AttachGroundTruth gt={gt} /> : null}
      {gt?.ready && list.length === 0 && !evaluations.isPending ? (
        <Panel title={t('evaluation.noReportTitle')} className="attach-panel">
          <p className="pad">{t('evaluation.noReportText')}</p>
          <p className="pad">
            <code className="cmd mono">bia eval --gt {GROUND_TRUTH} --segment-missing</code>
          </p>
        </Panel>
      ) : null}
      {report.error ? <ErrorNote error={toErrorPayload(report.error)} compact /> : null}
      {data ? (
        <>
          <div className="eval-row top-row">
            <F1Chart report={data} />
            <MetricsTable report={data} />
          </div>
          <div className="eval-row mid-row">
            <HeatmapPanel report={data} selected={overlayItem} onSelect={(item) => setOverlayPick({ eval: data.eval_id, overlay: item.overlay })} />
            <OverlayPanel report={data} item={overlayItem} />
          </div>
          <GateNote report={data} />
          <div className="eval-row bottom-row">
            <MlflowPanel status={tracking.data} error={tracking.error} current={data} />
            <ExportsPanel report={data} />
          </div>
        </>
      ) : null}
    </div>
  );
}

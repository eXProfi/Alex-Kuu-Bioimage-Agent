/**
 * Engine & model cards and the Parameters form of the Segmentation workbench
 * (task_0011, control C6). The engine and diameter are the persisted studio
 * analysis settings shared with the Images tab; the other parameters are
 * session drafts validated against the server's ranges (`/api/segment/params`)
 * before Run segmentation or Run as child may start a job.
 */

import { Calculator, GitBranch, Info, Play } from 'lucide-react';
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useEstimateDiameter, useRunHistory, useSegmentParams, useStartSegmentation, useStatus } from '../../api/queries';
import {
  ENGINE_NAMES,
  type DiameterEstimate,
  type Device,
  type EngineDescriptor,
  type EngineName,
  type ErrorPayload,
  type ParamRange,
  type RunManifest,
  type SegmentationParams,
  type SegmentParamsInfo,
} from '../../api/types';
import { formatEditableNumber, formatNumber, shortRunId } from '../../lib/format';
import { median } from '../../lib/stats';
import { useSegmentation, type ParamDrafts, type ParamField } from '../../state/segmentation';
import { useStudio } from '../../state/studio';
import type { Workspace } from '../../state/workspace';
import { Button, Chip, ErrorNote, Panel, Tooltip } from '../ui';

const FALLBACK_MODEL: Record<EngineName, string> = { cellpose: 'nuclei', bioimageio: 'nuclei', baseline: 'otsu-watershed' };
/** Parameters the engine ignores (shown disabled with a reason). */
const UNUSED: Record<EngineName, ReadonlySet<string>> = {
  cellpose: new Set(),
  bioimageio: new Set(['diameter_px', 'flow_threshold', 'cellprob_threshold', 'tile_overlap']),
  baseline: new Set(['flow_threshold', 'cellprob_threshold', 'tile_overlap']),
};

export function parseDecimal(text: string): number | null {
  const trimmed = text.trim().replace(',', '.');
  if (trimmed === '') return null;
  const value = Number(trimmed);
  return Number.isFinite(value) ? value : Number.NaN;
}

/** True when `value` lies in `range`. */
export function inRange(value: number, range: ParamRange | undefined): boolean {
  if (!Number.isFinite(value)) return false;
  if (!range) return true;
  if (range.min != null && (range.exclusive_min ? value <= range.min : value < range.min)) return false;
  if (range.max != null && (range.exclusive_max ? value >= range.max : value > range.max)) return false;
  return true;
}

function draftsFrom(params: SegmentationParams, locale: string): ParamDrafts {
  return {
    flow_threshold: formatEditableNumber(params.flow_threshold, locale),
    cellprob_threshold: formatEditableNumber(params.cellprob_threshold, locale),
    min_size_px: formatEditableNumber(params.min_size_px, locale),
    norm_low: formatEditableNumber(params.norm_low, locale),
    norm_high: formatEditableNumber(params.norm_high, locale),
    tile_overlap: formatEditableNumber(params.tile_overlap, locale),
  };
}

// ----------------------------------------------------------------------------- engine cards

function engineList(engines: EngineDescriptor[] | undefined): EngineDescriptor[] {
  if (engines?.length) return engines;
  return ENGINE_NAMES.map((name) => ({ name, version: '', models: [], available: true, devices: ['cpu'] }));
}

export function EnginePanel() {
  const { t, i18n } = useTranslation();
  const status = useStatus();
  const history = useRunHistory();
  const engine = useStudio((s) => s.analysis.engine);
  const setAnalysis = useStudio((s) => s.setAnalysis);
  const titleId = useId();
  const engines = engineList(status.data?.engines);

  const runtime = (name: EngineName): string => {
    const durations = (history.data ?? []).filter((r) => r.engine === name && r.status === 'succeeded').map((r) => r.duration_s);
    const value = median(durations);
    return value === null ? t('seg.engine.noRuns') : t('seg.engine.runtimeValue', { seconds: formatNumber(value, i18n.language, 1), count: durations.length });
  };

  const choose = (name: EngineName) => setAnalysis({ engine: name });
  const onKeyDown = (e: React.KeyboardEvent, index: number) => {
    const delta = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0;
    if (!delta) return;
    e.preventDefault();
    const next = engines[(index + delta + engines.length) % engines.length]!;
    choose(next.name);
    document.getElementById(`seg-engine-${next.name}`)?.focus();
  };

  return (
    <Panel title={<span id={titleId}>{t('seg.engine.title')}</span>} className="seg-engines">
      <div className="seg-engine-cards" role="radiogroup" aria-labelledby={titleId}>
        {engines.map((e, index) => {
          const selected = e.name === engine;
          const model = e.models[0] ?? '';
          return (
            <div
              key={e.name}
              id={`seg-engine-${e.name}`}
              role="radio"
              aria-checked={selected}
              aria-label={t(`analysis.${e.name}`, { model }).trim()}
              tabIndex={selected ? 0 : -1}
              className={`seg-engine-card${selected ? ' selected' : ''}${e.available ? '' : ' unavailable'}`}
              onClick={() => choose(e.name)}
              onKeyDown={(ev) => {
                if (ev.key === ' ' || ev.key === 'Enter') {
                  ev.preventDefault();
                  choose(e.name);
                } else onKeyDown(ev, index);
              }}
            >
              <div className="seg-engine-head">
                <span className="seg-radio" aria-hidden="true" />
                <strong>{t(`engines.${e.name}`)}</strong>
                <span className="muted small">{e.version ? e.version.split(',')[0] : ''}</span>
                {e.available ? (
                  <Chip tone="green">{t('seg.engine.available')}</Chip>
                ) : (
                  <Chip tone="amber" title={e.reason ?? undefined}>
                    {t('seg.engine.unavailable')}
                  </Chip>
                )}
              </div>
              <dl className="seg-engine-facts">
                <dt>{t('seg.engine.model')}</dt>
                <dd className="mono">{model || '—'}</dd>
                <dt>{t('seg.engine.weights')}</dt>
                <dd className="mono">{e.weights ?? t('seg.engine.algorithmic')}</dd>
                <dt>{t('seg.engine.licence')}</dt>
                <dd>{e.licence ?? '—'}</dd>
                <dt>{t('seg.engine.device')}</dt>
                <dd>{e.devices.includes('cuda') ? t('seg.engine.gpu') : t('seg.engine.cpu')}</dd>
                <dt>{t('seg.engine.runtime')}</dt>
                <dd>{runtime(e.name)}</dd>
              </dl>
              {!e.available && e.reason ? <p className="small c-amber">{e.reason}</p> : null}
            </div>
          );
        })}
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- parameters

interface FieldProps {
  id: string;
  label: string;
  help: string;
  error: string | null;
  disabledReason?: string | null;
  children: (props: { id: string; 'aria-invalid'?: boolean; 'aria-describedby'?: string; disabled: boolean }) => React.ReactNode;
  extra?: React.ReactNode;
}

function Field({ id, label, help, error, disabledReason, children, extra }: FieldProps) {
  const errorId = `${id}-error`;
  return (
    <div className="seg-field">
      <Tooltip text={help}>
        <button type="button" className="seg-info" aria-label={help}>
          <Info size={13} aria-hidden="true" />
        </button>
      </Tooltip>
      <label htmlFor={id}>{label}</label>
      <div className="seg-field-input">
        {children({
          id,
          ...(error ? { 'aria-invalid': true, 'aria-describedby': errorId } : {}),
          disabled: Boolean(disabledReason),
        })}
        {extra}
      </div>
      {error ? (
        <p id={errorId} className="field-error seg-field-error" role="alert">
          {error}
        </p>
      ) : disabledReason ? (
        <p className="muted small seg-field-error">{disabledReason}</p>
      ) : null}
    </div>
  );
}

interface Validated {
  params: Partial<SegmentationParams> | null;
  errors: Partial<Record<ParamField | 'diameter_px', string>>;
}

function validate(
  info: SegmentParamsInfo | undefined,
  drafts: ParamDrafts | null,
  diameter: string,
  engine: EngineName,
  device: Device,
  model: string,
  rangeText: (field: string, unit: string) => string,
): Validated {
  const errors: Validated['errors'] = {};
  if (!info || !drafts) return { params: null, errors };
  const unused = UNUSED[engine];
  const out: Partial<SegmentationParams> = { engine, model, device };
  const d = unused.has('diameter_px') ? null : parseDecimal(diameter);
  if (d !== null && !inRange(d, info.ranges.diameter_px)) errors.diameter_px = rangeText('diameter_px', 'px');
  else out.diameter_px = d;
  const numeric: Array<[ParamField, string]> = [
    ['flow_threshold', ''],
    ['cellprob_threshold', ''],
    ['min_size_px', 'px'],
    ['norm_low', '%'],
    ['norm_high', '%'],
    ['tile_overlap', ''],
  ];
  for (const [field, unit] of numeric) {
    if (unused.has(field)) continue;
    const value = parseDecimal(drafts[field]);
    if (value === null || !inRange(value, info.ranges[field]) || (field === 'min_size_px' && !Number.isInteger(value))) {
      errors[field] = rangeText(field, unit);
    } else (out as Record<string, unknown>)[field] = value;
  }
  return { params: Object.keys(errors).length ? null : out, errors };
}

export function ParamsPanel({ workspace, openRun }: { workspace: Workspace; openRun: RunManifest | null }) {
  const { t, i18n } = useTranslation();
  const info = useSegmentParams();
  const status = useStatus();
  const engine = useStudio((s) => s.analysis.engine);
  const diameter = useStudio((s) => s.analysis.diameter);
  const setAnalysis = useStudio((s) => s.setAnalysis);
  const setPlane = useStudio((s) => s.setPlane);
  const drafts = useSegmentation((s) => s.params);
  const setParams = useSegmentation((s) => s.setParams);
  const setParam = useSegmentation((s) => s.setParam);
  const device = useSegmentation((s) => s.device);
  const setDevice = useSegmentation((s) => s.setDevice);
  const start = useStartSegmentation();
  const estimate = useEstimateDiameter();
  const [error, setError] = useState<ErrorPayload | null>(null);
  const [estimated, setEstimated] = useState<DiameterEstimate | null>(null);
  const [submitted, setSubmitted] = useState<string | null>(null);
  const base = useId();

  // Drafts start from the server defaults once.
  useEffect(() => {
    if (info.data && !useSegmentation.getState().params) setParams(draftsFrom(info.data.defaults, i18n.language));
  }, [info.data, setParams, i18n.language]);

  const descriptor = status.data?.engines.find((e) => e.name === engine);
  const model = descriptor?.models[0] ?? FALLBACK_MODEL[engine];
  const range = (field: string) => info.data?.ranges[field];
  const rangeText = (field: string, unit: string) => {
    const r = range(field);
    return t('seg.params.range', {
      min: r?.min != null ? formatNumber(r.min, i18n.language, 3) : '−∞',
      max: r?.max != null ? formatNumber(r.max, i18n.language, 3) : '∞',
      unit,
    });
  };
  const { params, errors } = validate(info.data, drafts, diameter, engine, device, model, rangeText);
  const unused = UNUSED[engine];
  const unusedReason = t('seg.params.unused', { engine: t(`engines.${engine}`) });

  const meta = workspace.meta;
  const plane = workspace.plane;
  const levelInfo = meta && plane ? meta.levels.find((l) => l.level === plane.level) : undefined;
  const umPerPx = meta?.pixel_size?.x != null ? meta.pixel_size.x * (levelInfo?.downsample ?? 1) : null;
  const diameterValue = parseDecimal(diameter);
  const diameterUm = umPerPx !== null && diameterValue !== null && Number.isFinite(diameterValue) ? diameterValue * umPerPx : null;

  let reason: string | null = null;
  if (!workspace.ref) reason = t('analysis.noImage');
  else if (!meta || !plane) reason = t('analysis.metadataPending');
  else if (descriptor && !descriptor.available) reason = t('analysis.engineUnavailable', { engine: t(`engines.${engine}`), reason: descriptor.reason ?? '' });
  else if (!params) reason = info.isLoading ? t('common.loading') : t('seg.params.fixErrors');
  else if (start.isPending) reason = t('common.loading');
  const parentReason = reason ?? (openRun?.status === 'succeeded' ? null : t('seg.params.noParent'));

  const runJob = async (asChild: boolean) => {
    if (!params || !workspace.ref || !plane || (asChild ? parentReason : reason)) return;
    setError(null);
    setSubmitted(null);
    try {
      const job = await start.mutateAsync({
        ref: workspace.ref,
        plane: { t: plane.t, c: plane.c, z: plane.z, level: plane.level },
        params,
        parent_run: asChild ? (openRun?.run_id ?? null) : null,
        idempotency_key: crypto.randomUUID(),
      });
      setSubmitted(job.job_id);
    } catch (e) {
      setError(toErrorPayload(e));
    }
  };

  const runEstimate = async () => {
    if (!workspace.ref || !plane || !drafts) return;
    setError(null);
    try {
      const low = parseDecimal(drafts.norm_low);
      const high = parseDecimal(drafts.norm_high);
      const result = await estimate.mutateAsync({
        ref: workspace.ref,
        plane: { t: plane.t, c: plane.c, z: plane.z, level: plane.level },
        ...(low !== null && Number.isFinite(low) ? { norm_low: low } : {}),
        ...(high !== null && Number.isFinite(high) ? { norm_high: high } : {}),
      });
      setEstimated(result);
      setAnalysis({ diameter: formatEditableNumber(result.suggested_px, i18n.language) });
    } catch (e) {
      setError(toErrorPayload(e));
    }
  };

  // Ctrl+Enter runs, Ctrl+Shift+Enter runs as a child of the open run (Segmentation tab only).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey) || e.altKey) return;
      if (useStudio.getState().tab !== 'segmentation') return;
      e.preventDefault();
      void runJob(e.shiftKey);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const applyRunParams = () => {
    if (!openRun) return;
    const p = openRun.params;
    if (ENGINE_NAMES.includes(p.engine)) setAnalysis({ engine: p.engine });
    setAnalysis({ diameter: p.diameter_px == null ? '' : formatEditableNumber(p.diameter_px, i18n.language) });
    setParams(draftsFrom(p, i18n.language));
    setDevice(p.device);
  };

  const numericField = (field: ParamField, unit: string, help: string, extra?: React.ReactNode) => (
    <Field
      key={field}
      id={`${base}-${field}`}
      label={t(`seg.params.${field}`)}
      help={help}
      error={errors[field] ?? null}
      disabledReason={unused.has(field) ? unusedReason : null}
      extra={extra}
    >
      {(props) => (
        <span className="seg-input-unit">
          <input
            {...props}
            className="input num-input mono"
            inputMode="decimal"
            value={drafts?.[field] ?? ''}
            onChange={(e) => setParam(field, e.target.value)}
          />
          {unit ? <span className="muted small">{unit}</span> : null}
        </span>
      )}
    </Field>
  );

  const channels = meta ? [...meta.channels].sort((a, b) => a.index - b.index) : [];

  return (
    <Panel
      title={t('seg.params.title')}
      className="seg-params"
      actions={
        openRun?.status === 'succeeded' ? (
          <Button variant="ghost" onClick={applyRunParams} tooltip={t('seg.params.fromRunHint')}>
            {t('seg.params.fromRun', { run: shortRunId(openRun.run_id) })}
          </Button>
        ) : null
      }
    >
      <div className="seg-param-grid">
        <Field
          id={`${base}-diameter`}
          label={t('seg.params.diameter_px')}
          help={t('seg.help.diameter_px')}
          error={errors.diameter_px ?? null}
          disabledReason={unused.has('diameter_px') ? unusedReason : null}
          extra={diameterUm !== null && !errors.diameter_px ? <span className="muted small mono">≈ {formatNumber(diameterUm, i18n.language, 2)} µm</span> : null}
        >
          {(props) => (
            <span className="seg-input-unit">
              <input
                {...props}
                className="input num-input mono"
                inputMode="decimal"
                placeholder={t('analysis.diameterPlaceholder')}
                value={unused.has('diameter_px') ? '' : diameter}
                onChange={(e) => setAnalysis({ diameter: e.target.value })}
              />
              <span className="muted small">px</span>
            </span>
          )}
        </Field>
        {numericField('flow_threshold', '', t('seg.help.flow_threshold'))}
        {numericField('cellprob_threshold', '', t('seg.help.cellprob_threshold'))}
        {numericField('min_size_px', 'px', t('seg.help.min_size_px'))}
        {numericField('norm_low', '%', t('seg.help.norm_low'))}
        {numericField('norm_high', '%', t('seg.help.norm_high'))}
        {numericField(
          'tile_overlap',
          '',
          t('seg.help.tile_overlap'),
          info.data ? <span className="muted small">{t('seg.params.tileSize', { size: info.data.tile_size_px })}</span> : null,
        )}
        <Field id={`${base}-device`} label={t('seg.params.device')} help={t('seg.help.device')} error={null}>
          {(props) => (
            <select {...props} className="select" value={device} onChange={(e) => setDevice(e.target.value as Device)}>
              <option value="auto">{t('seg.params.deviceAuto')}</option>
              <option value="cpu">{t('seg.engine.cpu')}</option>
              <option value="cuda">{t('seg.engine.gpu')}</option>
            </select>
          )}
        </Field>
        <Field id={`${base}-channel`} label={t('seg.params.channel')} help={t('seg.help.channel')} error={null} disabledReason={meta ? null : t('analysis.noImage')}>
          {(props) => (
            <select
              {...props}
              className="select"
              value={plane?.c ?? 0}
              onChange={(e) => plane && setPlane({ ...plane, c: Number(e.target.value) })}
            >
              {channels.map((c) => (
                <option key={c.index} value={c.index}>
                  {t('seg.params.channelOption', { index: c.index, name: c.name })}
                </option>
              ))}
            </select>
          )}
        </Field>
      </div>
      <div className="seg-run-row">
        <Button
          variant="primary"
          icon={<Play size={14} aria-hidden="true" />}
          aria-keyshortcuts="Control+Enter"
          disabledReason={reason}
          onClick={() => void runJob(false)}
        >
          {t('analysis.run')}
          <kbd className="kbd-inline" aria-hidden="true">Ctrl+Enter</kbd>
        </Button>
        <Button
          icon={<GitBranch size={14} aria-hidden="true" />}
          aria-keyshortcuts="Control+Shift+Enter"
          disabledReason={parentReason}
          onClick={() => void runJob(true)}
        >
          {openRun ? t('seg.params.runChild', { run: shortRunId(openRun.run_id) }) : t('seg.params.runChildNone')}
          <kbd className="kbd-inline" aria-hidden="true">Ctrl+Shift+Enter</kbd>
        </Button>
        <Button
          icon={<Calculator size={14} aria-hidden="true" />}
          disabledReason={!workspace.ref || !plane ? t('analysis.noImage') : estimate.isPending ? t('common.loading') : null}
          onClick={() => void runEstimate()}
        >
          {t('seg.params.estimate')}
        </Button>
        <p className="muted small seg-run-note">{t('seg.params.note')}</p>
      </div>
      <p className="small c-green" role="status">
        {estimated
          ? t('seg.params.estimated', {
              px: formatNumber(estimated.diameter_px, i18n.language, 1),
              method: t(`seg.params.method.${estimated.method}`),
              seconds: formatNumber(estimated.seconds, i18n.language, 1),
            })
          : null}
        {submitted ? ` ${t('seg.params.submitted', { job: submitted.slice(4, 12) })}` : null}
      </p>
      {error ? <ErrorNote error={error} compact /> : null}
    </Panel>
  );
}

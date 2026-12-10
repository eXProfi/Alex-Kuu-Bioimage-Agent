/**
 * S5 plane & channel strip: T, C, Z sliders with numeric fields (control C2:
 * arrows ±1, PageUp/PageDown ±10; Z hidden for a single plane), the pyramid
 * level radio list with sizes, channel chips with colours, the intensity
 * histogram with p1 / p99 handles, numeric fields and Reset (control C3), and
 * the compact analysis controls (control C6).
 */

import { Play, RotateCcw } from 'lucide-react';
import { useEffect, useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useJobs, useStartSegmentation, useStatus } from '../../api/queries';
import { ENGINE_NAMES, type EngineDescriptor, type EngineName, type ErrorPayload, type Histogram, type ImageMetadata } from '../../api/types';
import { formatEditableNumber, formatMeasure, parseEditableNumber, shortJobId } from '../../lib/format';
import { clampIndex, levelFits, type PlaneState, stepIndex } from '../../lib/plane';
import { useStudio } from '../../state/studio';
import type { ResolvedChannel, Workspace } from '../../state/workspace';
import { CHART, EChart, axisStyle, type ChartOption } from '../charts/EChart';
import { Button, ErrorNote, Panel, useSyncedDraft } from '../ui';

// ----------------------------------------------------------------------------- plane sliders

function PlaneSlider({ short, label, value, size, onChange }: { short: string; label: string; value: number; size: number; onChange: (v: number) => void }) {
  const { t } = useTranslation();
  const id = useId();
  const [draft, setDraft] = useSyncedDraft(String(value));
  const fill = size > 1 ? (value / (size - 1)) * 100 : 0;
  const commit = () => {
    const parsed = Number(draft);
    const next = clampIndex(Number.isFinite(parsed) ? parsed : value, size);
    setDraft(String(next));
    if (next !== value) onChange(next);
  };
  return (
    <div className="plane-row">
      <label htmlFor={id} className="plane-short" title={label}>
        {short}
      </label>
      <input
        id={id}
        type="range"
        min={0}
        max={Math.max(0, size - 1)}
        step={1}
        value={value}
        aria-label={label}
        aria-valuetext={`${value} / ${size}`}
        disabled={size <= 1}
        style={{ '--fill': `${fill}%` } as React.CSSProperties}
        onChange={(e) => onChange(clampIndex(Number(e.target.value), size))}
        onKeyDown={(e) => {
          if (e.key === 'PageUp' || e.key === 'PageDown') {
            const next = stepIndex(value, size, e.key);
            if (next !== null) {
              e.preventDefault();
              onChange(next);
            }
          }
        }}
      />
      <input
        className="input num-input mono"
        type="number"
        min={0}
        max={Math.max(0, size - 1)}
        value={draft}
        aria-label={label}
        disabled={size <= 1}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') commit();
          else if (e.key === 'PageUp' || e.key === 'PageDown') {
            const next = stepIndex(value, size, e.key);
            if (next !== null) {
              e.preventDefault();
              onChange(next);
            }
          }
        }}
      />
      <span className="plane-of mono">{t('plane.of', { count: size })}</span>
    </div>
  );
}

// ----------------------------------------------------------------------------- histogram

function nice(value: number, lang: string): string {
  return formatMeasure(value, lang);
}

function RangeHandles({
  hist,
  low,
  high,
  onChange,
}: {
  hist: Histogram;
  low: number;
  high: number;
  onChange: (low: number, high: number) => void;
}) {
  const { t, i18n } = useTranslation();
  const min = hist.min;
  const max = hist.max > hist.min ? hist.max : hist.min + 1;
  const step = (max - min) / 1000;
  const pct = (v: number) => ((Math.min(max, Math.max(min, v)) - min) / (max - min)) * 100;
  return (
    <div className="range-handles" style={{ '--lo': `${pct(low)}%`, '--hi': `${pct(high)}%` } as React.CSSProperties}>
      <input
        type="range"
        className="handle handle-low"
        min={min}
        max={max}
        step={step}
        value={Math.min(max, Math.max(min, low))}
        aria-label={t('plane.lowLabel')}
        aria-valuetext={nice(low, i18n.language)}
        onChange={(e) => {
          const v = Number(e.target.value);
          onChange(Math.min(v, high - step), high);
        }}
      />
      <input
        type="range"
        className="handle handle-high"
        min={min}
        max={max}
        step={step}
        value={Math.min(max, Math.max(min, high))}
        aria-label={t('plane.highLabel')}
        aria-valuetext={nice(high, i18n.language)}
        onChange={(e) => {
          const v = Number(e.target.value);
          onChange(low, Math.max(v, low + step));
        }}
      />
    </div>
  );
}

/** Display-range field. A text field with decimal input mode, so the number follows the UI language rather than the browser locale. */
function NumberField({ label, short, value, onCommit, invalid }: { label: string; short: string; value: number; onCommit: (v: number) => void; invalid: boolean }) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  const id = useId();
  const [draft, setDraft] = useSyncedDraft(formatEditableNumber(value, lang), `${value}|${lang}`);
  const commit = () => {
    const v = parseEditableNumber(draft);
    if (v !== null) onCommit(v);
    else setDraft(formatEditableNumber(value, lang));
  };
  return (
    <span className="range-field">
      <label htmlFor={id} className={`range-short ${short === 'p1' ? 'c-magenta' : 'c-amber'}`} title={label}>
        {short}
      </label>
      <input
        id={id}
        className="input num-input mono"
        type="text"
        inputMode="decimal"
        autoComplete="off"
        spellCheck={false}
        value={draft}
        aria-label={label}
        aria-invalid={invalid || undefined}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === 'Enter' && commit()}
      />
    </span>
  );
}

function HistogramBlock({ meta, channel, workspace }: { meta: ImageMetadata; channel: ResolvedChannel | undefined; workspace: Workspace }) {
  const { t, i18n } = useTranslation();
  const setChannelDisplay = useStudio((s) => s.setChannelDisplay);
  const resetChannelRange = useStudio((s) => s.resetChannelRange);
  const [rangeError, setRangeError] = useState(false);
  const hist = workspace.analysisHistogram.data;
  const low = channel?.low ?? hist?.p1 ?? 0;
  const high = channel?.high ?? hist?.p99_8 ?? 1;
  const name = channel?.name ?? '';
  const lang = i18n.language;

  const option = useMemo<ChartOption | null>(() => {
    if (!hist) return null;
    const data = hist.counts.map((c, i) => [((hist.bins[i] ?? 0) + (hist.bins[i + 1] ?? 0)) / 2, Math.max(1, c), c]);
    return {
      animation: false,
      grid: { left: 44, right: 12, top: 8, bottom: 22 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#0c1328',
        borderColor: '#1d3a6b',
        textStyle: { color: '#e6edf7', fontSize: 11 },
        formatter: (params: unknown) => {
          const p = (Array.isArray(params) ? params[0] : params) as { value: [number, number, number] } | undefined;
          if (!p) return '';
          return `${t('plane.intensity')}: ${nice(p.value[0], lang)}<br/>${t('plane.count')}: ${p.value[2]}`;
        },
      },
      xAxis: {
        type: 'value',
        min: hist.min,
        max: hist.max > hist.min ? hist.max : hist.min + 1,
        ...axisStyle(lang),
        axisLabel: { ...axisStyle(lang).axisLabel, showMinLabel: false, showMaxLabel: false },
        splitLine: { show: false },
      },
      yAxis: { type: 'log', min: 1, logBase: 10, ...axisStyle(), axisLabel: { ...axisStyle().axisLabel, formatter: (v: number) => `1e${Math.round(Math.log10(v))}` } },
      series: [
        {
          type: 'line',
          step: 'middle',
          symbol: 'none',
          data,
          lineStyle: { color: CHART.green, width: 1 },
          areaStyle: { color: 'rgba(34, 197, 94, 0.35)' },
          markLine: {
            symbol: 'none',
            silent: true,
            animation: false,
            // The values are shown in the p1 / p99 fields above the chart.
            label: { show: false },
            data: [
              { xAxis: low, lineStyle: { color: CHART.magenta, type: 'dashed', width: 1.5 } },
              { xAxis: high, lineStyle: { color: CHART.amber, type: 'dashed', width: 1.5 } },
            ],
          },
        },
      ],
    };
  }, [hist, low, high, t, lang]);

  const commitRange = (lo: number, hi: number) => {
    if (!(hi > lo)) {
      setRangeError(true);
      return;
    }
    setRangeError(false);
    if (!channel) return;
    setChannelDisplay(meta.ref, channel.index, { low: lo, high: hi }, { visible: channel.visible, color: channel.color, low: null, high: null });
  };

  return (
    <div className="strip-col strip-hist">
      <div className="strip-head">
        <span className="field-label">{t('plane.histogram', { channel: name })}</span>
        <span className="range-fields">
          <NumberField label={t('plane.lowLabel')} short={t('plane.low')} value={low} invalid={rangeError} onCommit={(v) => commitRange(v, high)} />
          <NumberField label={t('plane.highLabel')} short={t('plane.high')} value={high} invalid={rangeError} onCommit={(v) => commitRange(low, v)} />
          <Button
            variant="ghost"
            className="btn-xs"
            icon={<RotateCcw size={14} aria-hidden="true" />}
            tooltip={t('plane.resetRange')}
            onClick={() => {
              setRangeError(false);
              if (channel) resetChannelRange(meta.ref, channel.index);
            }}
          >
            {t('common.reset')}
          </Button>
        </span>
      </div>
      {workspace.analysisHistogram.error && !hist ? (
        <p className="muted small">{t('plane.histogramFailed', { message: toErrorPayload(workspace.analysisHistogram.error).message })}</p>
      ) : null}
      {option && hist ? (
        <div className="hist-wrap">
          <EChart option={option} label={t('plane.histogramAria', { channel: name })} className="hist-chart" />
          <RangeHandles hist={hist} low={low} high={high} onChange={commitRange} />
        </div>
      ) : (
        <div className="hist-wrap placeholder" aria-busy={workspace.analysisHistogram.loading}>
          {workspace.analysisHistogram.loading ? <span className="muted small">{t('common.loading')}</span> : null}
        </div>
      )}
    </div>
  );
}

// ----------------------------------------------------------------------------- analysis

/** Model sent when the server has not described the engine yet; each engine maps 'nuclei' to its pinned nuclei model. */
const FALLBACK_MODEL: Record<EngineName, string> = { cellpose: 'nuclei', bioimageio: 'nuclei', baseline: 'otsu-watershed' };

type EngineOption = Pick<EngineDescriptor, 'name' | 'models' | 'available'>;

/** Engines in the server's order with their availability; the known names until the status arrives. */
function engineOptions(engines: EngineDescriptor[] | undefined): EngineOption[] {
  if (engines?.length) return engines;
  return ENGINE_NAMES.map((name) => ({ name, models: [], available: true }));
}

function isEngineName(value: string): value is EngineName {
  return (ENGINE_NAMES as readonly string[]).includes(value);
}

export function useRunSegmentation(workspace: Workspace) {
  const { t } = useTranslation();
  const analysis = useStudio((s) => s.analysis);
  const status = useStatus();
  const start = useStartSegmentation();
  // The bioimage.io model runs at the plane's native scale; the diameter applies to Cellpose and the baseline only.
  const usesDiameter = analysis.engine !== 'bioimageio';
  const diameterText = usesDiameter ? analysis.diameter.trim() : '';
  const diameter = diameterText === '' ? null : Number(diameterText.replace(',', '.'));
  const diameterInvalid = diameter !== null && !(Number.isFinite(diameter) && diameter >= 3 && diameter <= 300);
  const engine = status.data?.engines.find((e) => e.name === analysis.engine);

  let reason: string | null = null;
  if (!workspace.ref) reason = t('analysis.noImage');
  else if (!workspace.meta || !workspace.plane) reason = t('analysis.metadataPending');
  else if (engine && !engine.available) reason = t('analysis.engineUnavailable', { engine: t(`engines.${engine.name}`), reason: engine.reason ?? '' });
  else if (diameterInvalid) reason = t('analysis.diameterInvalid');
  else if (start.isPending) reason = t('common.loading');

  const run = async (): Promise<{ error: ErrorPayload | null; jobId: string | null }> => {
    if (reason || !workspace.ref || !workspace.plane) return { error: null, jobId: null };
    const p: PlaneState = workspace.plane;
    try {
      const job = await start.mutateAsync({
        ref: workspace.ref,
        plane: { t: p.t, c: p.c, z: p.z, level: p.level },
        params: {
          engine: analysis.engine,
          model: engine?.models[0] ?? FALLBACK_MODEL[analysis.engine],
          diameter_px: diameter,
        },
        idempotency_key: crypto.randomUUID(),
      });
      return { error: null, jobId: job.job_id };
    } catch (error) {
      return { error: toErrorPayload(error), jobId: null };
    }
  };
  return { reason, run, diameterInvalid, usesDiameter };
}

function AnalysisControls({ workspace }: { workspace: Workspace }) {
  const { t } = useTranslation();
  const analysis = useStudio((s) => s.analysis);
  const setAnalysis = useStudio((s) => s.setAnalysis);
  const { reason, run, diameterInvalid, usesDiameter } = useRunSegmentation(workspace);
  const status = useStatus();
  const options = engineOptions(status.data?.engines);
  const jobs = useJobs();
  const [error, setError] = useState<ErrorPayload | null>(null);
  const [submitted, setSubmitted] = useState<{ jobId: string; plane: string } | null>(null);
  const engineId = useId();
  const diameterId = useId();
  const diameterHelp = useId();

  const trigger = async () => {
    setError(null);
    setSubmitted(null);
    const result = await run();
    if (result.error) setError(result.error);
    else if (result.jobId && workspace.plane) {
      setSubmitted({ jobId: result.jobId, plane: `Z ${workspace.plane.z} · C ${workspace.plane.c} · L${workspace.plane.level}` });
    }
  };

  // The note follows the submitted job until it ends; the Jobs panel, activity log and the opened run report the outcome.
  const submittedState = submitted ? (jobs.data?.find((j) => j.job_id === submitted.jobId)?.state ?? 'queued') : null;
  const submittedNote =
    submitted && (submittedState === 'queued' || submittedState === 'running')
      ? t(submittedState === 'running' ? 'analysis.running' : 'analysis.queued', { job: shortJobId(submitted.jobId), plane: submitted.plane })
      : null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey) {
        if (useStudio.getState().tab !== 'images') return;
        e.preventDefault();
        void trigger();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  return (
    <div className="strip-col strip-analysis">
      <span className="field-label">{t('analysis.title')}</span>
      <div className="form-grid">
        <label htmlFor={engineId}>{t('analysis.engine')}</label>
        <select
          id={engineId}
          className="select"
          value={analysis.engine}
          onChange={(e) => {
            if (isEngineName(e.target.value)) setAnalysis({ engine: e.target.value });
          }}
        >
          {options.map((option) => {
            const label = t(`analysis.${option.name}`, { model: option.models[0] ?? '' }).trim();
            return (
              <option key={option.name} value={option.name}>
                {option.available ? label : t('analysis.engineOptionUnavailable', { engine: label })}
              </option>
            );
          })}
        </select>
        <label htmlFor={diameterId}>{t('analysis.diameter')}</label>
        <input
          id={diameterId}
          className="input num-input mono"
          inputMode="decimal"
          placeholder={t(usesDiameter ? 'analysis.diameterPlaceholder' : 'analysis.diameterNotUsed')}
          disabled={!usesDiameter}
          title={usesDiameter ? undefined : t('analysis.diameterNotUsedHint')}
          value={usesDiameter ? analysis.diameter : ''}
          aria-invalid={diameterInvalid || undefined}
          aria-describedby={diameterInvalid ? diameterHelp : undefined}
          onChange={(e) => setAnalysis({ diameter: e.target.value })}
        />
      </div>
      {diameterInvalid ? (
        <p id={diameterHelp} className="field-error">
          {t('analysis.diameterInvalid')}
        </p>
      ) : null}
      <Button
        variant="primary"
        className="run-btn"
        icon={<Play size={14} aria-hidden="true" />}
        aria-keyshortcuts="Control+Enter"
        tooltip={t('analysis.shortcut')}
        disabledReason={reason}
        onClick={() => void trigger()}
      >
        {t('analysis.run')}
        <kbd className="kbd-inline" aria-hidden="true">{t('analysis.shortcut')}</kbd>
      </Button>
      {reason && !diameterInvalid ? <p className="muted small">{reason}</p> : null}
      <p className="small c-green" role="status">
        {submittedNote}
      </p>
      {error ? (
        <ErrorNote error={error} compact>
          {error.code === 'BUSY' && error.retry_after_s ? <p className="small">{t('analysis.busy', { seconds: Math.ceil(error.retry_after_s) })}</p> : null}
        </ErrorNote>
      ) : null}
    </div>
  );
}

// ----------------------------------------------------------------------------- strip

export function PlaneStrip({ workspace }: { workspace: Workspace }) {
  const { t } = useTranslation();
  const setPlane = useStudio((s) => s.setPlane);
  const setChannelDisplay = useStudio((s) => s.setChannelDisplay);
  const levelGroup = useId();
  const { meta, plane, channels } = workspace;
  if (!meta || !plane) return null;
  const update = (patch: Partial<PlaneState>) => setPlane({ ...plane, ...patch });
  const analysisChannel = channels.find((c) => c.index === plane.c);
  const levels = [...meta.levels].sort((a, b) => a.level - b.level);

  return (
    <Panel title={t('plane.title')} className="plane-panel" bodyClassName="plane-body">
      <div className="strip-col strip-sliders">
        <PlaneSlider short={t('plane.t')} label={t('plane.tLabel')} value={plane.t} size={meta.size_t} onChange={(v) => update({ t: v })} />
        <PlaneSlider short={t('plane.c')} label={t('plane.cLabel')} value={plane.c} size={meta.size_c} onChange={(v) => update({ c: v })} />
        {meta.size_z > 1 ? <PlaneSlider short={t('plane.z')} label={t('plane.zLabel')} value={plane.z} size={meta.size_z} onChange={(v) => update({ z: v })} /> : null}
      </div>
      <fieldset className="strip-col strip-levels">
        <legend className="field-label" id={levelGroup}>
          {t('plane.levels')}
        </legend>
        <div className="level-list">
          {levels.map((l) => {
            const fits = levelFits(l);
            return (
              <label key={l.level} className={`level-option${fits ? '' : ' too-large'}`} title={fits ? undefined : t('plane.levelTooLarge')}>
                <input type="radio" name={`level-${meta.ref}`} checked={plane.level === l.level} onChange={() => update({ level: l.level })} />
                <span className="mono level-name">{t('plane.levelName', { level: l.level })}</span>
                <span className="mono level-size">{t('plane.levelSize', { x: l.size_x, y: l.size_y })}</span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <fieldset className="strip-col strip-channels">
        <legend className="field-label">{t('plane.channels')}</legend>
        <div className="channel-list">
          {channels.map((c) => (
            <label key={c.index} className={`channel-chip${c.visible ? ' on' : ''}${c.index === plane.c ? ' analysis' : ''}`}>
              <input
                type="checkbox"
                checked={c.visible}
                aria-label={t('plane.channelVisible', { name: c.name })}
                onChange={(e) => setChannelDisplay(meta.ref, c.index, { visible: e.target.checked }, { visible: c.visible, color: c.color, low: null, high: null })}
              />
              <span className="swatch" style={{ background: c.color }} aria-hidden="true" />
              <span className="channel-name">{c.name}</span>
              <span className="mono dim">C{c.index}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <HistogramBlock meta={meta} channel={analysisChannel} workspace={workspace} />
      <AnalysisControls workspace={workspace} />
    </Panel>
  );
}

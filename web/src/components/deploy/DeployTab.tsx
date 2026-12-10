/**
 * Deploy & CI tab (S12 lower half and the Overview's GPU / CPU telemetry,
 * task_0008): compute targets with the one this server runs on, the latest
 * GitHub Actions run of the CI workflow, live resource telemetry, the job
 * queue gauge, the run store with a dry-run-first prune, and the server's
 * structured JSON logs. Everything is read from the App over REST; nothing is
 * shown that the server did not measure or detect.
 */

import {
  CircleCheck,
  CircleMinus,
  CircleX,
  Clock,
  Container,
  Cpu,
  Database,
  ExternalLink,
  GitBranch,
  Gpu,
  HardDrive,
  LoaderCircle,
  MemoryStick,
  Monitor,
  Network,
  Package,
  Server,
  Ship,
  Trash2,
} from 'lucide-react';
import { type FormEvent, type ReactNode, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useCi, useDeploy, useLogs, usePruneRuns, useStoreUsage, useTelemetry } from '../../api/queries';
import type {
  CiStatus,
  ComputeTarget,
  ComputeTargetKind,
  DeployInfo,
  LogLevelName,
  PruneReport,
  QueueStats,
  StoreUsage,
  Telemetry,
  TelemetryWindow,
} from '../../api/types';
import { TELEMETRY_WINDOWS_S } from '../../api/types';
import { axisMax, ciStages, ciTone, GIB, latest, levelTone, logLine, MIB, scaleSeries, sparkArea, sparkPath, storeShares, sumSeries, type Tone } from '../../lib/deploy';
import { formatBytes, formatDateTimeUtc, formatDuration, formatNumber, shortRunId } from '../../lib/format';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';

// ----------------------------------------------------------------------------- sparkline

const SPARK_W = 100;
const SPARK_H = 30;

function Sparkline({ values, max, tone, label, tall = false }: { values: readonly (number | null)[]; max: number; tone: 'cyan' | 'violet' | 'magenta' | 'amber' | 'green'; label: string; tall?: boolean }) {
  const gradient = useId();
  const line = sparkPath(values, max, SPARK_W, SPARK_H);
  const area = sparkArea(values, max, SPARK_W, SPARK_H);
  return (
    <svg className={`spark spark-${tone}${tall ? ' spark-tall' : ''}`} viewBox={`0 0 ${SPARK_W} ${SPARK_H}`} preserveAspectRatio="none" role="img" aria-label={label}>
      <defs>
        <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="currentColor" stopOpacity="0.35" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0.02" />
        </linearGradient>
      </defs>
      <line x1="0" x2={SPARK_W} y1={SPARK_H / 2} y2={SPARK_H / 2} className="spark-grid" />
      {area ? <path d={area} fill={`url(#${gradient})`} stroke="none" /> : null}
      {line ? <path d={line} fill="none" stroke="currentColor" strokeWidth="1.4" vectorEffect="non-scaling-stroke" strokeLinejoin="round" /> : null}
    </svg>
  );
}

// ----------------------------------------------------------------------------- GPU / CPU telemetry (Overview concept)

function LiveTelemetryPanel({ data }: { data: Telemetry | undefined }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const s = data?.series;
  const gpu = data?.gpu ?? null;
  const gpuPct = s ? latest(s.gpu_percent) : null;
  const gpuMem = s ? latest(s.gpu_memory_used_bytes) : null;
  const cpuPct = s ? latest(s.cpu_percent) : null;
  const mem = s ? latest(s.memory_used_bytes) : null;
  return (
    <Panel title={t('deploy.liveTitle')} className="deploy-live">
      <div className="live-cards">
        <div className="live-card">
          <div className="live-head">
            <Gpu size={14} aria-hidden="true" className="c-cyan" />
            <span className="live-name">{gpu ? t('deploy.gpuNamed', { name: gpu.name }) : t('deploy.gpu')}</span>
            <span className="live-value mono">
              {gpu ? `${formatNumber(gpuPct, locale, 0)} % · ${formatBytes(gpuMem, locale)} / ${formatBytes(gpu.memory_total_bytes, locale)}` : t('deploy.noGpu')}
            </span>
          </div>
          {gpu && s ? (
            <Sparkline values={s.gpu_percent} max={100} tone="cyan" tall label={t('deploy.sparkLabel', { name: t('deploy.gpuUtil'), value: `${formatNumber(gpuPct, locale, 0)} %` })} />
          ) : (
            <p className="muted small live-empty">{data?.gpu_reason ?? t('common.loading')}</p>
          )}
        </div>
        <div className="live-card">
          <div className="live-head">
            <Cpu size={14} aria-hidden="true" className="c-violet" />
            <span className="live-name">{t('deploy.cpuThreads', { count: data?.cpu_count ?? 0 })}</span>
            <span className="live-value mono">
              {`${formatNumber(cpuPct, locale, 0)} % · ${formatBytes(mem, locale)} / ${formatBytes(data?.memory_total_bytes, locale)}`}
            </span>
          </div>
          {s ? <Sparkline values={s.cpu_percent} max={100} tone="violet" tall label={t('deploy.sparkLabel', { name: t('deploy.cpu'), value: `${formatNumber(cpuPct, locale, 0)} %` })} /> : null}
        </div>
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- compute targets

const TARGET_ICONS: Record<ComputeTargetKind, ReactNode> = {
  local: <Monitor size={15} aria-hidden="true" />,
  docker: <Container size={15} aria-hidden="true" />,
  kubernetes: <Ship size={15} aria-hidden="true" />,
  slurm: <Server size={15} aria-hidden="true" />,
};

function Meter({ value, max, label, tone = 'cyan' }: { value: number | null; max: number | null; label: string; tone?: 'cyan' | 'violet' }) {
  const fraction = value != null && max ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <span className="meter" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={max ?? 0} aria-valuenow={value ?? 0}>
      <span className={`meter-fill meter-${tone}`} style={{ width: `${(fraction * 100).toFixed(1)}%` }} />
    </span>
  );
}

function TargetCard({ target, telemetry }: { target: ComputeTarget; telemetry: Telemetry | undefined }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const titleId = useId();
  const gpu = telemetry?.gpu ?? null;
  const gpuMem = telemetry ? latest(telemetry.series.gpu_memory_used_bytes) : null;
  const gpuPct = telemetry ? latest(telemetry.series.gpu_percent) : null;
  const facts = Object.entries(target.facts);
  return (
    <section className={`target-card${target.active ? ' active' : ''}`} aria-labelledby={titleId}>
      <header className="target-head">
        {TARGET_ICONS[target.kind]}
        <h3 id={titleId} className="target-title">
          {t(`deploy.target.${target.kind}`)}
        </h3>
        {target.active ? <Chip tone="green">{t('deploy.active')}</Chip> : <span className="dim small">{t('deploy.notHere')}</span>}
      </header>
      <p className="muted small target-sub">{t(`deploy.targetSub.${target.kind}`)}</p>
      {facts.length > 0 ? (
        <table className="kv-table target-facts">
          <tbody>
            {facts.map(([key, value]) => (
              <tr key={key}>
                <th scope="row">{t(`deploy.fact.${key}`, { defaultValue: key })}</th>
                <td className="mono ellipsis" title={value}>
                  {value}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {target.kind === 'local' && target.active && gpu ? (
        <div className="target-meters">
          <div className="target-meter-row">
            <span className="muted small">{t('deploy.vram')}</span>
            <span className="mono small">
              {formatBytes(gpuMem, locale)} / {formatBytes(gpu.memory_total_bytes, locale)}
            </span>
          </div>
          <Meter value={gpuMem} max={gpu.memory_total_bytes} label={t('deploy.vram')} />
          <div className="target-meter-row">
            <span className="muted small">{t('deploy.utilization')}</span>
            <span className="mono small">{formatNumber(gpuPct, locale, 0)} %</span>
          </div>
          <Meter value={gpuPct} max={100} label={t('deploy.utilization')} />
        </div>
      ) : null}
      <ul className="target-artifacts" aria-label={t('deploy.artifactsOf', { target: t(`deploy.target.${target.kind}`) })}>
        {target.artifacts.map((a) => (
          <li key={a} className="mono small">
            <Package size={11} aria-hidden="true" /> {a}
          </li>
        ))}
      </ul>
      <div className="target-command">
        <code className="mono small" title={target.command}>
          {target.command}
        </code>
        <CopyButton text={target.command} label={t('deploy.copyCommand', { target: t(`deploy.target.${target.kind}`) })} />
      </div>
    </section>
  );
}

function TargetsPanel({ info, error, telemetry }: { info: DeployInfo | undefined; error: unknown; telemetry: Telemetry | undefined }) {
  const { t } = useTranslation();
  return (
    <Panel title={t('deploy.targetsTitle')} className="deploy-targets" actions={info?.torch ? <Chip tone="violet">torch {info.torch}</Chip> : null}>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {info ? (
        <div className="target-grid">
          {info.targets.map((target) => (
            <TargetCard key={target.kind} target={target} telemetry={telemetry} />
          ))}
        </div>
      ) : !error ? (
        <p className="muted">{t('common.loading')}</p>
      ) : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- CI pipeline

function ToneIcon({ tone }: { tone: Tone }) {
  if (tone === 'green') return <CircleCheck size={13} aria-hidden="true" className="c-green" />;
  if (tone === 'magenta') return <CircleX size={13} aria-hidden="true" className="c-magenta" />;
  if (tone === 'violet') return <LoaderCircle size={13} aria-hidden="true" className="c-violet spin" />;
  if (tone === 'amber') return <Clock size={13} aria-hidden="true" className="c-amber" />;
  return <CircleMinus size={13} aria-hidden="true" className="dim" />;
}

function CiPanel({ status, error }: { status: CiStatus | undefined; error: unknown }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const run = status?.run ?? null;
  const stages = useMemo(() => (run ? ciStages(run) : []), [run]);
  return (
    <Panel title={t('deploy.ciTitle')} className="deploy-ci">
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {status && !run ? (
        <div className="ci-empty">
          <GitBranch size={14} aria-hidden="true" className="dim" />
          <span>
            <strong>{t(`deploy.ciState.${status.state}`)}</strong>
            {status.repository ? <span className="mono"> · {status.repository}</span> : null}
            <span className="mono"> · .github/workflows/{status.workflow}</span>
          </span>
          {status.message ? <span className="muted small">{status.state === 'error' ? status.message : t(`deploy.ciMessage.${status.state}`)}</span> : null}
        </div>
      ) : null}
      {run ? (
        <div className="ci-run">
          <div className="ci-run-head">
            <ToneIcon tone={ciTone(run)} />
            <span>
              {t('deploy.ciRun', { workflow: run.workflow, number: run.number })}
              {run.branch ? <span className="mono"> · {run.branch}</span> : null}
              <span className="mono"> · {run.sha.slice(0, 7)}</span>
              <span className="muted small"> · {formatDateTimeUtc(run.created_at)} UTC</span>
            </span>
            <a className="link small" href={run.html_url} target="_blank" rel="noreferrer noopener">
              {t('deploy.ciOpen')} <ExternalLink size={11} aria-hidden="true" />
            </a>
          </div>
          <div className="ci-body">
            <ol className="ci-stages" aria-label={t('deploy.ciStages')}>
              {stages.map((stage) => (
                <li key={stage.name} className={`ci-stage tone-${stage.tone}`}>
                  <span className="ci-stage-name">
                    {stage.name} <ToneIcon tone={stage.tone} />
                  </span>
                  {stage.legs.length > 0 ? (
                    <span className="dim small" title={stage.legs.join('; ')}>
                      ({stage.legs.length > 2 ? t('deploy.ciLegs', { count: stage.legs.length }) : stage.legs.join(', ')})
                    </span>
                  ) : null}
                  <span className="mono small">{formatDuration(stage.duration_s, locale)}</span>
                  <span className="visually-hidden">{t(`deploy.tone.${stage.tone}`)}</span>
                </li>
              ))}
            </ol>
            <div className="ci-artifacts">
              <span className="muted small">{t('deploy.ciArtifacts')}</span>
              <ul>
                {run.artifacts.length === 0 ? <li className="dim small">{t('deploy.ciNoArtifacts')}</li> : null}
                {run.artifacts.map((a) => (
                  <li key={a.name}>
                    <Chip tone={a.expired ? 'default' : 'cyan'} icon={<Package size={11} aria-hidden="true" />} title={a.expired ? t('deploy.ciExpired') : formatBytes(a.size_bytes, locale)}>
                      {a.name}
                    </Chip>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      ) : null}
      {!status && !error ? <p className="muted">{t('common.loading')}</p> : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- resource telemetry

interface Row {
  key: string;
  icon: ReactNode;
  label: string;
  values: (number | null)[];
  max: number;
  value: string;
  tone: 'cyan' | 'violet' | 'magenta' | 'amber' | 'green';
}

function ResourcePanel({ data, windowS, onWindow }: { data: Telemetry | undefined; windowS: TelemetryWindow; onWindow: (w: TelemetryWindow) => void }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const selectId = useId();
  const rows: Row[] = [];
  if (data) {
    const s = data.series;
    const gpuMemGb = scaleSeries(s.gpu_memory_used_bytes, GIB);
    const memGb = scaleSeries(s.memory_used_bytes, GIB);
    const disk = scaleSeries(sumSeries(s.disk_read_bps, s.disk_write_bps), MIB);
    const net = scaleSeries(s.net_recv_bps, MIB);
    if (data.gpu) {
      const total = data.gpu.memory_total_bytes / GIB;
      rows.push({ key: 'gpumem', icon: <Gpu size={14} aria-hidden="true" />, label: t('deploy.gpuMem'), values: gpuMemGb, max: total, value: `${formatNumber(latest(gpuMemGb), locale, 1)} / ${formatNumber(total, locale, 1)}`, tone: 'cyan' });
      rows.push({ key: 'gpu', icon: <Gpu size={14} aria-hidden="true" />, label: t('deploy.gpuUtil'), values: s.gpu_percent, max: 100, value: `${formatNumber(latest(s.gpu_percent), locale, 0)} %`, tone: 'green' });
    }
    rows.push({ key: 'cpu', icon: <Cpu size={14} aria-hidden="true" />, label: t('deploy.cpuPct'), values: s.cpu_percent, max: 100, value: `${formatNumber(latest(s.cpu_percent), locale, 0)} %`, tone: 'violet' });
    const memTotal = data.memory_total_bytes / GIB;
    rows.push({ key: 'mem', icon: <MemoryStick size={14} aria-hidden="true" />, label: t('deploy.memory'), values: memGb, max: memTotal, value: `${formatNumber(latest(memGb), locale, 1)} / ${formatNumber(memTotal, locale, 1)}`, tone: 'magenta' });
    rows.push({ key: 'disk', icon: <HardDrive size={14} aria-hidden="true" />, label: t('deploy.diskIo'), values: disk, max: axisMax(disk, null, 1), value: formatNumber(latest(disk), locale, 1), tone: 'amber' });
    rows.push({ key: 'net', icon: <Network size={14} aria-hidden="true" />, label: t('deploy.netIn'), values: net, max: axisMax(net, null, 1), value: formatNumber(latest(net), locale, 1), tone: 'cyan' });
  }
  return (
    <Panel
      title={t('deploy.resourceTitle')}
      className="deploy-resources"
      actions={
        <>
          <label htmlFor={selectId} className="visually-hidden">
            {t('deploy.window')}
          </label>
          <select id={selectId} className="select select-small" value={windowS} onChange={(e) => onWindow(Number(e.target.value) as TelemetryWindow)}>
            {TELEMETRY_WINDOWS_S.map((w) => (
              <option key={w} value={w}>
                {t('deploy.lastMinutes', { count: w / 60 })}
              </option>
            ))}
          </select>
        </>
      }
    >
      {data && !data.gpu ? <p className="muted small res-note">{t('deploy.gpuAbsent', { reason: data.gpu_reason ?? '' })}</p> : null}
      <div className="res-rows">
        {rows.map((row) => (
          <div key={row.key} className={`res-row c-${row.tone}`}>
            <span className="res-label">
              {row.icon}
              <span>{row.label}</span>
            </span>
            <span className="res-axis mono" aria-hidden="true">
              <span>{formatNumber(row.max, locale, row.max < 10 ? 1 : 0)}</span>
              <span>0</span>
            </span>
            <Sparkline values={row.values} max={row.max} tone={row.tone} label={t('deploy.sparkLabel', { name: row.label, value: row.value })} />
            <span className="res-value mono">{row.value}</span>
          </div>
        ))}
      </div>
      {data ? <p className="dim small res-foot">{t('deploy.sampling', { seconds: data.interval_s, count: data.series.t.length })}</p> : <p className="muted">{t('common.loading')}</p>}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- queue

function QueuePanel({ queue }: { queue: QueueStats | undefined }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  if (!queue) {
    return (
      <Panel title={t('deploy.queueTitle')} className="deploy-queue">
        <p className="muted">{t('common.loading')}</p>
      </Panel>
    );
  }
  const slots = queue.capacity + queue.concurrency;
  const used = queue.running + queue.queued;
  return (
    <Panel title={t('deploy.queueTitle')} className="deploy-queue">
      <p className="queue-head">{t('deploy.queueCounts', { running: queue.running, queued: queue.queued })}</p>
      <Meter value={used} max={slots} label={t('deploy.queueFill', { used, slots })} />
      <table className="kv-table queue-table">
        <tbody>
          <tr>
            <th scope="row">{t('deploy.concurrency')}</th>
            <td className="mono">{t('deploy.concurrencyValue', { running: queue.concurrency, queued: queue.capacity })}</td>
          </tr>
          <tr>
            <th scope="row">{t('deploy.avgWait')}</th>
            <td className="mono">{formatDuration(queue.avg_wait_s, locale)}</td>
          </tr>
          <tr>
            <th scope="row">{t('deploy.avgRun')}</th>
            <td className="mono">{formatDuration(queue.avg_run_s, locale)}</td>
          </tr>
          <tr>
            <th scope="row">{t('deploy.estClear')}</th>
            <td className="mono">{formatDuration(queue.est_clear_s, locale)}</td>
          </tr>
        </tbody>
      </table>
      <p className="dim small">{t('deploy.recentJobs', { count: queue.recent_jobs })}</p>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- run store and prune

function PruneForm({ usage, onClose }: { usage: StoreUsage; onClose: () => void }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const prune = usePruneRuns();
  const daysId = useId();
  const forceId = useId();
  const [days, setDays] = useState('30');
  const [force, setForce] = useState(false);
  const [preview, setPreview] = useState<PruneReport | null>(null);
  const [done, setDone] = useState<{ report: PruneReport; requested: number } | null>(null);
  const parsed = Number(days.replace(',', '.'));
  const valid = days.trim() !== '' && Number.isFinite(parsed) && parsed >= 0 && parsed <= 36500;
  const stale = preview !== null && (preview.older_than_days !== parsed || preview.force !== force);

  const onPreview = (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setDone(null);
    prune.mutate({ older_than_days: parsed, dry_run: true, force }, { onSuccess: setPreview });
  };
  // Delete exactly the previewed runs: runs that qualify only after the preview are never deleted.
  const previewed = preview?.would_delete.map((c) => c.run_id) ?? [];
  const onDelete = () => {
    if (!preview || stale) return;
    const runIds = previewed;
    prune.mutate(
      { older_than_days: preview.older_than_days, dry_run: false, force: preview.force, run_ids: runIds },
      {
        onSuccess: (report) => {
          setDone({ report, requested: runIds.length });
          setPreview(null);
        },
      },
    );
  };
  const skipped = done ? Math.max(0, done.requested - done.report.deleted.length - done.report.errors.length) : 0;
  return (
    <form className="prune-form" onSubmit={onPreview} aria-label={t('deploy.pruneTitle')}>
      <div className="prune-fields">
        <label htmlFor={daysId}>{t('deploy.pruneOlder')}</label>
        <input id={daysId} className="input input-num" inputMode="decimal" value={days} onChange={(e) => setDays(e.target.value)} aria-invalid={!valid || undefined} />
        <span className="muted small">{t('deploy.days')}</span>
        <label className="check" htmlFor={forceId}>
          <input id={forceId} type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          {t('deploy.pruneForce')}
        </label>
      </div>
      <p className="dim small prune-scope">{t('deploy.pruneScope', { dir: usage.runs_dir })}</p>
      <div className="prune-actions">
        <Button type="submit" disabledReason={!valid ? t('deploy.pruneDaysInvalid') : prune.isPending ? t('common.loading') : null}>
          {t('deploy.prunePreview')}
        </Button>
        <Button
          variant="danger"
          icon={<Trash2 size={13} aria-hidden="true" />}
          onClick={onDelete}
          disabledReason={!preview ? t('deploy.pruneNeedPreview') : stale ? t('deploy.pruneStale') : previewed.length === 0 ? t('deploy.pruneNothing') : prune.isPending ? t('common.loading') : null}
        >
          {t('deploy.pruneDelete', { count: previewed.length })}
        </Button>
        <Button onClick={onClose}>{t('common.close')}</Button>
      </div>
      {prune.error ? <ErrorNote error={toErrorPayload(prune.error)} compact /> : null}
      <div aria-live="polite">
        {preview ? (
          <div className="prune-result">
            <p>
              {t('deploy.pruneWould', { count: preview.would_delete_count, size: formatBytes(preview.bytes_freed, locale), cutoff: formatDateTimeUtc(preview.cutoff) })}
              {preview.kept_parents.length > 0 ? ` ${t('deploy.pruneKept', { count: preview.kept_parents.length })}` : ''}
              {preview.kept_active.length > 0 ? ` ${t('deploy.pruneKeptActive', { count: preview.kept_active.length })}` : ''}
            </p>
            {preview.would_delete.length > 0 ? (
              <ul className="prune-list mono small" tabIndex={0} aria-label={t('deploy.pruneListLabel')}>
                {preview.would_delete.slice(0, 50).map((c) => (
                  <li key={c.run_id}>
                    {c.run_id} · {formatBytes(c.bytes, locale)}
                  </li>
                ))}
                {preview.would_delete.length > 50 ? <li className="dim">{t('deploy.pruneMore', { count: preview.would_delete_count - 50 })}</li> : null}
              </ul>
            ) : null}
            {preview.kept_parents.length > 0 ? (
              <ul className="prune-list mono small" tabIndex={0} aria-label={t('deploy.pruneKeptLabel')}>
                {preview.kept_parents.slice(0, 20).map((c) => (
                  <li key={c.run_id}>{t('deploy.pruneParentOf', { run: shortRunId(c.run_id), children: c.children.map(shortRunId).join(', ') })}</li>
                ))}
              </ul>
            ) : null}
            {preview.kept_active.length > 0 ? (
              <ul className="prune-list mono small" tabIndex={0} aria-label={t('deploy.pruneActiveLabel')}>
                {preview.kept_active.slice(0, 20).map((c) => (
                  <li key={c.run_id}>{t('deploy.pruneActiveOf', { run: shortRunId(c.run_id) })}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}
        {done ? (
          <p className="prune-result">
            {t('deploy.pruneDone', { count: done.report.deleted.length, size: formatBytes(done.report.bytes_freed, locale) })}
            {done.report.errors.length > 0 ? ` ${t('deploy.pruneErrors', { count: done.report.errors.length })}` : ''}
            {skipped > 0 ? ` ${t('deploy.pruneSkipped', { count: skipped })}` : ''}
          </p>
        ) : null}
      </div>
    </form>
  );
}

function RunStorePanel({ usage, error }: { usage: StoreUsage | undefined; error: unknown }) {
  const { t, i18n } = useTranslation();
  const locale = i18n.language;
  const [open, setOpen] = useState(false);
  const formId = useId();
  const shares = usage ? storeShares(usage) : null;
  return (
    <Panel title={t('deploy.storeTitle')} className="deploy-store">
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {usage && shares ? (
        <>
          <p className="store-total">
            <Database size={18} aria-hidden="true" className="c-cyan" />
            <span className="store-size">{formatBytes(usage.total_bytes, locale)}</span>
            <span className="muted small">{t('deploy.storeRuns', { count: usage.run_count })}</span>
          </p>
          <p className="muted small">
            {t('deploy.storeDisk', { used: formatBytes(usage.disk_total_bytes - usage.disk_free_bytes, locale), total: formatBytes(usage.disk_total_bytes, locale) })}
          </p>
          <span className="store-bar" role="img" aria-label={t('deploy.storeBar', { pct: formatNumber(shares.used, locale, 1) })}>
            <span className="store-bar-disk" style={{ width: `${shares.used.toFixed(2)}%` }} />
            <span className="store-bar-runs" style={{ width: `${Math.max(shares.runs + shares.logs + shares.other, usage.total_bytes > 0 ? 0.6 : 0).toFixed(2)}%` }} />
          </span>
          <ul className="store-legend">
            <li>
              <span className="dot dot-green" aria-hidden="true" /> {t('deploy.storeKind.runs')} <span className="mono">{formatBytes(usage.runs_bytes, locale)}</span>
            </li>
            <li>
              <span className="dot dot-cyan" aria-hidden="true" /> {t('deploy.storeKind.other')} <span className="mono">{formatBytes(usage.other_bytes, locale)}</span>
            </li>
            <li>
              <span className="dot dot-violet" aria-hidden="true" /> {t('deploy.storeKind.logs')} <span className="mono">{formatBytes(usage.logs_bytes, locale)}</span>
            </li>
          </ul>
          <p className="dim small mono ellipsis" title={usage.runs_dir}>
            {usage.runs_dir}
          </p>
          <Button icon={<Trash2 size={13} aria-hidden="true" />} onClick={() => setOpen((v) => !v)} aria-expanded={open} aria-controls={formId} className="store-prune-btn">
            {t('deploy.prune')}
          </Button>
          <div id={formId} hidden={!open}>
            {open ? <PruneForm usage={usage} onClose={() => setOpen(false)} /> : null}
          </div>
        </>
      ) : !error ? (
        <p className="muted">{t('common.loading')}</p>
      ) : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- logs

const LOG_LEVELS: LogLevelName[] = ['DEBUG', 'INFO', 'WARNING', 'ERROR'];

function LogsPanel() {
  const { t } = useTranslation();
  const [level, setLevel] = useState<LogLevelName>('INFO');
  const logs = useLogs(level);
  const selectId = useId();
  const body = useRef<HTMLOListElement>(null);
  const items = logs.data?.items ?? [];
  const newest = items.length ? items[items.length - 1]!.seq : 0;
  const pinned = useRef(true);

  useEffect(() => {
    const el = body.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  }, [newest]);

  return (
    <Panel
      title={t('deploy.logsTitle')}
      className="deploy-logs"
      actions={
        <>
          <label htmlFor={selectId} className="visually-hidden">
            {t('deploy.logLevel')}
          </label>
          <select id={selectId} className="select select-small" value={level} onChange={(e) => setLevel(e.target.value as LogLevelName)}>
            {LOG_LEVELS.map((l) => (
              <option key={l} value={l}>
                {l}+
              </option>
            ))}
          </select>
        </>
      }
    >
      {logs.error ? <ErrorNote error={toErrorPayload(logs.error)} compact /> : null}
      <ol
        ref={body}
        className="log-list"
        tabIndex={0}
        aria-label={t('deploy.logsLabel', { count: items.length })}
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
        }}
      >
        {items.length === 0 && logs.data ? <li className="dim small">{t('deploy.logsEmpty')}</li> : null}
        {items.map((r) => (
          <li key={r.seq} className="log-line">
            <span className={`log-level tone-${levelTone(r.level)}`}>{r.level === 'WARNING' ? 'WARN' : r.level}</span>
            <code className="mono">{logLine(r)}</code>
          </li>
        ))}
      </ol>
      {logs.data && logs.data.dropped > 0 ? <p className="dim small">{t('deploy.logsDropped', { count: logs.data.dropped, capacity: logs.data.capacity })}</p> : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function DeployTab() {
  const { t } = useTranslation();
  const [windowS, setWindowS] = useState<TelemetryWindow>(900);
  const telemetry = useTelemetry(windowS);
  const deploy = useDeploy();
  const ci = useCi();
  const store = useStoreUsage();
  return (
    <div className="deploy-grid">
      <h2 className="deploy-section-title">{t('deploy.sectionTitle')}</h2>
      {telemetry.error ? <ErrorNote error={toErrorPayload(telemetry.error)} compact /> : null}
      <div className="deploy-row deploy-row-top">
        <TargetsPanel info={deploy.data} error={deploy.error} telemetry={telemetry.data} />
        <LiveTelemetryPanel data={telemetry.data} />
      </div>
      <CiPanel status={ci.data} error={ci.error} />
      <div className="deploy-row deploy-row-bottom">
        <ResourcePanel data={telemetry.data} windowS={windowS} onWindow={setWindowS} />
        <QueuePanel queue={telemetry.data?.queue} />
        <RunStorePanel usage={store.data} error={store.error} />
        <LogsPanel />
      </div>
    </div>
  );
}

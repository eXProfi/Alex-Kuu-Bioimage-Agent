/**
 * Tile progress, Stage timings and Log of the Segmentation workbench
 * (task_0011). While a job of the open image is queued or running they follow
 * its live events (`JobInfo.tiles`, `JobInfo.timings`, job log lines); otherwise
 * they show the open run's manifest (`engine.effective_params.tiles`,
 * `timings`) and its `run.log.jsonl`. A finished job's timings equal the
 * manifest's.
 */

import { useTranslation } from 'react-i18next';
import { useJobs, useRunLog } from '../../api/queries';
import { STAGES, type JobInfo, type RunManifest, type Stage, type StageTiming, type TileProgress } from '../../api/types';
import { formatNumber, shortJobId } from '../../lib/format';
import type { JobLogLine } from '../../lib/jobLog';
import { useSession } from '../../state/session';
import { Panel } from '../ui';

/** Largest grid drawn cell by cell; bigger grids show the bar and counts only. */
const MAX_TILE_CELLS = 400;
const EMPTY_LINES: JobLogLine[] = [];

/** The job the monitor follows: a queued or running job of the image, else the job that produced the open run. */
export function useMonitoredJob(ref: string | null, runId: string | null): JobInfo | null {
  const jobs = useJobs();
  const list = (jobs.data ?? []).filter((j) => j.ref === ref);
  return list.find((j) => j.state === 'running') ?? list.find((j) => j.state === 'queued') ?? list.find((j) => j.run_id === runId) ?? null;
}

/** The job while it is queued or running, else null. */
function liveJob(job: JobInfo | null): JobInfo | null {
  return job && (job.state === 'running' || job.state === 'queued') ? job : null;
}

function manifestTiles(run: RunManifest | null): TileProgress | null {
  const tiles = run?.engine?.effective_params?.tiles as { rows?: unknown; cols?: unknown; total?: unknown } | undefined;
  if (!tiles || typeof tiles.total !== 'number' || typeof tiles.rows !== 'number' || typeof tiles.cols !== 'number') return null;
  return { done: tiles.total, total: tiles.total, rows: tiles.rows, cols: tiles.cols };
}

export function TilePanel({ job, run }: { job: JobInfo | null; run: RunManifest | null }) {
  const { t, i18n } = useTranslation();
  const following = liveJob(job);
  const tiles = following ? (following.tiles ?? null) : (manifestTiles(run) ?? (job && job.run_id === run?.run_id ? (job.tiles ?? null) : null));
  const running = following?.state === 'running' && following.stage === 'segment';
  const inProgress = tiles && running && tiles.done < tiles.total ? 1 : 0;
  const queued = tiles ? tiles.total - tiles.done - inProgress : 0;
  const percent = tiles && tiles.total ? Math.round((100 * tiles.done) / tiles.total) : 0;

  let body: React.ReactNode;
  if (!tiles) {
    body = (
      <p className="muted small pad">
        {following
          ? following.engine === 'cellpose'
            ? t('seg.tiles.waiting', { stage: following.stage ? t(`stages.${following.stage}`) : t('jobState.queued') })
            : t('seg.tiles.single')
          : run
            ? t('seg.tiles.single')
            : t('seg.tiles.none')}
      </p>
    );
  } else {
    const cells = tiles.total <= MAX_TILE_CELLS ? Array.from({ length: tiles.total }, (_, i) => (i < tiles.done ? 'done' : i < tiles.done + inProgress ? 'active' : 'queued')) : null;
    body = (
      <div className="seg-tiles">
        {cells ? (
          <div className="seg-tile-grid" style={{ gridTemplateColumns: `repeat(${tiles.cols}, 14px)` }} role="img" aria-label={t('seg.tiles.gridLabel', { done: tiles.done, total: tiles.total, rows: tiles.rows, cols: tiles.cols })}>
            {cells.map((state, i) => (
              <span key={i} className={`seg-tile ${state}`} />
            ))}
          </div>
        ) : (
          <div className="seg-bar" aria-hidden="true">
            <span style={{ width: `${percent}%` }} />
          </div>
        )}
        <div className="seg-tile-stats">
          <strong className="seg-big">{formatNumber(percent, i18n.language, 0)}%</strong>
          <span className="mono" data-testid="tile-count">
            {t('seg.tiles.count', { done: tiles.done, total: tiles.total })}
          </span>
          <span className="small">
            <span className="seg-tile done" aria-hidden="true" /> {t('seg.tiles.done', { count: tiles.done })}
          </span>
          <span className="small">
            <span className="seg-tile active" aria-hidden="true" /> {t('seg.tiles.active', { count: inProgress })}
          </span>
          <span className="small">
            <span className="seg-tile queued" aria-hidden="true" /> {t('seg.tiles.queued', { count: queued })}
          </span>
          <span className="muted small">{t('seg.tiles.grid', { rows: tiles.rows, cols: tiles.cols })}</span>
        </div>
      </div>
    );
  }
  return (
    <Panel title={t('seg.tiles.title')} className="seg-tiles-panel">
      {body}
    </Panel>
  );
}

export function TimingsPanel({ job, run }: { job: JobInfo | null; run: RunManifest | null }) {
  const { t, i18n } = useTranslation();
  const following = liveJob(job);
  const timings: StageTiming[] = following ? following.timings : run?.status === 'succeeded' ? run.timings : (job?.timings ?? []);
  const source = following ? t('seg.timings.live', { job: shortJobId(following.job_id) }) : run ? t('seg.timings.manifest') : '';
  const total = timings.reduce((sum, x) => sum + x.seconds, 0);
  const byStage = new Map<Stage, number>(timings.map((x) => [x.stage, x.seconds]));
  const current = following?.state === 'running' ? (following.stage ?? null) : null;
  const fmt = (s: number) => formatNumber(s, i18n.language, s < 0.1 ? 3 : 2);
  return (
    <Panel title={t('seg.timings.title')} className="seg-timings-panel" actions={source ? <span className="muted small">{source}</span> : null}>
      {timings.length === 0 && !current ? (
        <p className="muted small pad">{t('seg.timings.none')}</p>
      ) : (
        <div className="seg-timings">
          <div className="seg-stack" role="img" aria-label={t('seg.timings.barLabel', { total: fmt(total) })}>
            {/* Shares in per-mille: flex-grow values that sum below 1 would leave part of the bar empty. */}
            {STAGES.filter((s) => byStage.has(s)).map((s) => (
              <span key={s} className={`stage-${s}`} style={{ flexGrow: total > 0 ? Math.max((1000 * byStage.get(s)!) / total, 1) : 1 }} />
            ))}
          </div>
          <div className="seg-timing-body">
            <table className="seg-timing-table" data-testid="stage-timings">
              <tbody>
                {STAGES.map((s) => {
                  const seconds = byStage.get(s);
                  const state = seconds !== undefined ? 'done' : s === current ? 'running' : 'pending';
                  return (
                    <tr key={s} className={state} data-stage={s}>
                      <th scope="row">
                        <span className={`seg-swatch stage-${s}`} aria-hidden="true" /> {t(`stages.${s}`)}
                      </th>
                      <td className="mono num" data-seconds={seconds ?? ''}>
                        {seconds !== undefined ? `${fmt(seconds)} ${t('seg.timings.s')}` : state === 'running' ? t('seg.timings.running') : '—'}
                      </td>
                      <td className="mono num muted">{seconds !== undefined && total > 0 ? `${formatNumber((100 * seconds) / total, i18n.language, 1)}%` : ''}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="seg-total">
              <span className="muted small">{t('seg.timings.total')}</span>
              <strong className="seg-big mono" data-testid="timings-total">
                {fmt(total)} {t('seg.timings.s')}
              </strong>
            </div>
          </div>
        </div>
      )}
    </Panel>
  );
}

interface RunLogRecord {
  ts: string;
  level: string;
  stage: string | null;
  message: string;
}

function parseRunLog(text: string | undefined): RunLogRecord[] {
  if (!text) return [];
  const records: RunLogRecord[] = [];
  for (const line of text.split('\n')) {
    if (!line.trim()) continue;
    try {
      const v = JSON.parse(line) as Partial<RunLogRecord>;
      if (typeof v.message === 'string') records.push({ ts: String(v.ts ?? ''), level: String(v.level ?? 'INFO'), stage: v.stage ?? null, message: v.message });
    } catch {
      // A partial last line of a run still being written is skipped.
    }
  }
  return records;
}

export function LogPanel({ job, run }: { job: JobInfo | null; run: RunManifest | null }) {
  const { t } = useTranslation();
  const runId = run?.status === 'succeeded' || run?.status === 'failed' ? run.run_id : null;
  const log = useRunLog(runId);
  const following = liveJob(job);
  const jobLines = useSession((s) => (job ? (s.jobLog[job.job_id] ?? EMPTY_LINES) : EMPTY_LINES));
  const records = parseRunLog(log.data);
  const time = (iso: string) => (iso.length >= 19 ? iso.slice(11, 19) : iso);
  return (
    <Panel title={t('seg.log.title')} className="seg-log-panel">
      <div role="log" aria-label={t('seg.log.title')} className="seg-log-scroll">
        <ol className="seg-log">
          {records.map((r, i) => (
            <li key={`r${i}`} className={`lvl-${r.level.toLowerCase()}`}>
              <span className="seg-dot on" aria-hidden="true" />
              <span className="mono muted">{time(r.ts)}</span>
              <span className="mono">{r.stage ? `[${r.stage}] ` : ''}{r.message}</span>
            </li>
          ))}
          {job && (following || job.run_id !== runId)
            ? jobLines.map((line, i) => (
                <li key={`j${i}`} className="live">
                  <span className="seg-dot live" aria-hidden="true" />
                  <span className="mono muted">{time(line.ts)}</span>
                  <span className="mono">
                    {line.stage ? `[${line.stage}] ` : ''}
                    {t(`seg.log.${line.kind}`, { ...line.params, job: shortJobId(job.job_id) })}
                  </span>
                </li>
              ))
            : null}
          {records.length === 0 && !(following && jobLines.length) ? <li className="muted small">{runId && log.isLoading ? t('common.loading') : t('seg.log.empty')}</li> : null}
        </ol>
      </div>
    </Panel>
  );
}

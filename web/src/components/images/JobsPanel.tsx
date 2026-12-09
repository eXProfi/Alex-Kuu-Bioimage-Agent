/**
 * S7 simple job progress strip: job rows with stage, progress, state, client
 * and runtime; Cancel for queued and running jobs (control C10); Retry for
 * failed or cancelled jobs with the BiaError code and recovery. A finished
 * job opens its run.
 */

import { Ban, CircleCheck, CircleX, Clock, LoaderCircle, RotateCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload } from '../../api/client';
import { useCancelJob, useJobs, useStartSegmentation } from '../../api/queries';
import type { ErrorPayload, JobInfo, SegmentRequest } from '../../api/types';
import { formatDuration, secondsBetween, shortJobId, shortRunId } from '../../lib/format';
import { useNavigation } from '../../state/actions';
import { type JobFilter, useStudio } from '../../state/studio';
import { Button, ErrorNote, Panel, useErrorText } from '../ui';

const VISIBLE_JOBS = 50;

function StateIcon({ state }: { state: JobInfo['state'] }) {
  switch (state) {
    case 'succeeded':
      return <CircleCheck size={14} className="c-green" aria-hidden="true" />;
    case 'failed':
      return <CircleX size={14} className="c-magenta" aria-hidden="true" />;
    case 'cancelled':
      return <Ban size={14} className="dim" aria-hidden="true" />;
    case 'running':
      return <LoaderCircle size={14} className="c-cyan spin" aria-hidden="true" />;
    default:
      return <Clock size={14} className="c-amber" aria-hidden="true" />;
  }
}

/** Rebuilds the request of a job for Retry; parameters come from the committed run when it exists. */
async function retryRequest(job: JobInfo): Promise<SegmentRequest> {
  const plane = { t: job.plane.t, c: job.plane.c, z: job.plane.z ?? null, level: job.plane.level };
  try {
    const run = await api.run(job.run_id);
    return { ref: job.ref, plane, params: run.params, parent_run: job.parent_run ?? null, idempotency_key: crypto.randomUUID() };
  } catch {
    return {
      ref: job.ref,
      plane,
      params: { engine: job.engine, model: job.engine === 'cellpose' ? 'nuclei' : 'otsu-watershed' },
      parent_run: job.parent_run ?? null,
      idempotency_key: crypto.randomUUID(),
    };
  }
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  return now;
}

function JobRow({ job, now, onError }: { job: JobInfo; now: number; onError: (e: ErrorPayload | null) => void }) {
  const { t, i18n } = useTranslation();
  const cancel = useCancelJob();
  const start = useStartSegmentation();
  const nav = useNavigation();
  const errorText = useErrorText();
  const active = job.state === 'queued' || job.state === 'running';
  const pct = Math.round((job.state === 'succeeded' ? 1 : job.progress) * 100);
  // Runtime counts from the start of work; a queued job has none yet.
  const runtime = job.started_at ? secondsBetween(job.started_at, job.finished_at, now) : null;
  const restart = job.state === 'cancelled' && job.error?.message?.toLowerCase().includes('restart');
  const stateText = restart ? t('jobs.serverRestart') : t(`jobState.${job.state}`);
  const jobShort = shortJobId(job.job_id);

  const doCancel = () => {
    onError(null);
    cancel.mutate(job.job_id, { onError: (e) => onError(toErrorPayload(e)) });
  };
  const doRetry = async () => {
    onError(null);
    try {
      await start.mutateAsync(await retryRequest(job));
    } catch (e) {
      onError(toErrorPayload(e));
    }
  };

  return (
    <li className={`job-row state-${job.state}`}>
      <span className="job-cell job-state">
        <StateIcon state={job.state} />
        <span className="mono">{jobShort}</span>
      </span>
      <span className="job-cell job-image mono" title={job.ref}>
        {job.ref}
      </span>
      <span className="job-cell job-stage mono">
        {job.state === 'queued' && job.queue_position != null ? t('jobs.queuePosition', { position: job.queue_position }) : job.stage ? t(`stages.${job.stage}`) : '—'}
      </span>
      <span className="job-cell job-progress">
        <span
          className="progress"
          role="progressbar"
          aria-label={t('jobs.progress')}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          aria-valuetext={`${job.stage ? t(`stages.${job.stage}`) : stateText} ${t('jobs.progressValue', { value: pct })}`}
        >
          <span className={`progress-fill fill-${job.state}`} style={{ width: `${pct}%` }} />
        </span>
        <span className="mono pct">{t('jobs.progressValue', { value: pct })}</span>
      </span>
      <span className="job-cell job-statetext">{stateText}</span>
      <span className="job-cell job-client mono" title={job.client ?? ''}>
        {job.client ?? '—'}
      </span>
      <span className="job-cell job-runtime mono">{formatDuration(runtime, i18n.language)}</span>
      <span className="job-cell job-actions">
        {active ? (
          job.cancel_requested ? (
            <span className="muted small">{t('jobs.cancelling')}</span>
          ) : (
            <Button className="btn-xs" variant="ghost" aria-label={t('jobs.cancelJob', { job: jobShort })} onClick={doCancel} disabledReason={cancel.isPending ? t('common.loading') : null}>
              {t('jobs.cancel')}
            </Button>
          )
        ) : null}
        {job.state === 'failed' || job.state === 'cancelled' ? (
          <Button
            className="btn-xs"
            variant="ghost"
            icon={<RotateCw size={14} aria-hidden="true" />}
            aria-label={t('jobs.retryJob', { job: jobShort })}
            onClick={() => void doRetry()}
            disabledReason={start.isPending ? t('common.loading') : null}
          >
            {t('jobs.retry')}
          </Button>
        ) : null}
        {job.state === 'succeeded' ? (
          <button type="button" className="link-btn mono" onClick={() => void nav.openRun(job.run_id)} aria-label={t('jobs.openRun', { run: job.run_id })}>
            {shortRunId(job.run_id)}
          </button>
        ) : null}
      </span>
      {job.state === 'failed' && job.error ? (
        <span className="job-error">
          <code className="error-code">{job.error.code}</code> {job.error.message} — {errorText(job.error).recovery}
        </span>
      ) : null}
    </li>
  );
}

const FILTERS: JobFilter[] = ['all', 'active', 'failed', 'finished'];

function matches(job: JobInfo, filter: JobFilter): boolean {
  switch (filter) {
    case 'active':
      return job.state === 'queued' || job.state === 'running';
    case 'failed':
      return job.state === 'failed';
    case 'finished':
      return job.state === 'succeeded';
    default:
      return true;
  }
}

export function JobsPanel() {
  const { t } = useTranslation();
  const jobs = useJobs();
  const filter = useStudio((s) => s.jobFilter);
  const setFilter = useStudio((s) => s.setJobFilter);
  const [error, setError] = useState<ErrorPayload | null>(null);
  const list = jobs.data ?? [];
  const anyActive = list.some((j) => j.state === 'running' || j.state === 'queued');
  const now = useNow(anyActive);
  const shown = list.filter((j) => matches(j, filter)).slice(0, VISIBLE_JOBS);

  const actions = (
    <div className="segmented" role="radiogroup" aria-label={t('jobs.filter')}>
      {FILTERS.map((f) => (
        <button key={f} type="button" role="radio" aria-checked={filter === f} className={`seg${filter === f ? ' on' : ''}`} onClick={() => setFilter(f)}>
          {t(`jobs.${f}`, { count: list.filter((j) => matches(j, f)).length })}
        </button>
      ))}
    </div>
  );

  return (
    <Panel title={t('jobs.title')} actions={actions} className="jobs-panel" scrollable>
      {jobs.error && !jobs.data ? <ErrorNote error={toErrorPayload(jobs.error)} compact /> : null}
      {error ? <ErrorNote error={error} compact /> : null}
      <div className="job-head" aria-hidden="true">
        <span>{t('jobs.job')}</span>
        <span>{t('jobs.image')}</span>
        <span>{t('jobs.stage')}</span>
        <span>{t('jobs.progress')}</span>
        <span>{t('jobs.state')}</span>
        <span>{t('jobs.client')}</span>
        <span>{t('jobs.runtime')}</span>
        <span>{t('jobs.actions')}</span>
      </div>
      {shown.length === 0 ? (
        <p className="muted pad">{t('jobs.empty')}</p>
      ) : (
        <ul className="job-list" aria-label={t('jobs.title')}>
          {shown.map((job) => (
            <JobRow key={job.job_id} job={job} now={now} onError={setError} />
          ))}
        </ul>
      )}
    </Panel>
  );
}

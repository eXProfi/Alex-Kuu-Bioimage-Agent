/**
 * S4 inspector: the selected object (crop, properties with units, QC flags)
 * and the run summary (method, parameters, status, duration, QC findings);
 * with nothing selected it shows the run summary only.
 */

import { Crosshair, X } from 'lucide-react';
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload, urls } from '../../api/client';
import { useJobs, useObjectDetails, useQc, useRunsForRef } from '../../api/queries';
import type { ChannelRender, ImageMetadata, JobInfo, ObjectDetail, RunManifest } from '../../api/types';
import { engineDescription, formatDateTimeUtc, formatDuration, formatMeasure, shortRunId } from '../../lib/format';
import { planeForRun, type PlaneState } from '../../lib/plane';
import { computeScaleBar, scaleUnitKey } from '../../lib/scaleBar';
import { scaleToFit, tileRect, tilesCoveringRect } from '../../lib/tileGeometry';
import { contourBounds, useNavigation } from '../../state/actions';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import type { Workspace } from '../../state/workspace';
import { Chip, CopyButton, ErrorNote, IconButton } from '../ui';

const CROP_WIDTH = 284;
const CROP_HEIGHT = 128;

/** Crop of the object's own plane (the run's plane), so its outline matches the pixels under it. */
function ObjectCrop({ meta, detail, channels, plane, umPerPixel }: { meta: ImageMetadata; detail: ObjectDetail; channels: ChannelRender[]; plane: PlaneState; umPerPixel: number | null }) {
  const { t, i18n } = useTranslation();
  const tIndex = plane.t;
  const z = plane.z;
  const b = contourBounds(detail);
  if (!b || channels.length === 0) return null;
  const size = Math.max(b.x1 - b.x0, b.y1 - b.y0, 8);
  const pad = size * 0.6;
  const cx = (b.x0 + b.x1) / 2;
  const cy = (b.y0 + b.y1) / 2;
  const viewH = size + 2 * pad;
  const viewW = viewH * (CROP_WIDTH / CROP_HEIGHT);
  const view = { x0: cx - viewW / 2, y0: cy - viewH / 2, x1: cx + viewW / 2, y1: cy + viewH / 2 };
  const scale = scaleToFit(viewH, CROP_HEIGHT);
  const tiles = tilesCoveringRect(meta.size_x, meta.size_y, scale, view).slice(0, 16);
  const pxPerImagePx = CROP_HEIGHT / viewH;
  const bar = computeScaleBar(umPerPixel, pxPerImagePx, 60);
  return (
    <figure className="object-crop">
      <svg viewBox={`${view.x0} ${view.y0} ${viewW} ${viewH}`} width={CROP_WIDTH} height={CROP_HEIGHT} role="img" aria-label={t('inspector.crop', { label: detail.label })}>
        <rect x={view.x0} y={view.y0} width={viewW} height={viewH} fill="#000" />
        {tiles.map(({ tx, ty }) => {
          const r = tileRect(meta.size_x, meta.size_y, scale, tx, ty);
          // Inner edges overlap the next tile by half a tile pixel so anti-aliased borders leave no seam.
          const seam = scale / 2;
          return (
            <image
              key={`${tx}-${ty}`}
              href={urls.imageTile(meta.ref, { t: tIndex, z, scale, x: tx, y: ty, channels })}
              x={r.x0}
              y={r.y0}
              width={r.x1 - r.x0 + (r.x1 < meta.size_x ? seam : 0)}
              height={r.y1 - r.y0 + (r.y1 < meta.size_y ? seam : 0)}
              preserveAspectRatio="none"
            />
          );
        })}
        <polygon points={detail.contour.map((p) => `${p.x},${p.y}`).join(' ')} className="crop-outline" vectorEffect="non-scaling-stroke" />
      </svg>
      {bar ? (
        <figcaption className="crop-bar">
          <span className="scale-bar-line" style={{ width: `${bar.lengthPx}px` }} />
          <span>
            {new Intl.NumberFormat(i18n.language).format(bar.value)} {t(`units.${scaleUnitKey(bar.unit)}`)}
          </span>
        </figcaption>
      ) : null}
    </figure>
  );
}

function ObjectProperties({ detail, unitsAvailable }: { detail: ObjectDetail; unitsAvailable: boolean }) {
  const { t, i18n } = useTranslation();
  const v = detail.values;
  const lang = i18n.language;
  const um = unitsAvailable;
  const num = (key: string) => formatMeasure(v[key] ?? null, lang);
  const rows: Array<[string, string]> = [
    [t('inspector.label'), `#${detail.label}`],
    [t('inspector.area'), um ? `${num('area_um2')} ${t('units.um2')}` : `${num('area_px')} ${t('units.px2')}`],
    [t('inspector.perimeter'), um ? `${num('perimeter_um')} ${t('units.um')}` : `${num('perimeter_px')} ${t('units.px')}`],
    [
      t('inspector.equivalentDiameter'),
      um ? `${num('equivalent_diameter_um')} ${t('units.um')}` : `${num('equivalent_diameter_px')} ${t('units.px')}`,
    ],
    [t('inspector.eccentricity'), num('eccentricity')],
    [t('inspector.solidity'), num('solidity')],
    [t('inspector.circularity'), num('circularity')],
    [t('inspector.meanIntensity'), `${num('mean_intensity')} ${t('units.au')}`],
    [t('inspector.centroid'), `(${num('centroid_x_px')}, ${num('centroid_y_px')}) ${t('units.px')}`],
    [t('inspector.touchesBorder'), v.touches_border === 1 ? t('common.yes') : v.touches_border === 0 ? t('common.no') : t('common.none')],
  ];
  return (
    <dl className="props">
      {rows.map(([k, val]) => (
        <div key={k} className="prop-row">
          <dt>{k}</dt>
          <dd className="mono">{val}</dd>
        </div>
      ))}
    </dl>
  );
}

function RunSummary({ run, workspace, latestFailed }: { run: RunManifest; workspace: Workspace; latestFailed: JobInfo | null }) {
  const { t, i18n } = useTranslation();
  const nav = useNavigation();
  const qc = useQc(run.status === 'succeeded' ? run.run_id : null);
  const engineName = run.engine ? engineDescription(t(`engines.${run.engine.name}`), run.engine.name, run.engine.version) : t(`engines.${run.params.engine}`);
  // A pinned published model shows its RDF ID, version, weights format and SHA-256 prefix (manifest engine.model).
  const pinned = run.engine?.model;
  const modelText = pinned ? `${pinned.rdf_id} ${pinned.version} (${pinned.weights_format}, sha256 ${pinned.sha256.slice(0, 12)})` : (run.engine?.model_id ?? run.params.model);
  const p = run.params;
  const lang = i18n.language;
  // The bioimage.io engine runs at native scale with its own post-processing; Cellpose's diameter and thresholds do not apply.
  const params = (
    p.engine === 'bioimageio'
      ? [`min_size=${p.min_size_px}`]
      : [`diameter=${p.diameter_px ?? t('inspector.auto')}`, `flow=${p.flow_threshold}`, `cellprob=${p.cellprob_threshold}`, `min_size=${p.min_size_px}`]
  ).join(', ');
  const duration = (Date.parse(run.finished_at) - Date.parse(run.created_at)) / 1000;
  const flagCounts = new Map<string, number>();
  for (const f of qc.data ?? []) flagCounts.set(f.flag, (flagCounts.get(f.flag) ?? 0) + f.labels.length);
  const plane = run.input.plane;
  return (
    <div className="run-summary">
      {latestFailed ? (
        <p className="note note-amber" role="status">
          {t('inspector.latestFailed', { code: latestFailed.error?.code ?? 'INTERNAL' })}
        </p>
      ) : null}
      <dl className="props">
        <div className="prop-row">
          <dt>{t('inspector.id')}</dt>
          <dd className="mono run-id">
            <span title={run.run_id}>{run.run_id}</span>
            <CopyButton text={run.run_id} label={t('inspector.copyRunId')} />
          </dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.method')}</dt>
          <dd>{engineName}</dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.model')}</dt>
          <dd className="mono" title={pinned?.sha256}>
            {modelText}
          </dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.params')}</dt>
          <dd className="mono">{params}</dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.plane')}</dt>
          <dd className="mono">{t('inspector.planeValue', { t: plane.t, c: plane.c, z: String(run.input.z_resolved), level: plane.level })}</dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.status')}</dt>
          <dd>
            <span className={`dot ${run.status === 'succeeded' ? 'dot-green' : 'dot-magenta'}`} aria-hidden="true" /> {t(`runStatus.${run.status}`)}
            {run.status === 'failed' && run.error ? <code className="error-code"> {run.error.code}</code> : null}
          </dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.objectsCount')}</dt>
          <dd className="mono">{run.object_count ?? t('common.none')}</dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.duration')}</dt>
          <dd className="mono">
            {formatDuration(duration, lang)} ({run.engine?.device.toUpperCase() ?? p.device.toUpperCase()})
          </dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.created')}</dt>
          <dd className="mono">{formatDateTimeUtc(run.created_at)}</dd>
        </div>
        <div className="prop-row">
          <dt>{t('inspector.client')}</dt>
          <dd className="mono">{run.client ?? t('common.none')}</dd>
        </div>
        {run.parent_run ? (
          <div className="prop-row">
            <dt>{t('inspector.parent')}</dt>
            <dd>
              <button type="button" className="link-btn mono" onClick={() => void nav.openRun(run.parent_run as string)}>
                {shortRunId(run.parent_run)}
              </button>
            </dd>
          </div>
        ) : null}
      </dl>
      {run.status === 'succeeded' ? (
        <div className="qc-summary">
          <span className="field-label">{t('inspector.qc')}</span>
          {qc.data && qc.data.length === 0 ? <span className="muted">{t('inspector.noQc')}</span> : null}
          <div className="chip-row">
            {[...flagCounts.entries()].map(([flag, count]) => (
              <Chip key={flag} tone="amber">
                {t(`qcFlags.${flag as 'tiny'}`)} · {count}
              </Chip>
            ))}
          </div>
        </div>
      ) : run.error ? (
        <ErrorNote error={run.error} compact />
      ) : null}
      {workspace.unitsAvailable ? null : (
        <p className="note note-amber">
          <Chip tone="amber">{t('measurements.pxUnits')}</Chip> {t('measurements.pxUnitsTitle')}
        </p>
      )}
    </div>
  );
}

function RunPicker({ refValue, runId }: { refValue: string; runId: string | null }) {
  const { t } = useTranslation();
  const runs = useRunsForRef(refValue);
  const openRun = useStudio((s) => s.openRun);
  const selectId = useId();
  const items = runs.data?.items ?? [];
  if (items.length === 0) return null;
  return (
    <div className="run-picker">
      <label htmlFor={selectId} className="field-label">
        {t('inspector.runPicker')}
      </label>
      <select id={selectId} className="select mono" value={runId ?? ''} onChange={(e) => openRun(e.target.value || null)}>
        {runId && !items.some((r) => r.run_id === runId) ? <option value={runId}>{shortRunId(runId)}</option> : null}
        {items.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {r.status === 'succeeded'
              ? t('inspector.runOption', { run: shortRunId(r.run_id), engine: r.engine, objects: r.object_count ?? 0, created: formatDateTimeUtc(r.created_at) })
              : t('inspector.runOptionFailed', { run: shortRunId(r.run_id), engine: r.engine, code: r.error_code ?? '', created: formatDateTimeUtc(r.created_at) })}
          </option>
        ))}
      </select>
    </div>
  );
}

export function Inspector({ workspace }: { workspace: Workspace }) {
  const { t } = useTranslation();
  const selection = useStudio((s) => s.selection);
  const clearSelection = useStudio((s) => s.clearSelection);
  const requestFocus = useSession((s) => s.requestFocus);
  const jobs = useJobs();
  const { meta, run, plane, labelRunId, renderChannels, ref } = workspace;
  const primary = selection.length > 0 ? (selection[selection.length - 1] as number) : null;
  const [detailQuery] = useObjectDetails(labelRunId, primary !== null ? [primary] : []);
  const detail = detailQuery?.data ?? null;
  const headingId = useId();

  const latestJob = (jobs.data ?? []).find((j) => j.ref === ref);
  const latestFailed = latestJob && latestJob.state === 'failed' && latestJob.run_id !== run?.run_id ? latestJob : null;

  return (
    <aside className="panel inspector" aria-labelledby={headingId}>
      <header className="panel-header">
        <h2 id={headingId} className="panel-title">
          {primary !== null ? (selection.length > 1 ? t('inspector.objects', { count: selection.length }) : t('inspector.object', { label: primary })) : t('inspector.run')}
        </h2>
        {primary !== null ? (
          <div className="panel-actions">
            <IconButton
              label={t('inspector.zoomTo')}
              icon={<Crosshair size={14} aria-hidden="true" />}
              disabledReason={detail ? null : t('inspector.loadingObject')}
              onClick={() => {
                const b = detail ? contourBounds(detail) : null;
                if (b) requestFocus(b);
              }}
            />
            <IconButton label={t('inspector.clear')} icon={<X size={14} aria-hidden="true" />} onClick={() => clearSelection()} />
          </div>
        ) : null}
      </header>
      <div className="panel-body inspector-body">
        {primary !== null ? (
          <div className="object-section">
            {detailQuery?.error ? <ErrorNote error={toErrorPayload(detailQuery.error)} compact /> : null}
            {detail && meta && plane ? (
              <>
                <ObjectCrop meta={meta} detail={detail} channels={renderChannels ?? []} plane={run ? planeForRun(run.input, plane, meta) : plane} umPerPixel={workspace.umPerPixel} />
                <ObjectProperties detail={detail} unitsAvailable={workspace.unitsAvailable} />
                <div className="qc-flags">
                  <span className="field-label">{t('inspector.qcFlags')}</span>
                  {detail.flags.length === 0 ? (
                    <span className="muted">{t('inspector.noFlags')}</span>
                  ) : (
                    <div className="chip-row">
                      {detail.flags.map((f) => (
                        <Chip key={f} tone="amber">
                          {t(`qcFlags.${f}`)}
                        </Chip>
                      ))}
                    </div>
                  )}
                </div>
              </>
            ) : !detailQuery?.error ? (
              <p className="muted">{t('inspector.loadingObject')}</p>
            ) : null}
            <h3 className="sub-title">{t('inspector.run')}</h3>
          </div>
        ) : null}
        {ref ? <RunPicker refValue={ref} runId={workspace.runId} /> : null}
        {run ? (
          <RunSummary run={run} workspace={workspace} latestFailed={latestFailed} />
        ) : workspace.runError ? (
          <ErrorNote error={toErrorPayload(workspace.runError)} compact />
        ) : (
          <p className="muted">{t('inspector.noRun')}</p>
        )}
        {primary === null && run ? <p className="muted hint">{t('inspector.noSelection')}</p> : null}
      </div>
    </aside>
  );
}




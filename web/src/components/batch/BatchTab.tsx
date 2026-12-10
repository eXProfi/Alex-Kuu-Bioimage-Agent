/**
 * Batch & Jobs tab, upper half (S12, task_0007): the image browser (IDR
 * studies, projects, datasets and their images, or a data-root folder), the
 * metadata and preview of the selected image, the batch run with its item
 * grid and the three header actions (cancel at the next item, resume the
 * missing items with the same idempotency key, export the summary CSV), the
 * batch summary table and the per-image charts. Everything comes from the
 * App through REST and is kept live by the `batch.*` events.
 */

import {
  Ban,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleX,
  Clock,
  Database,
  Download,
  ExternalLink,
  FolderOpen,
  Image as ImageIcon,
  Layers,
  LoaderCircle,
  Play,
  RotateCcw,
  Search,
  Square,
} from 'lucide-react';
import { type FormEvent, useId, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload, urls } from '../../api/client';
import { useBatch, useBatches, useBrowse, useCancelBatch, useHistograms, useJobs, useMetadata, useStartBatch, useStatus } from '../../api/queries';
import type { BatchInfo, BatchItem, BatchRequest, BatchSummary, EngineName, ImageListItem, ImageMetadata } from '../../api/types';
import { areaBoxes, batchProgress, batchTone, canResume, formatShape, isActive, itemLabel, itemPercent, itemTone, objectSeries, resumeRequest, selectionRequest } from '../../lib/batch';
import { formatDateTimeUtc, formatDuration, formatNumber, shortRunId } from '../../lib/format';
import { scaleToFit } from '../../lib/tileGeometry';
import { useNavigation } from '../../state/actions';
import { axisStyle, CHART, categoryAxisStyle, type ChartOption, EChart } from '../charts/EChart';
import { Button, Chip, ErrorNote, Panel } from '../ui';

const DEFAULT_STUDY = 'idr0062';
const DEFAULT_FOLDER = 'b20/images';
const THUMB_PX = 256;

type Source = 'idr' | 'local';

/** The browser node a batch would run on. */
interface Target {
  label: string;
  request: Pick<BatchRequest, 'query' | 'folder'>;
  images: number | null;
}

/** The image whose metadata and preview are shown. */
interface Picked {
  ref: string;
  name: string;
  shape?: ImageListItem['shape'];
  runId?: string | null;
}

// ----------------------------------------------------------------------------- browser

function LoadMore({ onClick, busy }: { onClick: () => void; busy: boolean }) {
  const { t } = useTranslation();
  return (
    <li className="tree-more">
      <button type="button" className="link-btn small" onClick={onClick} aria-disabled={busy || undefined}>
        {busy ? t('common.loading') : t('batch.loadMore')}
      </button>
    </li>
  );
}

function ImageNodes({ query, folder, total, picked, onPick }: { query: string | null; folder: string | null; total?: number | null; picked: string | null; onPick: (p: Picked) => void }) {
  const { t } = useTranslation();
  const page = useBrowse(query, folder);
  const items = useMemo(() => (page.data?.pages ?? []).flatMap((p) => p.items).filter((i) => (i.kind ?? 'image') === 'image'), [page.data]);
  const count = total ?? page.data?.pages[0]?.total ?? null;
  if (page.error && !page.data) return <ErrorNote error={toErrorPayload(page.error)} compact />;
  if (page.isPending) return <p className="muted small tree-note">{t('common.loading')}</p>;
  if (items.length === 0) return <p className="muted small tree-note">{t('batch.noImages')}</p>;
  return (
    <ul className="tree-level">
      {items.map((item, index) => (
        <li key={item.ref}>
          <button
            type="button"
            className="tree-row tree-leaf"
            aria-pressed={picked === item.ref}
            onClick={() => onPick({ ref: item.ref, name: item.name, shape: item.shape ?? null })}
            title={item.ref}
          >
            <ImageIcon size={12} aria-hidden="true" />
            <span className="mono ellipsis">{item.ref.startsWith('idr:') ? item.ref.slice(4) : item.name}</span>
            <span className="muted mono small">{count !== null ? t('batch.position', { n: index + 1, total: count }) : null}</span>
          </button>
        </li>
      ))}
      {page.hasNextPage ? <LoadMore onClick={() => void page.fetchNextPage()} busy={page.isFetchingNextPage} /> : null}
    </ul>
  );
}

function ContainerNode({ item, target, onTarget, picked, onPick }: { item: ImageListItem; target: Target | null; onTarget: (t: Target) => void; picked: string | null; onPick: (p: Picked) => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const dataset = item.kind === 'dataset';
  const selection = selectionRequest({ kind: 'dataset', item });
  const selected = Boolean(selection && target?.request.query === selection.query);
  const label = dataset ? t('batch.datasetNode', { name: item.name, count: item.children ?? 0 }) : t('batch.projectNode', { name: item.name, count: item.children ?? 0 });
  return (
    <li>
      <div className={`tree-row${selected ? ' tree-selected' : ''}`}>
        <button type="button" className="tree-toggle" aria-expanded={open} aria-label={t(open ? 'batch.collapse' : 'batch.expand', { name: item.name })} onClick={() => setOpen(!open)}>
          {open ? <ChevronDown size={12} aria-hidden="true" /> : <ChevronRight size={12} aria-hidden="true" />}
        </button>
        {dataset ? (
          <button
            type="button"
            className="tree-label"
            aria-pressed={selected}
            title={t('batch.selectDataset')}
            onClick={() => {
              if (selection) onTarget({ label, request: selection, images: item.children ?? null });
              setOpen(true);
            }}
          >
            <Layers size={12} aria-hidden="true" />
            <span className="ellipsis">{label}</span>
          </button>
        ) : (
          <span className="tree-label">
            <FolderOpen size={12} aria-hidden="true" />
            <span className="ellipsis" title={item.name}>
              {label}
            </span>
          </span>
        )}
      </div>
      {open ? (
        dataset ? (
          <ImageNodes query={item.ref} folder={null} total={item.children ?? null} picked={picked} onPick={onPick} />
        ) : (
          <ContainerNodes query={item.ref} target={target} onTarget={onTarget} picked={picked} onPick={onPick} />
        )
      ) : null}
    </li>
  );
}

function ContainerNodes({ query, target, onTarget, picked, onPick }: { query: string; target: Target | null; onTarget: (t: Target) => void; picked: string | null; onPick: (p: Picked) => void }) {
  const { t } = useTranslation();
  const page = useBrowse(query, null);
  const items = useMemo(() => (page.data?.pages ?? []).flatMap((p) => p.items), [page.data]);
  if (page.error && !page.data) return <ErrorNote error={toErrorPayload(page.error)} compact />;
  if (page.isPending) return <p className="muted small tree-note">{t('common.loading')}</p>;
  if (items.length === 0) return <p className="muted small tree-note">{t('batch.noMatches')}</p>;
  return (
    <ul className="tree-level">
      {items.map((item) => (
        <ContainerNode key={item.ref} item={item} target={target} onTarget={onTarget} picked={picked} onPick={onPick} />
      ))}
      {page.hasNextPage ? <LoadMore onClick={() => void page.fetchNextPage()} busy={page.isFetchingNextPage} /> : null}
    </ul>
  );
}

function BrowserPanel({ target, onTarget, picked, onPick }: { target: Target | null; onTarget: (t: Target | null) => void; picked: string | null; onPick: (p: Picked) => void }) {
  const { t } = useTranslation();
  const inputId = useId();
  const [source, setSource] = useState<Source>('idr');
  const [study, setStudy] = useState(DEFAULT_STUDY);
  const [studyQuery, setStudyQuery] = useState(DEFAULT_STUDY);
  const [folder, setFolder] = useState(DEFAULT_FOLDER);
  const [folderQuery, setFolderQuery] = useState(DEFAULT_FOLDER);
  const folderPage = useBrowse(null, folderQuery, source === 'local');
  const folderTotal = folderPage.data?.pages[0]?.total ?? null;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (source === 'idr') setStudyQuery(study.trim());
    else {
      const next = folder.trim();
      setFolderQuery(next);
      const selection = selectionRequest({ kind: 'folder', folder: next });
      onTarget(selection ? { label: t('batch.folderNode', { name: next }), request: selection, images: null } : null);
    }
  };

  const folderSelection = selectionRequest({ kind: 'folder', folder: folderQuery });
  const folderSelected = Boolean(folderSelection && target?.request.folder === folderSelection.folder);

  return (
    <Panel title={t('batch.browserTitle')} className="browser-panel" bodyClassName="browser-body">
      <div className="segmented" role="group" aria-label={t('batch.source')}>
        <button type="button" className={`seg${source === 'idr' ? ' on' : ''}`} aria-pressed={source === 'idr'} onClick={() => setSource('idr')}>
          {t('batch.sourceIdr')}
        </button>
        <button type="button" className={`seg${source === 'local' ? ' on' : ''}`} aria-pressed={source === 'local'} onClick={() => setSource('local')}>
          {t('batch.sourceLocal')}
        </button>
      </div>
      <form className="browser-search" onSubmit={submit} role="search">
        <label htmlFor={inputId} className="visually-hidden">
          {source === 'idr' ? t('batch.studyLabel') : t('batch.folderLabel')}
        </label>
        <input
          id={inputId}
          className="input mono"
          value={source === 'idr' ? study : folder}
          placeholder={source === 'idr' ? t('batch.studyPlaceholder') : t('batch.folderPlaceholder')}
          onChange={(e) => (source === 'idr' ? setStudy(e.target.value) : setFolder(e.target.value))}
        />
        <Button type="submit" icon={<Search size={13} aria-hidden="true" />}>
          {source === 'idr' ? t('batch.findStudy') : t('batch.openFolder')}
        </Button>
      </form>
      <div className="tree" tabIndex={0} role="group" aria-label={t('batch.treeLabel')}>
        {source === 'idr' ? (
          studyQuery ? (
            <ul className="tree-level tree-root">
              <li>
                <div className="tree-row">
                  <Database size={12} aria-hidden="true" className="c-cyan" />
                  <span className="tree-label">{t('batch.studyNode', { name: studyQuery })}</span>
                </div>
                <ContainerNodes query={`idr-study:${studyQuery}`} target={target} onTarget={onTarget} picked={picked} onPick={onPick} />
              </li>
            </ul>
          ) : (
            <p className="muted small tree-note">{t('batch.studyHint')}</p>
          )
        ) : folderQuery ? (
          <ul className="tree-level tree-root">
            <li>
              <div className={`tree-row${folderSelected ? ' tree-selected' : ''}`}>
                <button
                  type="button"
                  className="tree-label"
                  aria-pressed={folderSelected}
                  title={t('batch.selectFolder')}
                  onClick={() => folderSelection && onTarget({ label: t('batch.folderNode', { name: folderQuery }), request: folderSelection, images: folderTotal })}
                >
                  <FolderOpen size={12} aria-hidden="true" />
                  <span className="ellipsis">
                    {t('batch.folderNode', { name: folderQuery })} {folderTotal !== null ? `(${folderTotal})` : ''}
                  </span>
                </button>
              </div>
              <ImageNodes query={null} folder={folderQuery} total={folderTotal} picked={picked} onPick={onPick} />
            </li>
          </ul>
        ) : (
          <p className="muted small tree-note">{t('batch.folderHint')}</p>
        )}
      </div>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- metadata and preview

function MetadataPanel({ picked, meta, error, loading }: { picked: Picked | null; meta: ImageMetadata | undefined; error: unknown; loading: boolean }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const shape = formatShape(picked?.shape);
  return (
    <Panel title={t('batch.metadataTitle')} className="metadata-panel">
      {!picked ? (
        <p className="muted small">{t('batch.metadataEmpty')}</p>
      ) : (
        <>
          <table className="dtable kv-table">
            <caption className="visually-hidden">{t('batch.metadataCaption', { name: picked.name })}</caption>
            <tbody>
              <tr>
                <th scope="row">{t('batch.meta.image')}</th>
                <td className="mono ellipsis" title={picked.ref}>
                  {picked.ref}
                </td>
              </tr>
              {meta ? (
                <>
                  <tr>
                    <th scope="row">{t('batch.meta.format')}</th>
                    <td className="mono">
                      {meta.format} · {meta.original_axes.toLowerCase()} · {meta.dtype}
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">{t('batch.meta.size')}</th>
                    <td className="mono">
                      {[meta.size_t, meta.size_c, meta.size_z, meta.size_y, meta.size_x].join(' × ')} <span className="muted">(t c z y x)</span>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">{t('batch.meta.levels')}</th>
                    <td className="mono">
                      {meta.levels.map((l) => `L${l.level} ${l.size_x}×${l.size_y}`).join(' · ')}
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">{t('batch.meta.channels')}</th>
                    <td>
                      <span className="chip-row">
                        {meta.channels.map((c) => (
                          <span key={c.index} className="legend-item small">
                            <span className="dot" style={{ background: c.color }} aria-hidden="true" />
                            {c.name}
                          </span>
                        ))}
                      </span>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">{t('batch.meta.pixel')}</th>
                    <td className="mono">
                      {meta.pixel_size?.x != null ? `${formatNumber(meta.pixel_size.x, lang, 4)} µm/px` : t('batch.meta.uncalibrated')}
                    </td>
                  </tr>
                  {meta.licence ? (
                    <tr>
                      <th scope="row">{t('batch.meta.licence')}</th>
                      <td className="ellipsis" title={meta.licence}>
                        {meta.licence}
                      </td>
                    </tr>
                  ) : null}
                </>
              ) : shape ? (
                <tr>
                  <th scope="row">{t('batch.meta.size')}</th>
                  <td className="mono">
                    {shape} <span className="muted">(t c z y x)</span>
                  </td>
                </tr>
              ) : null}
            </tbody>
          </table>
          {loading ? <p className="muted small">{t('common.loading')}</p> : null}
          {error && !meta ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
        </>
      )}
    </Panel>
  );
}

function SelectedImagePanel({ picked, meta }: { picked: Picked | null; meta: ImageMetadata | undefined }) {
  const { t } = useTranslation();
  const level = meta ? meta.levels.length - 1 : 0;
  const z = meta ? Math.floor(meta.size_z / 2) : 0;
  const channel = meta?.channels[0];
  const planes = useMemo(() => (meta && channel ? [{ t: 0, c: channel.index, z, level }] : []), [meta, channel, z, level]);
  const [hist] = useHistograms(meta && !picked?.runId ? meta.ref : null, planes);
  let src: string | null = null;
  let caption = '';
  if (picked?.runId) {
    src = urls.artifact(picked.runId, 'overlay.png');
    caption = t('batch.previewRun', { run: shortRunId(picked.runId) });
  } else if (meta && channel && hist?.data && hist.data.p99_8 > hist.data.p1) {
    const scale = scaleToFit(Math.max(meta.size_x, meta.size_y), THUMB_PX);
    src = urls.imageTile(meta.ref, { t: 0, z, scale, x: 0, y: 0, channels: [{ index: channel.index, color: channel.color, low: hist.data.p1, high: hist.data.p99_8 }] });
    caption = t('batch.previewPlane', { z, channel: channel.name });
  }
  return (
    <Panel title={picked ? t('batch.selectedTitle', { name: itemLabel(picked) }) : t('batch.selectedEmptyTitle')} className="selected-panel" bodyClassName="selected-body">
      {src ? (
        <figure className="selected-figure">
          <img src={src} alt={t('batch.previewAlt', { name: picked?.name ?? '' })} />
          <figcaption className="small mono muted">{caption}</figcaption>
        </figure>
      ) : (
        <p className="muted small">{picked ? t('batch.previewNone') : t('batch.metadataEmpty')}</p>
      )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- batch run

function StartForm({ target, onStarted }: { target: Target | null; onStarted: (batchId: string) => void }) {
  const { t } = useTranslation();
  const status = useStatus();
  const start = useStartBatch();
  const engineId = useId();
  const diameterId = useId();
  const keyId = useId();
  const [engine, setEngine] = useState<EngineName>('cellpose');
  const [diameter, setDiameter] = useState('');
  const [key, setKey] = useState('');
  const available = status.data?.engines.filter((e) => e.available).map((e) => e.name) ?? ['cellpose'];
  const diameterValue = diameter.trim() === '' ? null : Number(diameter);
  const diameterInvalid = diameterValue !== null && !(diameterValue >= 3 && diameterValue <= 300);
  const run = (e: FormEvent) => {
    e.preventDefault();
    if (!target || diameterInvalid) return;
    const request: BatchRequest = { ...target.request, params: { engine, ...(diameterValue !== null ? { diameter_px: diameterValue } : {}) } };
    if (key.trim()) request.idempotency_key = key.trim();
    start.mutate(request, { onSuccess: (info) => onStarted(info.batch_id) });
  };
  return (
    <form className="start-form" onSubmit={run} aria-label={t('batch.startLabel')}>
      <span className="start-target small">
        {target ? (
          <>
            <span className="muted">{t('batch.selection')}</span> <span className="mono">{target.label}</span>
          </>
        ) : (
          <span className="muted">{t('batch.noSelection')}</span>
        )}
      </span>
      <label htmlFor={engineId} className="field-label">
        {t('batch.engine')}
      </label>
      <select id={engineId} className="select" value={engine} onChange={(e) => setEngine(e.target.value as EngineName)}>
        {(['cellpose', 'bioimageio', 'baseline'] as const).map((name) => (
          <option key={name} value={name} disabled={!available.includes(name)}>
            {t(`engines.${name}`)}
          </option>
        ))}
      </select>
      <label htmlFor={diameterId} className="field-label">
        {t('batch.diameter')}
      </label>
      <input id={diameterId} className="input mono num-input" inputMode="decimal" value={diameter} placeholder={t('batch.auto')} aria-invalid={diameterInvalid || undefined} onChange={(e) => setDiameter(e.target.value)} />
      <label htmlFor={keyId} className="field-label">
        {t('batch.key')}
      </label>
      <input id={keyId} className="input mono key-input" value={key} placeholder={t('batch.keyPlaceholder')} maxLength={128} onChange={(e) => setKey(e.target.value)} />
      <Button
        type="submit"
        variant="primary"
        icon={<Play size={13} aria-hidden="true" />}
        disabledReason={!target ? t('batch.needSelection') : diameterInvalid ? t('batch.diameterRange') : start.isPending ? t('batch.starting') : undefined}
      >
        {t('batch.start')}
      </Button>
      {start.error ? <ErrorNote error={toErrorPayload(start.error)} compact /> : null}
    </form>
  );
}

function ItemBadge({ item, percent }: { item: BatchItem; percent: number | null }) {
  const { t, i18n } = useTranslation();
  const icon =
    item.state === 'succeeded' ? (
      <CircleCheck size={13} aria-hidden="true" />
    ) : item.state === 'running' ? (
      <LoaderCircle size={13} aria-hidden="true" className="spin" />
    ) : item.state === 'failed' ? (
      <CircleX size={13} aria-hidden="true" />
    ) : item.state === 'cancelled' ? (
      <Ban size={13} aria-hidden="true" />
    ) : (
      <Clock size={13} aria-hidden="true" />
    );
  let text: string = t(`batch.itemState.${item.state}`);
  if (item.state === 'succeeded') text = t('batch.badgeDone', { objects: formatNumber(item.object_count ?? 0, i18n.language, 0) });
  if (item.state === 'running' && percent !== null) text = `${text} · ${percent}%`;
  return (
    <span className={`item-badge tone-${itemTone(item.state)}`}>
      {icon}
      <span>{text}</span>
    </span>
  );
}

function ItemCard({ item, percent, selected, onSelect }: { item: BatchItem; percent: number | null; selected: boolean; onSelect: () => void }) {
  const { t } = useTranslation();
  const label = itemLabel(item);
  const thumb = item.state === 'succeeded' && item.run_id ? urls.artifact(item.run_id, 'overlay.png') : null;
  return (
    <li className={`item-card tone-${itemTone(item.state)}${selected ? ' selected' : ''}`}>
      <button type="button" className="item-btn" aria-pressed={selected} onClick={onSelect}>
        <span className="visually-hidden">{t('batch.itemLabel', { n: item.index + 1, name: item.name })} </span>
        <span className="item-head mono">#{label}</span>
        <span className="item-thumb">
          {thumb ? <img src={thumb} alt="" loading="lazy" /> : <ImageIcon size={22} aria-hidden="true" className="muted" />}
        </span>
        <ItemBadge item={item} percent={percent} />
        {item.state === 'failed' && item.error ? (
          <span className="item-error mono small" title={item.error.message}>
            {item.error.code}
          </span>
        ) : null}
      </button>
    </li>
  );
}

function BatchHeader({ info }: { info: BatchInfo }) {
  const { t, i18n } = useTranslation();
  const cancel = useCancelBatch();
  const resume = useStartBatch();
  const progress = batchProgress(info.counts);
  const params = info.request.params ?? {};
  const engine = params.engine ?? 'cellpose';
  const active = isActive(info.state);
  return (
    <div className="batch-head">
      <p className="batch-line small">
        <span className="mono">{info.batch_id}</span> · {t(`engines.${engine}`)} · {t('batch.diameterValue', { value: params.diameter_px != null ? formatNumber(params.diameter_px, i18n.language) : t('batch.auto') })} ·{' '}
        {t('batch.keyValue')} <span className="mono">{info.idempotency_key}</span>
        {info.resumes > 0 ? <> · {t('batch.resumes', { times: info.resumes })}</> : null}
      </p>
      <div className="batch-progress-row">
        <Chip tone={batchTone(info.state)}>{t(`batch.state.${info.state}`)}</Chip>
        <div className="progress" role="progressbar" aria-label={t('batch.progressLabel')} aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done}>
          <span className="progress-fill" style={{ width: `${Math.round(progress.fraction * 100)}%` }} />
        </div>
        <span className="mono small">
          {progress.done}/{progress.total}
        </span>
        <span className="spacer" />
        <Button
          icon={<Square size={13} aria-hidden="true" />}
          onClick={() => cancel.mutate(info.batch_id)}
          disabledReason={!active ? t('batch.notRunning') : info.cancel_requested ? t('batch.cancelPending') : undefined}
          tooltip={t('batch.cancelHint')}
        >
          {t('batch.cancel')}
        </Button>
        <Button
          icon={<RotateCcw size={13} aria-hidden="true" />}
          onClick={() => resume.mutate(resumeRequest(info))}
          disabledReason={active ? t('batch.stillRunning') : !canResume(info) ? t('batch.nothingMissing') : undefined}
          tooltip={t('batch.resumeHint')}
        >
          {t('batch.resume')}
        </Button>
        <a className="btn btn-default" href={urls.batchSummaryCsv(info.batch_id)} download={`${info.batch_id}_summary.csv`}>
          <Download size={13} aria-hidden="true" />
          <span>{t('batch.exportCsv')}</span>
        </a>
      </div>
      {info.stop_reason || info.message ? (
        <p className="muted small">
          {t('batch.stopped', { message: info.stop_reason ? t(`batch.stopReason.${info.stop_reason}`) : info.message })}
        </p>
      ) : null}
      {cancel.error ? <ErrorNote error={toErrorPayload(cancel.error)} compact /> : null}
      {resume.error ? <ErrorNote error={toErrorPayload(resume.error)} compact /> : null}
    </div>
  );
}

function BatchRunPanel({ info, list, batchId, onBatch, target, picked, onPick }: { info: BatchInfo | undefined; list: BatchSummary[]; batchId: string | null; onBatch: (id: string) => void; target: Target | null; picked: string | null; onPick: (p: Picked) => void }) {
  const { t } = useTranslation();
  const selectId = useId();
  const jobs = useJobs();
  const actions =
    list.length > 0 ? (
      <>
        <label htmlFor={selectId} className="field-label">
          {t('batch.batch')}
        </label>
        <select id={selectId} className="select mono" value={batchId ?? ''} onChange={(e) => onBatch(e.target.value)}>
          {list.map((b) => (
            <option key={b.batch_id} value={b.batch_id}>
              {formatDateTimeUtc(b.created_at)} · {b.batch_id.slice(-8)} · {t(`batch.state.${b.state}`)}
            </option>
          ))}
        </select>
      </>
    ) : null;
  return (
    <Panel title={t('batch.runTitle')} actions={actions} className="run-panel" bodyClassName="run-body">
      <StartForm target={target} onStarted={onBatch} />
      {info ? (
        <>
          <BatchHeader info={info} />
          <ul className="item-grid" aria-label={t('batch.gridLabel', { count: info.items.length })}>
            {info.items.map((item) => (
              <ItemCard key={item.index} item={item} percent={itemPercent(item, jobs.data)} selected={picked === item.ref} onSelect={() => onPick({ ref: item.ref, name: item.name, runId: item.state === 'succeeded' ? item.run_id : null })} />
            ))}
          </ul>
        </>
      ) : (
        <p className="muted pad">{t('batch.noBatch')}</p>
      )}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- summary and charts

function SummaryTable({ info, picked, onPick }: { info: BatchInfo; picked: string | null; onPick: (p: Picked) => void }) {
  const { t, i18n } = useTranslation();
  const nav = useNavigation();
  const lang = i18n.language;
  const unit = areaBoxes(info.items).unit;
  const c = info.counts;
  return (
    <Panel title={t('batch.summaryTitle')} className="summary-panel" bodyClassName="summary-body">
      <div className="summary-scroll" tabIndex={0} role="group" aria-label={t('batch.summaryTitle')}>
        <table className="dtable summary-table">
          <caption className="visually-hidden">{t('batch.summaryCaption', { batch: info.batch_id })}</caption>
          <thead>
            <tr>
              <th scope="col" className="num">
                #
              </th>
              <th scope="col">{t('batch.cols.image')}</th>
              <th scope="col">{t('batch.cols.status')}</th>
              <th scope="col" className="num">
                {t('batch.cols.objects')}
              </th>
              <th scope="col" className="num">
                {t('batch.cols.median', { unit: unit ?? 'µm²' })}
              </th>
              <th scope="col" className="num">
                {t('batch.cols.runtime')}
              </th>
              <th scope="col">{t('batch.cols.error')}</th>
              <th scope="col">{t('batch.cols.run')}</th>
            </tr>
          </thead>
          <tbody>
            {info.items.map((item) => (
              <tr key={item.index} className={picked === item.ref ? 'selected' : undefined}>
                <td className="mono num">{item.index + 1}</td>
                <td className="mono">
                  <button type="button" className="link-btn mono" onClick={() => onPick({ ref: item.ref, name: item.name, runId: item.state === 'succeeded' ? item.run_id : null })} title={item.ref}>
                    {itemLabel(item)}
                  </button>
                </td>
                <td>
                  <span className={`state-text tone-${itemTone(item.state)}`}>{t(`batch.itemState.${item.state}`)}</span>
                  {item.attempts > 1 ? <span className="muted small"> ×{item.attempts}</span> : null}
                </td>
                <td className="mono num">{item.object_count != null ? formatNumber(item.object_count, lang, 0) : '—'}</td>
                <td className="mono num">{item.area && item.area.unit === unit ? formatNumber(item.area.median, lang, 1) : '—'}</td>
                <td className="mono num">{item.duration_s != null ? formatDuration(item.duration_s, lang) : '—'}</td>
                <td className="mono" title={item.error?.message}>
                  {item.error?.code ?? '—'}
                </td>
                <td>
                  {item.run_id ? (
                    <button type="button" className="link-btn mono" onClick={() => void nav.openRun(item.run_id as string)} aria-label={t('batch.openRun', { run: item.run_id })}>
                      {shortRunId(item.run_id)}
                    </button>
                  ) : (
                    '—'
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="summary-foot small">
        {t('batch.footer', { total: c.total, succeeded: c.succeeded, running: c.running, queued: c.queued, failed: c.failed, cancelled: c.cancelled })}
      </p>
    </Panel>
  );
}

function ObjectsChart({ info }: { info: BatchInfo }) {
  const { t, i18n } = useTranslation();
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 44, right: 10, top: 12, bottom: 34 },
      tooltip: { trigger: 'axis', textStyle: { fontSize: 11 } },
      xAxis: {
        type: 'category',
        data: info.items.map((i) => String(i.index + 1)),
        name: t('batch.imageAxis', { count: info.items.length }),
        nameLocation: 'middle',
        nameGap: 20,
        ...categoryAxisStyle(),
      },
      yAxis: { type: 'value', name: t('batch.objectsAxis'), ...axisStyle(i18n.language) },
      series: [{ type: 'bar', name: t('batch.objectsAxis'), data: objectSeries(info.items), itemStyle: { color: CHART.cyan }, barMaxWidth: 18 }],
    }),
    [info, t, i18n.language],
  );
  return (
    <Panel title={t('batch.objectsTitle')} className="chart-panel batch-chart-panel">
      <EChart option={option} label={t('batch.objectsLabel', { count: info.counts.succeeded })} className="batch-chart" />
    </Panel>
  );
}

function AreaChart({ info }: { info: BatchInfo }) {
  const { t, i18n } = useTranslation();
  const boxes = useMemo(() => areaBoxes(info.items), [info]);
  const option = useMemo<ChartOption>(
    () => ({
      animation: false,
      grid: { left: 44, right: 10, top: 12, bottom: 34 },
      tooltip: { trigger: 'item', textStyle: { fontSize: 11 } },
      xAxis: {
        type: 'category',
        data: info.items.map((i) => String(i.index + 1)),
        name: t('batch.imageAxis', { count: info.items.length }),
        nameLocation: 'middle',
        nameGap: 20,
        ...categoryAxisStyle(),
      },
      yAxis: { type: 'value', scale: true, name: t('batch.areaAxis', { unit: boxes.unit ?? 'µm²' }), ...axisStyle(i18n.language) },
      series: [
        {
          type: 'boxplot',
          name: t('batch.areaAxis', { unit: boxes.unit ?? 'µm²' }),
          data: boxes.rows,
          itemStyle: { color: 'rgba(255, 62, 165, 0.25)', borderColor: CHART.magenta },
          boxWidth: [4, 14],
        },
      ],
    }),
    [info, boxes, t, i18n.language],
  );
  return (
    <Panel title={t('batch.areaTitle')} className="chart-panel batch-chart-panel">
      <EChart option={option} label={t('batch.areaLabel', { unit: boxes.unit ?? 'µm²' })} className="batch-chart" />
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function BatchTab() {
  const { t } = useTranslation();
  const batches = useBatches();
  const [pickedBatch, setPickedBatch] = useState<string | null>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [picked, setPicked] = useState<Picked | null>(null);
  const list = batches.data ?? [];
  const batchId = pickedBatch && list.some((b) => b.batch_id === pickedBatch) ? pickedBatch : (list[0]?.batch_id ?? null);
  const batch = useBatch(batchId);
  const info = batch.data && batch.data.batch_id === batchId ? batch.data : undefined;
  const metadata = useMetadata(picked?.ref ?? null);
  const pickedRef = picked?.ref ?? null;

  return (
    <div className="batch-grid">
      <div className="batch-left">
        <BrowserPanel target={target} onTarget={setTarget} picked={pickedRef} onPick={setPicked} />
        <MetadataPanel picked={picked} meta={metadata.data} error={metadata.error} loading={metadata.isFetching && !metadata.data} />
        <SelectedImagePanel picked={picked} meta={metadata.data} />
      </div>
      <div className="batch-right">
        {batches.error && !batches.data ? <ErrorNote error={toErrorPayload(batches.error)} compact /> : null}
        {batch.error ? <ErrorNote error={toErrorPayload(batch.error)} compact /> : null}
        <BatchRunPanel info={info} list={list} batchId={batchId} onBatch={setPickedBatch} target={target} picked={pickedRef} onPick={setPicked} />
        {info ? (
          <div className="batch-bottom">
            <SummaryTable info={info} picked={pickedRef} onPick={setPicked} />
            <div className="batch-charts">
              <ObjectsChart info={info} />
              <AreaChart info={info} />
            </div>
          </div>
        ) : null}
        <p className="muted small batch-hint">
          <ExternalLink size={11} aria-hidden="true" /> {t('batch.cliHint')}
        </p>
      </div>
    </div>
  );
}

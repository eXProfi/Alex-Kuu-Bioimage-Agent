/**
 * Experiment tab (task_0014, S14): plate layout painting and layout CSV import,
 * conditions and replicates, exclusions with mandatory reasons, folder import
 * with vendor metadata or file-name wells, the analysis batch, results by
 * condition, the statistics table (well = unit of analysis), the per-well
 * heatmap, QC, figures, Methods text, data exports and a sample gallery.
 *
 * The document shown is the revision the user edits: a revision saved
 * elsewhere is announced and reloaded on request, and a stale edit
 * (`REVISION_CONFLICT`) offers the same reload. Undo restores the revisions
 * replaced in this session.
 */

import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Download,
  FileUp,
  FolderOpen,
  Paintbrush,
  Play,
  Plus,
  RefreshCw,
  Undo2,
  XCircle,
} from 'lucide-react';
import { type ChangeEvent, type FormEvent, type KeyboardEvent as ReactKeyboardEvent, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { ApiError, toErrorPayload, urls } from '../../api/client';
import {
  qk,
  useAnalyzeExperiment,
  useBatch,
  useCreateExperiment,
  useEditExperiment,
  useExperiment,
  useExperiments,
  useExperimentStats,
  useExperimentWells,
  useImportPreview,
  useMeasurements,
  useMetadata,
  usePlateFixture,
  useRemoteRevision,
  useRun,
  useStatus,
} from '../../api/queries';
import type {
  Condition,
  EngineName,
  Experiment,
  ExperimentOp,
  PlateFormat,
  PlateImportPreview,
  QcCheck,
  StatsMetric,
  StatsResult,
  TestFamily,
  WellRow,
  WellTable,
} from '../../api/types';
import { PLATE_FORMATS, STATS_METRICS, TEST_FAMILIES } from '../../api/types';
import {
  concentrationText,
  cropBackground,
  formatP,
  galleryConditions,
  heatColor,
  metricValue,
  moveWell,
  PLATE_SHAPES,
  popUndo,
  pushUndo,
  replicateCount,
  representativeObject,
  sameImages,
  rowLetter,
  type UndoStack,
  valueRange,
  wellId,
  wellList,
  wellRanges,
  wellRect,
  wellsByCondition,
} from '../../lib/experiment';
import { formatNumber, formatSignificant } from '../../lib/format';
import { useQueryClient } from '@tanstack/react-query';
import { Button, Chip, CopyButton, ErrorNote, Panel } from '../ui';
import { ClassFractionsPanel } from './ClassFractionsPanel';

const TERMINAL = new Set(['succeeded', 'partial', 'failed', 'cancelled']);
const EMPTY_PAINT = '__empty__';

type Mode = 'paint' | 'exclude';

interface EditApi {
  apply: (ops: ExperimentOp[], after?: () => void) => void;
  pending: boolean;
}

// ----------------------------------------------------------------------------- header

function ExperimentBar({
  doc,
  selected,
  onSelect,
  canUndo,
  onUndo,
  edit,
}: {
  doc: Experiment | undefined;
  selected: string | null;
  onSelect: (id: string) => void;
  canUndo: boolean;
  onUndo: () => void;
  edit: EditApi;
}) {
  const { t } = useTranslation();
  const list = useExperiments();
  const create = useCreateExperiment();
  const [name, setName] = useState('');
  const [format, setFormat] = useState<PlateFormat>(96);
  const selectId = useId();
  const nameId = useId();
  const formatId = useId();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    create.mutate({ name: name.trim(), plate_format: format }, { onSuccess: (created) => { setName(''); onSelect(created.experiment_id); } });
  };
  return (
    <div className="exp-bar">
      <label htmlFor={selectId} className="field-label">
        {t('experiment.project')}
      </label>
      <select id={selectId} className="select exp-select" value={selected ?? ''} onChange={(e) => onSelect(e.target.value)}>
        {(list.data ?? []).length === 0 ? <option value="">{t('experiment.none')}</option> : null}
        {(list.data ?? []).map((e) => (
          <option key={e.experiment_id} value={e.experiment_id}>
            {e.name} · {t('experiment.wellsCount', { count: e.wells })}
          </option>
        ))}
      </select>
      {doc ? (
        <>
          <Chip tone="cyan">{t('experiment.revision', { revision: doc.revision })}</Chip>
          <Chip>{t('experiment.plateFormat', { count: doc.plate_format })}</Chip>
          <Chip>{t('experiment.imagesCount', { count: doc.images.length })}</Chip>
          <Button
            variant="ghost"
            icon={<Undo2 size={13} aria-hidden="true" />}
            onClick={onUndo}
            disabledReason={!canUndo ? t('experiment.nothingToUndo') : edit.pending ? t('experiment.saving') : undefined}
            aria-keyshortcuts="Control+Z"
          >
            {t('experiment.undo')}
          </Button>
        </>
      ) : null}
      <form className="exp-create" onSubmit={submit} aria-label={t('experiment.createLabel')}>
        <label htmlFor={nameId} className="field-label">
          {t('experiment.newName')}
        </label>
        <input id={nameId} className="input" value={name} maxLength={120} placeholder={t('experiment.namePlaceholder')} onChange={(e) => setName(e.target.value)} />
        <label htmlFor={formatId} className="field-label">
          {t('experiment.plate')}
        </label>
        <select id={formatId} className="select" value={format} onChange={(e) => setFormat(Number(e.target.value) as PlateFormat)}>
          {PLATE_FORMATS.map((f) => (
            <option key={f} value={f}>
              {t('experiment.plateFormat', { count: f })}
            </option>
          ))}
        </select>
        <Button type="submit" icon={<Plus size={13} aria-hidden="true" />} disabledReason={!name.trim() ? t('experiment.nameNeeded') : create.isPending ? t('experiment.saving') : undefined}>
          {t('experiment.create')}
        </Button>
      </form>
      {create.error ? <ErrorNote error={toErrorPayload(create.error)} compact /> : null}
    </div>
  );
}

// ----------------------------------------------------------------------------- plate layout

function PlatePanel({ doc, edit, mode, onMode, selection, onSelection }: { doc: Experiment; edit: EditApi; mode: Mode; onMode: (m: Mode) => void; selection: string[]; onSelection: (w: string[]) => void }) {
  const { t, i18n } = useTranslation();
  const [paint, setPaint] = useState<string>(doc.conditions[0]?.id ?? EMPTY_PAINT);
  const [replicate, setReplicate] = useState<number | null>(null);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [focusWell, setFocusWell] = useState('A01');
  const [keyAnchor, setKeyAnchor] = useState<string | null>(null);
  const [reason, setReason] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const reasonId = useId();
  const replicateId = useId();
  const [rows, cols] = PLATE_SHAPES[doc.plate_format];
  const byWell = useMemo(() => new Map(doc.wells.map((w) => [w.well, w])), [doc.wells]);
  const conditions = useMemo(() => new Map(doc.conditions.map((c) => [c.id, c])), [doc.conditions]);
  const excluded = useMemo(() => new Map(doc.exclusions.map((e) => [e.well, e.reason])), [doc.exclusions]);
  const imaged = useMemo(() => new Set(doc.images.map((i) => i.well)), [doc.images]);
  const groups = useMemo(() => wellsByCondition(doc.wells), [doc.wells]);
  const preview = anchor && hover ? new Set(wellRect(anchor, hover)) : keyAnchor ? new Set(wellRect(keyAnchor, focusWell)) : null;
  const paintCondition = paint === EMPTY_PAINT ? null : paint;
  const validPaint = paint === EMPTY_PAINT || conditions.has(paint);

  useEffect(() => {
    const finish = () => {
      setAnchor(null);
      setHover(null);
    };
    window.addEventListener('pointerup', finish);
    return () => window.removeEventListener('pointerup', finish);
  }, []);

  const commit = (wells: string[]) => {
    if (wells.length === 0) return;
    if (mode === 'paint') {
      if (!validPaint) return;
      edit.apply([{ op: 'assign', wells, condition: paintCondition, replicate }]);
    } else {
      const set = new Set(selection);
      const all = wells.every((w) => set.has(w));
      onSelection(all ? selection.filter((w) => !wells.includes(w)) : [...new Set([...selection, ...wells])]);
    }
  };

  // Keyboard: one tab stop (roving focus); arrows move, Shift+arrows span a rectangle from where
  // Shift was first held, Enter/Space paints (or selects) the rectangle or the focused well, Esc drops it.
  const onGridKey = (e: ReactKeyboardEvent, well: string) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      commit(keyAnchor ? wellRect(keyAnchor, well) : [well]);
      setKeyAnchor(null);
      return;
    }
    if (e.key === 'Escape') {
      setKeyAnchor(null);
      return;
    }
    const next = moveWell(well, e.key, e.ctrlKey || e.metaKey, doc.plate_format);
    if (next === null) return;
    e.preventDefault();
    if (e.shiftKey) setKeyAnchor((a) => a ?? well);
    else setKeyAnchor(null);
    setFocusWell(next);
    gridRef.current?.querySelector<HTMLButtonElement>(`[data-well="${next}"]`)?.focus();
  };

  const onImport = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    const text = await file.text();
    edit.apply([{ op: 'import_layout', csv: text.replace(/^\uFEFF/, '') }]);
  };

  const excludedSelection = selection.filter((w) => excluded.has(w));
  const reasonOk = reason.trim().length >= 3;
  const maxReplicate = Math.max(3, ...doc.wells.map((w) => w.replicate));

  return (
    <Panel
      title={t('experiment.plateTitle')}
      className="exp-plate-panel"
      actions={
        <div className="exp-plate-actions" role="group" aria-label={t('experiment.modeLabel')}>
          <Button pressed={mode === 'paint'} variant={mode === 'paint' ? 'primary' : 'default'} icon={<Paintbrush size={13} aria-hidden="true" />} onClick={() => onMode('paint')}>
            {t('experiment.paint')}
          </Button>
          <Button pressed={mode === 'exclude'} variant={mode === 'exclude' ? 'primary' : 'default'} icon={<XCircle size={13} aria-hidden="true" />} onClick={() => onMode('exclude')}>
            {t('experiment.exclude')}
          </Button>
          <Button icon={<FileUp size={13} aria-hidden="true" />} onClick={() => fileInput.current?.click()} disabledReason={edit.pending ? t('experiment.saving') : undefined}>
            {t('experiment.importCsv')}
          </Button>
          <input ref={fileInput} type="file" accept=".csv,text/csv" className="visually-hidden" aria-label={t('experiment.importCsv')} tabIndex={-1} onChange={(e) => void onImport(e)} />
          <a className="btn btn-default" href={urls.experimentLayoutCsv(doc.experiment_id)} download>
            <Download size={13} aria-hidden="true" />
            <span>{t('experiment.exportCsv')}</span>
          </a>
        </div>
      }
    >
      <div className="exp-plate-body">
        <div ref={gridRef} className={`plate plate-${doc.plate_format}`} role="grid" aria-label={t('experiment.plateLabel', { count: doc.plate_format })} aria-rowcount={rows + 1} aria-colcount={cols + 1} aria-describedby={`${reasonId}-keys`} onPointerLeave={() => setHover(null)}>
          <div role="row" className="plate-row">
            <span role="columnheader" className="plate-corner" />
            {Array.from({ length: cols }, (_, c) => (
              <span key={c} role="columnheader" className="plate-head">
                {c + 1}
              </span>
            ))}
          </div>
          {Array.from({ length: rows }, (_, r) => (
            <div key={r} role="row" className="plate-row">
              <span role="rowheader" className="plate-head">
                {rowLetter(r)}
              </span>
              {Array.from({ length: cols }, (_, c) => {
                const well = wellId(r, c);
                const assignment = byWell.get(well);
                const condition = assignment ? conditions.get(assignment.condition) : undefined;
                const reasonText = excluded.get(well);
                const selected = selection.includes(well);
                const label = [
                  well,
                  condition ? condition.name : t('experiment.emptyWell'),
                  assignment ? t('experiment.replicateN', { n: assignment.replicate }) : null,
                  reasonText ? t('experiment.excludedBecause', { reason: reasonText }) : null,
                  imaged.has(well) ? null : t('experiment.noImage'),
                ]
                  .filter(Boolean)
                  .join(', ');
                return (
                  <span key={c} role="gridcell" className="plate-cell">
                    <button
                      type="button"
                      className={`well${condition ? '' : ' well-empty'}${reasonText ? ' well-excluded' : ''}${preview?.has(well) ? ' well-preview' : ''}${selected ? ' well-selected' : ''}${imaged.has(well) ? '' : ' well-noimage'}`}
                      style={condition ? { background: condition.color } : undefined}
                      aria-label={label}
                      aria-pressed={mode === 'exclude' ? selected : undefined}
                      title={label}
                      data-well={well}
                      tabIndex={well === focusWell ? 0 : -1}
                      onFocus={() => setFocusWell(well)}
                      onPointerDown={(e) => {
                        e.preventDefault();
                        setAnchor(well);
                        setHover(well);
                      }}
                      onPointerEnter={() => anchor && setHover(well)}
                      onPointerUp={() => {
                        if (anchor) commit(wellRect(anchor, well));
                        setAnchor(null);
                        setHover(null);
                      }}
                      onKeyDown={(e) => onGridKey(e, well)}
                    />
                  </span>
                );
              })}
            </div>
          ))}
        </div>
        <div className="exp-legend">
          <p className="muted small">{mode === 'paint' ? t('experiment.paintHint') : t('experiment.excludeHint')}</p>
          <p className="muted small" id={`${reasonId}-keys`}>
            {t('experiment.plateKeys')}
          </p>
          <p className="visually-hidden" role="status">
            {keyAnchor ? t('experiment.keyRect', { wells: wellRanges(wellRect(keyAnchor, focusWell), 8) }) : ''}
          </p>
          <ul className={`legend-list${doc.conditions.length > 8 ? ' legend-columns' : ''}`} aria-label={t('experiment.legend')}>
            {doc.conditions.map((c) => (
              <li key={c.id}>
                <button type="button" className={`legend-item${paint === c.id && mode === 'paint' ? ' active' : ''}`} aria-pressed={paint === c.id} onClick={() => { setPaint(c.id); onMode('paint'); }}>
                  <span className="legend-dot" style={{ background: c.color }} aria-hidden="true" />
                  <span className="legend-name">
                    {c.name}
                    {c.id === doc.reference_condition ? <span className="muted"> · {t('experiment.reference')}</span> : null}
                  </span>
                  <span className="legend-count mono">{t('experiment.wellsCount', { count: groups.get(c.id)?.length ?? 0 })}</span>
                </button>
              </li>
            ))}
            <li>
              <button type="button" className={`legend-item${paint === EMPTY_PAINT && mode === 'paint' ? ' active' : ''}`} aria-pressed={paint === EMPTY_PAINT} onClick={() => { setPaint(EMPTY_PAINT); onMode('paint'); }}>
                <span className="legend-dot legend-empty" aria-hidden="true" />
                <span className="legend-name">{t('experiment.clearWells')}</span>
                <span className="legend-count mono">{t('experiment.wellsCount', { count: doc.plate_format - doc.wells.length })}</span>
              </button>
            </li>
            <li className="legend-item static">
              <span className="legend-dot legend-hatch" aria-hidden="true" />
              <span className="legend-name">{t('experiment.excludedLegend')}</span>
              <span className="legend-count mono">{t('experiment.wellsCount', { count: doc.exclusions.length })}</span>
            </li>
          </ul>
          {mode === 'paint' ? (
            <div className="exp-inline">
              <label htmlFor={replicateId} className="field-label">
                {t('experiment.replicate')}
              </label>
              <select id={replicateId} className="select" value={replicate ?? ''} onChange={(e) => setReplicate(e.target.value ? Number(e.target.value) : null)}>
                <option value="">{t('experiment.replicateKeep')}</option>
                {Array.from({ length: maxReplicate + 1 }, (_, i) => (
                  <option key={i + 1} value={i + 1}>
                    {t('experiment.replicateN', { n: i + 1 })}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <form
              className="exp-exclude"
              aria-label={t('experiment.excludeLabel')}
              onSubmit={(e) => {
                e.preventDefault();
                if (!reasonOk || selection.length === 0) return;
                edit.apply([{ op: 'exclude', wells: selection, reason: reason.trim() }], () => {
                  onSelection([]);
                  setReason('');
                });
              }}
            >
              <span className="small">{selection.length ? t('experiment.selected', { wells: wellRanges(selection, 8) }) : t('experiment.selectWells')}</span>
              <label htmlFor={reasonId} className="field-label">
                {t('experiment.reason')}
              </label>
              <input id={reasonId} className="input" value={reason} maxLength={200} placeholder={t('experiment.reasonPlaceholder')} aria-invalid={reason.length > 0 && !reasonOk ? true : undefined} onChange={(e) => setReason(e.target.value)} />
              <div className="exp-inline">
                <Button type="submit" variant="danger" disabledReason={selection.length === 0 ? t('experiment.selectWells') : !reasonOk ? t('experiment.reasonNeeded') : edit.pending ? t('experiment.saving') : undefined}>
                  {t('experiment.excludeN', { count: selection.length })}
                </Button>
                <Button
                  onClick={() => edit.apply([{ op: 'include', wells: excludedSelection }], () => onSelection([]))}
                  disabledReason={excludedSelection.length === 0 ? t('experiment.noneExcludedSelected') : undefined}
                >
                  {t('experiment.includeN', { count: excludedSelection.length })}
                </Button>
              </div>
            </form>
          )}
          <p className="muted small">{concentrationLegendHint(doc, i18n.language, t)}</p>
        </div>
      </div>
    </Panel>
  );
}

function concentrationLegendHint(doc: Experiment, locale: string, t: TFunction): string {
  const compounds = new Map<string, Condition[]>();
  for (const c of doc.conditions) if (c.compound) compounds.set(c.compound, [...(compounds.get(c.compound) ?? []), c]);
  if (compounds.size === 0) return t('experiment.noCompounds');
  return [...compounds.entries()]
    .map(([compound, list]) => `${compound}: ${list.map((c) => concentrationText(c, locale)).join(', ')}`)
    .join(' · ');
}

// ----------------------------------------------------------------------------- conditions

function ConditionsPanel({ doc, edit, table }: { doc: Experiment; edit: EditApi; table: WellTable | undefined }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const groups = useMemo(() => wellsByCondition(doc.wells), [doc.wells]);
  const rows = useMemo(() => new Map((table?.rows ?? []).map((r) => [r.well, r])), [table]);
  const [name, setName] = useState('');
  const [compound, setCompound] = useState('');
  const [concentration, setConcentration] = useState('');
  const [unit, setUnit] = useState('µM');
  const ids = { name: useId(), compound: useId(), conc: useId(), unit: useId() };
  const conc = concentration.trim() === '' ? null : Number(concentration.replace(',', '.'));
  const concOk = conc === null || (Number.isFinite(conc) && conc >= 0);
  const add = (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !concOk) return;
    edit.apply([{ op: 'upsert_condition', name: name.trim(), compound: compound.trim() || null, concentration: conc, unit: conc === null ? null : unit.trim() || null }], () => {
      setName('');
      setConcentration('');
    });
  };
  return (
    <Panel title={t('experiment.conditionsTitle')} className="exp-conditions-panel" bodyClassName="exp-conditions-body">
      <div className="exp-scroll" tabIndex={0} role="group" aria-label={t('experiment.conditionsTitle')}>
        <table className="dtable">
          <thead>
            <tr>
              <th scope="col">{t('experiment.cols.condition')}</th>
              <th scope="col">{t('experiment.cols.compound')}</th>
              <th scope="col">{t('experiment.cols.concentration')}</th>
              <th scope="col">{t('experiment.cols.wells')}</th>
              <th scope="col" className="num">
                {t('experiment.cols.replicates')}
              </th>
              <th scope="col" className="num">
                {t('experiment.cols.nuclei')}
              </th>
              <th scope="col">{t('experiment.cols.status')}</th>
              <th scope="col">{t('experiment.cols.reference')}</th>
              <th scope="col">
                <span className="visually-hidden">{t('experiment.cols.actions')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {doc.conditions.map((c) => {
              const wells = groups.get(c.id) ?? [];
              const analysed = wells.map((w) => rows.get(w.well)).filter((r): r is WellRow => r !== undefined);
              // excluded wells are not analysed, so they do not count (same number as the statistics)
              const nuclei = analysed.filter((r) => !r.excluded).reduce((sum, r) => sum + (r.count ?? 0), 0);
              const ready = wells.length > 0 && analysed.length === wells.length && analysed.every((r) => r.analysed_images > 0);
              return (
                <tr key={c.id}>
                  <td>
                    <span className="legend-dot" style={{ background: c.color }} aria-hidden="true" /> {c.name}
                  </td>
                  <td>{c.compound ?? <span className="muted">{t('experiment.vehicle')}</span>}</td>
                  <td className="mono">{concentrationText(c, lang)}</td>
                  <td className="mono">
                    {wellRanges(wells.map((w) => w.well))} ({wells.length})
                  </td>
                  <td className="mono num">{replicateCount(wells)}</td>
                  <td className="mono num">{table ? formatNumber(nuclei, lang, 0) : '—'}</td>
                  <td>
                    <span className={`state-text tone-${ready ? 'green' : 'muted'}`}>{ready ? t('experiment.ready') : wells.length === 0 ? t('experiment.noWells') : t('experiment.notAnalysed')}</span>
                  </td>
                  <td>
                    <input
                      type="radio"
                      name={`reference-${doc.experiment_id}`}
                      checked={doc.reference_condition === c.id}
                      aria-label={t('experiment.setReference', { name: c.name })}
                      onChange={() => edit.apply([{ op: 'set_reference', condition: c.id }])}
                    />
                  </td>
                  <td>
                    <Button variant="ghost" className="btn-xs" aria-label={t('experiment.removeCondition', { name: c.name })} onClick={() => edit.apply([{ op: 'remove_condition', id: c.id }])}>
                      {t('experiment.remove')}
                    </Button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <form className="exp-add" onSubmit={add} aria-label={t('experiment.addLabel')}>
        <label htmlFor={ids.name} className="field-label">
          {t('experiment.cols.condition')}
        </label>
        <input id={ids.name} className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        <label htmlFor={ids.compound} className="field-label">
          {t('experiment.cols.compound')}
        </label>
        <input id={ids.compound} className="input" value={compound} maxLength={80} onChange={(e) => setCompound(e.target.value)} />
        <label htmlFor={ids.conc} className="field-label">
          {t('experiment.cols.concentration')}
        </label>
        <input id={ids.conc} className="input mono num-input" inputMode="decimal" value={concentration} aria-invalid={!concOk || undefined} onChange={(e) => setConcentration(e.target.value)} />
        <label htmlFor={ids.unit} className="field-label">
          {t('experiment.unit')}
        </label>
        <input id={ids.unit} className="input mono unit-input" value={unit} maxLength={16} onChange={(e) => setUnit(e.target.value)} />
        <Button type="submit" icon={<Plus size={13} aria-hidden="true" />} disabledReason={!name.trim() ? t('experiment.nameNeeded') : !concOk ? t('experiment.concInvalid') : undefined}>
          {t('experiment.addCondition')}
        </Button>
      </form>
    </Panel>
  );
}

// ----------------------------------------------------------------------------- import and analysis

function ImportPanel({ doc, edit }: { doc: Experiment; edit: EditApi }) {
  const { t } = useTranslation();
  const fixture = usePlateFixture();
  const status = useStatus();
  const preview = useImportPreview();
  const analyze = useAnalyzeExperiment();
  const batch = useBatch(doc.analysis.batch_id ?? null);
  const [folder, setFolder] = useState<string | null>(null);
  const [pattern, setPattern] = useState('');
  const firstRef = doc.images[0]?.ref ?? null;
  const meta = useMetadata(firstRef);
  const [nuclear, setNuclear] = useState<number | null>(null);
  const [marker, setMarker] = useState<number | null | undefined>(undefined);
  const [pickedEngine, setEngine] = useState<EngineName | null>(null);
  const engine = pickedEngine ?? doc.analysis.params.engine;
  const ids = { folder: useId(), pattern: useId(), nuclear: useId(), marker: useId(), engine: useId() };
  const folderValue = folder ?? (fixture.data?.ready ? fixture.data.plate_folder : '');
  const result: PlateImportPreview | undefined = preview.data && preview.data.folder === folderValue ? preview.data : undefined;
  const channels = meta.data?.channels ?? [];
  const nuclearValue = nuclear ?? doc.analysis.nuclear_channel;
  const markerValue = marker === undefined ? (doc.analysis.marker_channel ?? null) : marker;
  const available = (status.data?.engines ?? []).filter((e) => e.available).map((e) => e.name as EngineName);
  const info = batch.data && batch.data.batch_id === doc.analysis.batch_id ? batch.data : undefined;
  const running = info !== undefined && !TERMINAL.has(info.state);
  const progress = info ? Math.round((100 * (info.counts.succeeded + info.counts.failed + info.counts.cancelled)) / Math.max(1, info.counts.total)) : 0;

  const runPreview = (e: FormEvent) => {
    e.preventDefault();
    if (!folderValue.trim()) return;
    preview.mutate({ id: doc.experiment_id, body: { folder: folderValue.trim(), pattern: pattern.trim() || null } });
  };
  const confirm = () => {
    if (!result) return;
    const images = result.items
      .filter((i) => i.well)
      .map((i) => ({ well: i.well as string, ref: i.ref, field: i.field ?? 1, source: i.source ?? ('manual' as const) }));
    edit.apply([{ op: 'set_images', images }]);
  };
  const start = () => {
    analyze.mutate({
      id: doc.experiment_id,
      body: {
        expected_revision: doc.revision,
        nuclear_channel: nuclearValue,
        marker_channel: markerValue,
        params: { engine },
      },
    });
  };
  const mappedNow = doc.images.length;
  // the preview is already the stored mapping: nothing left to confirm
  const confirmed =
    result !== undefined &&
    sameImages(
      doc.images,
      result.items.filter((i) => i.well).map((i) => ({ well: i.well as string, ref: i.ref, field: i.field ?? 1 })),
    );
  return (
    <Panel title={t('experiment.importTitle')} className="exp-import-panel" bodyClassName="exp-import-body">
      <form className="exp-import-form" onSubmit={runPreview} aria-label={t('experiment.importLabel')}>
        <label htmlFor={ids.folder} className="field-label">
          {t('experiment.folder')}
        </label>
        <input id={ids.folder} className="input mono" value={folderValue} placeholder="f5/plate" onChange={(e) => setFolder(e.target.value)} />
        <label htmlFor={ids.pattern} className="field-label">
          {t('experiment.pattern')}
        </label>
        <input id={ids.pattern} className="input mono" value={pattern} placeholder={t('experiment.patternPlaceholder')} onChange={(e) => setPattern(e.target.value)} />
        <Button type="submit" icon={<FolderOpen size={13} aria-hidden="true" />} disabledReason={!folderValue.trim() ? t('experiment.folderNeeded') : preview.isPending ? t('experiment.reading') : undefined}>
          {t('experiment.preview')}
        </Button>
      </form>
      {!fixture.data?.ready && fixture.data ? <p className="muted small">{t('experiment.fixtureHint', { command: fixture.data.fetch_command })}</p> : null}
      {preview.error ? <ErrorNote error={toErrorPayload(preview.error)} compact /> : null}
      {result ? (
        <div className="exp-preview">
          <p className="exp-check">
            <CheckCircle2 size={13} aria-hidden="true" className="tone-green" /> {t('experiment.filesDetected', { count: result.items.length, mapped: result.mapped })}
          </p>
          <p className="small">
            {result.metadata_source ? t('experiment.metadataSource', { source: result.metadata_source }) : t('experiment.fromNames')}
            <span className="muted"> · {Object.entries(result.formats).map(([f, n]) => `${f} ${n}`).join(', ')}</span>
          </p>
          <ul className="exp-files" aria-label={t('experiment.filesLabel')}>
            {result.items.slice(0, 6).map((item) => (
              <li key={item.ref} className="mono small" title={item.reason ?? item.ref}>
                <span className={item.well ? '' : 'tone-amber'}>{item.well ?? '—'}</span> {item.name}
                {item.reason ? <span className="muted"> · {item.reason}</span> : null}
              </li>
            ))}
            {result.items.length > 6 ? <li className="muted small">{t('experiment.moreFiles', { count: result.items.length - 6 })}</li> : null}
          </ul>
          <Button variant="primary" onClick={confirm} disabledReason={result.mapped === 0 ? t('experiment.nothingMapped') : confirmed ? t('experiment.mappingConfirmed') : edit.pending ? t('experiment.saving') : undefined}>
            {t('experiment.confirmMapping', { count: result.mapped })}
          </Button>
        </div>
      ) : (
        <p className="small muted">{mappedNow ? t('experiment.mappedNow', { count: mappedNow }) : t('experiment.noImages')}</p>
      )}
      <div className="exp-analyze">
        <label htmlFor={ids.nuclear} className="field-label">
          {t('experiment.nuclear')}
        </label>
        <select id={ids.nuclear} className="select" value={nuclearValue} onChange={(e) => setNuclear(Number(e.target.value))}>
          {(channels.length ? channels : [{ index: nuclearValue, name: null }]).map((c) => (
            <option key={c.index} value={c.index}>
              {c.index}: {c.name ?? t('experiment.channel')}
            </option>
          ))}
        </select>
        <label htmlFor={ids.marker} className="field-label">
          {t('experiment.marker')}
        </label>
        <select id={ids.marker} className="select" value={markerValue ?? ''} onChange={(e) => setMarker(e.target.value === '' ? null : Number(e.target.value))}>
          <option value="">{t('experiment.noMarker')}</option>
          {channels.map((c) => (
            <option key={c.index} value={c.index} disabled={c.index === nuclearValue}>
              {c.index}: {c.name ?? t('experiment.channel')}
            </option>
          ))}
        </select>
        <label htmlFor={ids.engine} className="field-label">
          {t('experiment.engine')}
        </label>
        <select id={ids.engine} className="select" value={engine} onChange={(e) => setEngine(e.target.value as EngineName)}>
          {(['cellpose', 'bioimageio', 'baseline'] as const).map((name) => (
            <option key={name} value={name} disabled={available.length > 0 && !available.includes(name)}>
              {t(`engines.${name}`)}
            </option>
          ))}
        </select>
        <Button variant="primary" icon={<Play size={13} aria-hidden="true" />} onClick={start} disabledReason={doc.images.length === 0 ? t('experiment.noImages') : running ? t('experiment.analysing') : analyze.isPending ? t('experiment.starting') : undefined}>
          {t('experiment.analyse')}
        </Button>
      </div>
      {analyze.error ? <ErrorNote error={toErrorPayload(analyze.error)} compact /> : null}
      {info ? (
        <div className="exp-batch">
          <span className="small">
            {t('experiment.batchLine', { state: t(`batch.state.${info.state}`), done: info.counts.succeeded, total: info.counts.total, failed: info.counts.failed })}
          </span>
          <span className="progress" role="progressbar" aria-label={t('experiment.batchProgress')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={progress}>
            <span className={`progress-fill${running ? ' fill-running' : ''}`} style={{ width: `${progress}%` }} />
          </span>
        </div>
      ) : null}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- results and statistics

function FiguresRow({ stats }: { stats: StatsResult | undefined }) {
  const { t } = useTranslation();
  // the dark on-screen variants (same data, Studio theme, readable text); the light files are the exports
  const figures: { name: string; title: string }[] = [
    { name: 'objects', title: t('experiment.figObjects') },
    { name: 'conditions', title: t('experiment.figConditions', { metric: stats ? t(`experiment.metrics.${stats.metric}`) : '' }) },
    { name: 'dose_response', title: t('experiment.figDose') },
  ];
  const fileOf = (name: string): string | null => {
    if (!stats) return null;
    if (stats.files.screen?.includes(`screen_${name}.svg`)) return `screen_${name}.svg`;
    return stats.files.figures.includes(`${name}.svg`) ? `${name}.svg` : null;
  };
  return (
    <Panel title={t('experiment.resultsTitle')} className="exp-results-panel" bodyClassName="exp-results-body">
      {stats ? (
        figures.map((f) => (
          <figure key={f.name} className="exp-figure">
            <figcaption className="small">{f.title}</figcaption>
            {fileOf(f.name) ? <img src={urls.experimentFile(stats.files.url, fileOf(f.name) as string)} alt={f.title} loading="lazy" /> : <p className="muted small">{t('experiment.noFigure')}</p>}
          </figure>
        ))
      ) : (
        <p className="muted pad">{t('experiment.noResults')}</p>
      )}
    </Panel>
  );
}

const SIGNIFICANCE_TONE: Record<string, 'green' | 'default'> = { '***': 'green', '**': 'green', '*': 'green', ns: 'default' };

function StatsPanel({ stats, metric, onMetric, family, onFamily, loading, error }: { stats: StatsResult | undefined; metric: StatsMetric | null; onMetric: (m: StatsMetric) => void; family: TestFamily; onFamily: (f: TestFamily) => void; loading: boolean; error: unknown }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const metricId = useId();
  const familyId = useId();
  const reference = stats?.groups.find((g) => g.condition === stats.reference)?.name ?? stats?.reference ?? '';
  return (
    <Panel
      title={t('experiment.statsTitle')}
      className="exp-stats-panel"
      actions={
        <div className="exp-inline">
          <label htmlFor={metricId} className="field-label">
            {t('experiment.metric')}
          </label>
          <select id={metricId} className="select" value={metric ?? stats?.metric ?? ''} onChange={(e) => onMetric(e.target.value as StatsMetric)}>
            {(stats?.metric === 'colocalization' || metric === 'colocalization'
              ? [...STATS_METRICS, 'colocalization' as const] : STATS_METRICS).map((m) => (
              <option key={m} value={m}>
                {t(`experiment.metrics.${m}`)}
              </option>
            ))}
          </select>
          <label htmlFor={familyId} className="field-label">
            {t('experiment.test')}
          </label>
          <select id={familyId} className="select" value={family} onChange={(e) => onFamily(e.target.value as TestFamily)}>
            {TEST_FAMILIES.map((f) => (
              <option key={f} value={f}>
                {t(`experiment.families.${f}`)}
              </option>
            ))}
          </select>
        </div>
      }
    >
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
      {loading && !stats ? <p className="muted pad">{t('experiment.computing')}</p> : null}
      {stats ? (
        <>
          <div className="exp-scroll" tabIndex={0} role="group" aria-label={t('experiment.statsTitle')}>
            <table className="dtable exp-stats-table">
              <thead>
                <tr>
                  <th scope="col">{t('experiment.cols.comparison', { reference })}</th>
                  <th scope="col" className="num">
                    {t('experiment.cols.nWells')}
                  </th>
                  <th scope="col" className="num">
                    {t('experiment.cols.medianDiff')}
                  </th>
                  <th scope="col" className="num">
                    {t('experiment.cols.cliff')}
                  </th>
                  <th scope="col" className="num">
                    {t('experiment.cols.pAdj')}
                  </th>
                  <th scope="col">{t('experiment.cols.verdict')}</th>
                </tr>
              </thead>
              <tbody>
                {stats.comparisons.map((c) => (
                  <tr key={c.condition}>
                    <td>{t('experiment.vs', { name: c.name, reference })}</td>
                    <td className="mono num">{t('experiment.nVs', { n: c.n, ref: c.n_reference })}</td>
                    <td className="mono num">{formatNumber(c.median_difference, lang, 3)}</td>
                    <td className="mono num">
                      {formatNumber(c.cliffs_delta, lang, 2)} ({t(`experiment.magnitude.${c.magnitude}`)})
                    </td>
                    <td className="mono num">{formatP(c.p_adjusted, lang)}</td>
                    <td>
                      <Chip tone={SIGNIFICANCE_TONE[c.significance] ?? 'default'}>{c.significance}</Chip>
                    </td>
                  </tr>
                ))}
                {stats.groups
                  .filter((g) => !g.tested && g.n_wells > 0)
                  .map((g) => (
                    <tr key={g.condition} className="unavailable">
                      <td>{g.name}</td>
                      <td className="mono num">{g.n_wells}</td>
                      <td colSpan={4} className="small">
                        {g.reason}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <div className="exp-stats-foot small">
            <p className="exp-note">
              <AlertTriangle size={12} aria-hidden="true" /> {t('experiment.unitNote')}
            </p>
            {stats.omnibus ? (
              <p>
                {t(`experiment.omnibus.${stats.omnibus.test}`, {
                  statistic: formatNumber(stats.omnibus.statistic, lang, 2),
                  df: formatNumber(stats.omnibus.df1, lang, 2),
                  df2: stats.omnibus.df2 != null ? formatNumber(stats.omnibus.df2, lang, 1) : '',
                  p: formatP(stats.omnibus.p_value, lang),
                  groups: stats.omnibus.groups,
                })}
                {' · '}
                {t(`experiment.correction.${stats.correction}`)}
              </p>
            ) : null}
            {stats.dose_response.map((fit) => (
              <p key={fit.compound}>
                {fit.ic50 != null && fit.ci_low != null && fit.ci_high != null
                  ? t('experiment.ic50', {
                      compound: fit.compound,
                      ic50: formatSignificant(fit.ic50, lang),
                      low: formatSignificant(fit.ci_low, lang),
                      high: formatSignificant(fit.ci_high, lang),
                      unit: fit.unit ?? '',
                      hill: formatNumber(fit.hill ?? null, lang, 2),
                      r2: formatNumber(fit.r_squared ?? null, lang, 3),
                    })
                  : t('experiment.noIc50', { compound: fit.compound, message: fit.message ?? '' })}
              </p>
            ))}
          </div>
        </>
      ) : null}
    </Panel>
  );
}

function HeatmapPanel({ doc, table, metric, selection, onToggle }: { doc: Experiment; table: WellTable | undefined; metric: StatsMetric; selection: string[]; onToggle: (well: string) => void }) {
  const { t, i18n } = useTranslation();
  const [rows, cols] = PLATE_SHAPES[doc.plate_format];
  const byWell = useMemo(() => new Map((table?.rows ?? []).map((r) => [r.well, r])), [table]);
  const range = useMemo(() => valueRange((table?.rows ?? []).filter((r) => !r.excluded).map((r) => metricValue(r, metric))), [table, metric]);
  const label = t(`experiment.metrics.${metric}`);
  const [focusWell, setFocusWell] = useState('A01');
  const gridRef = useRef<HTMLDivElement>(null);
  const onKey = (e: ReactKeyboardEvent, well: string) => {
    const next = moveWell(well, e.key, e.ctrlKey || e.metaKey, doc.plate_format);
    if (next === null) return;
    e.preventDefault();
    setFocusWell(next);
    gridRef.current?.querySelector<HTMLButtonElement>(`[data-well="${next}"]`)?.focus();
  };
  return (
    <Panel title={t('experiment.heatmapTitle')} className="exp-heatmap-panel">
      {table && range ? (
        <div className="heatmap-wrap">
          <div ref={gridRef} className={`heatmap heatmap-${doc.plate_format}`} role="grid" aria-label={t('experiment.heatmapLabel', { metric: label })}>
            <div role="row" className="heat-row">
              <span role="columnheader" className="plate-corner" />
              {Array.from({ length: cols }, (_, c) => (
                <span key={c} role="columnheader" className="plate-head">
                  {c + 1}
                </span>
              ))}
            </div>
            {Array.from({ length: rows }, (_, r) => (
              <div key={r} role="row" className="heat-row">
                <span role="rowheader" className="plate-head">
                  {rowLetter(r)}
                </span>
                {Array.from({ length: cols }, (_, c) => {
                  const well = wellId(r, c);
                  const row = byWell.get(well);
                  const value = row ? metricValue(row, metric) : null;
                  const color = value === null ? undefined : heatColor((value - range[0]) / (range[1] - range[0]));
                  const text = `${well}: ${value === null ? '—' : formatNumber(value, i18n.language, 3)}${row?.excluded ? ` (${t('experiment.excludedBecause', { reason: row.exclusion_reason ?? '' })})` : ''}`;
                  return (
                    <span key={c} role="gridcell" className="heat-cell-wrap">
                      <button
                        type="button"
                        className={`heat-cell${row?.excluded ? ' heat-excluded' : ''}${value === null ? ' heat-empty' : ''}${selection.includes(well) ? ' well-selected' : ''}`}
                        style={color ? { background: color } : undefined}
                        aria-label={text}
                        title={text}
                        data-well={well}
                        tabIndex={well === focusWell ? 0 : -1}
                        onFocus={() => setFocusWell(well)}
                        onKeyDown={(e) => onKey(e, well)}
                        onClick={() => onToggle(well)}
                      />
                    </span>
                  );
                })}
              </div>
            ))}
          </div>
          <div className="heat-legend" aria-hidden="true">
            <span className="small">{label}</span>
            <span className="mono small">{formatNumber(range[1], i18n.language, 3)}</span>
            <span className="heat-ramp" />
            <span className="mono small">{formatNumber(range[0], i18n.language, 3)}</span>
          </div>
        </div>
      ) : (
        <p className="muted pad">{t('experiment.noResults')}</p>
      )}
    </Panel>
  );
}

function Sparkline({ values, flagged }: { values: { well: string; value: number | null }[]; flagged: Set<string> }) {
  const finite = values.filter((v) => v.value !== null) as { well: string; value: number }[];
  if (finite.length < 2) return <svg className="spark" viewBox="0 0 200 36" aria-hidden="true" />;
  const lo = Math.min(...finite.map((v) => v.value));
  const hi = Math.max(...finite.map((v) => v.value));
  const span = hi - lo || 1;
  const points = finite.map((v, i) => [4 + (192 * i) / (finite.length - 1), 32 - (28 * (v.value - lo)) / span] as const);
  return (
    <svg className="spark" viewBox="0 0 200 36" aria-hidden="true">
      <polyline points={points.map((p) => p.join(',')).join(' ')} fill="none" stroke="currentColor" strokeWidth="1.2" />
      {points.map((p, i) => (
        <circle key={finite[i]?.well} cx={p[0]} cy={p[1]} r={flagged.has(finite[i]?.well ?? '') ? 2.6 : 1.3} className={flagged.has(finite[i]?.well ?? '') ? 'spark-flag' : undefined} />
      ))}
    </svg>
  );
}

function QcPanel({ doc, stats, table }: { doc: Experiment; stats: StatsResult | undefined; table: WellTable | undefined }) {
  const { t } = useTranslation();
  const rows = table?.rows ?? [];
  const series = (check: QcCheck) =>
    rows.map((r) => ({
      well: r.well,
      value: check.id === 'focus' ? (r.focus ?? null) : check.id === 'count_outliers' ? (r.count ?? null) : stats ? metricValue(r, stats.metric) : null,
    }));
  return (
    <Panel title={t('experiment.qcTitle')} className="exp-qc-panel" bodyClassName="exp-qc-body">
      {stats ? (
        stats.qc.map((check) => (
          <div key={check.id} className={`qc-check qc-${check.id}`}>
            <div className="qc-check-head">
              <span className="small">{t(`experiment.qc.${check.id}`)}</span>
              <Chip tone={check.status === 'pass' ? 'green' : check.status === 'warn' ? 'amber' : 'default'} icon={check.status === 'pass' ? <CheckCircle2 size={11} aria-hidden="true" /> : <AlertTriangle size={11} aria-hidden="true" />}>
                {t(`experiment.qcStatus.${check.status}`)}
              </Chip>
            </div>
            <Sparkline values={series(check)} flagged={new Set(check.wells)} />
            <p className="small muted">
              {check.detail}
              {check.wells.length ? ` ${t('experiment.flagged', { wells: wellList(check.wells) })}` : ''}
            </p>
          </div>
        ))
      ) : (
        <p className="muted pad">{t('experiment.noResults')}</p>
      )}
      {doc.exclusions.length ? (
        <p className="exp-excluded-banner small" role="status">
          <AlertTriangle size={12} aria-hidden="true" /> {t('experiment.excludedBanner', { count: doc.exclusions.length, list: doc.exclusions.map((e) => `${e.well} (${e.reason})`).join(', ') })}
        </p>
      ) : null}
    </Panel>
  );
}

function FilesPanel({ stats }: { stats: StatsResult | undefined }) {
  const { t } = useTranslation();
  const names = ['conditions', 'dose_response', 'heatmap', 'objects'] as const;
  return (
    <Panel title={t('experiment.figuresTitle')} className="exp-figures-panel">
      {stats ? (
        <div className="exp-thumbs">
          {names.map((n) => (
            <div key={n} className="exp-thumb">
              {stats.files.figures.includes(`${n}.svg`) ? <img src={urls.experimentFile(stats.files.url, `${n}.svg`)} alt={t(`experiment.figureNames.${n}`)} loading="lazy" /> : null}
              <span className="small">{t(`experiment.figureNames.${n}`)}</span>
              <span className="exp-thumb-links">
                <a className="btn btn-default btn-xs" href={urls.experimentFile(stats.files.url, `${n}.svg`, true)} download aria-label={t('experiment.downloadSvg', { name: t(`experiment.figureNames.${n}`) })}>
                  <Download size={11} aria-hidden="true" />
                  <span>SVG</span>
                </a>
                <a className="btn btn-default btn-xs" href={urls.experimentFile(stats.files.url, `${n}.png`, true)} download aria-label={t('experiment.downloadPng', { name: t(`experiment.figureNames.${n}`) })}>
                  <Download size={11} aria-hidden="true" />
                  <span>{t('experiment.png300')}</span>
                </a>
              </span>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted pad">{t('experiment.noResults')}</p>
      )}
    </Panel>
  );
}

function MethodsPanel({ stats }: { stats: StatsResult | undefined }) {
  const { t } = useTranslation();
  return (
    <Panel title={t('experiment.methodsTitle')} className="exp-methods-panel" actions={stats ? <CopyButton text={stats.methods_text} label={t('experiment.copyMethods')} /> : undefined}>
      {stats ? <p className="exp-methods small">{stats.methods_text}</p> : <p className="muted pad">{t('experiment.noResults')}</p>}
    </Panel>
  );
}

function ExportPanel({ doc, stats }: { doc: Experiment; stats: StatsResult | undefined }) {
  const { t } = useTranslation();
  const files: { name: string; label: string }[] = [
    { name: 'objects.csv', label: t('experiment.exports.objects') },
    { name: 'per_well.csv', label: t('experiment.exports.perWell') },
    { name: 'tidy.csv', label: t('experiment.exports.tidy') },
    { name: 'methods.txt', label: t('experiment.exports.methods') },
  ];
  return (
    <Panel title={t('experiment.exportTitle')} className="exp-export-panel" bodyClassName="exp-export-body">
      {stats
        ? files.map((f) => (
            <a key={f.name} className="btn btn-default" href={urls.experimentFile(stats.files.url, f.name, true)} download>
              <Download size={13} aria-hidden="true" />
              <span>{f.label}</span>
            </a>
          ))
        : null}
      <a className="btn btn-default" href={urls.experimentLayoutCsv(doc.experiment_id)} download>
        <Download size={13} aria-hidden="true" />
        <span>{t('experiment.exports.layout')}</span>
      </a>
      {!stats ? <p className="muted small">{t('experiment.noResults')}</p> : null}
    </Panel>
  );
}

const SAMPLE_COLUMNS = ['label', 'area_px', 'centroid_x_px', 'centroid_y_px', 'touches_border'] as const;

/** The run's overlay cropped around its median-size nucleus (about four nuclear diameters wide). */
function SampleCrop({ runId, alt }: { runId: string; alt: string }) {
  const run = useRun(runId);
  const objects = useMeasurements(runId, { columns: SAMPLE_COLUMNS, limit: 500 });
  const shape = run.data?.input.shape;
  const page = objects.data && objects.data.run_id === runId ? objects.data : undefined;
  const nucleus = page ? representativeObject(page.columns, page.rows) : null;
  if (!shape || !nucleus) return <span className="exp-sample-empty muted small">…</span>;
  const [height, width] = shape;
  const crop = cropBackground(nucleus.x, nucleus.y, Math.max(48, 4 * nucleus.diameter), width, height);
  return (
    <span
      className="exp-sample-crop"
      role="img"
      aria-label={alt}
      title={alt}
      style={{ backgroundImage: `url("${urls.artifact(runId, 'overlay.png')}")`, backgroundSize: crop.size, backgroundPosition: crop.position }}
    />
  );
}

function GalleryPanel({ doc, table }: { doc: Experiment; table: WellTable | undefined }) {
  const { t } = useTranslation();
  const picks = galleryConditions(doc);
  const rows = table?.rows ?? [];
  return (
    <Panel title={t('experiment.galleryTitle')} className="exp-gallery-panel" bodyClassName="exp-gallery-body">
      {table
        ? picks.map((c) => {
            const row = rows.find((r) => r.condition === c.id && !r.excluded && r.run_ids.length > 0);
            const run = row?.run_ids[0];
            return (
              <figure key={c.id} className="exp-sample">
                {run ? <SampleCrop runId={run} alt={t('experiment.sampleAlt', { name: c.name, well: row?.well ?? '' })} /> : <span className="exp-sample-empty muted small">—</span>}
                <figcaption className="small">
                  <span className="legend-dot" style={{ background: c.color }} aria-hidden="true" /> {c.name}
                  {row ? <span className="muted mono"> · {row.well}</span> : null}
                </figcaption>
              </figure>
            );
          })
        : <p className="muted pad">{t('experiment.noResults')}</p>}
    </Panel>
  );
}

// ----------------------------------------------------------------------------- tab

export function ExperimentTab() {
  const { t } = useTranslation();
  const client = useQueryClient();
  const list = useExperiments();
  const [picked, setPicked] = useState<string | null>(null);
  const experimentId = picked ?? list.data?.[0]?.experiment_id ?? null;
  const experiment = useExperiment(experimentId);
  const doc = experiment.data && experiment.data.experiment_id === experimentId ? experiment.data : undefined;
  const remote = useRemoteRevision(experimentId);
  const editMutation = useEditExperiment();
  const [conflict, setConflict] = useState<{ revision: number | null } | null>(null);
  const [undo, setUndo] = useState<UndoStack>({ experimentId: null, revisions: [] });
  const [mode, setMode] = useState<Mode>('paint');
  const [selection, setSelection] = useState<string[]>([]);
  const [metric, setMetric] = useState<StatsMetric | null>(null);
  const [family, setFamily] = useState<TestFamily>('kruskal_dunn');
  const batch = useBatch(doc?.analysis.batch_id ?? null);
  const info = batch.data && batch.data.batch_id === doc?.analysis.batch_id ? batch.data : undefined;
  const done = info && TERMINAL.has(info.state) ? info.counts.succeeded : 0;
  const wells = useExperimentWells(doc, done);
  const stats = useExperimentStats(doc, done, metric, family);
  const table = wells.data && wells.data.experiment_id === doc?.experiment_id ? wells.data : undefined;
  const result = stats.data && stats.data.experiment_id === doc?.experiment_id ? stats.data : undefined;
  const shownMetric = metric ?? result?.metric ?? 'count';

  const reload = () => {
    if (!experimentId) return;
    setConflict(null);
    setUndo({ experimentId: null, revisions: [] });
    client.setQueryData(qk.experimentRemote(experimentId), null);
    void client.invalidateQueries({ queryKey: qk.experiment(experimentId) });
  };

  const edit: EditApi = {
    pending: editMutation.isPending,
    apply: (ops, after) => {
      if (!doc) return;
      const replaced = doc.revision;
      editMutation.mutate(
        { doc, ops },
        {
          onSuccess: (next) => {
            if (next.revision !== replaced) setUndo((s) => pushUndo(s, next.experiment_id, replaced));
            after?.();
          },
          onError: (error) => {
            if (error instanceof ApiError && error.code === 'REVISION_CONFLICT') setConflict({ revision: remote.data ?? null });
          },
        },
      );
    },
  };

  const onUndo = () => {
    if (!doc) return;
    const { revision, stack } = popUndo(undo, doc.experiment_id);
    if (revision === null) return;
    editMutation.mutate(
      { doc, ops: [{ op: 'restore', revision }] },
      {
        onSuccess: () => setUndo(stack),
        onError: (error) => {
          if (error instanceof ApiError && error.code === 'REVISION_CONFLICT') setConflict({ revision: remote.data ?? null });
        },
      },
    );
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT')) return;
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        onUndo();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const remoteNewer = doc && remote.data != null && remote.data > doc.revision;
  const editError = editMutation.error && !(editMutation.error instanceof ApiError && editMutation.error.code === 'REVISION_CONFLICT') ? editMutation.error : null;
  const toggleSelection = (well: string) => {
    setMode('exclude');
    setSelection((s) => (s.includes(well) ? s.filter((w) => w !== well) : [...s, well]));
  };

  return (
    <div className="exp-page">
      <ExperimentBar doc={doc} selected={experimentId} onSelect={(id) => { setPicked(id); setSelection([]); }} canUndo={Boolean(doc && undo.experimentId === doc.experiment_id && undo.revisions.length)} onUndo={onUndo} edit={edit} />
      {conflict || remoteNewer ? (
        <div className="banner banner-amber exp-conflict" role="alert">
          <span>{conflict ? t('experiment.conflict') : t('experiment.remoteChanged', { revision: remote.data })}</span>
          <Button icon={<RefreshCw size={13} aria-hidden="true" />} onClick={reload}>
            {t('experiment.reload')}
          </Button>
        </div>
      ) : null}
      {editError ? <ErrorNote error={toErrorPayload(editError)} compact /> : null}
      {list.error ? <ErrorNote error={toErrorPayload(list.error)} compact /> : null}
      {experiment.error ? <ErrorNote error={toErrorPayload(experiment.error)} compact /> : null}
      {!doc ? (
        <p className="muted pad">{list.data && list.data.length === 0 ? t('experiment.emptyHint') : t('experiment.loading')}</p>
      ) : (
        <div className="exp-grid">
          <PlatePanel doc={doc} edit={edit} mode={mode} onMode={setMode} selection={selection} onSelection={setSelection} />
          <ImportPanel doc={doc} edit={edit} />
          <ConditionsPanel doc={doc} edit={edit} table={table} />
          <QcPanel doc={doc} stats={result} table={table} />
          <FiguresRow stats={result} />
          <StatsPanel stats={result} metric={metric} onMetric={setMetric} family={family} onFamily={setFamily} loading={stats.isFetching} error={stats.error} />
          <HeatmapPanel doc={doc} table={table} metric={shownMetric} selection={selection} onToggle={toggleSelection} />
          {table ? <ClassFractionsPanel conditions={doc.conditions} wells={table.rows} /> : null}
          <FilesPanel stats={result} />
          <MethodsPanel stats={result} />
          <ExportPanel doc={doc} stats={result} />
          <GalleryPanel doc={doc} table={table} />
        </div>
      )}
      <p className="muted small exp-hint">
        <Copy size={11} aria-hidden="true" /> {t('experiment.cliHint')}
      </p>
    </div>
  );
}

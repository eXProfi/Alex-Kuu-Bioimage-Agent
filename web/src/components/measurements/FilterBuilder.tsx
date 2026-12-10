/**
 * Filter panel of the Measurements tab: a builder of `column op value` rows
 * joined by AND, a text mode for the same `bia.filter/1` grammar with live
 * server validation (the offending clause is marked inline), and the saved
 * filters of the run. Both modes produce canonical filter text; applying it
 * sets the shared table filter that the Images tab, the table and the charts
 * use.
 */

import { Bookmark, Check, Funnel, Plus, Trash2, X } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useDeleteFilter, useFilterCheck, useSavedFilters, useSaveFilter } from '../../api/queries';
import { BUILDER_OPS, MAX_CLAUSES, parseFilter } from '../../lib/filterText';
import { formatNumber } from '../../lib/format';
import { availableColumns, type BuilderRow, filterFromRows, isBuilderOp, newBuilderRow, rowsFromFilter, splitAtSpan } from '../../lib/measureTable';
import { Button, ErrorNote, IconButton } from '../ui';
import { filterIssueText } from './filterIssue';

const CHECK_DELAY_MS = 250;

/** Whether `text` (non-blank) cannot be shown as builder rows, so the panel opens it as text with its error. */
function needsText(text: string, unitsAvailable: boolean): boolean {
  return text.trim() !== '' && !parseFilter(text, { unitsAvailable }).ok;
}

/** A saved-filter name must be one URL path segment (the server rejects the rest with field `name`). */
function badSaveName(name: string): boolean {
  return /[/\\]/.test(name) || name === '.' || name === '..';
}

function useDebounced(value: string, delay: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

interface FilterBuilderProps {
  runId: string;
  unitsAvailable: boolean;
  /** The applied filter (shared table state). */
  applied: string;
  onApply: (text: string) => void;
  defaultColumn: string;
}

export function FilterBuilder({ runId, unitsAvailable, applied, onApply, defaultColumn }: FilterBuilderProps) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [mode, setMode] = useState<'builder' | 'text'>(() => (needsText(applied, unitsAvailable) ? 'text' : 'builder'));
  const [rows, setRows] = useState<BuilderRow[]>(() => rowsFromFilter(applied, unitsAvailable));
  const [text, setText] = useState(applied);
  const [seenApplied, setSeenApplied] = useState(applied);
  const [touched, setTouched] = useState(false);
  if (seenApplied !== applied) {
    // The applied filter changed elsewhere (brushing, a saved filter, the Images tab): show it.
    setSeenApplied(applied);
    setRows(rowsFromFilter(applied, unitsAvailable));
    setText(applied);
    setTouched(false);
    // A filter the builder cannot show (e.g. µm clauses after switching to a run without pixel size): show its error.
    if (needsText(applied, unitsAvailable)) setMode('text');
  }
  // The row added by "Add condition": its column select takes focus when it mounts.
  const focusRowId = useRef<number | null>(null);

  const built = useMemo(() => filterFromRows(rows), [rows]);
  const draft = mode === 'builder' ? (built.ok ? built.text : null) : text;
  const debounced = useDebounced(draft ?? '', CHECK_DELAY_MS);
  const settled = draft !== null && debounced === draft;
  const check = useFilterCheck(runId, debounced, draft !== null);
  const result = check.data && check.data.run_id === runId ? check.data : undefined;
  const valid = settled && result?.ok === true && !check.isPlaceholderData;
  const dirty = draft !== null && draft.trim() !== applied.trim();
  const columns = availableColumns(unitsAvailable);
  const textId = useId();
  const statusId = useId();

  const apply = () => {
    if (draft === null) {
      setTouched(true);
      return;
    }
    if (valid && result) {
      onApply(result.filter ?? '');
      return;
    }
    // Still checking: the client parser follows the same grammar; the server validates every request anyway.
    const local = parseFilter(draft, { unitsAvailable });
    if (local.ok) onApply(local.normalized);
  };

  const clear = () => {
    setRows([]);
    setText('');
    setTouched(false);
    onApply('');
  };

  const textParses = parseFilter(text, { unitsAvailable }).ok;
  const switchMode = (next: 'builder' | 'text') => {
    if (next === mode) return;
    // The builder cannot show unreadable text; keep the draft (the toggle is aria-disabled, which does not block clicks).
    if (next === 'builder' && !textParses) return;
    if (next === 'text') setText(built.ok ? built.text : text);
    else setRows(rowsFromFilter(text, unitsAvailable));
    setMode(next);
  };
  const addRow = () => {
    const row = newBuilderRow(rows.at(-1)?.column ?? defaultColumn);
    focusRowId.current = row.id;
    setRows((rs) => [...rs, row]);
  };

  // A rejected draft: the client parser gives the localised message; the server's text is the fallback.
  const rejected = settled && result && !result.ok && result.error ? result.error : null;
  const rejectedText = (() => {
    if (!rejected) return null;
    const local = parseFilter(debounced, { unitsAvailable });
    if (!local.ok) return filterIssueText(t, local.issue);
    return rejected.code === 'UNITS_UNAVAILABLE' ? t('measureTab.unitsError', { message: rejected.message }) : rejected.message;
  })();

  const status = (() => {
    if (draft === null) return touched ? <span className="field-error inline">{t('measureTab.invalidRows')}</span> : null;
    if (!settled || check.isFetching) return <span className="muted">{t('measureTab.checking')}</span>;
    if (check.error) return <ErrorNote error={toErrorPayload(check.error)} compact />;
    if (!result) return null;
    if (result.ok) {
      return (
        <span className="filter-ok">
          <Check size={14} aria-hidden="true" />
          {t('measureTab.matches', { matched: formatNumber(result.matched ?? 0, lang), total: formatNumber(result.total, lang) })}
          {dirty ? <span className="muted"> · {t('measureTab.unapplied')}</span> : null}
        </span>
      );
    }
    // Text mode shows the message under the input; the builder shows it here.
    return mode === 'builder' && rejectedText ? (
      <span className="field-error inline" role="alert">
        {rejectedText}
      </span>
    ) : null;
  })();

  const parts = mode === 'text' && settled && result && !result.ok ? splitAtSpan(debounced, result.span) : null;

  return (
    <div className="fbuilder">
      <div className="fbuilder-bar">
        <div className="seg-toggle" role="group" aria-label={t('measureTab.modeLabel')}>
          <button type="button" className="btn btn-xs toggle" aria-pressed={mode === 'builder'} onClick={() => switchMode('builder')} aria-disabled={mode === 'text' && !textParses ? true : undefined} title={mode === 'text' && !textParses ? t('measureTab.builderNeedsValid') : undefined}>
            {t('measureTab.builderMode')}
          </button>
          <button type="button" className="btn btn-xs toggle" aria-pressed={mode === 'text'} onClick={() => switchMode('text')}>
            {t('measureTab.textMode')}
          </button>
        </div>
        <SavedFilters runId={runId} applied={applied} onApply={onApply} />
      </div>

      {/* The saved-filter bar stays outside this form, so Enter in its name field saves instead of applying. */}
      <form
        className="fbuilder-form"
        aria-label={t('measureTab.filterTitle')}
        onSubmit={(e) => {
          e.preventDefault();
          apply();
        }}
      >
        {mode === 'builder' ? (
          <div className="fbuilder-rows" role="group" aria-label={t('measureTab.conditions')}>
            {rows.length === 0 ? <p className="muted small">{t('measureTab.noConditions')}</p> : null}
            {rows.map((row, i) => {
              const invalid = !built.ok && built.invalid.includes(row.id) && (touched || row.value !== '');
              const update = (patch: Partial<BuilderRow>) => setRows((rs) => rs.map((r) => (r.id === row.id ? { ...r, ...patch } : r)));
              const n = i + 1;
              return (
                <div key={row.id} className="fbuilder-row">
                  <span className="fbuilder-and mono" aria-hidden="true">
                    {i === 0 ? t('measureTab.where') : 'AND'}
                  </span>
                  <select
                    ref={(el) => {
                      if (el && focusRowId.current === row.id) {
                        focusRowId.current = null;
                        el.focus();
                      }
                    }}
                    className="select mono"
                    aria-label={t('measureTab.columnN', { n })}
                    value={row.column}
                    onChange={(e) => update({ column: e.target.value })}
                  >
                    {columns.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <select
                    className="select mono fbuilder-op"
                    aria-label={t('measureTab.operatorN', { n })}
                    value={row.op}
                    onChange={(e) => {
                      if (isBuilderOp(e.target.value)) update({ op: e.target.value });
                    }}
                  >
                    {BUILDER_OPS.map((op) => (
                      <option key={op} value={op}>
                        {op}
                      </option>
                    ))}
                  </select>
                  <input
                    className="input mono fbuilder-value"
                    aria-label={t('measureTab.valueN', { n })}
                    inputMode="decimal"
                    spellCheck={false}
                    autoComplete="off"
                    value={row.value}
                    placeholder="0"
                    aria-invalid={invalid || undefined}
                    onChange={(e) => update({ value: e.target.value })}
                  />
                  <IconButton label={t('measureTab.removeN', { n })} icon={<X size={14} aria-hidden="true" />} onClick={() => setRows((rs) => rs.filter((r) => r.id !== row.id))} />
                  {invalid ? <span className="field-error inline">{t('measureTab.invalidNumber')}</span> : null}
                </div>
              );
            })}
            <div className="fbuilder-actions">
              <Button
                variant="ghost"
                className="btn-xs"
                icon={<Plus size={14} aria-hidden="true" />}
                disabledReason={rows.length >= MAX_CLAUSES ? t('measureTab.maxConditions', { max: MAX_CLAUSES }) : null}
                onClick={addRow}
              >
                {t('measureTab.addCondition')}
              </Button>
            </div>
            <div className="fbuilder-preview">
              <span className="field-label">{t('measureTab.generated')}</span>
              <code className="mono">{built.ok ? built.text || '—' : '—'}</code>
            </div>
          </div>
        ) : (
          <div className="fbuilder-text">
            <label htmlFor={textId} className="field-label">
              {t('measureTab.textLabel')}
            </label>
            <input
              id={textId}
              className="input mono"
              value={text}
              spellCheck={false}
              autoComplete="off"
              placeholder={t('measurements.filterPlaceholder')}
              aria-invalid={result && settled && !result.ok ? true : undefined}
              aria-describedby={statusId}
              onChange={(e) => setText(e.target.value)}
            />
            {parts ? (
              <div className="fbuilder-mark mono" aria-hidden="true">
                {parts[0]}
                <mark>{parts[1] || ' '}</mark>
                {parts[2]}
              </div>
            ) : null}
            {rejectedText ? (
              <p className="field-error inline" role="alert">
                {rejectedText}
              </p>
            ) : null}
            <p className="muted small">{t('measurements.filterHelp')}</p>
          </div>
        )}

        <div className="fbuilder-footer">
          <div id={statusId} className="fbuilder-status" aria-live="polite">
            {status}
          </div>
          <Button variant="ghost" icon={<X size={14} aria-hidden="true" />} onClick={clear} disabledReason={applied === '' && (draft ?? '') === '' ? t('measureTab.nothingToClear') : null}>
            {t('measureTab.clear')}
          </Button>
          <Button type="submit" variant="primary" icon={<Funnel size={14} aria-hidden="true" />} disabledReason={draft !== null && settled && !valid && !check.isFetching ? t('measureTab.fixFirst') : null}>
            {t('measureTab.apply')}
          </Button>
        </div>
      </form>
    </div>
  );
}

function SavedFilters({ runId, applied, onApply }: { runId: string; applied: string; onApply: (text: string) => void }) {
  const { t } = useTranslation();
  const saved = useSavedFilters(runId);
  const save = useSaveFilter(runId);
  const remove = useDeleteFilter(runId);
  const [name, setName] = useState('');
  const pickId = useId();
  const nameId = useId();
  const items = saved.data?.run_id === runId ? saved.data.items : [];
  // The saved filter shown is the one equal to the applied filter (both canonical).
  const current = items.find((i) => i.filter === applied);
  const error = saved.error ?? save.error ?? remove.error;
  const trimmed = name.trim();
  const saveBlocked = applied === '' ? t('measureTab.saveEmpty') : trimmed === '' ? t('measureTab.saveNeedsName') : badSaveName(trimmed) ? t('measureTab.saveNameInvalid') : null;
  const doSave = () => {
    if (saveBlocked) return;
    save.mutate({ name: trimmed, filter: applied }, { onSuccess: () => setName('') });
  };

  return (
    <div className="saved-filters">
      <label htmlFor={pickId} className="field-label">
        <Bookmark size={12} aria-hidden="true" /> {t('measureTab.saved')}
      </label>
      <select
        id={pickId}
        className="select"
        value={current?.name ?? ''}
        onChange={(e) => {
          const item = items.find((i) => i.name === e.target.value);
          if (item) onApply(item.filter);
        }}
      >
        <option value="">{items.length === 0 ? t('measureTab.savedNone') : t('measureTab.savedPick')}</option>
        {items.map((i) => (
          <option key={i.name} value={i.name} title={i.filter}>
            {i.name}
          </option>
        ))}
      </select>
      <IconButton
        label={current ? t('measureTab.deleteSaved', { name: current.name }) : t('measureTab.deleteSavedNone')}
        icon={<Trash2 size={14} aria-hidden="true" />}
        disabledReason={current ? null : t('measureTab.deleteSavedNone')}
        onClick={() => {
          if (current) remove.mutate(current.name);
        }}
      />
      <form
        className="saved-save"
        onSubmit={(e) => {
          e.preventDefault();
          doSave();
        }}
      >
        <label htmlFor={nameId} className="visually-hidden">
          {t('measureTab.saveName')}
        </label>
        <input id={nameId} className="input saved-name" value={name} maxLength={60} placeholder={t('measureTab.saveNamePlaceholder')} onChange={(e) => setName(e.target.value)} />
        <Button type="submit" icon={<Bookmark size={14} aria-hidden="true" />} disabledReason={saveBlocked} tooltip={t('measureTab.saveHint')}>
          {t('measureTab.save')}
        </Button>
      </form>
      {error ? <ErrorNote error={toErrorPayload(error)} compact /> : null}
    </div>
  );
}

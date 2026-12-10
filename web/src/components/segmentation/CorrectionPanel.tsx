/**
 * Manual correction (task_0011, control C9): the tool bar with keyboard hints,
 * brush size, picked labels, the 50-step undo history and Save as child run.
 * Saving uploads the draft as `.npy` with its operation counts; the server
 * stores a re-measured `manual-edit` child run and leaves the parent unchanged.
 * The draft is read-only while the upload runs; it is discarded afterwards only
 * when it is still exactly what was uploaded.
 */

import { Brush, Eraser, GitMerge, Hexagon, MousePointer2, PaintBucket, Pipette, Redo2, Save, Scissors, Trash2, Undo2, X } from 'lucide-react';
import { useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toErrorPayload } from '../../api/client';
import { useSaveLabels } from '../../api/queries';
import type { ErrorPayload, RunManifest } from '../../api/types';
import { shortRunId } from '../../lib/format';
import { HISTORY_LIMIT, type HistoryEntry } from '../../lib/labelDraft';
import { encodeNpy } from '../../lib/npy';
import { BRUSH_MAX, BRUSH_MIN, useSegmentation, type EditTool } from '../../state/segmentation';
import { useStudio } from '../../state/studio';
import { Button, ErrorNote, IconButton, Panel } from '../ui';
import { deletePicked, goToHistory, mergePicked, redoEdit, undoEdit } from './edit';
import { labelList } from './QcPanel';

export const TOOLS: ReadonlyArray<{ id: Exclude<EditTool, 'navigate'>; key: string; icon: React.ReactNode }> = [
  { id: 'brush', key: 'B', icon: <Brush size={14} aria-hidden="true" /> },
  { id: 'eraser', key: 'E', icon: <Eraser size={14} aria-hidden="true" /> },
  { id: 'fill', key: 'F', icon: <PaintBucket size={14} aria-hidden="true" /> },
  { id: 'merge', key: 'M', icon: <GitMerge size={14} aria-hidden="true" /> },
  { id: 'split', key: 'S', icon: <Scissors size={14} aria-hidden="true" /> },
  { id: 'polygon', key: 'P', icon: <Hexagon size={14} aria-hidden="true" /> },
  { id: 'pick', key: 'I', icon: <Pipette size={14} aria-hidden="true" /> },
];

function timeOf(ms: number): string {
  return new Date(ms).toISOString().slice(11, 19);
}

export function useHistoryText() {
  const { t } = useTranslation();
  return (entry: HistoryEntry): string => {
    const labels = labelList(entry.labels);
    switch (entry.kind) {
      case 'split':
        return t('seg.history.split', { label: `#${entry.labels[0] ?? ''}`, parts: labelList(entry.labels.slice(1)) });
      case 'paint':
      case 'fill':
      case 'polygon':
        return t(`seg.history.${entry.kind}`, { label: entry.labels[0] ?? '' });
      default:
        return t(`seg.history.${entry.kind}`, { labels });
    }
  };
}

interface CorrectionPanelProps {
  runB: RunManifest | null;
  /** Why the open run cannot be edited, or null. */
  readOnlyReason: string | null;
}

export function CorrectionPanel({ runB, readOnlyReason }: CorrectionPanelProps) {
  const { t } = useTranslation();
  const tool = useSegmentation((s) => s.tool);
  const setTool = useSegmentation((s) => s.setTool);
  const brushSize = useSegmentation((s) => s.brushSize);
  const setBrushSize = useSegmentation((s) => s.setBrushSize);
  const picked = useSegmentation((s) => s.picked);
  const activeLabel = useSegmentation((s) => s.activeLabel);
  const setActiveLabel = useSegmentation((s) => s.setActiveLabel);
  const notice = useSegmentation((s) => s.notice);
  const draft = useSegmentation((s) => s.draft);
  const draftRun = useSegmentation((s) => s.draftRun);
  useSegmentation((s) => s.draftVersion);
  const discardDraft = useSegmentation((s) => s.discardDraft);
  const openRun = useStudio((s) => s.openRun);
  const save = useSaveLabels();
  const [error, setError] = useState<ErrorPayload | null>(null);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const historyText = useHistoryText();
  const sizeId = useId();

  const bId = runB?.status === 'succeeded' ? runB.run_id : null;
  const own = draft !== null && draftRun === bId;
  const otherDirty = draft !== null && draftRun !== bId && draft.dirty ? draftRun : null;
  const reason = otherDirty ? t('seg.correct.otherDraft', { run: shortRunId(otherDirty) }) : readOnlyReason;
  const entries = own ? draft.entries : [];
  const cursor = own ? draft.cursor : 0;
  const dirty = own && draft.dirty;
  const counts = own ? draft.counts() : null;

  useEffect(() => {
    if (!confirmDiscard) return;
    const timer = window.setTimeout(() => setConfirmDiscard(false), 4000);
    return () => window.clearTimeout(timer);
  }, [confirmDiscard]);

  const onSave = async () => {
    if (!own || !bId || !dirty || useSegmentation.getState().saving) return;
    setError(null);
    const saved = draft;
    const state = () => `${saved.cursor}|${saved.entries.at(-1)?.id ?? 0}|${saved.stroking}`;
    const before = state();
    useSegmentation.getState().setSaving(true);
    try {
      const file = encodeNpy({ width: saved.width, height: saved.height, data: saved.data });
      const child = await save.mutateAsync({ runId: bId, file, edits: saved.counts() });
      const s = useSegmentation.getState();
      s.setSaving(false);
      // A draft changed after the upload (it should not be: it is read-only meanwhile) stays as a kept
      // draft of the parent, so the amber banner offers to return to the unsaved changes.
      if (s.draft === saved && state() === before) s.discardDraft();
      s.setCompareRun(null);
      openRun(child.run_id);
    } catch (e) {
      setError(toErrorPayload(e));
    } finally {
      useSegmentation.getState().setSaving(false);
    }
  };

  const onDiscard = () => {
    if (!confirmDiscard) {
      setConfirmDiscard(true);
      return;
    }
    setConfirmDiscard(false);
    discardDraft();
  };

  const half = Math.ceil(Math.max(entries.length, 1) / 2);
  const columns = [entries.slice(0, half), entries.slice(half)];
  const noticeText = notice ? t(`seg.correct.notice.${notice}`) : null;

  return (
    <Panel title={t('seg.correct.title')} className="seg-correct">
      {otherDirty ? (
        <div className="banner banner-amber seg-other-draft" role="status">
          <span>{t('seg.correct.otherDraft', { run: shortRunId(otherDirty) })}</span>
          <Button onClick={() => openRun(otherDirty)}>{t('seg.correct.returnToDraft')}</Button>
          <Button variant="danger" onClick={onDiscard}>
            {confirmDiscard ? t('seg.correct.discardConfirm') : t('seg.correct.discard')}
          </Button>
        </div>
      ) : null}
      <div className="seg-toolbar" role="toolbar" aria-label={t('seg.correct.toolsLabel')}>
        <IconButton
          label={t('seg.correct.tools.navigate')}
          icon={<MousePointer2 size={14} aria-hidden="true" />}
          pressed={tool === 'navigate'}
          onClick={() => setTool('navigate')}
          tooltip={t('seg.correct.navigateHint')}
        />
        {TOOLS.map((item) => (
          <Button
            key={item.id}
            icon={item.icon}
            pressed={tool === item.id}
            aria-keyshortcuts={item.key}
            disabledReason={reason}
            tooltip={t(`seg.correct.hints.${item.id}`)}
            onClick={() => {
              if (item.id === 'merge' && useSegmentation.getState().picked.length >= 2) mergePicked();
              else setTool(tool === item.id ? 'navigate' : item.id);
            }}
          >
            {t(`seg.correct.tools.${item.id}`)}
            <kbd className="kbd-inline" aria-hidden="true">{item.key}</kbd>
          </Button>
        ))}
        <span className="seg-toolbar-sep" aria-hidden="true" />
        <label htmlFor={sizeId} className="small">
          {t('seg.correct.brushSize')}
        </label>
        <input
          id={sizeId}
          className="input num-input mono seg-brush-size"
          type="number"
          min={BRUSH_MIN}
          max={BRUSH_MAX}
          value={brushSize}
          aria-keyshortcuts="[ ]"
          onChange={(e) => setBrushSize(Number(e.target.value) || BRUSH_MIN)}
        />
        <span className="muted small">
          px <kbd className="kbd-inline">[</kbd> <kbd className="kbd-inline">]</kbd>
        </span>
      </div>
      <div className="seg-pick-row">
        <span className="small">
          {t('seg.correct.paintLabel')}{' '}
          <strong className="mono">{activeLabel ? `#${activeLabel}` : t('seg.correct.newLabel')}</strong>
        </span>
        {activeLabel ? (
          <IconButton label={t('seg.correct.newLabelAction')} icon={<X size={12} aria-hidden="true" />} onClick={() => setActiveLabel(null)} />
        ) : null}
        <span className="small" data-testid="picked-labels">
          {t('seg.correct.picked')} <strong className="mono">{picked.length ? labelList(picked) : '—'}</strong>
        </span>
        <Button
          icon={<GitMerge size={13} aria-hidden="true" />}
          aria-keyshortcuts="M Enter"
          disabledReason={reason ?? (picked.length < 2 ? t('seg.correct.notice.pick-two') : null)}
          onClick={() => mergePicked()}
        >
          {t('seg.correct.mergePicked', { count: picked.length })}
        </Button>
        <Button
          icon={<Trash2 size={13} aria-hidden="true" />}
          aria-keyshortcuts="Delete"
          disabledReason={reason ?? (picked.length === 0 ? t('seg.correct.notice.pick-one') : null)}
          onClick={() => deletePicked()}
        >
          {t('seg.correct.deletePicked')}
        </Button>
        <p className={`small seg-notice${notice && notice !== 'draw-cut' ? ' c-amber' : ''}`} role="status">
          {reason && !otherDirty ? reason : noticeText}
        </p>
      </div>
      <div className="seg-history-head">
        <h3 className="seg-subtitle">{t('seg.correct.history', { count: entries.length, limit: HISTORY_LIMIT })}</h3>
        <Button icon={<Undo2 size={13} aria-hidden="true" />} aria-keyshortcuts="Control+Z" disabledReason={reason ?? (own && draft.canUndo ? null : t('seg.correct.nothingToUndo'))} onClick={undoEdit}>
          {t('seg.correct.undo')}
          <kbd className="kbd-inline" aria-hidden="true">Ctrl+Z</kbd>
        </Button>
        <Button icon={<Redo2 size={13} aria-hidden="true" />} aria-keyshortcuts="Control+Y" disabledReason={reason ?? (own && draft.canRedo ? null : t('seg.correct.nothingToRedo'))} onClick={redoEdit}>
          {t('seg.correct.redo')}
          <kbd className="kbd-inline" aria-hidden="true">Ctrl+Y</kbd>
        </Button>
        {counts ? (
          <span className="muted small mono" data-testid="edit-counts">
            {t('seg.correct.counts', { ...counts })}
          </span>
        ) : null}
      </div>
      {entries.length === 0 ? (
        <p className="muted small pad">{t('seg.correct.historyEmpty')}</p>
      ) : (
        <div className="seg-history">
          {columns.map((column, c) =>
            column.length ? (
              <ol key={c} className="seg-history-list" start={c * half + 1} aria-label={t('seg.correct.historyLabel')}>
                {column.map((entry, i) => {
                  const position = c * half + i + 1;
                  const applied = position <= cursor;
                  return (
                    <li key={entry.id} className={`${applied ? 'applied' : 'undone'}${position === cursor ? ' current' : ''}`} aria-current={position === cursor ? 'step' : undefined}>
                      <button type="button" className="seg-history-item" onClick={() => goToHistory(position)} title={t('seg.correct.goTo')}>
                        <span className="mono muted">{position}</span>
                        <span className={`seg-dot ${applied ? 'on' : 'off'}`} aria-hidden="true" />
                        <span className="seg-history-text">{historyText(entry)}</span>
                        <span className="mono muted small">{timeOf(entry.ts)}</span>
                        <span className="visually-hidden">{applied ? t('seg.correct.appliedState') : t('seg.correct.undoneState')}</span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            ) : null,
          )}
        </div>
      )}
      <div className="seg-save-row">
        {own && dirty ? (
          <Button variant="ghost" onClick={onDiscard}>
            {confirmDiscard ? t('seg.correct.discardConfirm') : t('seg.correct.discard')}
          </Button>
        ) : null}
        <Button
          variant="primary"
          icon={<Save size={14} aria-hidden="true" />}
          disabledReason={!own ? (reason ?? t('seg.compare.noRun')) : !dirty ? t('seg.correct.noChanges') : save.isPending ? t('common.loading') : null}
          onClick={() => void onSave()}
        >
          {t('seg.correct.save')}
        </Button>
      </div>
      {error ? <ErrorNote error={error} compact /> : null}
    </Panel>
  );
}

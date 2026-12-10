/**
 * Correction commands of the Segmentation workbench, shared by the canvas,
 * the toolbar, the QC table and the keyboard shortcuts. They act on the label
 * draft of the open run only; a draft kept for another run is read-only until
 * the user returns to that run or discards it, and the draft is read-only while
 * Save as child run uploads it (an edit made then would be lost with the draft).
 */

import type { EditResult, LabelDraft } from '../../lib/labelDraft';
import { useSegmentation } from '../../state/segmentation';
import { useStudio } from '../../state/studio';

/** The draft of the open run, or null (none loaded, kept for another run, or being saved). */
export function editableDraft(): LabelDraft | null {
  const s = useSegmentation.getState();
  return s.draft && !s.saving && s.draftRun === useStudio.getState().runId ? s.draft : null;
}

/** Applies one draft operation and records the repaint area or the failure notice. */
export function applyEdit(op: (draft: LabelDraft) => EditResult): EditResult | null {
  const draft = editableDraft();
  const s = useSegmentation.getState();
  if (!draft) {
    s.setNotice(s.saving ? 'saving' : 'read-only');
    return null;
  }
  const result = op(draft);
  if (result.ok) {
    s.touchDraft();
    s.setNotice(null);
  } else s.setNotice(result.reason);
  return result;
}

/** Label painted by the brush, fill and polygon: the picked label, else a new one. */
export function paintLabel(draft: LabelDraft): number {
  return useSegmentation.getState().activeLabel ?? draft.nextLabel();
}

export function undoEdit(): void {
  const draft = editableDraft();
  if (!draft) return;
  const entry = draft.undo();
  if (entry) useSegmentation.getState().touchDraft();
}

export function redoEdit(): void {
  const draft = editableDraft();
  if (!draft) return;
  const entry = draft.redo();
  if (entry) useSegmentation.getState().touchDraft();
}

/** Moves the history cursor to `position` (entries applied) by undoing or redoing. */
export function goToHistory(position: number): void {
  const draft = editableDraft();
  if (!draft) return;
  while (draft.cursor > position && draft.canUndo) undoEdit();
  while (draft.cursor < position && draft.canRedo) redoEdit();
}

/** Merges the picked labels (control M with two or more picked). */
export function mergePicked(): boolean {
  const s = useSegmentation.getState();
  if (s.picked.length < 2) {
    s.setNotice('pick-two');
    return false;
  }
  const result = applyEdit((d) => d.merge(s.picked));
  if (result?.ok) useSegmentation.getState().setPicked([Math.min(...result.entry.labels)]);
  return result?.ok ?? false;
}

export function deletePicked(): boolean {
  const s = useSegmentation.getState();
  if (s.picked.length === 0) {
    s.setNotice('pick-one');
    return false;
  }
  const result = applyEdit((d) => d.deleteLabels(s.picked));
  if (result?.ok) useSegmentation.getState().setPicked([]);
  return result?.ok ?? false;
}

/** Closes and fills the polygon being drawn. */
export function closePolygon(): boolean {
  const s = useSegmentation.getState();
  const draft = editableDraft();
  if (!draft) return false;
  const label = paintLabel(draft);
  const result = applyEdit((d) => d.polygon(s.polygon, label));
  useSegmentation.getState().setPolygon([]);
  if (result?.ok) useSegmentation.getState().setActiveLabel(label);
  return result?.ok ?? false;
}

/**
 * Segmentation tab S9 (task_0011, requirement R-19, journey J3, scenarios W1
 * and W2): Engine & model, Parameters, Compare runs, QC findings, Manual
 * correction with Undo history, Tile progress, Stage timings and Log, laid
 * out as `docs/design/panel_segmentation_v1.png`.
 *
 * The open run (studio `runId`) is the run being reviewed and edited; its
 * labels load into a label draft when the plane is at most
 * `max_edit_side_px` on each side. Keyboard: B, E, F, M, S, P, I select tools
 * (M merges two or more picked labels at once), [ and ] resize the brush,
 * Enter closes a polygon or merges, Delete removes picked labels, Escape
 * cancels, Ctrl+Z undoes and Ctrl+Y (or Ctrl+Shift+Z) redoes. Enter, Delete
 * and Backspace on a focused button, link or other control stay with that
 * control.
 */

import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { useLabels, useRun, useRunsForRef, useSegmentParams } from '../../api/queries';
import { isControlTarget, isTypingTarget } from '../../lib/keyboard';
import { useSession } from '../../state/session';
import { useSegmentation, type EditTool } from '../../state/segmentation';
import { useStudio } from '../../state/studio';
import { useWorkspace } from '../../state/workspace';
import { Button, Panel } from '../ui';
import { ComparePanel } from './ComparePanel';
import { CorrectionPanel, TOOLS } from './CorrectionPanel';
import { closePolygon, deletePicked, mergePicked, redoEdit, undoEdit } from './edit';
import { LogPanel, TilePanel, TimingsPanel, useMonitoredJob } from './MonitorPanels';
import { QcPanel } from './QcPanel';
import { EnginePanel, ParamsPanel } from './SetupPanels';

const TOOL_KEYS: Record<string, Exclude<EditTool, 'navigate'>> = Object.fromEntries(TOOLS.map((tool) => [tool.key.toLowerCase(), tool.id]));

function useWorkbenchShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.altKey) return;
      if (useStudio.getState().tab !== 'segmentation' || useSession.getState().paletteOpen) return;
      if (isTypingTarget(e.target)) return;
      if ((e.key === 'Enter' || e.key === ' ' || e.key === 'Delete' || e.key === 'Backspace') && isControlTarget(e.target)) return;
      const s = useSegmentation.getState();
      const key = e.key.toLowerCase();
      if (e.ctrlKey || e.metaKey) {
        if (key === 'z' && !e.shiftKey) undoEdit();
        else if (key === 'y' || (key === 'z' && e.shiftKey)) redoEdit();
        else return;
        e.preventDefault();
        return;
      }
      if (key === 'm' && s.picked.length >= 2) mergePicked();
      else if (TOOL_KEYS[key]) s.setTool(s.tool === TOOL_KEYS[key] ? 'navigate' : TOOL_KEYS[key]);
      else if (e.key === '[') s.setBrushSize(s.brushSize - (s.brushSize > 10 ? 2 : 1));
      else if (e.key === ']') s.setBrushSize(s.brushSize + (s.brushSize >= 10 ? 2 : 1));
      else if (e.key === 'Enter' && s.tool === 'polygon' && s.polygon.length >= 3) closePolygon();
      else if (e.key === 'Enter' && s.picked.length >= 2) mergePicked();
      else if ((e.key === 'Delete' || e.key === 'Backspace') && s.picked.length) deletePicked();
      else if (e.key === 'Escape') {
        if (s.polygon.length) s.setPolygon([]);
        else if (s.picked.length) s.setPicked([]);
        else if (s.tool !== 'navigate') s.setTool('navigate');
        else return;
      } else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
}

/** Warns before leaving the page with unsaved corrections. */
function useUnsavedGuard() {
  const version = useSegmentation((s) => s.draftVersion);
  const dirty = useSegmentation((s) => s.draft?.dirty ?? false);
  useEffect(() => {
    if (!dirty) return;
    const onBeforeUnload = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => window.removeEventListener('beforeunload', onBeforeUnload);
  }, [dirty, version]);
}

export function SegmentationTab() {
  const { t } = useTranslation();
  const workspace = useWorkspace();
  const ref = workspace.ref;
  const runId = useStudio((s) => s.runId);
  const setTab = useStudio((s) => s.setTab);
  const runB = workspace.run && workspace.run.run_id === runId ? workspace.run : null;
  const runs = useRunsForRef(ref);
  const compareRun = useSegmentation((s) => s.compareRun);
  const setCompareRun = useSegmentation((s) => s.setCompareRun);
  const params = useSegmentParams();
  const job = useMonitoredJob(ref, runId);
  useWorkbenchShortcuts();
  useUnsavedGuard();

  const candidates = (runs.data?.items ?? []).filter((r) => {
    if (!runB || r.run_id === runB.run_id || r.status !== 'succeeded') return false;
    const p = runB.input.plane;
    return r.plane.t === p.t && r.plane.c === p.c && r.plane.z === p.z && r.plane.level === p.level && r.z_resolved === runB.input.z_resolved;
  });
  const aId = compareRun === '' ? null : compareRun && candidates.some((c) => c.run_id === compareRun) ? compareRun : (runB?.parent_run ?? null);
  const runAQuery = useRun(aId);
  const runA = runAQuery.data && runAQuery.data.run_id === aId && runAQuery.data.status === 'succeeded' ? runAQuery.data : null;

  // A new open run compares with its own parent again.
  useEffect(() => {
    setCompareRun(null);
  }, [runId, setCompareRun]);

  // The open run's labels become the label draft (unless unsaved corrections of another run are kept).
  const maxSide = params.data?.max_edit_side_px ?? 4096;
  const tooLarge = runB ? Math.max(runB.input.shape[0], runB.input.shape[1]) > maxSide : false;
  const bId = runB?.status === 'succeeded' && !tooLarge ? runB.run_id : null;
  const labels = useLabels(bId);
  const draftRun = useSegmentation((s) => s.draftRun);
  const draft = useSegmentation((s) => s.draft);
  const saving = useSegmentation((s) => s.saving);
  // Also after a discard (draft and draftRun become null): the open run is editable again at once.
  useEffect(() => {
    if (!bId || !labels.data) return;
    const s = useSegmentation.getState();
    if (s.draftRun === bId && s.draft) return;
    if (s.draft?.dirty) return;
    s.loadDraft(bId, labels.data);
  }, [bId, labels.data, draftRun, draft]);

  let readOnlyReason: string | null = null;
  if (!runB) readOnlyReason = t('seg.compare.noRun');
  else if (runB.status !== 'succeeded') readOnlyReason = t('seg.correct.failedRun');
  else if (tooLarge) readOnlyReason = t('seg.correct.tooLarge', { max: maxSide });
  else if (draftRun !== runB.run_id) readOnlyReason = t('common.loading');
  else if (saving) readOnlyReason = t('seg.correct.notice.saving');

  if (!ref) {
    return (
      <Panel title={t('tabs.segmentation')}>
        <div className="pad seg-empty">
          <p>{t('seg.noImage')}</p>
          <Button variant="primary" onClick={() => setTab('images')}>
            {t('seg.openImages')}
          </Button>
        </div>
      </Panel>
    );
  }

  return (
    <div className="seg-grid">
      <EnginePanel />
      <ParamsPanel workspace={workspace} openRun={runB} />
      <ComparePanel runB={runB} runA={runA} candidates={candidates} editable={readOnlyReason === null} />
      <QcPanel runB={runB} editable={readOnlyReason === null} />
      <CorrectionPanel runB={runB} readOnlyReason={readOnlyReason} />
      <div className="seg-monitor">
        <TilePanel job={job} run={runB} />
        <TimingsPanel job={job} run={runB} />
        <LogPanel job={job} run={runB} />
      </div>
    </div>
  );
}

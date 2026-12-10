/**
 * Images tab (the v1 Overview workspace under navigation v2): viewer and
 * inspector with a splitter, plane & channel strip, measurements block, job
 * strip with the Assistant mini panel, exports and recent activity. Without an
 * image it shows the "Choose an image" empty state.
 */

import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError, toErrorPayload } from '../../api/client';
import { shortRunId } from '../../lib/format';
import { useNavigation } from '../../state/actions';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { useWorkspace } from '../../state/workspace';
import { LineageGraph, LineageLegend } from '../runs/LineageGraph';
import { Splitter } from '../Splitter';
import { Panel } from '../ui';
import { EmptyState } from './EmptyState';
import { Inspector } from './Inspector';
import { JobsPanel } from './JobsPanel';
import { MeasurementsBlock } from './Measurements';
import { PlaneStrip } from './PlaneStrip';
import { ActivityPanel, AssistantMini, ExportsPanel } from './SidePanels';
import { Viewer } from './Viewer';

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true;
  if (target instanceof HTMLInputElement) return !['range', 'checkbox', 'radio', 'button'].includes(target.type);
  return target.closest('[role="menu"],[role="dialog"]') !== null;
}

/** Keys 1–3 toggle layers (control C4); Escape clears the selection (control C5). */
function useImagesShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      if (useStudio.getState().tab !== 'images' || useSession.getState().paletteOpen) return;
      if (isTypingTarget(e.target)) return;
      const studio = useStudio.getState();
      if (e.key === '1') studio.toggleLayer('image');
      else if (e.key === '2') studio.toggleLayer('labels');
      else if (e.key === '3') studio.toggleLayer('contours');
      else if (e.key === 'Escape' && studio.selection.length > 0) studio.clearSelection();
      else return;
      e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
}

/** Overview lineage mini graph: the open run's family; a node opens that run. */
function LineageMini({ runId }: { runId: string | null }) {
  const { t } = useTranslation();
  const nav = useNavigation();
  return (
    <Panel title={t('runs.lineageMini')} actions={<LineageLegend />} className="lineage-mini">
      <LineageGraph runId={runId} compact onSelect={(id) => void nav.openRun(id)} />
    </Panel>
  );
}

function LowerRows() {
  const { run } = useWorkspace();
  return (
    <>
      <div className="row-split">
        <JobsPanel />
        <AssistantMini />
      </div>
      <div className="row-split">
        <ExportsPanel run={run} />
        <ActivityPanel />
      </div>
    </>
  );
}

export function ImagesTab() {
  const { t } = useTranslation();
  const workspace = useWorkspace();
  const inspectorWidth = useStudio((s) => s.inspectorWidth);
  const setPlane = useStudio((s) => s.setPlane);
  const rowRef = useRef<HTMLDivElement>(null);
  useImagesShortcuts();

  const { ref, meta, plane, metaError, metaLoading } = workspace;

  // A server that does not answer is reported by the app banner; the workspace waits for it.
  const metaFailed = Boolean(metaError) && !meta && !(metaError instanceof ApiError && metaError.network);
  if (!ref || metaFailed) {
    return (
      <div className="images-grid">
        <EmptyState key={ref ?? 'none'} error={metaFailed ? toErrorPayload(metaError) : null} />
        <LowerRows />
      </div>
    );
  }

  return (
    <div className="images-grid">
      <div className="viewer-row" ref={rowRef} style={{ '--inspector-w': `${inspectorWidth}px` } as React.CSSProperties}>
        {meta && plane ? (
          <Viewer
            meta={meta}
            t={plane.t}
            z={plane.z}
            renderChannels={workspace.renderChannels}
            labelRunId={workspace.overlayRunId}
            runPlane={workspace.runPlane}
            runLoading={workspace.runId !== null && workspace.run === null && !workspace.runError}
            onShowRunPlane={() => {
              if (workspace.runPlane) setPlane(workspace.runPlane);
            }}
            umPerPixel={workspace.umPerPixel}
            runLabel={workspace.run ? shortRunId(workspace.run.run_id) : null}
          />
        ) : (
          <section className="viewer-panel loading-panel" aria-busy={metaLoading}>
            <p className="muted">{t('common.loading')}</p>
          </section>
        )}
        <Splitter container={rowRef} />
        <Inspector workspace={workspace} />
      </div>
      <PlaneStrip workspace={workspace} />
      <MeasurementsBlock workspace={workspace} />
      <LineageMini runId={workspace.runId} />
      <LowerRows />
    </div>
  );
}

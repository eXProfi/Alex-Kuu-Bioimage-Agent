/**
 * Application shell: top bar, header and tab row stay sticky while the
 * document scrolls the dashboard below them; the single event bridge; workspace synchronisation; the command
 * palette (Ctrl+K).
 */

import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ApiError } from './api/client';
import { useEventBridge } from './api/events';
import { useRun, useRunsForRef, useStatus } from './api/queries';
import { AssistantTab } from './components/assistant/AssistantTab';
import { BatchTab } from './components/batch/BatchTab';
import { DeployTab } from './components/deploy/DeployTab';
import { CommandPalette } from './components/CommandPalette';
import { ImageHeader } from './components/ImageHeader';
import { EvaluationTab } from './components/evaluation/EvaluationTab';
import { ExperimentTab } from './components/experiment/ExperimentTab';
import { HomeTab } from './components/home/HomeTab';
import { ImagesTab } from './components/images/ImagesTab';
import { McpConsoleTab } from './components/mcp/McpConsoleTab';
import { MeasurementsTab } from './components/measurements/MeasurementsTab';
import { RunsTab } from './components/runs/RunsTab';
import { SegmentationTab } from './components/segmentation/SegmentationTab';
import { panelElementId, tabElementId, TabRow } from './components/TabRow';
import { TrainingTab } from './components/training/TrainingTab';
import { TopBar } from './components/TopBar';
import { planeForRun } from './lib/plane';
import { useSession } from './state/session';
import { useStudio } from './state/studio';
import { isDelivered, type TabId } from './state/tabs';
import { useWorkspace } from './state/workspace';

/** Keeps persisted presentation state consistent with server data. */
function WorkspaceSync() {
  const { meta, plane } = useWorkspace();
  const ref = useStudio((s) => s.ref);
  const storedPlane = useStudio((s) => s.plane);
  const runId = useStudio((s) => s.runId);
  const setPlane = useStudio((s) => s.setPlane);
  const openRun = useStudio((s) => s.openRun);
  const runToAlign = useStudio((s) => s.runToAlign);
  const runAligned = useStudio((s) => s.runAligned);
  const runs = useRunsForRef(ref);
  const run = useRun(runId);
  const autoSelected = useRef<string | null>(null);

  // Initialise or clamp the plane once metadata is known.
  useEffect(() => {
    if (!meta || !plane) return;
    const s = storedPlane;
    if (!s || s.t !== plane.t || s.c !== plane.c || s.z !== plane.z || s.level !== plane.level) setPlane(plane);
  }, [meta, plane, storedPlane, setPlane]);

  // A persisted run that no longer exists is dropped.
  useEffect(() => {
    if (run.error instanceof ApiError && run.error.code === 'RUN_NOT_FOUND') {
      autoSelected.current = null;
      openRun(null);
    }
  }, [run.error, openRun]);

  // A run is always shown over its own image; a run opened in this session also moves the viewer to its plane.
  useEffect(() => {
    const manifest = run.data;
    if (!manifest || manifest.run_id !== runId) return;
    if (manifest.input.ref !== ref) {
      openRun(manifest.run_id, manifest.input.ref);
      return;
    }
    if (runToAlign !== manifest.run_id || !meta || meta.ref !== manifest.input.ref) return;
    runAligned();
    if (manifest.status === 'succeeded') setPlane(planeForRun(manifest.input, storedPlane, meta));
  }, [run.data, runId, ref, runToAlign, meta, storedPlane, openRun, runAligned, setPlane]);

  // Without a chosen run, open the newest successful run of the image once per image.
  useEffect(() => {
    if (!ref || runId || !runs.data || autoSelected.current === ref) return;
    autoSelected.current = ref;
    const newest = [...runs.data.items]
      .filter((r) => r.status === 'succeeded' && r.ref === ref)
      .sort((a, b) => (a.created_at < b.created_at ? 1 : -1))[0];
    if (newest) openRun(newest.run_id);
  }, [ref, runId, runs.data, openRun]);

  return null;
}

function ServerBanner() {
  const { t } = useTranslation();
  const status = useStatus();
  const error = status.error;
  if (!error || status.data) return null;
  if (error instanceof ApiError && error.code === 'UNAUTHORIZED') {
    return (
      <div className="banner banner-magenta" role="alert">
        {t('banner.unauthorized')}
      </div>
    );
  }
  return (
    <div className="banner banner-amber" role="alert">
      {t('banner.offline', { origin: window.location.origin })}
    </div>
  );
}

function useGlobalShortcuts() {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        const session = useSession.getState();
        session.setPaletteOpen(!session.paletteOpen);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
}

function NotDelivered() {
  const { t } = useTranslation();
  return <p className="muted pad">{t('app.notDeliveredHint')}</p>;
}

function ActiveTab({ tab }: { tab: TabId }) {
  switch (tab) {
    case 'home':
      return <HomeTab />;
    case 'experiment':
      return <ExperimentTab />;
    case 'images':
      return <ImagesTab />;
    case 'segmentation':
      return <SegmentationTab />;
    case 'measurements':
      return <MeasurementsTab />;
    case 'training':
      return <TrainingTab />;
    case 'runs':
      return <RunsTab />;
    case 'evaluation':
      return <EvaluationTab />;
    case 'batch':
      return <BatchTab />;
    case 'assistant':
      return <AssistantTab />;
    case 'mcp':
      return <McpConsoleTab />;
    case 'deploy':
      return <DeployTab />;
    default:
      return <NotDelivered />;
  }
}

export function App() {
  const { t } = useTranslation();
  const tab = useStudio((s) => s.tab);
  const setPaletteOpen = useSession((s) => s.setPaletteOpen);
  useEventBridge();
  useGlobalShortcuts();

  useEffect(() => {
    document.title = t('app.title');
  }, [t]);

  const activeTab = isDelivered(tab) ? tab : 'images';

  return (
    <div className="app">
      <a className="skip-link" href="#workspace">
        {t('app.skipToContent')}
      </a>
      <header className="chrome">
        <TopBar onOpenPalette={() => setPaletteOpen(true)} />
        <ImageHeader />
        <TabRow />
        <ServerBanner />
      </header>
      <main id="workspace" className="workspace" tabIndex={-1}>
        <div role="tabpanel" id={panelElementId(activeTab)} aria-labelledby={tabElementId(activeTab)} className="tabpanel">
          <ActiveTab tab={activeTab} />
        </div>
      </main>
      <CommandPalette />
      <WorkspaceSync />
    </div>
  );
}

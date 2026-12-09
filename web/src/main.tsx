/**
 * Entry point. The saved locale, both catalogs and the bundled fonts are made
 * ready before the first render so no frame shows untranslated text or
 * fallback typography. URL parameters `ref`, `run` and `tab` (used by the
 * end-to-end test and shareable links) override the persisted state once.
 */

import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/500.css';
import './styles/app.css';

import { QueryClientProvider } from '@tanstack/react-query';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { createQueryClient } from './api/queries';
import { App } from './App';
import { initI18n } from './i18n';
import { normalizeRef } from './lib/commandQuery';
import { useStudio } from './state/studio';
import { isTabId } from './state/tabs';

const FONT_WAIT_MS = 1500;

async function fontsReady(): Promise<void> {
  if (!('fonts' in document)) return;
  const loads = Promise.all([
    document.fonts.load('400 12px Inter'),
    document.fonts.load('500 12px Inter'),
    document.fonts.load('600 12px Inter'),
    document.fonts.load('400 11px "JetBrains Mono"'),
    document.fonts.load('400 12px Inter', 'Русский'),
  ]);
  await Promise.race([loads.then(() => undefined), new Promise<void>((resolve) => window.setTimeout(resolve, FONT_WAIT_MS))]);
}

function applyUrlParameters(): void {
  const params = new URLSearchParams(window.location.search);
  if (![...params.keys()].some((k) => k === 'ref' || k === 'run' || k === 'tab')) return;
  const studio = useStudio.getState();
  const ref = params.get('ref');
  const run = params.get('run');
  const tab = params.get('tab');
  const canonical = ref ? normalizeRef(ref) : null;
  if (canonical && run) studio.openRun(run, canonical);
  else if (canonical) studio.openImage(canonical);
  else if (run) studio.openRun(run, null);
  if (isTabId(tab)) studio.setTab(tab);
  params.delete('ref');
  params.delete('run');
  params.delete('tab');
  const rest = params.toString();
  window.history.replaceState(null, '', `${window.location.pathname}${rest ? `?${rest}` : ''}${window.location.hash}`);
}

async function boot(): Promise<void> {
  const root = document.getElementById('root');
  if (!root) throw new Error('Missing #root element');
  applyUrlParameters();
  await Promise.all([initI18n(useStudio.getState().locale), fontsReady()]);
  const queryClient = createQueryClient();
  createRoot(root).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </StrictMode>,
  );
}

void boot();

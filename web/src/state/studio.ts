/**
 * Presentation state owned by the web client (specification, "State
 * ownership"): active tab, current image reference and run, plane, viewer
 * position, layers, selection, table sort and filter, splitter width, locale
 * and the engineering-tabs switch. Persisted in localStorage; domain state is
 * never stored here.
 */

import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { ENGINE_NAMES, MEASUREMENT_COLUMNS, type EngineName } from '../api/types';
import { isLocale, type Locale } from '../lib/locale';
import type { PlaneState } from '../lib/plane';
import { isTabId, type TabId } from './tabs';

export interface LayerVisibility {
  image: boolean;
  labels: boolean;
  contours: boolean;
  centroids: boolean;
}

export interface ChannelDisplay {
  visible: boolean;
  color: string;
  /** Null while the range follows the histogram (p1 / p99.8). */
  low: number | null;
  high: number | null;
}

export interface ViewerPosition {
  ref: string;
  x: number;
  y: number;
  zoom: number;
}

export interface TableState {
  sort: string | null;
  descending: boolean;
  filter: string;
}

export type JobFilter = 'all' | 'active' | 'failed' | 'finished';

/** Columns charted by the Measurements tab; null follows the run's area column. */
export interface MeasureCharts {
  histogram: string | null;
  x: string | null;
  y: string;
}

export const INSPECTOR_MIN = 300;
export const INSPECTOR_MAX = 480;
export const INSPECTOR_DEFAULT = 360;
export const MAX_SELECTION = 50;

export interface StudioState {
  tab: TabId;
  ref: string | null;
  plane: PlaneState | null;
  runId: string | null;
  viewer: ViewerPosition | null;
  layers: LayerVisibility;
  labelOpacity: number;
  selection: number[];
  table: TableState;
  /** Columns of the Measurements tab table; null = the default set. */
  measureColumns: string[] | null;
  measureCharts: MeasureCharts;
  inspectorWidth: number;
  locale: Locale | null;
  showEngineering: boolean;
  display: { ref: string; channels: Record<string, ChannelDisplay> } | null;
  analysis: { engine: EngineName; diameter: string };
  jobFilter: JobFilter;
  mcpFilter: { text: string; errorsOnly: boolean };
  recentRefs: string[];
  /** Assistant conversation shown in the Assistant tab and exported from the MCP Console (server keeps it in memory). */
  conversationId: string | null;
  /** Run opened in this session whose plane the viewer has not moved to yet (not persisted). */
  runToAlign: string | null;

  setTab: (tab: TabId) => void;
  /** Switches to another image; resets plane, run, viewer position, selection and display. */
  openImage: (ref: string) => void;
  /**
   * Opens a run, switching the image when the run belongs to another reference.
   * `ref: null` opens a run whose image is not known yet: the current image is
   * closed and the run's manifest decides which image opens.
   */
  openRun: (runId: string | null, ref?: string | null) => void;
  /** Marks the opened run's plane as applied. */
  runAligned: () => void;
  setPlane: (plane: PlaneState) => void;
  setViewer: (position: ViewerPosition) => void;
  toggleLayer: (layer: keyof LayerVisibility) => void;
  setLabelOpacity: (value: number) => void;
  select: (label: number, additive: boolean) => void;
  setSelection: (labels: number[]) => void;
  clearSelection: () => void;
  setTable: (patch: Partial<TableState>) => void;
  setMeasureColumns: (columns: string[] | null) => void;
  setMeasureCharts: (patch: Partial<MeasureCharts>) => void;
  setInspectorWidth: (width: number) => void;
  setLocale: (locale: Locale) => void;
  setShowEngineering: (show: boolean) => void;
  setChannelDisplay: (ref: string, index: number, patch: Partial<ChannelDisplay>, defaults: ChannelDisplay) => void;
  resetChannelRange: (ref: string, index: number) => void;
  setAnalysis: (patch: Partial<StudioState['analysis']>) => void;
  setJobFilter: (filter: JobFilter) => void;
  setMcpFilter: (patch: Partial<StudioState['mcpFilter']>) => void;
  setConversationId: (id: string | null) => void;
}

type PersistedStudio = Omit<
  StudioState,
  | 'setTab'
  | 'openImage'
  | 'openRun'
  | 'runToAlign'
  | 'runAligned'
  | 'setPlane'
  | 'setViewer'
  | 'toggleLayer'
  | 'setLabelOpacity'
  | 'select'
  | 'setSelection'
  | 'clearSelection'
  | 'setTable'
  | 'setMeasureColumns'
  | 'setMeasureCharts'
  | 'setInspectorWidth'
  | 'setLocale'
  | 'setShowEngineering'
  | 'setChannelDisplay'
  | 'resetChannelRange'
  | 'setAnalysis'
  | 'setJobFilter'
  | 'setMcpFilter'
  | 'setConversationId'
>;

export const DEFAULT_STUDIO: PersistedStudio = {
  tab: 'images',
  ref: null,
  plane: null,
  runId: null,
  viewer: null,
  layers: { image: true, labels: true, contours: true, centroids: false },
  labelOpacity: 0.7,
  selection: [],
  table: { sort: null, descending: false, filter: '' },
  measureColumns: null,
  measureCharts: { histogram: null, x: null, y: 'mean_intensity' },
  inspectorWidth: INSPECTOR_DEFAULT,
  locale: null,
  showEngineering: true,
  display: null,
  analysis: { engine: 'cellpose', diameter: '' },
  jobFilter: 'all',
  mcpFilter: { text: '', errorsOnly: false },
  recentRefs: [],
  conversationId: null,
};

export function clampInspectorWidth(width: number): number {
  if (!Number.isFinite(width)) return INSPECTOR_DEFAULT;
  return Math.round(Math.min(INSPECTOR_MAX, Math.max(INSPECTOR_MIN, width)));
}

function isFiniteNumber(v: unknown): v is number {
  return typeof v === 'number' && Number.isFinite(v);
}

function sanitizePlane(v: unknown): PlaneState | null {
  if (typeof v !== 'object' || v === null) return null;
  const p = v as Record<string, unknown>;
  const fields = [p.t, p.c, p.z, p.level];
  if (!fields.every((f) => isFiniteNumber(f) && f >= 0)) return null;
  return { t: p.t as number, c: p.c as number, z: p.z as number, level: p.level as number };
}

/** Accepts only well-formed persisted values; anything else falls back to the defaults. */
export function sanitizePersisted(raw: unknown): PersistedStudio {
  const d = DEFAULT_STUDIO;
  if (typeof raw !== 'object' || raw === null) return d;
  const s = raw as Record<string, unknown>;
  const ref = typeof s.ref === 'string' && s.ref.length > 0 ? s.ref : null;
  const layers = (s.layers ?? {}) as Record<string, unknown>;
  const table = (s.table ?? {}) as Record<string, unknown>;
  const analysis = (s.analysis ?? {}) as Record<string, unknown>;
  const mcpFilter = (s.mcpFilter ?? {}) as Record<string, unknown>;
  const charts = (s.measureCharts ?? {}) as Record<string, unknown>;
  const column = (v: unknown): v is string => typeof v === 'string' && (MEASUREMENT_COLUMNS as readonly string[]).includes(v);
  const viewer = s.viewer as Record<string, unknown> | null | undefined;
  const display = s.display as Record<string, unknown> | null | undefined;
  return {
    tab: isTabId(s.tab) ? s.tab : d.tab,
    ref,
    plane: ref ? sanitizePlane(s.plane) : null,
    runId: ref && typeof s.runId === 'string' ? s.runId : null,
    viewer:
      viewer && typeof viewer.ref === 'string' && isFiniteNumber(viewer.x) && isFiniteNumber(viewer.y) && isFiniteNumber(viewer.zoom) && viewer.zoom > 0
        ? { ref: viewer.ref, x: viewer.x, y: viewer.y, zoom: viewer.zoom }
        : null,
    layers: {
      image: typeof layers.image === 'boolean' ? layers.image : d.layers.image,
      labels: typeof layers.labels === 'boolean' ? layers.labels : d.layers.labels,
      contours: typeof layers.contours === 'boolean' ? layers.contours : d.layers.contours,
      centroids: typeof layers.centroids === 'boolean' ? layers.centroids : d.layers.centroids,
    },
    labelOpacity: isFiniteNumber(s.labelOpacity) ? Math.min(1, Math.max(0, s.labelOpacity)) : d.labelOpacity,
    selection: Array.isArray(s.selection)
      ? s.selection.filter((l): l is number => Number.isInteger(l) && (l as number) > 0).slice(0, MAX_SELECTION)
      : [],
    table: {
      sort: typeof table.sort === 'string' ? table.sort : null,
      descending: table.descending === true,
      filter: typeof table.filter === 'string' ? table.filter : '',
    },
    measureColumns: Array.isArray(s.measureColumns) ? s.measureColumns.filter(column) : null,
    measureCharts: {
      histogram: column(charts.histogram) ? charts.histogram : null,
      x: column(charts.x) ? charts.x : null,
      y: column(charts.y) ? charts.y : d.measureCharts.y,
    },
    inspectorWidth: isFiniteNumber(s.inspectorWidth) ? clampInspectorWidth(s.inspectorWidth) : d.inspectorWidth,
    locale: isLocale(s.locale) ? s.locale : null,
    showEngineering: typeof s.showEngineering === 'boolean' ? s.showEngineering : d.showEngineering,
    display:
      display && typeof display.ref === 'string' && typeof display.channels === 'object' && display.channels !== null
        ? { ref: display.ref, channels: display.channels as Record<string, ChannelDisplay> }
        : null,
    analysis: {
      engine: ENGINE_NAMES.includes(analysis.engine as EngineName) ? (analysis.engine as EngineName) : 'cellpose',
      diameter: typeof analysis.diameter === 'string' ? analysis.diameter : '',
    },
    jobFilter: ['all', 'active', 'failed', 'finished'].includes(s.jobFilter as string) ? (s.jobFilter as JobFilter) : 'all',
    mcpFilter: {
      text: typeof mcpFilter.text === 'string' ? mcpFilter.text : '',
      errorsOnly: mcpFilter.errorsOnly === true,
    },
    recentRefs: Array.isArray(s.recentRefs) ? s.recentRefs.filter((r): r is string => typeof r === 'string').slice(0, 8) : [],
    conversationId: typeof s.conversationId === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(s.conversationId) ? s.conversationId : null,
  };
}

export const STUDIO_STORAGE_KEY = 'bia.studio.v1';

export const useStudio = create<StudioState>()(
  persist(
    (set, get) => ({
      ...DEFAULT_STUDIO,
      runToAlign: null,
      setTab: (tab) => set({ tab }),
      openImage: (ref) => {
        if (get().ref === ref) return;
        const recentRefs = [ref, ...get().recentRefs.filter((r) => r !== ref)].slice(0, 8);
        set({ ref, plane: null, runId: null, runToAlign: null, viewer: null, selection: [], display: null, recentRefs });
      },
      openRun: (runId, ref) => {
        const state = get();
        if (ref === null && runId !== null) {
          set({ ref: null, plane: null, runId, runToAlign: runId, viewer: null, selection: [], display: null });
          return;
        }
        if (ref && ref !== state.ref) {
          const recentRefs = [ref, ...state.recentRefs.filter((r) => r !== ref)].slice(0, 8);
          set({ ref, plane: null, runId, runToAlign: runId, viewer: null, selection: [], display: null, recentRefs });
          return;
        }
        if (state.runId === runId) return;
        set({ runId, runToAlign: runId, selection: [] });
      },
      runAligned: () => set({ runToAlign: null }),
      setPlane: (plane) => set({ plane }),
      setViewer: (viewer) => set({ viewer }),
      toggleLayer: (layer) => set((s) => ({ layers: { ...s.layers, [layer]: !s.layers[layer] } })),
      setLabelOpacity: (value) => set({ labelOpacity: Math.min(1, Math.max(0, value)) }),
      select: (label, additive) =>
        set((s) => {
          if (!additive) return { selection: [label] };
          const without = s.selection.filter((l) => l !== label);
          const selection = without.length === s.selection.length ? [...without, label] : without;
          return { selection: selection.slice(-MAX_SELECTION) };
        }),
      setSelection: (labels) => set({ selection: labels.slice(-MAX_SELECTION) }),
      clearSelection: () => set({ selection: [] }),
      setTable: (patch) => set((s) => ({ table: { ...s.table, ...patch } })),
      setMeasureColumns: (measureColumns) => set({ measureColumns }),
      setMeasureCharts: (patch) => set((s) => ({ measureCharts: { ...s.measureCharts, ...patch } })),
      setInspectorWidth: (width) => set({ inspectorWidth: clampInspectorWidth(width) }),
      setLocale: (locale) => set({ locale }),
      setShowEngineering: (showEngineering) => set({ showEngineering }),
      setChannelDisplay: (ref, index, patch, defaults) =>
        set((s) => {
          const channels = s.display?.ref === ref ? { ...s.display.channels } : {};
          channels[String(index)] = { ...defaults, ...channels[String(index)], ...patch };
          return { display: { ref, channels } };
        }),
      resetChannelRange: (ref, index) =>
        set((s) => {
          if (s.display?.ref !== ref) return {};
          const current = s.display.channels[String(index)];
          if (!current) return {};
          return { display: { ref, channels: { ...s.display.channels, [String(index)]: { ...current, low: null, high: null } } } };
        }),
      setAnalysis: (patch) => set((s) => ({ analysis: { ...s.analysis, ...patch } })),
      setJobFilter: (jobFilter) => set({ jobFilter }),
      setMcpFilter: (patch) => set((s) => ({ mcpFilter: { ...s.mcpFilter, ...patch } })),
      setConversationId: (conversationId) => set({ conversationId }),
    }),
    {
      name: STUDIO_STORAGE_KEY,
      version: 1,
      storage: createJSONStorage(() => localStorage),
      partialize: (s): PersistedStudio => ({
        tab: s.tab,
        ref: s.ref,
        plane: s.plane,
        runId: s.runId,
        viewer: s.viewer,
        layers: s.layers,
        labelOpacity: s.labelOpacity,
        selection: s.selection,
        table: s.table,
        measureColumns: s.measureColumns,
        measureCharts: s.measureCharts,
        inspectorWidth: s.inspectorWidth,
        locale: s.locale,
        showEngineering: s.showEngineering,
        display: s.display,
        analysis: s.analysis,
        jobFilter: s.jobFilter,
        mcpFilter: s.mcpFilter,
        recentRefs: s.recentRefs,
        conversationId: s.conversationId,
      }),
      merge: (persisted, current) => ({ ...current, ...sanitizePersisted(persisted) }),
    },
  ),
);

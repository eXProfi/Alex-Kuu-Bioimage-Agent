/**
 * Session state of the Segmentation workbench (task_0011): parameter drafts,
 * the Compare runs view, the correction tool and the label draft of the open
 * run. Not persisted: a label draft lives only until it is saved as a child run
 * or discarded. The engine and diameter stay in the persisted studio state,
 * shared with the Images tab's analysis controls.
 */

import { create } from 'zustand';
import type { Device } from '../api/types';
import { LabelDraft, type Bounds, type EditFailure, type Point } from '../lib/labelDraft';
import type { LabelArray } from '../lib/npy';

export type CompareMode = 'split' | 'flicker' | 'difference' | 'contours';
export type EditTool = 'navigate' | 'brush' | 'eraser' | 'fill' | 'merge' | 'split' | 'polygon' | 'pick';

export const BRUSH_MIN = 1;
export const BRUSH_MAX = 64;

/** Text drafts of the numeric parameters besides the diameter (validated before a run). */
export interface ParamDrafts {
  flow_threshold: string;
  cellprob_threshold: string;
  min_size_px: string;
  norm_low: string;
  norm_high: string;
  tile_overlap: string;
}

export type ParamField = keyof ParamDrafts;

/** Shared pan and zoom of the Compare runs panes: plane pixel at the centre, screen pixels per plane pixel. */
export interface PaneView {
  cx: number;
  cy: number;
  zoom: number;
}

/** Why the latest correction did not apply (shown in the Manual correction status line). */
export type EditNotice = EditFailure | 'pick-two' | 'pick-one' | 'read-only' | 'draw-cut' | 'saving';

/** A request for the editing pane to show a plane rectangle; `nonce` makes repeated requests distinct. */
export interface FocusBox extends Bounds {
  nonce: number;
}

interface SegmentationState {
  params: ParamDrafts | null;
  device: Device;
  /** Run compared with the open run; null follows the open run's parent. */
  compareRun: string | null;
  mode: CompareMode;
  /** Shared pan and zoom; null fits the plane. */
  view: PaneView | null;
  focus: FocusBox | null;
  tool: EditTool;
  brushSize: number;
  /** Label painted by brush, fill and polygon; null paints a new label. */
  activeLabel: number | null;
  /** Labels picked for merge, split or delete. */
  picked: number[];
  /** Vertices of the polygon being drawn. */
  polygon: Point[];
  notice: EditNotice | null;
  draft: LabelDraft | null;
  /** Run whose labels the draft edits. */
  draftRun: string | null;
  /** Bumped on every draft change (render key; the draft itself tracks the changed area). */
  draftVersion: number;
  /** A Save as child run is uploading the draft: the draft is read-only until it finishes. */
  saving: boolean;

  setParams: (params: ParamDrafts) => void;
  setParam: (field: ParamField, value: string) => void;
  setDevice: (device: Device) => void;
  setCompareRun: (runId: string | null) => void;
  setMode: (mode: CompareMode) => void;
  setView: (view: PaneView | null) => void;
  requestFocus: (box: Bounds) => void;
  setTool: (tool: EditTool) => void;
  setBrushSize: (size: number) => void;
  setActiveLabel: (label: number | null) => void;
  setPicked: (labels: number[]) => void;
  togglePicked: (label: number) => void;
  setPolygon: (points: Point[]) => void;
  setNotice: (notice: EditNotice | null) => void;
  loadDraft: (runId: string, labels: LabelArray) => void;
  /** Records a draft change for repainting. */
  touchDraft: () => void;
  discardDraft: () => void;
  setSaving: (saving: boolean) => void;
}

export const useSegmentation = create<SegmentationState>()((set) => ({
  params: null,
  device: 'auto',
  compareRun: null,
  mode: 'split',
  view: null,
  focus: null,
  tool: 'navigate',
  brushSize: 6,
  activeLabel: null,
  picked: [],
  polygon: [],
  notice: null,
  draft: null,
  draftRun: null,
  draftVersion: 0,
  saving: false,

  setParams: (params) => set({ params }),
  setParam: (field, value) => set((s) => (s.params ? { params: { ...s.params, [field]: value } } : {})),
  setDevice: (device) => set({ device }),
  setCompareRun: (compareRun) => set({ compareRun }),
  setMode: (mode) => set({ mode }),
  setView: (view) => set({ view }),
  requestFocus: (box) => set((s) => ({ focus: { ...box, nonce: (s.focus?.nonce ?? 0) + 1 } })),
  setTool: (tool) =>
    set((s) => {
      // A brush or eraser stroke still in progress (tool switched mid-drag) is abandoned, not left open.
      if (s.draft?.stroking) {
        s.draft.cancelStroke();
        return { tool, polygon: [], notice: null, draftVersion: s.draftVersion + 1 };
      }
      return { tool, polygon: [], notice: null };
    }),
  setBrushSize: (size) => set({ brushSize: Math.min(BRUSH_MAX, Math.max(BRUSH_MIN, Math.round(size))) }),
  setActiveLabel: (activeLabel) => set({ activeLabel }),
  setPicked: (picked) => set({ picked }),
  togglePicked: (label) =>
    set((s) => ({ picked: s.picked.includes(label) ? s.picked.filter((l) => l !== label) : [...s.picked, label] })),
  setPolygon: (polygon) => set({ polygon }),
  setNotice: (notice) => set({ notice }),
  loadDraft: (runId, labels) =>
    set((s) => ({
      draft: new LabelDraft(labels),
      draftRun: runId,
      draftVersion: s.draftVersion + 1,
      picked: [],
      polygon: [],
      activeLabel: null,
      notice: null,
    })),
  touchDraft: () => set((s) => ({ draftVersion: s.draftVersion + 1 })),
  discardDraft: () =>
    set((s) => ({ draft: null, draftRun: null, draftVersion: s.draftVersion + 1, picked: [], polygon: [], notice: null })),
  setSaving: (saving) => set({ saving }),
}));

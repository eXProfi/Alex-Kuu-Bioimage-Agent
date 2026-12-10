/**
 * Compare runs (task_0011, control C8, scenario W2) and the editing canvas of
 * Manual correction (control C9, scenario W1). The open run is run B; run A is
 * its parent unless the user picks another run of the same plane. Modes:
 * Split (side by side, B editable), Flicker (A and B alternate in one pane),
 * Difference (categories of the backend matching at IoU 0.5: added, removed,
 * merged, split) and Contours only (Split without fills). Every pane shares
 * one pan and zoom.
 */

import { Columns2, Pause, Play, SquareDashed, Blend, Film } from 'lucide-react';
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { urls } from '../../api/client';
import { useCompare, useCompareObjects, useLabels } from '../../api/queries';
import type { RunManifest, RunSummary } from '../../api/types';
import { shortRunId } from '../../lib/format';
import { Palette } from '../../lib/labelColors';
import { rasterLine, type Bounds, type LabelDraft, type Point } from '../../lib/labelDraft';
import { DIFF_COLORS, diffIndex, paintDifference, paintLabels, withRim, type DiffCategory } from '../../lib/labelRender';
import { useSegmentation, type CompareMode } from '../../state/segmentation';
import { Button, Panel } from '../ui';
import { applyEdit, closePolygon, editableDraft, paintLabel } from './edit';
import { LabelPane, type PaneLayer, type PaneTool } from './LabelPane';

const FILL_ALPHA = 110;
const FLICKER_MS = 700;
const DIFF_ORDER: readonly DiffCategory[] = ['added', 'removed', 'merged', 'split'];

/** Full-plane RGBA bitmap painted in place and drawn by the panes. */
class Layer {
  readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly image: ImageData;
  version = 0;

  constructor(
    readonly width: number,
    readonly height: number,
  ) {
    this.canvas = document.createElement('canvas');
    this.canvas.width = width;
    this.canvas.height = height;
    this.ctx = this.canvas.getContext('2d')!;
    this.image = this.ctx.createImageData(width, height);
  }

  paint(bounds: Bounds | null, painter: (rgba: Uint8ClampedArray, b: Bounds) => void): void {
    const b = bounds ?? { x0: 0, y0: 0, x1: this.width, y1: this.height };
    if (b.x1 <= b.x0 || b.y1 <= b.y0) return;
    painter(this.image.data, b);
    this.ctx.putImageData(this.image, 0, 0, b.x0, b.y0, b.x1 - b.x0, b.y1 - b.y0);
    this.version += 1;
  }
}

function useLayer(width: number, height: number): Layer | null {
  return useMemo(() => (width > 0 && height > 0 ? new Layer(width, height) : null), [width, height]);
}

/** Loads a run's grey analysis plane (`plane.png`). */
function usePlaneImage(runId: string | null): HTMLImageElement | null {
  const [loaded, setLoaded] = useState<{ runId: string; image: HTMLImageElement } | null>(null);
  useEffect(() => {
    if (!runId) return;
    const image = new Image();
    image.onload = () => setLoaded({ runId, image });
    image.src = urls.planePng(runId);
    return () => {
      image.onload = null;
    };
  }, [runId]);
  return loaded && loaded.runId === runId ? loaded.image : null;
}

/** "diameter 17" / "manual edit" summary of a run for pane titles and the run picker. */
export function useRunDetail() {
  const { t } = useTranslation();
  return useCallback(
    (run: Pick<RunManifest, 'params' | 'edit_source' | 'engine'> | null): string => {
      if (!run) return '';
      if (run.edit_source === 'manual-edit' || run.engine?.name === 'manual-edit') return t('seg.compare.manualEdit');
      const d = run.params.diameter_px;
      return `${t(`engines.${run.params.engine}`)} · ${d == null ? t('seg.compare.diameterAuto') : t('seg.compare.diameter', { value: d })}`;
    },
    [t],
  );
}

/** Most frequent non-zero label under the cut line (the object a split acts on when none is picked). */
function labelUnderCut(draft: LabelDraft, a: Point, b: Point): number {
  const counts = new Map<number, number>();
  for (const p of rasterLine(a, b)) {
    const v = draft.labelAt(p.x, p.y);
    if (v) counts.set(v, (counts.get(v) ?? 0) + 1);
  }
  let best = 0;
  let bestCount = 0;
  for (const [label, count] of counts) if (count > bestCount) [best, bestCount] = [label, count];
  return best;
}

interface ComparePanelProps {
  runB: RunManifest | null;
  runA: RunManifest | null;
  candidates: RunSummary[];
  /** Server labels of B (the draft starts from them). */
  editable: boolean;
}

export function ComparePanel({ runB, runA, candidates, editable }: ComparePanelProps) {
  const { t, i18n } = useTranslation();
  const detail = useRunDetail();
  const mode = useSegmentation((s) => s.mode);
  const setMode = useSegmentation((s) => s.setMode);
  const setCompareRun = useSegmentation((s) => s.setCompareRun);
  const view = useSegmentation((s) => s.view);
  const setView = useSegmentation((s) => s.setView);
  const focus = useSegmentation((s) => s.focus);
  const tool = useSegmentation((s) => s.tool);
  const brushSize = useSegmentation((s) => s.brushSize);
  const picked = useSegmentation((s) => s.picked);
  const polygon = useSegmentation((s) => s.polygon);
  const draft = useSegmentation((s) => s.draft);
  const draftRun = useSegmentation((s) => s.draftRun);
  const draftVersion = useSegmentation((s) => s.draftVersion);

  const bId = runB?.status === 'succeeded' ? runB.run_id : null;
  const aId = runA?.status === 'succeeded' ? runA.run_id : null;
  const labelsB = useLabels(bId);
  const labelsA = useLabels(aId);
  const report = useCompare(aId, bId);
  const objects = useCompareObjects(aId, bId);
  const image = usePlaneImage(bId);
  const [phase, setPhase] = useState<'a' | 'b'>('b');
  const [playing, setPlaying] = useState(true);
  const [hover, setHover] = useState<Point | null>(null);
  const [cut, setCut] = useState<{ a: Point; b: Point } | null>(null);
  /** The draft a brush or eraser stroke began on: its pointer-up ends the stroke there. */
  const strokeDraft = useRef<LabelDraft | null>(null);

  const width = runB?.input.shape[1] ?? 0;
  const height = runB?.input.shape[0] ?? 0;
  const layerA = useLayer(width, height);
  const layerB = useLayer(width, height);
  const layerDiff = useLayer(width, height);
  const palette = useMemo(() => new Palette(), []);
  const draftData = draft && draftRun === bId ? draft.data : null;
  const bData = draftData ?? labelsB.data?.data ?? null;
  const compareMode: CompareMode = aId ? mode : 'split';
  const fillAlpha = compareMode === 'contours' ? 0 : FILL_ALPHA;
  const pickedKey = picked.join(',');
  const highlight = useMemo(() => new Set(pickedKey ? pickedKey.split(',').map(Number) : []), [pickedKey]);

  // Layers paint in layout effects, which run before the panes' draw effects of the same commit.
  // A pick or merge repaints only the boxes of the labels whose highlight changed (a full 4096² repaint
  // takes about a third of a second); edits repaint the area the draft reports as changed.
  const paintedB = useRef<{ data: Uint32Array | null; alpha: number; highlight: ReadonlySet<number>; layer: Layer | null }>({
    data: null,
    alpha: -1,
    highlight: new Set(),
    layer: null,
  });
  useLayoutEffect(() => {
    if (!layerB || !bData || bData.length !== width * height) return;
    const last = paintedB.current;
    const full = last.data !== bData || last.alpha !== fillAlpha || last.layer !== layerB || (!draftData && last.highlight !== highlight);
    const style = { fillAlpha, contours: true, highlight };
    const paint = (bounds: Bounds | null) => layerB.paint(bounds, (rgba, b) => paintLabels(rgba, bData, width, height, b, style, palette));
    if (full) {
      if (draftData) draft?.takeDirty();
      paint(null);
    } else if (draftData && draft) {
      const dirty = draft.takeDirty();
      if (dirty) paint(withRim(dirty, width, height));
      if (last.highlight !== highlight) {
        for (const label of new Set([...last.highlight, ...highlight])) {
          if (last.highlight.has(label) === highlight.has(label)) continue;
          const box = draft.boxOf(label);
          if (box) paint(withRim(box, width, height));
        }
      }
    }
    paintedB.current = { data: bData, alpha: fillAlpha, highlight, layer: layerB };
  }, [layerB, bData, draftData, draft, draftVersion, fillAlpha, highlight, palette, width, height]);

  const aData = labelsA.data && labelsA.data.data.length === width * height ? labelsA.data.data : null;
  const paintedA = useRef<{ data: Uint32Array | null; alpha: number; layer: Layer | null }>({ data: null, alpha: -1, layer: null });
  useLayoutEffect(() => {
    if (!layerA || !aData) return;
    const last = paintedA.current;
    if (last.data === aData && last.alpha === fillAlpha && last.layer === layerA) return;
    layerA.paint(null, (rgba, b) => paintLabels(rgba, aData, width, height, b, { fillAlpha, contours: true, highlight: new Set() }, palette));
    paintedA.current = { data: aData, alpha: fillAlpha, layer: layerA };
  }, [layerA, aData, fillAlpha, palette, width, height]);

  const index = useMemo(() => (objects.data ? diffIndex(objects.data) : null), [objects.data]);
  const serverB = labelsB.data && labelsB.data.data.length === width * height ? labelsB.data.data : null;
  const paintedDiff = useRef<{ index: object | null; layer: Layer | null }>({ index: null, layer: null });
  useLayoutEffect(() => {
    if (compareMode !== 'difference' || !layerDiff || !aData || !serverB || !index) return;
    if (paintedDiff.current.index === index && paintedDiff.current.layer === layerDiff) return;
    layerDiff.paint(null, (rgba, b) => paintDifference(rgba, aData, serverB, width, height, b, index, FILL_ALPHA));
    paintedDiff.current = { index, layer: layerDiff };
  }, [compareMode, layerDiff, aData, serverB, index, width, height]);

  useEffect(() => {
    if (compareMode !== 'flicker' || !playing) return;
    const timer = window.setInterval(() => setPhase((p) => (p === 'a' ? 'b' : 'a')), FLICKER_MS);
    return () => window.clearInterval(timer);
  }, [compareMode, playing]);

  const asLayer = (layer: Layer | null, version: number): PaneLayer | null => (layer ? { canvas: layer.canvas, version } : null);
  const paneB = asLayer(layerB, draftVersion * 1000 + (layerB?.version ?? 0));
  const paneA = asLayer(layerA, layerA?.version ?? 0);
  const paneDiff = asLayer(layerDiff, layerDiff?.version ?? 0);

  // ----------------------------------------------------------------------- tools on run B
  const canEdit = editable && Boolean(draftData) && (compareMode === 'split' || compareMode === 'contours' || !aId);
  const select = (p: Point, additive: boolean) => {
    const d = editableDraft();
    const s = useSegmentation.getState();
    const label = d ? d.labelAt(p.x, p.y) : 0;
    if (!label) {
      if (!additive) s.setPicked([]);
      return;
    }
    if (additive) s.togglePicked(label);
    else s.setPicked(s.picked.length === 1 && s.picked[0] === label ? [] : [label]);
  };
  const paneTool: PaneTool | null = !canEdit
    ? null
    : tool === 'brush' || tool === 'eraser'
      ? {
          id: tool,
          cursor: 'crosshair',
          down: (p) => {
            const d = editableDraft();
            if (!d) return false;
            const label = paintLabel(d);
            if (tool === 'brush') useSegmentation.getState().setActiveLabel(label);
            d.beginStroke(tool === 'brush' ? 'paint' : 'erase', label, p, useSegmentation.getState().brushSize);
            strokeDraft.current = d;
            useSegmentation.getState().touchDraft();
            return true;
          },
          move: (p) => {
            if (strokeDraft.current?.strokeTo(p)) useSegmentation.getState().touchDraft();
          },
          up: (p) => {
            const d = strokeDraft.current;
            strokeDraft.current = null;
            if (!d?.stroking) return;
            d.strokeTo(p);
            // The stroke becomes a history entry of the draft it began on, if that is still the open run's draft.
            if (d === editableDraft()) applyEdit((x) => x.endStroke());
            else d.cancelStroke();
            useSegmentation.getState().touchDraft();
          },
          cancel: () => {
            const d = strokeDraft.current;
            strokeDraft.current = null;
            if (d?.cancelStroke()) useSegmentation.getState().touchDraft();
          },
        }
      : tool === 'split'
        ? {
            id: tool,
            cursor: 'crosshair',
            down: (p) => {
              setCut({ a: p, b: p });
              return true;
            },
            move: (p) => setCut((c) => (c ? { a: c.a, b: p } : c)),
            up: (p) => {
              setCut(null);
              const d = editableDraft();
              if (!d) return;
              const s = useSegmentation.getState();
              const start = cut?.a ?? p;
              const label = s.picked.length === 1 ? s.picked[0]! : labelUnderCut(d, start, p);
              const result = applyEdit((x) => x.split(label, [start, p]));
              if (result?.ok) s.setPicked(result.entry.labels);
            },
            cancel: () => setCut(null),
          }
        : {
            id: tool,
            cursor: tool === 'navigate' ? 'grab' : tool === 'pick' ? 'copy' : 'pointer',
            down: () => false,
            click: (p, e) => {
              const d = editableDraft();
              const s = useSegmentation.getState();
              if (!d) return;
              if (tool === 'fill') {
                const label = paintLabel(d);
                const result = applyEdit((x) => x.fill(p, label));
                if (result?.ok) s.setActiveLabel(label);
              } else if (tool === 'polygon') s.setPolygon([...s.polygon, p]);
              else if (tool === 'pick') {
                const label = d.labelAt(p.x, p.y);
                s.setActiveLabel(label || null);
                s.setPicked(label ? [label] : []);
              } else select(p, tool === 'merge' || e.shiftKey);
            },
            doubleClick: () => {
              if (tool === 'polygon' && useSegmentation.getState().polygon.length >= 3) closePolygon();
            },
          };

  const decorate = (ctx: CanvasRenderingContext2D, zoom: number) => {
    ctx.lineWidth = 1.5 / zoom;
    if (polygon.length) {
      ctx.strokeStyle = '#ffd34d';
      ctx.beginPath();
      polygon.forEach((p, i) => (i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
      if (hover && tool === 'polygon') ctx.lineTo(hover.x, hover.y);
      ctx.stroke();
      ctx.fillStyle = '#ffd34d';
      for (const p of polygon) ctx.fillRect(p.x - 2 / zoom, p.y - 2 / zoom, 4 / zoom, 4 / zoom);
    }
    if (cut) {
      ctx.strokeStyle = '#ff5fb0';
      ctx.setLineDash([4 / zoom, 3 / zoom]);
      ctx.beginPath();
      ctx.moveTo(cut.a.x, cut.a.y);
      ctx.lineTo(cut.b.x, cut.b.y);
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (hover && canEdit && (tool === 'brush' || tool === 'eraser')) {
      ctx.strokeStyle = tool === 'brush' ? '#ffffff' : '#ff8a8a';
      ctx.beginPath();
      ctx.arc(hover.x, hover.y, brushSize / 2, 0, Math.PI * 2);
      ctx.stroke();
    }
  };
  const decorateKey = `${polygon.length}|${cut ? `${cut.b.x},${cut.b.y}` : ''}|${hover ? `${hover.x},${hover.y}` : ''}|${tool}|${brushSize}`;

  // ----------------------------------------------------------------------- render
  const pixelUm = runB?.input.pixel_size?.x ?? null;
  const matching = report.data?.matching ?? null;
  const counts: Record<DiffCategory, number | null> = {
    added: objects.data?.added.length ?? null,
    removed: objects.data?.removed.length ?? null,
    merged: objects.data?.merged.length ?? null,
    split: objects.data?.split.length ?? null,
  };
  const roleA = runA && runB?.parent_run === runA.run_id ? t('seg.compare.parentRun') : t('seg.compare.comparedRun');
  const roleB = runA && runB?.parent_run === runA.run_id ? t('seg.compare.childRun') : t('seg.compare.openRun');
  const titleA = runA ? `${roleA} …${shortRunId(runA.run_id)} · ${detail(runA)}` : '';
  const titleB = runB ? `${roleB} …${shortRunId(runB.run_id)} · ${detail(runB)}${draft && draftRun === bId && draft.dirty ? ` · ${t('seg.compare.edited')}` : ''}` : '';
  const hoverLabel = hover && bData ? labelAtData(bData, width, height, hover) : 0;

  const modes: Array<{ id: CompareMode; icon: React.ReactNode }> = [
    { id: 'split', icon: <Columns2 size={14} aria-hidden="true" /> },
    { id: 'flicker', icon: <Film size={14} aria-hidden="true" /> },
    { id: 'difference', icon: <Blend size={14} aria-hidden="true" /> },
    { id: 'contours', icon: <SquareDashed size={14} aria-hidden="true" /> },
  ];
  const numberFormat = new Intl.NumberFormat(i18n.language);

  let body: React.ReactNode;
  if (!runB) body = <p className="muted pad">{t('seg.compare.noRun')}</p>;
  else if (runB.status !== 'succeeded') body = <p className="muted pad">{t('seg.compare.failedRun', { code: runB.error?.code ?? '' })}</p>;
  else {
    const paneProps = { width, height, image, view, onView: setView, pixelUm };
    const editPane = (
      <LabelPane
        {...paneProps}
        testId="seg-pane-b"
        title={titleB}
        ariaLabel={t('seg.compare.paneLabel', { title: titleB })}
        layer={paneB}
        tool={paneTool}
        decorate={decorate}
        decorateKey={decorateKey}
        onHover={setHover}
        focus={focus}
      />
    );
    if (!aId) body = <div className="seg-panes single">{editPane}</div>;
    else if (compareMode === 'flicker') {
      const showA = phase === 'a';
      body = (
        <div className="seg-panes single">
          <LabelPane
            {...paneProps}
            testId="seg-pane-flicker"
            title={showA ? titleA : titleB}
            ariaLabel={t('seg.compare.paneLabel', { title: t('seg.compare.flickerLabel') })}
            layer={showA ? paneA : paneB}
            focus={focus}
          />
        </div>
      );
    } else if (compareMode === 'difference') {
      body = (
        <div className="seg-panes single">
          <LabelPane
            {...paneProps}
            testId="seg-pane-diff"
            title={t('seg.compare.diffTitle', { a: shortRunId(aId), b: shortRunId(bId!) })}
            ariaLabel={t('seg.compare.paneLabel', { title: t('seg.compare.modes.difference') })}
            layer={paneDiff}
            focus={focus}
          />
        </div>
      );
    } else {
      body = (
        <div className="seg-panes">
          <LabelPane {...paneProps} testId="seg-pane-a" title={titleA} ariaLabel={t('seg.compare.paneLabel', { title: titleA })} layer={paneA} />
          {editPane}
        </div>
      );
    }
  }

  return (
    <Panel
      title={t('seg.compare.title')}
      className="seg-compare"
      actions={
        <label className="seg-compare-pick">
          <span className="muted small">{t('seg.compare.with')}</span>
          <select
            className="select"
            value={aId ?? ''}
            disabled={!runB || candidates.length === 0}
            onChange={(e) => setCompareRun(e.target.value || null)}
          >
            <option value="">{t('seg.compare.none')}</option>
            {runA && !candidates.some((c) => c.run_id === runA.run_id) ? (
              <option value={runA.run_id}>{`…${shortRunId(runA.run_id)} · ${detail(runA)}${runB?.parent_run === runA.run_id ? ` · ${t('seg.compare.parent')}` : ''}`}</option>
            ) : null}
            {candidates.map((c) => (
              <option key={c.run_id} value={c.run_id}>
                {`…${shortRunId(c.run_id)} · ${t(`engines.${c.engine}`)}${c.object_count != null ? ` · ${t('seg.compare.objects', { count: c.object_count })}` : ''}${runB?.parent_run === c.run_id ? ` · ${t('seg.compare.parent')}` : ''}`}
              </option>
            ))}
          </select>
        </label>
      }
    >
      <div className="seg-modes" role="group" aria-label={t('seg.compare.modesLabel')}>
        {modes.map((m) => (
          <Button
            key={m.id}
            icon={m.icon}
            pressed={compareMode === m.id}
            disabledReason={!aId && m.id !== 'split' ? t('seg.compare.needRunA') : null}
            onClick={() => setMode(m.id)}
          >
            {t(`seg.compare.modes.${m.id}`)}
          </Button>
        ))}
        {compareMode === 'flicker' ? (
          <Button
            variant="ghost"
            icon={playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
            onClick={() => setPlaying(!playing)}
          >
            {playing ? t('seg.compare.pause') : t('seg.compare.play')}
          </Button>
        ) : null}
        {hover && bData ? (
          <span className="muted small mono seg-hover" aria-live="off">
            {`x ${Math.floor(hover.x)} · y ${Math.floor(hover.y)} · ${hoverLabel ? `#${hoverLabel}` : t('seg.compare.background')}`}
          </span>
        ) : null}
      </div>
      {body}
      {aId ? (
        <div className="seg-diff-bar">
          <span className="muted small">{t('seg.compare.differenceLabel')}</span>
          <ul className="seg-legend" data-testid="diff-legend" aria-label={t('seg.compare.legendLabel')}>
            {DIFF_ORDER.map((category) => (
              <li key={category} data-category={category}>
                <span className="seg-swatch" style={{ background: `rgb(${DIFF_COLORS[category].join(',')})` }} aria-hidden="true" />
                {t(`seg.compare.categories.${category}`)}
                <strong className="mono" data-testid={`diff-${category}`}>
                  {counts[category] === null ? '…' : numberFormat.format(counts[category])}
                </strong>
              </li>
            ))}
          </ul>
          <span className="small seg-match" data-testid="match-stats">
            {matching && report.data
              ? t('seg.compare.stats', {
                  a: numberFormat.format(report.data.object_count_a ?? 0),
                  b: numberFormat.format(report.data.object_count_b ?? 0),
                  matched: numberFormat.format(matching.matched),
                  merged: numberFormat.format(matching.merged),
                  split: numberFormat.format(matching.split),
                })
              : report.isLoading
                ? t('common.loading')
                : null}
          </span>
          {draft && draftRun === bId && draft.dirty ? <span className="muted small">{t('seg.compare.savedOnly')}</span> : null}
        </div>
      ) : null}
    </Panel>
  );
}

function labelAtData(data: Uint32Array, width: number, height: number, p: Point): number {
  const x = Math.floor(p.x);
  const y = Math.floor(p.y);
  if (x < 0 || y < 0 || x >= width || y >= height) return 0;
  return data[y * width + x]!;
}

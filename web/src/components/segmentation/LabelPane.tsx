/**
 * One canvas pane of Compare runs (task_0011): the run's grey analysis plane
 * with a label overlay, drawn pixel-exact (no smoothing) under a pan and zoom
 * shared by every pane. Wheel zooms about the pointer; dragging pans when no
 * correction tool takes the pointer (or with the middle button or Space held);
 * arrow keys pan, + and − zoom and 0 fits the plane.
 */

import { Maximize, Minus, Plus } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import type { Point } from '../../lib/labelDraft';
import { computeScaleBar, scaleUnitKey } from '../../lib/scaleBar';
import type { FocusBox, PaneView } from '../../state/segmentation';
import { IconButton } from '../ui';

export const MAX_ZOOM = 32;
/** Pointer travel below which a press and release counts as a click, not a pan. */
const CLICK_SLOP_PX = 4;

/** Pointer handling of a correction tool; `down` returns false to let the drag pan instead. */
export interface PaneTool {
  /** Which tool this is: a drag ends (`cancel`) when the tool with this ID goes away mid-drag. */
  id: string;
  cursor: string;
  down: (p: Point, e: React.PointerEvent<HTMLCanvasElement>) => boolean;
  move?: (p: Point, e: React.PointerEvent<HTMLCanvasElement>) => void;
  up?: (p: Point, e: React.PointerEvent<HTMLCanvasElement>) => void;
  /** A press and release without dragging, when `down` declined the pointer. */
  click?: (p: Point, e: React.PointerEvent<HTMLCanvasElement>) => void;
  doubleClick?: (p: Point) => void;
  /** Abandons a drag whose pointer-up will not reach this tool (tool switched, pane unmounted). */
  cancel?: () => void;
}

/** A finished overlay bitmap of the whole plane. */
export interface PaneLayer {
  canvas: HTMLCanvasElement;
  version: number;
}

interface LabelPaneProps {
  title: ReactNode;
  ariaLabel: string;
  width: number;
  height: number;
  image: HTMLImageElement | null;
  layer: PaneLayer | null;
  /** Shared view; null fits the plane into the pane. */
  view: PaneView | null;
  onView: (view: PaneView) => void;
  /** Micrometres per analysis pixel, for the scale bar. */
  pixelUm: number | null;
  tool?: PaneTool | null;
  /** Extra vector drawing in plane coordinates (polygon in progress, cut line, brush outline). */
  decorate?: (ctx: CanvasRenderingContext2D, zoom: number) => void;
  decorateKey?: unknown;
  onHover?: (p: Point | null) => void;
  /** A rectangle to zoom to (QC findings); handled once per nonce. */
  focus?: FocusBox | null;
  testId?: string;
}

export function fitView(width: number, height: number, cw: number, ch: number): PaneView {
  const zoom = Math.max(1e-3, Math.min(cw / width, ch / height) * 0.98);
  return { cx: width / 2, cy: height / 2, zoom };
}

/** View showing plane rectangle (x0, y0)–(x1, y1) with a margin, never above MAX_ZOOM. */
export function viewOfBox(box: { x0: number; y0: number; x1: number; y1: number }, cw: number, ch: number): PaneView {
  const w = Math.max(8, box.x1 - box.x0);
  const h = Math.max(8, box.y1 - box.y0);
  const zoom = Math.min(MAX_ZOOM, Math.min(cw / (w * 3), ch / (h * 3)));
  return { cx: (box.x0 + box.x1) / 2, cy: (box.y0 + box.y1) / 2, zoom };
}

export function LabelPane({
  title,
  ariaLabel,
  width,
  height,
  image,
  layer,
  view,
  onView,
  pixelUm,
  tool,
  decorate,
  decorateKey,
  onHover,
  focus,
  testId,
}: LabelPaneProps) {
  const { t, i18n } = useTranslation();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  /** The press being dragged: its screen and plane point, the view then and, for a tool, its ID and cancel. */
  const drag = useRef<{ mode: 'pan' | 'tool'; x: number; y: number; p: Point; start: PaneView; toolId: string | null; cancel?: () => void } | null>(null);
  const toolId = tool?.id ?? null;
  const space = useRef(false);

  useEffect(() => {
    const el = boxRef.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      setSize({ w: Math.round(entry.contentRect.width), h: Math.round(entry.contentRect.height) });
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.code === 'Space') space.current = true;
    };
    const up = (e: KeyboardEvent) => {
      if (e.code === 'Space') space.current = false;
    };
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
    };
  }, []);

  // A tool drag in progress ends when its tool goes away (shortcut mid-stroke, run switched, read-only).
  useEffect(() => {
    const d = drag.current;
    if (d?.mode === 'tool' && d.toolId !== toolId) {
      drag.current = null;
      d.cancel?.();
    }
  }, [toolId]);
  useEffect(
    () => () => {
      const d = drag.current;
      drag.current = null;
      if (d?.mode === 'tool') d.cancel?.();
    },
    [],
  );

  useEffect(() => {
    if (!focus || size.w === 0 || size.h === 0) return;
    onView(viewOfBox(focus, size.w, size.h));
    // Only a new request moves the view; a later resize keeps the user's position.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus?.nonce, size.w > 0 && size.h > 0]);

  const fitted = size.w > 0 && size.h > 0 ? fitView(width, height, size.w, size.h) : null;
  const current = view ?? fitted;
  const minZoom = fitted ? fitted.zoom / 4 : 1e-3;

  const toPlane = useCallback(
    (clientX: number, clientY: number): Point | null => {
      const canvas = canvasRef.current;
      if (!canvas || !current) return null;
      const r = canvas.getBoundingClientRect();
      return { x: (clientX - r.left - r.width / 2) / current.zoom + current.cx, y: (clientY - r.top - r.height / 2) / current.zoom + current.cy };
    },
    [current],
  );

  const zoomBy = useCallback(
    (factor: number, anchor?: Point) => {
      if (!current) return;
      const zoom = Math.min(MAX_ZOOM, Math.max(minZoom, current.zoom * factor));
      const a = anchor ?? { x: current.cx, y: current.cy };
      const k = current.zoom / zoom;
      onView({ cx: a.x + (current.cx - a.x) * k, cy: a.y + (current.cy - a.y) * k, zoom });
    },
    [current, minZoom, onView],
  );

  // Draw.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !current || size.w === 0) return;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(size.w * dpr) || canvas.height !== Math.round(size.h * dpr)) {
      canvas.width = Math.round(size.w * dpr);
      canvas.height = Math.round(size.h * dpr);
    }
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = '#05080d';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    const s = current.zoom * dpr;
    ctx.setTransform(s, 0, 0, s, canvas.width / 2 - current.cx * s, canvas.height / 2 - current.cy * s);
    ctx.imageSmoothingEnabled = false;
    if (image) ctx.drawImage(image, 0, 0, width, height);
    if (layer) ctx.drawImage(layer.canvas, 0, 0, width, height);
    if (decorate) decorate(ctx, current.zoom);
  }, [current, size, image, layer, layer?.version, width, height, decorate, decorateKey]);

  const onWheel = (e: React.WheelEvent<HTMLCanvasElement>) => {
    const p = toPlane(e.clientX, e.clientY);
    if (!p) return;
    zoomBy(e.deltaY < 0 ? 1.25 : 0.8, p);
  };

  // Wheel zoom must not scroll the page.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const stop = (e: WheelEvent) => e.preventDefault();
    canvas.addEventListener('wheel', stop, { passive: false });
    return () => canvas.removeEventListener('wheel', stop);
  }, []);

  const onPointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const p = toPlane(e.clientX, e.clientY);
    if (!p || !current) return;
    // Focus for the keyboard without scrolling: a scroll would move the canvas under a pointer that is already down.
    e.currentTarget.focus({ preventScroll: true });
    const panGesture = e.button === 1 || (e.button === 0 && space.current);
    if (!panGesture && e.button === 0 && tool && tool.down(p, e)) {
      drag.current = { mode: 'tool', x: e.clientX, y: e.clientY, p, start: current, toolId: tool.id, cancel: tool.cancel };
    } else if (e.button === 0 || e.button === 1) {
      drag.current = { mode: 'pan', x: e.clientX, y: e.clientY, p, start: current, toolId: tool?.id ?? null };
    } else return;
    e.currentTarget.setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const p = toPlane(e.clientX, e.clientY);
    onHover?.(p);
    const d = drag.current;
    if (!d || !p) return;
    if (d.mode === 'pan') {
      onView({ cx: d.start.cx - (e.clientX - d.x) / d.start.zoom, cy: d.start.cy - (e.clientY - d.y) / d.start.zoom, zoom: d.start.zoom });
    } else if (tool?.id === d.toolId) tool.move?.(p, e);
  };

  const onPointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const d = drag.current;
    drag.current = null;
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    const p = toPlane(e.clientX, e.clientY);
    if (!d || !p) return;
    if (d.mode === 'tool') {
      if (tool?.id === d.toolId) tool.up?.(p, e);
      else d.cancel?.();
    }
    // A click acts where the button went down (the plane point mapped then).
    else if (e.type === 'pointerup' && e.button === 0 && Math.hypot(e.clientX - d.x, e.clientY - d.y) < CLICK_SLOP_PX) tool?.click?.(d.p, e);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLCanvasElement>) => {
    if (!current || e.ctrlKey || e.metaKey || e.altKey) return;
    const step = 64 / current.zoom;
    const pan: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const move = pan[e.key];
    if (move) onView({ ...current, cx: current.cx + move[0], cy: current.cy + move[1] });
    else if (e.key === '+' || e.key === '=') zoomBy(1.25);
    else if (e.key === '-') zoomBy(0.8);
    else if (e.key === '0') onView(fitted ?? current);
    else return;
    e.preventDefault();
  };

  const bar = current ? computeScaleBar(pixelUm, current.zoom, 110) : null;
  const percent = current ? Math.round(current.zoom * 100) : null;

  return (
    <figure className="seg-pane" data-testid={testId}>
      <figcaption className="seg-pane-title">{title}</figcaption>
      <div className="seg-pane-body" ref={boxRef}>
        <canvas
          ref={canvasRef}
          className="seg-canvas"
          style={{ cursor: tool?.cursor ?? 'grab' }}
          tabIndex={0}
          aria-label={ariaLabel}
          role="img"
          onWheel={onWheel}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          onPointerLeave={() => onHover?.(null)}
          onDoubleClick={(e) => {
            const p = toPlane(e.clientX, e.clientY);
            if (p) tool?.doubleClick?.(p);
          }}
          onKeyDown={onKeyDown}
        />
        {bar ? (
          <div className="seg-scalebar" aria-hidden="true">
            <span className="seg-scalebar-line" style={{ width: bar.lengthPx }} />
            <span>
              {new Intl.NumberFormat(i18n.language).format(bar.value)} {t(`units.${scaleUnitKey(bar.unit)}`)}
            </span>
          </div>
        ) : null}
        <div className="seg-zoom">
          <IconButton label={t('seg.compare.zoomOut')} icon={<Minus size={13} aria-hidden="true" />} onClick={() => zoomBy(0.8)} />
          <span className="mono small" data-testid={testId ? `${testId}-zoom` : undefined}>
            {percent === null ? '—' : `${percent}%`}
          </span>
          <IconButton label={t('seg.compare.zoomIn')} icon={<Plus size={13} aria-hidden="true" />} onClick={() => zoomBy(1.25)} />
          <IconButton label={t('seg.compare.fit')} icon={<Maximize size={13} aria-hidden="true" />} onClick={() => fitted && onView(fitted)} />
        </div>
      </div>
    </figure>
  );
}

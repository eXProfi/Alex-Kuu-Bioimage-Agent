/**
 * S3 viewer: OpenSeadragon over the server tile endpoints with image, label
 * fill and contour layers plus centroid markers (control C4, keys 1–4), label
 * opacity, zoom, fit,
 * screenshot, scale bar, navigator minimap, object click selection (control
 * C5) with the selected outline drawn as an SVG overlay, and hatched failed
 * tiles with retry.
 */

import { Camera, Circle, Contrast, Image as ImageIcon, Layers, Maximize, RotateCw, Spline, ZoomIn, ZoomOut } from 'lucide-react';
import { memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { api, toErrorPayload, urls } from '../../api/client';
import { MEASUREMENT_ROW_LIMIT, useMeasurements, useObjectDetails, useRun } from '../../api/queries';
import type { ChannelRender, ImageMetadata, ObjectDetail } from '../../api/types';
import type { PlaneState } from '../../lib/plane';
import { downloadBlob } from '../../lib/artifacts';
import { CENTROID_COLUMNS, type CentroidPoint, centroidPath, centroidPoints } from '../../lib/centroids';
import { encodeChannels } from '../../lib/tileGeometry';
import { computeScaleBar, scaleUnitKey } from '../../lib/scaleBar';
import { useSession } from '../../state/session';
import { useStudio } from '../../state/studio';
import { type FailedTile, ViewerController, type ViewportState } from '../../viewer/ViewerController';
import { IconButton, Tooltip } from '../ui';

interface ViewerProps {
  meta: ImageMetadata;
  t: number;
  z: number;
  renderChannels: ChannelRender[] | null;
  /** Run whose labels belong to the displayed image and plane (drawn and picked), or null. */
  labelRunId: string | null;
  /** Plane of the open run when the displayed plane differs from it. */
  runPlane: PlaneState | null;
  /** True while the open run's manifest is loading. */
  runLoading: boolean;
  onShowRunPlane: () => void;
  umPerPixel: number | null;
  runLabel: string | null;
}

/** Delays a value so rapid slider changes coalesce into one tile reload. */
function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [state, setState] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setState(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return state;
}

const SelectionOverlay = memo(function SelectionOverlay({ details, primary }: { details: ObjectDetail[]; primary: number | null }) {
  return (
    <>
      {details.map((d) => {
        const points = d.contour.map((p) => `${p.x},${p.y}`).join(' ');
        const isPrimary = d.label === primary;
        return (
          <g key={d.label} className={isPrimary ? 'sel-primary' : 'sel-secondary'}>
            <polygon points={points} className="sel-fill" />
            <polygon points={points} className="sel-halo" vectorEffect="non-scaling-stroke" />
            <polygon points={points} className="sel-line" vectorEffect="non-scaling-stroke" />
          </g>
        );
      })}
    </>
  );
});

/**
 * Centroid markers as four SVG paths (halo and dot for unselected and selected
 * objects) in the image-space overlay group, so pan and zoom move them with
 * the tiles while the non-scaling stroke keeps their screen size constant.
 */
const CentroidOverlay = memo(function CentroidOverlay({ points, selection, primary }: { points: CentroidPoint[]; selection: readonly number[]; primary: number | null }) {
  const paths = useMemo(() => {
    const selected = new Set(selection);
    return {
      rest: centroidPath(points, (l) => !selected.has(l)),
      secondary: centroidPath(points, (l) => selected.has(l) && l !== primary),
      primary: primary === null ? '' : centroidPath(points, (l) => l === primary),
    };
  }, [points, selection, primary]);
  return (
    <g className="centroids">
      <path d={paths.rest} className="centroid-halo" vectorEffect="non-scaling-stroke" />
      <path d={paths.rest} className="centroid-dot" vectorEffect="non-scaling-stroke" />
      <path d={paths.secondary + paths.primary} className="centroid-halo centroid-selected" vectorEffect="non-scaling-stroke" />
      <path d={paths.secondary} className="centroid-dot centroid-secondary" vectorEffect="non-scaling-stroke" />
      <path d={paths.primary} className="centroid-dot centroid-primary" vectorEffect="non-scaling-stroke" />
    </g>
  );
});

export function Viewer({ meta, t: plT, z, renderChannels, labelRunId, runPlane, runLoading, onShowRunPlane, umPerPixel, runLabel }: ViewerProps) {
  const { t, i18n } = useTranslation();
  const host = useRef<HTMLDivElement>(null);
  const overlayGroup = useRef<SVGGElement>(null);
  const hatchPattern = useRef<SVGPatternElement>(null);
  const [controller, setController] = useState<ViewerController | null>(null);
  const [zoomPx, setZoomPx] = useState(0);
  const [failed, setFailed] = useState<FailedTile[]>([]);
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const layers = useStudio((s) => s.layers);
  const toggleLayer = useStudio((s) => s.toggleLayer);
  const labelOpacity = useStudio((s) => s.labelOpacity);
  const setLabelOpacity = useStudio((s) => s.setLabelOpacity);
  const selection = useStudio((s) => s.selection);
  const select = useStudio((s) => s.select);
  const clearSelection = useStudio((s) => s.clearSelection);
  const setViewer = useStudio((s) => s.setViewer);
  const focusRequest = useSession((s) => s.focusRequest);

  // Latest values for controller callbacks without re-creating the viewer.
  const live = useRef({ labelRunId, ref: meta.ref, select, clearSelection, setViewer });
  useLayoutEffect(() => {
    live.current = { labelRunId, ref: meta.ref, select, clearSelection, setViewer };
  });
  // Object picks: a plain click supersedes every earlier pick still in flight; Shift+clicks accumulate.
  const picks = useRef({ issued: 0, lastPlain: 0 });

  const applyTransform = useCallback((state: ViewportState, ctl: ViewerController) => {
    const origin = ctl.imageToElement(0, 0);
    if (!origin || !overlayGroup.current) return;
    const k = state.screenPxPerPixel;
    overlayGroup.current.setAttribute('transform', `translate(${origin.x} ${origin.y}) scale(${k})`);
    hatchPattern.current?.setAttribute('patternTransform', `scale(${1 / k})`);
    setZoomPx((prev) => (Math.abs(prev - k) / Math.max(prev, 1e-9) > 0.002 ? k : prev));
  }, []);

  useEffect(() => {
    if (!host.current) return;
    let ctl: ViewerController | null = null;
    ctl = new ViewerController(
      host.current,
      {
        onViewport: (state) => {
          if (ctl) applyTransform(state, ctl);
        },
        onViewportSettled: (state) => {
          live.current.setViewer({ ref: live.current.ref, x: state.x, y: state.y, zoom: state.zoom });
        },
        onClick: ({ x, y, additive }) => {
          const runId = live.current.labelRunId;
          if (!runId) return;
          picks.current.issued += 1;
          const pick = picks.current.issued;
          if (!additive) picks.current.lastPlain = pick;
          api
            .labelAt(runId, x, y)
            .then(({ label }) => {
              if (live.current.labelRunId !== runId || pick < picks.current.lastPlain) return;
              if (label > 0) {
                live.current.select(label, additive);
                setMessage(null);
              } else if (!additive) {
                live.current.clearSelection();
                setMessage(t('viewer.background'));
              }
            })
            .catch((error: unknown) => {
              if (pick < picks.current.lastPlain) return;
              setMessage(t('viewer.selectionFailed', { message: toErrorPayload(error).message }));
            });
        },
        onFailedTiles: setFailed,
        onLoading: setLoading,
      },
      { canvasLabel: t('viewer.canvas') },
    );
    setController(ctl);
    return () => {
      ctl?.destroy();
      setController(null);
    };
    // The viewer lives for the component lifetime; labels are updated separately.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [applyTransform]);

  useEffect(() => {
    controller?.canvasElement.setAttribute('aria-label', t('viewer.canvas'));
  }, [controller, t, i18n.language]);

  // Geometry first: a different image removes all layers and restores the saved view.
  useEffect(() => {
    if (!controller) return;
    const saved = useStudio.getState().viewer;
    controller.setGeometry(meta.ref, meta.size_x, meta.size_y, saved && saved.ref === meta.ref ? saved : null);
  }, [controller, meta.ref, meta.size_x, meta.size_y]);

  const imageKey = renderChannels === null ? null : renderChannels.length === 0 ? '' : `${meta.ref}|${plT}|${z}|${encodeChannels(renderChannels)}`;
  const debouncedKey = useDebouncedValue(imageKey, 120);
  // The plane and channels of the last settled key; recorded before the layer effect below reads it.
  const imageSpecInput = useRef({ ref: meta.ref, t: plT, z, channels: renderChannels });
  useEffect(() => {
    if (imageKey === debouncedKey) imageSpecInput.current = { ref: meta.ref, t: plT, z, channels: renderChannels };
  });

  useEffect(() => {
    if (!controller || debouncedKey === null) return;
    const spec = imageSpecInput.current;
    // The debounced key may still describe the previous image right after a switch.
    if (spec.ref !== meta.ref) return;
    if (debouncedKey === '' || !spec.channels || spec.channels.length === 0) {
      controller.setLayer('image', null);
      return;
    }
    const channels = spec.channels;
    controller.setLayer('image', {
      key: debouncedKey,
      tileUrl: (scale, x, y) => urls.imageTile(spec.ref, { t: spec.t, z: spec.z, scale, x, y, channels }),
    });
  }, [controller, debouncedKey, meta.ref]);

  useEffect(() => {
    if (!controller) return;
    if (!labelRunId) {
      controller.setLayer('fill', null);
      controller.setLayer('contour', null);
      return;
    }
    controller.setLayer('fill', {
      key: `${labelRunId}|fill`,
      tileUrl: (scale, x, y) => urls.labelTile(labelRunId, { scale, x, y, mode: 'fill' }),
    });
    controller.setLayer('contour', {
      key: `${labelRunId}|contour`,
      tileUrl: (scale, x, y) => urls.labelTile(labelRunId, { scale, x, y, mode: 'contour' }),
    });
  }, [controller, labelRunId, meta.ref]);

  useEffect(() => {
    if (!controller) return;
    controller.setVisible('image', layers.image);
    controller.setVisible('fill', layers.labels);
    controller.setVisible('contour', layers.contours);
    controller.setOpacity('fill', labelOpacity);
    controller.setOpacity('contour', Math.min(1, labelOpacity + 0.3));
  }, [controller, layers, labelOpacity]);

  useEffect(() => {
    if (controller && focusRequest) controller.focusRect(focusRequest.x0, focusRequest.y0, focusRequest.x1, focusRequest.y1);
  }, [controller, focusRequest]);

  const detailQueries = useObjectDetails(labelRunId, selection);
  const details = detailQueries.map((q) => q.data).filter((d): d is ObjectDetail => Boolean(d));
  const detailKey = details.map((d) => d.label).join(',');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const stableDetails = useMemo(() => details, [detailKey, labelRunId]);
  const primary = selection.length > 0 ? (selection[selection.length - 1] as number) : null;

  // Centroids: the run's measurement centroids (analysis pixels) mapped to level 0.
  const showCentroids = layers.centroids && labelRunId !== null;
  const runQuery = useRun(showCentroids ? labelRunId : null);
  const centroidQuery = useMeasurements(labelRunId, { columns: CENTROID_COLUMNS, limit: MEASUREMENT_ROW_LIMIT }, showCentroids);
  const centroidPage = showCentroids && centroidQuery.data?.run_id === labelRunId ? centroidQuery.data : undefined;
  const downsample = runQuery.data?.run_id === labelRunId ? runQuery.data.input.downsample : null;
  const centroids = useMemo(() => (downsample === null ? [] : centroidPoints(centroidPage, downsample)), [centroidPage, downsample]);
  const centroidError = showCentroids ? (centroidQuery.error ?? runQuery.error) : null;

  const scaleBar = computeScaleBar(umPerPixel, zoomPx, 120);
  const zoomPercent = Math.round(zoomPx * 100);
  const scaleLabel = scaleBar
    ? `${new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 3 }).format(scaleBar.value)} ${t(`units.${scaleUnitKey(scaleBar.unit)}`)}`
    : '';

  const screenshot = async () => {
    if (!controller) return;
    const blob = await controller.screenshot((ctx, toCanvas, ratio) => {
      if (showCentroids) {
        const selected = new Set(selection);
        for (const p of centroids) {
          const c = toCanvas(p.x, p.y);
          const isSelected = selected.has(p.label);
          ctx.beginPath();
          ctx.arc(c.x, c.y, (isSelected ? 4.5 : 3) * ratio, 0, Math.PI * 2);
          ctx.fillStyle = p.label === primary ? '#22d3ee' : isSelected ? '#ff3ea5' : '#ffb020';
          ctx.fill();
          ctx.lineWidth = 1.5 * ratio;
          ctx.strokeStyle = 'rgba(0, 0, 0, 0.75)';
          ctx.stroke();
        }
      }
      for (const d of stableDetails) {
        if (d.contour.length < 2) continue;
        ctx.beginPath();
        d.contour.forEach((p, i) => {
          const c = toCanvas(p.x, p.y);
          if (i === 0) ctx.moveTo(c.x, c.y);
          else ctx.lineTo(c.x, c.y);
        });
        ctx.closePath();
        ctx.lineWidth = 2 * ratio;
        ctx.strokeStyle = d.label === primary ? '#22d3ee' : '#ff3ea5';
        ctx.stroke();
      }
      if (scaleBar) {
        const x = 16 * ratio;
        const y = ctx.canvas.height - 18 * ratio;
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(x, y, scaleBar.lengthPx * ratio, 3 * ratio);
        ctx.font = `${12 * ratio}px Inter, sans-serif`;
        ctx.fillText(scaleLabel, x, y - 6 * ratio);
      }
    });
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19);
    downloadBlob(blob, `${meta.name.replace(/[^\w.-]+/g, '_')}_${runLabel ?? 'image'}_${stamp}.png`);
  };

  const channelsHidden = renderChannels !== null && renderChannels.length === 0;
  const runPlaneText = runPlane ? `T ${runPlane.t} · Z ${runPlane.z}` : '';
  const opacityText = new Intl.NumberFormat(i18n.language, { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(labelOpacity);

  return (
    <section className="viewer-panel" aria-label={t('viewer.region')}>
      <div className="viewer-stage">
        <div ref={host} className="osd-host" />
        <svg className="viewer-overlay" aria-hidden="true">
          <defs>
            <pattern ref={hatchPattern} id="failed-hatch" width="8" height="8" patternUnits="userSpaceOnUse">
              <path d="M0 8 8 0" stroke="#ff3ea5" strokeWidth="1.5" />
            </pattern>
          </defs>
          <g ref={overlayGroup}>
            {failed.map((f) => (
              <rect key={f.id} x={f.x0} y={f.y0} width={f.x1 - f.x0} height={f.y1 - f.y0} className="failed-tile" vectorEffect="non-scaling-stroke" />
            ))}
            <SelectionOverlay details={stableDetails} primary={primary} />
            {showCentroids ? <CentroidOverlay points={centroids} selection={selection} primary={primary} /> : null}
          </g>
        </svg>
        <div className="viewer-hud hud-top-left">
          <div className="hud-chips" role="status">
            {loading ? <span className="hud-chip">{t('viewer.loading')}</span> : null}
            {!labelRunId && !runPlane && !runLoading ? <span className="hud-chip">{t('viewer.noRun')}</span> : null}
            {runPlane ? <span className="hud-chip hud-warn">{t('viewer.runOtherPlane', { plane: runPlaneText })}</span> : null}
            {channelsHidden ? <span className="hud-chip">{t('viewer.noChannels')}</span> : null}
            {message ? <span className="hud-chip">{message}</span> : null}
            {centroidError ? <span className="hud-chip hud-error">{t('viewer.centroidsFailed', { message: toErrorPayload(centroidError).message })}</span> : null}
            {centroidPage && centroidPage.rows.length < centroidPage.matched ? (
              <span className="hud-chip hud-warn">{t('viewer.centroidsPartial', { shown: centroidPage.rows.length, total: centroidPage.matched })}</span>
            ) : null}
          </div>
          {runPlane ? (
            <button type="button" className="btn btn-default btn-xs" onClick={onShowRunPlane}>
              {t('viewer.showRunPlane', { plane: runPlaneText })}
            </button>
          ) : null}
        </div>
        {failed.length > 0 ? (
          <div className="viewer-hud hud-top-right" role="alert">
            <span className="hud-chip hud-error">{t('viewer.failedTiles', { count: failed.length })}</span>
            <button type="button" className="btn btn-default btn-xs" onClick={() => controller?.retryFailed()}>
              <RotateCw size={14} aria-hidden="true" />
              <span>{t('viewer.retryTiles')}</span>
            </button>
          </div>
        ) : null}
        {scaleBar ? (
          <div className="scale-bar" aria-hidden="true">
            <span className="scale-bar-label">{scaleLabel}</span>
            <span className="scale-bar-line" style={{ width: `${scaleBar.lengthPx}px` }} />
          </div>
        ) : null}
      </div>
      <div className="viewer-toolbar" role="group" aria-label={t('viewer.layers')}>
        <div className="toggle-group">
          <LayerToggle pressed={layers.image} label={t('viewer.image')} keyName="1" icon={<ImageIcon size={14} aria-hidden="true" />} onClick={() => toggleLayer('image')} />
          <LayerToggle pressed={layers.labels} label={t('viewer.labels')} keyName="2" icon={<Layers size={14} aria-hidden="true" />} onClick={() => toggleLayer('labels')} />
          <LayerToggle pressed={layers.contours} label={t('viewer.contours')} keyName="3" icon={<Spline size={14} aria-hidden="true" />} onClick={() => toggleLayer('contours')} />
          <LayerToggle pressed={layers.centroids} label={t('viewer.centroids')} keyName="4" icon={<Circle size={14} aria-hidden="true" />} onClick={() => toggleLayer('centroids')} />
        </div>
        <label className="opacity-control">
          <Contrast size={14} aria-hidden="true" />
          <span>{t('viewer.opacity')}</span>
          <input
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={labelOpacity}
            onChange={(e) => setLabelOpacity(Number(e.target.value))}
            aria-valuetext={opacityText}
            style={{ '--fill': `${labelOpacity * 100}%` } as React.CSSProperties}
          />
          <output className="mono">{opacityText}</output>
        </label>
        <div className="toolbar-spacer" />
        <IconButton label={t('viewer.zoomOut')} icon={<ZoomOut size={14} aria-hidden="true" />} onClick={() => controller?.zoomBy(1 / 1.5)} />
        <output className="zoom-value mono" aria-label={t('viewer.zoomValue', { value: zoomPercent })}>
          {zoomPercent > 0 ? `${zoomPercent} %` : '—'}
        </output>
        <IconButton label={t('viewer.zoomIn')} icon={<ZoomIn size={14} aria-hidden="true" />} onClick={() => controller?.zoomBy(1.5)} />
        <IconButton label={t('viewer.fit')} icon={<Maximize size={14} aria-hidden="true" />} onClick={() => controller?.fit()} />
        <IconButton label={t('viewer.screenshot')} icon={<Camera size={14} aria-hidden="true" />} onClick={() => void screenshot()} />
      </div>
    </section>
  );
}

function LayerToggle({ pressed, label, keyName, icon, onClick }: { pressed: boolean; label: string; keyName: string; icon: React.ReactNode; onClick: () => void }) {
  const { t } = useTranslation();
  return (
    <Tooltip text={`${label} · ${t('viewer.layerKey', { key: keyName })}`}>
      <button type="button" className={`btn btn-default toggle${pressed ? ' on' : ''}`} aria-pressed={pressed} aria-keyshortcuts={keyName} onClick={onClick}>
        {icon}
        <span>{label}</span>
      </button>
    </Tooltip>
  );
}

/**
 * Imperative owner of one OpenSeadragon viewer (surface S3).
 *
 * Layers are separate tiled images over the server tile endpoints, stacked as
 * image < label fill < label contour. Changing the image layer's source
 * (plane, channels, retry) preloads the new tiled image hidden and swaps it in
 * when it is fully loaded, so the previous tiles stay visible while new ones
 * load and the two are never drawn together. A label layer of another run
 * replaces the old one at once: labels of two runs are never shown together.
 * Failed tiles of the visible, committed layers are reported in level-0
 * coordinates for the hatched overlay and retried by re-adding the layer
 * (tiles already loaded come from OpenSeadragon's cache).
 */

import OpenSeadragon from 'openseadragon';
import { scaleForLevel, tileLevels, tileRect, TILE_SIZE } from '../lib/tileGeometry';

export type LayerKind = 'image' | 'fill' | 'contour';
const LAYER_ORDER: readonly LayerKind[] = ['image', 'fill', 'contour'];

export interface LayerSpec {
  /** Identity of the tile set; equal keys never reload. */
  key: string;
  tileUrl: (scale: number, tx: number, ty: number) => string;
}

export interface FailedTile {
  id: string;
  layer: LayerKind;
  /** Layer key the tile belongs to. */
  key: string | null;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface ViewportState {
  /** Viewport centre in OpenSeadragon viewport coordinates (image width = 1). */
  x: number;
  y: number;
  zoom: number;
  /** CSS pixels per level-0 image pixel. */
  screenPxPerPixel: number;
}

export interface ViewerCallbacks {
  onViewport: (state: ViewportState) => void;
  onViewportSettled: (state: ViewportState) => void;
  onClick: (point: { x: number; y: number; additive: boolean }) => void;
  onFailedTiles: (tiles: FailedTile[]) => void;
  onLoading: (loading: boolean) => void;
}

interface Slot {
  key: string | null;
  spec: LayerSpec | null;
  current: OpenSeadragon.TiledImage | null;
  pending: OpenSeadragon.TiledImage | null;
  pendingKey: string | null;
  generation: number;
  fallbackTimer: number | null;
}

/** Longest wait for a replacement layer before the old one is removed anyway. */
const SWAP_TIMEOUT_MS = 10_000;
/** Layers whose previous source stays visible until its replacement is loaded. */
const KEEP_PREVIOUS: Record<LayerKind, boolean> = { image: true, fill: false, contour: false };
const BLOCKED_KEYS = new Set(['r', 'R', 'f', 'F', 'j', 'k']);

function emptySlot(): Slot {
  return { key: null, spec: null, current: null, pending: null, pendingKey: null, generation: 0, fallbackTimer: null };
}

export class ViewerController {
  private readonly viewer: OpenSeadragon.Viewer;
  private readonly callbacks: ViewerCallbacks;
  private readonly slots: Record<LayerKind, Slot> = { image: emptySlot(), fill: emptySlot(), contour: emptySlot() };
  private readonly visible: Record<LayerKind, boolean> = { image: true, fill: true, contour: true };
  private readonly opacity: Record<LayerKind, number> = { image: 1, fill: 0.7, contour: 1 };
  private readonly failed = new Map<string, FailedTile>();
  private geometryKey: string | null = null;
  private width = 0;
  private height = 0;
  private maxLevel = 0;
  private pendingView: { x: number; y: number; zoom: number } | null = null;
  /** A focus requested before the first layer opened; it wins over the initial view. */
  private pendingFocus: [number, number, number, number] | null = null;
  private frame = 0;
  private loading = false;
  private destroyed = false;

  constructor(element: HTMLElement, callbacks: ViewerCallbacks, options: { canvasLabel: string }) {
    this.callbacks = callbacks;
    this.viewer = OpenSeadragon({
      element,
      drawer: 'canvas',
      showNavigationControl: false,
      showNavigator: true,
      navigatorPosition: 'BOTTOM_RIGHT',
      navigatorSizeRatio: 0.16,
      navigatorAutoFade: false,
      navigatorBackground: '#070b1a',
      navigatorBorderColor: '#1d3a6b',
      navigatorDisplayRegionColor: '#22d3ee',
      navigatorOpacity: 0.95,
      crossOriginPolicy: false,
      loadTilesWithAjax: false,
      immediateRender: false,
      blendTime: 0,
      animationTime: 0.6,
      springStiffness: 9,
      visibilityRatio: 0.5,
      minZoomImageRatio: 0.5,
      maxZoomPixelRatio: 16,
      imageLoaderLimit: 8,
      maxImageCacheCount: 400,
      tileRetryMax: 2,
      tileRetryDelay: 1200,
      silenceMultiImageWarnings: true,
      preserveImageSizeOnResize: true,
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: true, scrollToZoom: true },
      gestureSettingsTouch: { clickToZoom: false, dblClickToZoom: true, pinchToZoom: true },
      tabIndex: 0,
    });

    const canvas = this.viewer.canvas;
    canvas.setAttribute('role', 'application');
    canvas.setAttribute('aria-label', options.canvasLabel);

    this.viewer.addHandler('canvas-key', (e) => {
      if (BLOCKED_KEYS.has(e.originalEvent.key)) e.preventDefaultAction = true;
    });
    this.viewer.addHandler('canvas-click', (e) => {
      if (!e.quick) return;
      e.preventDefaultAction = true;
      const item = this.slots.image.current ?? this.slots.fill.current;
      if (!item || this.width === 0) return;
      const p = item.viewerElementToImageCoordinates(e.position);
      if (p.x < 0 || p.y < 0 || p.x >= this.width || p.y >= this.height) return;
      const original = e.originalEvent as MouseEvent | PointerEvent;
      this.callbacks.onClick({ x: p.x, y: p.y, additive: e.shift || Boolean(original.shiftKey) });
    });
    this.viewer.addHandler('update-viewport', () => this.scheduleFrame());
    this.viewer.addHandler('animation-finish', () => {
      const state = this.viewportState();
      if (state) this.callbacks.onViewportSettled(state);
    });
    this.viewer.addHandler('resize', () => this.scheduleFrame());
    this.viewer.addHandler('tile-load-failed', (e) => this.onTileFailed(e));
    this.viewer.addHandler('tile-loaded', (e) => this.onTileLoaded(e));
  }

  /** Accessible keyboard target (the OpenSeadragon canvas). */
  get canvasElement(): HTMLElement {
    return this.viewer.canvas;
  }

  /**
   * Declares the image identity and level-0 size. A different image removes every
   * layer at once (old tiles would be misplaced) and applies `initialView` or
   * the home view when the first new layer opens.
   */
  setGeometry(key: string, width: number, height: number, initialView: { x: number; y: number; zoom: number } | null): void {
    if (key === this.geometryKey && width === this.width && height === this.height) return;
    this.geometryKey = key;
    for (const kind of LAYER_ORDER) this.clearSlot(kind);
    this.failed.clear();
    this.emitFailed();
    this.width = width;
    this.height = height;
    this.maxLevel = tileLevels(width, height).maxLevel;
    this.pendingView = initialView;
  }

  setLayer(kind: LayerKind, spec: LayerSpec | null, force = false): void {
    if (this.destroyed) return;
    const slot = this.slots[kind];
    if (spec === null) {
      this.clearSlot(kind);
      this.dropFailures(kind);
      return;
    }
    if (this.width === 0) return;
    if (!force && (spec.key === slot.pendingKey || (spec.key === slot.key && slot.pending === null))) return;
    if (!KEEP_PREVIOUS[kind] && slot.key !== null && spec.key !== slot.key) {
      this.clearSlot(kind);
      this.dropFailures(kind);
      this.setLayer(kind, spec, force);
      return;
    }
    if (slot.pending) {
      this.viewer.world.removeItem(slot.pending);
      this.dropFailures(kind, slot.pendingKey);
      slot.pending = null;
      slot.pendingKey = null;
    }
    if (slot.fallbackTimer !== null) window.clearTimeout(slot.fallbackTimer);
    slot.fallbackTimer = null;
    slot.generation += 1;
    const generation = slot.generation;
    slot.pendingKey = spec.key;
    slot.spec = spec;
    const { minLevel, maxLevel } = tileLevels(this.width, this.height);
    const width = this.width;
    const height = this.height;
    this.viewer.addTiledImage({
      tileSource: {
        width,
        height,
        tileSize: TILE_SIZE,
        tileOverlap: 0,
        minLevel,
        maxLevel,
        getTileUrl: (level: number, x: number, y: number) => spec.tileUrl(scaleForLevel(level, maxLevel), x, y),
      },
      x: 0,
      y: 0,
      width: 1,
      // Added hidden; shown on promotion. Preload lets a hidden replacement load its tiles.
      opacity: 0,
      preload: true,
      success: (event: Event) => {
        const item = (event as unknown as { item: OpenSeadragon.TiledImage }).item;
        // A cleared slot is replaced by a new object, so compare identity as well as generation.
        if (this.destroyed || this.slots[kind] !== slot || generation !== slot.generation) {
          this.viewer.world.removeItem(item);
          return;
        }
        this.onLayerAdded(kind, slot, item, spec.key);
      },
    });
  }

  setVisible(kind: LayerKind, visible: boolean): void {
    if (this.visible[kind] === visible) return;
    this.visible[kind] = visible;
    this.applyOpacity(kind);
    this.emitFailed();
  }

  setOpacity(kind: LayerKind, opacity: number): void {
    this.opacity[kind] = Math.min(1, Math.max(0, opacity));
    this.applyOpacity(kind);
  }

  zoomBy(factor: number): void {
    this.viewer.viewport.zoomBy(factor);
    this.viewer.viewport.applyConstraints();
  }

  fit(): void {
    this.viewer.viewport.goHome();
  }

  /** Centres a level-0 rectangle with a margin, zooming in no further than 4 screen px per image px. */
  focusRect(x0: number, y0: number, x1: number, y1: number): void {
    // Before the first layer opens the initial view would overwrite the focus, so keep it for then.
    if (this.width === 0 || this.pendingView !== null || !this.hasAnyCurrent()) {
      this.pendingFocus = [x0, y0, x1, y1];
      return;
    }
    this.fitRect(x0, y0, x1, y1, false);
  }

  private fitRect(x0: number, y0: number, x1: number, y1: number, immediately: boolean): void {
    const pad = Math.max(x1 - x0, y1 - y0) * 1.5 + 24;
    const w = this.width;
    const rect = new OpenSeadragon.Rect((x0 - pad) / w, (y0 - pad) / w, (x1 - x0 + 2 * pad) / w, (y1 - y0 + 2 * pad) / w);
    this.viewer.viewport.fitBoundsWithConstraints(rect, immediately);
  }

  retryFailed(): void {
    const kinds = new Set([...this.failed.values()].map((f) => f.layer));
    for (const kind of kinds) {
      const spec = this.slots[kind].spec;
      this.dropFailures(kind);
      if (spec) this.setLayer(kind, spec, true);
    }
  }

  /** Maps level-0 image coordinates to viewer element (CSS pixel) coordinates. */
  imageToElement(x: number, y: number): { x: number; y: number } | null {
    const item = this.slots.image.current ?? this.slots.fill.current ?? this.slots.contour.current;
    if (!item) return null;
    const p = item.imageToViewerElementCoordinates(new OpenSeadragon.Point(x, y));
    return { x: p.x, y: p.y };
  }

  viewportState(): ViewportState | null {
    const item = this.slots.image.current ?? this.slots.fill.current ?? this.slots.contour.current;
    if (!item) return null;
    const vp = this.viewer.viewport;
    const center = vp.getCenter(true);
    const zoom = vp.getZoom(true);
    return { x: center.x, y: center.y, zoom, screenPxPerPixel: item.viewportToImageZoom(zoom) };
  }

  /**
   * PNG of the rendered canvas plus caller-drawn vector overlays.
   * `drawOverlay` receives the context and a level-0 → canvas pixel mapping.
   */
  async screenshot(
    drawOverlay?: (ctx: CanvasRenderingContext2D, toCanvas: (x: number, y: number) => { x: number; y: number }, ratio: number) => void,
  ): Promise<Blob> {
    const source = this.viewer.drawer.canvas;
    const out = document.createElement('canvas');
    out.width = source.width;
    out.height = source.height;
    const ctx = out.getContext('2d');
    if (!ctx) throw new Error('2D canvas unavailable');
    ctx.fillStyle = '#000000';
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.drawImage(source, 0, 0);
    const ratio = source.width / Math.max(1, source.clientWidth || this.viewer.container.clientWidth);
    if (drawOverlay) {
      drawOverlay(
        ctx,
        (x, y) => {
          const p = this.imageToElement(x, y) ?? { x: 0, y: 0 };
          return { x: p.x * ratio, y: p.y * ratio };
        },
        ratio,
      );
    }
    return new Promise<Blob>((resolve, reject) => {
      out.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('Canvas export failed'))), 'image/png');
    });
  }

  destroy(): void {
    this.destroyed = true;
    if (this.frame) cancelAnimationFrame(this.frame);
    for (const kind of LAYER_ORDER) {
      const timer = this.slots[kind].fallbackTimer;
      if (timer !== null) window.clearTimeout(timer);
    }
    this.viewer.destroy();
  }

  // --------------------------------------------------------------------------- internals

  private effectiveOpacity(kind: LayerKind): number {
    return this.visible[kind] ? this.opacity[kind] : 0;
  }

  private applyOpacity(kind: LayerKind): void {
    const slot = this.slots[kind];
    const value = this.effectiveOpacity(kind);
    slot.current?.setOpacity(value);
    if (value === 0 && slot.pending) this.promote(kind);
    this.scheduleFrame();
  }

  private onLayerAdded(kind: LayerKind, slot: Slot, item: OpenSeadragon.TiledImage, key: string): void {
    slot.pending = item;
    this.reorder();
    if (this.pendingView !== null || !this.hasAnyCurrent()) this.applyInitialView();
    if (!slot.current || this.effectiveOpacity(kind) === 0 || item.getFullyLoaded()) {
      this.promote(kind);
      return;
    }
    // The slot may have been cleared (replaced by a new object) before these fire.
    const stillPending = () => this.slots[kind] === slot && slot.pending === item && slot.pendingKey === key;
    const onLoaded = (e: OpenSeadragon.FullyLoadedChangeTiledImageEvent) => {
      if (!e.fullyLoaded) return;
      item.removeHandler('fully-loaded-change', onLoaded);
      if (stillPending()) this.promote(kind);
    };
    item.addHandler('fully-loaded-change', onLoaded);
    slot.fallbackTimer = window.setTimeout(() => {
      slot.fallbackTimer = null;
      if (stillPending()) this.promote(kind);
    }, SWAP_TIMEOUT_MS);
  }

  private promote(kind: LayerKind): void {
    const slot = this.slots[kind];
    if (!slot.pending) return;
    if (slot.fallbackTimer !== null) window.clearTimeout(slot.fallbackTimer);
    slot.fallbackTimer = null;
    const old = slot.current;
    const oldKey = slot.key;
    slot.current = slot.pending;
    slot.key = slot.pendingKey;
    slot.pending = null;
    slot.pendingKey = null;
    slot.current.setPreload(false);
    slot.current.setOpacity(this.effectiveOpacity(kind));
    if (old) this.viewer.world.removeItem(old);
    if (oldKey !== slot.key) this.dropFailures(kind, oldKey);
    this.emitFailed();
    this.scheduleFrame();
  }

  private clearSlot(kind: LayerKind): void {
    const slot = this.slots[kind];
    if (slot.fallbackTimer !== null) window.clearTimeout(slot.fallbackTimer);
    if (slot.pending) this.viewer.world.removeItem(slot.pending);
    if (slot.current) this.viewer.world.removeItem(slot.current);
    this.slots[kind] = { ...emptySlot(), generation: slot.generation + 1 };
  }

  private hasAnyCurrent(): boolean {
    return LAYER_ORDER.some((k) => this.slots[k].current !== null);
  }

  private applyInitialView(): void {
    const view = this.pendingView;
    const focus = this.pendingFocus;
    this.pendingView = null;
    this.pendingFocus = null;
    if (focus) {
      this.fitRect(...focus, true);
      return;
    }
    const vp = this.viewer.viewport;
    if (view && Number.isFinite(view.x) && Number.isFinite(view.y) && view.zoom > 0) {
      vp.zoomTo(view.zoom, undefined, true);
      vp.panTo(new OpenSeadragon.Point(view.x, view.y), true);
      vp.applyConstraints(true);
    } else {
      vp.goHome(true);
    }
  }

  private reorder(): void {
    let index = 0;
    for (const kind of LAYER_ORDER) {
      const slot = this.slots[kind];
      for (const item of [slot.current, slot.pending]) {
        if (!item) continue;
        if (this.viewer.world.getIndexOfItem(item) !== index) this.viewer.world.setItemIndex(item, index);
        index += 1;
      }
    }
  }

  private kindOf(item: OpenSeadragon.TiledImage): { kind: LayerKind; key: string | null } | null {
    for (const kind of LAYER_ORDER) {
      const slot = this.slots[kind];
      if (slot.current === item) return { kind, key: slot.key };
      if (slot.pending === item) return { kind, key: slot.pendingKey };
    }
    return null;
  }

  private tileId(kind: LayerKind, key: string | null, level: number, x: number, y: number): string {
    return `${kind}|${key ?? ''}|${level}|${x}|${y}`;
  }

  private onTileFailed(e: OpenSeadragon.TileLoadFailedEvent): void {
    if (!e.maxReached) return;
    const owner = this.kindOf(e.tiledImage);
    if (!owner || this.width === 0) return;
    let rect;
    try {
      rect = tileRect(this.width, this.height, scaleForLevel(e.tile.level, this.maxLevel), e.tile.x, e.tile.y);
    } catch {
      return;
    }
    const id = this.tileId(owner.kind, owner.key, e.tile.level, e.tile.x, e.tile.y);
    this.failed.set(id, { id, layer: owner.kind, key: owner.key, x0: rect.x0, y0: rect.y0, x1: rect.x1, y1: rect.y1 });
    this.emitFailed();
  }

  private onTileLoaded(e: OpenSeadragon.TileLoadedEvent): void {
    const owner = this.kindOf(e.tiledImage);
    if (owner) {
      const id = this.tileId(owner.kind, owner.key, e.tile.level, e.tile.x, e.tile.y);
      if (this.failed.delete(id)) this.emitFailed();
    }
    this.scheduleFrame();
  }

  private dropFailures(kind: LayerKind, key?: string | null): void {
    let changed = false;
    for (const [id, tile] of this.failed) {
      if (tile.layer !== kind) continue;
      if (key !== undefined && !id.startsWith(`${kind}|${key ?? ''}|`)) continue;
      this.failed.delete(id);
      changed = true;
    }
    if (changed) this.emitFailed();
  }

  /** Reports failures of the layers on screen: visible and committed (a hidden replacement's failures wait for its promotion). */
  private emitFailed(): void {
    const shown = [...this.failed.values()].filter((f) => this.visible[f.layer] && f.key === this.slots[f.layer].key);
    this.callbacks.onFailedTiles(shown);
  }

  private scheduleFrame(): void {
    if (this.frame || this.destroyed) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      if (this.destroyed) return;
      const state = this.viewportState();
      if (state) this.callbacks.onViewport(state);
      const loading = LAYER_ORDER.some((k) => {
        if (this.effectiveOpacity(k) === 0) return false;
        const slot = this.slots[k];
        return (slot.pending !== null && !slot.pending.getFullyLoaded()) || (slot.current !== null && !slot.current.getFullyLoaded());
      });
      if (loading !== this.loading) {
        this.loading = loading;
        this.callbacks.onLoading(loading);
      }
    });
  }
}

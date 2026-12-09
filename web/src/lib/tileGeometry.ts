/**
 * Tile geometry shared by the viewer and the object crop.
 *
 * Server contract (connection packet, "render"): `scale` is a power of two
 * >= 1 meaning level-0 pixels per tile pixel. Tile (tx, ty) covers level-0
 * pixels [tx*256*scale, min((tx+1)*256*scale, W)) and the same along y; the
 * returned PNG is the covered extent divided by `scale`, rounded up.
 *
 * OpenSeadragon numbers levels the other way round: level `maxLevel` is full
 * resolution and each lower level halves the size, so
 * scale = 2^(maxLevel - level).
 */

import type { ChannelRender } from '../api/types';

export const TILE_SIZE = 256;

export interface TileLevels {
  /** OpenSeadragon level showing level-0 pixels 1:1. */
  maxLevel: number;
  /** Coarsest level worth requesting: the whole image fits in one tile. */
  minLevel: number;
}

export interface TileRect {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  /** Output PNG width and height in tile pixels. */
  outWidth: number;
  outHeight: number;
}

export interface TileIndex {
  tx: number;
  ty: number;
}

function assertDimensions(width: number, height: number): void {
  if (!(Number.isInteger(width) && Number.isInteger(height) && width > 0 && height > 0)) {
    throw new RangeError(`Image dimensions must be positive integers, got ${width} x ${height}`);
  }
}

function assertScale(scale: number): void {
  if (!(Number.isInteger(scale) && scale >= 1 && (scale & (scale - 1)) === 0)) {
    throw new RangeError(`Tile scale must be a power of two >= 1, got ${scale}`);
  }
}

/** Smallest power of two >= value (value >= 1). */
export function nextPowerOfTwo(value: number): number {
  if (!(value >= 1)) return 1;
  return 2 ** Math.ceil(Math.log2(value) - 1e-12);
}

export function tileLevels(width: number, height: number): TileLevels {
  assertDimensions(width, height);
  const longest = Math.max(width, height);
  const maxLevel = Math.max(0, Math.ceil(Math.log2(longest) - 1e-12));
  const coarsestScale = nextPowerOfTwo(longest / TILE_SIZE);
  const minLevel = Math.max(0, maxLevel - Math.round(Math.log2(coarsestScale)));
  return { maxLevel, minLevel };
}

/** Level-0 pixels per tile pixel at an OpenSeadragon level. */
export function scaleForLevel(level: number, maxLevel: number): number {
  if (!Number.isInteger(level) || level < 0 || level > maxLevel) {
    throw new RangeError(`Level ${level} outside 0..${maxLevel}`);
  }
  return 2 ** (maxLevel - level);
}

export function tileCount(width: number, height: number, scale: number): { nx: number; ny: number } {
  assertDimensions(width, height);
  assertScale(scale);
  const span = TILE_SIZE * scale;
  return { nx: Math.ceil(width / span), ny: Math.ceil(height / span) };
}

/** Level-0 rectangle covered by tile (tx, ty) and the size of the PNG the server returns. */
export function tileRect(width: number, height: number, scale: number, tx: number, ty: number): TileRect {
  const { nx, ny } = tileCount(width, height, scale);
  if (!Number.isInteger(tx) || !Number.isInteger(ty) || tx < 0 || ty < 0 || tx >= nx || ty >= ny) {
    throw new RangeError(`Tile (${tx}, ${ty}) outside ${nx} x ${ny} at scale ${scale}`);
  }
  const span = TILE_SIZE * scale;
  const x0 = tx * span;
  const y0 = ty * span;
  const x1 = Math.min(x0 + span, width);
  const y1 = Math.min(y0 + span, height);
  return { x0, y0, x1, y1, outWidth: Math.ceil((x1 - x0) / scale), outHeight: Math.ceil((y1 - y0) / scale) };
}

/** Tiles at `scale` that intersect a level-0 rectangle (clipped to the image). */
export function tilesCoveringRect(
  width: number,
  height: number,
  scale: number,
  rect: { x0: number; y0: number; x1: number; y1: number },
): TileIndex[] {
  const { nx, ny } = tileCount(width, height, scale);
  const span = TILE_SIZE * scale;
  const x0 = Math.max(0, Math.min(rect.x0, rect.x1));
  const y0 = Math.max(0, Math.min(rect.y0, rect.y1));
  const x1 = Math.min(width, Math.max(rect.x0, rect.x1));
  const y1 = Math.min(height, Math.max(rect.y0, rect.y1));
  if (x1 <= x0 || y1 <= y0) return [];
  const tx0 = Math.floor(x0 / span);
  const ty0 = Math.floor(y0 / span);
  const tx1 = Math.min(nx - 1, Math.ceil(x1 / span) - 1);
  const ty1 = Math.min(ny - 1, Math.ceil(y1 / span) - 1);
  const tiles: TileIndex[] = [];
  for (let ty = ty0; ty <= ty1; ty += 1) {
    for (let tx = tx0; tx <= tx1; tx += 1) tiles.push({ tx, ty });
  }
  return tiles;
}

/** Smallest power-of-two scale at which an extent of `extentPx` level-0 pixels fits in `targetPx`. */
export function scaleToFit(extentPx: number, targetPx: number): number {
  if (!(targetPx > 0)) throw new RangeError('targetPx must be positive');
  return nextPowerOfTwo(Math.max(1, extentPx) / targetPx);
}

/** Compact decimal text for URL parameters: at most 6 significant digits, no exponent for typical ranges. */
export function formatParamNumber(value: number): string {
  if (!Number.isFinite(value)) throw new RangeError(`Non-finite number ${value}`);
  if (value === 0) return '0';
  const rounded = Number(value.toPrecision(6));
  return String(rounded);
}

/** Encodes display channels as the `ch` parameter: `index:RRGGBB:low:high` items joined by `;`. */
export function encodeChannels(channels: readonly ChannelRender[]): string {
  return channels
    .map((c) => {
      const hex = c.color.replace(/^#/, '').toUpperCase();
      if (!/^[0-9A-F]{6}$/.test(hex)) throw new RangeError(`Invalid channel colour ${c.color}`);
      if (!(c.high > c.low)) throw new RangeError(`Channel ${c.index}: high must exceed low`);
      return `${c.index}:${hex}:${formatParamNumber(c.low)}:${formatParamNumber(c.high)}`;
    })
    .join(';');
}

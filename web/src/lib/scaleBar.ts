/**
 * Scale bar: picks a "nice" physical length (1, 2 or 5 x 10^n) whose on-screen
 * length does not exceed a target width, given the physical size of one
 * level-0 pixel and the current zoom (screen pixels per level-0 pixel).
 * Without a physical pixel size the bar is expressed in image pixels.
 */

export type ScaleUnit = 'nm' | 'µm' | 'mm' | 'px';

export interface ScaleBar {
  /** On-screen bar length in CSS pixels. */
  lengthPx: number;
  /** Numeric value shown next to the unit. */
  value: number;
  unit: ScaleUnit;
}

const NICE_STEPS = [1, 2, 5] as const;

/** Catalog key under `units.` for a scale-bar unit. */
export function scaleUnitKey(unit: ScaleUnit): 'nm' | 'um' | 'mm' | 'px' {
  return unit === 'µm' ? 'um' : unit;
}

function roundSignificant(value: number): number {
  return Number(value.toPrecision(12));
}

/** Largest 1/2/5 x 10^n value that is <= `limit` (limit > 0). */
export function niceLength(limit: number): number {
  if (!(limit > 0) || !Number.isFinite(limit)) throw new RangeError(`limit must be positive, got ${limit}`);
  const exponent = Math.floor(Math.log10(limit));
  let best = 10 ** exponent;
  for (const step of NICE_STEPS) {
    const candidate = roundSignificant(step * 10 ** exponent);
    if (candidate <= limit * (1 + 1e-12)) best = candidate;
  }
  return roundSignificant(best);
}

/**
 * @param umPerPixel physical size of one level-0 pixel in micrometres, or null when unknown
 * @param screenPxPerPixel current zoom: CSS pixels per level-0 pixel
 * @param maxLengthPx widest bar allowed
 */
export function computeScaleBar(
  umPerPixel: number | null | undefined,
  screenPxPerPixel: number,
  maxLengthPx = 120,
): ScaleBar | null {
  if (!(screenPxPerPixel > 0) || !Number.isFinite(screenPxPerPixel) || !(maxLengthPx > 0)) return null;
  if (umPerPixel != null && umPerPixel > 0 && Number.isFinite(umPerPixel)) {
    const maxUm = (maxLengthPx / screenPxPerPixel) * umPerPixel;
    const lengthUm = niceLength(maxUm);
    const lengthPx = (lengthUm / umPerPixel) * screenPxPerPixel;
    if (lengthUm < 1) return { lengthPx, value: roundSignificant(lengthUm * 1000), unit: 'nm' };
    if (lengthUm >= 1000) return { lengthPx, value: roundSignificant(lengthUm / 1000), unit: 'mm' };
    return { lengthPx, value: lengthUm, unit: 'µm' };
  }
  const maxPx = maxLengthPx / screenPxPerPixel;
  if (maxPx < 1) return { lengthPx: screenPxPerPixel, value: 1, unit: 'px' };
  const lengthImagePx = niceLength(maxPx);
  return { lengthPx: lengthImagePx * screenPxPerPixel, value: lengthImagePx, unit: 'px' };
}

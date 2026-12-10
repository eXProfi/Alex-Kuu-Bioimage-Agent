/**
 * Label palette identical to the server's `render.label_color`: a golden-ratio
 * hue progression with a 64-bit integer phase (so large label IDs stay stable),
 * saturation 0.72 and value 0.96, rounded like Python's `round`.
 */

const GOLDEN = 0x9e3779b97f4a7c15n;
const MASK = (1n << 64n) - 1n;

function roundHalfEven(value: number): number {
  const floor = Math.floor(value);
  const diff = value - floor;
  if (diff > 0.5) return floor + 1;
  if (diff < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

/** RGB of `label` (black for background). */
export function labelColor(label: number): [number, number, number] {
  if (label <= 0) return [0, 0, 0];
  const phase = (BigInt(label) * GOLDEN) & MASK;
  // Python divides the integer by 2**64 in double precision; take the top 53 bits the same way.
  const hue = Number(phase >> 11n) / 2 ** 53;
  const [r, g, b] = hsvToRgb(hue, 0.72, 0.96);
  return [roundHalfEven(r * 255), roundHalfEven(g * 255), roundHalfEven(b * 255)];
}

/** `colorsys.hsv_to_rgb`. */
function hsvToRgb(h: number, s: number, v: number): [number, number, number] {
  const i = Math.floor(h * 6);
  const f = h * 6 - i;
  const p = v * (1 - s);
  const q = v * (1 - s * f);
  const t = v * (1 - s * (1 - f));
  switch (((i % 6) + 6) % 6) {
    case 0:
      return [v, t, p];
    case 1:
      return [q, v, p];
    case 2:
      return [p, v, t];
    case 3:
      return [p, q, v];
    case 4:
      return [t, p, v];
    default:
      return [v, p, q];
  }
}

/** Memoised palette for repeated lookups while painting a plane. */
export class Palette {
  private readonly cache = new Map<number, number>();

  /** Colour packed as 0xRRGGBB. */
  packed(label: number): number {
    let value = this.cache.get(label);
    if (value === undefined) {
      const [r, g, b] = labelColor(label);
      value = (r << 16) | (g << 8) | b;
      this.cache.set(label, value);
    }
    return value;
  }
}

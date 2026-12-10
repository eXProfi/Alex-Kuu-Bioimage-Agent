import { describe, expect, it } from 'vitest';
import { labelColor, Palette } from './labelColors';

describe('label palette', () => {
  it('equals the server palette (render.label_color)', () => {
    // Reference values computed by bioimage_agent.render.label_color.
    expect(labelColor(1)).toEqual([69, 120, 245]);
    expect(labelColor(2)).toEqual([171, 245, 69]);
    expect(labelColor(3)).toEqual([245, 69, 223]);
    expect(labelColor(13)).toEqual([245, 105, 69]);
    expect(labelColor(255)).toEqual([69, 140, 245]);
    expect(labelColor(65536)).toEqual([69, 245, 219]);
    expect(labelColor(4294967295)).toEqual([245, 69, 196]);
    expect(labelColor(0)).toEqual([0, 0, 0]);
  });

  it('packs colours as 0xRRGGBB', () => {
    expect(new Palette().packed(1)).toBe((69 << 16) | (120 << 8) | 245);
  });
});

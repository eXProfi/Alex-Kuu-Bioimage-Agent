import { describe, expect, it } from 'vitest';

import type { ImageMetadata } from '../api/types';
import { defaultChannelDisplay } from './workspace';

function meta(colors: string[]): ImageMetadata {
  return {
    size_c: colors.length,
    channels: colors.map((color, index) => ({ index, name: `C${index}`, color, window: null })),
  } as unknown as ImageMetadata;
}

describe('defaultChannelDisplay', () => {
  it('opens distinct colours as a composite', () => {
    const m = meta(['#00FF00', '#FF00FF']);
    expect([0, 1].map((i) => defaultChannelDisplay(m, i, 1).visible)).toEqual([true, true]);
  });

  it('shows only the analysis channel when colours repeat', () => {
    const m = meta(['#FFFFFF', '#ffffff']);
    expect([0, 1].map((i) => defaultChannelDisplay(m, i, 1).visible)).toEqual([false, true]);
  });

  it('shows only the analysis channel beyond four channels', () => {
    const m = meta(['#FF0000', '#00FF00', '#0000FF', '#FFFF00', '#00FFFF']);
    expect([0, 1, 2, 3, 4].map((i) => defaultChannelDisplay(m, i, 2).visible)).toEqual([false, false, true, false, false]);
  });
});

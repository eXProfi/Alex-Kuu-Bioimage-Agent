import { describe, expect, it } from 'vitest';
import { estimateMinutes, formatMegabytes, medianFieldArea } from './quick';

describe('quick analysis helpers', () => {
  it('takes the upper median area of the sized fields like the server', () => {
    expect(medianFieldArea([{ size_y: 640, size_x: 640 }, { size_y: 256, size_x: 256 }, { size_y: null, size_x: 10 }])).toBe(640 * 640);
    expect(medianFieldArea([{ size_y: 2, size_x: 2 }, { size_y: 3, size_x: 3 }, { size_y: 1, size_x: 1 }])).toBe(4);
    expect(medianFieldArea([{}])).toBeNull();
  });

  it('shows at least one whole minute', () => {
    expect(estimateMinutes(3419.6)).toBe(57);
    expect(estimateMinutes(12)).toBe(1);
  });

  it('formats download sizes per locale', () => {
    expect(formatMegabytes(32_405_205, 'en')).toBe('32.4 MB');
    expect(formatMegabytes(32_405_205, 'ru')).toBe('32,4 МБ');
  });
});

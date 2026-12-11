import { describe, expect, it } from 'vitest';
import {
  engineDescription,
  formatBytes,
  formatDateTimeUtc,
  formatDuration,
  formatEditableNumber,
  formatMeasure,
  formatNumber,
  formatScore,
  formatSignificant,
  formatTimeUtc,
  parseEditableNumber,
  secondsBetween,
  shortJobId,
  shortRunId,
  splitEngineVersion,
} from './format';

describe('number formatting', () => {
  it('formats counts and measures per locale', () => {
    expect(formatNumber(2487.6, 'en')).toBe('2,487.6');
    expect(formatNumber(null, 'en')).toBe('—');
    expect(formatMeasure(41.2, 'en')).toBe('41.2');
    expect(formatMeasure(0.73, 'ru')).toBe('0,73');
    expect(formatMeasure(2487.6, 'en')).toBe('2,487.6');
    expect(formatMeasure(0.0000123, 'en')).toBe('1.23E-5');
  });

  it('formats binary byte sizes with localised symbols', () => {
    expect(formatBytes(512, 'en')).toBe('512 B');
    expect(formatBytes(1945, 'en')).toBe('1.9 KB');
    expect(formatBytes(16384, 'en')).toBe('16 KB');
    expect(formatBytes(277_100_000, 'en')).toBe('264 MB');
    expect(formatBytes(1945, 'ru')).toBe('1,9 КБ');
    expect(formatBytes(-1, 'en')).toBe('—');
  });

  it('formats durations with localised symbols', () => {
    expect(formatDuration(41.8, 'en')).toBe('41.8 s');
    expect(formatDuration(41.8, 'ru')).toBe('41,8 с');
    expect(formatDuration(125.6, 'en')).toBe('2 min 6 s');
    expect(formatDuration(119.6, 'ru')).toBe('2 мин 0 с');
    expect(formatDuration(null, 'en')).toBe('—');
  });
});

describe('time formatting', () => {
  it('shows UTC times', () => {
    expect(formatTimeUtc('2026-12-15T10:15:01Z')).toBe('10:15:01');
    expect(formatTimeUtc('2026-12-15T12:15:01+02:00')).toBe('10:15:01');
    expect(formatTimeUtc('not a date')).toBe('—');
    expect(formatDateTimeUtc('2026-12-15T10:15:01Z')).toBe('2026-12-15 10:15');
  });

  it('measures elapsed seconds against now for running jobs', () => {
    expect(secondsBetween('2026-12-15T10:15:00Z', '2026-12-15T10:15:41.5Z', 0)).toBe(41.5);
    expect(secondsBetween('2026-12-15T10:15:00Z', null, Date.parse('2026-12-15T10:15:10Z'))).toBe(10);
    expect(secondsBetween(null, null, 0)).toBeNull();
  });
});

describe('identifiers', () => {
  it('shortens run and job IDs', () => {
    expect(shortRunId('run_20261215T101501Z_3fa2c19b')).toBe('3fa2c19b');
    expect(shortJobId('job_9d4b7e1c55aa')).toBe('9d4b7e1c');
    expect(shortJobId('abcdef0123')).toBe('abcdef01');
  });
});

describe('engine versions', () => {
  it('drops the repeated engine name and keeps the other components', () => {
    expect(splitEngineVersion('cellpose', 'cellpose 3.1.1.3, torch 2.15.0+cpu')).toEqual({ own: '3.1.1.3', detail: 'torch 2.15.0+cpu' });
    expect(splitEngineVersion('cellpose', 'Cellpose 4.0')).toEqual({ own: '4.0', detail: null });
    expect(splitEngineVersion('cellpose', '3.1.1')).toEqual({ own: '3.1.1', detail: null });
  });

  it('describes an engine for provenance rows', () => {
    expect(engineDescription('Cellpose', 'cellpose', 'cellpose 3.1.1.3, torch 2.15.0+cpu')).toBe('Cellpose 3.1.1.3 (torch 2.15.0+cpu)');
    expect(engineDescription('Baseline', 'baseline', 'bioimage-agent 0.1.0, scikit-image 0.26.0')).toBe('Baseline (bioimage-agent 0.1.0, scikit-image 0.26.0)');
    expect(engineDescription('Cellpose', 'cellpose', 'cellpose 4.0')).toBe('Cellpose 4.0');
  });

  it('keeps a record that does not start with the engine name as detail', () => {
    expect(splitEngineVersion('baseline', 'bioimage-agent 0.1.0, scikit-image 0.26.0')).toEqual({ own: null, detail: 'bioimage-agent 0.1.0, scikit-image 0.26.0' });
    expect(splitEngineVersion('baseline', '')).toEqual({ own: null, detail: null });
  });
});

describe('editable numbers', () => {
  it('uses the UI language decimal separator without grouping', () => {
    expect(formatEditableNumber(2001.93, 'en')).toBe('2001.93');
    expect(formatEditableNumber(2001.93, 'ru')).toBe('2001,93');
    expect(formatEditableNumber(1234567.891, 'en')).toBe('1234570');
    expect(formatEditableNumber(Number.NaN, 'en')).toBe('');
  });

  it('parses either separator and rejects other text', () => {
    expect(parseEditableNumber('2001,93')).toBe(2001.93);
    expect(parseEditableNumber(' 2 001.5 ')).toBe(2001.5);
    expect(parseEditableNumber('-3')).toBe(-3);
    expect(parseEditableNumber('\u22123,5')).toBe(-3.5);
    expect(parseEditableNumber('1e3')).toBe(1000);
    expect(parseEditableNumber('.5')).toBe(0.5);
    expect(parseEditableNumber('')).toBeNull();
    expect(parseEditableNumber('12abc')).toBeNull();
    expect(parseEditableNumber('1,2,3')).toBeNull();
  });
});

describe('formatScore', () => {
  it('keeps a fixed number of decimals so score columns align', () => {
    expect(formatScore(0.9, 'en')).toBe('0.900');
    expect(formatScore(0.30392, 'en', 2)).toBe('0.30');
    expect(formatScore(0.941122, 'ru')).toBe('0,941');
    expect(formatScore(null, 'en')).toBe('—');
  });
});

describe('formatSignificant', () => {
  it('keeps three significant digits for molar IC50 values instead of rounding to 0', () => {
    expect(formatSignificant(1.1e-8, 'en')).toBe('1.1E-8');
    expect(formatSignificant(0.0109, 'en')).toBe('0.0109');
    expect(formatSignificant(10.932, 'en')).toBe('10.9');
    expect(formatSignificant(4693.2, 'en')).toBe('4,690');
    expect(formatSignificant(null, 'en')).toBe('—');
  });
});

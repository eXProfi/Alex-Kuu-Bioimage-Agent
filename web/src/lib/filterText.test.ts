import { describe, expect, it } from 'vitest';
import { formatClause, formatFilterNumber, isMicronColumn, MAX_CLAUSES, MAX_FILTER_LENGTH, parseFilter, pixelColumnFor, upsertClause } from './filterText';

describe('parseFilter', () => {
  it('accepts an empty filter', () => {
    expect(parseFilter('   ', { unitsAvailable: true })).toEqual({ ok: true, clauses: [], normalized: '' });
  });

  it('parses clauses joined by and (any case) and normalises spacing', () => {
    const result = parseFilter('area_um2>30 AND solidity >= 0.9 and touches_border == 0', { unitsAvailable: true });
    expect(result).toEqual({
      ok: true,
      clauses: [
        { column: 'area_um2', op: '>', value: 30 },
        { column: 'solidity', op: '>=', value: 0.9 },
        { column: 'touches_border', op: '==', value: 0 },
      ],
      normalized: 'area_um2 > 30 and solidity >= 0.9 and touches_border == 0',
    });
  });

  it('accepts signed, fractional and exponent numbers', () => {
    const result = parseFilter('mean_intensity < 1.5e3 and eccentricity != -.5', { unitsAvailable: false });
    expect(result.ok && result.clauses.map((c) => c.value)).toEqual([1500, -0.5]);
  });

  it('reports syntax errors with the clause', () => {
    expect(parseFilter('area_px >> 3', { unitsAvailable: true })).toEqual({ ok: false, issue: { kind: 'syntax', clause: 'area_px >> 3' } });
    expect(parseFilter('area_px > 3 or label < 4', { unitsAvailable: true })).toMatchObject({ ok: false, issue: { kind: 'syntax' } });
  });

  it('reports unknown columns', () => {
    expect(parseFilter('volume > 3', { unitsAvailable: true })).toEqual({
      ok: false,
      issue: { kind: 'column', clause: 'volume > 3', column: 'volume' },
    });
  });

  it('reports micrometre columns without a pixel size and suggests the pixel column', () => {
    expect(parseFilter('area_um2 > 30', { unitsAvailable: false })).toEqual({
      ok: false,
      issue: { kind: 'units', clause: 'area_um2 > 30', column: 'area_um2', suggestion: 'area_px' },
    });
    expect(parseFilter('perimeter_um < 9', { unitsAvailable: false })).toMatchObject({ issue: { suggestion: 'perimeter_px' } });
  });

  it('accepts column names in any letter case, as the server does', () => {
    expect(parseFilter('AREA_UM2 > 30 AND Solidity > 0.9', { unitsAvailable: true })).toMatchObject({
      ok: true,
      normalized: 'area_um2 > 30 and solidity > 0.9',
    });
  });

  it('enforces the server limits of 1024 characters and 16 clauses', () => {
    const sixteen = Array.from({ length: MAX_CLAUSES }, () => 'area_um2 > 1').join(' and ');
    expect(parseFilter(sixteen, { unitsAvailable: true }).ok).toBe(true);
    expect(parseFilter(`${sixteen} and label > 1`, { unitsAvailable: true })).toEqual({ ok: false, issue: { kind: 'clauses', clause: '' } });
    const long = `label > 1${' '.repeat(MAX_FILTER_LENGTH)}`;
    expect(parseFilter(long, { unitsAvailable: true })).toEqual({ ok: false, issue: { kind: 'length', clause: '' } });
    expect(parseFilter(long.slice(0, MAX_FILTER_LENGTH), { unitsAvailable: true }).ok).toBe(true);
  });

  it('accepts only ASCII digits and white space, as the server does', () => {
    for (const text of ['area_px > \u0663\u0660', 'area_px > \uff13\uff10', 'area_px\u3000>\u30001', 'area_px > 1\u3000and\u3000label > 1']) {
      expect(parseFilter(text, { unitsAvailable: true })).toMatchObject({ ok: false, issue: { kind: 'syntax' } });
    }
    expect(parseFilter('\u3000', { unitsAvailable: true }).ok).toBe(false);
    expect(parseFilter('\tarea_px > 1\nand label > 2 ', { unitsAvailable: true })).toMatchObject({ ok: true, normalized: 'area_px > 1 and label > 2' });
  });

  it('respects an explicit column list', () => {
    expect(parseFilter('custom > 1', { unitsAvailable: true, columns: ['custom'] }).ok).toBe(true);
  });
});

describe('clause helpers', () => {
  it('classifies micrometre columns', () => {
    expect(isMicronColumn('area_um2')).toBe(true);
    expect(isMicronColumn('equivalent_diameter_um')).toBe(true);
    expect(isMicronColumn('area_px')).toBe(false);
    expect(pixelColumnFor('solidity')).toBeUndefined();
  });

  it('upserts a clause for the same column and operator', () => {
    expect(upsertClause('area_px > 10 and solidity >= 0.9', { column: 'area_px', op: '>', value: 20 }, false)).toBe(
      'solidity >= 0.9 and area_px > 20',
    );
    expect(upsertClause('', { column: 'label', op: '==', value: 217 }, true)).toBe('label == 217');
    expect(formatClause({ column: 'area_px', op: '<=', value: 1.25 })).toBe('area_px <= 1.25');
  });
});

describe('formatFilterNumber', () => {
  // Expected values are filters.format_number (Python repr) of the same doubles.
  const cases: [number, string][] = [
    [0, '0'],
    [-0, '0'],
    [30, '30'],
    [0.9, '0.9'],
    [-0.25, '-0.25'],
    [0.0001, '0.0001'],
    [0.00009, '9e-05'],
    [0.00005, '5e-05'],
    [0.00003, '3e-05'],
    [1.5e-7, '1.5e-07'],
    [-5e-5, '-5e-05'],
    [5e-324, '5e-324'],
    [123456.789, '123456.789'],
    [1e15, '1000000000000000.0'],
    [1e15 + 2, '1000000000000002.0'],
    [1234567890123456.8, '1234567890123456.8'],
    [1e16, '1e+16'],
    [1.5e16, '1.5e+16'],
    [-1e16, '-1e+16'],
    [1e21, '1e+21'],
    [1.7976931348623157e308, '1.7976931348623157e+308'],
    [2 ** 53, '9007199254740992.0'],
    [0.1 + 0.2, '0.30000000000000004'],
  ];
  it.each(cases)('spells %s as the server does', (value, text) => {
    expect(formatFilterNumber(value)).toBe(text);
  });

  it('writes canonical clauses for brushed small bounds', () => {
    expect(parseFilter('mean_intensity > 0.00005', { unitsAvailable: true })).toMatchObject({ ok: true, normalized: 'mean_intensity > 5e-05' });
  });
});

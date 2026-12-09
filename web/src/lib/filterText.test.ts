import { describe, expect, it } from 'vitest';
import { formatClause, isMicronColumn, parseFilter, pixelColumnFor, upsertClause } from './filterText';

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

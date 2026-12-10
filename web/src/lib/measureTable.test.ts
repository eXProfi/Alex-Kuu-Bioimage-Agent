import { describe, expect, it } from 'vitest';
import { brushRange } from '../components/charts/EChart';
import { parseFilter } from './filterText';
import {
  availableColumns,
  blocksForRange,
  chartColumn,
  defaultTableColumns,
  filterFromRows,
  newBuilderRow,
  roundBound,
  rowsFromFilter,
  splitAtSpan,
  tableColumns,
  toggleColumn,
  withRange,
} from './measureTable';

describe('columns', () => {
  it('drops micrometre columns without a pixel size and keeps label first in contract order', () => {
    expect(defaultTableColumns(false)).toContain('area_px');
    expect(availableColumns(false).some((c) => c.endsWith('_um') || c.endsWith('_um2'))).toBe(false);
    expect(tableColumns(['solidity', 'area_um2', 'bogus'], true)).toEqual(['label', 'area_um2', 'solidity']);
    expect(tableColumns(['solidity', 'area_um2'], false)).toEqual(['label', 'solidity']);
    expect(tableColumns(null, true)).toEqual(defaultTableColumns(true));
    expect(toggleColumn(['label', 'solidity'], 'solidity')).toEqual(['label']);
    expect(toggleColumn(['label'], 'label')).toEqual(['label']);
    expect(chartColumn('area_um2', false, 'area_px')).toBe('area_px');
    expect(chartColumn('solidity', false, 'area_px')).toBe('solidity');
    expect(chartColumn(null, true, 'area_um2')).toBe('area_um2');
  });
});

describe('blocksForRange', () => {
  it('covers the visible rows with 200-row blocks inside the table', () => {
    expect(blocksForRange(0, 30, 50_000)).toEqual([0]);
    expect(blocksForRange(190, 230, 50_000)).toEqual([0, 1]);
    expect(blocksForRange(49_990, 50_010, 50_000)).toEqual([249]);
    expect(blocksForRange(0, -1, 50_000)).toEqual([]);
    expect(blocksForRange(0, 10, 0)).toEqual([]);
  });
});

describe('brushing', () => {
  it('rounds bounds outward to readable precision', () => {
    expect(roundBound(31.23456, 20, 'down')).toBe(31.23);
    expect(roundBound(51.23456, 20, 'up')).toBe(51.24);
    expect(roundBound(0.912345, 0.05, 'down')).toBe(0.91234);
    expect(roundBound(1234.56, 900, 'up')).toBe(1234.6);
    expect(roundBound(1234.5, 9000, 'up')).toBe(1235);
    expect(roundBound(12.3, 0, 'down')).toBe(12.3);
  });

  it('replaces the range clauses of the brushed column and keeps the rest', () => {
    const text = withRange('solidity > 0.9 and area_um2 > 30 and area_um2 != 41', 'area_um2', 32.5, 48, true);
    expect(text).toBe('solidity > 0.9 and area_um2 != 41 and area_um2 >= 32.5 and area_um2 <= 48');
    expect(parseFilter(text, { unitsAvailable: true }).ok).toBe(true);
    expect(withRange('', 'area_px', 90, 10, false)).toBe('area_px >= 10 and area_px <= 90');
    expect(withRange('garbage', 'solidity', 0.5, 0.7, true)).toBe('solidity >= 0.5 and solidity <= 0.7');
  });

  it('reads ECharts brushEnd events in data coordinates', () => {
    expect(brushRange({ areas: [{ brushType: 'lineX', coordRange: [40, 12] }] })).toEqual({ x: [12, 40] });
    expect(brushRange({ areas: [{ brushType: 'rect', coordRange: [[1, 2], [9, 3]] }] })).toEqual({ x: [1, 2], y: [3, 9] });
    expect(brushRange({ areas: [] })).toBeNull();
    expect(brushRange({ areas: [{ brushType: 'lineX', coordRange: [Number.NaN, 2] }] })).toBeNull();
  });
});

describe('filter builder rows', () => {
  it('round-trips canonical filter text', () => {
    const rows = rowsFromFilter('AREA_UM2 > 30 AND solidity > .9', true);
    expect(rows.map((r) => [r.column, r.op, r.value])).toEqual([
      ['area_um2', '>', '30'],
      ['solidity', '>', '0.9'],
    ]);
    expect(filterFromRows(rows)).toEqual({ ok: true, text: 'area_um2 > 30 and solidity > 0.9' });
    expect(rowsFromFilter('area_um2 > 30 or x', true)).toEqual([]);
  });

  it('builds exactly the bia.filter/1 grammar and rejects non-numbers', () => {
    const rows = [newBuilderRow('area_px', '>=', ' 1e3 '), newBuilderRow('touches_border', '==', '0')];
    expect(filterFromRows(rows)).toEqual({ ok: true, text: 'area_px >= 1000 and touches_border == 0' });
    const bad = newBuilderRow('solidity', '<', '0,9');
    const nan = newBuilderRow('solidity', '<', 'nan');
    expect(filterFromRows([...rows, bad, nan])).toEqual({ ok: false, invalid: [bad.id, nan.id] });
    expect(filterFromRows([])).toEqual({ ok: true, text: '' });
  });

  it('splits text around the offending span from the server', () => {
    expect(splitAtSpan('label > 1 and solidity >> 0.9', [14, 29])).toEqual(['label > 1 and ', 'solidity >> 0.9', '']);
    expect(splitAtSpan('abc', null)).toBeNull();
    expect(splitAtSpan('abc', [5, 9])).toEqual(['abc', '', '']);
  });
});

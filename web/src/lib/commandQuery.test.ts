import { describe, expect, it } from 'vitest';
import { matchRunIds, matchesText, normalizeRef, parseCommandQuery } from './commandQuery';

describe('normalizeRef', () => {
  it('canonicalises supported references', () => {
    expect(normalizeRef(' idr:6001240 ')).toBe('idr:6001240');
    expect(normalizeRef('IDR: 0042')).toBe('idr:42');
    expect(normalizeRef('zarr:https://uk1s3.embassy.ebi.ac.uk/idr/zarr/v0.4/6001240.zarr')).toBe(
      'zarr:https://uk1s3.embassy.ebi.ac.uk/idr/zarr/v0.4/6001240.zarr',
    );
    expect(normalizeRef('file:demo\\f2_synthetic.ome.tif')).toBe('file:demo/f2_synthetic.ome.tif');
  });

  it('rejects anything else', () => {
    expect(normalizeRef('idr:0')).toBeNull();
    expect(normalizeRef('zarr:http://example.org/a.zarr')).toBeNull();
    expect(normalizeRef('file:')).toBeNull();
    expect(normalizeRef('s3://bucket/key')).toBeNull();
  });
});

describe('parseCommandQuery', () => {
  it('reads IDR IDs, references, objects, run prefixes and text', () => {
    expect(parseCommandQuery('')).toEqual({ kind: 'empty' });
    expect(parseCommandQuery('6001240')).toEqual({ kind: 'ref', ref: 'idr:6001240' });
    expect(parseCommandQuery('idr:6001240')).toEqual({ kind: 'ref', ref: 'idr:6001240' });
    expect(parseCommandQuery('#217')).toEqual({ kind: 'object', label: 217 });
    expect(parseCommandQuery('# 5')).toEqual({ kind: 'object', label: 5 });
    expect(parseCommandQuery('run_20261215T1015')).toEqual({ kind: 'run', prefix: 'run_20261215t1015' });
    expect(parseCommandQuery('3FA2C19B')).toEqual({ kind: 'run', prefix: '3fa2c19b' });
    expect(parseCommandQuery('MCP Console')).toEqual({ kind: 'text', text: 'MCP Console' });
  });

  it('treats #0 and 0 as text', () => {
    expect(parseCommandQuery('#0').kind).toBe('text');
    expect(parseCommandQuery('0').kind).toBe('text');
  });
});

describe('matchRunIds', () => {
  const ids = ['run_20261215T101501Z_3fa2c19b', 'run_20261215T094102Z_8c7d0a11', 'run_20261214T080000Z_3f000000'];

  it('matches full prefixes and short suffixes, bounded', () => {
    expect(matchRunIds(ids, 'run_20261215')).toEqual(ids.slice(0, 2));
    expect(matchRunIds(ids, '3f')).toEqual([ids[0], ids[2]]);
    expect(matchRunIds(ids, '3F', 1)).toEqual([ids[0]]);
    expect(matchRunIds(ids, 'ffff')).toEqual([]);
  });
});

describe('matchesText', () => {
  it('matches any name case-insensitively', () => {
    expect(matchesText(['MCP Console', 'Консоль MCP'], 'консоль')).toBe(true);
    expect(matchesText(['Images'], 'mcp')).toBe(false);
    expect(matchesText(['Images'], '  ')).toBe(true);
  });
});

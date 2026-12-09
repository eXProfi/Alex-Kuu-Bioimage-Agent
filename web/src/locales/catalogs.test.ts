import { describe, expect, it } from 'vitest';
import { ERROR_CODES } from '../api/types';
import en from './en.json';
import ru from './ru.json';

function flatten(node: unknown, prefix = ''): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(node as Record<string, unknown>)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === 'string') out.set(path, value);
    else for (const [k, v] of flatten(value, path)) out.set(k, v);
  }
  return out;
}

const placeholders = (text: string) => [...text.matchAll(/\{\{\s*([\w.]+)\s*\}\}/g)].map((m) => m[1]).sort();

describe('UI catalogs', () => {
  const base = flatten(en);
  const russian = flatten(ru);

  it('share one key set', () => {
    expect([...russian.keys()].sort()).toEqual([...base.keys()].sort());
  });

  it('have non-empty values with the same placeholders', () => {
    for (const [key, text] of base) {
      const translated = russian.get(key) ?? '';
      expect(text.trim(), key).not.toBe('');
      expect(translated.trim(), key).not.toBe('');
      expect(placeholders(translated), key).toEqual(placeholders(text));
    }
  });

  it('title and explain every API error code', () => {
    const codes = [...ERROR_CODES].sort();
    for (const catalog of [en, ru]) {
      expect(Object.keys(catalog.errors.titles).sort()).toEqual(codes);
      expect(Object.keys(catalog.errors.recovery).sort()).toEqual(codes);
    }
  });
});

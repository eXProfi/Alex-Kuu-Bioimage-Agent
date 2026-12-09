import { describe, expect, it } from 'vitest';
import { isLocale, resolveLocale } from './locale';

describe('resolveLocale', () => {
  it('prefers the saved setting', () => {
    expect(resolveLocale('ru', ['en-US'])).toBe('ru');
    expect(resolveLocale('en', ['ru-RU'])).toBe('en');
  });

  it('falls back to the first supported browser language', () => {
    expect(resolveLocale(null, ['de-DE', 'ru-RU', 'en'])).toBe('ru');
    expect(resolveLocale('fr', ['RU'])).toBe('ru');
    expect(resolveLocale(undefined, ['en_GB'])).toBe('en');
  });

  it('defaults to English', () => {
    expect(resolveLocale(null, [])).toBe('en');
    expect(resolveLocale(42, ['de', 'fr'])).toBe('en');
  });

  it('recognises supported locales only', () => {
    expect(isLocale('ru')).toBe(true);
    expect(isLocale('ru-RU')).toBe(false);
    expect(isLocale(null)).toBe(false);
  });
});

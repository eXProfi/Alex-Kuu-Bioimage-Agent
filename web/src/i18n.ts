/**
 * Localisation bootstrap. Both catalogs are bundled, so the selected locale is
 * ready before the first render; switching language never reloads the page.
 */

import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import { BASE_LOCALE, type Locale, resolveLocale } from './lib/locale';
import en from './locales/en.json';
import ru from './locales/ru.json';

declare module 'i18next' {
  interface CustomTypeOptions {
    defaultNS: 'translation';
    resources: { translation: typeof en };
  }
}

export const catalogs = { en, ru } as const;

export async function initI18n(saved: unknown): Promise<Locale> {
  const browser = typeof navigator !== 'undefined' ? [...(navigator.languages ?? []), navigator.language] : [];
  const locale = resolveLocale(saved, browser.filter(Boolean));
  await i18n.use(initReactI18next).init({
    resources: { en: { translation: en }, ru: { translation: ru } },
    lng: locale,
    fallbackLng: BASE_LOCALE,
    supportedLngs: ['en', 'ru'],
    defaultNS: 'translation',
    interpolation: { escapeValue: false },
    returnNull: false,
    initAsync: false,
  });
  document.documentElement.lang = locale;
  return locale;
}

export async function changeLocale(locale: Locale): Promise<void> {
  await i18n.changeLanguage(locale);
  document.documentElement.lang = locale;
}

export { i18n };

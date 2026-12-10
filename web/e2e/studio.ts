/**
 * Shared steps of the Studio end-to-end specs: a clean English start, waiting
 * for the viewer tiles and the axe-core accessibility check.
 */

import AxeBuilder from '@axe-core/playwright';
import { expect, type Page } from '@playwright/test';

const STORAGE_KEY = 'bia.studio.v1';

/** Starts every test in English with a clean presentation state (once per test, not on reload). */
export async function startClean(page: Page): Promise<void> {
  await page.addInitScript(
    ([key]) => {
      if (sessionStorage.getItem('bia.e2e.initialised')) return;
      sessionStorage.setItem('bia.e2e.initialised', '1');
      localStorage.setItem(key as string, JSON.stringify({ state: { locale: 'en', showEngineering: true }, version: 1 }));
    },
    [STORAGE_KEY],
  );
}

/** Waits until the image viewer shows no tile still loading. */
export async function waitForTiles(page: Page): Promise<void> {
  const viewer = page.getByRole('region', { name: 'Image viewer' });
  await expect(viewer).toBeVisible();
  await expect(viewer.getByText('Loading tiles…')).toHaveCount(0, { timeout: 90_000 });
}

/** Serious and critical WCAG 2.1 A/AA violations reported by axe-core on the current page. */
export async function seriousViolations(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  return result.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => ({ id: v.id, impact: v.impact, help: v.help, targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')) }));
}

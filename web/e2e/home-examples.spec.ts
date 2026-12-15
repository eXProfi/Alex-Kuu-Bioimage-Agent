/**
 * Home empty state with the two example projects and the preset time estimates
 * (task_0013, Home tab S13). Two Studio servers are needed:
 *
 * BIA_URL                  a server with an empty BIA_HOME (no experiments, no runs) and network allowed;
 *                          the BBBC013 card is checked but never downloaded.
 * BIA_E2E_RUNS_URL         a server whose store holds saved experiments, the F5 plate (`bia fixtures fetch f5`)
 *                          and finished Cellpose CPU runs on it.
 * BIA_E2E_EVIDENCE         optional directory for the screenshots (default: the test output directory).
 *
 * "the synthetic example" confirms the detected plate and analyses its six fields with
 * Cellpose on the empty server (about a minute on a CPU).
 */
import { join } from 'node:path';
import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { seriousViolations, startClean } from './studio';

const RUNS_URL = process.env.BIA_E2E_RUNS_URL ?? '';
const EVIDENCE = process.env.BIA_E2E_EVIDENCE ?? '';
const STORAGE_KEY = 'bia.studio.v1';

function consoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(error.message));
  return errors;
}

async function setLocale(page: Page, locale: 'en' | 'ru'): Promise<void> {
  await page.evaluate(([key, value]) => {
    const stored = JSON.parse(localStorage.getItem(key as string) ?? '{"state":{},"version":1}');
    stored.state.locale = value;
    localStorage.setItem(key as string, JSON.stringify(stored));
  }, [STORAGE_KEY, locale]);
  await page.reload();
}

function shot(testInfo: TestInfo, name: string): string {
  return EVIDENCE ? join(EVIDENCE, name) : testInfo.outputPath(name);
}

/** Presses Tab until the focused element is `name`'s button (at most 80 presses). */
async function tabTo(page: Page, name: RegExp): Promise<void> {
  for (let index = 0; index < 80; index += 1) {
    await page.keyboard.press('Tab');
    const focused = await page.evaluate(() => {
      const element = document.activeElement;
      return element instanceof HTMLButtonElement ? element.textContent ?? '' : '';
    });
    if (name.test(focused)) return;
  }
  throw new Error(`No button named ${String(name)} is reachable with Tab`);
}

test('Home empty state offers the two example projects (en, ru)', async ({ page }, testInfo) => {
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto('/?tab=home');
  const recent = page.getByRole('region', { name: 'Recent projects' });
  await expect(recent).toContainText('No saved experiments yet. Start with an example project');
  const examples = recent.getByRole('region', { name: 'Example projects' });
  const synthetic = examples.getByRole('article', { name: 'Synthetic 6-well plate' });
  const plate = examples.getByRole('article', { name: 'BBBC013 drug plate' });
  await expect(synthetic).toContainText('generated on this computer, no download');
  await expect(synthetic.getByRole('button', { name: 'Create and open' })).toBeEnabled();
  await expect(plate).toContainText('32.4 MB download from the Broad Bioimage Benchmark Collection');
  await expect(plate.getByRole('link', { name: /CC BY 3.0/ })).toHaveAttribute('href', 'https://bbbc.broadinstitute.org/BBBC013');
  await expect(plate.getByRole('button', { name: 'Download 32.4 MB and open' })).toBeEnabled();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: shot(testInfo, 'home_task_0013_examples_en.png') });

  await setLocale(page, 'ru');
  const ruExamples = page.getByRole('region', { name: 'Недавние проекты' }).getByRole('region', { name: 'Примеры проектов' });
  await expect(ruExamples.getByRole('article', { name: 'Синтетический 6-луночный планшет' })).toBeVisible();
  await expect(ruExamples.getByRole('button', { name: 'Скачать 32,4 МБ и открыть' })).toBeEnabled();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: shot(testInfo, 'home_task_0013_examples_ru.png') });
  expect(errors).toEqual([]);
});

test('the synthetic example opens by keyboard in the scan and confirm flow and is analysed', async ({ page }, testInfo) => {
  test.setTimeout(600_000);
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto('/?tab=home');
  await expect(page.getByRole('article', { name: 'Synthetic 6-well plate' })).toBeVisible();

  await page.getByRole('tab', { name: 'Home' }).focus();
  await tabTo(page, /^(Create and open|Open example)$/);
  const detected = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.keyboard.press('Enter');
  expect((await detected).ok()).toBe(true);

  const folder = page.getByRole('textbox', { name: 'Folder in the data root' });
  await expect(folder).toHaveValue('demo/plate');
  await expect(folder).toBeFocused();
  await expect(page.getByRole('region', { name: 'Add data' })).toContainText('6 detected');
  const preview = page.getByRole('region', { name: 'Auto-detection' });
  await expect(preview).toContainText('6-well plate');
  await expect(preview.getByRole('definition').filter({ hasText: '→ nuclei' })).toBeVisible();
  await expect(preview.getByRole('definition').filter({ hasText: '→ marker' })).toBeVisible();
  const analysis = page.getByRole('region', { name: 'Choose analysis' });
  await expect(analysis.getByText('No time estimate yet: no comparable finished runs in this store.').first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: shot(testInfo, 'home_task_0013_examples_detected_en.png') });

  // The normal confirm and analyse steps follow.
  await page.getByRole('button', { name: 'Confirm detection' }).click();
  await expect(page.getByRole('status').filter({ hasText: /saved at revision/ })).toBeVisible();
  await page.getByRole('button', { name: 'Analyze whole experiment' }).click();
  const results = page.getByRole('region', { name: 'Results summary' });
  await expect(results.getByRole('status').filter({ hasText: '6 of 6 fields complete, 0 failed' })).toBeVisible({ timeout: 540_000 });

  // Those six runs are now the measured basis of the estimate for the same plate.
  await page.getByRole('region', { name: 'Recent projects' }).getByRole('button', { name: 'Examples' }).click();
  await page.getByRole('article', { name: 'Synthetic 6-well plate' }).getByRole('button', { name: 'Open example' }).click();
  await expect(page.getByRole('region', { name: 'Choose analysis' }).getByText(/from your recent runs on CPU \(n = 6\)/).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test('with saved experiments the examples stay reachable and the F5 example opens with an estimate', async ({ page }, testInfo) => {
  expect(RUNS_URL, 'BIA_E2E_RUNS_URL names the server with experiments, F5 and runs').not.toBe('');
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto(`${RUNS_URL}/?tab=home`);
  const recent = page.getByRole('region', { name: 'Recent projects' });
  await expect(recent.getByRole('table')).toBeVisible();
  await expect(recent.getByRole('region', { name: 'Example projects' })).toHaveCount(0);
  const toggle = recent.getByRole('button', { name: 'Examples' });
  await toggle.focus();
  await page.keyboard.press('Enter');
  await expect(toggle).toHaveAttribute('aria-pressed', 'true');
  const plate = recent.getByRole('article', { name: 'BBBC013 drug plate' });
  await expect(plate).toContainText('present in f5/plate');
  await expect(plate.getByRole('link', { name: /CC BY 3.0/ })).toBeVisible();

  const open = plate.getByRole('button', { name: 'Open example' });
  await open.focus();
  const detected = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.keyboard.press('Enter');
  expect((await detected).ok()).toBe(true);
  await expect(page.getByRole('region', { name: 'Add data' })).toContainText('96 detected');
  await expect(page.getByRole('region', { name: 'Auto-detection' })).toContainText('96-well plate');
  const analysis = page.getByRole('region', { name: 'Choose analysis' });
  const estimate = analysis.getByRole('radio', { name: /Marker-positive nuclei/ }).locator('xpath=..');
  await expect(estimate).toContainText(/about \d+ min · from your recent runs on CPU \(n = 20\)/);
  expect(await seriousViolations(page)).toEqual([]);
  await analysis.scrollIntoViewIfNeeded();
  await page.screenshot({ path: shot(testInfo, 'home_task_0013_examples_estimate_en.png') });

  await setLocale(page, 'ru');
  await page.getByRole('region', { name: 'Недавние проекты' }).getByRole('button', { name: 'Примеры' }).click();
  await page.getByRole('article', { name: 'Планшет BBBC013 с препаратами' }).getByRole('button', { name: 'Открыть пример' }).click();
  const ruAnalysis = page.getByRole('region', { name: 'Выбор анализа' });
  await expect(ruAnalysis.getByText(/около \d+ мин/).first()).toBeVisible();
  await expect(ruAnalysis.getByText(/по вашим недавним запускам на CPU \(n = 20\)/).first()).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await ruAnalysis.scrollIntoViewIfNeeded();
  await page.screenshot({ path: shot(testInfo, 'home_task_0013_examples_estimate_ru.png') });
  expect(errors).toEqual([]);
});

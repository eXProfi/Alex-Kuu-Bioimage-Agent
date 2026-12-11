/** W6 folder-detection preview. Serve Studio with the cached F5 data root. */
import { expect, test } from '@playwright/test';
import { seriousViolations, startClean } from './studio';

test('Home previews the F5 plate and rejects folders outside the data root', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=home');
  await expect(page.getByRole('tab', { name: 'Home' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('heading', { name: 'Quick analysis' })).toBeVisible();

  const folder = page.getByRole('textbox', { name: 'Folder in the data root' });
  await folder.fill('../outside');
  const denied = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.getByRole('button', { name: 'Scan folder' }).click();
  expect((await denied).ok()).toBe(false);

  await folder.fill(process.env.BIA_E2E_F5_FOLDER ?? 'f5/plate');
  const detected = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.getByRole('button', { name: 'Scan folder' }).click();
  expect((await detected).ok()).toBe(true);
  const preview = page.getByRole('region', { name: 'Detected images' });
  await expect(preview).toContainText('96 detected');
  await expect(preview).toContainText('96-well plate');
  const table = preview.getByRole('table');
  await expect(table.locator('tbody tr')).toHaveCount(96);
  const first = table.locator('tbody tr').first();
  await expect(first).toContainText('FKHR-EGFP');
  await expect(first).toContainText('marker');
  await expect(first).toContainText('DNA (DRAQ)');
  await expect(first).toContainText('nuclei');
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-en.png') });

  await page.evaluate(() => {
    const key = 'bia.studio.v1';
    const value = JSON.parse(localStorage.getItem(key) ?? '{}');
    value.state.locale = 'ru';
    localStorage.setItem(key, JSON.stringify(value));
  });
  await page.reload();
  await page.getByRole('textbox', { name: 'Папка в каталоге данных' }).fill(process.env.BIA_E2E_F5_FOLDER ?? 'f5/plate');
  await page.getByRole('button', { name: 'Просканировать папку' }).click();
  await expect(page.getByRole('region', { name: 'Обнаруженные снимки' })).toContainText('Обнаружено 96');
  await expect(page.getByText('У некоторых снимков в метаданных нет размера пикселя.', { exact: false })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath('home-ru.png') });
});

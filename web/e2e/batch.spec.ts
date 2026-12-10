/**
 * Batch & Jobs tab, upper half (task_0007, S12): the live IDR browser
 * (study → project → dataset → images), the batch run with its item grid and
 * header actions, the batch summary table with its CSV export, the per-image
 * charts, and the metadata and preview of a selected image. The tab is
 * captured at 1920×1080 (`batch.png`, `batch-idr.png`, `batch-ru.png` in the
 * Playwright output directory), its controls are reached and activated with
 * the keyboard, and axe-core reports no serious or critical violation.
 *
 * The server must already hold the batches; the spec never starts one:
 *
 *   bia fixtures fetch b20                         (20 BBBC039 images, SHA-256 pinned)
 *   copy them to <data root>/proof20 and truncate one file to 1 KiB
 *   bia batch --folder proof20 --idempotency-key K  (cancel it, then repeat with K)
 *   bia batch --dataset 7754                        (IDR; per-item SOURCE_UNREACHABLE while EBI S3 refuses connections)
 *   bia serve --no-browser
 *
 * BIA_E2E_BATCH      batch ID of the 20-image folder batch (default: the newest folder batch with 20 items and one failure).
 * BIA_E2E_IDR_BATCH  batch ID of the IDR dataset batch (default: the newest batch of an idr-dataset query).
 * BIA_E2E_WALK_FOLDER optional data-root folder (e.g. b20/images): walks W5 in the Studio — starts a
 *                    Cellpose batch on it, cancels at the next item, resumes the missing items with the
 *                    same key (captures `batch-running.png`, `batch-cancelled.png`, `batch-resumed.png`).
 */

import { expect, type Page, test } from '@playwright/test';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

interface BatchSummary {
  batch_id: string;
  counts: { total: number; succeeded: number; failed: number };
  request: { query?: string | null; folder?: string | null };
}

async function batches(page: Page): Promise<BatchSummary[]> {
  const response = await page.request.get('/api/batches?limit=50');
  expect(response.ok()).toBe(true);
  return (await response.json()) as BatchSummary[];
}

async function tabStops(page: Page, limit = 220): Promise<string[]> {
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  const names: string[] = [];
  for (let i = 0; i < limit; i += 1) {
    await page.keyboard.press('Tab');
    names.push(
      await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el) return '';
        const label = el instanceof HTMLInputElement || el instanceof HTMLSelectElement ? el.labels?.[0]?.textContent : null;
        return (el.getAttribute('aria-label') ?? label ?? el.textContent ?? '').trim().replace(/\s+/g, ' ');
      }),
    );
  }
  return names;
}

async function capture(page: Page, testInfo: { project: { outputDir: string }; attach: (n: string, o: { body: Buffer; contentType: string }) => Promise<void> }, name: string) {
  await page.mouse.move(0, 0);
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`) });
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

async function chooseBatch(page: Page, batchId: string) {
  const select = page.getByRole('combobox', { name: 'Batch', exact: true });
  const value = await select.locator('option').evaluateAll((options, id) => (options as HTMLOptionElement[]).find((o) => o.value === id)?.value ?? null, batchId);
  expect(value, `batch ${batchId} is listed`).toBe(batchId);
  await select.selectOption(batchId);
}

test('Batch & Jobs: IDR browser, batch grid, summary table, CSV export and charts', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=batch');
  await expect(page.getByRole('tab', { name: 'Batch & Jobs' })).toHaveAttribute('aria-selected', 'true');

  const all = await batches(page);
  const batchId = process.env.BIA_E2E_BATCH ?? all.find((b) => b.counts.total === 20 && b.counts.failed === 1 && b.request.folder)?.batch_id;
  expect(batchId, 'a 20-image folder batch exists (bia batch --folder proof20)').toBeTruthy();

  // Live IDR browsing: study idr0062 → project → dataset Blastocysts → its 11 images.
  const browser = page.getByRole('region', { name: 'Image browser' });
  const project = browser.getByRole('button', { name: 'Expand idr0062-blin-nuclearsegmentation/experimentA' });
  await expect(project, 'IDR JSON API reachable').toBeVisible({ timeout: 60_000 });
  await project.focus();
  await page.keyboard.press('Enter');
  const dataset = browser.getByRole('button', { name: 'Blastocysts (11)' });
  await expect(dataset).toBeVisible({ timeout: 60_000 });
  await dataset.focus();
  await page.keyboard.press('Enter');
  await expect(dataset).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('form', { name: 'Start a batch' })).toContainText('Selection: Blastocysts (11)');
  await expect(browser.getByRole('button', { name: /^6001\d{3}\s*\d+\/11$/ })).toHaveCount(11, { timeout: 60_000 });

  await chooseBatch(page, batchId as string);
  const run = page.getByRole('region', { name: 'Batch run' });
  await expect(run).toContainText(batchId as string);
  const grid = run.getByRole('list', { name: 'Images of the batch (20)' });
  await expect(grid.getByRole('listitem')).toHaveCount(20);
  await expect(grid.getByText(/^DONE · \d+ objs$/)).toHaveCount(19);
  await expect(grid.getByText('SOURCE_INVALID')).toHaveCount(1);
  await expect(run.getByRole('progressbar', { name: 'Items processed' })).toHaveAttribute('aria-valuenow', '20');
  await expect(run.getByRole('button', { name: 'Cancel at next item' })).toHaveAttribute('aria-disabled', 'true');
  await expect(run.getByRole('button', { name: 'Resume missing' })).not.toHaveAttribute('aria-disabled', 'true');
  const csvLink = run.getByRole('link', { name: 'Export summary CSV' });
  await expect(csvLink).toHaveAttribute('href', `/api/batches/${batchId}/summary.csv`);
  const csv = await page.request.get(`/api/batches/${batchId}/summary.csv`);
  expect(csv.headers()['content-type']).toContain('text/csv');
  const lines = (await csv.text()).trim().split(/\r?\n/);
  expect(lines[0]).toMatch(/^index,ref,name,status,attempts,run_id,object_count,area_unit,area_median/);
  expect(lines).toHaveLength(21);

  const summary = page.getByRole('region', { name: 'Batch summary' });
  await expect(summary.getByRole('table').locator('tbody tr')).toHaveCount(20);
  await expect(summary).toContainText('20 images · 19 done · 0 running · 0 queued · 1 failed · 0 not processed');
  await expect(page.getByRole('img', { name: /^Bar chart of the object count of each image; 19 images succeeded$/ })).toBeVisible();
  await expect(page.getByRole('img', { name: /^Box plot of the object areas/ })).toBeVisible();

  // Keyboard: open the second image of the grid; its metadata and segmentation overlay appear.
  const second = grid.getByRole('button', { name: /^Image 2, / });
  await second.focus();
  await page.keyboard.press('Enter');
  await expect(second).toHaveAttribute('aria-pressed', 'true');
  const metadata = page.getByRole('region', { name: 'Image metadata' });
  await expect(metadata.getByRole('table')).toContainText('tiff', { timeout: 30_000 });
  const preview = page.getByRole('region', { name: /^Selected image: / }).getByRole('img');
  await expect(preview).toHaveJSProperty('complete', true);
  expect(await preview.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

  await capture(page, testInfo, 'batch');

  const stops = await tabStops(page);
  for (const expected of [/^Expand /, /^Start batch$/, /^Resume missing$/, /^Export summary CSV$/, /^Image 1, /, /^Open run run_/]) {
    expect(stops.some((s) => expected.test(s)), `Tab reaches ${expected}`).toBe(true);
  }
  expect(await seriousViolations(page)).toEqual([]);
});

test('Batch & Jobs: an IDR dataset batch fails per item with SOURCE_UNREACHABLE and completes', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=batch');
  const all = await batches(page);
  const batchId = process.env.BIA_E2E_IDR_BATCH ?? all.find((b) => b.request.query?.startsWith('idr-dataset:'))?.batch_id;
  expect(batchId, 'an IDR dataset batch exists (bia batch --dataset 7754)').toBeTruthy();
  await chooseBatch(page, batchId as string);
  const run = page.getByRole('region', { name: 'Batch run' });
  await expect(run).toContainText(batchId as string);
  const grid = run.getByRole('list', { name: /^Images of the batch/ });
  await expect.poll(() => grid.getByRole('listitem').count()).toBeGreaterThan(0);
  const total = await grid.getByRole('listitem').count();
  await expect(grid.getByText('SOURCE_UNREACHABLE')).toHaveCount(total);
  await expect(run.getByText('Failed', { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Batch summary' })).toContainText(`${total} images · 0 done · 0 running · 0 queued · ${total} failed`);
  await capture(page, testInfo, 'batch-idr');
  expect(await seriousViolations(page)).toEqual([]);
});

test('Batch & Jobs in Russian', async ({ page }, testInfo) => {
  await page.addInitScript(() => {
    localStorage.setItem('bia.studio.v1', JSON.stringify({ state: { locale: 'ru', showEngineering: true }, version: 1 }));
  });
  await page.goto('/?tab=batch');
  await expect(page.getByRole('region', { name: 'Пакетный запуск' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Обозреватель изображений' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Отменить после текущего' })).toBeVisible();
  await capture(page, testInfo, 'batch-ru');
});

test('Batch & Jobs W5 walk: start, cancel at the next item, resume the missing items', async ({ page }, testInfo) => {
  const folder = process.env.BIA_E2E_WALK_FOLDER;
  test.skip(!folder, 'set BIA_E2E_WALK_FOLDER to start a real batch from the Studio');
  test.setTimeout(900_000);
  await startClean(page);
  await page.goto('/?tab=batch');
  const browser = page.getByRole('region', { name: 'Image browser' });
  await browser.getByRole('button', { name: 'Data root' }).click();
  const input = browser.getByRole('textbox', { name: 'Folder in the data root' });
  await input.fill(folder as string);
  await input.press('Enter');
  const node = browser.getByRole('button', { name: new RegExp(`^Folder ${(folder as string).replace(/[/.]/g, '\\$&')} \\(\\d+\\)$`) });
  await expect(node).toBeVisible({ timeout: 30_000 });
  await node.click();
  await expect(node).toHaveAttribute('aria-pressed', 'true');

  const run = page.getByRole('region', { name: 'Batch run' });
  await run.getByRole('button', { name: 'Start batch' }).click();
  const state = run.locator('.batch-progress-row .chip');
  await expect(state).toHaveText(/Queued|Running/, { timeout: 30_000 });
  const grid = run.getByRole('list', { name: /^Images of the batch/ });
  const total = await grid.getByRole('listitem').count();
  expect(total).toBeGreaterThan(3);
  await expect(grid.getByText(/^RUNNING/)).toHaveCount(1, { timeout: 60_000 });
  await expect(grid.getByText('QUEUED').first()).toBeVisible();
  await capture(page, testInfo, 'batch-running');

  // Two images done: cancel; the running image finishes and the rest are not processed.
  await expect.poll(() => grid.getByText(/^DONE · /).count(), { timeout: 300_000 }).toBeGreaterThanOrEqual(2);
  const cancel = run.getByRole('button', { name: 'Cancel at next item' });
  await cancel.focus();
  await page.keyboard.press('Enter');
  await expect(state).toHaveText('Cancelled', { timeout: 180_000 });
  const done = await grid.getByText(/^DONE · /).count();
  expect(done).toBeGreaterThanOrEqual(2);
  await expect(grid.getByText('NOT PROCESSED')).toHaveCount(total - done);
  const firstRuns = await page.getByRole('region', { name: 'Batch summary' }).getByRole('button', { name: /^Open run / }).evaluateAll((els) => els.map((e) => e.getAttribute('aria-label')));
  await capture(page, testInfo, 'batch-cancelled');

  // Resume missing: same key, only the images that did not succeed run again.
  await run.getByRole('button', { name: 'Resume missing' }).click();
  await expect(run).toContainText('resumed ×1', { timeout: 30_000 });
  await expect(state).toHaveText('Succeeded', { timeout: 600_000 });
  await expect(grid.getByText(/^DONE · /)).toHaveCount(total);
  const allRuns = await page.getByRole('region', { name: 'Batch summary' }).getByRole('button', { name: /^Open run / }).evaluateAll((els) => els.map((e) => e.getAttribute('aria-label')));
  expect(allRuns).toHaveLength(total);
  for (const label of firstRuns) expect(allRuns).toContain(label);
  await capture(page, testInfo, 'batch-resumed');
});

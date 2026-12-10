/**
 * Engine selector against a live Studio (task_0004): the Images tab lists the
 * engines the server reports, with their availability; choosing the bioimage.io
 * engine runs the pinned model on the open image and the Inspector names the
 * model identity recorded in the manifest. Captures evidence and runs axe-core.
 *
 * BIA_E2E_REF defaults to the synthetic demo image F2 (`bia demo-data`); the
 * server needs the pinned model cached (`bia models pull`) when it runs offline.
 */

import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { seriousViolations, startClean, waitForTiles } from './studio';

const REF = process.env.BIA_E2E_REF ?? 'file:demo/f2_synthetic.ome.tif';
const EVIDENCE_DIR = fileURLToPath(new URL('../../docs/evidence/', import.meta.url));

interface EngineInfo {
  name: string;
  available: boolean;
  models: string[];
}

test('engine selector lists the server engines and runs the bioimage.io model', async ({ page, request }) => {
  await startClean(page);
  const status = await request.get('/api/status');
  expect(status.ok()).toBe(true);
  const engines = ((await status.json()) as { engines: EngineInfo[] }).engines;
  const bioimageio = engines.find((e) => e.name === 'bioimageio');
  expect(bioimageio, 'the server reports the bioimageio engine').toBeDefined();
  expect(bioimageio?.available, 'the pinned model is usable (cached or online)').toBe(true);

  const firstTile = page.waitForResponse((r) => r.url().includes('/api/images/tile') && r.ok(), { timeout: 90_000 });
  await page.goto(`/?${new URLSearchParams({ ref: REF, tab: 'images' }).toString()}`);
  await firstTile;
  await waitForTiles(page);

  // One option per server engine, in the server's order, unavailable ones marked.
  const select = page.getByLabel('Engine', { exact: true });
  const options = select.locator('option');
  await expect(options).toHaveCount(engines.length);
  expect(await options.evaluateAll((nodes) => nodes.map((n) => (n as HTMLOptionElement).value))).toEqual(engines.map((e) => e.name));
  for (const engine of engines) {
    const option = select.locator(`option[value="${engine.name}"]`);
    if (engine.available) await expect(option).not.toContainText('(unavailable)');
    else await expect(option).toContainText('(unavailable)');
  }
  await expect(select.locator('option[value="bioimageio"]')).toHaveText(`bioimage.io model ${bioimageio?.models[0] ?? ''}`);

  await select.selectOption('bioimageio');
  // The model runs at native scale: the Cellpose diameter does not apply and is disabled.
  await expect(page.getByLabel('Diameter (px)')).toBeDisabled();
  const started = page.waitForResponse((r) => r.url().endsWith('/api/segment') && r.request().method() === 'POST', { timeout: 30_000 });
  await page.getByRole('button', { name: /Run segmentation/ }).click();
  const job = (await (await started).json()) as { run_id: string; engine: string };
  expect(job.engine).toBe('bioimageio');

  // The finished run opens; the Inspector shows the pinned model identity from the manifest.
  const inspector = page.getByRole('complementary', { name: 'Run' });
  await expect(inspector.getByText(job.run_id)).toBeVisible({ timeout: 180_000 });
  await expect(inspector.getByText(/^affable-shark 1\.2 \(torchscript, sha256 841095050865\)$/)).toBeVisible();
  await expect(inspector.getByText(/^bioimage\.io /)).toBeVisible();
  await expect(page.getByRole('table', { name: 'Measurements preview' })).toBeVisible();
  await page.waitForResponse((r) => r.url().includes('/label-tile') && r.ok(), { timeout: 60_000 }).catch(() => undefined);
  await waitForTiles(page);

  await page.mouse.move(0, 0);
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: `${EVIDENCE_DIR}engine_bioimageio_task_0004.png`, fullPage: true });
  expect(await seriousViolations(page)).toEqual([]);

  // Russian catalog: the same selector and model row.
  await page.getByRole('button', { name: 'Settings' }).click();
  await page.getByRole('menuitemradio', { name: 'Русский' }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
  await expect(page.locator('option[value="bioimageio"]')).toHaveText(`Модель bioimage.io ${bioimageio?.models[0] ?? ''}`);
});

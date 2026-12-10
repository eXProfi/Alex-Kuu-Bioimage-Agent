/**
 * Overview screenshot for CI (task_0003): the Studio's Images workspace on the
 * synthetic F2 demo image with its newest successful run (viewer tiles and
 * labels, run inspector, measurements table), captured in English as
 * `overview.png` in the Playwright output directory, with no serious or
 * critical axe-core violation. It needs no network.
 *
 * The run must exist before the spec starts; the spec never segments itself:
 *
 *   bia demo-data
 *   bia segment file:demo/f2_synthetic.ome.tif --engine baseline
 *   bia serve --no-browser
 *
 * BIA_E2E_REF overrides the image reference; BIA_URL and BIA_E2E_OUTPUT are
 * described in playwright.config.ts.
 */

import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { seriousViolations, startClean, waitForTiles } from './studio';

const REF = process.env.BIA_E2E_REF ?? 'file:demo/f2_synthetic.ome.tif';

test('Overview: Images workspace with the newest run of the demo image', async ({ page }, testInfo) => {
  await startClean(page);
  const firstTile = page.waitForResponse((r) => r.url().includes('/api/images/tile') && r.ok(), { timeout: 90_000 });
  const firstLabelTile = page.waitForResponse((r) => r.url().includes('/label-tile') && r.ok(), { timeout: 90_000 });
  await page.goto(`/?${new URLSearchParams({ ref: REF, tab: 'images' }).toString()}`);
  await firstTile;

  await expect(page.getByRole('tab', { name: 'Images' })).toHaveAttribute('aria-selected', 'true');
  const table = page.getByRole('table', { name: 'Measurements preview' });
  await expect(table, `a successful run of ${REF} exists (seed it with bia segment)`).toBeVisible({ timeout: 60_000 });
  await expect(table.getByRole('row').nth(1)).toBeVisible();
  await firstLabelTile;
  await waitForTiles(page);

  await page.mouse.move(0, 0);
  const screenshot = join(testInfo.project.outputDir, 'overview.png');
  // Attach the bytes, not the path: a path attachment copies the PNG into the test's
  // attachments folder, and the uploaded output directory would hold it twice.
  const png = await page.screenshot({ path: screenshot, fullPage: true });
  await testInfo.attach('overview', { body: png, contentType: 'image/png' });
  expect(await seriousViolations(page)).toEqual([]);
});

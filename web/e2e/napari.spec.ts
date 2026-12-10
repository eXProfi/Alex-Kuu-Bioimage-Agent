/**
 * "Open in napari" (control C11, region S2; task_0006, J6): with a run open, the
 * header button launches napari on the server's desktop through
 * `POST /api/runs/{run_id}/open-in-napari`, the header announces the viewer
 * process, and the header is captured as `napari-header.png` in the Playwright
 * output directory. The spec stops the napari process it caused.
 *
 * Local proof only: it needs a loopback-bound server on a desktop machine with the
 * optional napari extra (`uv sync --extra tracking --extra napari`). CI has no Qt;
 * there the button stays disabled with the server's reason, which the second test
 * checks against any server that reports napari as unavailable.
 *
 *   bia segment file:demo/f2_synthetic.ome.tif --engine baseline
 *   bia serve --no-browser
 *
 * BIA_E2E_REF and BIA_E2E_RUN choose the run (default: the newest run of the F2 demo image).
 */

import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { seriousViolations, startClean, waitForTiles } from './studio';

const REF = process.env.BIA_E2E_REF ?? 'file:demo/f2_synthetic.ome.tif';
const RUN = process.env.BIA_E2E_RUN;

async function napariStatus(baseURL: string | undefined): Promise<{ available: boolean; reason?: string | null }> {
  const response = await fetch(new URL('/api/status', baseURL ?? 'http://127.0.0.1:8765'));
  const status = (await response.json()) as { napari: { available: boolean; reason?: string | null } };
  return status.napari;
}

function openUrl(): string {
  const params: Record<string, string> = { ref: REF, tab: 'images' };
  if (RUN) params.run = RUN;
  return `/?${new URLSearchParams(params).toString()}`;
}

test('Open in napari launches a viewer for the open run', async ({ page, baseURL }, testInfo) => {
  const napari = await napariStatus(baseURL);
  test.skip(!napari.available, `napari unavailable on the server: ${napari.reason ?? ''}`);
  await startClean(page);
  await page.goto(openUrl());
  const table = page.getByRole('table', { name: 'Measurements preview' });
  await expect(table, `a successful run of ${REF} exists`).toBeVisible({ timeout: 60_000 });
  await waitForTiles(page);

  const button = page.getByRole('button', { name: 'Open in napari' });
  await expect(button).not.toHaveAttribute('aria-disabled', 'true');
  const launched = page.waitForResponse((r) => r.url().includes('/open-in-napari') && r.request().method() === 'POST');
  await button.click();
  const response = await launched;
  expect(response.status()).toBe(202);
  const body = (await response.json()) as { run_id: string; pid: number; command: string[] };
  try {
    expect(body.command.slice(-2)).toEqual(['view', body.run_id]);
    await expect(page.getByRole('status').filter({ hasText: `process ${body.pid}` })).toBeVisible();
    await page.mouse.move(0, 0);
    const header = page.locator('.image-header');
    const png = await header.screenshot({ path: join(testInfo.project.outputDir, 'napari-header.png') });
    await testInfo.attach('napari-header', { body: png, contentType: 'image/png' });
    await testInfo.attach('napari-launch', { body: Buffer.from(JSON.stringify(body)), contentType: 'application/json' });
    expect(await seriousViolations(page)).toEqual([]);
  } finally {
    // The viewer is a separate process on this desktop; stop it so the test leaves nothing running.
    try {
      process.kill(body.pid);
    } catch {
      // already closed
    }
  }
});

test('Open in napari is disabled with the server reason when napari is unavailable', async ({ page, baseURL }) => {
  const napari = await napariStatus(baseURL);
  test.skip(napari.available, 'napari is available on this server');
  await startClean(page);
  await page.goto(openUrl());
  const button = page.getByRole('button', { name: 'Open in napari' });
  await expect(button).toHaveAttribute('aria-disabled', 'true');
  await button.hover();
  await expect(page.getByRole('tooltip')).toContainText(napari.reason ?? '');
});

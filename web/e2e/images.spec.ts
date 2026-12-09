/**
 * Images tab acceptance against a live Studio (task_0002 acceptance 6–7):
 * tiles and labels load, a clicked object is the same label in the viewer,
 * inspector and table, keyboard controls work, both locales are captured as
 * evidence, axe-core finds no serious or critical violation, hiding the
 * engineering tabs keeps MCP Console reachable through Ctrl+K, and a reload
 * restores the presentation state.
 */

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const REF = process.env.BIA_E2E_REF ?? 'idr:6001240';
const RUN = process.env.BIA_E2E_RUN ?? null;
const EVIDENCE_DIR = fileURLToPath(new URL('../../docs/evidence/', import.meta.url));
const STORAGE_KEY = 'bia.studio.v1';

function evidencePath(name: string): string {
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  return `${EVIDENCE_DIR}${name}`;
}

/** Starts every test in English with a clean presentation state (once per test, not on reload). */
async function startClean(page: Page): Promise<void> {
  await page.addInitScript(
    ([key]) => {
      if (sessionStorage.getItem('bia.e2e.initialised')) return;
      sessionStorage.setItem('bia.e2e.initialised', '1');
      localStorage.setItem(key as string, JSON.stringify({ state: { locale: 'en', showEngineering: true }, version: 1 }));
    },
    [STORAGE_KEY],
  );
}

async function openImage(page: Page): Promise<void> {
  const params = new URLSearchParams({ ref: REF, tab: 'images' });
  if (RUN) params.set('run', RUN);
  const firstTile = page.waitForResponse((r) => r.url().includes('/api/images/tile') && r.ok(), { timeout: 90_000 });
  await page.goto(`/?${params.toString()}`);
  await firstTile;
  await waitForTiles(page);
}

async function waitForTiles(page: Page): Promise<void> {
  const viewer = page.getByRole('region', { name: 'Image viewer' });
  await expect(viewer).toBeVisible();
  await expect(viewer.getByText('Loading tiles…')).toHaveCount(0, { timeout: 90_000 });
}

/** Makes sure a successful run is shown; starts one when the image has none yet. */
async function ensureRun(page: Page): Promise<void> {
  const table = page.getByRole('table', { name: 'Measurements preview' });
  if (await table.isVisible().catch(() => false)) return;
  const noRun = page.getByText('No run yet. Press Run segmentation to analyse the current plane.');
  if (await noRun.isVisible({ timeout: 10_000 }).catch(() => false)) {
    await page.getByRole('button', { name: /Run segmentation/ }).click();
  }
  await expect(table).toBeVisible({ timeout: 180_000 });
  await page.waitForResponse((r) => r.url().includes('/label-tile') && r.ok(), { timeout: 60_000 }).catch(() => undefined);
  await waitForTiles(page);
}

function inspectorHeading(page: Page): Locator {
  return page.getByRole('complementary', { name: /Selected object #\d+|Run/ }).getByRole('heading', { level: 2 });
}

async function selectedLabel(page: Page): Promise<number> {
  const text = (await inspectorHeading(page).textContent()) ?? '';
  const match = /#(\d+)/.exec(text);
  expect(match, `inspector heading "${text}" names an object`).not.toBeNull();
  return Number(match?.[1]);
}

async function seriousViolations(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
  return result.violations
    .filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => ({ id: v.id, impact: v.impact, help: v.help, targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')) }));
}

test.describe('Images tab', () => {
  test.beforeEach(async ({ page }) => {
    await startClean(page);
  });

  test('loads tiles, selects an object, captures evidence and passes axe', async ({ page }) => {
    await openImage(page);
    await ensureRun(page);

    // Table row → inspector: the most convex object keeps its centroid inside the object.
    const table = page.getByRole('table', { name: 'Measurements preview' });
    await table.getByRole('columnheader', { name: /Solidity/ }).getByRole('button').click();
    await table.getByRole('columnheader', { name: /Solidity/ }).getByRole('button').click();
    await expect(table.getByRole('columnheader', { name: /Solidity/ })).toHaveAttribute('aria-sort', 'descending');
    const firstRow = table.getByRole('row').nth(1);
    await firstRow.click();
    await expect(firstRow).toHaveAttribute('aria-selected', 'true');
    const label = await selectedLabel(page);
    await expect(inspectorHeading(page)).toHaveText(`Selected object #${label}`);

    // Viewer click → the same label: zoom to the object, then click the viewer centre.
    await page.getByRole('button', { name: 'Zoom to object' }).click();
    await page.waitForTimeout(1500);
    await waitForTiles(page);
    await page.keyboard.press('Escape');
    await expect(inspectorHeading(page)).toHaveText('Run');
    const canvas = page.getByRole('application', { name: /Image and labels/ });
    const box = await canvas.boundingBox();
    expect(box).not.toBeNull();
    await page.mouse.click((box?.x ?? 0) + (box?.width ?? 0) / 2, (box?.y ?? 0) + (box?.height ?? 0) / 2);
    await expect(inspectorHeading(page)).toHaveText(`Selected object #${label}`);
    await expect(table.locator(`[role="row"][aria-selected="true"]`)).toContainText(`#${label}`);

    // Keyboard: layer toggles 1–3 and the Z slider (when the image has Z planes).
    const labelsToggle = page.getByRole('button', { name: 'Labels', exact: true });
    await expect(labelsToggle).toHaveAttribute('aria-pressed', 'true');
    await page.locator('body').press('2');
    await expect(labelsToggle).toHaveAttribute('aria-pressed', 'false');
    await page.locator('body').press('2');
    await expect(labelsToggle).toHaveAttribute('aria-pressed', 'true');
    const zSlider = page.getByRole('slider', { name: 'Z plane' });
    if ((await zSlider.count()) > 0) {
      const before = Number(await zSlider.inputValue());
      await zSlider.focus();
      await page.keyboard.press('ArrowRight');
      await expect(zSlider).toHaveValue(String(before + 1));
      await page.keyboard.press('ArrowLeft');
      await expect(zSlider).toHaveValue(String(before));
      await waitForTiles(page);
    }

    await page.mouse.move(0, 0);
    await page.screenshot({ path: evidencePath('images_task_0002_en.png'), fullPage: true });
    expect(await seriousViolations(page)).toEqual([]);

    // Russian: the same state, every visible string from the Russian catalog.
    await page.getByRole('button', { name: 'Settings' }).click();
    await page.getByRole('menuitemradio', { name: 'Русский' }).click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
    await expect(page.getByRole('tab', { name: 'Изображения' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('complementary', { name: `Выбран объект #${label}` })).toBeVisible();
    await waitForRussianTiles(page);
    await page.mouse.move(0, 0);
    await page.screenshot({ path: evidencePath('images_task_0002_ru.png'), fullPage: true });
    expect(await seriousViolations(page)).toEqual([]);

    // Reload restores locale, image, run, selection and layers.
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('lang', 'ru');
    await expect(page.getByRole('complementary', { name: `Выбран объект #${label}` })).toBeVisible({ timeout: 60_000 });
    await expect(page.getByRole('button', { name: 'Маски', exact: true })).toHaveAttribute('aria-pressed', 'true');
  });

  test('hiding engineering tabs keeps MCP Console reachable with Ctrl+K', async ({ page }) => {
    await openImage(page);
    const engineering = page.getByRole('tablist', { name: 'Engineering' });
    await expect(engineering.getByRole('tab', { name: 'MCP Console' })).toBeVisible();

    await page.getByRole('button', { name: 'Settings' }).click();
    const toggle = page.getByRole('menuitemcheckbox', { name: 'Show engineering tabs' });
    await expect(toggle).toHaveAttribute('aria-checked', 'true');
    await toggle.click();
    await expect(page.getByRole('tablist', { name: 'Engineering' })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'MCP Console' })).toHaveCount(0);

    await page.keyboard.press('Control+k');
    const search = page.getByRole('combobox', { name: 'Search images, runs, objects and tabs' });
    await expect(search).toBeFocused();
    await search.fill('MCP');
    await expect(page.getByRole('option', { name: /Go to MCP Console/ })).toBeVisible();
    await page.keyboard.press('Enter');
    await expect(page.getByRole('dialog', { name: 'Command palette' })).toHaveCount(0);
    await expect(page.getByRole('tab', { name: 'MCP Console' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('heading', { name: 'MCP call log' })).toBeVisible();
    expect(await seriousViolations(page)).toEqual([]);
  });

  test('Run segmentation shows stage progress and Cancel ends a second job', async ({ page }) => {
    await openImage(page);
    const run = page.getByRole('button', { name: /Run segmentation/ });
    const submit = async (): Promise<string> => {
      const response = page.waitForResponse((r) => r.url().endsWith('/api/segment') && r.request().method() === 'POST');
      await run.click();
      const job = (await (await response).json()) as { job_id: string };
      return job.job_id;
    };
    const first = shortJobId(await submit());
    const second = shortJobId(await submit());
    expect(second).not.toBe(first);

    const rows = page.locator('.jobs-panel');
    const firstRow = rows.locator('.job-row', { hasText: first });
    const secondRow = rows.locator('.job-row', { hasText: second });
    await expect(firstRow.getByRole('progressbar')).toHaveAttribute('aria-valuetext', /^(fetch|normalize|segment|postprocess|measure|write) /, {
      timeout: 60_000,
    });
    await page.getByRole('button', { name: `Cancel job ${second}` }).click();
    await expect(secondRow).toContainText('cancelled', { timeout: 60_000 });
    await expect(firstRow).toContainText('succeeded', { timeout: 180_000 });
  });

  test('MCP calls from another client appear in the MCP Console without reload', async ({ page, request }) => {
    await openImage(page);
    await page.getByRole('tab', { name: 'MCP Console' }).click();
    await expect(page.getByRole('heading', { name: 'MCP call log' })).toBeVisible();

    const client = `e2e-live-${test.info().workerIndex}-${test.info().repeatEachIndex}-${Date.now().toString(36)}`;
    const response = await request.post('/mcp', {
      headers: { 'content-type': 'application/json', accept: 'application/json, text/event-stream' },
      data: {
        jsonrpc: '2.0',
        id: 1,
        method: 'initialize',
        params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: client, version: '1.0' } },
      },
    });
    expect(response.ok(), await response.text()).toBeTruthy();
    await expect(page.getByText(new RegExp(client)).first()).toBeVisible({ timeout: 30_000 });
  });
});

function shortJobId(jobId: string): string {
  return jobId.startsWith('job_') ? jobId.slice(4, 12) : jobId.slice(0, 8);
}

async function waitForRussianTiles(page: Page): Promise<void> {
  const viewer = page.getByRole('region', { name: 'Просмотр изображения' });
  await expect(viewer).toBeVisible();
  await expect(viewer.getByText('Загрузка тайлов…')).toHaveCount(0, { timeout: 90_000 });
}

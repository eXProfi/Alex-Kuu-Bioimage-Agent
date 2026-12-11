/**
 * Experiment tab (task_0014, S14, workstation scenario W7) on fixture F5.
 *
 * 1. Painting a layout on the plate map and importing the same layout as CSV
 *    produce the same document (conditions, colours, wells, replicates); Ctrl+Z
 *    restores the replaced revision.
 * 2. W7 on the BBBC013 plate: layout CSV import, plate-folder preview and
 *    confirmation, analysis (baseline engine, so the walk takes minutes), the
 *    statistics table with both test families, an exclusion that needs a
 *    reason and then appears in the tidy table and the Methods text, figure
 *    downloads (SVG, PNG 300 dpi), and a write by another client: the remote
 *    revision banner, a stale edit answered with REVISION_CONFLICT and Reload.
 *    Captured at 1920×1080 in English and Russian (`experiment.png`,
 *    `experiment-full.png`, `experiment-ru.png`, `experiment-conflict.png`).
 *
 * Prerequisites: `bia fixtures fetch f5`, then `bia serve --no-browser`.
 *
 * BIA_E2E_F5_LAYOUT path of `f5/layout.csv` (required; the file chooser reads it).
 * BIA_E2E_F5_FOLDER data-root folder of the plate images, default `f5/plate`.
 * BIA_E2E_ENGINE    engine of the analysis, default `baseline`.
 */

import { expect, type Locator, type Page, test } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

interface Condition {
  id: string;
  name: string;
  compound: string | null;
  concentration: number | null;
  unit: string | null;
  color: string;
}
interface Experiment {
  experiment_id: string;
  revision: number;
  conditions: Condition[];
  wells: { well: string; condition: string; replicate: number }[];
  reference_condition: string | null;
  exclusions: { well: string; reason: string }[];
  analysis: { batch_id: string | null };
}

const LAYOUT = process.env.BIA_E2E_F5_LAYOUT ?? '';
const FOLDER = process.env.BIA_E2E_F5_FOLDER ?? 'f5/plate';
const ENGINE = process.env.BIA_E2E_ENGINE ?? 'baseline';

async function experiment(page: Page, id: string): Promise<Experiment> {
  const response = await page.request.get(`/api/experiments/${id}`);
  expect(response.ok()).toBe(true);
  return (await response.json()) as Experiment;
}

async function newestId(page: Page, name: string): Promise<string> {
  const response = await page.request.get('/api/experiments');
  const list = (await response.json()) as { experiment_id: string; name: string }[];
  const found = list.find((e) => e.name === name);
  expect(found, `experiment ${name} listed`).toBeTruthy();
  return (found as { experiment_id: string }).experiment_id;
}

async function create(page: Page, name: string): Promise<string> {
  const form = page.getByRole('form', { name: 'New experiment' });
  await form.getByRole('textbox').fill(name);
  await form.getByRole('button', { name: 'Create' }).click();
  await expect(page.getByRole('combobox', { name: 'Project' }).locator('option:checked')).toContainText(name);
  await expect(page.getByText('Revision 1', { exact: true })).toBeVisible();
  return newestId(page, name);
}

function revisionChip(page: Page, revision: number): Locator {
  return page.getByText(`Revision ${revision}`, { exact: true });
}

function well(page: Page, id: string): Locator {
  return page.getByRole('grid', { name: /^Plate map/ }).getByRole('button', { name: new RegExp(`^${id},`) });
}

async function drag(page: Page, from: string, to: string): Promise<void> {
  await well(page, from).hover();
  await page.mouse.down();
  await well(page, to).hover();
  await page.mouse.up();
}

function layoutOf(doc: Experiment) {
  return { conditions: doc.conditions, wells: doc.wells, reference: doc.reference_condition };
}

/**
 * Screenshot at 1920×1080; `tall` widens the viewport to the page's full height first, because the
 * Studio scrolls inside its own shell and a stitched full-page capture would repeat the fixed header.
 */
async function capture(page: Page, testInfo: { project: { outputDir: string }; attach: (n: string, o: { body: Buffer; contentType: string }) => Promise<void> }, name: string, tall = false) {
  await page.mouse.move(0, 0);
  const viewport = page.viewportSize();
  if (tall && viewport) {
    const height = await page.evaluate(() => Math.max(...[document.documentElement, ...document.querySelectorAll('*')].map((el) => el.scrollHeight)));
    await page.setViewportSize({ width: viewport.width, height: Math.min(Math.max(height, viewport.height), 4000) });
    await page.waitForTimeout(300);
  }
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`) });
  if (tall && viewport) await page.setViewportSize(viewport);
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

test('Experiment: painting equals the layout CSV import and Ctrl+Z undoes', async ({ page }) => {
  await startClean(page);
  await page.goto('/?tab=experiment');
  await expect(page.getByRole('tab', { name: 'Experiment' })).toHaveAttribute('aria-selected', 'true');
  const stamp = Date.now().toString(36);

  // Painted: two conditions added in the Conditions table, then dragged onto the plate.
  const painted = await create(page, `e2e painted ${stamp}`);
  const add = page.getByRole('form', { name: 'Add a condition' });
  await add.getByLabel('Condition', { exact: true }).fill('Vehicle');
  await add.getByRole('button', { name: 'Add' }).click();
  await expect(revisionChip(page, 2)).toBeVisible();
  await add.getByLabel('Condition', { exact: true }).fill('Drug 5 µM');
  await add.getByLabel('Compound', { exact: true }).fill('Drug');
  await add.getByLabel('Concentration', { exact: true }).fill('5');
  await add.getByRole('button', { name: 'Add' }).click();
  await expect(revisionChip(page, 3)).toBeVisible();

  const legend = page.getByRole('list', { name: 'Conditions' });
  await legend.getByRole('button', { name: /^Vehicle/ }).click();
  await drag(page, 'A01', 'B03');
  await expect(revisionChip(page, 4)).toBeVisible();
  await legend.getByRole('button', { name: /^Drug 5 µM/ }).click();
  await drag(page, 'C01', 'C03');
  await expect(revisionChip(page, 5)).toBeVisible();
  await expect(well(page, 'C02')).toHaveAccessibleName(/^C02, Drug 5 µM, replicate 1/);

  // A mistaken stroke, then Ctrl+Z: a new revision with the content of revision 5.
  await drag(page, 'D01', 'D06');
  await expect(revisionChip(page, 6)).toBeVisible();
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await page.keyboard.press('Control+z');
  await expect(revisionChip(page, 7)).toBeVisible();
  await expect(well(page, 'D03')).toHaveAccessibleName(/^D03, empty/);
  const afterUndo = await experiment(page, painted);
  const before = await page.request.get(`/api/experiments/${painted}?revision=5`);
  expect(layoutOf(afterUndo)).toEqual(layoutOf((await before.json()) as Experiment));

  // Imported: the same layout as CSV through the file chooser.
  const imported = await create(page, `e2e imported ${stamp}`);
  const csv = [
    'well,condition,compound,concentration,unit,replicate',
    ...['A01', 'A02', 'A03', 'B01', 'B02', 'B03'].map((w) => `${w},Vehicle,,,,1`),
    ...['C01', 'C02', 'C03'].map((w) => `${w},Drug 5 µM,Drug,5,µM,1`),
  ].join('\n');
  await page.getByLabel('Import layout CSV', { exact: true }).setInputFiles({ name: 'layout.csv', mimeType: 'text/csv', buffer: Buffer.from(`\uFEFF${csv}\n`, 'utf-8') });
  await expect(revisionChip(page, 2)).toBeVisible();
  expect(layoutOf(await experiment(page, imported))).toEqual(layoutOf(afterUndo));
});

test('Experiment W7 on F5: import, analysis, statistics, exclusion with reason, exports and a stale revision', async ({ page }, testInfo) => {
  test.setTimeout(30 * 60_000);
  expect(LAYOUT, 'BIA_E2E_F5_LAYOUT names f5/layout.csv').not.toBe('');
  const fixture = await (await page.request.get('/api/fixtures/f5')).json();
  expect(fixture.ready, 'bia fixtures fetch f5 ran on this server').toBe(true);

  await startClean(page);
  await page.goto('/?tab=experiment');
  const name = `BBBC013 W7 ${Date.now().toString(36)}`;
  const id = await create(page, name);

  await page.getByLabel('Import layout CSV', { exact: true }).setInputFiles(LAYOUT);
  await expect(revisionChip(page, 2)).toBeVisible();
  const legend = page.getByRole('list', { name: 'Conditions' });
  await expect(legend.getByRole('button', { name: /^No drug · reference/ })).toBeVisible();
  const doc = await experiment(page, id);
  expect(doc.conditions.length).toBeGreaterThanOrEqual(10);
  expect(doc.wells).toHaveLength(96);

  // Plate folder: preview, then confirm the mapping.
  const importForm = page.getByRole('form', { name: 'Import a plate folder' });
  await importForm.getByLabel('Folder', { exact: true }).fill(FOLDER);
  await importForm.getByRole('button', { name: 'Preview wells' }).click();
  await expect(page.getByText('96 files detected, 96 mapped to wells')).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: 'Confirm 96 images' }).click();
  await expect(revisionChip(page, 3)).toBeVisible();
  await expect(page.getByText('96 images', { exact: true })).toBeVisible();

  // Analysis: nuclear = DNA (channel 1), marker = FKHR-EGFP (channel 0).
  await page.getByLabel('Nuclear channel').selectOption('1');
  await page.getByLabel('Marker channel').selectOption('0');
  await page.getByLabel('Engine', { exact: true }).selectOption(ENGINE);
  await page.getByRole('button', { name: 'Analyse plate' }).click();
  await expect(page.getByRole('progressbar', { name: 'Analysis progress' })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/ — 96 of 96 images analysed, 0 failed$/)).toBeVisible({ timeout: 25 * 60_000 });

  // Statistics per well, default Kruskal–Wallis + Dunn (Holm).
  const statsPanel = page.getByRole('group', { name: 'Statistics' });
  await expect(statsPanel.getByRole('table')).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText('Unit of analysis: the well (not the cell), to avoid pseudoreplication.')).toBeVisible();
  await expect(page.getByText(/^Kruskal–Wallis H = /)).toBeVisible();
  await expect(page.getByRole('img', { name: /per well$/ })).toBeVisible();
  const kd = await (await page.request.get(`/api/experiments/${id}/stats?test_family=kruskal_dunn`)).json();
  const rows = statsPanel.getByRole('table').locator('tbody tr');
  await expect(rows).toHaveCount(kd.comparisons.length);

  await page.getByLabel('Test', { exact: true }).selectOption('welch_games_howell');
  await expect(page.getByText(/^Welch F = /)).toBeVisible({ timeout: 120_000 });
  await page.getByLabel('Test', { exact: true }).selectOption('kruskal_dunn');
  await expect(page.getByText(/^Kruskal–Wallis H = /)).toBeVisible({ timeout: 120_000 });

  // Exclusion: the button stays disabled until a reason is given.
  await page.getByRole('group', { name: 'Plate tool' }).getByRole('button', { name: 'Exclude wells' }).click();
  await well(page, 'H12').click();
  await expect(well(page, 'H12')).toHaveAttribute('aria-pressed', 'true');
  const excludeForm = page.getByRole('form', { name: 'Exclude the selected wells' });
  const excludeButton = excludeForm.getByRole('button', { name: 'Exclude wells (1)' });
  await expect(excludeButton).toHaveAttribute('aria-disabled', 'true');
  const reason = 'out of focus, debris over the well';
  await excludeForm.getByLabel('Reason', { exact: true }).fill(reason);
  await excludeButton.click();
  await expect(page.getByRole('status').filter({ hasText: 'Excluded wells (1)' })).toContainText(`H12 (${reason})`);
  await expect(well(page, 'H12')).toHaveAccessibleName(new RegExp(`excluded: ${reason}`));

  const excluded = await (await page.request.get(`/api/experiments/${id}/stats`)).json();
  expect(excluded.exclusions).toEqual([expect.objectContaining({ well: 'H12', reason })]);
  expect(excluded.methods_text).toContain(reason);
  await expect(page.getByRole('region', { name: 'Methods & stats text' })).toContainText(reason, { timeout: 120_000 });
  const tidy = await page.request.get(`/api/experiments/${id}/files/${excluded.files.key}/tidy.csv`);
  expect(tidy.headers()['content-type']).toContain('text/csv');
  const tidyText = await tidy.text();
  expect(tidyText.split(/\r?\n/)[0]).toMatch(/^experiment_id,revision,well,row,column,condition,compound,concentration,unit,replicate,excluded,exclusion_reason,metric,value,n_objects$/);
  expect(tidyText).toContain(reason);

  // Figure downloads: SVG text and PNG at 300 dpi (pHYs 11811 px/m).
  const svgLink = page.getByRole('link', { name: 'Download Conditions as SVG' });
  await expect(svgLink).toBeVisible();
  const [svgDownload] = await Promise.all([page.waitForEvent('download'), svgLink.click()]);
  const svg = readFileSync(await svgDownload.path()).toString('utf-8');
  expect(svg).toContain('<svg');
  // Chrome asks before a page starts a second automatic download, so the PNG link is fetched by its href.
  const pngHref = await page.getByRole('link', { name: 'Download Conditions as PNG 300 dpi' }).getAttribute('href');
  expect(pngHref).toMatch(/\/conditions\.png\?download=true$/);
  const pngResponse = await page.request.get(pngHref as string);
  expect(pngResponse.headers()['content-type']).toBe('image/png');
  expect(pngResponse.headers()['content-disposition']).toContain('attachment');
  const png = await pngResponse.body();
  const phys = png.indexOf('pHYs');
  expect(phys).toBeGreaterThan(0);
  expect(png.readUInt32BE(phys + 4)).toBe(11811);

  await expect(page.getByRole('img', { name: /^Segmentation of / }).first()).toBeVisible();
  await capture(page, testInfo, 'experiment');
  await capture(page, testInfo, 'experiment-full', true);
  expect(await seriousViolations(page)).toEqual([]);

  // Another client (CLI, MCP or a second tab) writes a revision.
  const shown = (await experiment(page, id)).revision;
  const other = await page.request.post(`/api/experiments/${id}/edit`, {
    data: { expected_revision: shown, ops: [{ op: 'rename', name: `${name} (renamed elsewhere)` }] },
  });
  expect(other.status()).toBe(200);
  const banner = page.getByRole('alert').filter({ hasText: `Revision ${shown + 1} was saved elsewhere.` });
  await expect(banner).toBeVisible();
  await expect(revisionChip(page, shown)).toBeVisible();

  // An edit on the shown (stale) revision is refused; nothing is written.
  await page.getByRole('group', { name: 'Plate tool' }).getByRole('button', { name: 'Paint condition' }).click();
  await legend.getByRole('button', { name: /^No drug/ }).click();
  await well(page, 'H12').click();
  const conflict = page.getByRole('alert').filter({ hasText: 'This experiment was changed elsewhere; your edit was not saved.' });
  await expect(conflict).toBeVisible();
  expect((await experiment(page, id)).revision).toBe(shown + 1);
  const stale = await page.request.post(`/api/experiments/${id}/edit`, { data: { expected_revision: shown, ops: [{ op: 'include', wells: ['H12'] }] } });
  expect(stale.status()).toBe(409);
  expect((await stale.json()).code).toBe('REVISION_CONFLICT');
  await capture(page, testInfo, 'experiment-conflict');

  await conflict.getByRole('button', { name: 'Reload' }).click();
  await expect(conflict).toHaveCount(0);
  await expect(revisionChip(page, shown + 1)).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Project' }).locator('option:checked')).toContainText('(renamed elsewhere)');

  // Russian.
  await page.evaluate(() => {
    const raw = localStorage.getItem('bia.studio.v1');
    const value = raw ? JSON.parse(raw) : { state: {}, version: 1 };
    value.state.locale = 'ru';
    localStorage.setItem('bia.studio.v1', JSON.stringify(value));
  });
  await page.reload();
  await expect(page.getByRole('region', { name: 'Раскладка планшета' })).toBeVisible();
  await expect(page.getByRole('group', { name: 'Статистика' }).getByRole('table')).toBeVisible({ timeout: 120_000 });
  await expect(page.getByText('Не проанализировано')).toHaveCount(0, { timeout: 60_000 });
  await expect(page.getByLabel('Движок', { exact: true })).toHaveValue(ENGINE);
  await capture(page, testInfo, 'experiment-ru');
  expect(await seriousViolations(page)).toEqual([]);
});

/**
 * Measurements tab acceptance (task_0012) against a live Studio holding a
 * large run (the 50 000-object scale proof uses fixture F2-XL, see
 * docs/evidence/measurements_task_0012.md):
 *
 * - the filter `area_um2 > 30 AND solidity > 0.9` built with the builder rows
 *   gives the same count as the REST table the MCP tool shares;
 * - text mode marks an invalid clause inline and refuses to apply it;
 * - brushing the histogram writes a range into the filter and updates the table;
 * - a selected row is the selected object of the Images viewer and inspector;
 * - the exported CSV has exactly the matching rows; saved filters, the column
 *   chooser, keyboard row navigation and axe-core are checked;
 * - table scroll and summary latency are measured on the large run.
 *
 * BIA_E2E_MEASURE_RUN  run ID to open (default: the succeeded run with the most objects).
 * Results (counts, latencies, the exported CSV) go to the Playwright output
 * directory as `measurements_result.json` and `measurements_export.csv`;
 * screenshots go to docs/evidence/.
 */

import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { seriousViolations, startClean } from './studio';

const EVIDENCE_DIR = fileURLToPath(new URL('../../docs/evidence/', import.meta.url));
const ACCEPTANCE = 'area_um2 > 30 and solidity > 0.9';

interface RunItem {
  run_id: string;
  ref: string;
  status: string;
  object_count?: number | null;
}

async function chooseRun(page: Page): Promise<RunItem> {
  const response = await page.request.get('/api/runs?limit=200');
  expect(response.ok()).toBe(true);
  const items = ((await response.json()) as { items: RunItem[] }).items.filter((r) => r.status === 'succeeded');
  const wanted = process.env.BIA_E2E_MEASURE_RUN;
  const run = wanted ? items.find((r) => r.run_id === wanted) : [...items].sort((a, b) => (b.object_count ?? 0) - (a.object_count ?? 0))[0];
  expect(run, 'a succeeded run exists (segment F2-XL first)').toBeTruthy();
  return run as RunItem;
}

async function matchedViaApi(page: Page, runId: string, filter: string): Promise<number> {
  const response = await page.request.get(`/api/runs/${runId}/measurements`, { params: { filter, limit: 1, columns: 'label' } });
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { matched: number }).matched;
}

function objectsLine(page: Page) {
  return page.getByRole('region', { name: 'Objects' }).locator('.panel-actions .muted.small');
}

async function shownCount(page: Page): Promise<number> {
  const text = (await objectsLine(page).textContent()) ?? '';
  return Number(text.split(' of ')[0]?.replace(/[^\d]/g, ''));
}

test('Measurements tab: builder parity, brushing, linked selection, export, saved filters', async ({ page }, testInfo) => {
  const run = await chooseRun(page);
  await startClean(page);
  const summaryTimings: number[] = [];
  page.on('requestfinished', (request) => {
    if (request.url().includes('/measurements/summary')) {
      const timing = request.timing();
      summaryTimings.push(timing.responseEnd);
    }
  });
  await page.goto(`/?ref=${encodeURIComponent(run.ref)}&run=${run.run_id}&tab=measurements`);
  await expect(page.getByRole('tab', { name: 'Measurements' })).toHaveAttribute('aria-selected', 'true');
  const total = run.object_count ?? 0;
  await expect(objectsLine(page)).toContainText(`of ${total.toLocaleString('en-US')} objects`, { timeout: 60_000 });
  const table = page.getByRole('table', { name: 'Measurements of all matching objects' });
  await expect(table.getByRole('row').nth(1)).not.toHaveAttribute('aria-busy', 'true');

  // Scale: jump to the middle and to the end of the table; only the visible blocks load.
  const scroller = table.locator('.ftable-scroll');
  const scrollTimes: number[] = [];
  for (const fraction of [0.5, 1]) {
    const started = Date.now();
    await scroller.evaluate((el, f) => {
      el.scrollTop = (el.scrollHeight - el.clientHeight) * f;
    }, fraction);
    await expect(table.locator('[role="row"][data-index]:not([aria-busy])').first()).toBeVisible();
    await expect(table.locator('[role="row"][aria-busy="true"]')).toHaveCount(0, { timeout: 30_000 });
    scrollTimes.push(Date.now() - started);
  }
  await expect(table.locator(`[aria-rowindex="${total + 1}"]`)).toBeVisible();
  await scroller.evaluate((el) => {
    el.scrollTop = 0;
  });

  // Builder: area_um2 > 30 AND solidity > 0.9.
  const filterPanel = page.getByRole('region', { name: 'Filter' });
  await filterPanel.getByRole('button', { name: 'Add condition' }).click();
  await filterPanel.getByLabel('Column of condition 1').selectOption('area_um2');
  await filterPanel.getByLabel('Operator of condition 1').selectOption('>');
  await filterPanel.getByLabel('Value of condition 1').fill('30');
  await filterPanel.getByRole('button', { name: 'Add condition' }).click();
  await filterPanel.getByLabel('Column of condition 2').selectOption('solidity');
  await filterPanel.getByLabel('Operator of condition 2').selectOption('>');
  await filterPanel.getByLabel('Value of condition 2').fill('0.9');
  await expect(filterPanel.locator('.fbuilder-preview code')).toHaveText(ACCEPTANCE);
  await expect(filterPanel.getByText(/objects match/)).toBeVisible();
  await filterPanel.getByRole('button', { name: 'Apply', exact: true }).click();
  const expected = await matchedViaApi(page, run.run_id, 'area_um2 > 30 AND solidity > 0.9');
  await expect(objectsLine(page)).toHaveText(`${expected.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} objects`);
  const uiCount = await shownCount(page);
  expect(uiCount).toBe(expected);

  // Text mode: the bad clause is marked inline and Apply is refused.
  await filterPanel.getByRole('button', { name: 'Text', exact: true }).click();
  const textInput = filterPanel.getByLabel('Filter text (bia.filter/1)');
  await expect(textInput).toHaveValue(ACCEPTANCE);
  await textInput.fill('area_um2 > 30 and solidity >> 0.9');
  await expect(filterPanel.locator('.fbuilder-mark mark')).toHaveText('solidity >> 0.9');
  await expect(filterPanel.getByRole('alert')).toContainText('Cannot read “solidity >> 0.9”');
  await expect(filterPanel.getByRole('button', { name: 'Apply', exact: true })).toHaveAttribute('aria-disabled', 'true');
  // The Builder toggle refuses unreadable text, also from the keyboard, and keeps the draft.
  await filterPanel.getByRole('button', { name: 'Builder', exact: true }).press('Enter');
  await expect(textInput).toHaveValue('area_um2 > 30 and solidity >> 0.9');
  await textInput.fill(ACCEPTANCE);
  await expect(filterPanel.locator('.fbuilder-mark')).toHaveCount(0);
  await filterPanel.getByRole('button', { name: 'Builder', exact: true }).click();
  await expect(filterPanel.getByLabel('Value of condition 2')).toHaveValue('0.9');

  // Saved filter: save with Enter in the name field (it does not apply the filter draft), clear, re-apply.
  await filterPanel.getByLabel('Name for the applied filter').fill('Large solid');
  await filterPanel.getByLabel('Name for the applied filter').press('Enter');
  await expect(filterPanel.getByLabel('Saved filters')).toHaveValue('Large solid');
  await filterPanel.getByRole('button', { name: 'Clear', exact: true }).click();
  await expect(objectsLine(page)).toHaveText(`${total.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} objects`);
  await filterPanel.getByLabel('Saved filters').selectOption('Large solid');
  await expect(objectsLine(page)).toHaveText(`${expected.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} objects`);

  // Export: the downloaded CSV holds exactly the matching rows.
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('link', { name: /^Export CSV: .* matching objects$/ }).click();
  const download = await downloadPromise;
  const exportPath = join(testInfo.project.outputDir, 'measurements_export.csv');
  await download.saveAs(exportPath);
  const lines = readFileSync(exportPath, 'utf8').trimEnd().split('\n');
  expect(lines.length - 1).toBe(expected);
  expect(lines[0]).toBe('label,area_um2,perimeter_um,eccentricity,solidity,circularity,mean_intensity,touches_border');

  // Brushing the histogram adds a range on area_um2 and updates the table.
  const histogram = page.getByRole('img', { name: /^Histogram of area_um2/ });
  const box = await histogram.boundingBox();
  if (!box) throw new Error('histogram not laid out');
  const y = box.y + box.height * 0.5;
  await page.mouse.move(box.x + box.width * 0.55, y);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.65, y, { steps: 8 });
  await page.mouse.move(box.x + box.width * 0.75, y, { steps: 8 });
  await page.mouse.up();
  const preview = filterPanel.locator('.fbuilder-preview code');
  await expect(preview).toContainText('area_um2 >= ');
  await expect(preview).toContainText('area_um2 <= ');
  const brushed = (await preview.textContent()) ?? '';
  expect(brushed.startsWith('solidity > 0.9 and area_um2 >= ')).toBe(true);
  const brushedCount = await matchedViaApi(page, run.run_id, brushed);
  expect(brushedCount).toBeLessThan(expected);
  await expect(objectsLine(page)).toHaveText(`${brushedCount.toLocaleString('en-US')} of ${total.toLocaleString('en-US')} objects`);
  const firstRow = table.locator('[role="row"][data-index="0"]');
  await expect(firstRow).not.toHaveAttribute('aria-busy', 'true');
  const firstArea = Number(((await firstRow.locator('[role="cell"]').nth(2).textContent()) ?? '').replace(/,/g, ''));
  const bounds = brushed.match(/area_um2 >= ([\d.]+) and area_um2 <= ([\d.]+)/);
  expect(bounds).not.toBeNull();
  expect(firstArea).toBeGreaterThanOrEqual(Number(bounds?.[1]) - 0.01);
  expect(firstArea).toBeLessThanOrEqual(Number(bounds?.[2]) + 0.01);

  // Column chooser adds a column to the table.
  await page.getByRole('button', { name: /^Columns \(\d+\)$/ }).click();
  await page.getByRole('menuitemcheckbox', { name: 'Major axis (µm)' }).click();
  await page.keyboard.press('Escape');
  await expect(table.getByRole('columnheader', { name: 'Major axis (µm)' })).toBeVisible();

  // Keyboard: rows are reachable, arrows move, Enter selects.
  await firstRow.focus();
  await page.keyboard.press('ArrowDown');
  const second = table.locator('[role="row"][data-index="1"]');
  await expect(second).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(second).toHaveAttribute('aria-selected', 'true');
  const label = Number(((await second.locator('[role="cell"]').nth(1).textContent()) ?? '').replace('#', ''));
  expect(label).toBeGreaterThan(0);

  // The scatter highlights the selected object; axe finds nothing serious.
  await expect(page.getByRole('img', { name: /^Scatter plot of area_um2 against mean_intensity/ })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.mouse.move(0, 0);
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: `${EVIDENCE_DIR}measurements_task_0012.png`, fullPage: true });

  // Selection is shared with the Images viewer and inspector; Show in viewer zooms there.
  await page.getByRole('button', { name: 'Show in viewer' }).click();
  await expect(page.getByRole('tab', { name: 'Images' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('heading', { name: `Selected object #${label}` })).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole('region', { name: 'Image viewer' })).toBeVisible();
  // The viewer zooms onto the object (the whole 4096 px image fits at about 16 %).
  await expect
    .poll(async () => Number(((await page.getByLabel(/^Zoom \S+ %$/).getAttribute('aria-label')) ?? '').replace(/[^\d.]/g, '')), { timeout: 15_000 })
    .toBeGreaterThan(100);
  await page.mouse.move(0, 0);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: `${EVIDENCE_DIR}measurements_task_0012_viewer.png` });

  const result = {
    run_id: run.run_id,
    total,
    filter: ACCEPTANCE,
    ui_count: uiCount,
    api_count: expected,
    export_rows: lines.length - 1,
    export_path: exportPath,
    brushed_filter: brushed,
    brushed_count: brushedCount,
    selected_label: label,
    scroll_ms: scrollTimes,
    summary_response_ms: summaryTimings,
  };
  writeFileSync(join(testInfo.project.outputDir, 'measurements_result.json'), JSON.stringify(result, null, 2));
  await testInfo.attach('measurements_result', { body: JSON.stringify(result, null, 2), contentType: 'application/json' });
});

test('Measurements tab in Russian', async ({ page }) => {
  const run = await chooseRun(page);
  // The init script runs in the page, so the filter is passed as an argument, not captured.
  await page.addInitScript((filter) => {
    if (sessionStorage.getItem('bia.e2e.initialised')) return;
    sessionStorage.setItem('bia.e2e.initialised', '1');
    localStorage.setItem('bia.studio.v1', JSON.stringify({ state: { locale: 'ru', showEngineering: true, table: { sort: null, descending: false, filter } }, version: 1 }));
  }, ACCEPTANCE);
  await page.goto(`/?ref=${encodeURIComponent(run.ref)}&run=${run.run_id}&tab=measurements`);
  await expect(page.getByRole('tab', { name: 'Измерения' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('region', { name: 'Объекты' })).toBeVisible();
  await expect(page.getByRole('table', { name: 'Измерения всех подходящих объектов' }).locator('[role="row"][data-index="0"]')).not.toHaveAttribute('aria-busy', 'true', {
    timeout: 60_000,
  });
  expect(await seriousViolations(page)).toEqual([]);
  await page.mouse.move(0, 0);
  await page.waitForTimeout(500);
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  await page.screenshot({ path: `${EVIDENCE_DIR}measurements_task_0012_ru.png`, fullPage: true });
});

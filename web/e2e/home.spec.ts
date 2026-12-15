/**
 * Home quick analysis (task_0013, workflow W6). Serve Studio with the cached F5
 * data root (`bia fixtures fetch f5`).
 *
 * BIA_E2E_F5_FOLDER    the plate folder relative to the data root, default f5/plate.
 * BIA_E2E_F5_PLATE_DIR the same plate folder as a local path: the browser picks or
 *                      drops it, and the server must find it by name and listing.
 * BIA_E2E_F5_LAYOUT    f5/layout.csv as a local path.
 * BIA_E2E_W6_NAME      name of the project the W6 test creates, default "F5 W6 Home".
 *
 * "Home W6 on F5" segments all 96 fields of a new project with Cellpose (about an
 * hour on a CPU). "Home W6 results" re-checks the newest analysed project of that
 * name without running anything, so it can be repeated on its own (--grep).
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { seriousViolations, startClean } from './studio';

const FOLDER = process.env.BIA_E2E_F5_FOLDER ?? 'f5/plate';
const PLATE_DIR = process.env.BIA_E2E_F5_PLATE_DIR ?? '';
const LAYOUT = process.env.BIA_E2E_F5_LAYOUT ?? '';
const W6_NAME = process.env.BIA_E2E_W6_NAME ?? 'F5 W6 Home';
const STORAGE_KEY = 'bia.studio.v1';

interface Group { condition: string; name: string; n_wells: number; median: number | null }
interface Comparison { condition: string; name: string; median_difference: number }
interface Stats {
  metric: string;
  reference: string;
  revision: number;
  batch_id: string;
  groups: Group[];
  comparisons: Comparison[];
  methods_text: string;
}
interface Wells { positive_threshold: number | null; rows: { well: string; count: number | null; excluded: boolean }[] }
interface Summary { experiment_id: string; name: string; updated_at: string; batch_id: string | null }
interface Experiment {
  experiment_id: string;
  name: string;
  revision: number;
  reference_condition: string | null;
  conditions: { id: string; name: string }[];
  analysis: { nuclear_channel: number; marker_channel: number | null; batch_id: string | null; preset: { id: string } | null };
}

/** Collects console errors and uncaught page errors for the whole test. */
function consoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });
  page.on('pageerror', (error) => errors.push(error.message));
  return errors;
}

/** Imports the F5 layout through the localized button that opens the file chooser. */
async function importLayout(page: Page, button: Locator): Promise<void> {
  const chooser = page.waitForEvent('filechooser');
  await button.click();
  await (await chooser).setFiles(LAYOUT);
}

async function getJson<T>(page: Page, path: string): Promise<T> {
  const response = await page.request.get(path);
  expect(response.ok(), path).toBe(true);
  return (await response.json()) as T;
}

async function setLocale(page: Page, locale: 'en' | 'ru'): Promise<void> {
  await page.evaluate(([key, value]) => {
    const stored = JSON.parse(localStorage.getItem(key as string) ?? '{"state":{},"version":1}');
    stored.state.locale = value;
    localStorage.setItem(key as string, JSON.stringify(stored));
  }, [STORAGE_KEY, locale]);
  await page.reload();
}

/** The relative names and sizes of every regular file below `root`, as a browser lists a dropped folder. */
function listing(root: string, prefix = ''): { path: string; size: number }[] {
  return readdirSync(join(root, prefix), { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name))
    .flatMap((entry) => {
      const path = prefix ? `${prefix}/${entry.name}` : entry.name;
      if (entry.isDirectory()) return listing(root, path);
      return entry.isFile() ? [{ path, size: statSync(join(root, path)).size }] : [];
    });
}

/**
 * Dispatches an operating-system drop of one folder on the drop zone. Playwright cannot drag
 * from the desktop, so the drop event carries File and Directory Entries API doubles with the
 * given listing; the page walks them exactly as it walks a real FileSystemDirectoryEntry.
 */
async function dropFolder(page: Page, name: string, files: { path: string; size: number }[] | null): Promise<void> {
  await page.locator('.home-drop').evaluate((zone, [folder, list]) => {
    type Node = { isFile: boolean; isDirectory: boolean; name: string; [key: string]: unknown };
    const file = (path: string, size: number): Node => ({
      isFile: true, isDirectory: false, name: path.split('/').at(-1) ?? path,
      file: (done: (value: { size: number }) => void) => done({ size }),
    });
    const directory = (label: string, children: Node[]): Node => ({
      isFile: false, isDirectory: true, name: label,
      createReader: () => {
        let given = false;
        return { readEntries: (done: (entries: Node[]) => void) => { done(given ? [] : children); given = true; } };
      },
    });
    const build = (label: string, entries: { path: string; size: number }[]): Node => {
      const direct = entries.filter((entry) => !entry.path.includes('/')).map((entry) => file(entry.path, entry.size));
      const nested = new Map<string, { path: string; size: number }[]>();
      for (const entry of entries.filter((item) => item.path.includes('/'))) {
        const [head, ...rest] = entry.path.split('/');
        nested.set(head!, [...(nested.get(head!) ?? []), { path: rest.join('/'), size: entry.size }]);
      }
      return directory(label, [...direct, ...[...nested].map(([child, items]) => build(child, items))]);
    };
    const root = list ? build(folder as string, list as { path: string; size: number }[]) : file(folder as string, 10);
    const event = new DragEvent('drop', { bubbles: true, cancelable: true });
    Object.defineProperty(event, 'dataTransfer', {
      value: {
        types: ['Files'],
        items: [{ kind: 'file', webkitGetAsEntry: () => root }],
        getData: () => '',
      },
    });
    zone.dispatchEvent(event);
  }, [name, files] as const);
}

test('Home previews the F5 plate and rejects folders outside the data root', async ({ page }, testInfo) => {
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto('/?tab=home');
  await expect(page.getByRole('tab', { name: 'Home' })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('heading', { name: 'Quick analysis' })).toBeVisible();
  await expect(page.getByRole('navigation', { name: 'Steps' }).getByRole('listitem')).toHaveCount(4);

  const folder = page.getByRole('textbox', { name: 'Folder in the data root' });
  await folder.fill('../outside');
  const denied = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.getByRole('button', { name: 'Scan folder' }).click();
  expect((await denied).status()).toBe(403);
  await expect(page.getByRole('region', { name: 'Auto-detection' }).getByRole('alert')).toBeVisible();
  errors.length = 0; // the browser logs the intended 403 as a failed resource

  await folder.fill(FOLDER);
  const detected = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await page.getByRole('button', { name: 'Scan folder' }).click();
  expect((await detected).ok()).toBe(true);
  const preview = page.getByRole('region', { name: 'Auto-detection' });
  await expect(page.getByRole('region', { name: 'Add data' })).toContainText('96 detected');
  await expect(preview).toContainText('96-well plate');
  await expect(preview.getByRole('term').filter({ hasText: 'DNA (DRAQ)' })).toBeVisible();
  await expect(preview.getByRole('definition').filter({ hasText: '→ nuclei' })).toBeVisible();
  await preview.getByText('Detected images (96)').click();
  const table = preview.getByRole('group', { name: 'Detected images' }).getByRole('table');
  await expect(table.locator('tbody tr')).toHaveCount(96);
  const first = table.locator('tbody tr').first();
  await expect(first).toContainText('FKHR-EGFP');
  await expect(first).toContainText('marker');
  await expect(first).toContainText('DNA (DRAQ)');
  await expect(first).toContainText('nuclei');
  await expect(page.getByRole('radio', { name: /Marker-positive nuclei/ })).toBeChecked();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-en.png') });

  await setLocale(page, 'ru');
  await page.getByRole('textbox', { name: 'Папка в каталоге данных' }).fill(FOLDER);
  await page.getByRole('button', { name: 'Просканировать папку' }).click();
  await expect(page.getByRole('region', { name: 'Добавить данные' })).toContainText('Обнаружено 96');
  await expect(page.getByRole('region', { name: 'Автоопределение' })).toContainText('Обнаруженные снимки (96)');
  await expect(page.getByText('У некоторых снимков в метаданных нет размера пикселя.', { exact: false })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-ru.png') });
  expect(errors).toEqual([]);
});

test('Home finds a picked or dropped folder in the data root by its name and file listing', async ({ page }) => {
  expect(PLATE_DIR, 'BIA_E2E_F5_PLATE_DIR names the local F5 plate folder').not.toBe('');
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto('/?tab=home');
  const data = page.getByRole('region', { name: 'Add data' });
  const folder = page.getByRole('textbox', { name: 'Folder in the data root' });

  // Keyboard-accessible "Choose folder…": the button opens a directory picker.
  const chooseButton = page.getByRole('button', { name: 'Choose folder…' });
  await chooseButton.focus();
  const chooser = page.waitForEvent('filechooser');
  await page.keyboard.press('Enter');
  const located = page.waitForResponse((response) => response.url().endsWith('/api/quick/locate'));
  await (await chooser).setFiles(PLATE_DIR);
  const found = await (await located).json();
  expect(found).toMatchObject({ status: 'found', folder: FOLDER });
  await expect(folder).toHaveValue(FOLDER);
  await expect(data).toContainText('96 detected');

  // A drop of loose files is explained without a request.
  await dropFolder(page, 'A01.tif', null);
  await expect(data.getByRole('alert')).toHaveText('Drop a folder, not individual files.');

  // Same name, one size differs: nothing matches, the server folder browser opens.
  const files = listing(PLATE_DIR);
  const name = PLATE_DIR.replace(/[\\/]+$/, '').split(/[\\/]/).at(-1)!;
  const changed = files.map((file, index) => (index === 0 ? { ...file, size: file.size + 1 } : file));
  const missing = page.waitForResponse((response) => response.url().endsWith('/api/quick/locate'));
  await dropFolder(page, name, changed);
  expect(await (await missing).json()).toMatchObject({ status: 'not_found', folder: null });
  await expect(data.getByRole('alert')).toContainText(`No folder named ${name} with the same ${files.length} files is in the Studio data root.`);
  await expect(page.getByRole('group', { name: 'Browse folders' })).toBeVisible();

  // The real listing: found, scanned with the confined scanner.
  await folder.fill('');
  const drop = page.waitForResponse((response) => response.url().endsWith('/api/quick/locate'));
  const scanned = page.waitForResponse((response) => response.url().endsWith('/api/quick/detect'));
  await dropFolder(page, name, files);
  expect(await (await drop).json()).toMatchObject({ status: 'found', folder: FOLDER });
  expect((await scanned).ok()).toBe(true);
  await expect(folder).toHaveValue(FOLDER);
  await expect(data).toContainText('96 detected');
  await expect(data.getByRole('alert')).toHaveCount(0);
  expect(await seriousViolations(page)).toEqual([]);

  await setLocale(page, 'ru');
  await dropFolder(page, name, changed);
  await expect(page.getByRole('region', { name: 'Добавить данные' }).getByRole('alert'))
    .toContainText(`В каталоге данных Studio нет папки ${name} с теми же файлами`);
  expect(errors).toEqual([]);
});

test('Home W6 on F5: scan, confirm with a channel override, layout, whole-plate analysis', async ({ page }, testInfo) => {
  test.setTimeout(150 * 60_000);
  expect(LAYOUT, 'BIA_E2E_F5_LAYOUT names f5/layout.csv').not.toBe('');
  expect((await getJson<{ ready: boolean }>(page, '/api/fixtures/f5')).ready, 'bia fixtures fetch f5 ran on this server').toBe(true);
  const errors = consoleErrors(page);
  await startClean(page);
  await page.goto('/?tab=home');
  const steps = page.getByRole('navigation', { name: 'Steps' });
  await expect(steps.locator('[aria-current="step"]')).toContainText('Add data');

  await page.getByRole('textbox', { name: 'Folder in the data root' }).fill(FOLDER);
  await page.getByRole('button', { name: 'Scan folder' }).click();
  const detect = page.getByRole('region', { name: 'Auto-detection' });
  await expect(page.getByRole('region', { name: 'Add data' })).toContainText('96 detected');
  await expect(steps.locator('[aria-current="step"]')).toContainText('Check detection');

  // Confirm what was detected (nuclei = DNA, channel 2; marker = FKHR-EGFP, channel 1).
  await detect.getByLabel('Experiment name').fill(W6_NAME);
  await expect(detect.getByLabel('Plate format')).toHaveValue('96');
  await expect(detect.getByLabel('Nuclei channel')).toHaveValue('1');
  await expect(detect.getByLabel('Marker channel')).toHaveValue('0');
  await expect(page.getByRole('radio', { name: /Marker-positive nuclei/ })).toBeChecked();
  const confirmed = page.waitForResponse((response) => response.url().endsWith('/api/quick/confirm') && response.ok());
  await page.getByRole('button', { name: 'Confirm detection' }).click();
  const created = (await (await confirmed).json()) as Experiment;
  const id = created.experiment_id;
  await expect(detect.getByRole('status').filter({ hasText: `${W6_NAME} saved at revision 1.` })).toBeVisible();
  await expect(steps.locator('[aria-current="step"]')).toContainText('Choose analysis');

  // One override: swap the detected channel roles, save, then undo back to the detection.
  await detect.getByText('Review and change detected values').click();
  await detect.getByLabel('Nuclei channel').selectOption('0');
  await detect.getByLabel('Marker channel').selectOption('1');
  await expect(page.getByRole('button', { name: 'Analyze whole experiment' })).toBeDisabled();
  await detect.getByRole('button', { name: 'Save channels' }).click();
  await expect(detect.getByText(`${W6_NAME} saved at revision 2.`)).toBeVisible();
  let doc = await getJson<Experiment>(page, `/api/experiments/${id}`);
  expect([doc.analysis.nuclear_channel, doc.analysis.marker_channel]).toEqual([0, 1]);
  await detect.getByRole('button', { name: 'Undo channel change' }).click();
  await expect(detect.getByText(`${W6_NAME} saved at revision 3.`)).toBeVisible();
  doc = await getJson<Experiment>(page, `/api/experiments/${id}`);
  expect([doc.analysis.nuclear_channel, doc.analysis.marker_channel]).toEqual([1, 0]);
  expect(doc.analysis.preset?.id).toBe('marker-positive');

  // Plate layout and the reference condition.
  const analysis = page.getByRole('region', { name: 'Choose analysis' });
  await importLayout(page, analysis.getByRole('button', { name: 'Import layout CSV…' }));
  await expect(analysis.getByText('20 conditions assigned')).toBeVisible();
  await expect(detect.getByText(`${W6_NAME} saved at revision 4.`)).toBeVisible();
  await expect(analysis.getByLabel('Reference condition').locator('option:checked')).toHaveText('No drug');
  doc = await getJson<Experiment>(page, `/api/experiments/${id}`);
  expect(doc.conditions.find((condition) => condition.id === doc.reference_condition)?.name).toBe('No drug');

  // Whole plate.
  await page.getByRole('button', { name: 'Analyze whole experiment' }).click();
  const results = page.getByRole('region', { name: 'Results summary' });
  await expect(results.getByRole('progressbar', { name: 'Plate analysis progress' })).toBeVisible({ timeout: 60_000 });
  await expect(steps.locator('[aria-current="step"]')).toContainText('Results');
  await expect(results.getByText('96 of 96 fields complete, 0 failed')).toBeVisible({ timeout: 140 * 60_000 });
  await expect(results.getByRole('table', { name: 'Results by condition' })).toBeVisible({ timeout: 120_000 });
  await expect(page.getByRole('region', { name: 'Auto report' })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-w6-en.png') });
  expect(errors).toEqual([]);
});

test('Home W6 results equal the Experiment tab and REST; reports and Methods', async ({ page, context }, testInfo) => {
  test.setTimeout(10 * 60_000);
  const errors = consoleErrors(page);
  const list = await getJson<Summary[]>(page, '/api/experiments');
  const project = list.filter((item) => item.name === W6_NAME && item.batch_id)
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];
  expect(project, `an analysed project named ${W6_NAME} (run the W6 test first)`).toBeTruthy();
  const id = project!.experiment_id;
  const wells = await getJson<Wells>(page, `/api/experiments/${id}/wells`);
  const metric = wells.positive_threshold == null ? 'marker_mean' : 'positive_pct';
  const stats = await getJson<Stats>(page, `/api/experiments/${id}/stats?metric=${metric}&test_family=kruskal_dunn`);
  const en = new Intl.NumberFormat('en', { maximumFractionDigits: 2 });

  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await startClean(page);
  await page.goto('/?tab=home');
  const recent = page.getByRole('region', { name: 'Recent projects' });
  await recent.getByRole('button', { name: W6_NAME }).first().click();
  const results = page.getByRole('region', { name: 'Results summary' });
  await expect(results.getByText('96 of 96 fields complete, 0 failed')).toBeVisible({ timeout: 60_000 });

  // Importing the same layout again through the localized button is a no-op edit: no new revision, same batch.
  if (LAYOUT) {
    const before = await getJson<Experiment>(page, `/api/experiments/${id}`);
    const saved = page.getByRole('region', { name: W6_NAME });
    const edited = page.waitForResponse((response) => response.url().endsWith(`/api/experiments/${id}/edit`));
    await importLayout(page, saved.getByRole('button', { name: 'Import layout CSV…' }));
    expect((await edited).ok()).toBe(true);
    const after = await getJson<Experiment>(page, `/api/experiments/${id}`);
    expect(after.revision).toBe(before.revision);
    expect(after.analysis.batch_id).toBe(before.analysis.batch_id);
    expect(after.reference_condition).toBe(before.reference_condition);
    await expect(saved.getByText(`${after.conditions.length} conditions assigned`)).toBeVisible();
  }
  const current = await getJson<Stats>(page, `/api/experiments/${id}/stats?metric=${metric}&test_family=kruskal_dunn`);
  expect(current.groups).toEqual(stats.groups);
  expect(current.methods_text).toBe(stats.methods_text);

  // Home per-condition numbers equal the Experiment REST statistics.
  const table = results.getByRole('table', { name: 'Results by condition' });
  await expect(table.locator('tbody tr')).toHaveCount(stats.groups.length, { timeout: 120_000 });
  for (const [index, group] of stats.groups.entries()) {
    const row = table.locator('tbody tr').nth(index);
    await expect(row.getByRole('rowheader')).toHaveText(group.name);
    await expect(row.getByRole('cell').nth(0)).toHaveText(en.format(group.n_wells));
    await expect(row.getByRole('cell').nth(1)).toHaveText(group.median == null ? '—' : en.format(group.median));
  }
  const nuclei = wells.rows.reduce((sum, row) => sum + (row.excluded ? 0 : row.count ?? 0), 0);
  await expect(results.getByRole('list', { name: 'Key results' })).toContainText(`${en.format(nuclei)} nuclei`);

  // Methods text and Copy methods.
  const report = page.getByRole('region', { name: 'Auto report' });
  await expect(report.locator('.home-methods-text')).toHaveText(stats.methods_text);
  await report.getByRole('button', { name: 'Copy the Methods text' }).click();
  await expect(report.getByRole('button', { name: 'Copy the Methods text' })).toHaveText('Copied');
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(stats.methods_text);

  // HTML and PDF reports download.
  const pdfDownload = page.waitForEvent('download');
  await report.getByRole('link', { name: 'Export PDF' }).click();
  const pdf = await pdfDownload;
  const pdfPath = testInfo.outputPath(pdf.suggestedFilename());
  await pdf.saveAs(pdfPath);
  expect(readFileSync(pdfPath).subarray(0, 5).toString('latin1')).toBe('%PDF-');
  const htmlDownload = page.waitForEvent('download');
  await report.getByRole('link', { name: 'Export HTML' }).click();
  const html = await htmlDownload;
  const htmlPath = testInfo.outputPath(html.suggestedFilename());
  await html.saveAs(htmlPath);
  const htmlText = readFileSync(htmlPath, 'utf8');
  expect(htmlText).toContain('<html');
  expect(htmlText).toContain(W6_NAME);
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-results-en.png') });
  await results.getByRole('list', { name: 'Key results' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('home-results-en-2.png') });
  await page.getByRole('region', { name: 'Recent projects' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('home-results-en-3.png') });

  // The Experiment tab shows the same statistics: its median differences are the Home medians minus the reference.
  const reference = stats.groups.find((group) => group.condition === stats.reference)!;
  await page.goto('/?tab=experiment');
  await page.getByRole('combobox', { name: 'Project' }).selectOption(id);
  await page.getByLabel('Readout', { exact: true }).selectOption(metric);
  await page.getByLabel('Test', { exact: true }).selectOption('kruskal_dunn');
  const statsTable = page.getByRole('group', { name: 'Statistics' }).getByRole('table');
  await expect(statsTable.locator('tbody tr')).toHaveCount(
    stats.comparisons.length + stats.groups.filter((group) => group.condition !== stats.reference && group.n_wells > 0
      && !stats.comparisons.some((c) => c.condition === group.condition)).length,
    { timeout: 120_000 },
  );
  for (const comparison of stats.comparisons) {
    const group = stats.groups.find((item) => item.condition === comparison.condition)!;
    // REST numbers carry six significant digits, so the difference agrees to that rounding.
    const expected = (group.median ?? NaN) - (reference.median ?? NaN);
    const scale = Math.max(1, Math.abs(group.median ?? 0), Math.abs(reference.median ?? 0));
    expect(Math.abs(comparison.median_difference - expected)).toBeLessThanOrEqual(2e-5 * scale);
    const row = statsTable.locator('tbody tr').filter({ hasText: `${comparison.name} vs ${reference.name}` });
    await expect(row.getByRole('cell').nth(2)).toHaveText(
      new Intl.NumberFormat('en', { maximumFractionDigits: 3 }).format(comparison.median_difference),
    );
  }

  // Russian.
  await page.goto('/?tab=home');
  await setLocale(page, 'ru');
  await page.getByRole('region', { name: 'Недавние проекты' }).getByRole('button', { name: W6_NAME }).first().click();
  const ruResults = page.getByRole('region', { name: 'Сводка результатов' });
  await expect(ruResults.getByText('Обработано полей: 96 из 96, с ошибками: 0')).toBeVisible({ timeout: 60_000 });
  await expect(ruResults.getByRole('table', { name: 'Результаты по условиям' }).locator('tbody tr')).toHaveCount(stats.groups.length, { timeout: 120_000 });
  await expect(page.getByRole('region', { name: 'Автоотчёт' }).getByRole('link', { name: 'Экспорт PDF' })).toBeVisible();
  expect(await seriousViolations(page)).toEqual([]);
  await page.screenshot({ path: testInfo.outputPath('home-results-ru.png') });
  await ruResults.getByRole('list', { name: 'Главные результаты' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('home-results-ru-2.png') });
  await page.getByRole('region', { name: 'Недавние проекты' }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: testInfo.outputPath('home-results-ru-3.png') });
  expect(errors).toEqual([]);
});

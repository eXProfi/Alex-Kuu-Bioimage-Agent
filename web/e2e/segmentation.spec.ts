/**
 * Segmentation workbench (task_0011, S9/J3): workstation scenarios W1 (QC
 * finding → zoom → merge three labels → undo/redo → save as a manual-edit
 * child run) and W2 (diameter 25 as a child of diameter 17, Compare runs with
 * Difference counts equal to the backend matching, live tile progress and
 * stage timings equal to the manifest), the inline diameter range check, the
 * correction shortcuts, editing robustness (a first press on a freshly loaded
 * page, a stroke interrupted by Escape, Enter on a focused button, Discard),
 * a keyboard walk and axe-core. Screenshots at
 * 1920 × 1080 go to the Playwright output directory
 * (`segmentation-w1.png`, `segmentation-w2.png`, `segmentation-w2-difference.png`).
 *
 * The server must hold the two seed runs (F2 written by `bia demo-data`, a
 * 1024 px F2 image for W2; see docs/evidence/segmentation_task_0011.md):
 *
 *   bia segment file:demo/f2_synthetic.ome.tif --engine baseline --diameter 5     (over-split clusters)
 *   bia segment file:demo/f2_1024.ome.tif --engine cellpose --diameter 17
 *
 * BIA_E2E_W1_RUN  run with a three-label over-split QC finding (default: the newest such run).
 * BIA_E2E_W2_RUN  Cellpose run with diameter 17 and no parent (default: the newest such run).
 */

import { expect, type APIRequestContext, type Page, test } from '@playwright/test';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

interface RunItem {
  run_id: string;
  status: string;
  ref: string;
  engine: string;
  parent_run?: string | null;
  params?: { diameter_px?: number | null } | null;
}

async function json<T>(request: APIRequestContext, path: string): Promise<T> {
  const response = await request.get(path, { headers: { 'X-BIA-Client': 'studio' } });
  expect(response.ok(), `${path} → ${response.status()}`).toBe(true);
  return (await response.json()) as T;
}

async function history(request: APIRequestContext): Promise<RunItem[]> {
  return json<RunItem[]>(request, '/api/runs/history?limit=500');
}

async function w1Run(request: APIRequestContext): Promise<RunItem> {
  const runs = await history(request);
  const wanted = process.env.BIA_E2E_W1_RUN;
  for (const run of runs) {
    if (wanted ? run.run_id !== wanted : run.status !== 'succeeded' || run.engine !== 'baseline' || run.parent_run) continue;
    const qc = await json<Array<{ flag: string; labels: number[] }>>(request, `/api/runs/${run.run_id}/qc`);
    if (qc.some((f) => f.flag === 'over_split_candidate' && f.labels.length === 3)) return run;
  }
  throw new Error('No run with a three-label over-split finding (seed: bia segment file:demo/f2_synthetic.ome.tif --engine baseline --diameter 5)');
}

async function w2Run(request: APIRequestContext): Promise<RunItem> {
  const runs = await history(request);
  const wanted = process.env.BIA_E2E_W2_RUN;
  const run = runs.find((r) =>
    wanted ? r.run_id === wanted : r.status === 'succeeded' && r.engine === 'cellpose' && !r.parent_run && r.params?.diameter_px === 17,
  );
  if (!run) throw new Error('No Cellpose diameter-17 run (seed: bia segment file:demo/f2_1024.ome.tif --engine cellpose --diameter 17)');
  return run;
}

async function capture(page: Page, testInfo: { project: { outputDir: string }; attach: (n: string, o: { body: Buffer; contentType: string }) => Promise<void> }, name: string) {
  await page.mouse.move(0, 0);
  await page.evaluate(() => window.scrollTo(0, 0));
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`), fullPage: true });
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

/** Writes the scenario's run IDs and observed values next to the screenshots. */
function record(testInfo: { project: { outputDir: string } }, name: string, data: unknown): void {
  writeFileSync(join(testInfo.project.outputDir, `${name}.json`), JSON.stringify(data, null, 2));
}

function zoomPercent(text: string | null): number {
  return Number((text ?? '').replace('%', ''));
}

test('W1: an over-split QC finding zooms, merge 3 / undo / redo, save as a manual-edit child run', async ({ page, request }, testInfo) => {
  const parent = await w1Run(request);
  const parentBefore = await json<{ object_count: number; artifacts: Array<{ name: string; sha256: string }> }>(request, `/api/runs/${parent.run_id}`);
  await startClean(page);
  await page.goto(`/?ref=${encodeURIComponent(parent.ref)}&run=${parent.run_id}&tab=segmentation`);
  await expect(page.getByRole('tab', { name: 'Segmentation' })).toHaveAttribute('aria-selected', 'true');

  const qc = page.getByRole('region', { name: 'QC findings' });
  const row = qc.getByRole('row').filter({ hasText: 'Over-split candidate' }).filter({ hasText: '3 labels' }).first();
  await expect(row).toBeVisible({ timeout: 60_000 });
  const zoomButton = row.getByRole('button', { name: /^Zoom to / });
  const labelsText = ((await zoomButton.getAttribute('aria-label')) ?? '').replace('Zoom to ', '');
  const thumbnail = row.locator('img.seg-qc-thumb');
  await expect(thumbnail).toHaveJSProperty('complete', true);
  expect(await thumbnail.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBe(96);

  const zoom = page.getByTestId('seg-pane-b-zoom');
  await expect(zoom).not.toHaveText('—');
  const fitted = zoomPercent(await zoom.textContent());
  await zoomButton.click();
  await expect.poll(async () => zoomPercent(await zoom.textContent()), { message: 'the finding zooms the viewer' }).toBeGreaterThan(fitted * 1.5);
  await expect(page.getByTestId('picked-labels')).toContainText(labelsText);

  // M merges the three picked labels; Ctrl+Z undoes and Ctrl+Y redoes it.
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await page.keyboard.press('m');
  const correction = page.getByRole('region', { name: 'Manual correction' });
  const steps = correction.getByRole('list', { name: 'Correction steps' }).getByRole('listitem');
  await expect(steps).toHaveCount(1);
  await expect(steps.first()).toContainText(`Merge objects ${labelsText}`);
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 1 · split 0 · paint 0 · erase 0');
  await page.keyboard.press('Control+z');
  await expect(steps.first()).toHaveClass(/undone/);
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 0 · split 0 · paint 0 · erase 0');
  await page.keyboard.press('Control+y');
  await expect(steps.first()).toHaveClass(/applied/);
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 1 · split 0 · paint 0 · erase 0');
  await expect(qc.getByRole('row').filter({ hasText: '3 labels' }).first()).toContainText('applied');

  await capture(page, testInfo, 'segmentation-w1');

  await correction.getByRole('button', { name: 'Save as child run (manual-edit)' }).click();
  const childTitle = page.getByRole('region', { name: 'Compare runs' }).getByText(/^Child run …[0-9a-f]{8} · manual edit$/);
  await expect(childTitle).toBeVisible({ timeout: 60_000 });
  // Saving identical labels again resolves to the existing child, which need not be the newest manual edit.
  const childSuffix = /…([0-9a-f]{8})/.exec((await childTitle.textContent()) ?? '')![1]!;

  const lineage = await json<{ edges: Array<{ parent: string; child: string; edit_source: string | null; change: string }> }>(request, `/api/runs/${parent.run_id}/lineage`);
  const edge = lineage.edges.find((e) => e.parent === parent.run_id && e.edit_source === 'manual-edit' && e.child.endsWith(childSuffix));
  expect(edge, 'a manual-edit lineage edge').toBeTruthy();
  expect(edge!.change).toBe('manual-edit 1 merge');
  const child = await json<{ object_count: number; parent_run: string; edit_source: string; edits: Record<string, number>; edit: { removed_count: number; changed_count: number } }>(request, `/api/runs/${edge!.child}`);
  expect(child.parent_run).toBe(parent.run_id);
  expect(child.edit_source).toBe('manual-edit');
  expect(child.edits).toEqual({ merge: 1, split: 0, paint: 0, erase: 0 });
  expect(child.object_count).toBe(parentBefore.object_count - 2);
  expect(child.edit.removed_count).toBe(2);
  const table = await json<{ total: number; rows: unknown[] }>(request, `/api/runs/${edge!.child}/measurements?limit=5000`);
  expect(table.total).toBe(child.object_count);
  const parentAfter = await json<typeof parentBefore>(request, `/api/runs/${parent.run_id}`);
  expect(parentAfter).toEqual(parentBefore);

  // Difference between the parent and its manual-edit child: one merged object, as the backend matching reports.
  const report = await json<{ matching: Record<'matched' | 'added' | 'removed' | 'merged' | 'split', number> }>(request, `/api/runs/compare?a=${parent.run_id}&b=${edge!.child}`);
  expect(report.matching.merged).toBe(1);
  await page.getByRole('region', { name: 'Compare runs' }).getByRole('button', { name: 'Difference' }).click();
  for (const category of ['added', 'removed', 'merged', 'split'] as const) {
    await expect(page.getByTestId(`diff-${category}`)).toHaveText(String(report.matching[category]));
  }
  await capture(page, testInfo, 'segmentation-w1-difference');
  record(testInfo, 'segmentation-w1', { matching: report.matching, parent: parent.run_id, child: edge!.child, edge, edits: child.edits, objects: { parent: parentBefore.object_count, child: child.object_count }, fittedZoom: fitted });
});

test('W2: diameter 25 as a child of diameter 17 with live tiles, timings and Difference counts', async ({ page, request }, testInfo) => {
  // The Cellpose size model and a 1024² run on a shared CPU take from 30 s to over 2 min each.
  test.setTimeout(600_000);
  const parent = await w2Run(request);
  await startClean(page);
  await page.goto(`/?ref=${encodeURIComponent(parent.ref)}&run=${parent.run_id}&tab=segmentation`);
  const params = page.getByRole('region', { name: 'Parameters' });
  const diameter = params.getByLabel('Diameter', { exact: true });
  await expect(diameter).toBeVisible({ timeout: 60_000 });

  // Estimate diameter fills the field from the Cellpose size model.
  const estimate = params.getByRole('button', { name: 'Estimate diameter' });
  await expect(estimate).not.toHaveAttribute('aria-disabled', 'true');
  await estimate.click();
  await expect(params.getByRole('status')).toContainText(/Estimated diameter [\d.]+ px \(Cellpose size model/, { timeout: 300_000 });

  // Diameter 0 is rejected inline with the allowed range; the server states the same range.
  await diameter.fill('0');
  await expect(params.getByText('Allowed range: 3–300 px')).toBeVisible();
  await expect(diameter).toHaveAttribute('aria-invalid', 'true');
  await expect(params.getByRole('button', { name: /^Run as child of/ })).toHaveAttribute('aria-disabled', 'true');
  const rejected = await request.post('/api/segment', { data: { ref: parent.ref, params: { diameter_px: 0 } } });
  expect(rejected.status()).toBe(422);
  expect(JSON.stringify(await rejected.json())).toContain('must be between 3 and 300 px, got 0');

  await diameter.fill('25');
  await expect(diameter).not.toHaveAttribute('aria-invalid', 'true');
  // Tile progress follows the job's events: every value the panel shows is recorded.
  await page.evaluate(() => {
    const seen: string[] = [];
    const timings: Array<Record<string, string>> = [];
    Object.assign(window, { tileValues: seen, liveTimings: timings });
    const record = () => {
      const value = document.querySelector('[data-testid="tile-count"]')?.textContent ?? '';
      if (value && seen[seen.length - 1] !== value) seen.push(value);
      const panel = document.querySelector('[data-testid="stage-timings"]')?.closest('section, .panel');
      if (!panel?.textContent?.includes('live · job')) return;
      const row: Record<string, string> = {};
      for (const cell of panel.querySelectorAll('tr[data-stage] td[data-seconds]')) {
        const seconds = cell.getAttribute('data-seconds');
        if (seconds) row[cell.closest('tr')!.getAttribute('data-stage')!] = seconds;
      }
      if (JSON.stringify(row) !== JSON.stringify(timings[timings.length - 1] ?? null)) timings.push(row);
    };
    new MutationObserver(record).observe(document.body, { subtree: true, childList: true, characterData: true });
  });
  await params.getByRole('button', { name: /^Run as child of …/ }).click();

  // The child opens with its parent in Compare runs.
  const compare = page.getByRole('region', { name: 'Compare runs' });
  await expect(compare.getByText(/^Child run …[0-9a-f]{8} · Cellpose · diameter 25$/)).toBeVisible({ timeout: 120_000 });
  await expect(compare.getByText(`Parent run …${parent.run_id.slice(-8)} · Cellpose · diameter 17`)).toBeVisible();
  const lineage = await json<{ edges: Array<{ parent: string; child: string; change: string }> }>(request, `/api/runs/${parent.run_id}/lineage`);
  const childId = lineage.edges.filter((e) => e.parent === parent.run_id && e.change.includes('diameter_px 17→25')).at(-1)!.child;
  const manifest = await json<{ timings: Array<{ stage: string; seconds: number }>; engine: { effective_params: { tiles: { total: number } } } }>(request, `/api/runs/${childId}`);
  const total = manifest.engine.effective_params.tiles.total;
  const tiles = page.getByTestId('tile-count');
  await expect(tiles).toHaveText(`${total} / ${total} tiles`);
  const values = await page.evaluate(() => (window as unknown as { tileValues: string[] }).tileValues);
  const live = values.filter((v) => new RegExp(`^\\d+ / ${total} tiles$`).test(v));
  expect(live.at(-1), `tile values ${values.join(', ')}`).toBe(`${total} / ${total} tiles`);
  expect(live.some((v) => v !== `${total} / ${total} tiles`), `live partial tile values in ${values.join(', ')}`).toBe(true);

  // Stage timings shown live from the job's events equal the manifest's, and so do the final ones.
  const liveTimings = await page.evaluate(() => (window as unknown as { liveTimings: Array<Record<string, string>> }).liveTimings);
  const recorded = Object.fromEntries(manifest.timings.map((x) => [x.stage, String(x.seconds)]));
  expect(liveTimings.length, 'stage timings appeared while the job ran').toBeGreaterThan(1);
  for (const snapshot of liveTimings) for (const [stage, seconds] of Object.entries(snapshot)) expect(seconds, `live ${stage}`).toBe(recorded[stage]);
  const timingTable = page.getByTestId('stage-timings');
  for (const timing of manifest.timings) {
    const cell = timingTable.locator(`tr[data-stage="${timing.stage}"] td[data-seconds]`);
    await expect(cell).toHaveAttribute('data-seconds', String(timing.seconds));
  }

  await capture(page, testInfo, 'segmentation-w2');

  // Difference legend counts equal the backend matching report.
  const report = await json<{ matching: { matched: number; added: number; removed: number; merged: number; split: number }; object_count_a: number; object_count_b: number }>(
    request,
    `/api/runs/compare?a=${parent.run_id}&b=${childId}`,
  );
  await compare.getByRole('button', { name: 'Difference' }).click();
  for (const category of ['added', 'removed', 'merged', 'split'] as const) {
    await expect(page.getByTestId(`diff-${category}`)).toHaveText(String(report.matching[category]));
  }
  await expect(page.getByTestId('match-stats')).toHaveText(
    `${report.object_count_a} vs ${report.object_count_b} objects · IoU-matched ${report.matching.matched} · merged ${report.matching.merged} · split ${report.matching.split}`,
  );
  await expect(page.getByTestId('seg-pane-diff')).toBeVisible();
  await capture(page, testInfo, 'segmentation-w2-difference');

  await compare.getByRole('button', { name: 'Flicker' }).click();
  await expect(page.getByTestId('seg-pane-flicker')).toBeVisible();
  await compare.getByRole('button', { name: 'Pause' }).click();
  await compare.getByRole('button', { name: 'Contours only' }).click();
  await expect(page.getByTestId('seg-pane-a')).toBeVisible();
  await compare.getByRole('button', { name: 'Split' }).click();
  record(testInfo, 'segmentation-w2', { parent: parent.run_id, child: childId, matching: report.matching, counts: [report.object_count_a, report.object_count_b], timings: manifest.timings, tileValues: values, liveTimings });
});

test('Correction shortcuts, keyboard walk and accessibility', async ({ page, request }) => {
  const parent = await w1Run(request);
  await startClean(page);
  await page.goto(`/?ref=${encodeURIComponent(parent.ref)}&run=${parent.run_id}&tab=segmentation`);
  const toolbar = page.getByRole('toolbar', { name: 'Correction tools' });
  await expect(page.getByTestId('seg-pane-b-zoom')).not.toHaveText('—', { timeout: 60_000 });
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  for (const [key, name] of [
    ['b', 'Brush'],
    ['e', 'Eraser'],
    ['f', 'Fill'],
    ['m', 'Merge'],
    ['s', 'Split'],
    ['p', 'Polygon'],
    ['i', 'Pick label'],
  ] as const) {
    await page.keyboard.press(key);
    // The visible key chip is aria-hidden; aria-keyshortcuts announces the key instead.
    const button = toolbar.getByRole('button', { name, exact: true });
    await expect(button).toHaveAttribute('aria-pressed', 'true');
    await expect(button).toHaveAttribute('aria-keyshortcuts', key.toUpperCase());
  }
  await page.keyboard.press('Escape');
  await expect(toolbar.getByRole('button', { name: 'Navigate' })).toHaveAttribute('aria-pressed', 'true');
  const size = toolbar.getByLabel('Brush size');
  const before = Number(await size.inputValue());
  await page.keyboard.press(']');
  await expect(size).toHaveValue(String(before + 1));
  await page.keyboard.press('[');
  await expect(size).toHaveValue(String(before));
  // Ctrl+Z with nothing to undo is harmless.
  await page.keyboard.press('Control+z');
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 0 · split 0 · paint 0 · erase 0');

  // Brush stroke on the canvas: one paint step, undone with the Undo button.
  await page.keyboard.press('b');
  const canvas = page.getByTestId('seg-pane-b').locator('canvas');
  const box = (await canvas.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2 - 20, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 20, box.y + box.height / 2, { steps: 5 });
  await page.mouse.up();
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 0 · split 0 · paint 1 · erase 0');
  await page.getByRole('region', { name: 'Manual correction' }).getByRole('button', { name: /^Undo/ }).click();
  await expect(page.getByTestId('edit-counts')).toHaveText('merge 0 · split 0 · paint 0 · erase 0');
  await page.keyboard.press('Escape');

  // Keyboard walk: Tab reaches every region's key controls.
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  const names: string[] = [];
  for (let i = 0; i < 90; i += 1) {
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
  for (const expected of [/^Cellpose nuclei$/, /^Diameter$/, /^Run segmentation/, /^Run as child of …/, /^Estimate diameter$/, /^Split$/, /^Labels: Open run/, /^Zoom to #/, /^BrushB$/, /^Save as child run/]) {
    expect(names.some((n) => expected.test(n)), `Tab reaches ${expected} in ${JSON.stringify(names)}`).toBe(true);
  }
  expect(await seriousViolations(page)).toEqual([]);
});

/** Label under the pointer at screen point (x, y), read from the Compare runs hover readout (0 = background, -1 = off the plane). */
async function labelUnder(page: Page, x: number, y: number, shape?: [number, number]): Promise<number> {
  await page.mouse.move(x, y);
  await page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(() => done(null)))));
  const text = ((await page.locator('.seg-hover').textContent()) ?? '').trim();
  const at = /^x (-?\d+) · y (-?\d+)/.exec(text);
  if (at && shape) {
    const [px, py] = [Number(at[1]), Number(at[2])];
    if (px < 0 || py < 0 || px >= shape[1] || py >= shape[0]) return -1;
  }
  const match = /#(\d+)$/.exec(text);
  return match ? Number(match[1]) : 0;
}

/** A screen point inside the visible part of the canvas whose label (and 4 px around it) is `want(label)`. */
async function findPoint(page: Page, shape: [number, number], want: (label: number) => boolean, avoid: number[] = []): Promise<{ x: number; y: number; label: number }> {
  const canvas = page.getByTestId('seg-pane-b').locator('canvas');
  const box = (await canvas.boundingBox())!;
  const bottom = Math.min(box.y + box.height, page.viewportSize()!.height) - 12;
  for (let y = box.y + 30; y < bottom; y += 9) {
    for (let x = box.x + 30; x < box.x + box.width - 30; x += 9) {
      const label = await labelUnder(page, x, y, shape);
      if (label < 0 || !want(label) || avoid.includes(label)) continue;
      const around = [await labelUnder(page, x - 4, y, shape), await labelUnder(page, x + 4, y, shape), await labelUnder(page, x, y - 4, shape), await labelUnder(page, x, y + 4, shape)];
      if (around.every((l) => l === label)) return { x, y, label };
    }
  }
  throw new Error('no suitable point on the editing canvas');
}

test('Editing robustness: first press on a fresh page, Escape mid-stroke, Enter on a button, Discard', async ({ page, request }) => {
  const parent = await w1Run(request);
  const { shape } = (await json<{ input: { shape: [number, number] } }>(request, `/api/runs/${parent.run_id}`)).input;
  await startClean(page);
  await page.goto(`/?ref=${encodeURIComponent(parent.ref)}&run=${parent.run_id}&tab=segmentation`);
  const toolbar = page.getByRole('toolbar', { name: 'Correction tools' });
  const counts = page.getByTestId('edit-counts');
  const picked = page.getByTestId('picked-labels').locator('strong');
  await expect(page.getByTestId('seg-pane-b-zoom')).not.toHaveText('—', { timeout: 60_000 });
  await expect(counts).toHaveText('merge 0 · split 0 · paint 0 · erase 0', { timeout: 60_000 });
  expect(await page.evaluate(() => window.scrollY)).toBe(0);

  // 1. The first press on the canvas of a freshly loaded page picks the label under the pointer and
  //    does not scroll the page (the canvas reaches below the fold at 1920 × 1080).
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await page.keyboard.press('i');
  const target = await findPoint(page, shape, (label) => label > 0);
  await page.mouse.down();
  await page.mouse.up();
  await expect(picked).toHaveText(`#${target.label}`);
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
  await page.keyboard.press('Escape'); // clears the pick

  // 2. Escape during a brush stroke abandons it: no step, no painted pixel, Undo stays meaningful.
  const empty = await findPoint(page, shape, (label) => label === 0);
  await page.keyboard.press('b');
  await page.mouse.move(empty.x, empty.y);
  await page.mouse.down();
  await page.mouse.move(empty.x + 6, empty.y, { steps: 3 });
  await page.keyboard.press('Escape');
  await page.mouse.up();
  await expect(toolbar.getByRole('button', { name: 'Navigate' })).toHaveAttribute('aria-pressed', 'true');
  await expect(counts).toHaveText('merge 0 · split 0 · paint 0 · erase 0');
  expect(await labelUnder(page, empty.x, empty.y)).toBe(0);
  await page.keyboard.press('b');
  await page.mouse.move(empty.x, empty.y);
  await page.mouse.down();
  await page.mouse.up();
  await expect(counts).toHaveText('merge 0 · split 0 · paint 1 · erase 0');
  await page.keyboard.press('Control+z');
  await expect(counts).toHaveText('merge 0 · split 0 · paint 0 · erase 0');
  expect(await labelUnder(page, empty.x, empty.y)).toBe(0);
  await page.keyboard.press('Escape');

  // 3. Enter on a focused button activates that button, not the merge shortcut.
  await page.keyboard.press('m');
  const second = await findPoint(page, shape, (label) => label > 0, [target.label]);
  await page.mouse.click(target.x, target.y);
  await page.mouse.click(second.x, second.y);
  for (const label of [target.label, second.label]) await expect(picked).toHaveText(new RegExp(`#${label}(\\D|$)`));
  const zoom = page.getByTestId('seg-pane-b-zoom');
  const before = zoomPercent(await zoom.textContent());
  await page.getByTestId('seg-pane-b').getByRole('button', { name: 'Zoom in' }).focus();
  await page.keyboard.press('Enter');
  await expect.poll(async () => zoomPercent(await zoom.textContent())).toBeGreaterThan(before);
  await expect(counts).toHaveText('merge 0 · split 0 · paint 0 · erase 0');

  // 4. Discard corrections leaves the open run editable at once.
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await page.keyboard.press('Escape'); // clears the picks
  await page.keyboard.press('b');
  const canvas = page.getByTestId('seg-pane-b').locator('canvas');
  const box = (await canvas.boundingBox())!;
  const cy = Math.min(box.y + box.height / 2, page.viewportSize()!.height - 40);
  await page.mouse.move(box.x + box.width / 2 - 10, cy);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 10, cy, { steps: 4 });
  await page.mouse.up();
  await expect(counts).toHaveText('merge 0 · split 0 · paint 1 · erase 0');
  const correction = page.getByRole('region', { name: 'Manual correction' });
  await correction.getByRole('button', { name: 'Discard corrections' }).click();
  await correction.getByRole('button', { name: 'Click again to discard' }).click();
  await expect(counts).toHaveText('merge 0 · split 0 · paint 0 · erase 0');
  await expect(toolbar.getByRole('button', { name: 'Brush', exact: true })).not.toHaveAttribute('aria-disabled', 'true');
  await expect(correction.getByRole('status').first()).not.toHaveText('Loading…');
  await expect(toolbar.getByRole('button', { name: 'Brush', exact: true })).toHaveAttribute('aria-pressed', 'true');
  // Clicking Discard scrolled the page; aim at the canvas where it is now.
  await canvas.scrollIntoViewIfNeeded();
  const after = (await canvas.boundingBox())!;
  await page.mouse.move(after.x + after.width / 2, after.y + Math.min(after.height / 2, 200));
  await page.mouse.down();
  await page.mouse.up();
  await expect(counts).toHaveText('merge 0 · split 0 · paint 1 · erase 0');
});

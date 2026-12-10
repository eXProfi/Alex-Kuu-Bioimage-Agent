/**
 * Runs & Provenance and Evaluation tabs (task_0005, S11/J4): run history,
 * lineage graph, manifest diff and area comparison of a parent/child pair;
 * the F3 evaluation with metrics, per-image heatmap, error overlay, frozen gate
 * and the MLflow table. Each tab is captured at 1920×1080 (`runs.png`,
 * `evaluation.png` in the Playwright output directory), its key controls are
 * reached with the Tab key alone, and axe-core reports no serious or critical
 * violation.
 *
 * The server must already hold the data; the spec never segments or evaluates:
 *
 *   bia fixtures fetch f3
 *   bia eval --gt f3 --segment-missing            (with BIA_MLFLOW_URI for the MLflow table)
 *   bia segment <ref> --parent-run <run> --diameter 25   (a child run with a changed parameter)
 *   bia serve --no-browser
 *
 * BIA_E2E_CHILD    run ID of a run with a parent (default: the newest such run in the history).
 * BIA_E2E_EMPTY_URL optional origin of a second server without F3: checks the empty state.
 */

import { expect, type Page, test } from '@playwright/test';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

/** Accessible names of the elements the Tab key reaches, in order (at most `limit` presses). */
async function tabStops(page: Page, limit = 260): Promise<string[]> {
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
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`), fullPage: true });
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

test('Runs & Provenance: history, lineage, manifest diff and area comparison of a child run', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=runs');
  await expect(page.getByRole('tab', { name: 'Runs & Provenance' })).toHaveAttribute('aria-selected', 'true');

  const history = page.getByRole('region', { name: 'Run history' });
  await expect(history.getByRole('table')).toBeVisible({ timeout: 60_000 });
  const child = process.env.BIA_E2E_CHILD;
  if (child) {
    await history.getByRole('button', { name: child, exact: true }).click();
  } else {
    const withParent = history.getByRole('row').filter({ has: page.getByRole('button', { name: /^Select parent run/ }) }).first();
    await expect(withParent, 'a run with a parent exists (seed it with bia segment --parent-run)').toBeVisible();
    await withParent.getByRole('button').first().click();
  }

  // Filter chips and search narrow the history.
  await history.getByRole('button', { name: /^Succeeded/ }).click();
  await expect(history.getByRole('button', { name: /^Succeeded/ })).toHaveAttribute('aria-pressed', 'true');
  await history.getByRole('button', { name: /^All/ }).click();

  const lineage = page.getByRole('region', { name: 'Lineage graph' });
  await expect(lineage.locator('.lineage-node[aria-current="true"]')).toHaveCount(1);
  await expect(lineage.locator('.lineage-node.role-parent').first()).toBeVisible();

  const diff = page.getByRole('region', { name: /Manifest diff/ });
  await expect(diff.getByText('bia.run/1 schema valid')).toBeVisible();
  await expect(diff.getByText('Reference is the parent of the current run')).toBeVisible();
  await expect(diff.locator('.code-line.changed-b', { hasText: '"params.diameter_px":' }).first()).toBeVisible();
  await expect(page.getByRole('region', { name: 'Area distribution comparison' }).getByText(/Wasserstein distance/)).toBeVisible();
  await expect(page.getByRole('region', { name: 'Environment' }).getByRole('rowheader', { name: 'python' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Object count drift' }).getByRole('img')).toBeVisible();

  // Reproducibility: the same request as a new run, then the label hashes are compared.
  const repro = page.getByRole('region', { name: 'Reproducibility check' });
  await repro.getByRole('button', { name: 'Reproduce', exact: true }).click();
  await expect(repro.getByText('labels sha256 identical'), 'the reproduction finishes with identical labels').toBeVisible({ timeout: 180_000 });

  await capture(page, testInfo, 'runs');

  const stops = await tabStops(page);
  for (const expected of [/^Failed \(/, /^Search runs/, /\(Current\); change:/, /^run_\d{8}T\d{6}Z_[0-9a-f]{8}$/, /^Copy bia reproduce/, /^Compare with/]) {
    expect(stops.some((s) => expected.test(s)), `Tab reaches ${expected}`).toBe(true);
  }
  expect(await seriousViolations(page)).toEqual([]);
});

test('Evaluation: F3 metrics, per-image F1, error overlay, frozen gate and MLflow', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=evaluation');
  await expect(page.getByRole('tab', { name: 'Evaluation' })).toHaveAttribute('aria-selected', 'true');

  const metrics = page.getByRole('region', { name: 'Metrics at IoU 0.5' });
  await expect(metrics.getByRole('table'), 'an F3 evaluation exists (bia eval --gt f3 --segment-missing)').toBeVisible({ timeout: 60_000 });
  await expect(metrics.getByRole('rowheader')).toHaveCount(3);
  await expect(page.getByRole('img', { name: /F1 score of every engine/ })).toBeVisible();
  await expect(page.getByRole('note')).toContainText('Frozen before run: Cellpose F1@0.5 must exceed Baseline');
  await expect(page.getByRole('note')).toContainText('Passed');

  const heatmap = page.getByRole('region', { name: /Per-image F1-score/ });
  const cells = heatmap.getByRole('button', { name: /^Cellpose on / });
  await expect(cells).toHaveCount(10);
  await cells.nth(3).focus();
  await page.keyboard.press('Enter');
  await expect(cells.nth(3)).toHaveAttribute('aria-pressed', 'true');
  const overlay = page.getByRole('region', { name: 'Error overlay' }).getByRole('img');
  await expect(overlay).toHaveJSProperty('complete', true);
  expect(await overlay.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);

  const mlflow = page.getByRole('region', { name: /MLflow experiment: bioimage-agent/ });
  await expect(mlflow.getByRole('table')).toBeVisible({ timeout: 60_000 });
  await expect(mlflow.getByRole('link', { name: 'Open in MLflow' })).toHaveAttribute('href', /#\/experiments\/\d+/);
  await expect(page.getByRole('link', { name: 'JSON report bia.eval/1' })).toBeVisible();

  await capture(page, testInfo, 'evaluation');

  const stops = await tabStops(page);
  for (const expected of [/^Evaluate$/, /^Cellpose on .*Show the error overlay$/, /^Open in MLflow$/, /^JSON report bia\.eval\/1$/]) {
    expect(stops.some((s) => expected.test(s)), `Tab reaches ${expected}`).toBe(true);
  }
  expect(await seriousViolations(page)).toEqual([]);
});

test('Evaluation without F3 explains how to attach it', async ({ page }, testInfo) => {
  const empty = process.env.BIA_E2E_EMPTY_URL;
  test.skip(!empty, 'BIA_E2E_EMPTY_URL is not set');
  await startClean(page);
  await page.goto(`${empty}/?tab=evaluation`);
  const attach = page.getByRole('region', { name: 'Attach the F3 ground truth' });
  await expect(attach).toBeVisible({ timeout: 60_000 });
  await expect(attach.getByText('bia fixtures fetch f3', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Evaluate' })).toHaveAttribute('aria-disabled', 'true');
  await capture(page, testInfo, 'evaluation-empty');
  expect(await seriousViolations(page)).toEqual([]);
});

test('Images: the run lineage mini graph opens a related run', async ({ page }, testInfo) => {
  const child = process.env.BIA_E2E_CHILD;
  test.skip(!child, 'BIA_E2E_CHILD is not set');
  await startClean(page);
  await page.goto(`/?${new URLSearchParams({ run: child as string, tab: 'images' }).toString()}`);
  const mini = page.getByRole('region', { name: 'Run lineage' });
  await expect(mini.locator('.lineage-node[aria-current="true"]')).toContainText((child as string).slice(-8), { timeout: 60_000 });
  const parent = mini.locator('.lineage-node.role-parent').first();
  await expect(parent).toBeVisible();
  const png = await mini.screenshot({ path: join(testInfo.project.outputDir, 'images-lineage.png') });
  await testInfo.attach('images-lineage', { body: png, contentType: 'image/png' });
  // A node opens its run in the Images workspace: the parent becomes the current run.
  const parentId = (await parent.textContent())?.trim() ?? '';
  await parent.focus();
  await page.keyboard.press('Enter');
  await expect(mini.locator('.lineage-node[aria-current="true"]')).toContainText(parentId);
  expect(await seriousViolations(page)).toEqual([]);
});

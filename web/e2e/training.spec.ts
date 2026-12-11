/**
 * Training tab acceptance W8 (task_0015) against a live Studio whose run store
 * holds 14 corrected F4 images (BBBC038 H&E, ground-truth masks imported as
 * manual-edit corrections) and 6 uncorrected Cellpose runs, with
 * BIA_TRAINING_PYTHON pointing at an interpreter with CUDA PyTorch:
 *
 * - Training data shows the 14 images split 11 / 3 by image, as the REST set;
 * - Active learning lists ranked suggestions with reasons; opening one jumps to
 *   its run in the Segmentation tab;
 * - Teach the model trains live (loss chart, epoch, GPU, ETA); Pause freezes the
 *   epoch, Resume continues; the finished candidate passes the frozen gate and is
 *   promoted; a second run is stopped and leaves a stopped candidate that cannot be
 *   promoted, whose per-image Inspect link opens the correction, and is rejected;
 * - Roll back restores the base model; export validates the bioimage.io package;
 * - the object classifier trains from clicked examples (5+ per class) and its class
 *   column appears in Measurements.
 *
 * Screenshots: docs/evidence/training_task_0015_w8*.png (1920 × 1080 viewport and
 * one per panel for the region-by-region comparison with docs/design/panel_training_v2.png).
 * Numbers go to the Playwright output directory as training_result.json.
 */

import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { seriousViolations, startClean } from './studio';

const EVIDENCE_DIR = process.env.BIA_E2E_EVIDENCE ?? fileURLToPath(new URL('../../docs/evidence/', import.meta.url));
const SHOT = (name: string) => join(EVIDENCE_DIR, `training_task_0015_w8${name}.png`);

interface TrainingImage {
  key: string;
  image_name: string;
  correction_run: string;
  objects: number;
  split: 'train' | 'val';
}

interface TrainingJob {
  training_id: string;
  state: string;
  epoch: number;
  version: string | null;
  device: string | null;
  gpu_name: string | null;
  eta_s: number | null;
  history: { epoch: number; train_loss: number; val_loss: number | null; seconds: number }[];
}

async function json<T>(page: Page, url: string): Promise<T> {
  const response = await page.request.get(url);
  expect(response.ok(), url).toBe(true);
  return (await response.json()) as T;
}

async function newestJob(page: Page): Promise<TrainingJob> {
  const jobs = await json<TrainingJob[]>(page, '/api/training?limit=1');
  expect(jobs.length).toBeGreaterThan(0);
  return jobs[0] as TrainingJob;
}

async function waitForJob(page: Page, id: string, done: (job: TrainingJob) => boolean, timeout: number): Promise<TrainingJob> {
  let last: TrainingJob | null = null;
  await expect
    .poll(
      async () => {
        last = await json<TrainingJob>(page, `/api/training/${id}`);
        return done(last);
      },
      { timeout, intervals: [1000] },
    )
    .toBe(true);
  return last as unknown as TrainingJob;
}

async function openTraining(page: Page) {
  await page.getByRole('tab', { name: 'Training' }).click();
  await expect(page.getByRole('tab', { name: 'Training' })).toHaveAttribute('aria-selected', 'true');
}

function versionRow(registry: Locator, version: string): Locator {
  return registry.getByRole('row', { name: new RegExp(`^Select version ${version} `) });
}

async function panelShot(locator: Locator, name: string) {
  await locator.scrollIntoViewIfNeeded();
  await locator.screenshot({ path: SHOT(`_${name}`) });
}

test('W8: teach, pause, stop, compare, promote, reject, roll back, export and classify', async ({ page }, testInfo) => {
  test.setTimeout(1_800_000);
  mkdirSync(EVIDENCE_DIR, { recursive: true });
  const result: Record<string, unknown> = {};
  await startClean(page);
  await page.goto('/?tab=training');
  await expect(page.getByRole('tab', { name: 'Training' })).toHaveAttribute('aria-selected', 'true');

  // ---------------------------------------------------------------- training data and split
  const set = await json<{ images: TrainingImage[]; train_count: number; val_count: number; ready: boolean; hash: string }>(page, '/api/training/set');
  expect(set.ready).toBe(true);
  expect([set.images.length, set.train_count, set.val_count]).toEqual([14, 11, 3]);
  const teach = page.getByRole('region', { name: 'Teach the model' });
  await expect(teach).toContainText('14 corrected images');
  const data = page.getByRole('region', { name: 'Training data' });
  await expect(data.locator('tbody tr')).toHaveCount(14);
  await expect(data).toContainText('train: 11 (78.6 %)');
  await expect(data).toContainText('val: 3 (21.4 %)');
  for (const image of set.images) {
    const row = data.locator('tbody tr', { hasText: image.image_name });
    await expect(row).toContainText(image.split);
  }

  // ---------------------------------------------------------------- active learning
  const ranked = await json<{ items: { run_id: string; reasons: string[]; uncertainty: number }[]; considered: number }>(page, '/api/active-learning?limit=6');
  expect(ranked.items.length).toBeGreaterThan(0);
  result.active_learning = ranked.items.map((i) => ({ run_id: i.run_id, uncertainty: i.uncertainty, reasons: i.reasons }));
  const active = page.getByRole('region', { name: 'Active learning — annotate next' });
  const cards = active.locator('.al-card');
  await expect(cards).toHaveCount(ranked.items.length);
  await expect(cards.first()).toContainText('#1');
  for (const [index, item] of ranked.items.entries()) {
    expect(item.reasons.length, `suggestion ${index + 1} has a reason`).toBeGreaterThan(0);
    await expect(cards.nth(index).locator('.chip')).toHaveCount(item.reasons.length);
  }
  await cards.first().getByRole('button', { name: 'Open in correction' }).click();
  await expect(page.getByRole('tab', { name: 'Segmentation' })).toHaveAttribute('aria-selected', 'true');
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('bia.studio.v1') ?? '{}')?.state?.runId ?? null)).toBe(ranked.items[0]?.run_id);
  await openTraining(page);

  // ---------------------------------------------------------------- teach the model (run 1): live, pause, resume
  await teach.getByRole('spinbutton', { name: 'Epochs' }).fill('100');
  await teach.getByRole('button', { name: 'Teach the model' }).click();
  const run = page.getByRole('region', { name: 'Training run' });
  await expect(run.getByText('Running', { exact: true })).toBeVisible({ timeout: 180_000 });
  const first = await newestJob(page);
  let live = await waitForJob(page, first.training_id, (j) => j.epoch >= 5, 300_000);
  await expect(run.getByRole('img', { name: /^Training and validation loss per epoch/ })).toBeVisible();
  await expect(run).toContainText(/ETA\s*\d+ m \d+ s/);
  if (live.device === 'cuda') await expect(run).toContainText(live.gpu_name ?? 'CUDA');
  await run.getByRole('button', { name: 'Pause' }).click();
  await expect(run.getByText('Paused', { exact: true })).toBeVisible({ timeout: 120_000 });
  const pausedAt = (await json<TrainingJob>(page, `/api/training/${first.training_id}`)).epoch;
  await page.waitForTimeout(5000);
  expect((await json<TrainingJob>(page, `/api/training/${first.training_id}`)).epoch, 'no epochs while paused').toBe(pausedAt);
  await panelShot(run, '_paused');
  await run.getByRole('button', { name: 'Resume' }).click();
  await expect(run.getByText('Running', { exact: true })).toBeVisible({ timeout: 120_000 });
  live = await waitForJob(page, first.training_id, (j) => ['succeeded', 'stopped', 'failed'].includes(j.state), 900_000);
  expect(live.state).toBe('succeeded');
  expect(live.epoch).toBe(100);
  const v1 = live.version as string;
  result.run1 = { id: live.training_id, version: v1, device: live.device, gpu: live.gpu_name, paused_at_epoch: pausedAt, seconds: live.history.reduce((s, e) => s + e.seconds, 0) };

  // ---------------------------------------------------------------- compare and promote
  const registry = page.getByRole('region', { name: 'Model registry' });
  await registry.getByRole('radio', { name: `Select version ${v1}` }).check();
  const compare1 = page.getByRole('region', { name: `Compare ${v1} with the model it was trained from` });
  await expect(compare1.getByRole('img', { name: /^F1 against IoU threshold/ })).toBeVisible();
  await expect(compare1.locator('.delta-list li')).toHaveCount(3);
  const version1 = await json<{ gate: { passed: boolean; improvement: number; reasons: string[] }; per_image: { image_name: string; delta: number }[] }>(page, `/api/models/${v1}`);
  result.v1_gate = version1.gate;
  result.v1_per_image = version1.per_image;
  expect(version1.gate.passed, `v1 gate: ${version1.gate.reasons.join(' ')}`).toBe(true);
  await expect(compare1).toContainText('gate passed');
  await panelShot(compare1, '_compare_v1');
  let revision = (await json<{ revision: number }>(page, '/api/models')).revision;
  await compare1.getByRole('button', { name: 'Promote to production' }).click();
  await expect(versionRow(registry, v1)).toContainText('Production');
  await expect(registry).toContainText(`revision ${revision + 1}`);

  // ---------------------------------------------------------------- run 2: stop leaves a stopped candidate
  await teach.getByRole('spinbutton', { name: 'Epochs' }).fill('300');
  await teach.getByRole('button', { name: 'Teach the model' }).click();
  await expect(run.getByText('Running', { exact: true })).toBeVisible({ timeout: 180_000 });
  const second = await newestJob(page);
  expect(second.training_id).not.toBe(first.training_id);
  await waitForJob(page, second.training_id, (j) => j.epoch >= 2, 300_000);
  await run.getByRole('button', { name: 'Stop' }).click();
  const stopped = await waitForJob(page, second.training_id, (j) => ['succeeded', 'stopped', 'failed'].includes(j.state), 600_000);
  expect(stopped.state).toBe('stopped');
  expect(stopped.epoch).toBeLessThan(300);
  const v2 = stopped.version as string;
  await expect(versionRow(registry, v2)).toContainText('Stopped');
  await registry.getByRole('radio', { name: `Select version ${v2}` }).check();
  const compare2 = page.getByRole('region', { name: `Compare ${v2} with the model it was trained from` });
  const version2 = await json<{ base_version: string; gate: { passed: boolean; reasons: string[]; worst_image: string | null }; per_image: { image_name: string; delta: number; correction_run: string }[] }>(page, `/api/models/${v2}`);
  result.run2 = { id: stopped.training_id, version: v2, stopped_at_epoch: stopped.epoch, base: version2.base_version, gate: version2.gate, per_image: version2.per_image };
  expect(version2.base_version).toBe(v1);
  expect(version2.gate.passed, 'the stopped candidate does not pass the gate').toBe(false);
  const promote2 = compare2.getByRole('button', { name: 'Promote to production' });
  await expect(promote2).toHaveAttribute('aria-disabled', 'true');
  for (const reason of version2.gate.reasons) await expect(compare2).toContainText(reason);
  // The REST refusal names the reasons; the UI cannot send it (the button is disabled).
  revision = (await json<{ revision: number }>(page, '/api/models')).revision;
  const refused = await page.request.post('/api/models/status', { data: { action: 'promote', version: v2, expected_revision: revision }, headers: { Origin: new URL(page.url()).origin } });
  expect(refused.status()).toBe(422);
  result.v2_refusal = await refused.json();
  await panelShot(compare2, '_compare_v2');
  const inspected = version2.per_image[0] as { image_name: string; correction_run: string };
  await compare2.getByRole('button', { name: `Inspect image ${inspected.image_name} in the Segmentation tab` }).click();
  await expect(page.getByRole('tab', { name: 'Segmentation' })).toHaveAttribute('aria-selected', 'true');
  await expect.poll(() => page.evaluate(() => JSON.parse(localStorage.getItem('bia.studio.v1') ?? '{}')?.state?.runId ?? null)).toBe(inspected.correction_run);
  await openTraining(page);
  await registry.getByRole('radio', { name: `Select version ${v2}` }).check();
  await compare2.getByRole('button', { name: 'Reject' }).click();
  await expect(versionRow(registry, v2)).toContainText('Rejected');

  // ---------------------------------------------------------------- export the promoted version
  await registry.getByRole('radio', { name: `Select version ${v1}` }).check();
  await registry.getByRole('button', { name: 'Export bioimage.io package' }).click();
  await expect(registry.getByRole('status')).toContainText(/Package validated \(valid-format\); self-test passed, 0 elements/, { timeout: 300_000 });
  await expect(registry.getByRole('link', { name: `Download ${v1} package` })).toBeVisible();

  // ---------------------------------------------------------------- roll back: base for new runs
  await registry.getByRole('button', { name: 'Roll back' }).click();
  await expect(registry.getByRole('radio', { name: `Select version ${v1}` }), 'the selected version survives a registry change').toBeChecked();
  await expect(versionRow(registry, 'base')).toContainText('Production');
  await expect(versionRow(registry, v1)).toContainText('Archived');
  const after = await json<{ production: string; versions: { version: string; status: string }[] }>(page, '/api/models');
  expect(after.production).toBe('base');
  result.registry_after = after.versions.map((v) => `${v.version}:${v.status}`);

  // ---------------------------------------------------------------- object classifier on the largest correction
  const largest = [...set.images].sort((a, b) => b.objects - a.objects)[0] as TrainingImage;
  await data.getByRole('button', { name: largest.image_name }).click();
  await expect(page.getByRole('tab', { name: 'Segmentation' })).toHaveAttribute('aria-selected', 'true');
  await openTraining(page);
  const classifier = page.getByRole('region', { name: 'Object classifier' });
  const names = ['small', 'medium', 'large'];
  for (const [i, name] of names.entries()) await classifier.getByRole('textbox', { name: `Name of class ${i + 1}` }).fill(name);
  const table = await json<{ rows: (number | null)[][] }>(page, `/api/runs/${largest.correction_run}/measurements?columns=label,centroid_x_px,centroid_y_px,area_px&limit=500`);
  const objects = table.rows.map(([label, x, y, area]) => ({ label: Number(label), x: Number(x), y: Number(y), area: Number(area) })).sort((a, b) => a.area - b.area);
  const third = Math.floor(objects.length / 3);
  const groups = [objects.slice(0, third), objects.slice(third, 2 * third), objects.slice(2 * third)];
  const viewer = classifier.getByRole('button', { name: /^Segmentation of / });
  await viewer.scrollIntoViewIfNeeded();
  const run0 = await json<{ input: { shape: number[] } }>(page, `/api/runs/${largest.correction_run}`);
  const [height, width] = run0.input.shape.slice(-2) as [number, number];
  let clicked = 0;
  for (const [i, group] of groups.entries()) {
    await classifier.getByRole('button', { name: new RegExp(`^Class key ${i + 1}: `) }).click();
    let taken = 0;
    for (const object of group) {
      if (taken >= 8) break;
      const at = await json<{ label: number }>(page, `/api/runs/${largest.correction_run}/label-at?x=${Math.floor(object.x)}&y=${Math.floor(object.y)}`);
      if (at.label !== object.label) continue; // the centroid of a concave object can lie outside it
      const box = await viewer.boundingBox();
      if (!box) throw new Error('classifier viewer has no box');
      await page.mouse.click(box.x + ((Math.floor(object.x) + 0.5) / width) * box.width, box.y + ((Math.floor(object.y) + 0.5) / height) * box.height);
      taken += 1;
      clicked += 1;
      await expect(classifier.locator('tbody tr').nth(i).locator('td').last()).toHaveText(String(taken));
    }
    expect(taken, `class ${names[i]} has enough examples`).toBeGreaterThanOrEqual(5);
  }
  result.classifier_clicks = clicked;
  await classifier.getByRole('button', { name: 'Train classifier' }).click();
  await expect(classifier.getByRole('table', { name: /^Held-out examples/ })).toBeVisible({ timeout: 120_000 });
  const trained = (await json<{ accuracy: number; passed: boolean; confusion: number[][]; held_out: number; classifier_id: string; file: { file: string } }[]>(page, '/api/classifiers'))[0];
  expect(trained?.file.file).toBe('model.skops');
  result.classifier = trained;
  await expect(classifier).toContainText(/Accuracy [\d.]+ % \(threshold 80 %\)/);
  await classifier.getByRole('button', { name: 'Apply to open run' }).click();
  await expect(classifier.getByRole('status')).toContainText(/small [\d.]+ %, medium [\d.]+ %, large [\d.]+ %/, { timeout: 60_000 });
  await panelShot(classifier, '_classifier');

  // ---------------------------------------------------------------- screenshots and accessibility
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.locator('.training-grid').evaluate((el) => el.closest('.tab-scroll, main, .main')?.scrollTo?.(0, 0));
  await page.screenshot({ path: SHOT('') });
  await page.screenshot({ path: SHOT('_full'), fullPage: true });
  for (const [name, title] of [
    ['teach', 'Teach the model'],
    ['data', 'Training data'],
    ['active', 'Active learning — annotate next'],
    ['run', 'Training run'],
    ['registry', 'Model registry'],
    ['lineage', 'Model lineage'],
    ['compute', 'Compute'],
    ['log', 'Training log'],
  ] as const) {
    await panelShot(page.getByRole('region', { name: title }), `_${name}`);
  }
  const violations = await seriousViolations(page);
  result.axe = violations;
  expect(violations).toEqual([]);

  // ---------------------------------------------------------------- class column in Measurements
  await page.getByRole('tab', { name: 'Measurements' }).click();
  await expect(page.getByRole('columnheader', { name: 'Class' })).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole('cell', { name: /^(small|medium|large)$/ }).first()).toBeVisible();

  writeFileSync(join(testInfo.project.outputDir, 'training_result.json'), JSON.stringify(result, null, 2));
  await testInfo.attach('training_result', { body: JSON.stringify(result, null, 2), contentType: 'application/json' });
});

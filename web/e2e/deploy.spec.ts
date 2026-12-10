/**
 * Deploy & CI tab (task_0008, S12 lower half and the Overview's GPU / CPU
 * telemetry): compute targets with the active one, the CI pipeline of the
 * configured GitHub workflow, live resource telemetry, the queue gauge, the run
 * store with its dry-run-first prune, and the JSON logs. The tab is captured at
 * 1920×1080 (`deploy.png`, one PNG per region `deploy-<region>.png`,
 * `deploy-prune.png`, `deploy-ru.png` in the Playwright output directory), its
 * controls are reached and activated with the keyboard, and axe-core reports no
 * serious or critical violation.
 *
 * The server needs at least two stored runs (the prune walk waits until two are older than 31 s):
 *
 *   bia demo-data
 *   bia serve --no-browser   (then POST /api/segment a few baseline jobs on file:demo/f2_synthetic.ome.tif)
 *
 * The prune walk creates one child run of the oldest run (a baseline job), so
 * the preview keeps that parent; it checks the preview against the API dry run,
 * waits until the child also passes the age line (the server's own set now
 * differs from the preview) and then deletes: exactly the previewed runs go. Without
 * BIA_GITHUB_REPO and BIA_GITHUB_TOKEN the CI panel shows its not-configured
 * state; with them it shows the newest run of BIA_GITHUB_WORKFLOW.
 */

import { expect, type Page, test, type TestInfo } from '@playwright/test';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

const REGIONS: [string, string][] = [
  ['Compute targets', 'targets'],
  ['GPU / CPU telemetry (live)', 'live'],
  ['CI pipeline', 'ci'],
  ['Resource telemetry', 'resources'],
  ['Queue', 'queue'],
  ['Run store', 'store'],
  ['Logs', 'logs'],
];

interface RunPage {
  items: { run_id: string; created_at: string; status: string }[];
}

async function capture(page: Page, testInfo: TestInfo, name: string, fullPage = false) {
  await page.mouse.move(0, 0);
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`), fullPage });
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

async function tabTo(page: Page, name: RegExp, limit = 160): Promise<void> {
  for (let i = 0; i < limit; i += 1) {
    await page.keyboard.press('Tab');
    const label = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el) return '';
      const own = el instanceof HTMLInputElement || el instanceof HTMLSelectElement ? el.labels?.[0]?.textContent : null;
      return (el.getAttribute('aria-label') ?? own ?? el.textContent ?? '').trim().replace(/\s+/g, ' ');
    });
    if (name.test(label)) return;
  }
  throw new Error(`Tab never reached ${name}`);
}

async function runs(page: Page): Promise<RunPage['items']> {
  const response = await page.request.get('/api/runs?limit=500');
  expect(response.ok()).toBe(true);
  return ((await response.json()) as RunPage).items;
}

async function segmentChild(page: Page, parent: string): Promise<string> {
  const submitted = await page.request.post('/api/segment', {
    data: { ref: 'file:demo/f2_synthetic.ome.tif', parent_run: parent, params: { engine: 'baseline', model: 'otsu-watershed', diameter_px: 11 } },
  });
  expect(submitted.status()).toBe(202);
  const { job_id: jobId } = (await submitted.json()) as { job_id: string };
  let runId = '';
  await expect
    .poll(
      async () => {
        const job = (await (await page.request.get(`/api/jobs/${jobId}`)).json()) as { state: string; run_id?: string };
        runId = job.run_id ?? '';
        return job.state;
      },
      { timeout: 60_000 },
    )
    .toBe('succeeded');
  return runId;
}

test('Deploy & CI: targets, CI, telemetry, queue, run store and logs', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/?tab=deploy');
  await expect(page.getByRole('tab', { name: 'Deploy & CI' })).toHaveAttribute('aria-selected', 'true');
  for (const [name] of REGIONS) await expect(page.getByRole('region', { name, exact: true })).toBeVisible();

  const targets = page.getByRole('region', { name: 'Compute targets', exact: true });
  for (const name of ['Local GPU', 'Docker', 'Kubernetes', 'HPC / Slurm']) await expect(targets.getByRole('heading', { name })).toBeVisible();
  await expect(targets.getByText('Active', { exact: true })).toHaveCount(1);
  await expect(targets).toContainText('kubectl apply -k deploy/k8s');

  const ci = page.getByRole('region', { name: 'CI pipeline', exact: true });
  const ciState = (await (await page.request.get('/api/ci')).json()) as { state: string; run?: { number: number } | null };
  if (ciState.run) {
    await expect(ci.getByRole('list', { name: 'Pipeline stages' }).getByRole('listitem').first()).toBeVisible();
    await expect(ci).toContainText(`#${ciState.run.number}`);
  } else {
    await expect(ci).toContainText(ciState.state === 'not_configured' ? 'Not configured' : ciState.state === 'offline' ? 'Offline' : '');
  }

  const resources = page.getByRole('region', { name: 'Resource telemetry', exact: true });
  await expect(resources.getByRole('img', { name: /^CPU \(%\): / })).toBeVisible();
  await expect(resources.getByRole('combobox', { name: 'Time window' })).toHaveValue('900');
  await expect(page.getByRole('region', { name: 'Queue', exact: true })).toContainText(/\d+ running \/ \d+ queued/);
  const store = page.getByRole('region', { name: 'Run store', exact: true });
  await expect(store).toContainText(/Runs: \d+/);
  await expect(page.getByRole('region', { name: 'Logs', exact: true }).getByRole('list')).toBeVisible();

  await capture(page, testInfo, 'deploy');
  for (const [name, file] of REGIONS) {
    const png = await page.getByRole('region', { name, exact: true }).screenshot({ path: join(testInfo.project.outputDir, `deploy-${file}.png`) });
    await testInfo.attach(`deploy-${file}`, { body: png, contentType: 'image/png' });
  }
  expect(await seriousViolations(page)).toEqual([]);

  // Keyboard: the window select, the log level select and the targets' copy buttons are reachable.
  await page.locator('body').click({ position: { x: 1, y: 1 } });
  await tabTo(page, /^Copy the Kubernetes command$/);
  await tabTo(page, /^Time window$/);
  await page.keyboard.press('ArrowUp'); // 15 → 5 minutes
  await expect(resources.getByRole('combobox', { name: 'Time window' })).toHaveValue('300');
  await tabTo(page, /^Prune…$/);
  await tabTo(page, /^Minimum log level$/);
  await page.keyboard.press('ArrowDown'); // INFO+ → WARNING+
  await expect(page.getByRole('combobox', { name: 'Minimum log level' })).toHaveValue('WARNING');
});

interface PruneReportBody {
  dry_run: boolean;
  would_delete_count: number;
  would_delete: { run_id: string }[];
  kept_parents: { run_id: string; children: string[] }[];
}

async function dryRun(page: Page, days: number): Promise<PruneReportBody> {
  const response = await page.request.post('/api/runs/prune', { data: { older_than_days: days } });
  expect(response.ok()).toBe(true);
  return (await response.json()) as PruneReportBody;
}

// 0.0003 days = 25.92 s: the stored runs pass it before the walk; the child created during the
// walk passes it only after the preview, so the confirmed Delete must leave it (and its parent) alone.
const DAYS = 0.0003;
const AGE_MS = DAYS * 86_400_000;

test('Deploy & CI: prune previews first, keeps parents and deletes only the previewed runs', async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  await startClean(page);
  await page.goto('/?tab=deploy');
  const before = await runs(page);
  expect(before.length, 'at least two stored runs').toBeGreaterThanOrEqual(2);
  const sorted = [...before].sort((a, b) => a.created_at.localeCompare(b.created_at));
  const wait = Date.parse(sorted[1]!.created_at) + AGE_MS + 5_000 - Date.now();
  if (wait > 0) await page.waitForTimeout(wait); // the parent and one more run qualify
  const parent = sorted[0]!.run_id;
  const child = await segmentChild(page, parent);

  const expected = await dryRun(page, DAYS);
  expect(expected.dry_run).toBe(true);
  expect(expected.kept_parents.map((k) => k.run_id)).toContain(parent);
  expect(expected.kept_parents.find((k) => k.run_id === parent)!.children).toContain(child);
  expect(expected.would_delete_count).toBeGreaterThanOrEqual(1);

  const store = page.getByRole('region', { name: 'Run store', exact: true });
  const open = store.getByRole('button', { name: 'Prune…' });
  await open.focus();
  await page.keyboard.press('Enter');
  await expect(open).toHaveAttribute('aria-expanded', 'true');
  const form = store.getByRole('form', { name: 'Prune old runs' });
  const deleteButton = form.getByRole('button', { name: /^Delete \d+ runs$/ });
  await expect(deleteButton).toHaveAttribute('aria-disabled', 'true'); // no preview yet

  const days = form.getByRole('textbox', { name: 'Older than' });
  await days.fill(String(DAYS));
  await days.press('Enter'); // submits the dry run
  await expect(form).toContainText(`${expected.would_delete_count} runs (`);
  await expect(form).toContainText(`Parents kept: ${expected.kept_parents.length}.`);
  await expect(form.getByRole('list', { name: 'Parents that are kept' })).toContainText(child.slice(-8));
  expect((await runs(page)).length).toBe(before.length + 1); // neither preview deleted anything
  await capture(page, testInfo, 'deploy-prune', true); // the preview extends below 1080 px
  expect(await seriousViolations(page)).toEqual([]);

  await days.fill('0.002');
  await expect(deleteButton).toHaveAttribute('aria-disabled', 'true'); // changed settings need a new preview
  await days.fill(String(DAYS));
  await days.press('Enter');
  await expect(deleteButton).not.toHaveAttribute('aria-disabled', 'true');
  await expect(deleteButton).toHaveText(`Delete ${expected.would_delete_count} runs`);

  // The form stays open while the child passes the age line: the server's own set now
  // holds the child and its parent, which the preview did not list.
  const childCreated = Date.parse((await runs(page)).find((r) => r.run_id === child)!.created_at);
  const crossing = childCreated + AGE_MS + 1_000 - Date.now();
  if (crossing > 0) await page.waitForTimeout(crossing);
  const now = await dryRun(page, DAYS);
  expect(now.would_delete.map((c) => c.run_id)).toEqual(expect.arrayContaining([parent, child]));

  await deleteButton.focus();
  await page.keyboard.press('Enter');
  await expect(form).toContainText(`Deleted runs: ${expected.would_delete_count}`);
  const after = (await runs(page)).map((r) => r.run_id);
  expect(after).toContain(parent);
  expect(after).toContain(child);
  for (const gone of expected.would_delete) expect(after).not.toContain(gone.run_id);
  await expect(store).toContainText(`Runs: ${after.length}`);
});

test('Deploy & CI in Russian', async ({ page }, testInfo) => {
  await page.addInitScript(() => {
    localStorage.setItem('bia.studio.v1', JSON.stringify({ state: { locale: 'ru', showEngineering: true }, version: 1 }));
  });
  await page.goto('/?tab=deploy');
  for (const name of ['Вычислительные цели', 'Конвейер CI', 'Телеметрия ресурсов', 'Очередь', 'Хранилище запусков', 'Журналы']) {
    await expect(page.getByRole('region', { name, exact: true })).toBeVisible();
  }
  await expect(page.getByRole('button', { name: 'Очистить…' })).toBeVisible();
  const targets = page.getByRole('region', { name: 'Вычислительные цели', exact: true });
  await expect(targets.getByRole('button', { name: /^Копировать команду: / })).toHaveCount(4);
  await capture(page, testInfo, 'deploy-ru');
  expect(await seriousViolations(page)).toEqual([]);
});

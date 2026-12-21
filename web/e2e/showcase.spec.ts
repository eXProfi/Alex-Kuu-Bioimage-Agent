/**
 * README showcase media (not part of the acceptance suite): curated screenshots and
 * short workflow videos of the real running Studio. It runs only with
 * BIA_E2E_SHOWCASE=1, and playwright.config.ts ignores this file otherwise.
 *
 * Use `python scripts/make_showcase_media.py prepare|record|convert`, which populates a
 * showcase BIA_HOME through the product's own operations (demo data, BBBC fixtures, IDR,
 * the Allen Cell field, the F5 plate experiment, F4 corrections), serves it, runs this
 * spec against the installed Chrome and turns the videos into animated WebP clips.
 *
 * BIA_SHOWCASE_MEDIA   directory of the PNG screenshots (docs/media).
 * BIA_SHOWCASE_VIDEOS  directory of the raw clip videos (`<clip>.webm`) and their speed
 *                      marks (`<clip>.json`: waiting stretches are sped up in the clip).
 *
 * Every screenshot and several moments of every clip first check that no visible text
 * holds a local path or a user name; the media must still be inspected by eye.
 */

import { expect, test, type Browser, type Locator, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { startClean, waitForTiles } from './studio';

const ENABLED = process.env.BIA_E2E_SHOWCASE === '1';
const MEDIA = process.env.BIA_SHOWCASE_MEDIA ?? '';
const VIDEOS = process.env.BIA_SHOWCASE_VIDEOS ?? '';
const SIZE = { width: 1600, height: 1000 };
const IDR = 'idr:6001240';
const F1S =
  'zarr:https://allencell.s3.amazonaws.com/aics/nuc-morph-dataset/hipsc_fov_nuclei_timelapse_dataset/' +
  'hipsc_fov_nuclei_timelapse_data_used_for_analysis/pcna_dna_dye_fov_timelapse_dataset/20230414_01/raw.ome.zarr';
const F5_EXPERIMENT = 'BBBC013 FKHR-EGFP translocation';
const MCP_CLIENT = 'showcase-agent';

/** Local paths, user and machine names that must never appear in a frame. */
const PRIVATE = /[A-Za-z]:\\|\\Users\\|\/Users\/|\/home\/|clean-desk|AppData|Alex|oleksii|@gmail|token=/i;

test.skip(!ENABLED, 'showcase media only: set BIA_E2E_SHOWCASE=1 (scripts/make_showcase_media.py record)');
test.use({ viewport: SIZE, deviceScaleFactor: 1 });

interface RunItem {
  run_id: string;
  ref: string;
  status: string;
  engine?: string;
  object_count?: number | null;
  parent_run?: string | null;
  client?: string;
}

async function runs(page: Page): Promise<RunItem[]> {
  const response = await page.request.get('/api/runs?limit=500');
  expect(response.ok()).toBe(true);
  return ((await response.json()) as { items: RunItem[] }).items.filter((r) => r.status === 'succeeded');
}

/** Newest succeeded run of `ref` (optionally a root run, without a parent). */
async function runOf(page: Page, ref: string, root = false): Promise<RunItem> {
  const run = (await runs(page)).find((r) => r.ref === ref && (!root || !r.parent_run));
  expect(run, `a succeeded run of ${ref} exists (scripts/make_showcase_media.py prepare)`).toBeTruthy();
  return run as RunItem;
}

function open(ref: string, run: string, tab: string): string {
  return `/?${new URLSearchParams({ ref, run, tab }).toString()}`;
}

/** Fails when any visible text, input value or the address bar holds a local path or a name. */
async function assertPrivate(page: Page, height = SIZE.height): Promise<void> {
  const hits = await page.evaluate(([source, bottom]) => {
    const pattern = new RegExp(source as string, 'i');
    const found: string[] = [];
    const visible = (element: Element | null) => {
      if (!element) return false;
      const box = element.getBoundingClientRect();
      const style = getComputedStyle(element);
      return box.width > 0 && box.height > 0 && box.bottom > 0 && box.right > 0 && box.top < Math.min(innerHeight, bottom as number) && box.left < innerWidth && style.visibility !== 'hidden' && style.display !== 'none';
    };
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (pattern.test(node.textContent ?? '') && visible(node.parentElement)) found.push((node.textContent ?? '').trim().slice(0, 160));
    }
    for (const field of document.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>('input, textarea')) {
      if (pattern.test(field.value) && visible(field)) found.push(field.value.slice(0, 160));
    }
    return found;
  }, [PRIVATE.source, height] as const);
  expect(hits, 'no local path, user name or token is visible').toEqual([]);
}

/** A visible pointer for the videos (headless recordings show no cursor) and a click flash. */
async function showPointer(page: Page): Promise<void> {
  await page.addInitScript(() => {
    const install = () => {
      if (document.getElementById('showcase-pointer')) return;
      const dot = document.createElement('div');
      dot.id = 'showcase-pointer';
      dot.setAttribute('aria-hidden', 'true');
      Object.assign(dot.style, {
        position: 'fixed', left: '-100px', top: '-100px', width: '22px', height: '22px', margin: '-11px 0 0 -11px',
        borderRadius: '50%', border: '2px solid #ffffff', background: 'rgba(34, 211, 238, 0.35)',
        boxShadow: '0 0 0 1px rgba(0, 0, 0, 0.7)', pointerEvents: 'none', zIndex: '2147483647',
      });
      document.body.appendChild(dot);
      addEventListener('mousemove', (event) => {
        dot.style.left = `${event.clientX}px`;
        dot.style.top = `${event.clientY}px`;
      }, true);
      addEventListener('mousedown', () => { dot.style.background = 'rgba(236, 72, 153, 0.75)'; }, true);
      addEventListener('mouseup', () => { dot.style.background = 'rgba(34, 211, 238, 0.35)'; }, true);
    };
    if (document.body) install();
    else addEventListener('DOMContentLoaded', install);
  });
}

/** Moves the pointer smoothly to the centre of `target` (so the video shows where it goes). */
async function glide(page: Page, target: Locator, steps = 18): Promise<{ x: number; y: number }> {
  await target.scrollIntoViewIfNeeded();
  const box = await target.boundingBox();
  if (!box) throw new Error('target is not laid out');
  const point = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  await page.mouse.move(point.x, point.y, { steps });
  return point;
}

async function press(page: Page, target: Locator): Promise<void> {
  await glide(page, target);
  await page.waitForTimeout(250);
  await target.click();
}

/** Scrolls the page so that the `edge` of `target` sits at viewport row `y`. */
async function edgeAt(target: Locator, edge: 'top' | 'bottom', y: number): Promise<void> {
  await target.evaluate((element, [side, row]) => {
    const delta = element.getBoundingClientRect()[side as 'top' | 'bottom'] - (row as number);
    let box = element.parentElement;
    while (box && !(/(auto|scroll)/.test(getComputedStyle(box).overflowY) && box.scrollHeight > box.clientHeight)) box = box.parentElement;
    (box ?? document.scrollingElement ?? document.documentElement).scrollBy(0, delta);
  }, [edge, y] as const);
}

const bottomAt = (target: Locator, y: number) => edgeAt(target, 'bottom', y);

/** Screenshot of the top `height` pixels of the viewport (a lower panel can be left out). */
async function shot(page: Page, name: string, height = SIZE.height): Promise<void> {
  await page.mouse.move(SIZE.width - 2, 2);
  await page.waitForTimeout(600);
  await assertPrivate(page, height);
  mkdirSync(MEDIA || test.info().outputDir, { recursive: true });
  await page.screenshot({ path: join(MEDIA || test.info().outputDir, `${name}.png`), clip: { x: 0, y: 0, width: SIZE.width, height } });
}

/**
 * A recorded page of its own context, with speed marks: from each mark on, the video plays at
 * `speed` until the next mark, so waiting for a job can be sped up while the clicks stay real-time.
 */
class Clip {
  private started = Date.now();
  private readonly marks: { t: number; speed: number; label: string; fit?: number }[] = [];
  /** Optional crop of the clip to the part of the page the clip is about. */
  private crop: { x: number; y: number; width: number; height: number } | null = null;

  private constructor(readonly page: Page, private readonly name: string) {}

  static async start(browser: Browser, baseURL: string | undefined, name: string): Promise<Clip> {
    const context = await browser.newContext({
      baseURL,
      viewport: SIZE,
      deviceScaleFactor: 1,
      locale: 'en-US',
      timezoneId: 'UTC',
      colorScheme: 'dark',
      recordVideo: { dir: join(test.info().outputDir, 'video'), size: SIZE },
    });
    const page = await context.newPage();
    await startClean(page);
    await showPointer(page);
    return new Clip(page, name);
  }

  /** From now on play at `speed`; with `fit`, squeeze the stretch up to the next mark into `fit` seconds. */
  mark(label: string, speed = 1, fit?: number): void {
    this.marks.push({ t: (Date.now() - this.started) / 1000, speed, label, ...(fit ? { fit } : {}) });
  }

  /** Crops the clip to the union of the boxes of `targets` (full width, the rows they span). */
  async cropTo(...targets: Locator[]): Promise<void> {
    const boxes = (await Promise.all(targets.map((t) => t.boundingBox()))).filter((b) => b !== null);
    if (boxes.length === 0) return;
    const top = Math.max(0, Math.floor(Math.min(...boxes.map((b) => b.y)) - 4));
    const bottom = Math.min(SIZE.height, Math.ceil(Math.max(...boxes.map((b) => b.y + b.height)) + 4));
    this.crop = { x: 0, y: top - (top % 2), width: SIZE.width, height: bottom - top + ((bottom - top) % 2) };
  }

  /** Crops the clip to the viewport rows `top`..`bottom` (full width). */
  cropRows(top: number, bottom: number): void {
    this.crop = { x: 0, y: top - (top % 2), width: SIZE.width, height: bottom - top + ((bottom - top) % 2) };
  }

  /** The privacy check of the part of the page the clip keeps. */
  async check(): Promise<void> {
    await assertPrivate(this.page, this.crop ? this.crop.y + this.crop.height : SIZE.height);
  }

  async save(): Promise<void> {
    this.mark('end');
    const video = this.page.video();
    await this.page.context().close();
    if (!video || !VIDEOS) return;
    mkdirSync(VIDEOS, { recursive: true });
    await video.saveAs(join(VIDEOS, `${this.name}.webm`));
    writeFileSync(join(VIDEOS, `${this.name}.json`), JSON.stringify({ marks: this.marks, crop: this.crop }, null, 2));
  }
}

// ------------------------------------------------------------------------------------------
// Clips (raw videos; scripts/make_showcase_media.py convert makes the WebP clips)
// ------------------------------------------------------------------------------------------

test.describe('clips', () => {
  test('clip_quick_analysis', async ({ browser, baseURL }) => {
    test.setTimeout(900_000);
    const clip = await Clip.start(browser, baseURL, 'clip_quick_analysis');
    const { page } = clip;
    await page.goto('/?tab=home');
    const recent = page.getByRole('region', { name: 'Recent projects' });
    await expect(recent).toBeVisible({ timeout: 60_000 });
    const examples = recent.getByRole('button', { name: 'Examples' });
    if ((await examples.count()) > 0 && (await examples.getAttribute('aria-pressed')) !== 'true') await examples.click();
    const synthetic = page.getByRole('article', { name: 'Synthetic 6-well plate' });
    await expect(synthetic).toBeVisible();
    await page.waitForTimeout(800);
    clip.mark('open example');
    await clip.check();
    await press(page, synthetic.getByRole('button', { name: /^(Create and open|Open example)$/ }));
    await expect(page.getByRole('region', { name: 'Auto-detection' })).toContainText('6-well plate', { timeout: 60_000 });
    await glide(page, page.getByRole('region', { name: 'Auto-detection' }));
    await page.waitForTimeout(2500);
    await clip.check();
    await press(page, page.getByRole('button', { name: 'Confirm detection' }));
    await expect(page.getByRole('status').filter({ hasText: /saved at revision/ })).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(800);
    await press(page, page.getByRole('button', { name: 'Analyze whole experiment' }));
    const results = page.getByRole('region', { name: 'Results summary' });
    await expect(results).toBeVisible({ timeout: 60_000 });
    await results.scrollIntoViewIfNeeded();
    await page.waitForTimeout(1500);
    clip.mark('analysis runs', 12);
    await expect(results.getByRole('status').filter({ hasText: /6 of 6 fields complete, 0 failed/ })).toBeVisible({ timeout: 600_000 });
    clip.mark('results');
    await page.waitForTimeout(1500);
    await clip.check();
    await glide(page, results);
    await page.waitForTimeout(3000);
    await clip.save();
  });

  test('clip_deep_zoom', async ({ browser, baseURL }) => {
    test.setTimeout(600_000);
    const clip = await Clip.start(browser, baseURL, 'clip_deep_zoom');
    const { page } = clip;
    const run = await runOf(page, F1S, true);
    await page.goto(open(F1S, run.run_id, 'images'));
    await expect(page.getByRole('table', { name: 'Measurements preview' })).toBeVisible({ timeout: 90_000 });
    await waitForTiles(page);
    const canvas = page.getByRole('application', { name: /Image and labels/ });
    const box = await canvas.boundingBox();
    if (!box) throw new Error('viewer not laid out');
    await clip.cropTo(page.getByRole('region', { name: 'Image viewer' }), page.getByRole('button', { name: 'Labels', exact: true }));
    clip.mark('overview', 1.4);
    await clip.check();
    const target = { x: box.x + box.width * 0.42, y: box.y + box.height * 0.45 };
    await page.mouse.move(target.x, target.y, { steps: 20 });
    for (let step = 0; step < 6; step += 1) {
      await page.mouse.wheel(0, -240);
      await page.waitForTimeout(450);
    }
    await waitForTiles(page);
    await page.waitForTimeout(800);
    const labels = page.getByRole('button', { name: 'Labels', exact: true });
    const contours = page.getByRole('button', { name: 'Contours', exact: true });
    const centroids = page.getByRole('button', { name: 'Centroids', exact: true });
    await press(page, labels);
    await page.waitForTimeout(1200);
    await press(page, labels);
    await page.waitForTimeout(900);
    await press(page, contours);
    await page.waitForTimeout(900);
    await press(page, centroids);
    await page.waitForTimeout(1200);
    await page.mouse.move(target.x, target.y, { steps: 20 });
    await page.mouse.down();
    await page.mouse.move(target.x - 180, target.y - 90, { steps: 25 });
    await page.mouse.up();
    await waitForTiles(page);
    await page.waitForTimeout(800);
    await clip.check();
    for (let step = 0; step < 6; step += 1) {
      await page.mouse.wheel(0, 240);
      await page.waitForTimeout(350);
    }
    await waitForTiles(page);
    await page.waitForTimeout(1500);
    await clip.save();
  });

  test('clip_linked_views', async ({ browser, baseURL }) => {
    test.setTimeout(600_000);
    const clip = await Clip.start(browser, baseURL, 'clip_linked_views');
    const { page } = clip;
    const run = await runOf(page, F1S, true);
    await page.goto(open(F1S, run.run_id, 'measurements'));
    const table = page.getByRole('table', { name: 'Measurements of all matching objects' });
    await expect(table.getByRole('row').nth(1)).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1200);
    clip.mark('brush');
    await clip.check();
    const histogram = page.getByRole('img', { name: /^Histogram of area_um2/ });
    const hbox = await histogram.boundingBox();
    if (!hbox) throw new Error('histogram not laid out');
    const y = hbox.y + hbox.height * 0.5;
    await page.mouse.move(hbox.x + hbox.width * 0.62, y, { steps: 20 });
    await page.mouse.down();
    await page.mouse.move(hbox.x + hbox.width * 0.88, y, { steps: 30 });
    await page.mouse.up();
    await expect(page.getByRole('region', { name: 'Filter' }).locator('.fbuilder-preview code')).toContainText('area_um2 >= ');
    await page.waitForTimeout(1800);
    const firstRow = table.locator('[role="row"][data-index="0"]');
    await expect(firstRow).not.toHaveAttribute('aria-busy', 'true');
    await press(page, firstRow);
    await page.waitForTimeout(1200);
    await clip.check();
    await press(page, page.getByRole('button', { name: 'Show in viewer' }));
    await expect(page.getByRole('tab', { name: 'Images' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('heading', { name: /^Selected object #\d+/ })).toBeVisible({ timeout: 30_000 });
    await waitForTiles(page);
    await page.waitForTimeout(2500);
    await clip.check();
    await clip.save();
  });

  test('clip_plate_statistics', async ({ browser, baseURL }) => {
    test.setTimeout(600_000);
    const clip = await Clip.start(browser, baseURL, 'clip_plate_statistics');
    const { page } = clip;
    await page.goto('/?tab=experiment');
    const project = page.getByRole('combobox', { name: 'Project' });
    await expect(project).toBeVisible({ timeout: 60_000 });
    const option = project.locator('option', { hasText: F5_EXPERIMENT }).first();
    await project.selectOption({ label: (await option.textContent()) ?? '' });
    const stats = page.getByRole('group', { name: 'Statistics' });
    await expect(stats.getByRole('table')).toBeVisible({ timeout: 120_000 });
    await page.waitForTimeout(1500);
    clip.mark('plate');
    await clip.check();
    const plate = page.getByRole('grid', { name: /^Plate map/ });
    await glide(page, plate);
    for (const well of ['A01', 'B06', 'C12', 'E03', 'G09']) {
      await glide(page, plate.getByRole('button', { name: new RegExp(`^${well},`) }), 10);
      await page.waitForTimeout(500);
    }
    const heatmap = page.getByRole('region', { name: 'Per-well heatmap' });
    await heatmap.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await page.waitForTimeout(1200);
    await glide(page, heatmap);
    await page.waitForTimeout(1500);
    await glide(page, stats.getByRole('table'));
    await page.waitForTimeout(1500);
    await clip.check();
    const test_ = page.getByLabel('Test', { exact: true });
    await press(page, test_);
    await test_.selectOption('welch_games_howell');
    await page.waitForTimeout(2500);
    await test_.selectOption('kruskal_dunn');
    await page.waitForTimeout(1500);
    const dose = page.getByRole('region', { name: 'Results by condition' }).getByRole('img', { name: 'Dose–response' });
    await dose.evaluate((element) => element.scrollIntoView({ block: 'center' }));
    await glide(page, dose);
    await page.waitForTimeout(2500);
    await clip.check();
    await clip.save();
  });

  test('clip_teach_model', async ({ browser, baseURL }) => {
    test.setTimeout(3_600_000);
    const clip = await Clip.start(browser, baseURL, 'clip_teach_model');
    const { page } = clip;
    // The Compute card under the classifier names the local worker interpreter: the clip keeps the
    // rows above BOTTOM and every scroll keeps the lineage/compute row below them.
    const BOTTOM = 840;
    clip.cropRows(0, BOTTOM);
    const lower = page.getByRole('region', { name: 'Model lineage' });
    const anchor = async (target: Locator) => {
      await bottomAt(target, BOTTOM - 6);
      await page.waitForTimeout(300);
      expect((await lower.boundingBox())?.y ?? SIZE.height, 'the compute card stays out of the clip').toBeGreaterThanOrEqual(BOTTOM);
      await clip.check();
    };
    await page.goto('/?tab=training');
    const teach = page.getByRole('region', { name: 'Teach the model' });
    await expect(teach).toContainText(/\d+ corrected images/, { timeout: 60_000 });
    await page.waitForTimeout(1200);
    clip.mark('teach');
    await anchor(page.getByRole('region', { name: 'Training run' }));
    const epochs = teach.getByRole('spinbutton', { name: 'Epochs' });
    await press(page, epochs);
    await epochs.fill(process.env.BIA_SHOWCASE_EPOCHS ?? '40');
    await press(page, teach.getByRole('button', { name: 'Teach the model' }));
    // The worker process takes a while to start: sped up.
    clip.mark('starting', 8);
    const run = page.getByRole('region', { name: 'Training run' });
    await expect(run.getByText('Running', { exact: true })).toBeVisible({ timeout: 180_000 });
    await anchor(run);
    // However long the CPU run takes, the clip shows it in about 6 seconds.
    clip.mark('training', 8, 6);
    const jobs = await (await page.request.get('/api/training?limit=1')).json();
    const id = (jobs as { training_id: string }[])[0]?.training_id as string;
    await expect
      .poll(async () => ((await (await page.request.get(`/api/training/${id}`)).json()) as { state: string }).state, { timeout: 3_300_000, intervals: [2000] })
      .toMatch(/succeeded|stopped|failed/);
    const job = (await (await page.request.get(`/api/training/${id}`)).json()) as { state: string; version: string };
    expect(job.state).toBe('succeeded');
    clip.mark('compare');
    await page.waitForTimeout(1500);
    await clip.check();
    const registry = page.getByRole('region', { name: 'Model registry' });
    await anchor(registry);
    await press(page, registry.getByRole('radio', { name: `Select version ${job.version}` }));
    const compare = page.getByRole('region', { name: `Compare ${job.version} with the model it was trained from` });
    await expect(compare.getByRole('img', { name: /^F1 against IoU threshold/ })).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(800);
    await anchor(compare);
    await page.waitForTimeout(2500);
    const promote = compare.getByRole('button', { name: 'Promote to production' });
    if ((await promote.getAttribute('aria-disabled')) !== 'true') {
      await press(page, promote);
      await page.waitForTimeout(1500);
      await anchor(registry);
      await page.waitForTimeout(1500);
      await press(page, registry.getByRole('button', { name: 'Roll back' }));
    } else {
      await glide(page, promote);
      await page.waitForTimeout(2500);
      await press(page, compare.getByRole('button', { name: 'Reject' }));
      await page.waitForTimeout(800);
      await anchor(registry);
    }
    await page.waitForTimeout(2500);
    await anchor(registry);
    await clip.save();
  });

  test('clip_mcp_agent', async ({ browser, baseURL }) => {
    test.setTimeout(900_000);
    const clip = await Clip.start(browser, baseURL, 'clip_mcp_agent');
    const { page } = clip;
    await page.goto('/?tab=mcp');
    await expect(page.getByRole('heading', { name: 'MCP call log' })).toBeVisible({ timeout: 60_000 });
    // The Security & limits panel at the bottom names the local data root: the clip shows the rows above it.
    await clip.cropTo(page.getByRole('region', { name: 'MCP call log' }), page.getByRole('region', { name: 'Tool call inspector' }));
    await page.waitForTimeout(1500);
    clip.mark('agent calls');
    await clip.check();
    const mcp = new McpClient(page);
    await mcp.initialize();
    await page.waitForTimeout(1500);
    await mcp.call('inspect_image', { ref: IDR });
    await page.waitForTimeout(1500);
    const started = (await mcp.call('segment', { ref: IDR, channel: 1, engine: 'cellpose' })) as { job_id: string; run_id: string };
    await page.waitForTimeout(1500);
    clip.mark('agent waits', 10);
    for (let attempt = 0; attempt < 20; attempt += 1) {
      const job = (await mcp.call('job', { job_id: started.job_id, action: 'wait', timeout_s: 30 })) as { state: string };
      if (['succeeded', 'failed', 'cancelled'].includes(job.state)) break;
    }
    clip.mark('agent reads');
    await page.waitForTimeout(800);
    await mcp.call('measurements', { run_id: started.run_id, filter: 'area_um2 > 60', sort: 'area_um2', descending: true, limit: 5 });
    await page.waitForTimeout(1500);
    const log = page.getByRole('region', { name: 'MCP call log' });
    await press(page, log.getByRole('row').filter({ hasText: 'segment' }).filter({ hasText: MCP_CLIENT }).first());
    await page.waitForTimeout(2200);
    await press(page, log.getByRole('row').filter({ hasText: 'measurements' }).filter({ hasText: MCP_CLIENT }).first());
    await page.waitForTimeout(3000);
    await clip.check();
    await clip.save();
  });

  test('clip_reproduce', async ({ browser, baseURL }) => {
    test.setTimeout(900_000);
    const clip = await Clip.start(browser, baseURL, 'clip_reproduce');
    const { page } = clip;
    const agentRun = (await runs(page)).find((r) => r.ref === IDR && (r.client ?? '').includes(MCP_CLIENT)) ?? (await runOf(page, IDR));
    await page.goto(open(IDR, agentRun.run_id, 'runs'));
    const history = page.getByRole('region', { name: 'Run history' });
    await expect(history.getByRole('table')).toBeVisible({ timeout: 60_000 });
    await page.waitForTimeout(1200);
    clip.mark('select');
    await clip.check();
    await press(page, history.getByRole('button', { name: agentRun.run_id, exact: true }));
    await page.waitForTimeout(1500);
    const repro = page.getByRole('region', { name: 'Reproducibility check' });
    await glide(page, repro);
    await page.waitForTimeout(800);
    await press(page, repro.getByRole('button', { name: 'Reproduce', exact: true }));
    await page.waitForTimeout(1000);
    clip.mark('reproduce runs', 10);
    await expect(repro).toContainText(/labels sha256 (identical|differ)/, { timeout: 300_000 });
    clip.mark('identical');
    await expect(repro).toContainText('labels sha256 identical');
    await glide(page, repro);
    await page.waitForTimeout(3500);
    await clip.check();
    await clip.save();
  });
});

// ------------------------------------------------------------------------------------------
// Screenshots (after the clips, so the registry, the MCP log and the runs they made are shown)
// ------------------------------------------------------------------------------------------

test.describe('screenshots', () => {
  test('home', async ({ page }) => {
    await startClean(page);
    await page.goto('/?tab=home');
    await expect(page.getByRole('region', { name: 'Recent projects' }).getByRole('table')).toBeVisible({ timeout: 60_000 });
    const plate = page.getByRole('region', { name: 'Recent projects' }).getByRole('button', { name: 'Examples' });
    await plate.click();
    const detected = page.waitForResponse((r) => r.url().endsWith('/api/quick/detect'));
    await page.getByRole('article', { name: 'BBBC013 drug plate' }).getByRole('button', { name: 'Open example' }).click();
    expect((await detected).ok()).toBe(true);
    await expect(page.getByRole('region', { name: 'Auto-detection' })).toContainText('96-well plate');
    await shot(page, 'home');
  });

  test('images', async ({ page }) => {
    await startClean(page);
    const run = await runOf(page, IDR);
    await page.goto(open(IDR, run.run_id, 'images'));
    await expect(page.getByRole('table', { name: 'Measurements preview' })).toBeVisible({ timeout: 90_000 });
    await waitForTiles(page);
    await waitForTiles(page);
    await shot(page, 'images');
  });

  test('segmentation', async ({ page }) => {
    await startClean(page);
    const child = (await runs(page)).find((r) => r.ref === F1S && r.parent_run);
    expect(child, 'the F1-S parameter child exists').toBeTruthy();
    await page.goto(open(F1S, (child as RunItem).run_id, 'segmentation'));
    const compare = page.getByRole('region', { name: 'Compare runs' });
    await expect(compare).toBeVisible({ timeout: 60_000 });
    await compare.scrollIntoViewIfNeeded();
    await page.waitForTimeout(4000);
    await edgeAt(compare, 'top', 118);
    await page.waitForTimeout(2000);
    await shot(page, 'segmentation');
  });

  test('measurements', async ({ page }) => {
    await startClean(page);
    const run = await runOf(page, F1S, true);
    await page.goto(open(F1S, run.run_id, 'measurements'));
    const filter = page.getByRole('region', { name: 'Filter' });
    await expect(filter).toBeVisible({ timeout: 60_000 });
    await filter.getByRole('button', { name: 'Add condition' }).click();
    await filter.getByLabel('Column of condition 1').selectOption('area_um2');
    await filter.getByLabel('Operator of condition 1').selectOption('>');
    await filter.getByLabel('Value of condition 1').fill('150');
    await filter.getByRole('button', { name: 'Add condition' }).click();
    await filter.getByLabel('Column of condition 2').selectOption('solidity');
    await filter.getByLabel('Operator of condition 2').selectOption('>');
    await filter.getByLabel('Value of condition 2').fill('0.97');
    await filter.getByRole('button', { name: 'Apply', exact: true }).click();
    await page.getByRole('table', { name: 'Measurements of all matching objects' }).locator('[role="row"][data-index="2"]').click();
    await page.waitForTimeout(2500);
    await shot(page, 'measurements');
  });

  test('experiment', async ({ page }) => {
    await startClean(page);
    await page.goto('/?tab=experiment');
    const project = page.getByRole('combobox', { name: 'Project' });
    await expect(project).toBeVisible({ timeout: 60_000 });
    const option = project.locator('option', { hasText: F5_EXPERIMENT }).first();
    await project.selectOption({ label: (await option.textContent()) ?? '' });
    await expect(page.getByRole('group', { name: 'Statistics' }).getByRole('table')).toBeVisible({ timeout: 120_000 });
    await edgeAt(page.getByRole('region', { name: 'Statistics' }), 'top', 118);
    await page.waitForTimeout(3000);
    await shot(page, 'experiment');
  });

  test('training', async ({ page }) => {
    await startClean(page);
    await page.goto('/?tab=training');
    const registry = page.getByRole('region', { name: 'Model registry' });
    await expect(registry).toBeVisible({ timeout: 60_000 });
    // Select the newest trained version so the comparison panel shows its curves.
    const versions = registry.getByRole('radio', { name: /^Select version / });
    if ((await versions.count()) > 1) await versions.last().click();
    await page.waitForTimeout(1500);
    // The Compute card under the classifier names the local worker interpreter: keep it below the frame.
    await bottomAt(registry, SIZE.height - 6);
    await page.waitForTimeout(2000);
    expect((await page.getByRole('region', { name: 'Model lineage' }).boundingBox())?.y ?? SIZE.height).toBeGreaterThanOrEqual(SIZE.height);
    await shot(page, 'training');
  });

  test('provenance', async ({ page }) => {
    await startClean(page);
    const child = (await runs(page)).find((r) => r.ref === F1S && r.parent_run) as RunItem;
    await page.goto(open(F1S, child.run_id, 'runs'));
    const history = page.getByRole('region', { name: 'Run history' });
    await expect(history.getByRole('table')).toBeVisible({ timeout: 60_000 });
    await history.getByRole('button', { name: child.run_id, exact: true }).click();
    await expect(page.getByRole('region', { name: /Manifest diff/ })).toContainText('diameter', { timeout: 30_000 });
    await page.waitForTimeout(2000);
    await shot(page, 'provenance');
  });

  test('evaluation', async ({ page }) => {
    await startClean(page);
    await page.goto('/?tab=evaluation');
    const metrics = page.getByRole('region', { name: 'Metrics at IoU 0.5' });
    await expect(metrics.getByRole('table')).toBeVisible({ timeout: 60_000 });
    const heatmap = page.getByRole('region', { name: /Per-image F1-score/ });
    await heatmap.getByRole('button', { name: /^Cellpose on / }).first().click();
    await page.waitForTimeout(2500);
    await shot(page, 'evaluation');
  });

  test('mcp-console', async ({ page }) => {
    await startClean(page);
    await page.goto('/?tab=mcp');
    await expect(page.getByRole('heading', { name: 'MCP call log' })).toBeVisible({ timeout: 60_000 });
    const segmentCall = page.getByRole('region', { name: 'MCP call log' }).getByRole('row').filter({ hasText: 'segment' }).filter({ hasText: MCP_CLIENT }).first();
    if (await segmentCall.count()) await segmentCall.click();
    await page.waitForTimeout(2500);
    // The Security & limits panel below names the local data root and run store: left out.
    const security = await page.getByRole('region', { name: 'Security & limits' }).boundingBox();
    await shot(page, 'mcp_console', Math.min(SIZE.height, Math.floor(security?.y ?? SIZE.height) - 6));
  });
});

/** A minimal streamable-HTTP MCP client, so the clip shows a real external agent's calls. */
class McpClient {
  private session: string | null = null;
  private id = 0;

  constructor(private readonly page: Page) {}

  private async post(body: Record<string, unknown>): Promise<unknown> {
    const headers: Record<string, string> = { 'content-type': 'application/json', accept: 'application/json, text/event-stream' };
    if (this.session) headers['mcp-session-id'] = this.session;
    const response = await this.page.request.post('/mcp', { headers, data: body, timeout: 300_000 });
    expect(response.ok(), await response.text()).toBe(true);
    this.session = response.headers()['mcp-session-id'] ?? this.session;
    const text = await response.text();
    if (!text) return null;
    const payload = text.includes('data:')
      ? text.split('\n').filter((line) => line.startsWith('data:')).map((line) => line.slice(5).trim()).at(-1) ?? ''
      : text;
    return JSON.parse(payload);
  }

  async initialize(): Promise<void> {
    await this.post({ jsonrpc: '2.0', id: ++this.id, method: 'initialize', params: { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: MCP_CLIENT, version: '0.1.0' } } });
    await this.post({ jsonrpc: '2.0', method: 'notifications/initialized' });
  }

  async call(name: string, args: Record<string, unknown>): Promise<unknown> {
    const reply = (await this.post({ jsonrpc: '2.0', id: ++this.id, method: 'tools/call', params: { name, arguments: args } })) as {
      result?: { isError?: boolean; structuredContent?: unknown; content?: { type: string; text?: string }[] };
    };
    const result = reply.result;
    expect(result?.isError, JSON.stringify(result)).not.toBe(true);
    if (result?.structuredContent) return result.structuredContent;
    const text = result?.content?.find((c) => c.type === 'text')?.text ?? 'null';
    return JSON.parse(text);
  }
}

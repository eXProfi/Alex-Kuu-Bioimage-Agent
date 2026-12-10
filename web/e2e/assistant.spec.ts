/**
 * Built-in assistant and MCP Console (task_0009, W3): a question and the
 * "over-split, try diameter 25" follow-up asked in the Studio, answered through
 * the product MCP tools by the configured local model; the tool-call cards, the
 * citation chips (CSV filter → Measurements-tab filter, child run), the
 * Inspect jump to the Tool call inspector, every MCP Console panel, a keyboard
 * walk of the question input and the inspector, and axe-core on both tabs.
 * Screenshots at 1920 × 1080 go to the Playwright output directory
 * (`assistant-conversation.png`, `assistant-follow-up.png`, `mcp-console.png`,
 * `mcp-console-full.png`).
 *
 * The server must run with a provider (BIA_AGENT_PROVIDER=ollama,
 * BIA_AGENT_MODEL=<a tool-calling model>) and hold F2 (`bia demo-data`), with no
 * runs of that image yet: the conversation starts with overview, whose recent
 * runs a small local model may answer from instead of segmenting again.
 *
 * BIA_E2E_ASSISTANT_REF  image to ask about (default file:demo/f2_synthetic.ome.tif).
 */

import { expect, type Page, test } from '@playwright/test';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { seriousViolations, startClean } from './studio';

const REF = process.env.BIA_E2E_ASSISTANT_REF ?? 'file:demo/f2_synthetic.ome.tif';
const QUESTION = `How many nuclei larger than 30 µm² are in ${REF}?`;
const FOLLOW_UP = 'Objects look over-split, try diameter 25';
const ANSWER_TIMEOUT = 300_000;

interface TestInfoLike {
  project: { outputDir: string };
  attach: (name: string, options: { body: Buffer; contentType: string }) => Promise<void>;
}

/** Screenshot at 1920 × 1080; `fullPage` adds the regions below the fold (the MCP Console is taller). */
async function capture(page: Page, testInfo: TestInfoLike, name: string, fullPage = false): Promise<void> {
  await page.mouse.move(0, 0);
  const png = await page.screenshot({ path: join(testInfo.project.outputDir, `${name}.png`), fullPage });
  await testInfo.attach(name, { body: png, contentType: 'image/png' });
}

function record(testInfo: TestInfoLike, name: string, data: unknown): void {
  writeFileSync(join(testInfo.project.outputDir, `${name}.json`), JSON.stringify(data, null, 2));
}

/** Accessible names of the next `count` Tab stops after the focused element. */
async function tabWalk(page: Page, count: number): Promise<string[]> {
  const names: string[] = [];
  for (let i = 0; i < count; i += 1) {
    await page.keyboard.press('Tab');
    names.push(
      await page.evaluate(() => {
        const el = document.activeElement as HTMLElement | null;
        if (!el) return '';
        const labelled = el.getAttribute('aria-labelledby');
        const first = labelled?.split(' ')[0];
        const byId = first ? document.getElementById(first)?.textContent : null;
        const label = el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement ? el.labels?.[0]?.textContent : null;
        return (el.getAttribute('aria-label') ?? byId ?? label ?? el.textContent ?? '').trim().replace(/\s+/g, ' ');
      }),
    );
  }
  return names;
}

async function ask(page: Page, text: string, turn: number): Promise<void> {
  const input = page.getByRole('textbox', { name: 'Question for the assistant' });
  await input.click();
  await input.fill(text);
  await page.keyboard.press('Enter'); // Enter sends
  const agent = page.locator('.msg-agent').nth(turn - 1);
  await expect(agent.locator('.answer-text')).toContainText('Sources:', { timeout: ANSWER_TIMEOUT });
  await expect(page.locator('.msg-agent .working')).toHaveCount(0);
}

test('assistant answers through MCP tools with citations; MCP Console shows every region', async ({ page }, testInfo) => {
  test.setTimeout(900_000);
  await startClean(page);
  await page.goto('/');

  const status = await (await page.request.get('/api/assistant', { headers: { 'X-BIA-Client': 'studio' } })).json();
  expect(status.configured, 'start the server with BIA_AGENT_PROVIDER and BIA_AGENT_MODEL').toBe(true);
  expect(status.connected).toBe(true);

  await page.getByRole('tab', { name: 'Assistant' }).click();
  await expect(page.getByRole('region', { name: 'Conversation' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Session' })).toContainText(status.model);

  // Keyboard walk: the question input and Send are reachable and labelled.
  await page.getByRole('region', { name: 'Conversation' }).getByRole('heading').click();
  const conversationStops = await tabWalk(page, 12);
  expect(conversationStops).toContain('Question for the assistant');
  expect(conversationStops).toContain('Send question');

  // Turn 1: the question.
  await ask(page, QUESTION, 1);
  const first = page.locator('.msg-agent').nth(0);
  const tools1 = await first.locator('.tool-card-name strong').allTextContents();
  expect(tools1[0]).toBe('overview'); // the loop starts every conversation with overview
  expect(tools1).toEqual(expect.arrayContaining(['overview', 'segment', 'job', 'measurements']));
  const filterChip = first.getByRole('button', { name: /CSV filter/ }).first();
  await expect(filterChip).toBeVisible();
  const answer1 = (await first.locator('.answer-text').textContent()) ?? '';
  const run1 = /run_id=(run_\d{8}T\d{6}Z_[0-9a-f]{8})/.exec(answer1)?.[1];
  expect(run1, answer1).toBeTruthy();
  await expect(first.locator('.cite-chip.unmeasured')).toHaveCount(0);
  await capture(page, testInfo, 'assistant-conversation');

  // Turn 2: the follow-up creates a child run (child chip, lineage).
  await ask(page, FOLLOW_UP, 2);
  const second = page.locator('.msg-agent').nth(1);
  const segmentArgs = await page.request.get(`/api/assistant/conversations/${await conversationId(page)}`, { headers: { 'X-BIA-Client': 'studio' } });
  const conversation = await segmentArgs.json();
  const followCards = conversation.turns[1].tool_calls as Array<{ tool: string; arguments: Record<string, unknown>; result: Record<string, unknown> | null }>;
  const segment = followCards.find((c) => c.tool === 'segment');
  expect(segment?.arguments.parent_run).toBe(run1);
  expect(segment?.arguments.diameter_px).toBe(25);
  const child = String(segment?.result?.run_id ?? '');
  await expect(second.locator('.child-chip')).toContainText(child);
  const lineage = await (await page.request.get(`/api/runs/${child}/lineage`, { headers: { 'X-BIA-Client': 'studio' } })).json();
  expect(lineage.edges).toEqual(expect.arrayContaining([expect.objectContaining({ parent: run1, child })]));
  await capture(page, testInfo, 'assistant-follow-up');
  record(testInfo, 'assistant-conversation', {
    conversation_id: conversation.conversation_id,
    model: conversation.model,
    turns: conversation.turns.map((t: { question: string; answer: string; tool_calls: Array<{ tool: string; call_id: string; response_bytes: number }>; citations: unknown[]; numbers: unknown[]; checks: string[] }) => ({
      question: t.question,
      answer: t.answer,
      tools: t.tool_calls.map((c) => [c.tool, c.call_id, c.response_bytes]),
      citations: t.citations,
      numbers: t.numbers,
      checks: t.checks,
    })),
    lineage_edges: lineage.edges,
  });

  // axe on the Assistant tab with both answers shown.
  expect(await seriousViolations(page)).toEqual([]);

  // The CSV filter chip applies the filter to the Measurements tab of that run.
  await filterChip.click();
  await expect(page.getByRole('tab', { name: 'Measurements' })).toHaveAttribute('aria-selected', 'true');
  await page.getByRole('group', { name: 'Filter editor' }).getByRole('button', { name: 'Text' }).click();
  await expect(page.getByRole('textbox', { name: 'Filter text (bia.filter/1)' })).toHaveValue(/area_um2\s*>\s*30/);

  // Inspect on the measurements card opens the MCP Console inspector on that call.
  await page.getByRole('tab', { name: 'Assistant' }).click();
  const measurementsCard = page.locator('.msg-agent').nth(0).locator('.tool-card', { hasText: 'measurements' }).last();
  await measurementsCard.locator('.tool-card-head').click();
  await measurementsCard.getByRole('button', { name: 'Inspect' }).click();
  await expect(page.getByRole('tab', { name: 'MCP Console' })).toHaveAttribute('aria-selected', 'true');
  const inspector = page.getByRole('region', { name: 'Tool call inspector' });
  await expect(inspector.getByLabel('Request JSON')).toContainText('"measurements"');
  await expect(inspector.getByLabel('Response JSON')).toContainText('"matched": ');
  await expect(inspector).toContainText('/ 16,384 budget');

  // Every MCP Console region is present and filled from live data.
  await expect(page.getByRole('region', { name: 'Cold start receipt' })).toContainText('tools/list', { timeout: 30_000 });
  await expect(page.getByRole('region', { name: 'Connected clients' })).toContainText('studio-assistant');
  await expect(page.getByRole('region', { name: 'Errors & recovery' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Security & limits' })).toContainText('allencell.s3.amazonaws.com');
  await expect(page.getByRole('region', { name: 'Byte budget per response' })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Transcript export' }).getByRole('link', { name: /Markdown/ })).toBeVisible();

  // Keyboard walk of the inspector: the call selector and both JSON blocks take focus.
  await inspector.getByRole('heading').click();
  const inspectorStops = await tabWalk(page, 6);
  expect(inspectorStops).toEqual(expect.arrayContaining(['Call to inspect', 'Request JSON', 'Response JSON']));
  await capture(page, testInfo, 'mcp-console');
  await capture(page, testInfo, 'mcp-console-full', true);
  expect(await seriousViolations(page)).toEqual([]);
});

async function conversationId(page: Page): Promise<string> {
  return page.evaluate(() => {
    const raw = localStorage.getItem('bia.studio.v1');
    return raw ? (JSON.parse(raw).state.conversationId as string) : '';
  });
}

test('without a provider the question input is disabled with the hint and the MCP Console still works', async ({ page }, testInfo) => {
  await startClean(page);
  await page.goto('/');
  const status = await (await page.request.get('/api/assistant', { headers: { 'X-BIA-Client': 'studio' } })).json();
  test.skip(status.configured === true, 'this server has a provider; start one without BIA_AGENT_PROVIDER');

  await page.getByRole('tab', { name: 'Assistant' }).click();
  const input = page.getByRole('textbox', { name: 'Question for the assistant' });
  await expect(input).toHaveAttribute('aria-disabled', 'true');
  await expect(page.getByRole('region', { name: 'Conversation' })).toContainText('BIA_AGENT_PROVIDER');
  await input.focus(); // aria-disabled stays focusable, so the hint can be read
  await expect(input).toBeFocused();
  await page.keyboard.type('How many nuclei?');
  await expect(input).toHaveValue('');
  await page.keyboard.press('Enter');
  await expect(page.locator('.msg-user')).toHaveCount(0); // nothing is sent
  await capture(page, testInfo, 'assistant-no-provider');
  expect(await seriousViolations(page)).toEqual([]);

  await page.getByRole('tab', { name: 'MCP Console' }).click();
  await expect(page.getByRole('region', { name: 'Cold start receipt' })).toContainText('tools/list', { timeout: 30_000 });
  await expect(page.getByRole('region', { name: 'Security & limits' })).toContainText('Allow-listed hosts');
  await expect(page.getByRole('region', { name: 'Tool call inspector' }).getByLabel('Response JSON')).toBeVisible();
  await capture(page, testInfo, 'mcp-console-no-provider');
});

import { describe, expect, it } from 'vitest';
import type { AssistantTurn, McpBudgets, McpCallRecord, ToolCallCard } from '../api/types';
import { answerSegments, budgetAxis, budgetFor, cardSummary, checkKind, childRun, errorRows, lastCallBySession, prettyJson, prettyMcpJson } from './assistant';

const BUDGETS: McpBudgets = { initialize: 2048, tools_list: 8192, overview: 4096, inspect_image: 8192, result: 16384, overlay_png: 524288 };

function card(partial: Partial<ToolCallCard>): ToolCallCard {
  return { index: 1, tool: 'measurements', arguments: {}, state: 'ok', request_bytes: 100, response_bytes: 3212, latency_ms: 38, ...partial };
}

function call(partial: Partial<McpCallRecord>): McpCallRecord {
  return {
    call_id: 'c',
    ts: '2026-12-10T10:00:00Z',
    client: 'studio-assistant/0.1.0',
    transport: 'in-process',
    session_id: 's1',
    method: 'tools/call',
    tool: 'inspect_image',
    request_bytes: 120,
    response_bytes: 300,
    latency_ms: 4,
    ok: true,
    ...partial,
  };
}

describe('answerSegments', () => {
  it('marks only ungrounded numbers at the server offsets', () => {
    const answer = '25 of 36 nuclei (69%).';
    const segments = answerSegments(answer, [
      { text: '25', start: 0, end: 2, grounded: true },
      { text: '36', start: 6, end: 8, grounded: true },
      { text: '69', start: 17, end: 19, grounded: false },
    ]);
    expect(segments).toEqual([{ text: '25 of 36 nuclei (' }, { text: '69', mark: 'ungrounded' }, { text: '%).' }]);
  });

  it('marks the user\'s numbers and the numbers of an uncited answer distinctly', () => {
    const answer = 'Mean 47.3, 25 larger.';
    const segments = answerSegments(answer, [
      { text: '47.3', start: 5, end: 9, grounded: false, in_question: true, cited: false },
      { text: '25', start: 11, end: 13, grounded: true, cited: false },
    ]);
    expect(segments).toEqual([
      { text: 'Mean ' },
      { text: '47.3', mark: 'question' },
      { text: ', ' },
      { text: '25', mark: 'uncited' },
      { text: ' larger.' },
    ]);
  });

  it('keeps text without numbers whole and ignores offsets outside the text', () => {
    expect(answerSegments('No objects.', [{ text: '9', start: 40, end: 41, grounded: false }])).toEqual([{ text: 'No objects.' }]);
    expect(answerSegments('', [])).toEqual([{ text: '' }]);
  });
});

describe('cardSummary', () => {
  it('summarises measurements, jobs and errors', () => {
    expect(cardSummary(card({ result: { matched: 25, total: 36, filter: 'area_um2 > 30' } }))).toEqual({
      key: 'assistant.summary.measurements',
      params: { matched: '25', total: '36', filter: 'area_um2 > 30' },
    });
    expect(cardSummary(card({ tool: 'job', result: { state: 'succeeded', stage: 'write', object_count: 36 } }))?.key).toBe('assistant.summary.jobObjects');
    expect(cardSummary(card({ tool: 'job', result: { state: 'running', stage: 'segment' } }))?.key).toBe('assistant.summary.job');
    expect(
      cardSummary(card({ tool: 'inspect_image', state: 'error', error: { code: 'SOURCE_FORBIDDEN', message: 'Host example.org is not allowed.' } })),
    ).toEqual({ key: 'assistant.summary.error', params: { code: 'SOURCE_FORBIDDEN', message: 'Host example.org is not allowed.' } });
    expect(cardSummary(card({ state: 'running' }))).toBeNull();
  });
});

describe('childRun', () => {
  it('finds the run a segment call created with parent_run', () => {
    const turn = {
      tool_calls: [
        card({ tool: 'segment', arguments: { ref: 'file:a.tif', parent_run: 'run_A', diameter_px: 25 }, result: { run_id: 'run_B', job_id: 'job_1' } }),
      ],
    } as unknown as AssistantTurn;
    expect(childRun(turn)).toEqual({ runId: 'run_B', parent: 'run_A' });
    expect(childRun({ tool_calls: [card({ tool: 'segment', arguments: { ref: 'x' }, result: { run_id: 'r' } })] } as unknown as AssistantTurn)).toBeNull();
  });
});

describe('budgetFor', () => {
  it('uses the per-method budgets of the specification', () => {
    expect(budgetFor({ method: 'initialize' }, BUDGETS)).toBe(2048);
    expect(budgetFor({ method: 'tools/list' }, BUDGETS)).toBe(8192);
    expect(budgetFor({ method: 'tools/call', tool: 'overview' }, BUDGETS)).toBe(4096);
    expect(budgetFor({ method: 'tools/call', tool: 'measurements' }, BUDGETS)).toBe(16384);
  });

  it('gives resource reads no wire budget (the overlay budget applies to PNG bytes before base64)', () => {
    expect(budgetFor({ method: 'resources/read' }, BUDGETS)).toBeNull();
  });
});

describe('budgetAxis', () => {
  it('puts the 16 KB budget on an even tick and grows in 1-2-5 steps', () => {
    expect(budgetAxis(3.3)).toEqual({ min: 0, max: 20, interval: 4 });
    expect(budgetAxis(20)).toEqual({ min: 0, max: 20, interval: 4 });
    expect(budgetAxis(78.9)).toEqual({ min: 0, max: 80, interval: 20 });
    expect(budgetAxis(530)).toEqual({ min: 0, max: 600, interval: 200 });
  });
});

describe('checkKind', () => {
  it('names what a note sent back to the model asked for', () => {
    expect(checkKind('Check: your answer cites filter=area_um2 > 30 on run_x, but no measurements call applied that filter')).toBe('unmeasured');
    expect(checkKind('Check: your answer states numbers but has no Sources line. Answer again')).toBe('sources');
    expect(checkKind('Your last reply had no answer text. Answer now in text')).toBe('again');
  });
});

describe('errorRows and lastCallBySession', () => {
  it('groups failures by code and message with the newest first', () => {
    const rows = errorRows([
      call({ call_id: 'a', ok: false, error_code: 'SOURCE_FORBIDDEN', error_message: 'Host x', recovery: 'Use idr:', ts: '2026-12-10T10:00:01Z' }),
      call({ call_id: 'b', ok: false, error_code: 'SOURCE_FORBIDDEN', error_message: 'Host x', recovery: 'Use idr:', ts: '2026-12-10T10:00:03Z' }),
      call({ call_id: 'c', ok: false, error_code: 'BUSY', error_message: 'Queue full', ts: '2026-12-10T10:00:02Z' }),
      call({ call_id: 'd' }),
    ]);
    expect(rows.map((r) => [r.code, r.count])).toEqual([
      ['SOURCE_FORBIDDEN', 2],
      ['BUSY', 1],
    ]);
    expect(rows[0]?.recovery).toBe('Use idr:');
  });

  it('keeps the newest call per session', () => {
    const last = lastCallBySession([
      call({ call_id: 'a', ts: '2026-12-10T10:00:01Z' }),
      call({ call_id: 'b', ts: '2026-12-10T10:00:05Z', tool: 'measurements' }),
      call({ call_id: 'c', session_id: null }),
    ]);
    expect(last.get('s1')?.tool).toBe('measurements');
    expect(last.size).toBe(1);
  });
});

describe('prettyMcpJson', () => {
  it('shows JSON tool result text as JSON and keeps plain text', () => {
    const wire = JSON.stringify({ jsonrpc: '2.0', id: 3, result: { content: [{ type: 'text', text: '{"matched":25,"total":36}' }, { type: 'text', text: 'plain' }], isError: false } });
    const shown = JSON.parse(prettyMcpJson(wire)) as { result: { content: Array<{ text: unknown }> } };
    expect(shown.result.content[0]?.text).toEqual({ matched: 25, total: 36 });
    expect(shown.result.content[1]?.text).toBe('plain');
    expect(prettyMcpJson('{"method":"tools/call"}')).toBe('{\n  "method": "tools/call"\n}');
    expect(prettyMcpJson('{"cut')).toBe('{"cut');
  });
});

describe('prettyJson', () => {
  it('indents JSON and leaves other text alone', () => {
    expect(prettyJson('{"a":1}')).toBe('{\n  "a": 1\n}');
    expect(prettyJson('{"cut')).toBe('{"cut');
  });
});

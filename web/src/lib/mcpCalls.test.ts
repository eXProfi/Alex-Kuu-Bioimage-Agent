import { describe, expect, it } from 'vitest';
import type { McpCallRecord } from '../api/types';
import { filterCalls } from './mcpCalls';

function call(partial: Partial<McpCallRecord>): McpCallRecord {
  return {
    call_id: partial.call_id ?? 'c1',
    ts: '2026-12-15T10:15:01Z',
    client: 'claude-code',
    transport: 'stdio',
    method: 'tools/call',
    tool: 'segment',
    request_bytes: 400,
    response_bytes: 1200,
    latency_ms: 12,
    ok: true,
    ...partial,
  };
}

const CALLS = [
  call({ call_id: 'a' }),
  call({ call_id: 'b', method: 'tools/list', tool: null, transport: 'http', client: 'Claude Desktop' }),
  call({ call_id: 'c', tool: 'inspect_image', ok: false, error_code: 'SOURCE_FORBIDDEN', client: null }),
];

describe('filterCalls', () => {
  it('returns everything without a filter', () => {
    expect(filterCalls(CALLS, '  ', false)).toHaveLength(3);
  });

  it('matches client, method, tool, transport and error code case-insensitively', () => {
    expect(filterCalls(CALLS, 'desktop', false).map((c) => c.call_id)).toEqual(['b']);
    expect(filterCalls(CALLS, 'TOOLS/LIST', false).map((c) => c.call_id)).toEqual(['b']);
    expect(filterCalls(CALLS, 'inspect', false).map((c) => c.call_id)).toEqual(['c']);
    expect(filterCalls(CALLS, 'http', false).map((c) => c.call_id)).toEqual(['b']);
    expect(filterCalls(CALLS, 'forbidden', false).map((c) => c.call_id)).toEqual(['c']);
  });

  it('keeps failed calls only when asked', () => {
    expect(filterCalls(CALLS, '', true).map((c) => c.call_id)).toEqual(['c']);
    expect(filterCalls(CALLS, 'segment', true)).toEqual([]);
  });
});

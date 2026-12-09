/**
 * Filtering of the MCP call log (MCP Console): free text matches client,
 * method, tool, transport or error code; "errors only" keeps failed calls.
 */

import type { McpCallRecord } from '../api/types';

export function filterCalls(calls: readonly McpCallRecord[], text: string, errorsOnly: boolean): McpCallRecord[] {
  const needle = text.trim().toLowerCase();
  return calls.filter((c) => {
    if (errorsOnly && c.ok) return false;
    if (!needle) return true;
    return [c.client ?? '', c.method, c.tool ?? '', c.error_code ?? '', c.transport].some((v) => v.toLowerCase().includes(needle));
  });
}

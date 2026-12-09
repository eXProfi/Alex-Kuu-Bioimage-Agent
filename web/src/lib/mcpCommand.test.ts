import { describe, expect, it } from 'vitest';

import { claudeMcpAddCommand, quoteArg } from './mcpCommand';

describe('claudeMcpAddCommand', () => {
  it('keeps plain arguments and quotes paths with spaces', () => {
    const argv = ['C:\\Program Files\\Bia\\.venv\\Scripts\\python.exe', '-m', 'bioimage_agent', 'mcp', '--server-url', 'http://127.0.0.1:8765'];
    expect(claudeMcpAddCommand(argv)).toBe(
      'claude mcp add bioimage-agent -- "C:\\Program Files\\Bia\\.venv\\Scripts\\python.exe" -m bioimage_agent mcp --server-url http://127.0.0.1:8765',
    );
  });

  it('quotes empty and quote-bearing arguments', () => {
    expect(quoteArg('')).toBe('""');
    expect(quoteArg('a"b')).toBe('"a\\"b"');
    expect(quoteArg('/usr/local/bin/python')).toBe('/usr/local/bin/python');
  });
});

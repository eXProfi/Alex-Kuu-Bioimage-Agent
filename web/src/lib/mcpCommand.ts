/**
 * The Claude Code command that registers this installation's stdio MCP companion.
 * The argv comes from the server (`StatusInfo.mcp_stdio_command`), so the command
 * names the exact interpreter and server URL and works from any directory.
 */

export const MCP_SERVER_NAME = 'bioimage-agent';

/** Quote one argument for a POSIX shell, PowerShell and cmd alike when it needs it. */
export function quoteArg(arg: string): string {
  if (arg !== '' && /^[\w@%+=:,./\\-]+$/.test(arg)) return arg;
  return `"${arg.replace(/"/g, '\\"')}"`;
}

export function claudeMcpAddCommand(argv: readonly string[]): string {
  return ['claude', 'mcp', 'add', MCP_SERVER_NAME, '--', ...argv.map(quoteArg)].join(' ');
}

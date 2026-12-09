# Optional host and development-tool setup

The canonical project contract is [AGENTS](../AGENTS.md). A host adapter is a
thin pointer plus genuinely host-specific mechanics, not a translated/mirrored
policy runtime. Native tool discovery and permission controls remain the host's
responsibility. No active client configs, credentials, private paths, provider
selection, background services or global installers are shipped as defaults.

## Choose an adapter for the actual host

For Codex, Cursor, Claude Code or another supported host, use its documented
instruction/config loading and tool permissions. Read the root kernel and only
triggered skills/references. Do not pretend host commands, profiles, hooks,
token counters or sub-agent APIs exist when not exposed. An adapter cannot
manufacture permissions, choose the user's model or lower completion/reasoning
limits. [SUBAGENTS](SUBAGENTS.md) owns English-worker routing and scoped grants;
[CAVEMAN](CAVEMAN.md) defaults only to routine conversation while implementing
code. Adapters preserve ordinary prose for other phases and all durable artifacts.

Host profiles can be useful when intentionally selected to isolate local
development, frontend/browser inspection or read-only incident investigation.
Select the smallest sufficient set for the next question. A profile name or
merged configuration is not isolation: inspect actual enabled tools, server
identity, roots, auth grants and mutation permissions. Host config formats and
profile switching differ; never copy another host's fields or assume a client
has a profile switcher. Preserve unrelated entries/settings and existing
operator restrictions. Do not synchronize machine-local absolute paths into the
template or distribute active cloud-service connections.

## Explicit setup procedure

1. Confirm the requested host/tool, prerequisites, reviewed exact package identity,
   target root, data path and intended permissions. Inspect unfamiliar executable
   entrypoints/install hooks and licenses. Installing a development server is a
   separate authorized setup action, not ordinary source reading.
2. Prefer an existing suitable runtime. When installation is requested, isolate
   development tool environments from the product and from tools with incompatible
   MCP dependencies. Use the reviewed pins, not unbounded latest/all extras.
3. Prepare a concrete named server fragment or launch command with placeholders
   replaced only locally. Back up/preserve unrelated configuration, compare
   current content before writing and do not overwrite a custom entry silently.
   Prefer project-local optional wiring; user/global settings require that scope.
4. Reconnect/restart the selected client only as its setup requires. A new config
   or command on PATH does not prove the client loaded the intended server.
5. Perform real initialize/list/call using the actual schemas and a meaningful
   bounded operation. Inspect content/errors, project/root identity and the real
   result. Protocol success alone is not domain success. Record tested identity,
   command/argv/env names/cwd and limits without credentials.

The Graphify and Headroom reviewed runtime forms, if explicitly installing with
an existing `uv`, are:

```powershell
$graphVersion = (Get-Content .graphify-version -Raw).Trim()
uv tool install "graphifyy[mcp]==$graphVersion"
$headroomVersion = (Get-Content .headroom-version -Raw).Trim()
uv tool install "headroom-ai[mcp]==$headroomVersion"
```

These commands install user tool runtimes and may access the network. They are
reference commands, never automatic startup. Use equivalent isolated native
commands where `uv` is not the chosen manager. Do not install a similarly named
Graphify package or add generic agent-install hooks over this template. Verify
installed help/version, then launch the advertised local stdio server
(`graphify-mcp` / `headroom mcp serve` for the reviewed versions). Keep stdout
protocol-only and diagnostics on stderr. Do not kill unrelated sessions to
replace a locked Windows launcher.

[Obsidian](OBSIDIAN_MCP.md) has a distinct pinned file-server setup and restrictive
host-tool allowlist; it uses the same `knowledge/` vault. The app is optional.
[DeepSeek](DEEPSEEK_WORKER.md) is an optional bundled API-worker backend, inactive
until selected; installation and even local candidate execution are explicit.
No optional server substitutes for required product MCP on the same application
state/authority.

## Claude Code

Claude Code reads root `CLAUDE.md`, which only imports `AGENTS.md`. Do not add
`.claude/CLAUDE.md` or always-on `.claude/rules/` copies of the kernel;
`scripts/check_context_budget.py` rejects a duplicate entrypoint.

- **Skills.** `.agents/skills/<name>/SKILL.md` stays canonical. Claude Code
  discovers only `.claude/skills/<name>/SKILL.md`, so each canonical skill has
  a thin pointer there with identical `name`/`description` frontmatter and a
  body that links the canonical file; `check_template.py` rejects missing,
  orphaned or stale pointers. Edit the canonical skill; update a pointer only
  when frontmatter changes. Do not use symlinks or junctions: the copier
  rejects them. Invoke a skill as `/<name>` or let Claude select it by its
  description; `$<name>` is Codex syntax and `agents/openai.yaml` is Codex UI
  metadata that Claude Code ignores.
- **Workers.** Delegate through the Agent tool with a fresh (non-fork) subagent
  and the clean English packet from [SUBAGENTS](SUBAGENTS.md). Optional project
  subagent definitions belong in `.claude/agents/<name>.md`. Codex
  `fork_turns`, profiles and `~/.codex/config.toml` do not apply.
- **Images.** Claude Code has no built-in image generator. GUI concepts need an
  exposed, authorized image-generation MCP tool; otherwise follow the
  unavailable-capability route of the
  [visual procedure](../.agents/skills/product-specification/references/visual-concepts.md).
  Saved images can be viewed with the file read tool.
- **MCP servers.** Register with
  `claude mcp add --scope local <name> -- <command> <args...>` so machine-local
  paths stay out of the repository, or an explicitly adopted project
  `.mcp.json` whose `mcpServers.<name>` entry has `command`, `args` and `env`.
  Translate only command, args and env from Codex TOML fragments such as the
  DeepSeek `connection.toml`; `enabled_tools`, `default_tools_approval_mode`,
  `env_vars` and `*_timeout_sec` have no `.mcp.json` field, and API keys never
  go into `-e` values. On native Windows wrap `npx` as `cmd /c npx`. Tools
  appear as `mcp__<server>__<tool>` and their schemas may be deferred until
  loaded through the host's tool search. Verify with `/mcp` and a real call.
- **Permissions.** Restrict tools with `permissions.allow`/`deny` rules naming
  `mcp__<server>__<tool>` in `.claude/settings.local.json` (personal) or an
  explicitly adopted `.claude/settings.json`. Deny wins over allow, so deny each
  advertised mutation tool by name rather than the whole server. For an
  isolated session, pass `--mcp-config <file> --strict-mcp-config`.
- **Local state.** `.claude/settings.local.json`, `.claude/worktrees/` and
  `CLAUDE.local.md` are machine-local; the copier excludes them. The template
  ships no `.mcp.json` and no active `.claude/settings.json`.
- **Clean desk.** The kernel rule and the
  [clean-desk skill](../.agents/skills/oleksii-clean-desk/SKILL.md) rely on the
  agent following instructions; no hook is shipped. A project that wants a
  hard gate can adopt its own `Stop` hook in `.claude/settings.json` that runs
  the skill's read-only `audit` and reports remaining candidates.

## Repair or remove without broad side effects

Check exact executable/interpreter, version, cwd/env names, package root, project
selection and permissions before changing setup. Missing tools justify a bounded
native fallback, not an automatic reinstall. A healthy process is not a failed
startup merely because a timeout checkpoint elapsed. Change one causal setting,
retry with real evidence and preserve unrelated config/processes.

Removal disconnects only the named local entry/runtime within authorized scope;
it does not delete the Markdown vault, product artifacts, provider sessions or
personal settings. Upgrades preserve custom restrictions and need affected
compatibility/security/protocol proof. Old host mirrors and bootstrap/profile
generators are intentionally replaced by this explicit host-native procedure;
their useful isolation/setup/proof guarantees remain, while machine-specific
activation is not a default.

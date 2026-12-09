# Sources and adaptation

This v9 template uses the native/tooling baseline from
`micro-project-template-Modular-obsidian-headroom-mcp-Lazy-Engineer-Graphify-prototype-v8`,
the complete method and substantive workflow/quality/tooling contracts from
`project-template-Modular-obsidian-headroom-mcp-Lazy-Engineer-Graphify-Codex-Deepseek-api-mcp-prototype-v8`,
and selected English tool/workflow explanations from `Claude_project_template`.
The initial compact adaptation lost guarantees that were restored by the later
full semantic audit; [MIGRATION_PARITY](MIGRATION_PARITY.md) records their actual
disposition. Donors are read-only sources, not runtime dependencies or
machine-local links. Long references remain on-demand rather than startup context.

The architecture review also consulted the full
`project-template-Modular-obsidian-headroom-mcp-Lazy-Engineer-Graphify-Codex-Deepseek-api-mcp-prototype-v8`
template and `Modular-Cubes`. Selected reusable concepts are inward dependencies,
one composition/state owner, scoped typed ports, lifecycle rollback, shared
UI/MCP authorization, initial UI/localization readiness and conditional native
or binary execution profiles. Product-specific cube numbering, package catalogs,
media/chart behavior, worker queues and platform defaults are excluded.

The English policy uses one host-neutral `AGENTS.md`; host mirrors and active
provider profiles are replaced by thin adapters and explicit optional setup.
The full method is preserved in [ENGINEERING_METHOD](ENGINEERING_METHOD.md), with
`rules/LAZY_ENGINEER.md` as its routing layer. The method retains
intent lock, alternative analysis, minimal causal implementation, the Power
Floor, root-cause work, meaningful proof and the stop condition. Product MCP
remains part of the real first slice even where an older donor calls it optional.

The retained `modular-app/1` and `ui-module-v1` JSON schemas remain canonical
contracts. Their validation is metadata evidence, not native loader/runtime/ABI
acceptance. Native and Windows binary profiles are conditional product choices.
The canonical schemas were byte-identical across the micro/full-v8 and
Modular-Cubes donors; retained SHA-256 values are:

| File | SHA-256 |
|---|---|
| `module-contract-v1.schema.json` | `948C36672A4C2DE2339EA80494EF5AE40BA0FBE9C092A77FE5C1B173310744CB` |
| `ui-module-v1.schema.json` | `53C69251A44D05E3513CFFE50C3E7C46457A162F0AD38ED80A8C0041B35E129F` |

These hashes establish schema identity, not execution, security or ABI correctness.
The validators retain contract behavior and are deliberately corrected for
portable JSON safe-integer handling; source-validator byte identity is not
claimed. Native integration, lifecycle, failure and consumer evidence remain due.

The optional reviewed DeepSeek worker implementation is retained as an inactive
selectable backend, with native English workers as the default. Its MIT license
and 0.8.3 wheel are byte-identical to the full-v8 bundle (wheel SHA-256
`e7060998e99687cee4385a35c9df34e12c63d2bcda277d8815603661956865e2`).
Setup/launcher/helpers are adapted to project-local explicit operation,
operator model/reasoning preservation and exact SDK packet compatibility.
One inert lock export-command comment was normalized to remove an absolute
historical source path; all dependency pins, markers/hashes and following bytes
are preserved. Original lock SHA-256 was
`09e00cba233f3296c96caa4459f6e7138fd2a235fdc5317e224d92f41388465e`;
current hashes and exact distinctions are in the [bundle README](../tools/deepseek-worker/README.md)
and manifest. Offline local SDK proof does not establish provider-generation
acceptance or authorize API calls.

The bundled `oleksii-clean-desk` skill comes from the standalone
`Alex-Kuu-AI-Clean-desk-skill` repository. Its four Python scripts and the
lifecycle test suite are carried unchanged. `SKILL.md`, the usage reference and
the Codex UI metadata are English translations adapted to this template's paths.
The standalone project installer is omitted: the kernel rule in `AGENTS.md` and
the Claude Code pointer already wire the skill here. Its tests prove the
scratch, audit and trash commands, not that an agent follows the rule.

Maintenance histories, private paths, active host MCP configurations, credentials
and automatic global installers are excluded. The future product starts with an
unprepared specification and two planned task seeds.

Exact reviewed upstream versions and source URLs belong in
[VERSIONS](VERSIONS.md). Caveman attribution and its scoped adaptation belong in
[CAVEMAN](CAVEMAN.md); retain upstream license notices with vendored material.

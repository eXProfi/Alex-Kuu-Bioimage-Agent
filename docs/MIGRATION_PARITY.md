# Full-v8 capability disposition

The initial English adaptation contained **313,690 bytes in 97 distributable
files**. Full v8 contained **1,562,605 bytes in 286 distributable files**, after
excluding machine state and caches. This was a substantive reduction: executable
workflow checks, detailed methods/references and the optional worker backend were
among the omitted capabilities. The audit repaired those omissions and records
the remaining operational differences below. Final size is measured at release.

The primary donor was
`project-template-Modular-obsidian-headroom-mcp-Lazy-Engineer-Graphify-Codex-Deepseek-api-mcp-prototype-v8`;
micro v8 and `Claude_project_template` supplied additional comparisons. Source
inventories, full hashes and maintenance evidence remain outside the distributed
template. This document maps capabilities to their current implementation; it is
not product acceptance or a claim of complete runtime equivalence.

## Capability map

**Retained** means the initial v9 already carried the guarantee. **Restored**
means substantive omitted material or executable behavior was recovered.
**Superseded** means a current mechanism replaces a donor mechanism, with the
stated operational difference. **Optional** capabilities require explicit
selection. **Excluded** material is intentionally absent.

| Full-v8 capability | Disposition and current evidence |
|---|---|
| Complete engineering method, sections 0–27 | **Restored.** [ENGINEERING_METHOD](ENGINEERING_METHOD.md) retains applicability, intent/invariants, authority and Power Floor, brownfield investigation, option classes, synthesis, expansion gate, causal fixes, reliability, duplication/ownership, clarification, implementation, scoped proof, maintenance/test economics, L0–L4 checks, invisible files, debt markers, stop and honest reports. The [short method](../rules/LAZY_ENGINEER.md) routes to it on demand. |
| Specialized engineering skills and techniques | **Restored/retained.** Triggered [skills](../.agents/skills/lazy-engineer/SKILL.md) retain detailed app design/control references, frontend/browser proof, contracts, database and migration patterns, secure input/effect boundaries, safe refactoring and repository analysis. Lazy audit/debt/review/maintenance, remote debugging, API/idempotency, observability, performance and hardening/privacy guidance remain available as scoped skills/references. Provider-specific approval lists, fixed web stacks and obsolete required tools do not become universal policy. |
| Canonical modular/UI schemas and metadata validation | **Retained.** Both v1 JSON schema files remain byte-identical to full and micro v8, with unchanged identifiers. [Validator](../scripts/validate_module_contract.py) retains strict fields, namespaced ownership, service/version/cycle checks, core message bindings, cursor agreement and UI/catalog metadata checks. Domain payloads still need their actual registered schema and owner; metadata acceptance is not authorization, ABI, rendering or transport proof. |
| Detailed wire, ownership, event/cancel/backpressure and presentation contracts | **Restored on demand.** [MODULARITY](MODULARITY.md) routes to [portable v1](contracts/PORTABLE_PROFILE_V1.md): bound principal/session, local schema lookup, unique correlated requests, atomic snapshot/subscription/resume, revision/epoch recovery, unknown outcomes/idempotency, cooperative cancel, finite resources, grant revocation and initial context readiness. Implement only the selected native/transport profile. |
| Native language, resource, package and migration boundaries | **Restored/retained.** [Language profiles](MODULE_LANGUAGE_PROFILES.md) link complete selected-stack requirements. [Migration](contracts/MIGRATION.md) preserves the existing consumer, public compatibility and one owner through a narrow adapter. [Windows packages](WINDOWS_BINARY_MODULES.md) remain conditional: real SDK/ABI/loader/package acceptance is required only when selected, and is not implemented by this template. |
| Host-owned UI and localization | **Restored/retained.** [UI_MODULES](UI_MODULES.md) and [LOCALIZATION](LOCALIZATION.md) link detailed view factories/leases, action inputs, undo/focus/workspace ownership, catalog revisions/resources, safe formatting, lazy/secondary readiness and failure policy. [UI rules](APP_UI_RULES.md), [references](UI_DESIGN_REFERENCES.md) and [quality](PRODUCT_QUALITY.md) retain actual-source inspection, every named surface, temporal continuity, scroll/splitters and captured-and-viewed evidence. |
| Runnable real native slice | **V9 addition retained.** [text_app](../examples/text_app/README.md) runs separate document/statistics modules through one synchronous session owner, real schemas, declared dependencies, delegated grants and reverse cleanup. It is a tested native reference; the future product still implements its required engine, user surface and product MCP. |
| One-card lifecycle, frozen activation and conditional learning | **Restored/retained.** [Lifecycle](TASK_LIFECYCLE.md), [learning protocol](HYPOTHESIS_CHECK.md) and [validator](../scripts/validate_tasks.py) preserve physical moves/index agreement, concrete Delivery Check activation and conditional Hypothesis Check completion. Negative learning can close an experiment while keeping an unbuilt feature open. Planned outlines and ordinary history remain lightweight. |
| Worker contract, ownership and freshness preflight | **Restored/superseded.** [Worker packet](templates/worker.md), [module packet](templates/module.md) and [validator](../scripts/validate_worker_packets.py) protect exact boundaries, accepted dependencies, disjoint writes/reads/resources and optional canonical hashes. Executors are host/provider neutral; validation never dispatches or grants permission. Actual batch validation is conditional, without a worker quota or required parallel wave. |
| Retained originals and bounded context | **Restored/retained.** [Output slicing](../scripts/slice_tool_output.py) distinguishes exact source ranges from lossy log excerpts and retains SHA-verified originals. [Static import audit](../scripts/check_context_budget.py) follows project-native imports with explicit-only limits. [Handoff](HANDOFF.md) handles latest intent, file/diff freshness and actual exposed context usage separately; character counts are not model token usage. |
| Source organization and meaningful tests | **Retained/restored.** [Source checker](../scripts/check_source_files.py) enforces the documented physical-line boundaries and reviewed exceptions. Behavioral regressions cover actual malformed inputs, lifetime/grant failures, transitions, conflicts, immutable artifacts and native consumers. Obsolete policy-wording/host-mirror assertions are excluded. |
| Knowledge and development MCP routes | **Retained/restored.** [TOOLS](TOOLS.md), [Obsidian](OBSIDIAN_MCP.md), [Headroom](HEADROOM_MCP.md) and [Graphify](GRAPHIFY.md) use the same Markdown vault, actual tool discovery, current project identity/freshness and bounded native fallback. No unavailable graph, fabricated MCP success or automatic global install is claimed. |
| Optional DeepSeek implementation | **Optional/restored.** The [bundle](../tools/deepseek-worker/README.md) and [backend workflow](DEEPSEEK_WORKER.md) preserve task preparation, exact proposal/apply, explicit unverified compatibility client and project-local installer as an inactive backend. Selection, installation, configuration changes, candidate command execution and API calls each retain their actual authorization boundary. No default provider, credential, automatic paid call or product MCP substitution is introduced. |
| Repeated host mirrors, profile/install automation, ROI and fixed provider policy | **Superseded/excluded.** [Host adapters](HOST_ADAPTERS.md) use canonical English sources, native host controls and explicit setup. Old mirror generation, weighted ROI/default-zero-worker gates and automatic provider/install defaults are absent. Current packets preserve scope/integration guarantees; they do not implement the old cost model, profile isolation launcher or global bootstrap automation. |
| Product histories and empty taxonomy | **Excluded.** Donor product task history, machine-local artifacts, cache/install state and placeholder-only framework trees are not new product capabilities. The clean template has an unprepared specification, two planned seeds and empty active/done/rolled-back folders. Deferred real requirements remain tracked after product bootstrap. |

## All 35 full-v8 scripts

The donor has 13 Python files and 11 `.ps1`/`.sh` pairs. Every top-level script
is accounted for here; omitted source names are identifiers, not broken links.

| Donor script(s) | Current disposition |
|---|---|
| `validate_module_contract.py` | [Retained validator](../scripts/validate_module_contract.py), with portable integer safety repaired. |
| `validate_tasks.py` | [Current lifecycle validator](../scripts/validate_tasks.py); v9 card/index syntax plus restored delivery/learning guards. |
| `validate_worker_packets.py` | [Restored generic preflight](../scripts/validate_worker_packets.py); no provider selection or dispatch. |
| `check_source_files.py` | [Retained checker](../scripts/check_source_files.py); four substantive donor regressions restored. |
| `slice_tool_output.py` | [Restored helper](../scripts/slice_tool_output.py); portable defaults replace the old orchestration-policy dependency. |
| `check_context_budget.py` | [Restored native import audit](../scripts/check_context_budget.py); no hidden character/line thresholds or token claims. |
| `deepseek_task.py`, `deepseek_apply.py`, `deepseek_unverified_client.py`, `setup_deepseek_worker.py` | Four optional backend scripts: [prepare](../scripts/deepseek_task.py), [apply](../scripts/deepseek_apply.py), [compatibility](../scripts/deepseek_unverified_client.py), [setup](../scripts/setup_deepseek_worker.py). The backend remains inactive until selected. |
| `evaluate_agent_dispatch.py` | Superseded by [scoped host workers](SUBAGENTS.md) and packet checks. The old weighted ROI evaluator is intentionally not implemented. |
| `codex_profile.py` | Excluded provider-specific config/profile launcher; [explicit host setup](HOST_ADAPTERS.md) preserves current restrictions without claiming identical automated isolation. |
| `sync_lazy_engineer.py` | Superseded by canonical English policy/skills and thin host imports; legacy mirrored resource trees are not regenerated. |
| `check-agent-efficiency.ps1/.sh`, `check-lazy-engineer.ps1/.sh` | Four superseded wrappers around the old evaluator/mirrored-policy runtime. Current behavioral checks and canonical sources are the maintained route. |
| `check-codex-profiles.ps1/.sh`, `codex-profile.ps1/.sh`, `install-codex-profiles.ps1/.sh` | Six excluded profile/config wrappers; current [host-native setup](HOST_ADAPTERS.md) is explicit and preserves unrelated settings. |
| `check-graphify.ps1/.sh`, `check-headroom.ps1/.sh` | Four machine-runtime probe wrappers replaced by actual exposed tool/version/root verification under [TOOLS](TOOLS.md). Availability remains an observed host fact. |
| `check-mcp-installation.ps1/.sh`, `check-mcp-stack.ps1/.sh` | Four installation/profile probes are excluded from default startup. Explicit setup still requires real initialize/list/call with inspected results. |
| `setup-mcp-stack.ps1/.sh`, `setup-project.ps1/.sh` | Four broad bootstrap scripts are excluded. [Project copying](../scripts/create_project.py), reviewed local dependencies and explicitly selected tool setup are separate operations. |

## Demonstrated defects repaired

- A retained synchronous handler context could call dependencies after return,
  after shutdown or from another thread. [Native host](../examples/text_app/host.py)
  now scopes that caller/grant lease to its live handler and constructing thread;
  legitimate nested calls remain supported.
- The inherited portable checker accepted exact integers outside JavaScript's
  safe range. It now accepts the inclusive endpoints
  `-9007199254740991`/`9007199254740991` and rejects larger exact integers before
  schema traversal. Schema-declared decimal strings preserve larger exact values;
  Boolean and finite approximate-number behavior remains intact.
- Restored packet validation rejects inside-root link/junction aliases and Win32
  path aliases that could hide shared writes. Declared contract hashes detect
  changed canonical input before dispatch; the validator executes no command.

## Verification scope

The core distribution check validates current syntax, links, boundaries, seed
state and the behavioral test suite:

```powershell
python -B scripts/check_template.py --distribution
python -B -m examples.text_app "Modular project"
```

For the affected workflow, use its real command, for example
`python -B scripts/validate_tasks.py --delivery-ready` on a prepared active card,
`python -B scripts/validate_worker_packets.py --wave W1` on an actual named batch,
or `python -B scripts/check_context_budget.py` for static native import closure.
These commands do not activate a task, create a batch or authorize execution.

The optional backend's default command only verifies the reviewed local bundle:

```powershell
python scripts/setup_deepseek_worker.py
```

SDK tests are intentionally separate from core discovery. With `PYTHON` denoting
an explicitly selected reviewed Python 3.12+ worker environment, the
[backend documentation](DEEPSEEK_WORKER.md) defines this additional command:

```text
PYTHON -m unittest discover -s tests/optional_deepseek -v
```

Installation or a passing metadata/SDK check is not a provider-generation call
or provider acceptance. Required product acceptance
still includes the real application owner, user operation and product MCP
initialize/list/domain-call; UI, ABI, cancellation, events and packaging proof
remain due only for implemented promised boundaries. Unrun gates remain explicit.

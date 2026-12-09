# Contracts And Testing

Use MODULARITY's changed-boundary table: reuse accepted connection/startup proof
for local edits; no dummy second module or full all-language/theme rerun. UI and
real language-file contracts are `docs/UI_MODULES.md` and `docs/LOCALIZATION.md`.

Module/bus boundaries follow `docs/MODULARITY.md` and its portable schema: exact
versions/IDs, one owner, validated grants, lifecycle and delivery semantics.
Use `docs/templates/module.md`; schema checks do not replace
standalone/integrated UI/MCP proof or due earliest-frame presentation evidence.
For changed assembly dependencies, check required services, version overlap,
unique providers, cycles and action bindings using the native preflight or
`validate_module_contract.py --kind composition`. This optional metadata check
does not validate runtime grants, factories or package resources. Reuse valid
proof for unchanged boundaries; never invent a second module for acceptance.

Choose quick change or full task under `docs/TASK_LIFECYCLE.md`; `docs/DoD.md`
applies only its due boundaries. Quick changes need decisive proof, not a new
card, registry validation or checkpoint. Full tasks use Delivery Check and
`python scripts/validate_tasks.py --delivery-ready`; complete physical moves/index.

Name the affected contract, failure and narrowest proof before editing. Use
`docs/PRODUCT_QUALITY.md` risk triggers, combining required methods. For a
small fix, stop once the reported scenario passes and due risks are covered. One real
consumer smoke can cover several obligations; do not duplicate evidence. Keep
invalid-input/authz, persistence, concurrency and security proof where affected.
Actual runtime/MCP/consumer evidence is agent-owned, including supplied fixtures.
First product slice and new features expose all functionality through product
MCP on the same state/logic; a test harness or generic browser is no substitute.

Use the Outcome Contract and Prevent Drift Across Cycles under
`docs/DELIVERY.md`; retain NO_PRIMARY_PROGRESS_CYCLES, frozen acceptance
and affected preflight/build evidence. `docs/HYPOTHESIS_CHECK.md` separates an
accepted experiment from a feature; no invented human review gate.

Visual verification is agent-owned: control the actual browser/native UI,
capture AND view affected screenshots, exercise controls and name the evidence.
Reuse unchanged analysis under `docs/UI_DESIGN_REFERENCES.md` (docs/interface.*,
docs/example/ and named sources); SVG is the scalable-icon default, with declared
native/pixel exceptions. Source/DOM/MCP alone does not prove appearance. Durable
UI tests protect meaningful stable regressions, not every cosmetic edit.

Handwritten source follows `docs/CODE_ORGANIZATION.md`: assess at 2800 lines,
normal cap 3000 or justified 4000 maximum; cohesive owners, no numbered parts.
Use scripts/check_source_files.py or equivalent existing proof on affected files.
Use plain-language purpose/why for junior readers and CRITICAL: invariant,
consequence and safe-check guidance at actual critical operations. Comments never
replace protection or create a human gate. No comment quota or fixture churn.

Report only actual passed checks; required not run keeps its gate blocked.
For changed schema/query/transaction/migration/recovery behavior, use
`database-engineering` (`../../database-engineering/SKILL.md`). For changed untrusted
input, authorization or other security boundaries, use `secure-coding`
(`../../secure-coding/SKILL.md`). Load only affected reference sections and combine
overlapping evidence; unrelated changes need neither specialized workflow.
Optional/deferred checks name their reason. Updating a task is not runtime proof.

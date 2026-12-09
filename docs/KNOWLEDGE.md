# One durable Markdown knowledge base

`knowledge/` is the shared Markdown vault, readable by files or an optional
Obsidian server. It preserves verified project context, rationale and reusable
lessons across people/tools/sessions. It is neither a competing specification
nor an automatic generated-text dump. Tasks/status stay in `docs/tasks/`; live
state and sealed recovery stay in ignored `.agent/` under [HANDOFF](HANDOFF.md).

## Evidence and freshness

Requirements link to the specification and explicit user decisions. Implemented
behavior links to current source/tests. Architecture relationships link to
verified source and useful fresh graph evidence. External claims cite primary
or authoritative dated sources. Unknowns remain TBD with owner/retry trigger;
old notes, filenames and model memory cannot establish certainty.

Read only notes relevant to the current outcome: restrictions, accepted
decisions, affected ownership/modules and prior lessons. A dashboard helps
bootstrap/cross-cutting orientation, not every local edit. Historical daily
notes are on-demand evidence. Do not precreate an empty taxonomy or scan the
whole vault at startup. Current source/contracts win when a note drifts.

Every durable note states purpose, status (`verified`, `planned`, `hypothesis`,
`deprecated`, `TBD`), owner/update or verification date, canonical links,
evidence/case limits, rationale, consequences and freshness/recheck trigger.
Keep it source-linked and concise; do not paste canonical docs, full graph
dumps, provider sessions, giant logs or transient compression handles. Store
required artifact evidence under an explicit project policy and link it.

## Update only changed durable facts

At a meaningful slice/milestone, update only affected goal/terminology,
architecture/data-flow/module, decision, research, bug, performance or reusable
lesson records. A local code edit needs no daily entry unless a durable fact or
milestone changed. Roadmap direction may be recorded but must not duplicate
task status. Batch updates before handoff rather than after every command.

Use [decision/research](templates/knowledge.md) and
[performance/recovery](templates/performance_and_runbook.md) templates only when
real content exists. Significant boundary/contract, security/privacy, major
dependency, compatibility/migration, concurrency/storage/performance or protected
decision changes merit an ADR. Small choices can use a decision log. Never
rewrite an accepted ADR to hide history: add a superseding record and link both.

Research separates sourced facts, inferences, options, bounded recommendation
and authorized scope effects. Conditional [hypothesis checks](HYPOTHESIS_CHECK.md)
remain canonical in the task; research links them rather than duplicating criteria.
Performance records identify fixture/hardware/toolchain/build/command and raw
evidence; compare like-for-like and retain failed/neutral results. A faster
synthetic proxy does not prove the real primary outcome improved.

Archive stale notes by marking deprecated/superseded, linking replacements and
updating references before moving them. Preserve meaningful decision history.
No automatic deletion, proprietary-source copying, remote indexing or telemetry
is authorized. Keep secrets, personal/private data and machine-specific paths
out of the vault; server recovery/trash and output caches are not curated notes
or tested backups. Obsidian mutation tools still need current editing scope and
fresh optimistic-concurrency tokens under [OBSIDIAN_MCP](OBSIDIAN_MCP.md).

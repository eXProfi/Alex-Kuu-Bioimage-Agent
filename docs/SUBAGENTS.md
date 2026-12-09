# User-language lead, English implementation workers

The lead primarily translates and normalizes the user's intent into a precise
English task packet. It corrects obvious typos and resolves terminology without
changing meaning, then delegates technical analysis, implementation, testing and
documentation to an English-only worker. The lead reviews evidence, integrates
the result and translates the answer back to the user's language. Preserve exact
APIs, code, paths, IDs and quoted source text. Worker packets/discussion, durable
documentation, identifiers, comments and reports remain English.

A request to implement a project that adopted this routing grants scoped local
English-worker delegation. Explicit user constraints and host capabilities,
permissions and safety still apply; this policy does not manufacture a worker
API or authorize source disclosure to another provider. If native workers are
unavailable, say so and implement internally in English without pretending.

Prefer one capable worker. Use parallel workers only for genuinely independent
tasks with a clear integration gain. Do not split one sequential change to fill
agent slots. No automatic model changes, arbitrary token caps, external API
workers, background services, worktrees or remote sends.

Before delegating, lock acceptance and the selected connection profile. Use an
English [worker packet](templates/worker.md) with exact canonical schema paths
and hashes, shared fixtures, allowed files, state/permission/lifetime contracts
and native proof commands. Assign disjoint writers and one integration owner.
Shared schemas/composition/dependencies stay with that owner.

Prefer clean worker context: supply the English packet and only relevant English
source context. Avoid forking the full multilingual conversation when the host
can start a clean worker (`fork_turns: none` in Codex; a fresh non-fork
Agent-tool subagent in Claude Code).
Carry exact literals and relevant constraints explicitly; do not omit requirements
merely to shorten the packet. English routing is a consistency choice, not a
universal token-saving claim.

Workers implement a finished bounded result, preserve unrelated work and escalate
contract conflicts. They cannot invent shadow stores, alternate buses, schema
copies or recursive delegation beyond the grant. Return actual code paths,
checks/results, baseline changes, open gates and integration instructions.

Workers are a main source of stray folders, so the packet names where their
temporary files go: a subdirectory of the lead's
[clean-desk](../.agents/skills/oleksii-clean-desk/SKILL.md) scratch, or the
worker's own run for an independent task. A worker creates no temporary folder
in the project and reports every path it wrote outside its allowed files. The
lead waits for its workers, then runs the closing check for the whole task.

The lead reviews and integrates sequentially, then proves the combined real
consumer and MCP path. Worker completion is a candidate result, not product
acceptance. [Caveman](CAVEMAN.md) defaults only to routine lead/worker conversation
while implementing code. Automatically use ordinary, complete prose for discovery,
visual design, UX flows, specifications, decomposition, review and delivery.
Use clear English for worker packets, reports and all durable artifacts. Keep
lead replies in the user's language. Pass the user's explicit style preference
and its scope to the worker, including any request for `normal mode` or
`stop caveman`. Preserve exact contracts, safety and complete evidence.

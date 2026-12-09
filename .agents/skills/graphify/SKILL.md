---
name: graphify
description: Query a current-project graph for architecture, requirements, cross-file relationships or change impact; skip isolated known-file reads.
---

# Graphify

Follow [TOOLS](../../../docs/TOOLS.md#codebase-memory-and-graphify). Confirm graph
project identity and coverage: semantic, code-only, missing or stale. Make a
bounded suitable live query, then verify exact current source and contracts.
Inspect textual errors even if protocol `isError` is false; no-match or error
does not establish absence. Use neighbors/paths for actual shared-change impact.

Requery changed relationships when useful and covered. Refresh only when an
unresolved question or demonstrated reuse justifies it, under the project's
graph policy and current authorization. No automatic installers, watchers,
global graph, extra reader, data uploads or semantic extraction. Missing or weak
coverage gets bounded native source/caller reads and an honest limit; do not
block unrelated work or claim fallback as successful graph coverage.

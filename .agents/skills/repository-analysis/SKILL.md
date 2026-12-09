---
name: repository-analysis
description: Trace unfamiliar architecture, cross-module faults and change impact without flooding context; skip isolated known-file lookups.
---

# Repository analysis

Read relevant specification/task and Markdown knowledge. Work backward from the
primary result to its entrypoints, dependencies and owners. Stop broad discovery
once the next safe action is clear.

Use the [MCP router](../mcp-router/SKILL.md): prefer useful fresh current-project
Codebase Memory coverage; make bounded Graphify queries for relationships when
available, then verify returned exact source/tests/contracts. Missing/stale or
code-only graph coverage requires an explicit limit and bounded `rg`/source reads.

Return the smallest useful map of flow, ownership, affected consumers, risks and
proof. A graph is derived navigation, not contract authority. Refresh/requery
structural impact only when indexed changes justify it; do not build an index
merely to satisfy a checklist.

At bootstrap or UI planning, actually view relevant supplied originals and map
panel/content/color/icon requirements before selecting the first screen; use
[frontend-quality](../frontend-quality/SKILL.md). Read the full specification at
bootstrap; reuse current task/knowledge/handoff facts for later scoped changes.
Treat generated/dynamic and unindexed documentation coverage as explicit limits,
not proof of absence. Do not delay the first real probe for later-screen analysis.

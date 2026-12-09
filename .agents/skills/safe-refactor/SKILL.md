---
name: safe-refactor
description: Restructure existing code without changing protected behavior, state ownership or public compatibility.
---

# Safe refactor

Lock the behavior and consumers to preserve; trace actual callers and ownership
before moving code. Use [repository-analysis](../repository-analysis/SKILL.md)
only when relationships are unclear. Capture a decisive existing consumer path.

Extract one coherent public port/adapter and migrate one consumer at a time.
Preserve the existing state owner, persistence and authorization. Do not create
a parallel bus/store or mix behavior changes with structural cleanup.

Use native visibility/import checks and affected consumer/failure proof. Reuse
valid unchanged evidence. Explain the boundary improvement and actual checks;
stop when the requested structural outcome holds.

Prefer actual available semantic/symbol tools for declarations, references,
renames and moves when useful; bounded exact native reads remain a valid fallback.
Inspect generated/dynamic registration, reflection, serialized names and external
consumers that a symbol tool cannot prove. Follow
[code organization](../../../docs/CODE_ORGANIZATION.md) for cohesive extraction and
affected-source size checks, then recheck imports and the real consumers. Requery
graph impact after a structural change when that coverage is available and useful.

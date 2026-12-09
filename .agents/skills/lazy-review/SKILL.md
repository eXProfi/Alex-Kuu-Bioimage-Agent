---
name: lazy-review
description: Review a change for unnecessary complexity, speculative surface, duplicate truth and drift; skip general correctness or security review.
---

# Lazy review

Review only complexity and drift from acceptance, invariants and evidenced risk.
Inspect actual consumers before proposing removal. Use the relevant full
[method sections](../../../docs/ENGINEERING_METHOD.md#10-complexity-budget-and-expansion-gate).
Format findings as `L<line>: <tag> <excess>. <smallest replacement>.`

Tags: `delete` for dead/speculative code; `stdlib` for a standard replacement;
`native` for a platform guarantee; `yagni` for an entity without a current need;
`shrink` for less system surface; `drift` for unrelated change; `gate` for
unjustified expansion; `truth` for duplicate authority; `workaround` for local
compensation hiding a shared cause.

Preserve Power Floor: security, data integrity, accessibility, required
observability and meaningful regression evidence. A lean result is not general
correctness or release acceptance. If no scoped findings exist, say so and stop.

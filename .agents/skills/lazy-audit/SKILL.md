---
name: lazy-audit
description: Audit repository maintenance surface read-only for unnecessary dependencies, wrappers, layers, flags or duplicate truth; skip correctness and security review.
---

# Lazy audit

Trace real imports, callers, runtime registration and consumers before ranking
maintenance reductions. Inspect needless dependencies, single-implementation
interfaces/factories, delegating wrappers, dead flags/configuration, duplicate
truth, hand-built native/standard capabilities and repeated causal workarounds.

Use `<tag> <removable surface>. <replacement>. [path]` with the tags from
[lazy-review](../lazy-review/SKILL.md). State evidence and uncertainty; absence in
a narrow search is not proof that deletion is safe. This audit remains read-only
unless the user also authorizes restoration or a concrete change. Keep
correctness/security reviews separate and preserve Power Floor.

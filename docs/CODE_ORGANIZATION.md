# Maintainable code

Group cohesive responsibilities and features, separating domain/public ports,
host integration and presentation. Use native package names and visibility.
Avoid numbered part files, artificial one-helper modules and duplicated state.

Assess extraction near 2,800 physical lines in affected handwritten files.
The normal maximum is 3,000; a difficult indivisible unit may reach 4,000 only
with concrete justification and consumer proof. Explicit generated/vendor/data
exclusions are valid. Use `scripts/check_source_files.py` on changed handwritten
paths or the project's existing equivalent, not a full scan for a local edit.

Explain non-obvious purpose and why in plain English so a junior developer can
follow the flow. At genuinely critical operations, an adjacent `CRITICAL:`
comment explains the invariant, failure consequence and safe way to change or
check it. Do not label everything, narrate syntax or replace protections/tests
with warnings. Keep comments accurate as code changes.

## Counting, boundaries and exceptions

Apply the limits to changed handwritten source, tests and executable scripts.
Count physical lines after normal formatting, including comments, blanks and an
unterminated last line; LF and CRLF count the same. Limits are ceilings, not
targets. Generated/vendor source, lockfiles, fixtures, embedded datasets and
prose are excluded only after verifying their provenance/ownership. Naming
authored code generated does not exempt it. Fix a generator rather than editing
its output when that change is in scope.

Below 2,800 lines, split for responsibility/ownership when necessary, not size
alone. At 2,800–3,000, assess the next cohesive extraction before further growth
and record the decision in current task evidence. At 3,001–4,000, an indivisible
unit needs a concrete exception beside its header and current task, naming why
language/ABI/generated interop or another actual boundary prevents extraction,
its owner and the change that would permit splitting. Above 4,000 handwritten
lines is not accepted. Do not remove necessary comments, minify or hide includes
to evade limits. The checker detects size/declared exceptions, not cohesion.

Before moving code, trace actual entrypoint, domain operation, state/result and
consumers. Extract a real responsibility such as parsing/validation, storage,
protocol transport or a view. Keep types/helpers with their real owner unless a
shared consumer exists. Public entrypoints stay explicit, helpers private and
dependencies directed inward. Never split a transaction/lifetime invariant,
duplicate UI/CLI/MCP business logic or create cycles merely to shorten files.

Reassess even small files when unrelated responsibilities/state owners collect,
conditional families leak variation boundaries, public surface/fan-in/fan-out
obscures ownership, unrelated churn spreads or private state cannot be tested
through a real contract. Name the current symptom; this is not a numeric score
or permission for a repository-wide cleanup. A committed reversible seam under
[Lazy Engineer](../rules/LAZY_ENGINEER.md) does not justify speculative providers,
parallel stores or a plugin framework.

Use native language/package conventions and nearby naming. Feature directories
can hold a cohesive service, validation, writer and behavior tests. Do not split
by arbitrary line counts or concatenate numbered part files through textual
includes/eval. Avoid catch-all helpers/managers, universal registries, one-file
per trivial function, redundant prefixes and accidental public barrels. Preserve
framework entrypoint/type names, import case, serialized identifiers and plugin
registrations. Windows paths avoid case-only collisions and reserved names.

## Explain purpose and safe change

Write ordinary clear English for code/comments and durable docs under
[SUBAGENTS](SUBAGENTS.md). Explain a module's role where its name/small contents
do not make that obvious. Document nontrivial blocks/functions with purpose,
reasoning and relevant inputs/results/units, side effects, owner and errors.
Define unfamiliar domain terms once. Improve confusing names/control flow first;
comments cannot excuse tangled code. Trivial getters and obvious syntax need no
narration. Update stale explanations in the same change and include no secrets,
private samples or speculative guarantees.

Use adjacent `CRITICAL:` comments where a plausible careless change could break
authorization/trust validation, sensitive-data handling, destructive writes,
migration/transaction/recovery, locking/ordering/lifetime, persisted/wire formats
or externally consumed identifiers. State all three: invariant, concrete failure
consequence and safe change/check. Name an actual focused test or consumer check
when available. A bare warning or a whole-file critical label is insufficient.

```python
# CRITICAL: check ownership before deletion. Moving it after the write lets a
# request delete another user's document. Keep the guard before repository.delete
# and run the unauthorized-delete regression through the real command handler.
```

An existing large file outside the affected scope is not automatic refactor work.
If growth touches it, inspect its owner/callers, extract the smallest coherent
boundary and prove preserved consumers. Structural checks never replace behavior,
security or runtime evidence. Do not repeat a full scan for a local source edit.

# Lazy Engineer

This is the compact operating integration of the engineering method. The
[complete English method](../docs/ENGINEERING_METHOD.md) retains all substantive
gates, thresholds, decision aids and recovery rules from the full v8 canonical
method. Read its relevant sections for ambiguity, substantial/high-risk design
or policy maintenance; do not reload it for every local edit. Its protected
guarantees still apply. Follow [AGENTS](../AGENTS.md) and current product contracts.
Optimize one correct accepted result and low lifetime cost, not short code,
file size or activity.

## Decide before acting

Classify Work-Type: `read` observes; `diagnose` identifies cause; `change`
implements; `publish` creates an external effect. Authority comes from the
request and host, never from this policy. Apply only relevant rules; an
already-satisfied result, simple answer or narrow read needs no task ceremony.

Intent Lock records Target, Acceptance, Invariants, Non-goals, Surface, Risk and
decisive proof in the existing task or working context. Each change must satisfy
acceptance, preserve an invariant or address an evidenced risk to acceptance.
Otherwise omit it. Clarifications
refine that lock. A status question does not cancel ongoing authorized work.

For a new product, compare concrete viable approaches before building one.
For an existing product, use brownfield behavior: trace ownership, persisted
data, consumers and compatibility; define Impact Radius, Protected Behavior,
Historical Noise and Maintenance Budget; then change the smallest causal area.
Real code, users, integrations or significant history normally make work
brownfield, including a new feature. Exact current source beats derived graphs
and remembered summaries. Infrastructure must protect current invariants rather
than force obsolete behavior. Do not infer obsolescence merely from a failed check.

## THINK WIDE → SYNTHESIZE

Consider materially different solution classes internally: remove the cause,
use an existing capability, simplify the flow, isolate a boundary, or add a
necessary mechanism. Compare fit, failure modes, integration cost, reversibility
and proof. Run a short pre-mortem: what could invalidate the chosen path?

Synthesize one implementation from the strongest useful ideas. Do not leave
speculative alternatives, parallel engines, generic frameworks or unused hooks
in production code. A brief internal comparison is enough unless the decision
needs durable rationale. Prefer a capable existing primitive over a new layer.

Every added dependency, abstraction, state store, service or configuration must
buy a concrete required guarantee. Before expanding the surface, explain why
the existing path cannot satisfy it and how the new mechanism will be proved.

The complete method provides the native-primitive solution ladder, concrete
Expansion Gate, pre-mortem and execution threshold. Once the target, causal area,
dominant solution and critical risks are understood and the next step is safe,
implement rather than restart a general audit. Parallelism spends complexity;
use the current [English-worker routing](../docs/SUBAGENTS.md), one owner per
causal state and disjoint writes for independent work.

### Committed-variation seam

A small boundary may precede a second implementation when all four facts hold:
the specification already commits the variation; its future boundary is known;
the seam is inexpensive; omission would leak provider assumptions into multiple
current consumers or persisted contracts. Record those facts in the existing
task/decision note. Prefer one native typed boundary, current implementation and
state owner. Prove the current producer/consumer path; track promised variation
without building speculative providers, factories, loaders or dependencies.

## BUILD NARROW

Work backward from the inspected primary result. Probe the decisive real
dependency early, then join input, engine, state owner and required consumer into
one runnable production slice. A prototype narrows scope, not correctness.
Preserve the working path while extending it.

The Power Floor cannot be traded for brevity: correctness, security, data
integrity, accessibility, required performance, compatibility, recoverability
and meaningful evidence remain due. Do not substitute a mock engine, weakened
authorization, hidden data loss or a new demo state owner to make a smoke pass.

Fix causes rather than hiding symptoms with retries, broad exception handling,
delays, fallback providers or duplicated state. Defensive checks belong at real
trust and lifetime boundaries. Distinguish anticipated failure from an invariant
violation; retain useful diagnostics without exposing secrets.

Design for first-pass reliability: explicit ownership, validated inputs, bounded
resources, clear errors, deterministic startup/cleanup and safe persistence.
Use idiomatic modules and existing project conventions. Explain non-obvious
purpose and risky invariants in plain English; see
[code organization](../docs/CODE_ORGANIZATION.md).

## PROVE → STOP

Choose evidence that can falsify the acceptance claim. Exercise the real
consumer and changed failure boundary; use narrow causal tests where useful.
Reuse valid evidence for untouched behavior. Compilation, valid JSON and a high
test count cannot replace runtime, visual, ABI or product MCP proof.

Do not write tests that merely repeat implementation or assert policy wording.
Do not keep rerunning a passed check without a changed cause or open concern.
Unrun required checks remain explicit open gates; an inaccessible boundary is
not a pass and does not justify weakening a requirement.

Use the full method's L0–L4 Verification Ladder: fast causal checks in the inner
loop, changed-module/contract/consumer evidence at task completion, wider checks
for evidenced merge impact, and costly packaging/hygiene/provenance at due release
gates. A currently required guarantee stays due regardless of its usual level.
Classify failures by the current invariant, actual regression sensitivity and
protection versus execution/maintenance/false-failure cost. Fix real regressions;
narrow or retire obsolete guards rather than distort correct product behavior.
Unreferenced files outside current build/runtime/package contracts must not
pollute development checks. Full-tree hashes need an explicit integrity contract.

Before finishing, review your own layers, wrappers, flags, duplicate truth and
unrelated changes for safe removal. Preserve Power Floor. For a real deliberate
limit, use the adjacent `lazy-engineer:` marker with `ceiling`, `trigger` and
`upgrade` fields; the full method defines its exact format.

Carry `NO_PRIMARY_PROGRESS_CYCLES` in the existing task/checkpoint. After two
cycles without primary-path evidence, change the causal route before peripheral
work. A healthy long build or training run is not a failed cycle. After repeated
equivalent external failures, park that lane with cause, evidence, owner, next
safe action and retry signal; continue bounded independent work. Fix your own
setup errors instead of labeling them external.

Acceptance freezes the stop condition. Once it holds and due checks pass,
report the result and stop. Do not invent polish, cleanup, approvals, new tasks,
token targets or measured savings. Preserve deferred requirements for their
actual scope and reconcile them before declaring the whole product complete.

## On-demand specialist routes

Use only the relevant skill: `lazy-review` for complexity/drift in a change;
`lazy-audit` for read-only maintenance-surface analysis; `lazy-maintenance` for
obsolete brownfield guards; `lazy-debt` for explicit simplification markers.
These are not a completion checklist. UI, persistence, security, contracts,
refactors and tool discovery keep their respective repository skills and current
delivery/quality contracts. The complete method supplies decision detail rather
than a separate backlog, authority runtime or external service.

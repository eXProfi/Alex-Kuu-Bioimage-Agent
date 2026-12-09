# Deliver the primary result

For a new product, run the [specification route](../.agents/skills/product-specification/SKILL.md)
first. The visual concepts and expanded product specification establish the scale
of the complete experience. The first slice selects a runnable path inside that
design. A lightweight demo can establish one implementation milestone; a studio
requires its end-to-end specialist workflows, command depth and final handoffs.

Build one production path from representative real input through the required
engine to an inspected user result and real product MCP. Probe its causal
prerequisites before expanding infrastructure. Planning, compilation, synthetic
metrics and incidental domain operations cannot substitute for the promise.

Keep one source-linked Outcome Contract in the specification or its existing
equivalent: who supplies which input, what valuable result they receive, the
required real engine, its actual consumer/inspection, the current minimum quality
and the gap to full acceptance. Preserve consequential unknowns with an owner;
resolve them when they change the next safe decision. If several outcomes matter,
choose one representative end-to-end case first and retain the others as required
scope. A supplied specification needs links, not a rewrite into template headings.

Apply the primary-result test: if secondary features disappeared, would this
result still show why the user wants the product? An interface shell, job ID,
log entry or incidental CRUD operation cannot close a generation, analysis,
training or other promised result. Inspect the artifact/state/answer with its
real consumer. A bounded direct engine probe may come first, but its path must
then be reused by the required user surface and product MCP in the same slice.

Decompose by outcomes and causal dependencies, not horizontal waves of all
schemas, then all backend, then all UI, then integration. A prerequisite names
the concrete missing guarantee, the runnable outcome it unblocks and why an
existing smaller path cannot supply it. Until the first result works, remove its
next missing link, repair a protected failure or close a gate actually due now.
Future catalogs, graph completeness, dashboards and speculative packaging are
not prerequisites without that causal reason. Fixed representative input can
defer input authoring only when authoring is outside the slice and unavailable
controls are clearly unavailable. It cannot replace the required real engine.

The first slice includes working native [entrypoints](ENTRYPOINTS.md); a README
command is not a Windows BAT launcher. Keep the path runnable through later
increments. Template/docs-only work does not invent a product MCP or engine.

Keep user-facing instructions reproducible with that slice: actual purpose,
prerequisites, native quick start, configuration/permissions, outputs and log
inspection, known limitations and recovery. Replace template placeholders with
tested commands when behavior exists. A static project-tree guide or README
claim is neither a launcher nor acceptance evidence.

## Same application, same authority

Use the official MCP SDK for the selected stack, standard negotiation and a
supported transport. Local stdio is the default when appropriate; stdout is
protocol-only. Embedded, companion or device bridge designs are allowed, but
UI and MCP use the same authorized public operations and live state owner.
Separate processes use supported IPC/API, not copied logic or a demo database.

Cover implemented workflows, reads/navigation, settings, import/export,
lifecycle/control and results/diagnostics. Maintain the capability map in the
specification. Do not advertise fake tools or offer shell/eval backdoors.
Record reproducible client command/args/env/cwd, real `initialize`, `tools/list`,
`tools/call`, and inspected result/log access. Configuration alone is not proof.

Async work reports correlation ID, status, result and error. Bound polling/log
ranges, expose cancellation only when real, and retain details needed for
diagnosis while redacting secrets. Authentication and grants match the user path.

## Prove the selected product

| Product | Required real evidence |
|---|---|
| Desktop | Accessible running window, representative primary action and inspected result. Unimplemented controls are unavailable, never fake-success. |
| Web | Real framework server or safe public-only loopback server, readiness URL, usable browser flow and applicable desktop/mobile layouts. |
| CLI/service/library | Real public command, endpoint or consumer example, plus the product MCP companion/bridge. |
| Training | Authorized representative data, real preprocessing, forward/backward/optimizer updates, finite loss, saved weights/checkpoint, reload and inspected inference. Record seed/steps/data/resources/metrics. |
| GPU/device/external engine | Actual required target, or explicitly limited supported emulator proof. Missing hardware/credentials leaves its gate open. |

Reduce training steps/data volume when appropriate, not the required model or
optimizer into synthetic numbers. Inference-only products need no invented
training path. Native products need no browser merely for ceremony; headless
products need no invented UI.

## UI, security and risk

Actually view supplied [UI originals](UI_DESIGN_REFERENCES.md), implement the
required composition and inspect the running result. Capture **and view** the
affected window states. Keyboard/focus, loading/empty/error, declared locales,
fonts, first visibility, responsive constraints and reduced motion are due when
affected. A screenshot of source, DOM assertions or an MCP call cannot prove UI.
Use [APP_UI_RULES](APP_UI_RULES.md) for continuity, panels and splitters.

The default web accessibility target is WCAG 2.2 AA; native work uses platform
semantics and applicable WCAG2ICT guidance. Prove affected labels, keyboard,
focus, contrast/errors and required assistive behavior. A scanner or screenshot
alone does not establish full conformance or observed human usability.

Review unfamiliar entrypoints/install hooks and package provenance before
execution. Validate untrusted input before effects, use least privilege, keep
secrets outside the repository and preserve firewall/antivirus. Storage changes
need applicable atomicity/recovery/migration proof; concurrency changes need
ordering/cancellation/race proof; distribution needs real packaged resources
and clean startup. ML quality uses actual inputs and stated criteria.

Test the changed risk with meaningful causal evidence. Reuse compatible warm
builds and unchanged checks. Keep long release/GPU/load gates at their actual
stage; required unrun checks remain open. Stop once scoped acceptance and due
checks hold. Before product completion reconcile every requirement, including
deferred ones, under [DoD](DoD.md).

## Admission, checkpoints and cumulative progress

The latest explicit user priority controls scheduling within protected
constraints. Otherwise choose a current safety/data-integrity failure or
indispensable primary-path blocker, then the first real result, remaining
required outcomes, due hardening/release gates, and optional polish. Numeric task
order and how easy an improvement looks do not determine value. A new fix/test
or hardening increment needs a failing required scenario, evidenced current
risk or explicit due gate in Delivery Check `Why now`, including its causal
connection to the selected outcome. Do not reopen accepted behavior solely
because another possible test or unchecked policy clause was noticed.

Freeze acceptance and the stop condition before implementation. Set a positive
cycle budget to a result or decision in the existing task; 30–60 focused minutes
is a useful starting checkpoint, not a universal deadline. Aim to make the first
decisive real engine/result attempt early, often within 15–30 focused minutes.
Read required sources and make necessary safety/contract decisions first. A
planning-only request ends at the requested plan. Measured generation, download,
training or build progress may outlast the checkpoint without being a failure.

At each completed cycle, record the actual primary-path change, evidence, exact
blocker and next decisive action. `NO_PRIMARY_PROGRESS_CYCLES` increments when
no required runtime step was newly proved and no concrete blocker was removed
with its affected path exercised. Documents, more tests, graph refreshes, plans,
new error messages, task switches and compaction alone do not reset it. For
non-product work, use the requested observable result rather than inventing a
runtime. Carry the count and last evidence in the existing task/state.

Two consecutive cycles without primary progress require a causal route change
before more peripheral increments. State the new hypothesis/action and expected
evidence, or the confirmed external cause, owner, next safe unblocking action,
retry signal and limit on independent work. Revisit that plan at the next
checkpoint or named secondary outcome. Different agent-controlled launch,
fixture or build failures do not reset the count or become external blockers.
After two equivalent failures, or a bounded diagnosis period without a new
signal, stop blind retries. Preserve the failing input and change the route;
retry a parked lane only for a materially new testable signal. Healthy long
work with measured progress continues without duplicate processes or restarts.

Budget pressure narrows optional breadth or this iteration's scale, never agreed
semantics, required engines/providers, protected quality or total product scope.
A checkpoint prompts a decision and useful authorized work, not a fake pass or
automatic stop. Once a slice passes, close it and choose the next required
outcome; new mandatory defects still get fixed. See [engineering workflow](AGENT_WORKFLOWS.md)
for source/proof reuse and expensive-run preflight, [hypothesis checks](HYPOTHESIS_CHECK.md)
for consequential uncertainty, and [conditional quality](PRODUCT_QUALITY.md) for
the due lifecycle risks. Prototype runnable, feature accepted and product
complete remain distinct claims.

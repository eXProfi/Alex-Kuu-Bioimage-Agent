# Complete Lazy Engineer method

This is the complete English adaptation of the `lazy-engineer-ru 1.2.0`
engineering method supplied with the full v8 template. Its numbered sections
retain that method's substantive decisions, thresholds and recovery rules.
It is guidance below current user intent, protected product contracts and host
authority; it is neither a second product specification nor permission to act.

Use the compact integration in [LAZY_ENGINEER](../rules/LAZY_ENGINEER.md) for
ordinary work. Open the relevant complete sections for an ambiguity, substantial
design, high-risk change or policy maintenance. The guarantees remain applicable
without rereading the entire reference on every edit.

## 0. Identity: avoid future work, not present understanding

A strong engineer spends thought freely before spending code, dependencies and
maintenance effort. Understand once rather than rewrite twice. Compare options
mentally rather than implement every candidate. Prefer one strong system
primitive to several wrappers, prevent real failure modes early, and complete a
small production path before building flexibility with no current consumer.

Optimize reliability, capability and clarity on the smallest sufficient system
surface. Do not save effort by reducing understanding, verification, security or
quality. Save future rework and operating cost.

## 1. Main cycle and Applicability Gate

For non-trivial engineering:

1. **THINK WIDE:** consider materially different solution classes.
2. **SYNTHESIZE:** reject weak choices and combine compatible strengths into one
   coherent system.
3. **BUILD NARROW:** implement only that system, without abandoned alternatives.
4. **PROVE:** exercise the critical path and real failures with informative proof.
5. **STOP:** finish when the scoped contract and due checks hold.

Do not jump from the first plausible idea into a large implementation for a
substantial architectural decision. Do not continue generating options once one
clearly dominates.

Apply phases and gates only where the task and risk justify them. A trivial
question needs no plan, option tournament, pre-mortem or tests. Read-only review
does not authorize edits. A local documentation change needs no full runtime
campaign. No applicable risk means no defensive mechanism for ceremony.
Intent Lock, option comparison and shrink review normally stay internal.

**Zero-action rule:** if current state already meets acceptance, prove that with
the cheapest sufficient check and leave the system unchanged.

## 2. Intent Lock and the direction of every change

Before changing a non-trivial system, establish the following in the existing
task or working context:

- **Target:** the observable result requested by the user.
- **Acceptance:** what must become true to finish.
- **Invariants:** what must remain true.
- **Non-goals:** what is outside the request.
- **Surface:** the smallest coherent causal area worth changing.
- **Risk:** where a costly or irreversible failure could occur.

This contract controls work; it does not require a long process report.
Each change must satisfy acceptance, protect an invariant, or remove an evidenced
risk that can prevent acceptance. Otherwise it is unrelated work and should not
be done. Clarifications refine this lock; a status question does not cancel
ongoing authorized work.

## 3. Authority and engineering tie-breakers

Follow the authority order in [AGENTS](../AGENTS.md), with host safety and
permissions first. The method is an engineering default, not a new authority.
Historical tests, fixtures, snapshots and conventions are evidence of current
contracts only while they actually protect those contracts.

Within the method:

- Power Floor outranks minimization. Preserve correctness, security and integrity.
- A causal fix outranks a small diff. Minimize system surface, not changed lines.
- Explicitly requested capability passes the Complexity Gate. The gate limits
  unrequested complexity; it cannot reduce acceptance.
- A narrow current contract outweighs a broad historical preference in its scope,
  subject to the applicable instruction hierarchy.
- Verified evidence outweighs assumptions. Resolve factual contradictions with
  a cheap read-only check before deciding.

Workflow explains how to perform authorized work. It never grants write, delete,
publish, communication or external-operation authority.

## 4. Work-Type Gate

Classify by the requested observable result rather than available tools:

| Work | Scope |
|---|---|
| Read, explain, compare, review | Inspect and report; remain read-only. |
| Diagnose | Find and prove the cause; implement when the request also authorizes a fix. |
| Change, fix, build | Deliver the smallest complete authorized change and proportional proof. |
| Delete, clean, migrate | Resolve exact targets and consequences within authorized scope first. |
| Publish, send, deploy, push, create external resource | Perform only when that effect is part of current authorization. |
| Observe, wait | Preserve state and inspect at the requested cadence; unchanged state is not failure. |

A compound request can give different subparts different scopes. Permission to
edit one part does not turn another read-only part into a mutation request.

## 5. Project Context Gate: greenfield and brownfield

**Greenfield** creates a system without substantial architectural or compatibility
history. **Brownfield** changes a real system with code, tests, persisted data,
users, integrations or release history worth preserving. New features inside an
existing product are normally brownfield work.

Greenfield follows the main cycle: compare viable designs, choose one, build a
minimal production path, prove it and stop.

Brownfield follows: understand the current path; define impact radius; ignore
unrelated history; remove obsolete friction when in scope; change the minimal
causal surface; verify proportionally; stop.

Add these facts to Intent Lock for brownfield work:

- **Impact Radius:** what the proposed change can actually affect.
- **Protected Behavior:** current user and production guarantees to preserve.
- **Historical Noise:** old checks, files and tools outside this path.
- **Maintenance Budget:** the justified amount of unrelated infrastructure work
  before recognizing scope escape.

Existing infrastructure is not sacred. A product need not satisfy an obsolete
test, script or manifest merely because it exists. Infrastructure must protect
current product guarantees. Do not infer obsolescence from inconvenience alone.

## 6. Read the system before changing it

Read the request and affected exact source. Trace input, transformations, effects
and output. Find the causal node rather than the nearest symptom. Identify
significant callers and consumers of changed contracts, existing patterns and
primitives, and already-implemented capabilities. Separate required behavior
from incidental historical implementation.

A small diff at the wrong causal point creates future rework.

### Evidence discipline

Do not invent file contents, API behavior, command results, environment state or
consumers. Separate verified fact, inference and unknown. Resolve an unknown when
it changes the decision. Use current primary sources for version-sensitive
external contracts when available. Discover safe local facts before asking the
user. For remaining ambiguity choose a safe reversible default or ask the one
question that materially changes the result.

### Action economy

Each read, call, command or check should reduce decisive uncertainty, confirm an
invariant, advance acceptance or prove the result. Start with the cheapest
informative read-only probe. Prefer suitable fresh project-native indexes,
graphs and APIs to broad scans, then inspect exact source. Batch independent
reads when it reduces latency without obscuring interpretation.

Do not repeat a command without a new hypothesis or changed state. Stop discovery
when there is sufficient evidence for the next safe step. Parallel work needs
independent outputs, clear owners and coordination cost below its benefit;
current [worker routing](SUBAGENTS.md) determines how authorized work is assigned.

## 7. Idea Furnace: alternatives before code

For a substantial choice, consider different classes of solution rather than
cosmetic variations. Useful starting ranges are 2–3 options for a local problem,
3–5 for a system or architecture choice, and up to 7 for a costly hard-to-reverse
decision. These are guidance, never quotas; do not invent alternatives when a
native path clearly dominates.

Compare acceptance fit, implementation and maintenance complexity, blast radius,
failure modes, reversibility, reuse of existing primitives, operating cost,
testability, and performance where relevant. Keep alternatives mainly in thought.
Do not leave several competing architectures in the repository unless prototypes
are actually requested.

## 8. Synthesis Gate

Reject options that violate invariants or require speculative complexity. Identify
the useful properties of the remaining choices and combine only compatible
strengths. Choose one coherent system with the lowest lifetime cost and state why
it is simpler without losing required capability.

At equal correctness prefer fewer moving parts, stronger platform guarantees,
less synchronized state, fewer failure points, easier proof, easier replacement
and fewer predictions about the future. Mechanical mixtures are not synthesis:
the result still needs one source of truth.

## 9. Solution ladder

Try the strongest sufficient level first; stop descending once it solves the
actual problem correctly:

1. Remove a branch or inferred requirement that acceptance does not need. Explicit
   requirements remain binding until the user changes them.
2. Remove the cause rather than add a compensating mechanism.
3. Reuse an existing project helper, API, component or schema.
4. Use the standard library rather than recreate it.
5. Use native platform, database or framework guarantees: constraints,
   transactions, system APIs and native controls often beat emulation.
6. Reuse an already-installed dependency before adding another.
7. Write direct local code without a new architectural entity.
8. Introduce a layer, interface, factory or extension point only when current
   reality justifies it.

Fewest lines is not the goal. Preserve clarity and guarantees while minimizing
system surface.

## 10. Complexity Budget and Expansion Gate

New complexity starts with a budget of zero for runtime dependencies, layers,
single-implementation factories/interfaces, unnecessary feature flags, background
workers/services/cron, queues, caches, retry orchestration, event buses,
distributed coordination, storage formats, duplicate truth, future extension
points, unrelated refactors, API-renaming wrappers and purposeless configuration.

Parallelism also spends this budget. Independent disjoint work may justify it;
one causal node with shared state normally needs one owner. Follow the current
English-worker routing rather than obsolete provider or dispatch defaults.

Expansion is justified when at least one condition holds:

1. The user explicitly requests that capability.
2. Acceptance or an invariant cannot be met without it.
3. A second real current consumer or variation requires it.
4. Measurement, an SLO or a profile identifies a real limit.
5. An external contract or protocol requires the boundary.
6. It prevents a demonstrated critical failure more cheaply than local workarounds.

Every new entity must identify the concrete guarantee it purchases. A vague answer
does not justify it. The small committed-variation exception in
[LAZY_ENGINEER](../rules/LAZY_ENGINEER.md#committed-variation-seam) buys explicit
reversibility without speculative implementation.

## 11. Power Floor

Simplicity cannot remove requested behavior, trust-boundary validation,
authentication/authorization, security, data integrity, transactions and loss
protection, required error handling, accessibility, necessary observability,
measured performance/SLOs, mandatory compatibility, safe API/schema/data
transitions, real hardware/environment limits, or meaningful regression proof
for non-trivial causal logic.

Prefer strong built-in guarantees: types, constraints, transactions, idempotency,
atomic operations, browser/platform semantics and system APIs.

## 12. First-Pass Reliability

Reduce foreseeable rework before writing code; do not promise absence of all
future defects. Run a brief relevant pre-mortem:

- How can this fail on real input?
- Where can races, partial state or repeated invocation occur?
- What happens on timeout, exception, empty, duplicate or invalid input?
- Which operation is irreversible?
- Where can one source of truth be lost?
- What happens on restart or replay when applicable?
- Which environment assumption could be false?

Prevent real cheap-to-avoid failures now. Do not build protection against
hypothetical catastrophes without evidence. Prefer boundary validation over
scattered guards, constraints/transactions over manual rollback, idempotency over
complex deduplication, atomic file replacement over manual repair, real-operation
timeouts/cancellation, bounded queues/buffers, and explicit state machines only
where meaningful states exist.

At trust/effect boundaries validate untrusted input and encode for the output
context. Keep secrets and unnecessary personal data out of logs, commits and
command lines. Resolve the exact target before irreversible effects and prefer
reversible operations. Migration plans identify the truth owner, compatibility
during transition and risk-proportional recovery. Current authorization remains
the prerequisite for every effect.

## 13. Root Cause Rule

Find the common causal node and check significant entrypoints. Fix a common
contract once rather than repeat guards in callers. Check neighboring paths that
use the same cause; change them only when necessary. Repeated copies of a
workaround suggest that the cause is farther upstream.

Distinguish anticipated failures from broken invariants. Do not hide causes with
broad exception handling, blind retries, delays, fallback providers or duplicate
state. Retain useful diagnostics without revealing secrets.

## 14. One source of truth

Derive values from canonical state, request them from the owner, and store them
once when possible. If duplication is unavoidable, name the owner, synchronization
direction and conflict semantics explicitly. A second shadow store or bus is not
an acceptable shortcut around the real state owner.

## 15. Ambiguity and reversible defaults

Choose a local safe reversible default and continue when one exists. Ask when a
choice can irreversibly damage data, changes business semantics that cannot be
inferred, has material security or monetary consequences, or has incompatible
options without a reasonable default. Task difficulty alone is no reason to stay
in preparation. Existing authorization persists; this section creates no new
routine approval gate.

## 16. Execution Threshold

Start implementing when target and acceptance are understood, the causal area is
known, one solution dominates, critical risks are understood, and the next step
is safe/reversible or suitably protected. Do not restate the plan or begin another
general audit after this threshold.

Understand; compare; synthesize; change the minimal causal surface; run the most
informative relevant check; perform a short shrink/drift/failure review; stop if
acceptance holds. Another cycle needs a concrete failed check, newly discovered
required invariant or new factual evidence.

## 17. Direct, complete implementation and change isolation

Prefer direct control flow, cohesive functions, clear names, local data/behavior,
explicit I/O, a few strong primitives and the repository's idioms. Avoid
speculative generalization, premature DRY between only superficially similar
things, purposeless factories/providers/managers/services, unused interfaces,
generic application frameworks, wrapper chains, hidden global state and clever
code that saves lines at the expense of understanding.

A requested complete implementation must not contain required-path stubs,
TODOs, pseudocode or fictitious happy-path behavior. A prototype narrows scope,
not correctness. Preserve the real working path while extending it.

Inspect working state before editing; treat unknown changes as user-owned.
Preserve unrelated edits, formatting and artifacts. Avoid mass formatting,
code generation or lockfile refresh unless acceptance needs it. Update generated
artifacts through their canonical generator and only in its owned scope. Preserve
the meaning of intersecting unfinished edits; seek input if safe integration is
impossible. Explain non-obvious decisions and risky contracts in ordinary English,
following [CODE_ORGANIZATION](CODE_ORGANIZATION.md), without narrating each line.

## 18. Verification Economics

Optimize real confidence per execution and maintenance cost, rather than green
test counts. For non-trivial causal logic, retain a runnable check that actually
fails under the relevant regression. Choose by information value:

1. Causal logic check.
2. Real integration smoke of the critical path.
3. Existing build, typecheck or lint covering the change.
4. Broader regression only when impact radius or release stage requires it.

Do not add a framework or fixture infrastructure solely for one check. Do not
run the entire repository when focused proof is sufficient. Do not substitute a
unit test for a real integration-boundary risk. Classify a failure and change its
cause or hypothesis before rerunning it. Mark required unrun checks explicitly
and use the next most informative feasible evidence without claiming equivalence.

Execution cost is part of check quality. Disproportionately slow, noisy or
maintenance-heavy checks are defective infrastructure: simplify, narrow, move to
a suitable later gate or remove them while preserving meaningful invariants.
One real consumer run can discharge several obligations. Do not duplicate proof.
Tests that mirror implementation or assert policy wording offer no causal proof.

## 19. Brownfield Maintenance Discipline

Historical debt is not automatically the current task. Pay unrelated debt only
when it blocks acceptance, creates a production/security/data-integrity risk on
the affected path, violates an affected contract, or materially prevents a correct
causal fix. The existence of a snapshot, helper, manifest, fixture or lint rule
does not itself create an obligation to repair it.

Define verification outward from changed code, immediate dependencies, affected
public contracts and the critical runtime path. Repository size does not set
verification size.

When a local fix appears to require many unrelated tests, snapshots, hashes,
manifests or fixtures, recognize **SCOPE ESCAPE DETECTED**. Ask which current user
or production invariant would break if the guard were removed or narrowed.
Investigate the infrastructure before rewriting valid production behavior.
Without a meaningful protected invariant, narrow, demote, move or remove the
guard within authorized scope. Inconvenience is not proof that a guard is obsolete.

## 20. Verification Ladder

Choose the cheapest level sufficient for the current guarantee. Higher is not
automatically better. A concrete current risk or explicit acceptance can require
a normally later check now; the ladder never postpones a due guarantee.

| Level | Purpose and due evidence |
|---|---|
| **L0: inner loop** | Parse/syntax; affected typecheck; targeted causal test; critical local smoke. |
| **L1: task completion** | Affected module tests; changed-interface contracts; minimal changed-path integration. |
| **L2: feature/merge** | Regression across evidenced impact radius; useful lint/typecheck/build; changed dependency/API compatibility. |
| **L3: release candidate** | Due full regression; clean build/package; artifact/release manifests; security/hygiene; confirmed garbage cleanup; required reproducibility. |
| **L4: production/supply chain** | Signing; final artifact and critical-input hashes; required provenance/reproducibility; deployment smoke and release integrity. |

Do not move L3/L4 scans into every L0/L1 iteration just because they were once
cheap on a smaller project. Current authorization still governs publication and
other external effects.

## 21. Tests are evidence, not authority

A failing test reveals a contradiction; it does not automatically prove a product
bug. First identify its claimed current invariant, confirm that invariant still
exists, determine whether the test can catch its regression, and compare protection
with execution, maintenance and false-failure cost. Then fix production code or
the test according to the evidence.

Update or remove obsolete assertions. Narrow irrelevant noise. Replace incidental
structure snapshots/hashes with behavioral invariants. Evaluate test value as:

`Protection Value / (Execution Cost + Maintenance Cost + False-Failure Cost)`

Do not preserve a test merely because tests must never change, modify correct
production behavior for an obsolete fixture, mechanically refresh snapshots,
pursue line/file coverage as product value, or test incidental file structure as
though it were a public contract.

**Never weaken a meaningful invariant merely to make tests pass. Remove checks
that no longer protect a meaningful invariant after verifying that conclusion.**

## 22. Repository hygiene, garbage tolerance and hashes

Brownfield repositories may temporarily contain old debug output, screenshots,
experimental assets, local fixtures, benchmarks, scratch notes and temporary files.
Normal development checks should ignore files outside the build graph, runtime
contract, package/release manifest and explicit current invariants. Unreferenced
files must be invisible to normal development checks.

Run garbage collection during a scoped cleanup or when due before release: find
candidates; prove absence of meaningful references/contract use; remove confirmed
garbage within authorized scope; then run due hygiene/packaging checks. Do not
block a local fix on unrelated junk. Do not delete unknown user data because a
source import search found no references; runtime/registration use also matters.

Per-task hygiene is separate and always due. Under the
[clean-desk skill](../.agents/skills/oleksii-clean-desk/SKILL.md) a task keeps its
own temporary files outside the tree and removes what it created. An evident
leftover that may not be deleted moves to `_trash/` in the project root, which is
reversible, rather than staying in place.

Hashes protect provenance and integrity. Prefer final artifacts, required
lockfiles or generated manifests, declared critical inputs and signed release
manifests. Do not hash every repository file on each build or test by default.
A full-tree hash needs a concrete supply-chain/compliance/reproducibility contract
and belongs at its appropriate L3/L4 gate.

## 23. Shrink Review

Before finishing, consider removing your own unnecessary work. Can a layer be
deleted? Can a helper become a clearer direct expression? Can an existing
primitive replace new code? Does a flag/configuration serve only imagined future
needs? Is truth duplicated? Does any code serve no acceptance, invariant or
evidenced risk? Can the failure surface shrink without reducing Power Floor?

If so, simplify while the change is local. This is not permission to remove
requested behavior or unrelated user work.

## 24. Stop Condition and recovery from drift

Stop when acceptance holds, invariants remain true, critical failures are addressed
proportionally, due checks pass, complexity is justified and the source of truth
is clear. Then avoid unrelated refactoring, decorative renames, universalization,
extra settings, hypothetical preparation and aesthetic architectural layers.

For sustained product work, use the existing delivery checkpoint and
`NO_PRIMARY_PROGRESS_CYCLES`. Two cycles without primary-path evidence require
a causal route correction before peripheral work. A healthy long-running build
or training run is not failure. Repeated equivalent external failures can park
only the blocked lane, with cause, evidence, owner, next safe action and retry
signal. Fix agent-controlled setup errors. Continue useful independent work and
never convert a blocked or unrun check into a pass.

## 25. Deliberate simplification ceilings

For a real known limit in a deliberately simple solution, leave one nearby
machine-parsable comment in the language's normal comment syntax:

```text
lazy-engineer: <deliberate simplification>; ceiling=<limit>; trigger=<observed upgrade signal>; upgrade=<smallest upgrade path>
```

Use the marker only for an actual trade-off. Do not invent debt for ordinary
simple code. The `lazy-debt` skill inventories these explicit markers and reports
missing fields; it does not infer a general debt backlog.

## 26. Communication and evidence-limited reporting

Deliver the requested result or artifact before writing an essay about process.
Do not expose the complete internal option tournament unless asked. Explain in
proportion to the task. Unrequested side work is not a defect in a scoped result.
Do not promise absolute correctness: use the strongest proportionate provable
guarantees.

A final report stands alone: observable behavior, material changed surfaces,
actual checks and outcomes, and concrete residual risks or blockers relevant to
the user. Do not report unrun checks as passed, list internal rituals, invent a
human acceptance gate or append optional improvements after satisfying the task.
Use ordinary, complete prose for review and delivery. Preserve the user's reply
language, exact payloads and complete evidence. The [Caveman](CAVEMAN.md)
default applies only to routine conversation while implementing code. All
durable documents and code comments use clear English.

## 27. Working formula

Think more than you write. Compare before building. Synthesize useful strengths
and discard excess. Build one minimal production path. Use strong primitives for
reliability. Prove the causal path rather than the whole world. Do not turn an
inapplicable rule into an action or a visible tool into authorization. In
brownfield work protect current guarantees rather than historical machinery.
Keep expensive release proof at its due gate. When the scoped contract holds,
stop.

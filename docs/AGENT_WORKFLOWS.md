# Engineering workflow and recovery

This on-demand reference expands [Lazy Engineer](../rules/LAZY_ENGINEER.md),
[delivery](DELIVERY.md), [tasks](TASK_LIFECYCLE.md) and [handoff](HANDOFF.md).
It is not another policy runtime, task registry or mandatory startup reading list.
Optimize one accepted result including retries, review, integration and elapsed
time; prompt length, compression percentages and occupied worker slots are not
success metrics.

## Start the current request

Classify Work-Type and applicable boundaries. Lock the observable outcome,
allowed subsystem/files, protected behavior, current authorization and decisive
proof. Select quick change or full task before creating paperwork. At bootstrap,
read the complete specification and supplied requirements; later work reads the
affected contracts and reuses verified context. Link the Outcome Contract and
work backward from real consumer inspection to the first unproved causal link.

Read relevant durable notes, decisions, restrictions and prior lessons in the
same `knowledge/` vault. A dashboard helps cross-cutting orientation; historical
daily notes and the whole vault are not task startup context. Unknowns remain
TBD with an owner. For UI, actually view the originals and reuse valid analysis
under [UI_DESIGN_REFERENCES](UI_DESIGN_REFERENCES.md). Analyze later screens when
due. Backend/docs work creates no empty visual artifact.

Discover the smallest useful live tools through [TOOLS](TOOLS.md). Tool catalogs
and configuration files do not prove runtime success. Use scoped source reads
for isolated lookup; fresh relevant graph relationships can narrow impact.
Unavailable development tools do not postpone a feasible real product attempt.
No automatic install, host configuration rewrite, background watcher or provider
call follows from this document.

Before the first write, start the
[clean-desk](../.agents/skills/oleksii-clean-desk/SKILL.md) run and keep its
scratch path with the working set; close it with the task.
For sustained work, activate one ready card and preserve ignored active state.
Detail the first outcome and indispensable prerequisites; future scope may stay
coarse. Use [SUBAGENTS](SUBAGENTS.md) for English-worker routing, frozen contracts,
disjoint ownership and integration. Optional [DeepSeek](DEEPSEEK_WORKER.md) is a
selectable backend only when explicitly authorized; native workers remain the
default. Worker completion is bounded candidate evidence, not product acceptance.

## Reuse exact reads and proof

Keep a decision-sized working set in the existing task/state: latest steering,
paths/ranges read, source identities, changed inputs, proof artifact and next
action. Do not create a second transcript or write a checkpoint for every call.
Reuse an exact read while its relevant source is unchanged and still in context.
After context loss, compare saved hashes or inspect the current diff before
consequential reuse. A path, old summary or task ID alone cannot prove freshness.

A prior check applies only to its source/dependencies, argv, toolchain/profile,
environment and fixture state. A timestamp or cached exit code is insufficient.
Do not cache mutable UI, clipboard, authorization decisions, network responses
or process/window identity as current truth. Invalidate only affected evidence;
do not rehash the whole repository or repeat all tests to reuse one unchanged
result. Reopen the exact affected source before edits and acceptance.

Bound potentially large calls at the producer by path/symbol/topic, pagination,
range or result limit. Preserve large originals once, outside committed product
history. When available, `scripts/slice_tool_output.py` creates exact ranges or
bounded diagnostic slices with content identity and truncation metadata. A
snapshot is historical evidence, not live source. Use [Headroom](HEADROOM_MCP.md)
only for still-bulky eligible transient output, never exact contracts or patches.
Keep required durable evidence outside disposable caches. No automatic cleanup
or advertised universal savings follows from local caching.

## Preflight costly runs and prove the changed boundary

Before an expensive build/smoke, inspect only actual prerequisites: executable
path and build revision/profile, launcher target handling, runtime/state-owner
readiness, fixture existence/mutable state and native/headless/client contract.
Check disk/resource headroom when exhaustion is plausible. Fail early on a
missing prerequisite rather than waiting through render/protocol timeouts.
Record reusable facts beside the command in the existing task/checkpoint; do not
build a general preflight framework or rerun unchanged checks.

Reuse compatible warm build targets. Isolate mutable QA data independently.
Create a new target only for a demonstrated lock, toolchain/configuration
incompatibility or resource constraint, recording why. Do not clean/rebuild
dependencies for every increment. Use check/typecheck, targeted tests and dev/QA
builds while iterating. Release/LTO, packaging and full production rebuilds belong
at their actual gate. If a development route cannot exercise a required boundary,
use the smallest real native QA profile/probe, then run the release gate once
the path works.

Choose checks from the actual diff, causal risk and real consumer. One to three
causal tests, one changed-path runtime smoke and the narrowest static check are
useful starting points, never a cap. Security, parsers, migrations, concurrency,
recovery and destructive behavior need their due evidence under
[PRODUCT_QUALITY](PRODUCT_QUALITY.md). Group related fixes to one contract, run
targeted checks while editing, and run the full affected set at integration or
handoff. Do not replay a full product journey for every leaf edit. A backend-only
change does not automatically trigger all unchanged desktop/mobile screens;
visible or user-surface changes still require real captured-and-viewed UI proof.

For long commands, select a progress-inspection checkpoint matching expected
cost. Useful starting triggers are 30 seconds for a source search, three minutes
for check/typecheck, five for targeted tests and ten for a dev build. These are
inspection triggers, not universal timeout/acceptance limits. Inspect command/PID
identity and actual progress. Extend productive work within a bounded plan.
Terminate only stale processes owned by this run and authorized for cleanup;
never kill another person's process or launch a duplicate while the first runs.

Batch task-index changes, evidence links, narrative docs and relevant durable
knowledge at a completed slice and before handoff. Canonical changed contracts
remain atomic and consistent; batching does not waive them. A local edit need
not create a daily note. Do not repeat broad governance after each source edit.

## Recover current intent after compaction

After context replacement or a summary-only resume, audit the current request
before replaying actions. Read retained user messages chronologically; the
latest applicable message steers unfinished work unless it clearly cancels or
replaces it. A status question does not abandon the referenced task. Compare
intent with the summary, fresh handoff and actual workspace/external state.
Summaries, plans and task files recover facts; they do not select user priority
or grant authority.

Rebuild the request lock: outcome, scope, protected constraints, completed work
and exact next action. Already completed work stays closed unless reopened by
the user. If intent is partially missing, rank retained task-bearing user
messages first, subsequent diffs/actions/evidence second, and mutually consistent
fresh checkpoints third. State the best-supported assumption and continue the
nearest useful reversible action. Missing authority for an irreversible/external
step blocks only that step; continue safe independent work.

Use [HANDOFF](HANDOFF.md) to verify current source/evidence fingerprints. Do not
replay pending writes merely because a summary says so. Reuse policy/skill reads
from the current request epoch unless relevant files/scope changed, a contradiction
requires exact text, or the checkpoint cannot establish what was read. Reopen
source about to be edited; do not reload every policy and historical note to
reconstruct the session. Native context metrics, when exposed, are measured
usage; a local instruction audit or compression ratio is not host context.

Carry cumulative primary progress and parked-lane limits across recovery under
[DELIVERY](DELIVERY.md#admission-checkpoints-and-cumulative-progress). No new task,
error message, compaction or healthy long operation resets the counter. Finish
the atomic write, preserve owned process state/open checks, inspect the diff,
seal the handoff and report its exact next safe action. Stop when scoped
acceptance and all due gates hold; do not invent polish or a human review gate.

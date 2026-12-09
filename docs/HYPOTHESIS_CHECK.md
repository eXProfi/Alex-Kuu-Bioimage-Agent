# Decision Hypotheses

## Purpose And Applicability

Before committing to a solution, distinguish the required outcome from assumptions
about value, usability, feasibility, quality, viability, integration or performance.
A Decision Hypothesis is a consequential, unverified claim whose rejection would
change the next build, workflow, technology or scope decision. Apply this check
only when such a claim exists. Known requirements, routine fixes, established
compatibility and mandatory security/accessibility work need no invented
hypothesis or discovery task. Reuse current relevant evidence before experimenting.

This document owns the conditional learning loop; [DELIVERY](DELIVERY.md) owns
product delivery. Use the existing task, specification and research notes, not a
second hypothesis registry, service, scoring system or mandatory discovery phase.

## Requirement Provenance And Authority

Use the requirement map in [requirements map](TECHNICAL_SPECIFICATION.md#requirements-map).
Keep origin and evidence separate: an explicit requirement may still be technically
unproved, and a measured implementation may still have no evidence of user value.

- Origin: `explicit` (operator or protected contract), `inferred` (agent inference),
  or `TBD` with source/owner. Do not relabel an explicit requirement as optional.
- Evidence status: `verified`, `hypothesis`, `unverified`, or `TBD`. A verified
  claim names the exact claim, evidence and its case/environment limits. Mark
  stale or contradictory evidence unverified and link the previous result.
- Explicit requirements stay binding regardless of evidence status. Test an
  uncertain means of meeting them; do not experiment on whether to obey them.
- An inferred optional solution can be simplified or dropped within authorized
  scope. Changing an explicit outcome, protected constraint or required provider
  needs the operator's decision; record the proposed change and continue safe
  independent work. Evidence never expands mutation or communication authority.

Not every requirement needs a new row: annotate consequential claims and link
existing source IDs. Resolve a TBD only when it changes the next safe decision.

## Smallest Decision-Changing Experiment

1. State the problem, affected user/workflow and expected outcome from the
   canonical specification. Ask whether no change or a simpler existing workflow
   could meet it before committing to a feature.
2. State a falsifiable claim and its type. Record current evidence and limits;
   technical execution alone cannot establish user demand, usability or viability.
3. Choose the cheapest permitted real test that could change the decision. Reuse
   an existing task/probe when it suffices. Create a separate `experiment` task only
   when the learning outcome is independently useful before feature investment.
4. Before execution, freeze the representative input/cohort, method, environment,
   measurement and sample/time budget, learning criterion, success threshold and
   rejection signal in the task's `## Hypothesis Check`. Use observable criteria
   appropriate to the claim; qualitative observations are valid when predefined.
   Do not invent universal sample sizes or statistical confidence. If evidence
   cannot discriminate the claim, redesign the test or leave it inconclusive.
5. Run the protocol, retain measurements/artifacts and inspect relevant results,
   including failures. Record deviations and coverage limits. Never move a
   threshold after seeing results to manufacture support; a changed protocol is
   a new attempt linked to the retained original.
6. Record the evidence-limited decision, action, and scope impact in that same
   task. Update the specification and affected backlog/Outcome Contract before
   dependent implementation; unchanged scope gets a concrete reason. Preserve
   rejected attempts and required/deferred scope instead of erasing them.

Use `supported`, `rejected`, or `inconclusive` for the decision; `pending` means
the experiment has not yet yielded a decision. Choose an action from `continue`,
`pivot`, `simplify`, `stop`, or `research`. A rejected or inconclusive claim does
not authorize continuing implementation that depends on it as though supported.
A changed route needs its own scoped evidence. Support is bounded to the tested
case, not proof for every user, dataset or environment.

For value/usability claims, evidence can include permitted existing user feedback,
behavior or direct observations of the intended workflow. Agent simulation, a
rendered screen, tests passing and the operator requesting a feature are not
observations proving demand or ease of use. The request is still authoritative.
Do not contact people or services without authorization. If indispensable
evidence needs unavailable access, name the owner and retry signal and keep that
learning gate blocked; proceed with independent authorized engineering work.

An authorized feature does not automatically depend on empirical user research.
Before making an empirical claim part of its Hypothesis Check acceptance, verify
that the specification or current decision actually requires that evidence now.
Optional value/preference observations stay in a separately scoped learning record
or specification observation plan, marked unverified until observed. Their absence
must not create a routine human gate for technical/visual/semantic feature checks.
An explicitly indispensable empirical acceptance claim still needs real evidence;
do not disguise agent role-play as that evidence. See [PRODUCT_QUALITY](PRODUCT_QUALITY.md).

## Experiment Acceptance And Feature Acceptance

Freeze a task's acceptance before implementation. For an experiment task, freeze
the learning criterion, not the desired outcome. Experiment acceptance means the
agreed protocol produced sufficient inspectable evidence to make and record the
decision, its limits and scope consequences. It does not mean the hypothesis won.

- `Kind: experiment` can be `done` with a supported, rejected or inconclusive
  hypothesis when its frozen learning criterion is met and required checks pass.
  An inconclusive result is acceptable only if the predefined criterion permits
  that outcome (for example, a bounded pilot yields a justified research decision).
  Missing required measurements, access or inspection keeps the task blocked;
  a timeout alone is not accepted learning.
- Feature acceptance still requires the specified implemented behavior and all
  due runtime/user-surface/product-MCP/quality checks. A feature task with an
  applicable Hypothesis Check cannot close on a rejected or inconclusive claim.
  Split out accepted learning if needed; do not mark an unbuilt feature done.
- A standalone disposable probe may precede the first product slice. It need not
  acquire a product UI/MCP solely for research. Any retained product operation
  must enter the shared user surface and product MCP in its implementation task.
  This exemption never closes or postpones the first runnable product gate.

Example: a required interactive workflow has an unproved latency constraint.
Freeze a protocol of 20 representative operations, required environment and
measurement method; support if P95 is at most 2 seconds, reject if it exceeds
2 seconds. The learning criterion requires all 20 valid measurements, retained
raw data and a scoped decision. A measured P95 of 8.7 seconds yields experiment
`done`, hypothesis `rejected`, action `pivot` and a proposal for an alternative
implementation. The feature remains unaccepted; changing its explicit latency
requirement still needs operator authority. These numbers illustrate one test,
not a template-wide performance target or statistical guarantee.

## Delivery And Continuity

Link the experiment to the canonical outcome and the decision it unblocks in
Delivery Check; define a bounded First proof, Cycle budget and Stop condition.
Do not use `non-product` to hide an experiment on a product decision.
Avoid chains of research that delay a feasible real primary-result attempt.
Apply the existing checkpoints and `NO_PRIMARY_PROGRESS_CYCLES` rule: a learning
task being done does not reset primary progress or prove a runnable result. Count
progress only when the existing runtime/causal boundary rule is actually met.

The task is the canonical hypothesis record. Existing research, assumption and
backlog notes link to it; the specification remains the scope authority. Retain
the current task/attempt, frozen criteria, decision, evidence limits and pending
scope authority in `.agent/state.json` across compaction.

Run `python scripts/validate_tasks.py --delivery-ready` at activation and
`python scripts/validate_tasks.py` at completion. The read-only validator checks
declared fields and status consistency: applicable checks are required for an
`experiment`, and newly recorded checks in done tasks need a final decision and
scope impact. It cannot judge evidence quality, relevance, truth, sufficiency or
whether an omitted check should have applied; those remain agent obligations.
Coarse planned tasks, historical records without the new section and ordinary
tasks without a consequential assumption do not acquire extra paperwork.

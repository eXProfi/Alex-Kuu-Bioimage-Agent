# Question-driven signals and real output proof

This retains the Claude donor's operating techniques as conditional decision
aids. Current operating requirements determine which signals are needed; a local
single-process app need not acquire a distributed telemetry stack. Reuse the
same state owner and operations reached through UI, CLI, API and product MCP.

## Questions and signal choice

Name a few decisive questions in existing task/evidence. The donor suggests 2–4
as a starting aid, not a quota: did the operation succeed on first attempt, why
did it fail permanently, and where did its latency come from? Stop adding signals
that cannot answer an actual question.

| Signal | Useful question | Cost/failure boundary |
|---|---|---|
| Structured log/event | What happened to this operation, and why? | Per-event volume, retention and sensitive fields. |
| Metric | How often, how slow, how saturated? | Series cardinality and aggregation hide individual cases. |
| Trace | Which work/dependency consumed time? | Sampling, cross-boundary context and exporter overhead. |

## Structured events, correlation and entrypoints

Use stable event names and machine-readable fields with existing stack tooling.
Levels distinguish broken invariants/errors, handled degradation/warnings,
significant ordinary events and debug detail. Emit enough operation/status,
elapsed-time and attempt metadata to diagnose the contract without dumping a
whole request/response or credentials. Allowlist safe fields; inspect real output
for lost structure or stringified objects.

Generate or accept a bounded correlation identity at the trusted operation
boundary and carry it across relevant calls, callbacks, jobs and queue metadata.
A correlation ID identifies a run, not which path started it. When one sink is
fed by scheduler, replay, UI/MCP or manual entrypoints, stamp the actual entrypoint
where execution begins and propagate it with the ID. Do not infer it downstream
from a hint or missing external records. Diagnostic labels are not proof of
authenticated origin or authorization: enforce that separately.

## Metrics and traces

For affected request/dependency operations, RED suggests rate, errors and duration.
For relevant resources, USE suggests utilization, saturation and errors. Include
queue depth/age or processing duration when required to explain a real queue.
Use latency histograms/percentiles where tail behavior matters; an average alone
cannot prove a latency SLO.

Metric labels must have small bounded domains: route templates, status classes,
provider names or declared outcomes. Raw URLs, user/tenant/request IDs, emails
and error messages create unbounded series and belong only in permitted redacted
diagnostic channels. Bound telemetry buffers, sampling and export failure work;
observability must not create a denial of service or block the product path.

Where a request genuinely crosses services, reuse OpenTelemetry or another
supported context mechanism rather than invent a protocol. Initialize required
instrumentation before affected work begins. Propagate/extract context over
actual async/transport boundaries and make meaningful internal spans. Choose
sampling and error retention from the required evidence and cost; do not promise
complete errors when the backend/sample model cannot retain them. Exclude
secrets/private data from span attributes as well as logs.

## Alerts, dashboards and runbooks when required

Alert on user-visible symptoms and actionable conditions. Resource/CPU causes
can inform diagnosis without waking someone for a self-healing condition.
Threshold, window and duration need an SLO, safety requirement or historical
basis. Keep severity tied to actual response urgency; the donor's page/ticket
split is an example, not a mandate to replace an existing incident policy.

Every new operational alert needs an actionable runbook or equivalent existing
guide: what it means, first useful query/check, and owner/escalation. Three clear
lines may suffice. Add steps only when they change action; update a wrong or
stale runbook after the incident. Dashboards answer the original questions with
traffic, failures, tail latency and relevant dependency/resource state; choose a
useful time range rather than display every metric.

## Prove telemetry rather than configuration

Trigger a safe authorized failure and normal path in an isolated fixture or
approved environment. Locate the operation by correlation and entrypoint using
telemetry; confirm structured fields, redaction and meaningful error semantics.
Verify actual metric series, expected bounded labels and plausible values.
For affected tracing, inspect one real end-to-end operation without broken spans.
Check startup/export-failure behavior where it changes the product contract.

An alert can be proved through an isolated test collector or dry route. Sending
email/chat/page notifications or modifying shared production thresholds needs
current authority for those effects; tooling cannot silently create it. If an
authorized end-to-end alert test changes a temporary threshold, preserve and
restore the original and inspect destination/runbook behavior. Required absent
access remains an open gate. No external message or production disturbance is
necessary merely to demonstrate that a local skill was read.

At release, verify only the actual operating contract: needed logs/metrics reach
their sink, relevant paths correlate/trace, due alerts/runbooks work, and the
responsible operator can find the evidence. Report measured coverage, failures
and limits; do not call configuration alone production observability acceptance.

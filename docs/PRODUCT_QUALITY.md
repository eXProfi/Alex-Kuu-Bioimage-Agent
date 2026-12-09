# Conditional Product Quality And Lifecycle

## 1. Load Only What Applies

Use three reading layers: the root operating kernel (authority, outcome, scope,
task lifecycle, mandatory product MCP, evidence and safety); applicable sections
of this document and the existing UI/security/code policies; tool references only
when the task needs them. This is progressive disclosure, not another policy
runtime, score, task registry or request to read every module at startup.

In the specification quality/lifecycle section, record only applicable modules, their reason,
current gate and canonical plan/evidence location. A negative applicability
decision needs a reason when the trigger could reasonably apply. Reuse the same
record until scope, evidence or risk changes. Link existing task/research/evaluation
artifacts; do not create empty directories or duplicate plans to fill templates.
Apply due safeguards in the first real slice; later scale/release gates must not
block an otherwise safe prototype. Protected quality cannot be deferred.

MCP is mandatory for every executable product from its first runnable slice;
placement is flexible under [DELIVERY](DELIVERY.md), coverage is not optional.
All implemented functionality must be accessible through product MCP using the
same authorized application logic/state. No module can waive this requirement.

## 2. Risk Determines Verification

For a small fix, stop after the first check that confirms the requested result
in the reported scenario. For a visual defect, inspect the real window at the
reported size. If a particular resize used to produce a stray line, repeat that
resize once and confirm the line stays absent. Skip sweeps of nearby sizes, extra
screenshots, restarts and full suites unless they answer a specific open question.
For a wording-only rule change, an exact source or link check is enough.

Extend verification only for a failed or inconclusive result, a distinct risk
introduced by the change, or an explicit acceptance or release requirement.
Reuse existing evidence for unchanged behavior. Test-count examples elsewhere
apply to broader work. For such changes, name the affected boundaries and risks.
Combine all triggered risk rows; no numeric score or single class can hide a
second applicable risk. Reuse real producer/consumer checks where sufficient.

| Trigger | Evidence required at the affected boundary |
|---|---|
| Documentation or simple presentation | Exact source/link/static proof; rendered smoke only if rendering changed. |
| Ordinary deterministic logic | Targeted positive and negative/boundary checks plus an entrypoint smoke when executable behavior changed. |
| Public contracts, persistence, migration or concurrency | Compatibility/integration and boundary tests; property-based invariants or systematic generated cases for input/state spaces; race/cancellation/ordering and atomicity/recovery checks when affected. |
| Parsers, untrusted formats, authorization or security boundaries | Malformed/adversarial corpus, security regressions and bounded fuzz testing where supported; otherwise a documented deterministic adversarial alternative and its limits. |
| High load, distributed work or realtime guarantees | Representative load/stress, dependency-failure injection and recovery checks; bounded soak when duration/resource leaks matter. Record duration, load and environment. |

Choose methods for the actual risk, not every listed tool. Do not add a fuzzing
or load platform to a prose edit. Freeze test budgets and stopping criteria;
retain failing seeds/inputs with secrets removed. Carry valid results into
handoff and run outstanding integration/release checks when due. If a required method
cannot run, preserve its blocked gate and continue independent work; a passing
smoke or small test count cannot replace it. Verification stays agent-owned.

## 3. UI Understanding, Content And Accessibility

Visual acceptance under [UI_DESIGN_REFERENCES](UI_DESIGN_REFERENCES.md) proves design fidelity.
Functional/semantic usability acceptance proves that the real workflow exposes
an understandable next action, status/result, error recovery, cancellation/undo
where required, and a clear consequence before data loss. The agent exercises
these paths, keyboard/focus, disabled reasons, empty/loading/error states and
terminology consistency in the real UI. A screenshot match alone is insufficient.

For each affected workflow, use plain action labels and consistent domain terms;
explain why an action is unavailable, what progress means, where results go and
how to recover from an error. Include useful empty-state guidance and accurate
destructive-action warnings. Do not invent a confirmation dialog for every
reversible action. Measure content expansion using representative supported text.

For web interfaces, default to WCAG 2.2 AA as the accessibility target. For native
interfaces, use WCAG2ICT guidance plus the target platform's accessibility APIs
and a mapped set of testable requirements. A project-defined subset needs an
explicit scope/reason and must not claim full conformance. Record target,
applicable criteria, automated checks, agent semantic checks, assistive-technology
checks when relevant, and known exceptions. No automated score proves conformance.
Cover names/roles/values, label relationships, reading/focus order, keyboard and
drag alternatives, contrast, target size, error identification, status messages,
reflow/zoom, reduced motion and accessible authentication when those paths exist.
Required assistive checks use agent-controlled facilities where available; missing
indispensable access is a named blocker, not a request for routine user testing.

Separate those agent checks from empirical claims about people's understanding,
preference or demand. Use authorized existing usage/feedback or observations when
available and a conditional Hypothesis Check for consequential unknowns. Agent
role-play cannot prove human understanding. Missing observations are `unverified`,
not failure of technically accepted work and not an automatic human sign-off gate.
Only an explicitly required empirical acceptance claim stays blocked by missing
indispensable observations. Never contact users without authorization.

User-visible text always requires source language files and working lookup under
[LOCALIZATION](LOCALIZATION.md), even for one language. Additional localization gates apply
when required locales or international input/output affect correctness.
Record supported locales, Unicode encoding/filename normalization,
timezone/storage versus display semantics, number/date/currency formatting,
pluralization, font fallback, expansion and RTL where supported. Test required
non-ASCII paths and mixed-language content. A single-language product still
preserves supported Unicode input; do not impose translations it never required.

### Composition Of Forms, Settings And Panels

For changed forms/settings/dialogs, control choices and panel/menu arrangement,
use [app-design](../.agents/skills/app-design/SKILL.md) and its
[forms/panels reference](../.agents/skills/app-design/references/forms-and-panels.md),
including when no external design was supplied. Before implementation, briefly
record the task, semantic groups/reading order, suitable controls and dependencies,
alignment/reflow and actual action/save semantics in the existing task/analysis.
Reuse complete supplied designs; no extra artifact or redesign approval is implied.

Agent-owned acceptance inspects the actual rendered composition: related controls
read as a group, labels map clearly to values, control types/widths fit the task,
and primary actions are easy to locate. Exercise capability/dependent states,
keyboard/focus and affected narrow/localized content; fix observed defects.
Working buttons, a scan or a screenshot without clipping alone cannot close this
gate. Keep requirements/platform conventions authoritative; no universal pixel
scale, fixed number of groups, decorative card layout or human sign-off is added.

## 4. Product Measurement And Feedback

When an outcome claim depends on real usage, define in the specification: primary
outcome metric, guardrails, necessary events or existing data sources, baseline /
comparison, eligible population, observation window, decision threshold, owner
and privacy/retention limits. Missing data is unknown, never zero or success.
Avoid proxy metrics that can rise while the promised outcome deteriorates.

Feature shipped does not mean hypothesis validated. At the due observation
checkpoint, inspect the real authorized data, account for coverage/confounders
and record `keep`, `improve` or `remove/propose removal` with bounded evidence.
Use the existing Hypothesis Check for a changed decision, then update authorized
specification/backlog scope. Do not automatically remove an explicit requirement.
No meaningful observation means `inconclusive` with a retry signal, not a claim
that users benefited. Do not wait indefinitely or create idle polling loops.

Prefer local or already-authorized observations; analytics services and collection
of personal data are not defaults. Specify minimal fields, aggregation/redaction,
consent/legal basis where needed, storage/access, retention/deletion and collection
controls before adding telemetry. No background transmission or account creation
is authorized by this module. The agent can analyze evidence and make in-scope
decisions autonomously; routine human release monitoring is not required.

## 5. Security And Third-Party Inputs

The security baseline always applies. For exposed/untrusted boundaries, sensitive
data, authorization, privileged operations or significant dependency changes,
add a compact threat analysis in the existing spec/task: assets, trust boundaries,
attacker capabilities, abuse cases, impact, mitigations, security tests and residual
risk. Use named failure scenarios rather than arbitrary medium/high labels.
Include auth/authz, input/resource limits and rate limiting where abuse can exhaust
shared resources. Security applicability is not optional just because deployment
is local. Follow [SECURITY_POLICY](SECURITY_POLICY.md); do not bypass its authority rules.

Before admitting a significant runtime dependency, executable plugin, model/data
asset or build input, record purpose and existing alternative, exact version/hash
or locked source, provenance/maintainer, runtime/build role, license compatibility
and redistribution/use restrictions, maintenance/security status, trust boundary
and removal/update cost. Reuse package manifests/lockfiles and task rationale.
An unknown license is unresolved, not permission; include model/data asset terms.
Review build/install scripts and transitive risk when they execute with privilege.

Resolve public provenance/license/security facts and choose compatible existing
alternatives autonomously within the authorized stack. Dependency admission is
not a mandatory human approval per package; only a genuine protected policy
exception or missing indispensable authority requires escalation.

Use ecosystem-native vulnerability/license checks when applicable and preserve
their scope/date and findings; no scanner output is not evidence of safety.
Fix reachable findings or document bounded mitigation/accepted residual risk
within existing authority. Define owner, update/review trigger and replacement
plan for unsupported inputs. Generate an SBOM and artifact provenance at a
distribution/compliance gate when required by the product/risk contract; record
the decision instead of requiring a new scanner stack for every small program.
Updates need affected compatibility/security regression proof, not automatic
unreviewed upgrades. Do not auto-accept protected security exceptions.

## 6. AI/ML Evaluation

When learned/generated behavior is part of the promise, define a versioned
evaluation plan before claiming quality. Reuse existing fixtures/evaluation
locations; create files only when real cases or results exist. Record model and
weight identity, relevant prompt/config/data versions, environment, seed or
repeat protocol, representative/golden/hard cases, failure taxonomy, metrics
with thresholds, safety constraints and latency/cost/resource guardrails.
Respect data/asset rights and avoid evaluation/training leakage.

Mechanics (train/save/reload/infer or a generated artifact) are distinct from
quality acceptance. Freeze evaluation cases/criteria, inspect actual outputs and
compare the baseline/regression set at the current quality gate. Assess stochastic
variation where relevant; record limitations and retained failures. Automated
measures and agent inspection must match the claim; use available authorized
preference observations for inherently human preference claims, without inventing
a standing human-review requirement. Missing such observations limits that claim,
not all engineering progress. Quality thresholds cannot be rewritten after a
failure to make the same run pass. Reuse [HYPOTHESIS_CHECK](HYPOTHESIS_CHECK.md) for uncertainty.

## 7. Persistent Data And Recovery

When the product retains user or operational data, define ownership/classification,
creation/import, storage/versioning, source/generated/cache distinctions,
retention/export/deletion, lineage and supported migration/compatibility windows.
Caches must be reproducible before claiming they can be safely discarded. Do not
delete originals or approved artifacts because a replacement was generated.

For irreplaceable data or a recovery promise, define backup scope/frequency,
integrity/encryption/access, recovery point objective (maximum tolerable data
loss) and recovery time objective (time to restore service). Run an agent-owned
restore/integrity check in an isolated target, including affected migration
failure/recovery. A backup file without a restore test does not prove recovery.
Define retention/deletion for backups and exports too. Preserve project data
ownership and protected destructive/production boundaries during all tests.

## 8. Distribution And Operation

Choose `local_only`, `desktop_release`, `hosted_service`, `library`, `mobile` or
`embedded` in the specification, with supported platforms and native entrypoints
under [ENTRYPOINTS](ENTRYPOINTS.md). Select applicable contracts:

| Distribution | Due evidence |
|---|---|
| local_only | Reproducible native start/stop, prerequisites, result/log inspection and isolated failure recovery; no forced hosted operations stack. |
| desktop_release / mobile | Package/install/upgrade smoke, supported old data/config compatibility, platform signing/permissions and rollback or forward-recovery limits; apply store/platform rules where required. |
| hosted_service | Environment/config separation, health/readiness, dependency health, migration ordering/compatibility window, rollout observation and rollback/forward recovery. |
| library | Versioned public contract, package provenance, downstream consumer smoke, compatibility policy and runnable product MCP companion. |
| embedded | Target/toolchain identity, safe emulator/hardware path, bounded update/failure recovery and product MCP bridge; inaccessible indispensable hardware keeps that gate blocked. |

Before distribution, identify artifact/version/source/build inputs, release notes,
upgrade path and rollback limits. Use staged/canary rollout only when its risk
justifies it; no mandatory deployment platform. Separate local build/rehearsal
authority from deployment/production mutation authority. Agent-run rehearsal and
inspectable evidence precede any required final operator approval; do not replace
them with a human test checklist. Authorized automation does not require repeated
approval of the same scoped action.

When the product has ongoing availability, throughput, latency or recovery
obligations, define operational readiness: service level indicators (SLIs),
objectives (SLOs), thresholds/windows, failure detection, relevant bounded logs /
metrics / traces, correlation across real asynchronous/dependency boundaries,
capacity limits, alert owner, runbook and recovery action. Use only signals needed
to diagnose the actual path; no telemetry vendor is prescribed. Exercise failure
visibility and safe recovery with agent-controlled fixtures before the due gate.
Autonomous bounded recovery needs explicit scope, limits and stop/escalation
conditions; it never authorizes an unsafe production retry or secret exposure.

After release, evaluate due operational and product observations through these
existing records. Unknown observations stay unknown; deployment success is not
evidence of SLO compliance, value, usability or model quality.

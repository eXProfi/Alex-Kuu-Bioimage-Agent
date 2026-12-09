# Conditional hardening, dependencies, privacy and model boundaries

Read only the section triggered by the actual change. This retains additional
Claude donor techniques without importing its blanket approval list, fixed auth
limits, web stack, installer commands or outdated manager defaults. Follow
[SECURITY_POLICY](../../../../docs/SECURITY_POLICY.md) and current authorization.

## Threat model as a decision aid

Name the asset, writer of untrusted values, boundary, sensitive effect and abuse
case. Trust follows who can write a value, not the channel that delivers it:
another process's environment/command line, shared filenames, generated artifacts
and model output can all cross a trust boundary. STRIDE is an optional compact
lens: spoofing, tampering, repudiation, information disclosure, denial of service
and elevation of privilege. Select controls and causal abuse tests for real
exposure; do not create a mandatory threat-model artifact for unrelated edits.

## Destructive operations on derived paths

A well-formed absolute path does not authorize deletion, moving or overwrite.
Resolve the exact target and symlinks/junctions, confirm containment under the
allowed root, require a real child rather than the root itself, and read evidence
of task/application ownership before teardown removes it. Explicit authorization
to operate on a named root is a separate case; never infer it from a child path.
On refusal stop that operation; never fall back to a broader default directory.

An in-tree owner marker is self-attestation when an attacker can write it.
Expected ownership must come from trusted state, with integrity protection or
restricted ownership before a marker counts as authorization. Resolve-then-use
still races if an untrusted writer can replace ancestors. Use handle-relative,
no-follow/beneath-root operations or ensure the hierarchy cannot change during
the operation. Test permitted owned children plus root, escape, foreign ownership
and the relevant reparse/race boundary using disposable fixtures and sentinels.

## Dependency installation and advisory triage

Locate the installation boundary that owns the manifest, workspace membership,
lockfile and CI commands. Nested projects are independent only outside that
workspace. Corroborate manager/version signals; resolve competing lockfiles or
disagreement before installing. Do not substitute a different package manager.

Before first execution, use the pinned manager's verified script-disabled or
fail-closed policy. Inspect exact package/version lifecycle scripts and enable
only necessary reviewed scripts with native narrow controls. Prove a clean
frozen/immutable install under that policy when installation is part of scope.
Manager defaults change; consult current official documentation rather than
copying a point-in-time command/version matrix. No global configuration changes
or automatic installation follows from this reference.

At the due release or changed-dependency gate, inspect known-advisory audit
results against the authoritative lockfile. For each material finding determine
whether vulnerable behavior is reachable in runtime, build, test or deployment,
whether exposure exists in this environment, and whether a compatible fix is
available. Document a justified deferral with owner and review date. Preview
remediation and review changes; never run forced cross-range fixes automatically.

Advisory success cannot detect all new malicious/typosquatted packages. Review
ownership, maintenance, release history/age, provenance, registry identity,
transitive graph, lockfile and script-policy changes together. Verify signatures
where supported; absent signatures invite investigation, not a false compromise
claim. Keep the one authoritative lockfile stable during CI verification.

## Personal data and retained copies

Classify fields when added: non-personal, personal/identifying, or sensitive.
Record purpose and collect only necessary data. Map copies in primary stores,
logs, caches, search indexes, analytics, exports and backups. Define required
access, retention, deletion, correction and export from actual product/legal
contracts. Sensitive classes may need stronger encryption, auditing and access.
Do not fabricate a legal basis or assume one global jurisdiction.

Where consent or a processing agreement is required for sharing, verify that
contract before sending data to an analytics, advertising or model provider.
Deletion is not merely a hidden/deactivated live row: test the declared retained
copy and backup policy, including restrictions on restore/reintroduction. Preserve
retention obligations rather than promising impossible immediate backup erasure.
Use synthetic fixtures to prove authorized export/correction/deletion behavior.

## Model, retrieval and agent features

Treat model output as untrusted input. Parse/schema-check before using it in a
query, markup, command, code, file path or decision with protected consequences;
apply the actual sink's protection. Untrusted retrieved pages, documents and
messages can carry instructions; enforce permissions and tool-argument validation
in code. A system prompt is not an authorization boundary and may leak.

Keep secrets and cross-owner data out of context and telemetry. Scope tool grants,
validate model-selected targets, and preserve current authorization for effects.
Partition retrieval/embedding access by actual ownership and validate documents
before indexing. Review models, datasets and plugins as dependencies; account for
poisoning and provenance. Validate critical claims with source evidence rather
than treating generated prose as fact. Bound application work, recursion, request
rate and resource consumption according to the product contract; do not silently
lower configured worker/model limits or impose an arbitrary token cap.

## Web/session controls when applicable

Use maintained auth/password-hashing/session mechanisms with parameters chosen
from the supported framework and threat model. Validate token signatures, issuer,
expiry and revocation where used; enforce resource/action ownership independently.
Choose reset-token expiry/single-use, MFA and abuse controls from actual exposure.
For browser sessions use appropriate cookie flags, CSRF and explicit CORS/origin
rules; CORS alone does not authorize. Use context-appropriate headers and protected
transport without inventing TLS for local stdio or banning required local targets.
Distributed limits must cover the actual serving instances; per-process counters
cannot enforce one shared limit. Use safe user-facing errors and redacted useful
internal diagnostics. Apply only controls the real stack and exposure require.

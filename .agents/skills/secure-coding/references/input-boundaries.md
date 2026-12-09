# Input-to-effect protections

Read the relevant sink/identity section. Choose protections from actual data flow
and framework contracts; this is not a universal checklist to run on every task.
Data read from storage, another service or a generated artifact is not automatically
trusted for a later query, command or HTML context.

## Queries and structured filters

Bind values with the driver's parameter API, including values read from storage.
Never concatenate them into SQL. Parameters cannot stand for identifiers or raw
clauses: allowlist a caller's sort/filter choice and map it to trusted structure.
An ORM/query builder is safe only while its actual parameterized APIs are used;
raw fragments, interpolated expressions and dynamic stored-procedure SQL need
their own review. Do not expose unrestricted SQL as a normal product MCP tool.

For document/search filters, validate scalar types and build allowed predicates
explicitly. Forwarding an arbitrary object can admit query operators even without
SQL. Reject unexpected writable fields to prevent mass assignment of owner, role,
price or internal state. Keep ownership restrictions in the trusted query/action
path; safe parameters alone do not prevent unauthorized records being selected.

Proof: legitimate punctuation and Unicode round-trip; injection-like text such
as `' OR 1=1 --` is data or a domain validation error, never expanded query scope.
Attempt a structural/operator field outside the allowed set and assert no extra
rows are disclosed or changed. Use `database-engineering` for real constraints
and transaction proof.

## Markup, templates and browser code

Prefer safe text bindings and DOM text APIs. Encoding is context-specific: HTML
text, attribute, JavaScript, CSS and URL contexts have different rules. Avoid
putting user data into executable script/style/template syntax. Do not compile
untrusted strings as templates or evaluate them as code.

If rich HTML is a real requirement, use a maintained allowlist sanitizer and a
restricted rendering boundary; regex substitutions are insufficient. Validate URL
schemes/targets before assigning links. Sanitized HTML is not automatically safe
in another context. CSP and similar browser policies are defense in depth, not
a replacement for safe rendering.

Proof: relevant markup/event-handler/protocol payloads render inert or are rejected
in the actual sink, including stored content. Verify no script execution or
unintended navigation; an API response or screenshot alone cannot prove this.

## Commands and deserialization

Prefer library APIs over operating-system commands. When a subprocess is required,
choose a fixed executable and pass an argument array with shell execution off.
Arguments can still be interpreted as options: constrain their meaning, use an
end-of-options marker where supported and protect paths/working directory.
Do not interpolate input into a shell, eval, executable template or dynamic code.
Use a non-executable data format with schema/size/depth limits; disable unsafe
object construction. Avoid regex patterns with attacker-controlled catastrophic
backtracking; use bounded input and suitable parsers/engines where appropriate.

Proof: shell metacharacters and leading option-like values remain data or fail
domain validation. Assert the intended operation only, no unexpected process,
file or network effect. Do not execute a dangerous payload on original data to
demonstrate the fix.

## Files, uploads and archives

Separate user-visible names from generated storage identifiers. Resolve paths
under the authorized root and account for absolute paths, traversal, platform
path rules and symlink/junction escape. For attacker-writable directories, a
resolve-then-open check can race: use safe handle-relative/no-follow APIs or an
equivalent isolation guarantee appropriate to the platform. Use atomic writes
and least-privilege storage permissions where needed.

Treat MIME types, extensions and archive members as untrusted claims. Bound file
size, decoded pixels, archive entry count/expanded size, depth and parser work as
applicable. Inspect archive paths and link entries before extraction; do not
extract into the executable/static application tree. Use maintained parsers and
keep uploads inert unless executing them is an explicit protected feature.

Proof: valid files still work; escaped paths, archive links/traversal and an
oversized/malformed fixture fail within a bound, leave outside sentinels intact
and do not publish partial success. Never use a real resource-exhaustion attack.

## Network targets and request exhaustion

When the application fetches caller-provided targets, allow only required
schemes, hosts/ports and network destinations. Account for URL normalization,
resolved addresses, redirects, DNS changes and the actual connection target;
a textual hostname check alone may not stop SSRF. Prevent access to privileged
metadata/internal services outside the required scope. Local/private targets can
be legitimate product requirements; constrain them explicitly rather than adding
a blanket ban that breaks the product.

Bound request body, parse depth, pagination/batch size, timeouts, concurrent jobs
and costly auth/compute operations where exposed. Apply rate limits/quotas at
the shared trusted boundary; a UI debounce is insufficient. Avoid leaking a
credential on cross-origin redirects. Keep state/status inspection bounded too.

Proof: supported destinations/workloads succeed; forbidden targets/redirects and
oversized or repeated requests are refused with no privileged fetch and bounded
resource use. Use controlled local servers/fixtures, not real internal targets.

## Identity, authorization and sessions

Distinguish authentication from permission to access a particular object/action.
Enforce ownership, tenant and role checks in the trusted service/state owner,
including reads, exports, mutations and product MCP tools. Derive the actor from
a verified session/capability, not a request's claimed actor ID. An unguessable
identifier, hidden control or local transport does not grant authorization.

Use framework auth/session mechanisms. If passwords are stored, use a maintained
adaptive password-hashing implementation with suitable parameters and unique
salts; never plain hashes or homemade crypto. Handle token expiry/revocation and
secure secret storage according to the actual session model. Local single-user
tools may use OS/process capabilities without inventing a remote login service.
If a network surface is added, reassess who can reach it and what that grants.

For browser cookie sessions, apply appropriate CSRF protection, cookie flags and
origin rules. Restrict CORS to intended origins; it is not an authorization or
CSRF defense by itself. Use protected transport for credentials and sensitive
data as the deployment requires; a local stdio tool needs no invented TLS layer.

Proof: anonymous, expired, wrong-role and foreign-owner calls fail where relevant;
include direct consumer/API/MCP calls without the UI and assert protected state
is unchanged and protected data is absent. Verify credential failures and errors
do not disclose secrets, account details beyond policy or stack internals.

## Secrets, errors and limits of evidence

Keep credentials and sensitive payloads out of source, URLs, command lines,
analytics and logs. Reuse the project's secret storage and redact evidence.
Return useful safe errors and preserve correlation without exposing raw query
text, credentials or stack traces. On partial failure, assert rollback/cleanup
or the documented recoverable state, not just a failure status.

Automated scanners can find known patterns/dependencies when applicable; they
cannot prove object permissions, business invariants or absence of vulnerabilities.
Record what was actually exercised, supported input limits and residual risk.
Do not invent security certification or human approval as a substitute for proof.

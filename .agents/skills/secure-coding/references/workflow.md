
# Secure Coding

Protect the actual input-to-effect path. Validation alone is not injection
protection and a UI field is not the only entrypoint. Follow the existing
`docs/SECURITY_POLICY.md` and due security gates in `docs/PRODUCT_QUALITY.md`;
do not introduce a second approval workflow or claim the program is unhackable.

## Trace the changed trust boundary

- Identify the asset, entrypoint, attacker-controlled values, trusted identity,
  sensitive sink and concrete failure. Include API, CLI, product MCP, imports,
  stored content and background jobs when they reach the same path.
- Inspect current framework/driver guarantees and their bypasses. Reuse compact
  analysis in existing spec/task/evidence; do not create a new threat-model file
  or run every scanner for a tiny edit. Security applicability still depends on
  real exposure, even in a local product.
- Preserve legitimate input, including Unicode and apostrophes. Define domain
  types, ranges, lengths and structure at the trusted boundary. Client checks
  improve UX but cannot protect the backend. Reject invalid data clearly;
  do not rely on a blacklist of suspicious words or blanket character stripping.

## Enforce at the effect

1. Keep data separate from executable syntax. Bind query values, map structural
   choices to trusted constants, use contextual output encoding/safe UI APIs,
   avoid shell interpolation and unsafe deserialization. Choose the protection
   for the actual sink; one universal sanitize function cannot cover them all.
2. Derive identity from a trusted context and authorize each object/action in the
   shared application path. Deny foreign-owner/role access by default; do not
   trust hidden buttons, request-supplied actor IDs or an identifier's obscurity.
   Product MCP must preserve the same protections as the user surface.
3. Bound parsing, uploads, queries and expensive work against exhaustion. Prevent
   path escape and unintended outbound targets where those inputs are accepted.
   Use established auth/crypto/secret handling; never build custom cryptography.
   Apply web-specific controls only to relevant web/session boundaries.
4. Handle failures without partial protected effects or secret/internal leakage.
   Keep security-relevant diagnostics useful and redacted. Review dependencies
   only when changed or due; install no scanner service or runtime by default.

Read the affected sink section of
[input-boundaries.md](input-boundaries.md) for concrete patterns and
negative-test choices. For schema/transaction/migration semantics, also use
`database-engineering`; do not duplicate its data checks.

## Prove the scoped protection

Exercise the real consumer path with legitimate edge input and a relevant abuse
case. Assert absence of disclosure/unauthorized changes/execution, not merely a
non-200 response or escaped string. Test direct API/MCP access where relevant,
bypassing the UI. Use local synthetic fixtures and authorized targets; do not
probe unrelated systems or real accounts.

For changed parsers/security boundaries apply the existing adversarial/fuzz gate:
use bounded fuzzing when supported, otherwise a deterministic adversarial corpus
and state its limits. Preserve a minimized failing case as a regression without
secrets. Expand proof for concrete risk; no universal payload list or scanner
score establishes security. Finish feasible checks autonomously; report the
changed boundary, mitigations, actual checks and unresolved risk. Required missing
proof remains open, and unrelated unchanged areas are not a completed audit.

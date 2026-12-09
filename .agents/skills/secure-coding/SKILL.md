---
name: secure-coding
description: Change trust boundaries, authorization, parsers, executable loading, secrets or network/filesystem effects safely.
---

# Secure coding

Trace untrusted input to its actual effect and enforcement owner. Validate before
effects, bind caller/session identity and enforce the same grants for UI/MCP.
Manifest permission requests do not grant capabilities. Avoid shell/eval routes,
unsafe path resolution and secrets in logs or committed config.

Inspect unfamiliar dependencies/hooks before execution. Use scoped resources and
bounded payload/work; keep firewall and host protections enabled. In-process
native code is not a sandbox. Choose real isolation only for a required threat.

Prove the changed boundary with representative authorized and rejected cases,
including containment or malformed inputs where relevant. Report unresolved
risks honestly; do not turn every local edit into a general security audit.

For the changed sink, identity or parser, read the relevant
[workflow](references/workflow.md) and [input-to-effect patterns](references/input-boundaries.md).
Preserve legitimate Unicode/punctuation, use sink-specific protections, and test
direct API/MCP bypasses where relevant. Assert absence of protected disclosure or
effects, not merely an error status. Use bounded fuzzing or a deterministic
adversarial corpus when that parser/security gate is due; retain its limits.
Use [conditional hardening/privacy](references/hardening-and-privacy.md) for
changed dependency, derived-destructive-path, personal-data or model/tool exposure.

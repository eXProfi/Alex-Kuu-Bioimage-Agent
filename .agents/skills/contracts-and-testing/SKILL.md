---
name: contracts-and-testing
description: Change public APIs, schemas, permissions or module boundaries with causal consumer and failure proof.
---

# Contracts and testing

Name the changed contract, affected consumer, failure mode and decisive proof
before editing. Apply [MODULARITY](../../../docs/MODULARITY.md): one canonical
schema owner, exact versions/hashes, one state owner and real authorized ports.
Metadata checks are not runtime, ABI, UI or MCP acceptance.

Test meaningful changed invariants, including malformed external input/grants,
assembly and applicable lifetime/recovery. Use shared producer/consumer fixtures
and real consumer/MCP proof. Reuse unchanged checks; do not mirror implementation
or test policy wording. Local edits do not require fake second modules or every
language/theme matrix. Required gates remain due under [DoD](../../../docs/DoD.md).

For affected assembly, grants, startup/lifetime, persistence or security contracts,
read the relevant [changed-boundary practice](references/changed-boundaries.md).
Freeze exact producer/consumer inputs before independent work; combine due
evidence rather than duplicate it. Test counts are a starting budget, never an
acceptance ceiling. Use the data/security skills only for changed boundaries.
Stable API evolution and retry/idempotency promises use
[API patterns](references/api-and-idempotency.md) or the `api-and-interface-design` route.

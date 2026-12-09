---
name: api-and-interface-design
description: Design stable typed public or module interfaces and safe replay of state-changing operations; skip unrelated internal helpers or cosmetic changes.
---

# API and interface design

Use [contracts-and-testing](../contracts-and-testing/SKILL.md) and the relevant
[stable-interface/idempotency patterns](../contracts-and-testing/references/api-and-idempotency.md).
Freeze actual inputs, outputs, errors, ownership, compatibility and delivery
semantics before independent work. Prefer existing conventions and one current
typed boundary; choose network/REST patterns only for an actual network contract.

An idempotency promise requires atomic claim, payload binding, deliberate pending
behavior, unknown-outcome reconciliation and a retention window that covers real
replay. Exercise actual consumers and relevant concurrent/failure cases. Types,
schema validity or accepting a header alone cannot establish those guarantees.

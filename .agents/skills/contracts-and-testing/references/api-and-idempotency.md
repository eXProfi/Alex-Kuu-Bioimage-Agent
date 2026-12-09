# Stable interfaces and idempotent effects

Use only for affected public APIs, module ports, component contracts or retried
effects. This adapts the Claude donor's API/interface skill to the current
contract-first, single-owner architecture. Existing compatibility and native
conventions govern; it does not require REST, TypeScript or a network service.

## Stable contracts

Define input/output types, errors and observable behavior before implementation.
Consumers can depend on undocumented ordering, timing, error text and side effects
as well as declared fields: inspect real users/callers before changing them.
Expose only useful promises and plan a deprecation/transition when removing a
relied-upon behavior. Prefer compatible additions over forks; avoid making
consumers combine competing versions of one API or dependency. A required
version overlap still needs an explicit safe compatibility window.

Use one predictable error strategy across the boundary: typed result/exception
semantics appropriate to the native stack, with actionable safe errors. Separate
caller-writable input from generated output fields so owner IDs, roles and
timestamps cannot be mass-assigned. Represent distinct valid states explicitly,
for example tagged unions, and use distinct ID types where they prevent wrong-ID
calls. Validate external requests, imported content, third-party responses and
configuration at trusted boundaries. Typed internal calls do not need repeated
checks, but previously stored data remains untrusted for a new executable sink.

Follow existing naming conventions. For a REST contract, resource nouns,
consistent fields, explicit filter semantics and bounded stable pagination make
behavior predictable. Define page limits, ordering, continuation and supported
concurrent-change semantics from actual scale. Partial update must distinguish
omitted, null and supplied values; it cannot accidentally clear untouched fields.
Do not force REST naming or paging onto a fixed small native value collection.

## Idempotency is a stored outcome contract

Accepting a key promises safe replay; merely reading the header does not provide
that safety. If an operation is unsafe to retry, say so explicitly. For a
contract that supports idempotency:

1. Derive an identity from the initiating intent or originating event. It stays
   stable across retries of that intent and differs across distinct intents.
   A new UUID/timestamp on every attempt defeats replay protection.
2. Scope identity to trusted actor/tenant and operation. Atomically claim it with
   a unique constraint or equivalent atomic primitive before applying the effect.
   A separate lookup followed by insertion is a race.
3. Store a normalized payload fingerprint. The same key with a different payload
   must fail rather than return a previous operation's result.
4. Choose the in-flight duplicate response: reject with a retryable conflict,
   wait within a bound, or return a pending operation/status handle. For HTTP,
   409 and 202 are examples; native protocols use their corresponding result.
   A slow first attempt is no reason to let a second effect through.
5. Preserve success, definite failure and **unknown outcome** separately. Timeout
   does not prove an effect failed. Record intent before the external call and
   reconcile uncertain results using stable operation identity before replay.
6. Retain identity/results for the longest real redelivery chain, including
   client retries, background retry, dead-letter replay and relevant provider
   windows. A one-day TTL cannot protect a one-week replay path.

Database commit and an external effect are separate boundaries. Broker delivery
claims alone do not make an effect exactly once across a consumer crash. Use
at-least-once processing plus idempotent application/reconciliation where needed;
add an outbox/queue only when the actual guarantee justifies it.

## Decisive proof

Exercise the actual producer and consumer for typed inputs, output/error shape,
compatibility, pagination/update semantics and meaningful edge data. For affected
idempotency, include concurrent duplicate attempts through independent real
connections, same-key changed payload, in-flight response, lost acknowledgment or
crash, safe reconciliation, and the retained replay window. Assert one authorized
effect and the correct result, not only a status code. Reuse database/security
proof; never claim sequential mocks prove races or all users' compatibility.

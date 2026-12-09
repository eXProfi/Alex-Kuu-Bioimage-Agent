# Data change patterns

Read only the affected section. These are decision aids, not requirements to add
every mechanism. Use actual engine/driver documentation for version-sensitive SQL
and guarantees; do not assume all databases implement the same behavior.

## Schema and ownership

Locate one canonical schema/migration authority. Keep generated models/snapshots
derived from it. Follow the project's migration workflow if it generates SQL
from a schema; do not create a competing registry or edit already-applied shared
migration history to conceal drift.

Model domain invariants explicitly: stable keys, required values, references and
unique scopes. An application-side check followed by a write races; use a real
constraint or atomic operation when concurrent writers can violate the invariant.
Verify enforcement on actual connections (for example, foreign-key enforcement
may need per-connection configuration in an embedded engine).

Decide null versus empty, integer/decimal precision, units and timezone/instant
semantics from the contract. Avoid floating-point money and implicit conversions
where exact values are required. Preserve Unicode and supported collation/search
semantics; reject invalid domain values without stripping legitimate punctuation.

Derive actor/tenant scope from trusted context and apply it to reads, joins,
updates, deletes and exports. Test two owners, including a foreign object ID.
Use row policies if the engine/architecture requires them and verify with the
actual restricted role; a privileged test connection may bypass those policies.
A single-user local database does not need a fabricated tenant/auth subsystem.

## Queries and performance

Bind values through the driver's parameter API. Parameters do not represent
table/column names, sort direction or SQL fragments: map these choices from a
closed set to trusted constants. Review ORM escape hatches and raw expressions.
For document databases, build predicates from typed fields; do not forward an
untrusted object as an operator/filter. For literal LIKE searches, handle wildcard
semantics intentionally in addition to binding values.

Select required fields; avoid accidental N+1 queries and unbounded scans/results.
Choose stable ordering and suitable pagination for the supported data size. Bound
query/import/export work without concealing required results. Inspect execution
plans with representative cardinality/selectivity. Engine ANALYZE/EXPLAIN variants
may execute writes: use an authorized disposable target for such experiments.
An index must serve an observed access path and justify write/storage cost.

Use existing connection pooling/lifecycle conventions; prevent leaks and unsafe
cross-thread/session sharing. Treat timeouts and connection errors as failed or
uncertain operations, not empty successful results. Avoid logging credentials,
whole sensitive rows or user payloads in diagnostic query output.

## Transactions, concurrency and retry

Define the invariant across the entire read/modify/write operation. Use atomic
updates, uniqueness, conditional version checks or appropriate transactions to
protect it. Check affected-row/version results so stale writes are detected.
Choose isolation/locking from concrete races; do not default to maximum locking
without considering contention, deadlocks and the engine's real semantics.

On failure, roll back and release resources. Retry only identified transient
failures with a bound, and retry the complete transaction from a valid state.
If a commit acknowledgment is lost, the operation may have happened: reconcile
by a stable operation identity before replaying a non-idempotent write. Where
retries are part of the contract, scope idempotency keys to the actor/operation
and enforce uniqueness atomically.

Database commit and external side effects are separate failure boundaries.
Protect required guarantees with the smallest applicable coordination/recovery
pattern; do not add an outbox or queue to ordinary local CRUD without that need.
Test the relevant interleaving using real independent connections/processes;
sequential mocks do not prove concurrency safety.

For public replay/idempotency promises, also use the
[operation identity and uncertain-outcome patterns](../../contracts-and-testing/references/api-and-idempotency.md).

## Migrations and compatibility

Use deterministic versioned steps and the existing migration runner. Verify engine
DDL transaction behavior, implicit commits, locks and migration-runner concurrency
before relying on rollback. Do not assume a failed migration is fully undone.
Verify tracking and the supported rerun behavior after success or interruption.

Rehearse on disposable representative data from the supported previous schema,
including values that stress the new constraint/transformation. Check preserved
identities, row relationships, transformed values and application read/write
behavior, not only a version table or migration exit code. Test a fresh database
too when setup changes. Reject/repair invalid legacy data explicitly; never
silently discard it to satisfy the new schema.

For rolling deployments, preserve old/new consumer compatibility over the real
overlap window; expand/backfill/contract may be appropriate. A single-process
offline tool need not inherit a distributed zero-downtime deployment ceremony.
Choose rollback or forward repair deliberately: reversing a schema may not recover
lost values. Validate a backup/restore path before an authorized destructive
change to irreplaceable data. A mock migration or different-engine substitute cannot prove
another engine's DDL, locking, collation or transaction behavior.

## Recovery and retained data

Follow `docs/PRODUCT_QUALITY.md#7-persistent-data-and-recovery`. Distinguish source
data from reproducible caches, and preserve originals. A database file copied
while live may be inconsistent or omit journal/WAL state; use the engine's
supported consistent backup mechanism and include required external artifacts.

When recovery is due, restore into a separate target, verify integrity and
representative application operations, and measure promised loss/time bounds.
Keep encryption keys/access and retention rules consistent across backups,
exports and deletions; deleting a live row does not remove every retained copy.
Never overwrite the only good copy during a restore test. A new read-only query
does not by itself require rebuilding the backup system.

## Choose decisive evidence

| Changed boundary | Smallest useful proof, expanded for named risk |
|---|---|
| Query or index | Real engine/plan, representative data, correct bounded result and measured affected access path |
| Constraint or ownership | Valid write plus direct invalid/duplicate/foreign-owner attempt; state remains valid |
| Multi-write/retry | Failure/interleaving at the affected step, no partial invariant or duplicate effect |
| Migration | Previous-data upgrade and fresh setup when affected; failed-step recovery and consumer compatibility as due |
| Backup/recovery | Isolated restore, integrity and actual consumer read/write; promised loss/time bounds |

Reuse one fixture/consumer smoke across applicable risks. Add property/generated
cases for affected data/state spaces under the quality policy; no universal test
count substitutes for a proved invariant. Keep required unavailable-engine or
unperformed recovery proof open, rather than reporting mock results as acceptance.

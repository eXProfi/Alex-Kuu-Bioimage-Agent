
# Database Engineering

Make the smallest reliable data change using the project's actual engine, driver
and deployment model. Reuse `contracts-and-testing` and the due data/security
gates in `docs/PRODUCT_QUALITY.md`; this skill adds no database service or MCP.

## Establish the affected contract

- Identify data ownership, supported engine/version, schema/migration authority,
  connection lifecycle, consumers and the failure being prevented. Inspect actual
  constraints and query code, not just an ORM model or generated diagram.
- Reuse current storage and tools. Do not introduce an ORM, repository layer,
  cache, service database or distributed system for hypothetical future load.
  When choosing initial storage, weigh real access/concurrency/durability needs.
- Keep GUI/API/CLI/product MCP on the same state owner and authorization path.
  A development database MCP is an inspection tool, not product functionality.
- Use disposable local fixtures for tests and migration/restore rehearsals.
  Existing scoped authorization persists; shared/production/original data and
  destructive operations follow `docs/SECURITY_POLICY.md`. An available connection
  or credential is not permission to mutate it. Do not request routine approval
  for isolated task-owned fixtures.

## Implement only the changed boundary

1. Put enforceable invariants in the database where appropriate: keys, uniqueness,
   references, nullability and checks. Verify the engine actually enforces them.
   Preserve public identifiers, ownership, numeric/time semantics and compatibility.
2. Bind query values; allowlist structural query choices such as sort columns.
   Check access in the trusted execution path, including object/tenant scope.
   Use `secure-coding` for changed input/auth boundaries; client validation is
   insufficient and an ORM alone does not prove injection safety.
3. Make multi-write invariants atomic. Choose transaction/isolation and conflict
   handling for actual concurrent writers; protect retries from duplicate effects.
   Avoid speculative locking, queues or abstractions. Release connections and
   handle failed/uncertain commits without silently claiming success.
4. For schema/data changes, use the existing versioned migration path. Prove both
   a fresh setup and upgrade of representative previous data where supported.
   Account for partial failure, locks and rollback/forward recovery as relevant;
   never replace original data with an empty fresh database to make tests pass.
5. For query performance, inspect the real plan and representative cardinality;
   bound result sets and measure before adding indexes/caches. For recovery
   promises or changes, actually restore into an isolated target and check it.

Read only the relevant section of
[data-change-patterns.md](data-change-patterns.md) for schema,
concurrency, migration, query or recovery details.

## Prove and stop

Use the actual supported engine for affected database semantics; mocks cannot
prove constraints, migration SQL, locking or isolation. Combine the positive
consumer path with relevant failure cases: invalid/reference/duplicate data,
cross-owner access, concurrent writes, retry or interrupted migration. Select
cases by the changed risk; a query fix does not require a full restore exercise.
Run due property/adversarial/recovery gates from the existing quality policy,
not a new checklist for every edit. Keep test data synthetic or authorized and
redacted. Record engine/version, fixture/migration state, executed checks and
remaining limits in existing evidence. Never infer production readiness from a
successful empty-database run; stop when the scoped contract is proved.

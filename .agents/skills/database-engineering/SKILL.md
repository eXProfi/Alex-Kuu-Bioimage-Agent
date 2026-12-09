---
name: database-engineering
description: Change persisted data, transactions, schemas, queries, migration or recovery while preserving ownership and compatibility.
---

# Persistence engineering

Identify the single owner, actual persisted format and supported read/write
versions. Separate domain data from host layout/preferences and transient
handles. Do not add a universal migration system before a real format exists.

Choose atomic commit, conflict and durability semantics appropriate to the
storage. Validate untrusted data and preserve originals before destructive
repair. Existing production data needs an isolated representative fixture,
backup/restore and applicable forward/rollback migration proof.

Test causal constraints, transaction failure/recovery and changed consumer
compatibility. Use real query plans/data scale for an actual performance issue.
Keep credentials and private production data out of artifacts. Stop after
changed acceptance and due checks pass; no speculative database cleanup.

Read the relevant [workflow](references/workflow.md) and
[data-change patterns](references/data-change-patterns.md) for actual schema,
query, transaction, migration or recovery changes. These preserve engine-specific
constraint enforcement, trusted owner scope, uncertain-commit reconciliation,
representative previous-data upgrades and isolated restore proof. A mock or empty
fresh database cannot prove those guarantees; select only the affected risk.

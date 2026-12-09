# Connection packet: <namespaced module ID>

Complete once per public boundary; update when that boundary changes.

- Purpose, owner and exact allowed files:
- Package/wire protocol/domain schema versions; host API major/minor interval:
- Canonical manifest/domain/UI schemas: paths, IDs and SHA-256:
- Provides/requires, required/optional versions and unavailable behavior:
- Public exports/permitted imports and composition root owner:
- Domain/session/resource owners and read/mutation consistency:
- Concurrent edits: expected domain revision, atomic commit and stale-draft conflict policy:
- Commands/queries/events: inputs/outputs, units/nullability and errors:
- Caller identity, requested/granted rights and enforcement owner:
- Selected native/FFI/process/worker/WASM profile and concrete adapter:
- Discover/validate, grant/negotiate, prepare/ready, quiesce/dispose and rollback:
- Exact lifecycle entrypoints, execution thread/loop and borrowed versus owned ports:
- Threads, resource limits, timeouts, overflow, cancel/retry and teardown:
- UI contributions, initial snapshot, focus/actions and language/assets:
- Action inputs from focused document/selection/parameters, pending/error target and undo owner:
- Surface profile/factory, slot negotiation, view-instance generation and close/suspend behavior:
- Catalog paths/format/revision, base/complete/partial locales, shared namespaces, fallback and fonts:
- Snapshot/subscription/revision/gap policy, or why events are inapplicable:
- Wire source/target/session correlation, idempotency outcome inspection and cooperative cancellation:
- Persisted format compatibility/migration and distribution resources:
- Shared fixture plus standalone, integrated and real product MCP proof:
- Unproved gates and their owner:

No placeholders in a packet issued for implementation. Mark an inapplicable
field with its reason. Keep one canonical schema copy and one boundary owner.

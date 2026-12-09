# Progressive disclosure for product MCP

Design the first contact for a client that has never seen the product. Give it
enough information to find and perform one useful action. Keep detail for other
workflows available on demand. Use the product's own vocabulary for branches,
objects and operations. A focused product can have one branch.

## First contact and navigation

Use the official MCP SDK, standard initialization and the negotiated transport.
The initial `tools/list` exposes a small, stable set with concise descriptions
and compact input schemas. Give the client an obvious first call to read the
current scope and discover available branches. Include stable branch IDs and
one-line purposes. Describe the next valid step in the reply. Place the full
operation inventory, detailed schemas, manuals, logs and binary payloads behind
explicit reads. A host may enumerate every page of `tools/list` on connect.
Keep that entire eager catalog within the cold-start budget.

Group operations by recognizable workflows. Opening a branch returns only its
children or operations. Opening an operation returns its versioned input and
result schemas, preconditions, read/write effects, relevant errors and an
example when ambiguity warrants one. Large lists accept bounded page sizes
and return opaque continuation cursors. Bind a cursor to its scope, ordering
and snapshot or revision. Define how a client restarts after an expired cursor
or changed snapshot. Cap reply bytes even when a requested page could fit the
item limit. A short page can still have a continuation.

Resources and resource templates can serve branch indexes, schema documents
and result pages. Advertise supported capabilities at initialization. Where a
host consumes tools only, provide equivalent bounded discovery and reads via
stable tools. A client must be able to navigate and act without resource links,
dynamic tool registration, list-change notifications or instructions injected by
one particular host. A newly connected client must resolve explicit branch and
operation IDs without relying on another client's selected branch.

## Typed operations and authority

Record which branch and operation ID reaches each public application handler.
Every operation has a precise schema and stable semantics, including required
and optional fields, bounds and result references. A small public surface can
expose an operation as a typed tool directly. A larger one can accept a stable
operation ID, version and structured arguments through a shared invocation
tool. In that case describe the operation on demand and validate those arguments
against its exact schema before dispatch. Keep one handler and state owner for
the product UI, other clients and MCP.

Filter discovery to the caller's authorized scope. Resolve identity, object
access and operation permission again at execution and on each result, job or
resource read. Knowing an ID, URI or cursor grants no authority. Enforce any
required confirmation through the product's actual approval mechanism.

For products that coordinate several people or agents, resolve the next action
from the assigned object in the open document. Return the real input identifiers,
selection or source range and the next operation to discover. Starting from a
new user-created document must work as well as starting from a furnished example.
When input is missing, identify the operation that supplies it.

Specify which identity survives reconnect, which rights the owner granted it,
and what an imported document may carry. A creative profile can describe a
worker's style and expertise. Local authorization determines which operations
that worker can actually discover and execute. Verify with two differently
authorized clients, a denied direct call, a reconnect and a revoked grant.
If a stage spans multiple commands, expose its last committed work, changed
inputs, decision owner and recoverable next action through its own branch.

For a mutation on versioned state, declare the target, expected revision and
what a success returns. A stale request returns a conflict and a bounded way
to read current state. Where a retry can duplicate effects, specify the
idempotency key's scope, replay result and behavior on reuse with different
arguments. Define undo or recovery according to product semantics. For long
operations, return a job ID and expose bounded status, progress, terminal
result or error, and cancellation where supported. Specify the effect of
cancel/retry on partial output. Keep large artifacts behind authorized
references with metadata, paging or explicit range reads as appropriate.

Distinguish protocol errors from application failures. Return structured,
bounded application errors with a stable code, relevant field or object when
safe, and a recovery action where one exists. Use the SDK's tool error signal
for failed calls. Define how clients handle invalid arguments, unknown or
unavailable operations, rejected access, stale state and expired cursors.

## Evidence from a real client

Set numeric budgets in the product specification for the complete eager
catalog, a discovery page, an operation description and an ordinary result.
State the byte unit and counting rule. For comparable evidence, count the
UTF-8 bytes of compact JSON for every server response using a single recorded
serializer, including schemas, wrappers and repeated content. If startup
instructions or automatically read resources add content, include them in the
cold transcript. Record per-response size and cumulative cold size.

1. Start a fresh client against the real product entrypoint. Record negotiated
   capabilities, initialization, the complete initial catalog, byte counts and
   what the client can do next. Check that unrelated branch detail is absent.
2. From that same cold state, select one representative branch, discover a
   typed operation, perform it and inspect its result through the product's
   normal state owner. Record the additional calls, sizes, IDs and observed
   state or artifact. With multiple branches check that opening one does not
   retrieve a sibling's schemas. Exercise the tools-only route when resources
   provide the primary discovery path.
3. Exercise the boundaries the slice implements. Inspect a continuation and
   its end for paged data, an actionable invalid-input error, and a direct
   unauthorized call for protected operations. For versioned writes, check
   stale revision, replay when supported, and preserved state after rejection.
   For jobs, inspect a terminal result and any promised cancellation behavior.
   Report actual versus budgeted sizes and keep the scoped transcript or
   receipt with the outcome card. A template checker cannot supply this proof.

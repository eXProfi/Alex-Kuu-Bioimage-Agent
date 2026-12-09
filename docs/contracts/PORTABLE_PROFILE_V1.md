# Universal Module And Application Bus Contract

## Authority And Scope

This is the template's language-neutral connection policy. The project records
its concrete contracts in [the product specification](../TECHNICAL_SPECIFICATION.md).
The portable profile is `modular-app/1`, defined by
[module-contract-v1.schema.json](module-contract-v1.schema.json).
[Language profiles](../MODULE_LANGUAGE_PROFILES.md) describe implementation boundaries;
[the module packet](../templates/module.md) captures project decisions.
These are contract templates, not an installed bus, SDK or working application.

For existing projects use [MODULE_MIGRATION](MIGRATION.md). UI composition
follows [UI_MODULES](../UI_MODULES.md); user-visible strings require actual language
files under [LOCALIZATION](../LOCALIZATION.md), including a single-language product.
Freeze a connection packet once per changed boundary/version; later local work
links it and reuses valid evidence instead of refilling every field.

Apply this policy to independently developed/reusable feature modules and their
host. A helper function/file need not become a plugin. Separate domain logic,
host integration and optional presentation where those boundaries have consumers.
Use native modules/packages and one minimal host implementation first. No broker,
plugin loader, universal renderer, code generator, additional process or transport
is required merely to comply. Headless modules declare presentation `none`.

The bus is the application's logical connection boundary: typed dispatch, service
access, lifecycle and shared context. It may be direct calls in one process.
High-frequency local calculations remain direct inside the owning module.
The bus is not automatically an event-sourced database or network message broker.
Product MCP and the user surface call the same authorized operations/state owner.

For a small static application, one composition root, a typed operation table,
injected host context and an ordinary view factory are sufficient. Service ports
may be methods/fields on that context, not separate daemons or an interface per
method. Native manifest/negotiation data may be compiled metadata checked during
composition; no serialized handshake hop or dynamic registry lookup is required
inside one trusted binary. Publish/export the portable record at a real reusable
package/integration boundary. Do not require another crate/package for every
helper or a full external plugin loader before the first useful operation.

### Dependency Direction And The Composition Root

The composition root creates the host and binds concrete adapters once. Contract
types depend on no feature implementation; domain code depends on its own model
and declared ports; UI/infrastructure adapters depend inward on these contracts.
The host shell depends on public contributions, not feature-private widgets or
storage tables. A feature-to-feature call uses the declared owner's public port.
Do not hide dependency cycles in a shared `common` package, global registry or
event broadcast. Move a genuinely shared contract to its lowest useful owner;
cross-feature orchestration belongs to one explicit operation owner.

Freeze both build/import dependencies and runtime service dependencies. They are
different graphs: a clean manifest does not prove that source imports obey the
boundary. Prefer package exports/visibility and the stack's existing build/lint
checks; add an architecture check only for a concrete recurring forbidden edge.
One state owner means one owner per state responsibility and host session, not
one process-wide singleton or one giant host class. Multi-document and server
sessions have explicit identity and lifetime; their state cannot leak across users.

## 1. Freeze The Contract Before Independent Work

The host/integration owner freezes one connection packet before module work:

| Decision | Required value |
|---|---|
| Identity | Stable namespaced module/service/operation/event IDs; package version separately. |
| Protocol | `modular-app/1`, host API major/minor, exact canonical schema files/revisions. |
| Domain | Exact input/output/event schemas, units, coordinate/color spaces, nullability and errors. |
| Ownership | One owner per state/resource; host service implementations and authorized mutations. |
| Execution | One chosen native/FFI/process/WASM/worker profile, entrypoints, UI toolkit/surface profile. |
| Delivery | Ordering, deadlines, cancellation, idempotency, limits and snapshot recovery below. |
| Presentation | Full initial snapshot, style/assets, readiness barrier and runtime revision policy. |
| Proof | Same fixture and expected result through standalone, integrated user surface and product MCP. |

Give every agent the same packet and immutable contracts, with exact allowed
files and the integration owner. Contract consumers cannot redefine schema copies,
fork operation names, add another singleton bus/store or change connection rules
to finish their own module. Propose a versioned change to the shared owner first.
This does not itself authorize delegation.

Compatibility means adherence to this profile AND the same project/domain and
surface contracts. It cannot make arbitrary existing modules or different UI
toolkits binary compatible. Adapters translate an existing bus at its boundary;
they preserve identity, validation, grants, correlation, cancellation, ordering
and context revisions. Keep the existing bus/state owner. Do not bridge two
authoritative stores or silently reinterpret units, errors or operation meaning.
An adapter and its current producer/consumer proof are owned by integration.

## 2. Discovery And Compatibility

Each distributable module publishes a data-only manifest using `$defs.manifest`
in the schema. Its stable `id` is independent of display name, installation path
and package version. The host rejects duplicate IDs, missing required services,
dependency cycles and unsupported contracts before initialization/activation.
External packages supply this metadata without importing or loading their code;
`describe()` is a side-effect-free equivalent for trusted statically linked modules.
`provides` lists service IDs/API versions offered by this module; `requires`
lists dependencies. Resolve one provider per service ID before initialization;
duplicate providers fail unless the project has an explicit qualified selection
contract. Built-in host services use the same version rules. Core observation
and cancellation are host API services; UI hosts also provide presentation.

The fixed bootstrap is host-owned discovery, then `host.handshake` with
`$defs.handshakeRequest` and `$defs.handshakeResult`. The host API major must
match; select the highest mutually supported minor. Each required service has
its own API major/minimum minor; optional missing services disable their feature
explicitly. A wire profile change needs another protocol version and explicit
adapter; package SemVer does not negotiate the bus. Operation payload schema IDs
identify immutable versions; the project distributes their exact definitions.
No schema fetching/execution from a manifest-supplied URL is allowed.
The host retains the compatible minor behavior it advertises: a newer host
selects an older mutually supported minor when needed, not only its latest minor.
New optional functions use declared extension/service profiles; no mandatory field
or semantic change is smuggled into v1 during assembly. `modular.*` extension IDs
are reserved for the template profiles; project extensions use their own namespace.

Core operation/schema bindings are fixed below. Each URN maps to the named
definition in the canonical schema file; resolve locally, without network I/O.
`host.*` operation/service/stream IDs and `$host` are reserved for host services.
The bootstrap connection binds the discovered manifest ID before granting any
operation; claiming another ID inside a message never changes that binding.

| Operation/kind | Input schema URN suffix -> definition | Success schema URN suffix -> definition |
|---|---|---|
| `host.handshake` / command | `handshake:input:1` -> `handshakeRequest` | `handshake:output:1` -> `handshakeResult` |
| `host.observe` / command | `observe:input:1` -> `observeRequest` | `observe:output:1` -> `observeResult` |
| `host.observe.resume` / command | `observe:resume:1` -> `observeResume` | `ack:1` -> `ack` |
| `host.observe.close` / command | `observe:close:1` -> `observeClose` | `ack:1` -> `ack` |
| `host.cancel` / command | `cancel:input:1` -> `cancelRequest` | `cancel:output:1` -> `cancelResult` |
| `host.observe.invalidated` / event | `observe:invalidated:1` -> `observeInvalidated` | — |
| `host.presentation.changed` / event | `presentation:1` -> `presentation` | — |

Every suffix above is prefixed `urn:modular-app:`. Error replies always use
`urn:modular-app:error:1` -> `error`. Payloads of snapshots/events/domain operations
must ALSO validate against their registered schema; envelope validation alone
does not perform that lookup. Host presentation uses stream `host.presentation`;
its snapshot/event epoch/revision must equal the accompanying cursor.

Additional semantic validation is required: `min_minor <= max_minor`, unique IDs
within each registry/manifest collection, operation IDs in their owner's namespace,
operation grants included in manifest permissions, selected versions in offered
ranges, and granted permissions within host policy. Schema shape alone cannot
enforce these cross-record relationships. Unsupported core operation/schema
bindings fail explicitly, rather than being treated as similarly named events.

Within a compatible minor, optional fields may be added only at designated
extension points and only if old consumers accept them. Strict objects do not
allow arbitrary new fields. Missing required fields, changed units/defaults,
renamed operations and changed effects/errors require an incompatible contract
version or a proved migration. Validate at real runtime boundaries even when
generated types compile. Unknown required capabilities fail explicitly.
Changing private code/widgets does not version a public contract. A new operation,
view contribution or optional service can be registered alongside existing ones
without renaming their IDs or rewriting consumers. Version only the boundary
whose accepted meaning/shape actually changes; use the reserved extension points
for negotiated optional additions, not edits to the base protocol for each feature.

### Optional Services And Extension Decisions

A missing or version-incompatible optional service is unavailable to that consumer;
its declared degraded path must work without calling it. A compatible service that
is bound participates in initialization ordering, including cycle checks. Required
behavior cannot be relabeled optional to pass negotiation. Test capability through
the negotiated binding, not package version, exception swallowing or UI presence.
Default selection rejects ambiguous providers; a product needing multiple providers
freezes qualified service IDs/selection and proves that extension before using it.
Do not add dynamic loading, hot replacement or durable messaging just in case.

## 3. Host Services And State

The host registry supplies scoped ports for commands, queries, events, settings,
storage, paths, logging, jobs, optional GPU and presentation. Resolve declared
services once during initialization; no hidden service locator calls everywhere.
Each project defines their typed API/schema and permissions. A module cannot
discover undocumented internals or import another feature's implementation.

Business state belongs to its declared domain owner, not automatically to the
bus. Shared settings, selected design and shell layout belong to the host.
Module-local transient caches may mirror revisioned data but cannot become
another authority. UI controls and MCP invoke the owner; neither writes around
it. Cross-module transactions belong to an explicit operation owner; sending
several commands does not make a transaction or guarantee automatic rollback.

For concurrent edits of the same document/resource, freeze the operation's
revision/precondition and conflict policy. An observation cursor or idempotency
key alone does not prevent a lost update. The owner checks the expected domain
revision and commits atomically where required; a stale client preserves its
draft and handles `conflict` instead of blindly retrying a mutation. Put these
fields in that operation's domain schema, not a second universal transaction bus.

For stateful subscriptions use host operation `host.observe`: atomically capture
snapshot + `{stream, epoch, revision}` and install a subscription whose queued
events start strictly after that revision. The returned subscription ID scopes
delivery and disposal. Keep delivery paused until snapshot installation is
acknowledged. An implementation may use subscribe-first + buffered replay with
the same guarantee. Separate snapshot and subscribe calls without this guarantee
are invalid. Gaps/overflow/restart epochs force resnapshot, never stale rendering.
Use this mechanism for presentation too; it prevents the read/subscribe race.

The observation result contains a full `snapshot` validated by `snapshot_schema`.
`host.observe.resume` acknowledges the installed cursor and starts queued delivery;
an expired/invalid ticket returns `conflict`. `host.observe.close` releases the
subscription idempotently (`accepted: true` also when already closed). Both are
scoped to the requesting connection. Every state event has a `subscription_id`
and `state` cursor and is delivered to that subscriber, never blind broadcast.
`host.observe.invalidated` tells that subscriber why to resnapshot; if the transport
is gone, reconnection itself invalidates all old tickets. Projects define domain
snapshot/event schemas in the packet; the template does not invent domain data.
A purely local immutable context can use a typed parameter with the same ordering.

## 4. Message And Execution Semantics

`$defs.message` defines the portable envelope. Native dispatch may use equivalent
typed values without serialization; a real cross-language/process boundary uses
validated data. `source` is stamped/checked by the authenticated host connection,
never trusted because a sender wrote it. `target` is a registered owner; only
events may use `*`, limited to authorized subscribers. IDs are unique within a
host session. Replies carry a new ID, the request's operation name and `reply_to`.

| Kind | Meaning |
|---|---|
| `command` | Request a mutation at its owner; final result/error is correlated. |
| `query` | Read without domain mutation; may update internal disposable caches. |
| `result` | Validated success payload using that operation's output schema. |
| `error` | Stable code, safe message and retryability; no hidden success/partial commit. |
| `event` | Fact after commit, using its event schema; never an implicit command. |

Every command/query has a finite `timeout_ms`; the host clamps it to project
limits and accounts for queue time. Timeout or a lost reply means outcome may
be unknown; it does not prove rollback. No automatic retries for mutations.
An idempotency key is effective only for operations whose owner atomically
deduplicates it with the effect, bound to caller + operation + input digest and
documented retention. Reuse with different input is `conflict`.

Default guarantees: no durable delivery and no exactly-once claim. Within one
live subscription, deliver committed state events in increasing stream revision;
cross-stream total order is absent. A project that needs durable replay specifies
its journal/retention/recovery first. Do not use events as the only source of
current state. Reject duplicate/stale events; a gap requires authoritative sync.

State stream revisions increase by exactly one per committed stream update;
do not filter away revisions while expecting contiguous delivery. Before integer
exhaustion, start a new epoch and resnapshot. Observation tickets bind stream,
epoch, subscriber and connection; resume cannot acknowledge somebody else's ticket.

Long operations return a job handle promptly and use a host job service for
status/progress/result/error. Job schema, owner, terminal state and result lifetime
are fixed in the packet. `host.cancel` requests cooperative cancellation by
request/job ID (unique in the session); it reports whether accepted, already
terminal or too late. An immediate job-handle response acknowledges admission,
not completion; only the job's terminal result can prove the requested effect.
Cancellation cannot promise undo of committed effects. Late replies cannot
overwrite a newer selection/request or revive an unloaded module.

Set numeric project limits before first runtime proof: request bytes/depth,
queue length, subscriber count, in-flight jobs, payload/resource sizes, deadlines
and log retention. The JSON schema's field bounds are not byte/CPU admission
control. Under pressure reject commands with `busy`; coalesce only declared
replaceable progress events. Overflow of lossless state delivery invalidates
the subscription and requires resnapshot. Never grow queues without bounds or
block the UI/render thread. Reentrant callbacks cannot hold owner locks.

Base error codes are `invalid_input`, `incompatible`, `unauthorized`, `unavailable`,
`conflict`, `busy`, `deadline_exceeded`, `cancelled`, `internal`. Typed domain
details are registered separately. Log correlation IDs and bounded redacted
diagnostics; transport stdout is not a logging channel.

Observation is authorized as well as mutation: snapshot, queued events and resource
handles must all match the bound principal/session scope. A restricted view of a
stream needs its own coherent cursor/snapshot contract; do not leak inaccessible
records or create unexplained revision gaps by filtering a global stream afterward.
When grants/session membership change, revoke affected subscriptions/leases and
recheck protected effects at their owner. A job accepted earlier is not permanent
authority to write after permission revocation. Apply only where such sessions or
mutable grants exist; a trusted static binary does not need a synthetic auth server.

## 5. Lifecycle, Standalone And Integration

Required host phases: discover/validate -> negotiate/grant -> initialize services
and context -> prepare resources/presentation -> ready -> active -> quiesce ->
dispose. These are lifecycle semantics, not a compulsory class hierarchy.
The native/surface profile binds these phases to an explicit port: `describe()`
returns the manifest; `connect(host_context)` acquires the negotiated services;
`prepare(initial_context)` completes initialization without visibility;
`activate()` permits user-visible operation; `quiesce(deadline)` stops new work;
`dispose()` releases ownership. These logical names/semantics remain stable;
sync/async signatures and process bindings are frozen in the connection packet.
`ready` means required dependencies, initial data and presentation are installed,
not merely that a module was imported. No user-visible UI or subscriptions with
effects are started during import/static initialization.

Initialization failure releases already acquired resources in reverse dependency
order. Stop admission before shutdown; drain/cancel work to a bounded deadline,
detach subscriptions and callbacks, dispose owned resources and release services.
Repeated cleanup is safe. An in-process plugin cannot promise crash isolation;
use a justified process boundary when that guarantee is required. Do not kill
unrelated processes or assume every extension can be hot-unloaded.

Standalone runs the same domain and UI adapters with a small host implementing
the same ports, grants, lifecycle and design bootstrap. Differences belong to the
composition root: owned window/services/settings namespace, not alternate logic.
A headless library can use a CLI/MCP harness; no empty GUI is required.
Integration reuses these entrypoints without opening an unwanted second root
window, renderer, event loop or settings store. Standalone success alone cannot
prove integrated behavior.
The same binary/run configuration can serve both compositions when it genuinely
exercises those boundaries. A one-module first slice uses its current minimal
host; it does not build a second full application or every future embedding host.

## 6. Data, Trust And Resources

Use a JSON-compatible baseline: UTF-8, explicit schemas, finite numbers, explicit
units and UTC time format. Values outside JavaScript's safe integer range travel
as schema-declared decimal strings; bytes as bounded resource references, not
JSON arrays/Base64 by default. No functions, class instances, Rust pointers,
Python pickle, DOM nodes, GPU objects or executable theme/CSS in wire payloads.
JSON is the baseline contract, not a requirement to serialize local typed calls.
An alternate binary/zero-copy transport requires exact equivalent schemas and
consumer proof; it cannot silently change byte order, units or ownership.

The portable exact integer interval is `-9007199254740991` through
`9007199254740991`. The development checker rejects larger exact Python/JSON
integers before schema traversal, including within otherwise unknown domain
payloads. Boolean values remain Boolean; finite floats retain approximate number
semantics. A domain schema must explicitly declare the decimal-string encoding
for larger exact integers. This portable boundary does not change an unrelated
trusted native API's declared numeric types.

Large files/images/tensors travel as host-authorized handles with owner, media
type/shape/strides/color space as relevant, access rights and release/expiry rules.
Do not expose arbitrary paths or assume a pointer/texture is shareable between
processes/devices. A local handle is not a portable wire handle. Bound allocation,
validate resource scope and revoke handles when their owning module/session ends.

Manifests, IPC, package metadata and UI assets are untrusted inputs. Parse data,
not code; enforce actual operation/resource permission at the owner. Requested
manifest permissions are not grants. The host binds grants to a connection and
returns them during handshake, with no secrets/capability tokens in logs.
Validate paths, origin/frame/worker identity and network scope where applicable.
No unauthenticated listening socket, remote asset import or dynamic library
search path is created merely because the contract supports external modules.
Trusted in-process native/Python/JS plugins are not sandboxed by these ports;
host grants are a cooperative boundary there. Untrusted executable extensions
need an actual isolation boundary and restricted host capabilities before loading.

## 7. One Presentation Owner, Before The First Frame

The host owns a full immutable `$defs.presentation` snapshot. Its epoch/revision,
style ID, resolved light/dark scheme, semantic colors, typography, spacing, control
and panel radii, control variant, density, icon set, locale/direction, contrast
and motion preferences are delivered through the same context service/bus.
Application content values and artistic scene colors have separate domain owners.
Colors use unpremultiplied sRGB hex with optional alpha; typography/geometry use
logical pixels and line height is a multiplier. Native adapters document their
unit conversion. An epoch changes on host restart; revisions never compare across
epochs. Style, font and icon IDs resolve through the host's approved registries.
Theme data cannot execute CSS, shaders, scripts, URLs or file operations.

Adapters map semantic tokens to the chosen toolkit: CSS variables/theme provider,
native styles/widgets or renderer uniforms. Layout and visual variants come from
host component/style contracts; changing a style ID does not magically restyle
hard-coded widgets. Reuse host controls where possible. Module brand colors,
spacing, shapes and fonts cannot override the host silently. Namespaced data-only
extensions must be declared in the packet; they do not bypass input validation.
Required fonts/icons/style variants are versioned packaged resources or safely
resolved host resources, with a documented fallback chosen before display.

Cold start has a mandatory visibility barrier:

1. Before constructing a visible root, the host resolves persisted selection,
   OS preferences and permitted defaults using a documented precedence. Validate
   cached context and its version. A project's forced accessibility mode takes
   precedence over an incompatible decorative style.
2. Resolve the complete snapshot and required assets. Obtain its atomic observation
   ticket. In native UI keep the root/window hidden; on web apply the host's early
   head/bootstrap variables and color scheme before paint, and supply the same
   snapshot to SSR/hydration. No unrelated visible default theme is acceptable.
3. Initialize each module with that snapshot and apply it synchronously before
   mount/show/first canvas render. Load/select required fonts/icons first, or use
   the approved initial fallback consistently. A lazy panel, portal, overlay,
   detached window, embedded webview and worker-rendered view obey the same barrier.
4. Acknowledge readiness for the exact epoch/revision. If a newer snapshot arrived
   during preparation, apply it before becoming visible. Reveal/render only with
   the currently committed context, then continue ordered observation.

Do not implement startup by showing defaults and fixing them in a post-render
effect, timer or later theme event. Server output and client selection must agree;
if a server cannot know the preference, use a safe pre-paint client bootstrap
or withhold themed content. CSP and output escaping still apply. Never fix
hydration mismatch by suppressing warnings while showing the wrong theme.

The host defines a finite startup budget and failure policy. A broken settings
file, unavailable asset or slow service yields an approved cached/default snapshot
before display, or a deliberate minimal loading/error surface with its own correct
initial styling. Do not keep the entire application invisible indefinitely.
Later intentional preference changes are normal transitions, not startup fixes.
Late startup replies cannot silently replace the visible fallback as a belated
correction; any subsequent update obeys the host's explicit preference/update policy.

At runtime the host prepares a complete new revision, modules stage required
assets, and the UI coordinator commits it at a frame boundary. Validate revisions
and ignore stale async work. A module that cannot prepare is kept hidden with an
explicit error/fallback policy; do not leave a mixed old/new visible surface.
Cross-process/native windows may not have a physically atomic shared compositor:
declare the achievable guarantee and coordinate hide/reveal or documented bounded
transition, rather than promising impossible global frame simultaneity.

Accessibility is part of the context: text/icon contrast, focus, disabled/error
states, high contrast/forced colors, reduced motion, scalable type and direction.
System-enforced native/web colors may override decorative tokens. Keep semantic
labels and interactions independent of theme. Follow [UI reference rules](../UI_DESIGN_REFERENCES.md)
and required agent-owned capture AND viewing of the actual initial screen.

## 8. Minimum Conformance And Acceptance

Freeze expectations before parallel module implementation. Prove only implemented
profiles; do not implement every transport/language to validate this policy.
Apply the gates below when their boundary is first introduced or changed. They
are not a compulsory full rerun after every local module implementation edit.

| Changed boundary | Smallest due proof |
|---|---|
| Local implementation, unchanged ports/lifetime/UI bootstrap | Targeted behavior regression and affected consumer; reuse connection/startup proof. |
| Operation/schema/ownership or authorization | Producer/consumer plus representative user/MCP operation/error and affected protection. |
| Connection, transport, lifecycle or state synchronization | Schema/semantic checks and the relevant incompatibility/race/timeout/disposal cases below. |
| New visible surface or changed theme/locale bootstrap | Actual affected UI plus early-frame evidence and relevant resource/fallback case. |
| Catalog/text/control styling only | Changed catalog/parser/key/affected view proof; no unchanged handshake/all-theme/all-locale rerun. |
| Release, new promised locale/platform/transport | Its declared compatibility/packaging and full due gates; no claim of unrun coverage. |

Native typed calls inside a trusted process need not serialize/validate the same
value repeatedly at every helper. Validate once at the real input/ownership
boundary, retain authoritative types and enforce permission at the effect.
Full conformance runs at first assembly or a changed connection contract; one
representative smoke may satisfy several obligations. No tests of documentation
wording, incidental private structure or every automatable pixel are required.

- Schema validation plus incompatible major, missing service, duplicate ID,
  invalid/ungranted command and malformed payload; no unauthorized effect.
- One real operation and error through the standalone host, integrated host/user
  surface and product MCP, reusing the same domain owner. When combining two
  independently supplied modules, prove their agreed operation/event without
  consumer contract edits. A one-module first slice uses its actual consumer;
  it never needs a dummy second module or all future integration targets.
- A state change between initial read and live attachment, restart epoch, event
  gap, queue overflow, timeout/late result and shutdown/unsubscribe as applicable.
- Cold start with saved nondefault style, OS/accessibility preference, lazy panel
  and asset/settings failure. Capture and view the earliest visible frames and
  loaded screen; a final themed screenshot alone cannot prove absence of flash.
  Use early frame capture/filmstrip or equivalent native render/present evidence
  plus actual capture; an unobserved first-frame boundary remains unproved.
- Runtime style/color/shape change and resource disposal; three.js and platform
  specifics follow the chosen [language profile](../MODULE_LANGUAGE_PROFILES.md).

Acceptance records exact schema/profile version, engine/toolkit/platform, fixture,
commands and artifacts, with unrun/blocked limits. The schema alone proves data
shape, not authorization, lifecycle, visual fidelity or runtime interoperability.
Do not create template maintenance history in the new project's task queue.

### Development Checker

`--kind composition --input <composition.json>` optionally checks a selected
assembly before runtime. `$defs.composition` is a development inventory with
`version: 1`, `host_api` (major/min_minor/max_minor), `host_services` (offered
service records), optional `host_operations` (operation records) and `modules`
(the actual manifests, including UI extensions). Export this from the existing
composition root/build metadata when useful; never maintain a second registry.
It accepts one module and arbitrary module order. It rejects duplicate module or
service/operation/event IDs, missing/incompatible required services, host API
interval mismatch, bound dependency cycles and UI actions without registered
commands or a declared service dependency on an external module owner. Compatible
optional services in the inventory are considered bound; missing/incompatible
ones are skipped. Qualified multi-provider selection needs the project's own
equivalent validator. The CLI does not import modules or start any service.

Composition preflight validates UI metadata, not catalog files, factory/toolkit
compatibility, slots, runtime grants or effects. Use `ui-manifest` with each actual
package root for catalog checks and the real host for the remaining guarantees.
An existing equivalent native preflight is sufficient; this inventory is optional.

`scripts/validate_module_contract.py` checks base manifest/message/presentation
shape and bounded semantic invariants. `--kind ui-manifest --input <module.json>`
also checks the extension profile and real catalog files relative to that package.
For an exported manifest outside its package, pass the actual `--package-root`.
The file check targets source/exported package resources. Embedded or pinned
shared catalogs may use the project's equivalent native resource/build validator;
record its actual evidence instead of copying dummy files to satisfy this CLI.
`--kind ui-presentation` checks the localized presentation context extension.
The project may reuse an equivalent native validator; Python is not a product
runtime dependency or an additional bus. This optional development command needs
`jsonschema>=4.18,<5` (2020-12/local registry support); absent dependency is an explicit error, not a
pass or automatic installation. Provision it in the existing dev/test environment
only when this checker is used. Exit codes: 0 scoped valid, 1 invalid data,
2 environment/operational failure. Tests use unittest and the same dependency.

The checker uses trusted local schemas and bounded UTF-8 JSON, rejects duplicate
keys, nonfinite values and unsafe exact integers, and checks core operation binding, versions/namespaces/grants,
UI metadata and JSON catalog coverage. Its 1 MiB file, 64-depth and 100000-node
development budgets are not the product's negotiated transport limits. It cannot
authenticate a connection, inspect a domain effect, compile ICU/Fluent parameters,
validate another toolkit or render a screen; its success message states the scope.
Native message-format/parser and actual runtime/UI checks stay due where relevant.

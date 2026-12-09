# Turn An Existing Project Into Reusable Modules

This is the brownfield route for [MODULARITY](../MODULARITY.md). Preserve the current
product while exposing a useful stable boundary. Do not begin with a new universal
framework, a repository-wide rename, a crate/package per file or replacement of
the existing bus/UI toolkit. Future large solutions reuse accepted modules;
an unrelated existing project is not automatically compatible before this work.

Use the existing task/packet under the product specification. Record current behavior,
selected host, mapping and evidence there; no second migration/task registry.
Template preparation itself never creates product tasks/history in this tree.

## 1. Read-Only Inventory And Host Selection

Identify only the first useful boundary and its actual consumers:

| Question | Evidence to inspect |
|---|---|
| What value must survive? | Current real input -> operation -> saved/returned result, UI/MCP entrypoints. |
| Who owns state? | Domain/session objects, storage/settings, background jobs and undo. |
| What is already reusable? | Existing libraries, typed commands/events/services, UI controls/tokens and localization files. |
| What prevents embedding? | Globals, launch-on-import, second event loop/window, direct store access, cwd paths, copied assets, ABI assumptions. |
| What must stay compatible? | Public IDs/API, documents, settings/workspaces, external callers and platform support. |
| Which host wins? | Existing app/bus best suited to the target solution; concrete surface and service profile. |

Use a fresh useful graph when available; exact source/callers and current product
evidence remain authoritative. Do not index every unrelated repository or rebuild
all graphs before the first boundary is known. Preserve dirty trees and private
assets. Reading projects is not authority to copy their data or change them.

Prefer the established host/bus when it meets the required guarantees. If it
cannot, record the specific failing boundary, smallest adapter/change and proof.
The chosen host owns integration; separately created modules do not negotiate
incompatible connection principles during the final merge.

## 2. Freeze A Behavior Baseline And Target Packet

Choose a representative permitted fixture and inspect the current real result.
Keep originals unchanged; isolate mutable test/user state. Define success by
meaningful consumer values/workflow, not by recompilation or invented hashes.
Record current commands and a small error case, plus actual UI evidence if UI
behavior will change. Reuse a valid warm build and existing product MCP path.

Freeze IDs, native/domain schemas, units/errors, ownership, dependency/service
versions, transport/surface and resource lifecycle. Extend the
[connection packet](../templates/module.md) with this mapping:

| Existing contract/owner | Target contract/owner | Adapter location | Compatibility/proof | Removal trigger if temporary |
|---|---|---|---|---|
| `<actual API/state/view>` | `<module port and host service>` | `<one exact boundary>` | `<same fixture/result; public callers preserved>` | `<specific consumer migration; not arbitrary date>` |

Unresolved blocking facts have an owner; optional future languages/services remain
coarse. Do not design every future module before extracting the first one.

## 3. Extract One Vertical Slice

Inventory build/import edges separately from runtime service requirements. Choose
the public export surface and composition root; reject private imports, duplicated
contracts and cycles instead of just moving files into directories named modules.
Capture the selected consumer/host versions, package resources and existing
settings scope. Use the native composition checks or optional `--kind composition`
preflight from MODULARITY when assembling manifests. Metadata success alone does
not establish behavioral equivalence or allow removal of the old public adapter.

1. Preserve the old entrypoint while exposing the chosen domain operation through
   a library/native port. Move only its causal dependencies. Keep UI/CLI/MCP
   wrappers calling the same owner; no parallel demo implementation/state.
2. Add a thin compatibility adapter at the old or target boundary. Preserve public
   command IDs/data formats with aliases/migration where needed. A deliberate
   boundary adapter is useful; a wrapper chain around every helper is not.
3. Inject scoped host services for the boundary's real settings/resources/logging/
   jobs. Remove launch side effects and hidden singletons only where this slice
   needs it. Leave unrelated internals alone.
4. Bind its UI through [UI_MODULES](../UI_MODULES.md): retain feature content and a
   native view factory; let the host own shell/windows, focus and design/locale.
   Keep state independent of whether its view is open. For a headless module,
   a CLI/MCP harness is enough; don't create an empty standalone GUI.
5. Run the same domain/UI factory in a small standalone host and the chosen
   integrated host. Standalone differences are composition/settings namespace,
   not business logic or another bus implementation with different semantics.
6. Prove the real user/MCP/consumer path. When a second existing module is ready,
   integrate it against the same frozen contracts; do not create a dummy second
   module solely to satisfy a test. Correct the adapter/contract owner once if
   actual incompatibility appears, rather than patching every consumer.

Language-native extraction is preferred: a Rust library/workspace boundary with
no cross-DLL trait assumption; a Python package with explicit construction and
no import-time event loop; an ESM/TS package with DOM/framework adapters outside
domain code. Existing useful library boundaries need not be split further.
Only the chosen IPC/WASM/FFI profile incurs its serialization/isolation checks.

## 4. UI, Data And Packaging Compatibility

Don't rewrite a valuable legacy UI as a generic dashboard. Map its command and
parameter metadata, semantic tokens, locale keys, panel IDs and layout constraints
to the target host. Preserve reference composition and workflows. Use an explicit
surface adapter for another toolkit; declare unsupported focus/IME/accessibility/
GPU cases before claiming compatibility. A hidden old application behind a
screenshot cannot count as an integrated module.

The old binary can remain an authorized standalone composition while integration
uses the same library/view adapter. It must not open itself again from inside the
host, start another renderer unintentionally or overwrite host settings. Share
resource leases where compatible; copy/IPC is explicit when sharing is impossible.

Preserve document schemas and public service errors unless an actual change is
required. If changing persisted formats/settings/workspaces, define supported
read/write compatibility, isolated backup/restore and migration/rollback evidence.
A code move alone does not require a backup project or full data migration.
Layout/theme/locale migrations are distinct from document/content migration.
Package required resources/catalogs and remove assumptions about developer cwd,
absolute personal paths or optional local checkout contents.

## 5. Incremental Rollout And Completion

One module is reusable when its accepted port, standalone composition, current
integrated consumer and relevant error/lifetime/UI contracts work. Keep remaining
legacy features intact; expand extraction only for the next required outcome.
Retire a compatibility adapter when its last supported consumer has migrated and
evidence permits it. Do not retain two authoritative stores indefinitely.

An introduced switch/adapter needs an explicit failure/rollback route. Prefer
rollback of code/composition while preserving originals; after an incompatible
data write, a code rollback alone may be unsafe. State the actual recovery limit.
Don't invent permanent feature flags, a plugin marketplace, hot reload or every
platform package merely to make future reuse conceivable.

Prove changed boundaries only. Reuse baseline and unaffected evidence; one real
operation may cover owner routing, UI, MCP and consumer result. Broader regression,
cross-platform, language-complete and packaging checks run at their due gate.
Keep required security/data/accessibility/compatibility checks; remove duplicate
or purely cosmetic assertions that do not protect a meaningful invariant.
Read-only analysis is not migration acceptance, and schema/compile success is
not proof that a real existing project was successfully modularized.

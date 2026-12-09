# Modules that compose

A module is a cohesive capability with a public port and explicit state owner,
not every file or helper. A typed in-process operation table is a valid bus;
network brokers and plugin loaders require a product reason.

The detailed [portable v1 profile](contracts/PORTABLE_PROFILE_V1.md) retains the
exact wire/core bindings, caller/session rules, observation handshake, resource
limits, cancellation, first-visibility coordination and conformance obligations.
Read it when selecting or changing those boundaries. A synchronous native
profile need not invent a wire transport, async jobs or events. The trusted
`examples/text_app` reference implements the declared native subset only.
For extraction from an existing application, follow the
[migration route](contracts/MIGRATION.md) while preserving its current owner.

Portable integer values are exact only within `-9007199254740991` through
`9007199254740991`. The development checker rejects larger Python/JSON integers
before schema checks. Exact larger integers require schema-declared decimal
strings; finite floating-point numbers retain their declared approximate number
semantics. This does not serialize or constrain an unrelated typed native API.

```text
UI / CLI / product MCP → application public operations → domain
                               ↑ ports                  ↑
                         infrastructure adapters ───────┘
composition root binds scoped services, factories and lifetime
```

## Freeze the connection

Before independent implementation, fill the [connection packet](templates/module.md):
canonical schemas and hashes, input/output/units/errors, provided and required
services, versions, grants, state/resources/session owners, lifetime, limits,
selected native profile and actual acceptance commands. All workers receive
the same exact files. Never fork a schema inside a feature.

Keep package, host API, wire protocol and domain schema versions distinct.
For the retained `modular-app/1` profile, API majors match and supported minor
intervals overlap; a provider has the required service major and at least the
required minor. Each service ID has one provider. Changed meaning, units,
required fields or errors can be breaking even when JSON shape is unchanged.
In the portable v1 profile, absent or incompatible optional services are
unavailable and do not fail composition; compatible optional services join
dependency ordering. Required services fail when unavailable. A stricter native
profile must declare and test its additional policy explicitly.

The canonical [base schema](contracts/module-contract-v1.schema.json) and
[UI schema](contracts/ui-module-v1.schema.json) retain their v1 identifiers.
Base manifests are strict (`additionalProperties: false`); use only declared
namespaced extensions. Do not add required fields to v1 or silently widen a
strict consumer. The contract owner coordinates changes with consumers.

## Own state and dependencies

Feature imports remain private to the feature except for declared public ports.
Contracts and domain point inward; no feature reaches into another feature's
store, widget or database table. Inject scoped ports instead of hiding cycles
in `common`, a global service locator, broadcast bus or second store.

One composition root owns binding and lifetime. Each domain/session/resource
has one owner; a distinct operation owner orchestrates cross-feature workflows.
The host does not become the domain's god object. Caller, document and session
identity remain explicit. UI and MCP traverse the identical authorization path.

## Start, fail and stop

1. Validate data before loading external code: duplicate module/provider IDs,
   missing/incompatible required services, incompatible host/schema versions and
   cycles fail preflight. A manifest requests capabilities; the host grants them.
2. Negotiate/grant, prepare, then start providers before consumers with only
   their granted ports. Ready/activation follows
   successful startup. On failure, release acquired resources in reverse order,
   preserve the original error and expose cleanup failures. Quiesce admission
   before disposal and bound draining/cancellation. Stop is idempotent.
3. Declare applicable payload/depth/queue/in-flight/deadline limits, overflow,
   cancellation and retry semantics. An unknown command result needs outcome
   inspection or idempotency; cancellation does not promise side-effect rollback.
4. Event profiles declare atomic snapshot/subscription, correlation, stream
   order, epoch/revision, gap detection and snapshot recovery. Do not invent a network protocol for a
   synchronous local call that needs none.
5. In-process native code is trusted, not sandboxed. Untrusted code needs an
   isolation boundary and bounded transport. Select the appropriate
   [execution profile](MODULE_LANGUAGE_PROFILES.md), not all profiles at once.

## UI and proof

The host owns presentation, locale, focus and shared resources; modules expose
public contributions. [UI_MODULES](UI_MODULES.md) and [LOCALIZATION](LOCALIZATION.md)
require initial settings/styles/catalogs/fonts/snapshots before visibility.

`scripts/validate_module_contract.py` checks portable manifest, message,
composition and UI metadata. It does not prove domain payloads, runtime grants,
effects, ABI, UI, packaging or MCP behavior. Native package visibility/import
checks protect the build graph; composition preflight protects service binding.

Prove changed valid/invalid payloads and grants, shared consumer/provider
fixtures, real multi-module assembly, missing/incompatible dependencies and
applicable startup rollback/cleanup. Exercise the primary user and MCP paths.
Add concurrency/recovery/security proof for affected risks. Reuse unchanged
proof after a local edit. Migrate through a public adapter to the existing
owner and one consumer first; do not rebuild the application around a new bus.

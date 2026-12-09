# Conditional execution profiles

Select the profile needed by the product and connection packet. These are
boundary guarantees, not a mandate to implement every runtime or one universal
loader. [MODULARITY](MODULARITY.md) owns shared versions, grants and lifetime.

The [detailed native profiles](contracts/NATIVE_PROFILES.md) preserve language,
toolkit, packaging, executor, resource, cancellation and consumer obligations.
Read only the selected profile and its actual integration boundaries.

| Profile | Native boundary guarantees |
|---|---|
| Rust | Crates/modules enforce public ports; shared DTOs/traits have one contracts owner. Declare errors, executor/thread affinity and Send/Sync requirements. Stop/Drop releases resources. Rust ABI does not cross dynamic-library boundaries. |
| Python | Explicit public package API/Protocol and factories; no import effects or sibling internals. One loop/state owner, external-input runtime validation and packaged assets/catalogs. `text_app` is a trusted synchronous reference only. |
| JS/TS | Package exports/import rules and strict typing plus runtime validation of external input. Dispose subscriptions/workers/URLs; preserve identity/revision across late results. No competing component store. |
| GPU/three.js | One scene/renderer/device/context/frame-loop owner. Declare units, coordinate/color space and resource disposal. Contributions share that owner; real target GPU proof remains due. |
| FFI | Versioned C-compatible bridge with explicit layout, encoding, sizes, allocator and release ownership. No panic/exception crosses ABI. Validate real producer/consumer binaries. |
| Process/worker | Framing, bounded transport/queues/deadlines, explicit identity/grants, correlation/status/cancel and crash recovery. The process boundary does not create a second persistent owner. |
| WASM | Explicit imports/exports/capabilities, buffer ownership, supported memory/fuel limits and host surface adapter. No implied toolkit compatibility. |

Use native typecheck, package visibility, build and resource-packaging checks in
addition to composition preflight. Cross-language fixtures exercise actual
startup, operation, failure and teardown. Code generation, brokers and loaders
are conditional. [Rust](RUST_PROFILE.md) and
[Windows binary packages](WINDOWS_BINARY_MODULES.md) refine selected profiles.

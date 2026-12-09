# Module Implementation Profiles

These profiles implement [the universal contract](../MODULARITY.md), not different
protocols. Select only the project's real stack/transport in the product specification.
The portable schema and frozen domain/surface contracts remain authoritative.
Native performance and existing framework guarantees take precedence over
unnecessary serialization. No library mentioned here is a required dependency.

All stacks follow [UI_MODULES](../UI_MODULES.md), [LOCALIZATION](../LOCALIZATION.md)
for actual language files and [MODULE_MIGRATION](MIGRATION.md) for existing
code. Local native ports are the fast default; JSON/FFI/IPC and their extra checks
are due only at a real selected boundary. Never put media/audio/render samples
or every widget draw through serialized messages merely to claim bus compliance.

## Rust

- Use a library crate for domain logic and an optional UI adapter/standalone bin;
  a Cargo workspace can share contracts and dependency versions. A crate per
  meaningful reusable boundary is useful; a crate per feature function is not.
  Workspace membership does not itself provide runtime isolation or a bus.
- Define typed host ports and errors in the accepted API crate. Enums/structs and
  explicit `Result`/async interfaces must preserve portable field semantics.
  `serde` is one possible serialization tool. Share an executor/service context;
  do not secretly create a Tokio runtime in each module. UI-thread-only values
  are not forced into `Send + Sync`; schedule work onto the correct owner.
- Static Rust linkage is the simplest default. Rust has no generally stable
  native ABI for independently compiled trait objects, `String`, `Vec`, async
  futures or compiler layouts. Never pass them directly through a DLL boundary.
  Use a reviewed C ABI with opaque handles/buffers, explicit allocation/release
  and error/panic rules, a deliberately selected stable-ABI framework, or IPC/WASM.
  A `cdylib` alone does not make a stable interface.
- Record compiler/target/features and API dependency constraints for static modules;
  version a dynamic ABI separately. Catch/contain panics only at supported unwind
  boundaries; no unwind across FFI, no claim that `catch_unwind` catches aborts.
  Do not unload code while its tasks, vtables, callbacks or resources remain live.
- Model ownership with handles, RAII and scoped subscriptions; cancellation/drop
  of a future does not automatically undo a mutation or stop a blocking worker.
  Specify cooperative cancellation and bounded joins. Avoid holding mutex guards
  over callbacks/await or invoking UI while domain owner locks are held.
- egui/eframe, winit/wgpu and Tauri use their own lifecycle. Install host style,
  fonts and viewport settings before the first show/present; delay visibility or
  supply a correctly styled startup surface. Tauri's webview also needs pre-paint
  CSS/context and its backend needs the same command owner as MCP.
  Deferred toolkit font/style installation may need an off-screen warm frame;
  readiness means the selected fonts/style are active, not just setter calls.
  Immediate-mode views receive one host context per pass; they do not subscribe
  or reparse catalogs for each widget. Compile/embed real language files through
  the chosen localization library, preserving stable IDs outside translated text.
- Borrow GPU device/queue/context from a host service when in the same compatible
  process/device. Specify thread affinity, texture format/color space, lifetime
  and device-loss recovery. Cross-process/device textures require a proved native
  sharing protocol or copy path, not a serialized pointer.

Use `pub`/package boundaries deliberately: consumers import the public contract,
not the host's concrete state or private sibling implementation. Keep GUI/runtime
dependencies behind selected adapter/features so a claimed headless library builds
without a windowing stack. Cargo features unify across consumers; they are additive
capabilities, not reliable mutually exclusive runtime modes. Test shipped feature
combinations, including headless only if promised. Record MSRV/target and lock
application dependencies consistently.

Async cancellation releases job permits/leases, but `Drop` cannot await shutdown.
Use bounded quiesce for async cleanup; background tasks and `Arc`/callback cycles
must not retain an unloaded view/module. Move CPU/FFI work to the selected bounded
worker facility. A blocking job needs its own stop protocol; dropping its future
does not prove that its native thread or side effects stopped.

Use targeted `cargo check -p <package>` and `cargo test -p <package>` with selected
features/target in the loop. A workspace build does not replace testing the actual
consumer feature set or real UI/MCP. Release/LTO/package checks stay at their gate.

Proof: real standalone bin + integrated UI/MCP operation, chosen linkage/target,
disposal during outstanding work and first actual nondefault-style present.
DLL/WASM/IPC acceptance is due only if that execution profile is implemented.

## Python

- Use packages with domain code independent of Qt/Tk/web/CLI and an explicit
  composition root. Define host ports using `typing.Protocol`/abstract interfaces
  as appropriate; type hints do not replace runtime boundary validation.
  Register capabilities at startup, never start windows, threads, sockets,
  event loops or model loads as an import side effect.
- A standalone entrypoint (`python -m ...` or installed command) constructs a
  small compatible host. Integrated loading receives the application's host;
  it does not call `asyncio.run()` inside an active loop or create a second GUI
  application instance. GUI widgets stay on their toolkit thread; bridge its
  event loop with the chosen async integration explicitly.
- Await I/O; choose bounded threads/processes/native libraries for CPU work based
  on the actual interpreter/runtime and library GIL behavior. Do not assume
  `async` makes CPU work parallel or that every Python build has identical GIL
  behavior. Coroutine cancellation does not kill a running thread/native call.
- Process boundaries use data-only validated messages. `pickle`, Python object
  identity and arbitrary plugin imports are not an untrusted wire protocol.
  In Windows spawn-based workers, keep launch inside the guarded entrypoint and
  avoid recursive child creation. Define process ownership and bounded shutdown.
- Pin supported Python/package/native-extension versions for the chosen product;
  record environment/working-directory/resource lookup independently of cwd.
  Independently installed Python modules still need dependency compatibility;
  importlib entry points are discovery, not a security sandbox.
- Apply the selected Qt/Tk/other theme, palette, fonts, scaling and control variants
  before showing widgets. A server-rendered/web UI follows the JS pre-paint
  profile as well. Dispose signals, tasks and model/GPU leases explicitly.

Keep public imports in the package API; avoid `sys.path`/cwd manipulation and
circular imports disguised as runtime service lookup. Declare build/package and
optional GUI/ML dependencies in `pyproject.toml` or the existing equivalent.
Include real language files/assets in the distribution and locate them with
`importlib.resources` or the framework's packaged resource API. A source-tree run
does not prove an installed wheel contains assets. Verify installation in an
isolated environment at the packaging gate, not on every local function edit.

Cancel owned tasks, await bounded cleanup and propagate cancellation afterward;
do not swallow `asyncio.CancelledError` or leave orphan tasks using disposed ports.
Bridge Qt/Tk/asyncio once through the chosen integration. Subprocess pools declare
their data-only task protocol, environment and error propagation; pickle-based
internals are not a public or untrusted interchange protocol. Run selected tests
through the project's interpreter/environment, not an arbitrary PATH `pytest`.

Proof: import has no launch effects, real package entrypoint from another cwd,
integrated shared operation/MCP, invalid input and cancellation/shutdown; inspect
the earliest actual window for a saved style different from toolkit defaults.

## JavaScript And TypeScript

- Use ESM/package exports or the framework's existing modules. Split domain code
  from DOM/React/Vue/Svelte/Node adapters; `window`, `document` and Node APIs cannot
  leak into the shared API. A library import registers no global listener/loop.
  Share the accepted contract package; no separate per-module global event bus.
- TypeScript types disappear at runtime. Validate manifests/messages/context at
  IPC, worker, iframe, network, storage and plugin boundaries using the project's
  chosen schema tooling. Ordinary trusted internal calls can remain typed calls.
  JSON safe integers, finite numbers and explicit units still apply.
- In browser/worker transports use structured clone only for declared compatible
  data; transfer of an ArrayBuffer moves ownership. DOM nodes/functions/class
  instances are not portable values. Validate origin AND sender identity for
  postMessage; never use an unchecked wildcard target for privileged operations.
- Use a single host scheduling/state service. AbortSignal is a cooperative
  cancellation mechanism, not rollback. Guard stale promise completions with
  request/context revisions; detach listeners, workers, timers and subscriptions
  on unmount/shutdown. Bound work and do not starve the main thread.
- Apply the host's resolved CSS variables, color-scheme and component variants in
  early document/bootstrap or SSR output BEFORE paint. Supply the same snapshot
  to hydration and framework providers. A React `useEffect` or equivalent
  post-render hook is too late to select the initial theme. A layout effect alone
  cannot fix an already painted server document or lazy asset flash.
- CSP-safe bootstrapping uses the project's approved nonce/hash or packaged
  blocking resource as appropriate; do not weaken CSP or interpolate untrusted
  JSON into executable markup. Validate stored theme IDs; select registered
  styles instead of injecting arbitrary CSS. Shadow roots/portals/iframes need
  explicit context propagation and the same visibility barrier.
- Framework design providers/components translate semantic tokens; CSS globals
  alone do not guarantee matching library controls. Use host layout slots,
  accessible primitives and approved variants. Node/headless modules declare
  presentation `none`; do not add a browser to a native/CLI product for this rule.

Proof: first actual browser frame for saved/server/OS preferences, hydration with
no wrong-style frame, late module, keyboard/accessibility, theme revision and
unmount cleanup; integrated user/MCP operation uses the same application owner.

Keep runtime contracts independent of framework context objects. Declare package
exports and compatible peer dependencies when the host must supply one shared
React/Vue/three.js instance; a second bundled copy can break context, hooks or
resource identity even when TypeScript compiles. Preserve CSS/catalog/worker
assets in bundler output; inaccurate `sideEffects: false` can remove bootstrap
styles. Check exports and shipped assets at their packaging gate.

Mount/unmount and supported development remount/HMR must not duplicate listeners,
jobs or render loops. Clean up partial preparation too: a view may close before
its async factory resolves. SSR mutable state belongs to the request or session,
never a process-global user store. Reuse the project's type/build/test commands
and real browser or native webview; Node tests cannot prove mounting, CSP,
hydration or focus behavior.

## three.js And Other Render Libraries

three.js is a rendering adapter within the JS/TS profile. It is not another host,
domain store or application bus. Freeze the installed version and render backend;
WebGL/WebGPU APIs and color defaults are version-specific.

- The host explicitly lends a renderer/canvas/render scheduling service OR grants
  an isolated surface. Declare who owns scene/camera, selection, resize, controls,
  animation tick and disposal. Do not create competing requestAnimationFrame loops
  or a new renderer/context merely because another module needs a viewport.
  A justified isolated renderer still follows the same connection/context contract.
- Share JS object references only in a compatible local renderer realm/version;
  `Scene`, `Material`, `Object3D` and WebGL/WebGPU handles do not cross the wire.
  Across workers/processes send scene commands/data or authorized resource handles
  with lifetime rules. OffscreenCanvas transfer is an explicitly selected profile,
  including who renders, receives resize/context and signals initial readiness.
- Prepare the selected background/clear color, UI overlays, fonts, helpers and
  required GPU resources before first render/present. Do not render one frame
  with default colors and fix it in the next tick. Declare renderer output color
  space, tone mapping/exposure and conversions from host sRGB tokens to the
  working color space. Avoid double conversion and version-default assumptions.
- UI theme tokens govern chrome, overlays, selection/focus/gizmos and scene
  background only where the product defines that mapping. A theme change cannot
  silently recolor user textures, physical materials, scientific colormaps or
  exported media. Style presets can change only declared presentation properties.
- Resize from the host's logical surface dimensions; apply a bounded device pixel
  ratio, viewport/scissor and camera projection update. Respect host visibility,
  reduced-motion policy and render-on-demand where suitable. Hidden viewports
  should release/idle work according to the resource contract.
- Define lease/refcounts for shared geometry/material/texture assets. Unsubscribe
  input/resize observers; dispose owned controls, geometries, materials, textures
  and render targets. Removing an object from a scene does not free GPU resources.
  Do not dispose the host renderer or another module's shared texture.
- On context/device loss, invalidate GPU handles, rebuild from authoritative
  domain data/resources and reapply current presentation before reveal. Keep
  error/recovery visible and bounded; stale worker frames cannot overwrite a
  newer style or resurrect a disposed surface.

The surface contract fixes input ownership: pointer coordinates relative to the
actual viewport/scissor, camera projection, pointer capture/release and focus
handoff to controls. Keep hover/gesture drafts local; commit document/selection
changes through their owner with one undo transaction where promised. Canvas
input and host shortcuts must not both consume the same gesture unintentionally.
Loading/decoding/compiling resources has a generation and bounded budget; a late
asset cannot attach to a closed scene. On cancel/failure release newly acquired
owned resources, retain borrowed assets, and account for CPU image buffers as well
as GPU allocations. Warm only resources needed for the first required frame.

Proof: real renderer + integrated operation and MCP, earliest nondefault-style
frame, resize/DPR, runtime style switch without altering content materials,
resource release and context-loss recovery where the implemented backend permits.

## Other Languages And Mixed Stacks

Map the same IDs, version negotiation, schemas, service permissions and lifecycle
to native interfaces: e.g. JVM/.NET interfaces, Go interfaces, Swift protocols,
C handles or an existing embedded runtime. Select a transport by an actual trust,
failure or deployment boundary. Supporting one language does not commit the
project to every language or to network distribution.

Process portability requires explicit framing, limits, authentication and
backpressure. Local NDJSON (one bounded UTF-8 JSON message per line) is a possible
simple profile; stdout is then protocol-only and stderr is bounded diagnostics.
An MCP stdio server already owns its stdout: use a separate pipe/channel or the
official MCP transport adapter, never mix the two protocols. Existing JSON-RPC,
native channels or WASM host imports can adapt the universal semantics without
introducing another broker. Record the actual mapping and failure behavior.

UI interoperability needs an agreed surface profile: native same-toolkit view,
host-rendered view model, web component, explicit webview/iframe, or canvas surface.
No promise of arbitrary toolkit embedding or automatic native/web accessibility
is made. Implement the selected adapter now, preserve domain APIs, and prove the
real combined UI. A bounded adapter at a declared boundary is expected; changing
every module's domain logic or connection principles during assembly is not.


Windows Rust baseline: [RUST_PROFILE](../RUST_PROFILE.md).

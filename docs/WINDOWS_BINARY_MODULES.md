# Conditional Windows binary package profile

Status: target contract **only when selected by the product specification**.
The template does not implement or prove a DLL SDK, loader or WebView2 host.
Static/native modules remain valid when independent binary delivery is not a
product requirement.

For a Windows product requiring prebuilt reusable packages, one versioned SDK
connects independently built functional DLLs and optional compiled UI packages
to an already-built host. Composing compatible packages checks dependencies and
packages artifacts without rebuilding the host or unrelated modules. Changing a
module's source still requires building that module.

```text
modules/example/
  module.json
  example.dll
  ui/                 # only for a declared UI contribution
    index.js
    style.css
    assets/
```

This layout is illustrative, not an additional existing manifest schema.
UI-only packages may omit the DLL; headless packages omit UI. Keep one source
owner and separate release artifacts with licensing and build provenance.

- Rust exports a `cdylib` through one versioned C-compatible ABI, not Rust
  `dylib`, containers, references or trait objects. The common entrypoint returns
  a versioned function table with checked structure sizes.
- The SDK defines opaque handles, allocator/release ownership, encoding,
  buffers, errors, thread affinity, cancellation/events and lifecycle. Panics
  and exceptions cannot cross the ABI. JSON metadata does not prove ABI safety.
- Preflight validates IDs/versions, architecture, host ABI interval, dependency
  services, runtime requirements, capabilities and UI entries before loading.
  Incompatibility, duplicates and missing dependencies produce explicit failure.
- Resolve DLLs and dependencies from controlled explicit paths with checked
  containment/integrity; never search arbitrary current directories or PATH.
  A manifest is not a sandbox: loaded native code has process privileges.
- A selected WebView2 profile loads compiled JS/CSS/assets into host-owned
  presentation and scoped capabilities. Domain contracts do not export Win32 or
  WebView2 types. Share theme, locale, focus, layout and state ownership.
- Packages are OS/architecture specific. Startup loading is sufficient unless
  the product separately proves hot unload/replacement with quiesced callbacks,
  threads and resources. Isolate unstable/untrusted code using a process profile.

Prove one SDK/host and vertical example before distributing the pattern. Keep
the host EXE hash unchanged, add independently built functional and UI packages,
then inspect a real result and working panel without rebuilding the host. Check
incompatible ABI, missing dependency, cleanup and restart. Package exact
versions/hashes and required runtime resources. Valid manifests and successful
compilation alone do not prove binary composition or deployment readiness.

# Conditional Rust profile

Apply when the product selects Rust; this template does not require a Rust
runtime. New Rust components use edition 2024 with the reviewed exact compiler
recorded in [VERSIONS](VERSIONS.md), unless a protected project contract requires
otherwise. Verify target metadata and pin dependencies with the product lockfile.
Do not call an unverified future compiler current.

Record `rustc --version --verbose`, target triple and relevant build features
with acceptance evidence. Do not install or change global toolchains implicitly.
A project-local toolchain pin is introduced only for an actual Rust product.

Use crates/modules and visibility to enforce inward dependencies and public
ports. Declare thread/executor requirements and resource ownership. For DLL
delivery, Rust's internal ABI is not the public contract; apply the selected
[Windows binary package](WINDOWS_BINARY_MODULES.md) or FFI profile.

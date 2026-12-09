# Localization And Language Files

## Required Contract

Every product with user-visible text MUST have real source language files and a
working localization path from its first implemented surface. This includes GUI,
web, user-facing CLI/service errors, dialogs, menus, tooltips, empty/loading states,
validation and accessible names. A single-language product still uses a base
catalog. Pure domain data and developer-only diagnostics need no translation.
This clean template contains no application strings and creates no empty demo
catalogs; the first product task creates the required actual files.

Desktop and web products make English and Russian complete for implemented UI
from the first runnable slice, including the host shell and module surfaces.
The [entrypoint manifest](../ENTRYPOINTS.md#ui-localization) registers host-level
catalog sources and the product stack's check of the full required UI bundle.
User-managed UI preferences include an accessible language selector. An
operator-managed surface documents how its policy selects the UI locale.

Use the existing stack's mature localization facility. No second framework,
custom ICU/plural parser, translation service or online dependency is required.
[UI profile metadata](ui-module-v1.schema.json) registers catalog files;
[UI_MODULES](../UI_MODULES.md) and [MODULARITY](../MODULARITY.md) own host integration.

Freeze in the product specification: base locale, required supported locales, complete
versus explicitly partial languages, source format/runtime library, catalog owner,
fallback rules, formatting region/time zone and first-visible-frame evidence.
Declare additional languages when required or approved. Verify translation
quality with the real UI. Optional additional translations can be scheduled for
later when permitted. Required languages and their real lookup path are part of
the first runnable UI.

## Source Files And Module Namespaces

Prefer each reusable module owning `locales/<locale>.json` or its stack's existing
FTL/PO/TSV/native equivalent beside its package. The host owns its shell/common
catalogs. Register resources relative to the package, not cwd/personal paths.
A pinned shared catalog repository is valid if builds can obtain the declared
revision and distributables contain its required compiled resources. Required
locales cannot silently disappear into an English-only build when a path is unset.

Use stable namespaced message keys, e.g. `org.example.viewer.open` and
`org.example.viewer.error.unsupported`. Do not use translated display text as
module/command/setting IDs. New code does not key lookups by the current English
sentence. A legacy sentence-key catalog can stay behind a documented migration
adapter until its next meaningful change; don't rename every key in one rewrite.

Different agents write their module's catalogs, not one contended global file.
Shared host/library labels may use explicitly declared `shared_namespaces` instead
of duplicating common strings. The host resolves those registered catalogs before
readiness; a module cannot overwrite their keys in its own catalog. Package checks
cover owned keys, while actual host registration proves shared-key availability.
The host registry merges namespaces, rejects collisions and selects catalog
resources by registered IDs. Declared complete locales have the base key set
for implemented strings. Partial catalogs may omit keys only with explicit
fallback/status; extra/obsolete keys are reviewed on relevant catalog changes,
not a new cleanup task after every UI edit.

JSON catalogs are data-only objects of key -> message string. For example:

```json
{
  "org.example.viewer.title": "Viewer",
  "org.example.viewer.open": "Open",
  "org.example.viewer.opened": "Opened {filename}"
}
```

The corresponding locale file keeps those keys and argument names. The example
is not an installed catalog or a choice of the new product's base language.
`catalog` in the extension schema validates JSON shape; native parsers validate
Fluent/gettext/other sources and the selected message syntax.

## Host Service And Startup

`host.i18n` owns locale selection and registered compiled catalogs. A local typed
port exposes `translate(key, args)` and locale-aware formatting; wire messages
carry stable keys/typed arguments and safe error codes, never functions. Modules
use a scoped view of the same service in standalone and integrated modes.
Compile/cache catalogs and local formatting state; no bus request per character,
widget or render tick. Register only approved formats supported by this host.

Resolve explicit user preference, project/organization policy if applicable,
OS preferences and base fallback in a documented precedence. Canonicalize against
the declared supported locale list; the host owns that policy. Regional language
variants are not interchangeable merely because they share a prefix. Never
silently map one locale to an inappropriate sibling variant.

Prepare the chosen catalogs, fallback chain and glyph-capable fonts BEFORE
show/paint/render. The resolved locale/direction are in presentation context;
`modular.i18n` context contains the catalog revision and fallback chain. A view
acknowledges the same combined revision as its translator/font resources.
SSR output, client hydration, lazy views and detached windows agree. No
post-render “load translations, then change all labels” startup correction.
Load only the current/fallback resources and required initial view eagerly;
other locales and heavy optional panels stay lazy. The correctly styled shell
can be visible while an optional module prepares behind its own readiness gate.

Missing optional translation uses the approved fallback selected before display.
A missing required complete catalog, broken syntax or font failure yields a
bounded explicit fallback/loading/error policy, not an infinite hidden window
or an undeclared language switch. Later user/OS preference changes intentionally
prepare and commit a new context revision. Translation hot updates, if supported,
invalidate cached lookups via catalog revision even if locale is unchanged.

Persist stable locale preference, not resolved text. Theme/locale changes keep
documents, layout, pending inputs and jobs intact; reset only transient text/layout
caches that actually depend on that context. UI locale, document proofing language,
numbering conventions and content/media data are distinct choices.

## Messages, Parameters And Formatting

- Use the chosen established formatter for named parameters, plural/select rules,
  dates, numbers, currency, units and relative time. Avoid sentence concatenation
  and language-specific singular/plural `if` chains in feature code.
- Keep parameters named/typed consistently across catalogs. Compile/validate
  their syntax and argument contracts with the selected library; a regex is not
  an ICU/Fluent parser. Preserve placeholders when translating.
- Format domain values at the presentation boundary. Wire/storage retain stable
  codes, units, numeric values and UTC/time-zone semantics; localized decimal
  separators or translated enum labels do not enter business protocols.
- Render translations/arguments as text or safe framework nodes by default.
  Untrusted catalog text cannot inject HTML, CSS, scripts, paths or commands.
  Rich text uses an explicitly allowlisted structured format and safe renderer;
  never solve translation by `innerHTML`/template execution/eval.
- Keep diagnostic codes stable. A domain error can expose a safe code plus
  registered message key/arguments; the host localizes display without losing
  agent/MCP correlation or leaking paths/secrets in parameters.
- Support expansion, wrapping, font fallback, IME and RTL when the declared
  languages need them. Use direction-aware layout and isolate LTR paths/numbers
  inside RTL text. Icons with directional meaning follow declared mirroring;
  logos/media/content are not mirrored blindly.

## Languages And Packages

Rust may embed validated resources with `include_str!`/build resources or package
them beside the executable, using an existing Fluent/gettext/ICU-capable adapter.
Keep catalog paths independent of launch cwd; native fonts/layout must cover
declared scripts. Python can use package resources/gettext or an existing GUI
translator; activate catalogs before showing widgets and respect its UI thread.
JavaScript/TypeScript use the framework's established i18n adapter/Intl as
appropriate, with CSP-safe bootstrap and the same server/client catalog revision.
three.js text/overlays use the same service and font lease before first render;
UI language does not alter scene IDs, model data, textures or exported content.

## Checks Without Translation Bureaucracy

On first integration or changed catalog/locale plumbing, check real resource
existence/packaging, duplicate keys/namespaces, base coverage, declared complete
locale keys, and message syntax/parameter compatibility using the actual parser.
Exercise one real view/message/operation with its selected locale and fallback.
For relevant layout/script changes inspect an expanded/RTL/CJK case; pseudo
localization is useful when it answers an overflow question, not a standing gate.

A changed label normally needs the changed catalog entry and affected UI proof;
it does not need all locales, all themes, every window or a full application
relaunch if the unchanged loading path is already proved. Incomplete optional
translations remain explicit fallback work, not blockers to unrelated coding.
At a release that promises a complete locale, its declared coverage, formatting,
packaging and required real UI gates are due. Do not silently downgrade that
promise to speed up release. Regex source scans and key counts supplement actual
UI/consumer proof; they do not prove every string or translation correct.

# Source language catalogs

Desktop and web products ship complete English and Russian source catalogs for
the implemented UI from the first runnable slice. Declare them and their
native catalog check in the [build manifest](ENTRYPOINTS.md#ui-localization).
The module owns namespaced keys. The host selects the locale and fallback and
prepares the language context before first visibility. User-visible strings use
the catalog lookup path, while schema IDs, API names and machine identifiers
stay stable across languages.

Interactive products with user-managed preferences offer an accessible language
setting. Apply the selected locale to existing and newly opened surfaces using
the same host context, and restore the preference before the next startup
frame. Treat operator-managed or fixed-purpose surfaces according to the
product's declared locale policy. Headless products do not add UI controls and
still use a source catalog where they show messages to users.

The [detailed localization profile](contracts/LOCALIZATION_PROFILE.md) preserves
catalog ownership/packaging, locale precedence, shared namespaces, combined
context revisions, formatting, safe rich text and declared language acceptance.
Use its applicable rules when implementing or changing the localization boundary.

The connection packet declares format and package-relative resource paths,
catalog revision, base locale, complete/partial locales, parameters/plurals,
number/date/units and fonts. The base is complete; complete locales have matching
keys. Partial locales explicitly fall back to base. Missing keys/parameters
produce a predictable error or safe declared fallback, not silent raw keys.

Load catalogs/fonts for primary, lazy and secondary surfaces before their first
visible frame. Epoch/revision prevents stale locale results. The retained schema
accepts `json`, `icu-json`, `fluent`, `gettext` and `native` metadata; JSON validity
does not prove actual ICU/Fluent/native parser syntax or font availability.

Use the real parser and packaged resources. Check changed keys, placeholders,
plurals, escaping and affected views. Prove declared Unicode/CJK/RTL/fallback
behavior when applicable. Reuse unchanged bootstrap evidence for local changes;
the full locale/window matrix is due only when that boundary changes or release
requires it. Metadata checks never replace actual UI proof.

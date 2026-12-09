# Host-owned UI composition

The host owns shell, slots, theme, layout, focus, shortcuts, locale,
accessibility routing and shared resource lifetime. A module exposes public
contributions: stable namespaced view/action IDs, slot, label keys, sizing and
instance/close policy. It does not mutate another module's widgets or store.
Select a real [surface/native adapter](MODULE_LANGUAGE_PROFILES.md); JSON cannot
make incompatible toolkits share a renderer.

The [detailed UI profile](contracts/UI_PROFILE_V1.md) defines contribution and
factory ports, negotiated slots, view leases, action input binding, owned undo,
shortcut arbitration, workspace transactions and recoverable failures. Apply
those responsibilities to the selected surface; metadata alone cannot prove them.

The retained UI contract is `urn:modular-app:ui-contract:1`, using declared
`modular.ui` and `modular.i18n` extensions. Visible modules require `host.ui` and
`host.i18n` major 1. A localization contribution requires `host.i18n` even when
there is no view. A headless module declares `presentation: none` without fake UI.

Load initial settings, style, assets, fonts, catalogs and complete snapshot
**before** mount/show/hydration/render, including lazy/secondary windows. A
bootstrap failure follows an explicit error policy; do not flash a default-style
window and repair it later. An initial-data gate is not fake readiness.

For event-driven views, capture snapshot and subscription atomically, install
the correct epoch/revision before delivery and resnapshot after gaps/overflow.
Reject stale async results and dispose subscriptions with the view/session.
Pure synchronous profiles need no synthetic event network or extra store.

Actions bind current document/selection and caller identity to the public
command, permission checks, pending/error/result and actual cancel support.
Host focus/routing remains stable. Close releases only its jobs/resources;
other sessions/documents remain intact.

Persist host workspace/preferences separately from domain documents. Restore
stable view IDs with validated bounds and an explicit unavailable-module policy;
preserve recoverable placements rather than destructively discarding them.
Version actual persisted formats, not transient handles. One owner coordinates
compatibility/migration and appropriate backup/rollback proof.

Follow [localization](LOCALIZATION.md), [source references](UI_DESIGN_REFERENCES.md)
and [application UI rules](APP_UI_RULES.md). Prove real actions through the shared
application owner and MCP, then capture **and view** the affected UI. Domain or
metadata checks alone do not prove appearance, first visibility or interaction.

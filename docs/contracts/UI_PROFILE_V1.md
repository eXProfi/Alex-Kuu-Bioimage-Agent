# Modular UI Composition

Use with [MODULARITY](../MODULARITY.md), [LOCALIZATION](../LOCALIZATION.md),
[UI references](../UI_DESIGN_REFERENCES.md) and the chosen
[language/surface profile](../MODULE_LANGUAGE_PROFILES.md). Record concrete choices
in the product specification and the existing module packet. This is a connection
contract, not a requirement to create a UI framework or declarative widget tree.
Implement one real toolkit/surface first; keep metadata cheap and load heavy views
only when needed. Headless modules do not create empty UI adapters.
The first native view factory may be an ordinary function plus a typed context;
the logical lease/lifecycle does not require a class hierarchy, generated UI
language or asynchronous method at every step. Reuse guarantees of the toolkit.

## 1. Ownership That Survives Embedding

| Owner | Owns | Receives from others |
|---|---|---|
| Application host | Root windows, shell/navigation, slots, docking/workspaces, focus, shortcut arbitration, common menus/dialogs, design/locale, accessibility conventions. | Feature contribution descriptors and declared surface requirements. |
| Domain module | Real operations, document/model state, validation, job/resource lifetime, parameter definitions and domain undo transactions. | Scoped host ports; authorized input. |
| Module UI adapter | View creation, internal content layout, view-model binding, local transient selection/scroll where specified, accessible controls. | Host surface/context and domain operation/query ports. |
| Host UI adapter | Toolkit/provider/style translation, view attachment, coordinate/DPI mapping and lifecycle coordination. | One frozen surface profile and ready view lease. |

Host ownership is per responsibility, not one giant application object. A feature
cannot silently open another root window, install global CSS/shortcuts, mutate
the shell tree or create a second domain store. Its internal layout remains
cohesive and can use normal native components. The host does not own every
feature's business logic or micromanage its individual widget coordinates.

Choose the host before extracting UI from a legacy project. A single agreed
adapter may translate an existing store/bus into these ports; don't make every
feature depend on that store's implementation. Native in-process context objects
may contain typed callbacks/handles; the portable wire never contains React nodes,
widget pointers, closures or renderer objects.

## 2. Surface And Contribution Contract

Use the extension profile in [ui-module-v1.schema.json](ui-module-v1.schema.json).
It extends base v1 through the existing `extensions` field; it does not alter
the immutable base envelope. UI modules declare required `host.ui` and `host.i18n`
services (major 1), plus `modular.ui` and `modular.i18n` manifest extensions.
An old host without those services rejects the requirement before loading a view.
Unknown optional extensions may be ignored only if no required capability depends
on them. Unknown required behavior is never silently accepted.

`modular.ui` contains an agreed `surface_profile` ID, views and optional actions.
The host publishes supported profile IDs and slot IDs during UI-service discovery.
The module requires an exact compatible surface profile, not just “GUI supported”.
The actual typed factory signature/toolkit version is frozen in the module packet.
Useful modes are same-toolkit native view, host-rendered view-model, web component,
canvas, or explicitly isolated webview/window. No automatic embedding of arbitrary
native/web toolkits is promised. An isolated view still needs real focus, input,
accessibility, scaling and lifecycle support; a screenshot is not an adapter.

| Descriptor | Stable meaning |
|---|---|
| View `id` | Namespaced view type, distinct from its live instance ID and document ID. |
| `slot` | Requested host insertion location; host maps it to the current workspace. |
| `title_key` | Localization key, never a translated persisted panel identifier. |
| `kind` | Panel/document/tool/overlay/window contribution; does not grant a new root window. |
| `instance_policy` | Singleton, per-document or multiple; host supplies unique instance identity. |
| `close_policy` | Dispose the view, or suspend it with bounded retained resources. |
| Sizes/priority | Logical-unit constraints and initial preference; user layout has precedence. |
| Action | Stable ID, command ID, label/tooltip keys, icon ID and requested host placements. |

Required slots/profiles missing at negotiation produce a specific unavailable or
incompatible contribution. An approved fallback slot/generic view is an explicit
packet decision; do not invent one at merge time. Duplicate contribution IDs,
foreign namespaces, nonexistent commands, invalid constraints and shortcut
conflicts are handled before activation. The host chooses deterministic ordering
for equal priorities. Restoring a user workspace overrides descriptor defaults.

Do not serialize a renderer/component constructor into descriptors. A local
registry binds the accepted view ID to one implementation factory, using the
stack's native registration/package mechanism. The same domain/parameter metadata
can drive a generic accessible editor when the product has agreed to that fallback;
it does not justify an empty/fake custom view or another source of parameter limits.

## 3. View Factory, Context And Lifetime

The selected surface profile implements the logical port
`create_view(view_id, instance_id, host_view_context) -> ViewLease`.
Names/types/async scheduling for that profile are frozen once, not independently
invented by every agent. `host_view_context` provides scoped commands/queries,
observation tickets, the resolved presentation/locale bundle, resource leases,
host layout/focus services and a bounded diagnostic channel.

The lease prepares required resources without visibility, binds initial model
and context revisions, attaches to its granted host surface, and becomes visible
only after readiness for the currently committed context. It can suspend/resume
where declared and disposes idempotently. Module-level readiness prepares only
the initial required views; it does not eagerly instantiate every lazy panel.
The same factory works in the standalone shell and the integrated shell.

Distinguish these lifetimes:

- Closing a panel releases its controls/listeners/render targets according to
  close_policy; it does not implicitly kill a shared engine/document/job.
- Hiding a panel suspends expensive rendering/observation where safe, while
  preserving declared view state. It does not silently dispose borrowed resources.
- Closing a document asks the domain owner about unsaved work and releases its
  per-document view instances only after the owner's decision.
- Unloading the module quiesces its owned work and releases all its leases;
  an in-process native library cannot be unloaded with callbacks still live.

Use generation/request IDs on async view work. A delayed model, translation,
texture or font result must not update a reused view instance or older context.
Per-frame controls read local typed snapshots/handles; don't make a JSON bus
round trip for every widget draw, pointer movement or audio/render sample.

## 4. Actions, Forms, Undo And Focus

Buttons, menus, command palette, shortcuts, automation and MCP invoke the same
registered operation owner. Action metadata describes presentation; it does not
reimplement business validation or authorize an operation. Enabled/visible state
comes from current context/capabilities; owner validation remains decisive.
Do not invoke another feature's private widget callback as a public API.

Freeze each action's command input binding: focused document/view, selection,
parameters, pending/disabled state and error target. A command ID alone cannot
specify its payload. Use the existing typed action factory/binding; do not add an
executable expression language to contribution JSON. Local action commands must
be declared as commands in the module manifest; external commands must resolve
in the host's registered operation table with the appropriate service/grant.
The development checker catches local missing/query bindings; composition checks
also resolve registered external commands. Runtime payload validation stays due.

For editors with many controls, share typed parameter metadata: stable parameter
ID, type/unit, range/default, formatting/parsing, validation and sensitivity.
Bind reusable controls to that metadata and the command port. A drag/gesture can
coalesce into one owned undo transaction; a module cannot bypass history or
persist a new value directly merely to keep the UI responsive. Local draft input
is allowed until commit, with clear pending/error recovery and stale-result guards.
Programmatic model/theme/locale synchronization is not another user intent and
must not emit the same command again. Use the toolkit's signal/reconciliation
mechanism to avoid feedback loops. Unchanged effective settings do not publish
another presentation revision merely because a view reapplied its context.

The host arbitrates shortcuts by modal/focused-view/global scope, supports user
remapping and platform conventions, and restores focus after dialogs/close.
Contributions request shortcuts; they never seize a global key handler. Avoid
double-dispatch of one input. Define keyboard navigation, accessible names/roles,
focus indication and screen-reader behavior for custom controls/canvas overlays.
Native/webview focus and IME boundaries require actual platform proof when used.

## 5. Layout, Workspace And Compatibility

Define a recoverable failed/loading state per lazy contribution. An expected view
factory/resource failure releases partial leases and leaves the shell, other views
and domain documents usable. Retry uses a new generation; it cannot duplicate a
command or listener. Toolkit error boundaries handle supported failures only;
they do not promise recovery from a native crash or substitute process isolation.

Keep a typed, serializable layout model separate from rendering. Stable view type
and instance IDs identify panels regardless of translated title, theme or order.
The host alone applies layout commands, validates a candidate transaction and
commits it as one state revision. Failure leaves the previous valid layout intact.
Module code does not patch arbitrary dock-tree nodes behind the host's back.

Use native responsive constraints: fixed tool strips where justified, ratio/flex
content panes, minimum sizes, scroll/overflow rules, splitters and bounded DPR.
Preserve the supplied composition and content hierarchy. A token-only reskin
cannot replace the reference's layout or make arbitrary toolkit controls match.

Persist workspace schema versions, module/view IDs, floating placement and
declared view state separately from domain documents and transient GPU handles.
Read supported older layouts through one migration boundary. Validate restored
data and clamp off-screen geometry to available monitors. Preserve recoverable
unknown-plugin placements as data or park them with an explicit status; do not
discard the user's layout merely because a module is temporarily unavailable.
Use a known preset on corruption with actionable recovery; keep the original
when repair/migration writes would otherwise destroy recoverable data.

## 6. Unified Design And Locale Before Visibility

The host's semantic tokens cover shell AND custom drawn widgets: surfaces,
selection/focus, text/icons, typography, spacing, shapes and control variants.
Adapters map them to native Visuals/providers/CSS/uniforms. Feature-level style
presets need declared host-approved variants; no hidden fallback palette in each
panel. Content/material/scientific colors remain under their domain contract.

Theme and localization readiness form one initial context barrier. Supply the
resolved locale, translation bundle revision, writing direction and required
fonts together with presentation. A newly visible view/window/portal/canvas
cannot first show library defaults, English labels or missing glyphs and repair
them in a later effect. Required asset failure uses the host's approved correctly
styled/loading/fallback surface within a bounded startup budget.

For runtime theme/locale changes, stage required resources and commit a complete
context revision. Preserve domain state and user layout; rebuilding a view for
a framework constraint must not reset the document, running job or undo history.
Cross-process/compositor limits remain explicit, as in MODULARITY section 7.

## 7. Design Handoff And Proportionate Proof

The lead owns composition, visual hierarchy, density, palette/shape roles, icons,
interaction and accessible behavior. Before worker UI implementation, give it the
inspected reference/region, exact component hierarchy/constraints, token and string
keys, state/interaction table, existing reusable controls and owned files.
Missing consequential design decisions return to the lead. The worker translates that
design into code and fixes bounded implementation defects; it does not choose a
different layout/style, invent controls/copy or judge visual acceptance.

Combine proof at the changed boundary: one real representative view/operation
with user/MCP state inspection, due focus/resize/error/lifetime checks, and
captured AND viewed affected UI. First-frame evidence is due for bootstrap,
context propagation or new visible-surface changes; an unchanged boot path does
not require a fresh startup filmstrip after each label/spacing edit. Reuse valid
unaffected proof. Check declared representative locales/styles, not the Cartesian
product of every panel, locale, theme and viewport on every coding iteration.


## Panel layout and continuous updates

Follow [APP_UI_RULES](../APP_UI_RULES.md): the UI host owns bounded/resizable layout,
each independent content region owns its scroll, and headers/actions remain
reachable. Include accessible splitters on applicable horizontal/vertical sizing
boundaries. Feature updates patch stable elements without blanking whole panels;
changing layout never creates a second domain state owner.

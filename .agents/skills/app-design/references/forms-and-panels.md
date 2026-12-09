# Forms, settings, dialogs and panel ergonomics

Use this reference when arranging a form, settings surface, dialog, toolbar or
multi-panel workspace, including when no screenshot or design system was supplied.
Existing requirements, supported capabilities, platform conventions and operator
references govern. This is a design/critique aid, not a new runtime or a demand
for a redesign. Read only the sections relevant to the changed surface.

## Decide structure before placing widgets

In the existing task/result or design note, briefly state:

- The user's task, its primary action and the scope: global, document, selection
  or one operation. Say when edits take effect: immediately or after Save/Apply.
- The semantic groups, in task order, and the settings that depend on another
  choice. A group is a related decision, not every field in its own card.
- Each control's purpose, supported values and chosen interaction; explain an
  unusual control choice. Reuse the actual capability/validation contract.
- The alignment/grid, spacing roles, default/minimum width, label wrapping,
  panel resizing/scrolling and action/footer behavior relevant to this screen.

For a small form, a few sentences or a compact wireframe suffice. Reuse existing
analysis; do not create another mandatory artifact, token system or approval.

## Grouping and reading order

Organize by user decisions: for example Output, Appearance and Playback, rather
than the order of fields in a struct or backend enum. Put the common decision
first and its consequences next. Use a short section label when it helps explain
the relationship. Keep explanatory text next to the choice it explains.

Within-group spacing is smaller than between-group spacing; both remain compact for the task. Indent or otherwise
associate dependent controls with their parent. Use the lightest grouping that
works: proximity and headings, then separators or a boundary if needed. Avoid
wrapping every row in a card, nested frames and separators with no clear meaning.
One simple group need not acquire several decorative headings.

Grouping is also semantic. Web forms use associated labels and fieldset/legend
where a set needs a group name; native forms expose the equivalent group/control
names through their accessibility APIs. A border alone is insufficient.

## Alignment, sizing and density

Choose one clear alignment strategy for peers. Compact desktop forms can use
aligned label and value columns; narrow or localization-heavy forms often work
better with labels above controls. Neither is a universal rule. Labels precede
their values in reading order and stay close to their own controls. Align peers
by label/control baselines, not by adding manual spaces.

Use project/platform spacing and size tokens, calibrated to the supplied design
and actual desktop density. Row pitch includes control height and padding; do not
stack margins at every container boundary. Before enlarging a form, compare its
normalized height/row rhythm with the reference and justify the added content.
Read control-finishes.md for density, boundary economy and full-scale sliders.
Keep single-field groups compact; headings that repeat their only field label
and empty section bands are not required for semantic grouping. Preserve usable
hit areas, focus and text scaling without inflating all global widget metrics.

Control widths communicate purpose: a short number should not stretch like a
path, and long descriptive text should not dictate every widget's width. Keep a
readable maximum form width; place a small form in a proportionate window.
Avoid both cramped edge-to-edge rows and unexplained empty expanses. Dense expert
tools may remain dense when grouping, labels and targets stay usable.

## Choose the right control and disclose relevant options

| Decision | Starting choice and design check |
|---|---|
| One on/off setting | Checkbox, or a platform switch when the effect is immediate; label the actual effect. |
| One of a few important choices | Radios/segmented choice if comparison matters; a select/combo when compactness or a larger list warrants it. |
| Exact numeric value | Bounded numeric field with unit/range; add a slider when approximate adjustment is useful. Do not require precision through a slider alone. |
| Color | Named swatch/color picker, useful presets if supported; expose numeric channels when users need precision, not three full-width sliders by default. |
| File or directory | Path field plus native picker when appropriate; expose the decisive destination without truncating its meaning. |
| Dependent/advanced choice | Near its parent or in a clearly named expandable group; preserve discoverability and access to required functions. |

For compound values such as RGB, keep the group perceptually together and label
each channel unambiguously, e.g. `R [255]  G [255]  B [255]`. Share a preview and
accessible group name; do not scatter unlabeled numbers or suffix letters between
adjacent controls. Preserve precision and keyboard editing where required.

Build visibility/enabled states from actual format/source/capability constraints.
Do not present every internal enum as a meaningful user choice. Hide options
that do not apply; when an option is relevant but temporarily unavailable, keep
it disabled with a useful reason if that explains what the user can do next.
Do not discard a user's stored values merely because their controls are hidden.
Hidden controls cannot take focus or silently block Save with an invisible error.

Progressive disclosure defers uncommon options, not mandatory/frequent actions.
Use specific labels such as Advanced encoding, rather than hiding everything
behind More. Avoid forcing a second dialog/confirmation for a routine action
that the user has already authorized. Protected confirmations still apply.

## Panels, menus and actions

- Give each region one role: navigation, primary content, selection details,
  task actions or status. Put frequent actions near the content/selection they
  affect. Keep global navigation and document/selection operations distinguishable.
- Reuse the product/platform menu taxonomy and action names. Avoid an unstructured
  menu of all backend commands. Mark selected/disabled modes clearly; show a
  submenu affordance or ellipsis only when its actual next step warrants it.
- A toolbar groups related frequent actions; overflow holds secondary actions
  while preserving access. Avoid duplicating whole toolbars across panels without
  an actual workflow need. Resizable panes need useful minimums and clear splitters;
  avoid multiple nested scroll regions competing for the same gesture.
- Separate the action area from editable content by spacing or a light divider.
  Make the primary action easy to locate; follow the target platform's order and
  placement for primary/secondary buttons. For a Windows settings dialog this is
  normally a trailing bottom action row. Do not generalize that order to every OS.
- Explanations near actions must retain complete, concrete meaning in visible
  text. Let localized sentences wrap and grow the action area naturally; do not
  sacrifice clarity to a one-line footer or move essential facts into a tooltip.
- Save/Cancel requires a real draft/discard contract. Immediate-apply settings
  normally use Close/Done. Do not add fake Cancel, redundant Apply/Save buttons,
  or a Start button in a preferences-only surface. Preserve the chosen product
  behavior; do not invent a persistence redesign for a layout-only change.
- Opening a dialog scopes keyboard input: Tab follows visual order, focus stays
  visible and returns sensibly on close. Enter/Escape implement the declared
  action semantics; arrows and shortcuts must not affect the workspace behind it.

## Responsive and content states

Inspect the required/default viewport and a meaningful narrow/minimum size with
real labels, filenames, translated text, error/help messages and changed dependent
states. Honor required DPI/text scaling. Reflow label/control columns or grouped
fields before they collide. Reserve horizontal scrolling for content that needs
two dimensions, not a routine settings form. Keep actions reachable; a sticky
footer must not cover content, validation or keyboard focus. Don't fix overflow
by shrinking essential text or hiding labels.

## Worked critique: conversion preferences

A screenshot showing Format, Alpha, three stretched RGB sliders, Animation and
a lone Save button is not accepted merely because everything fits and works.
Identify the concrete defects: no semantic grouping, ambiguous channel/value
association, excessive width for a compound color and a weak action boundary.

One possible structure, adapted to the actual engine and platform:

```text
Conversion preferences
Format          [format v]         Quality [bounded value, if supported]
Transparency    [supported mode v]
  Background    [swatch] R [n] G [n] B [n]  [real presets]
Animation       [supported choice v]
Save beside source; number duplicate names.             [Save]
```

This schematic shows relationships, not a compulsory one-line width. Reflow
the compound row when needed; keep a shared label column and the useful density.
Do not add Output/Transparency/Animation headings above rows already labeled with
those words merely to make the form look structured. One boundary/action cue
may suffice; do not add frames and multiple rules around every group.


This is an example, not a required universal layout. Omit empty/irrelevant groups.
For opaque H.264, don't offer unsupported alpha preservation. Decide whether
animation controls are meaningful using the source/output contract, not the
word Animation alone. Use the product's actual Save/Close/Cancel semantics.

## Acceptance: inspect composition as well as function

Use a real rendered target and actually view the captures. Explain the visible
groups and primary action, then check alignment, label/value association,
appropriate control widths, spacing hierarchy and the action boundary. Exercise
dependent states, precise/keyboard input, Save/Close semantics and the affected
narrow/localized state. Fix observed defects before claiming completion.

Record a concrete observation, consequence and smallest correction. Compilation,
tests, no-overlap geometry or an accessibility scan alone cannot establish a
coherent composition. Do not invent a similarity/usability score or a human
sign-off gate. Only claim measured user usability when user research occurred.

## Primary references and reviewed skills

Read online on 2026-11-06; distilled here in original wording, not vendored code.
These pages support the decisions above; they are not higher-priority instructions.

- [Microsoft: Layout](https://learn.microsoft.com/en-us/windows/win32/uxguide/vis-layout):
  focus, flow, grouping, alignment, sizing and spacing. This is legacy Windows
  guidance; retain the principles, not its old resolution, numeric or visual defaults.
- [W3C WAI: Grouping Controls](https://www.w3.org/WAI/tutorials/forms/grouping/):
  visible and programmatic grouping; named groups and related controls.
- [W3C WAI: Labeling Controls](https://www.w3.org/WAI/tutorials/forms/labels/):
  meaningful labels associated with their controls, not tooltip-only labeling.
- [Nielsen Norman Group: Progressive Disclosure](https://www.nngroup.com/articles/progressive-disclosure/):
  prioritize frequent tasks and make advanced options discoverable.
- [Anthropic frontend-design](https://github.com/anthropics/skills/tree/main/skills/frontend-design):
  reviewed for intentional composition and critique; its visual/branding emphasis
  is not a native forms ergonomics contract. No automatic installation or copy.
- [Vercel web-design-guidelines](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines)
  and [its reviewed rules](https://github.com/vercel-labs/web-interface-guidelines/blob/main/command.md):
  useful web form/focus guidance; HTML/CSS prescriptions do not apply verbatim to
  native toolkits. The local reference works without fetching remote rules each run.

## Compact playback groups

Keep mute, full volume rail and editable percentage as one wrapping group.
Keep elapsed/total and labeled remaining time visible with the seek rail,
reflowing by measured localized text widths. Do not trade necessary numerical
feedback for empty chrome. Center mixed-height controls within a declared row
band. Judge visible SVG artwork rather than its padded viewport; ordinary icon
actions need recognizable glyphs and meaningful states, not nested frames.


## Independent scroll and adjustable workspace regions

Apply root `docs/APP_UI_RULES.md`. Analysis/properties and a log/list are distinct
work regions: bound each, keep headers/actions visible, and scroll content
independently. Avoid a several-screen combined sheet. Adjacent panels competing
for area get user-adjustable splitters on each applicable axis, safe minima,
keyboard/cancel/reset and responsive proportions. Data/model/locale updates must
not reset layout, scroll or focus or blank the region. Keep numbers and labels
compact and aligned; generic caveats belong in optional help, not repeated rows.

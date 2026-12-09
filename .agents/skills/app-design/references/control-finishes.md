# Control finish, compactness and unambiguous visual state

Use for visible controls, forms/settings and panel chrome; combine with
forms-and-panels.md and real frontend-quality verification. Supplied references
and the user's density requirements govern. Contemporary appearance is not a
license to add space, cards, frames, large handles or extra typography levels.

## Match the reference before inventing styling

First identify the actual visual differences to fix. Compare the reference and
the rendered target at a comparable logical size, DPI and font scale. A generated
or enlarged image is not a literal pixel-size specification: normalize its scale
before taking dimensions. Preserve its relative row rhythm, label/control
alignment, content-to-chrome proportions, action placement and border hierarchy.
Do not convert a short reference form into a tall stack of spacious sections.

In the existing design note, record only useful measurements/constraints: form
width/height, typical row pitch, content inset, group separation and action-row
height, or their equivalent relationships. Label screenshot estimates. If a new
layout consumes materially more height/width for the same controls, explain the
actual added requirement or revise it. Do not invent universal ratios or a score.

## Workspace is a resource

Choose density from the task, reference and input modality. An expert desktop
settings form normally uses compact aligned rows. Reuse the product's controls
and spacing, changing only the cause of a demonstrated defect. Do not increase
all global font sizes, target heights, card gaps or window margins just to make
one dialog look modern; inspect the impact on the workspace when changes are global.

Budget vertical space instead of accumulating it: row height already includes
control height and internal padding. Add a modest inter-row gap once. Check the
combined effect of window/frame padding, nested containers, grid spacing, labels,
section margins, separators and footer padding. Remove duplicate layers. Preserve
usable pointer targets, focus and text scaling; a compact visible control may
have a larger hit area when adjacent actions remain unambiguous.

Semantic grouping need not create another heading, frame or blank band. Use
alignment/proximity first. A one-field group with a heading repeating the field
label usually adds noise (e.g. Animation followed by Animation again). Combine
such rows, use one meaningful label, or a light separator when it earns its space.
Keep short related controls and presets on the same row when they fit; do not
automatically put every label, preview, preset and helper sentence on another row.

Size a dialog to its actual content. Avoid an oversized title/header, tall empty
footer, full-width controls for short numbers and unused columns. Wrap genuine
long content without stretching all fields. Preserve more space for the user's
media/data than for toolbar/status/navigation chrome. Do not hide useful content
or add scrollbars merely to accommodate decorative spacing.

## Every visible boundary has a job

Before adding a border, card, divider, shadow or colored background, name its
purpose: identify an input, separate independent regions, show a floating layer,
or communicate focus/selection/status. If proximity, alignment or existing chrome
already provides that meaning, omit the extra boundary. Prefer one effective
separator over a panel border plus child frame plus rule for the same division.

Do not outline every region or turn an entire Browser/content pane into a strong
blue selected card. Selection belongs to the selected item/control; keyboard
focus has a distinct cue on the active target. Keep necessary resizers, input
affordances and focus rings visible without competing frames. Audit disabled,
hover, active and selected states for meaning, not just decorative consistency.

Use a coherent, restrained radius/border/padding vocabulary from the design. A
large corner radius is not an automatic upgrade. No universal 30–36px row height,
12–18px inset, rounded-card recipe, gradient or shadow is prescribed here. Preserve
square/dense designs when required. OS decorations may remain native.

## Sliders must show the entire range

The rail is a bounded scale, not just a colored segment ending at the handle.
Render the full min-to-max track and both ends in every interactive state.
The unfilled part must remain visible against the actual background, including
light-on-light surfaces. For enabled controls, measure essential track/end/state
contrast against adjacent surfaces; use at least 3:1 where WCAG non-text contrast
criterion1.4.11 applies. The unfilled rail carries required range information,
not decoration that can simply disappear. Filled
progress or a numeric value alone does not replace the missing range.

Make filled progress, remaining track and handle distinguishable. A large white
thumb, clipping or overlay must not hide the remaining range. In a linear slider,
84 percent must visibly leave range to the right; it must not read as maximum.
For a nonlinear scale, use its real mapping and make the bounds intelligible.
Use endpoint labels/ticks when the values or direction need explanation; do not
add a decorative ruler to every simple slider.

Inspect actual renders at minimum, a middle value, a near-maximum value such as
84 percent, and maximum. Compare the near-maximum and maximum images: the end must
be discoverable without moving the pointer, reading a tooltip or guessing from
the number. Hover/focus must not erase the rail. Exercise exact numeric input,
keyboard steps and pointer adjustment; preserve range/precision and hit targets.
Never accept a slider merely because its underlying value is correct.


## Playback values and every control surface

For volume, show a persistent numeric percentage beside the complete 0-100%
rail and allow precise entry; preserve the actual state precision. For seeking,
show elapsed / total and an explicitly labeled remaining time while retaining
the full seek rail. Use fractional seconds when whole seconds erase meaningful
short-animation progress. Unknown duration is explicit (for example --:--),
never a fabricated zero or a working seek range. Tooltips and hover-only values
cannot replace these ordinary playback decisions.

Before accepting a shared-control fix, enumerate its real consumers: main
Viewer, Preview, fullscreen/immersive HUD and any settings/dialog counterpart.
Use one component/style owner and verify a component-by-surface matrix at
minimum, middle, near-maximum and maximum, including hover and keyboard focus.
A passing settings slider does not prove the Preview slider. Reflow groups
using actual localized text widths; keep mute/range/value together, and retain
time information at narrow widths. Reserve the row band before mixing heights
so free space above and below controls stays balanced.

## Icon artwork must earn its space

Measure the visible SVG paths, not only the SVG viewport or button rectangle.
Avoid compounded SVG whitespace, image padding, button padding and permanent
decorative frames that shrink a recognizable glyph into a large empty target.
For a simple glyph, artwork should normally occupy about two thirds or more of
the compact hit target's limiting dimension; inspect optical exceptions rather
than stretching every SVG blindly. Tighten viewBox or size the artwork first.
Keep the required accessible hit target even when the painted control is small.

Ordinary toolbar icons may be borderless at rest; preserve meaningful hover,
pressed, selected, disabled and visible keyboard-focus states, accessible names,
and informative icon motion with reduced-motion equivalents. Focus outlines
need not consume permanent inner padding. Inspect actual silhouettes and
animated extremes at native scale on normal/narrow layouts: no clipping,
unrecognizable detail, ambiguous state or expanding empty button chrome.

## Compact controls and clear relationships

- Buttons/selects/fields: align related heights and text baselines; use only the
  padding required for readable labels, indicators and targets. Primary action
  is clear without a large empty action region. Follow platform save/close order.
- Exact/compound values: use bounded numeric fields with units and named channels
  where needed. Prefer a compact color swatch/palette with optional RGB/HEX and
  useful real presets; avoid three stretched sliders. Keep labels associated
  with their values. No decorative eyedropper or other unimplemented feature.
- Filter/address rows: inspect the first and last glyph and the field's border
  relative to the panel clip. Fix clipping with the necessary local inset/layout,
  not a large global margin. Reflow related field/action groups together at narrow
  widths instead of stranding Open/Save on its own row.
- Panels/tiles: avoid double borders and unnecessary gaps, preserve image/data
  area and intended density. Geometry used by scroll/prefetch must match painting.
  A seamless dense-media mode remains seamless; do not apply card gutters to it.

## Annotated chrome, header and shared-footer checks

Treat operator marks on unused space/borders as concrete defects to eliminate,
not as permission to substitute a thinner decorative border. Distinguish the
OS frame from application-owned viewport padding. Inspect the first menu row,
outer content edges and last status row against the actual client viewport.
Compactness requires balanced spacing, never a blanket zero-padding rule.
Retain a modest, consistent inset for menu/status text, pane headings, tabs and
edge controls. An edge-to-edge media canvas does not imply flush window chrome.
Trace and remove only excess or duplicate parent/child margins, panel strokes,
splitter reservations and toolbar gaps; reserve only splitters that exist.
Distinguish outer edge insets, label-to-control spacing, card padding and gaps
between cards. Check their combined visible distance, including image insets;
do not fix one excessive gap by erasing unrelated necessary breathing room.
Treat vertical-alignment marks separately from excessive-gap marks. Declare a
row's height before placing mixed-height controls, then center controls and text
within that same band, with equal free space above and below. Inspect the
toolbar, pane headings/tabs, all status labels and the trailing backend label.
Changing an outer margin alone cannot repair an incorrectly centered child.
Measure top/bottom clearance relative to each strip, not only the whole window;
use optical corrections for actual glyph bounds where needed.

When a borderless surface is requested, remove decorative tree/preview/content
frames and nonselected-card outlines. Retain actual input, selected-item and
keyboard-focus affordances. Keep splitter hit areas usable without painting the
whole hit area as a thick band. Do not confuse widget affordance with a frame
around every container.

Constrain a label, its input and adjacent action to one row with explicit cross-
axis centering. Check their centers/baselines in the real render; drawing a label
first in a wrapping flow cannot guarantee later centering beside a taller field.
Use an appropriate shared control height, not a tall field padded to compensate.
Toolbar grouping can use a small gap; avoid separator-plus-gap-plus-margin stacks.

A simple dialog title needs only its text, close target and modest clearance.
Do not inherit large body/window margins into a tall empty title band. Size the
dialog to its actual field columns/longest necessary row, including localized
text; a fixed default width must not leave a blank column beyond every control.
Keep destination/help text beside the primary footer action when it fits,
with complete plain-language meaning visible: what is saved, where, and what
happens on a name conflict when relevant. Never force a single line through
cryptic abbreviations, truncation, smaller illegible text or a tooltip carrying
essential meaning. Allow natural wrapping and enough footer height; use a
separate action row if necessary. A tooltip may add optional detail only.

Final evidence must cover the whole client area, title band, field-row alignment,
dialog right edge and shared footer in the actual annotated viewport/locale.
Identify each marked region as corrected or still open; a global reduction in
dialog height is not proof that every highlighted gap/border was fixed.

## Acceptance has independent visual and functional gates

Capture AND view the actual target, not a generated mockup or merely saved file.
Inspect the full workspace and readable control detail at the reference/default
size plus affected narrow/localized/DPI and dependent states. Compare:

1. Reference fidelity: proportions, row pitch, grouping, placement, typography
   and control geometry; list concrete differences and justified adaptations.
2. Density: same meaningful controls without unjustified height/width growth,
   stacked padding, redundant headings, oversized targets or empty bands.
3. Boundary economy: each frame/rule has a distinct purpose; no nested outlines
   for the same group, competing blue regions or repeated separator lines.
4. State legibility: complete slider scale, unmistakable near-max versus max,
   focus/selection/disabled cues, full labels and no content hidden by chrome.
5. Behavior: real precise input, palette/presets, keyboard/focus, save/restart,
   supported capabilities and the shared state-owner workflow remain intact.

For an observed failure, fix and view that state again before claiming the visual
gate passed. Compilation, automated tests, functional input, no-overlap geometry
or new rounded corners cannot establish reference fidelity or useful density.
An operator-rejected design remains rejected even if those technical checks pass;
keep the visual gate open. No invented numerical modernity score or routine human
sign-off is added. Stop after the requested surface and its protected behavior pass.

## Failure exercise and provenance

The rejected 2026-11-07 conversion/Browser iteration illustrates three errors:
extra section headings and large stacked spacing doubled a short form's apparent
height; pervasive panel outlines competed with actual selection; a white unfilled
rail disappeared so 84 percent looked like 100. A color picker and rounded corners
did not compensate. A valid correction must address density, boundary economy
and full-scale visibility, not merely change the palette again.

Primary guidance is linked in forms-and-panels.md: Microsoft Layout for grouping,
alignment and economical visual structure; W3C labels/grouping/accessibility;
NN/g progressive disclosure. No claim is made that these sources prescribe one
universal modern style or these example dimensions. Current operator references
and platform/input requirements remain authoritative.

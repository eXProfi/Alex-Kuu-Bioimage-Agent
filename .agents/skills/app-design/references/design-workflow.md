
# Application Design

Use `docs/UI_MODULES.md` for modular surface ownership and `docs/SUBAGENTS.md`
for current English-worker routing. Freeze design decisions and implementation
contracts before independent work; the lead reviews the integrated result.
User-visible text uses real catalogs under `docs/LOCALIZATION.md`.

Translate the user's task and existing design language into a coherent interface.
This skill supplies design judgment; `frontend-quality` supplies implementation
and real visual verification. It works without Design MCP or another design server.

## Choose the smallest design intervention

For an existing surface, size the intervention to the requested change. For
a new product, establish the complete interaction model first. A production
studio's first runnable flow must sit inside its planned workspace architecture.
Use the [workstation study](../../product-specification/references/workstation.md)
to select the visible working set before composing the overall reference.

- Identify the screen's primary user action, important information, audience,
  content volume and platform constraints from current requirements/references.
  Reuse existing analysis; do not create another brief or checklist artifact.
- Preserve supplied composition and compatible tokens/components. Fill missing
  details coherently; a redesign requires scope. An attractive style cannot
  replace the required task, information or interaction.
- When direction is unspecified, select a reversible direction from the product
  context. For a substantial ambiguous choice, compare a couple of compact
  alternatives internally and choose one. Do not generate a moodboard, variant
  gallery or approval stage unless it resolves a real need.

## Shape the interface

For forms/settings/dialogs, toolbars or panel/menu arrangement, first read
[forms-and-panels.md](forms-and-panels.md). State the primary task,
semantic groups, dependent/capability states, control choices, alignment/resize
behavior and action/save semantics in the existing task or analysis. A small form
needs only a short note; no extra brief, template or approval is required.
Do not lay out a backend struct as one undifferentiated sequence of widgets.

1. Place real content, navigation, controls and state feedback first. Establish
   reading order and the primary action before adding imagery or effects.
   Reserve quiet space behind critical text and controls from the outset.
2. Use a coherent spacing/type scale and deliberate grouping, alignment and
   density. Preserve information needed for expert workflows; whitespace is not
   a reason to hide data or add navigation. Use optical corrections where needed.
3. Assign semantic surface, text, action, border, focus and status roles. Reuse
   tokens and measure actual foreground/background combinations, including
   interaction states and composited imagery. Never infer contrast from hue.
4. Fit actual labels, values, long/localized content and errors using the loaded
   font and rendered layout. Preserve useful hierarchy without arbitrary font
   counts, decorative weights or title ratios.
5. Use motion to explain state, spatial continuity or feedback; keep input
   responsive. Provide reduced-motion equivalents and avoid competing attention
   loops. Read only the relevant sections of
   [design-principles.md](design-principles.md) for composition,
   color/contrast, typography, imagery or motion decisions that need detail.

For visible control/panel styling use
[control-finishes.md](control-finishes.md): normalize the reference
scale; match proportions/row pitch and preserve useful workspace. Review stacked
padding, repeated headings and redundant frames. Every slider must show its full
range, with a visible unfilled rail and distinguishable near-maximum/maximum.
Functional correctness or rounded corners do not close these visual gates.

For annotated spacing/frame corrections, trace root-to-child padding and real
viewport edges; check compact title height, field-row vertical centering,
content-sized dialog width and a readable help/action footer. Keep modest edge
insets; remove only excess gaps, including combined card/image spacing.
Distinguish vertical centering from added padding: mixed-height controls and
labels need one declared row band and balanced top/bottom clearance. Preserve
complete explanatory text with natural wrapping instead of cryptic shortening.
Resolve every marked region, not only overall height. Details stay in control-finishes.md.

## Critique and stop

- Inspect the real screen and its changed states through `frontend-quality`.
  Start with task blockers and accessibility, then hierarchy/legibility, then
  polish. A local change needs only evidence covering its affected boundary.
- Check the actual semantic grouping, reading order, label/value association,
  control suitability, proportion and action placement. Inspect applicable
  dependent states and a meaningful narrow/localized state. A working form with
  no clipping can still have a defective composition; fix observed defects.
- State each finding as a visible/measured problem, user consequence and smallest
  correction. Change one causal axis when diagnosing a mismatch; compare again
  while holding unrelated choices stable. Do not loop over speculative polish.
- Record unknown or unmeasured properties as such. A good score with incomplete
  coverage is not a pass; a render or contrast score cannot establish usability,
  beauty, user preference or full accessibility conformance.
- Complete feasible checks autonomously. Human input is needed only for an
  indispensable unresolved requirement/preference or inaccessible boundary under
  the repository contract, not routine visual acceptance. Report remaining risk
  without claiming unobserved user outcomes. Stop when the scoped contract holds.

## Origin

Adapted from Design MCP principles; source mapping and adaptation limits are in
the reference. The source MIT notice is retained in [LICENSE.source.txt](../LICENSE.source.txt).

For repeated sliders and icon actions, apply the control-finish consumer matrix:
volume keeps its numeric percentage; seeking keeps elapsed/total and remaining
time on Preview, Viewer and fullscreen. Judge actual SVG artwork within the
hit target; remove compounded whitespace and decorative permanent frames while
preserving accessible targets, state, keyboard focus and informative motion.


## Continuous, compact workspaces

Follow root `docs/APP_UI_RULES.md` for panel/motion decisions. Independent work
regions need bounded content, their own scroll and persistent headers/actions.
For competing adjacent panels provide accessible resizing on each applicable
axis, minimum sizes and responsive proportions. Keep content compact; avoid
permanent generic caveats. Preserve stable visible elements during updates and
verify real resize/scroll/focus and temporal continuity, including reduced motion.

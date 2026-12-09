
# Frontend Quality Workflow

For annotated compact-shell fixes, inspect the whole client viewport as well as
the dialog: top/bottom/side gutters, nested borders, title band, row centers,
unused right column and help/Save footer. Compare excessive gaps separately
from necessary edge/text insets; compactness never means removing all padding.
For vertical-alignment marks, compare free space above and below each label
or control within its actual strip. Include toolbar, pane titles/tabs, status
text and the trailing backend; adding an outer inset alone is not centering.
Check combined card/image gaps and readable, complete localized explanations
without truncation or tooltip-only meaning. Verify each marked region; a smaller
screenshot alone is insufficient.


For forms/settings, panel chrome and controls apply app-design's
[control finish](../../app-design/references/control-finishes.md) and
[forms/panels](../../app-design/references/forms-and-panels.md) references. Compare
normalized reference proportions and row pitch, not just working controls.
Check stacked spacing, duplicate headings, border economy and workspace loss.
Capture and inspect sliders at minimum/middle/near-max/maximum: the complete
rail and its unfilled remainder must stay visible, so84 percent cannot resemble
100 percent. Verify narrow/localized boundaries and exact numeric/keyboard input.
Operator-rejected composition remains an open visual gate despite passed tests.



Follow `docs/UI_MODULES.md` for view/shell/focus/action ownership and
`docs/LOCALIZATION.md` for actual base/declared language files before visibility.
The assigned English worker implements the agreed design; the lead reviews the
integrated result and required visual acceptance under `docs/SUBAGENTS.md`.
Reuse unchanged bootstrap proof after local catalog/style edits; test the affected
view/keys/parser, not every locale/theme/window unless that gate is due.

Module UI follows `docs/MODULARITY.md#7-one-presentation-owner-before-the-first-frame`
and the selected `docs/MODULE_LANGUAGE_PROFILES.md` profile: apply complete host
style/assets before mount/show/hydration/render, including lazy/secondary surfaces.
Verify early nondefault-style frames and due runtime revisions, not only final UI.

Apply `docs/PRODUCT_QUALITY.md#3-ui-understanding-content-and-accessibility` for
workflow understanding, actionable microcopy, declared accessibility targets and
required localization. Agent-owned visual, semantic and assistive checks are
separate from empirical human observations; no routine human sign-off. Default
web target is WCAG 2.2 AA; native maps WCAG2ICT guidance/platform semantics.
When the task needs design decisions about forms/settings/dialogs, control choice,
panel/menu placement, hierarchy, density, color, typography or motion, also use
`app-design` (`../../app-design/SKILL.md`), including UI without supplied references.
Use its forms/panels reference for grouping and ergonomics. Skip that skill for
mechanical reference reproduction and trivial cosmetic fixes; it adds no design
approval stage or required MCP runtime.


1. Before UI code, follow `docs/UI_DESIGN_REFERENCES.md`. Discover `docs/interface.*`,
   other root docs images, `docs/example/` recursively and named locations.
   Actually view relevant originals/details and read adjacent JSON/SVG. Supplied
   UI examples are visual requirements even when absent from the spec's source
   list. Record no-reference applicability; never invent an image source.
2. Record/reuse a source-linked analysis with every major panel and its contents,
   order, proportions, layout constraints, text/icon color tokens, typography,
   SVG icon map and observed/specification/inferred/TBD control behavior. Use
   `docs/templates/ui_reference_template.md` or equivalent supplied JSON; do not
   duplicate complete sidecars. Analyze this screen now and later screens before
   their tasks. Resolve material conflicts under root authority without silently
   discarding references or inventing hidden functionality.
3. Inspect the applicable design references, dimensions, typography, states
   and mappings through the operator-authorized source. Structured measurements
   take precedence over screenshot estimates when consistent with current
   authority. Preserve originals and do not upload local references by default.
4. Reuse compatible project components/tokens before installing new ones. Adapt
   variants to the supplied design; do not replace it with library defaults.
   Use shadcn only for a compatible stack and a component that fits the design
   and accessibility. 21st.dev exploration is conditional, never a redesign of
   an already supplied target; review third-party output before use.
5. Preserve reference composition, panel hierarchy, text/icon colors and SVG
   icon language from the first runnable skeleton under `docs/DELIVERY.md`.
   Scalable icons default to SVG assets/components; declared native/pixel sources
   may use their proper format. Do not replace specified assets with emoji, Unicode, icon fonts or raster
   crops. Match silhouettes, sizes, stroke/fill and per-state colors; give icon
   controls accessible names. Use real controls/state, not screenshot overlays
   or fake content. Deferred actions are explicitly unavailable.
6. For web use semantic HTML; for native GUI use the stack's layout/semantic
   accessibility APIs. Implement keyboard/focus, real loading/empty/error states,
   responsive constraints and reduced motion. If the design violates required
   contrast/accessibility, make and document the smallest compliant deviation.
7. Control the actual UI and capture AND view its screenshots. For web use
   Chrome DevTools for runtime/network/layout evidence and Playwright CLI for
   repeatable flows; native GUI uses native capture/control. Missing safe access
   belongs in the slice. A domain MCP call alone cannot prove visual behavior.
8. Compare with originals/analysis at the reference viewport/state: panel order,
   proportions, contents, typography, spacing, text/icon colors, SVG shapes,
   clipping and state changes. Verify required sizes, content expansion, zoom,
   keyboard/focus and contrast at handoff; fix observed mismatches.
   For changed forms/panels also verify semantic groups, reading order, label/value
   association, appropriate control widths/types and a clear action area. Exercise
   dependent visibility/enabled states and the declared save/close semantics. Check
   the affected narrow/localized state and keep actions/focus reachable. A screenshot
   without overlap, functioning controls or a passing scan is insufficient evidence
   of a coherent composition. Apply the same checks without an external reference.
9. Record reference paths/region IDs, viewport, actions, captured AND viewed
   artifact, results and permitted deviations in the task. Keep a causal
   regression when it protects a real invariant. Never claim fidelity from code,
   DOM checks, saved images or an invented similarity score, and never delegate
   feasible visual checks to the user.

Shared-control acceptance names every actual consumer and its captured/viewed
state, such as Preview, Viewer, fullscreen/HUD and settings where applicable. Check full rails at
0/middle/near-max/max with persistent volume percentage and elapsed/total plus
remaining playback time. Inspect short-animation fractions and unknown duration.
Measure actual SVG artwork against the target, including motion extremes;
check borderless resting icons, hover/selection and visible keyboard focus.
Use the same component owner; a fix on one surface cannot close the others.


## Panel continuity and resizing acceptance

Apply root `docs/APP_UI_RULES.md`: compact independent scroll regions with fixed
headers/actions; accessible splitter axes with pointer capture, keyboard, minima,
cancel/reset and window resizing. Update existing content in place and retarget
moving indicators smoothly; never blank a whole panel on routine updates. Verify
nonzero independent scroll, focus retention and repeated real frames, plus reduced
motion. Move generic explanations to optional help or omit them.

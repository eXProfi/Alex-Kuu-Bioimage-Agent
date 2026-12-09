---
name: frontend-quality
description: Implement and verify web or native UI against actual references, required interactions and affected accessibility/layout states.
---

# Frontend quality

For a new GUI, compare the running product with the actual workspace and critical
panel images from the [design handoff](../product-specification/SKILL.md).
For a workstation, repeat the recorded expert scenarios on a populated document.
Inspect canvas, neighbor views, selection, numeric edits, undo, switch/reopen and
the intended handoff. A polished single panel cannot close a whole-workspace gate.

Before code, actually view [supplied sources](../../../docs/UI_DESIGN_REFERENCES.md)
and reuse source-linked analysis. Preserve every named surface, contents,
proportions, text/icon language and interaction. Read [app-design](../app-design/SKILL.md)
when composition/control decisions are needed, including without references.

Use real project controls and application state. Apply
[UI modules](../../../docs/UI_MODULES.md),
[localization](../../../docs/LOCALIZATION.md) before visibility and
[workspace continuity](../../../docs/APP_UI_RULES.md). Do not use screenshot
overlays, fake content, emoji substitutes or a competing state store.

Control the actual browser/native UI; capture **and view** affected states.
Compare originals at the relevant viewport, exercise controls and verify
appropriate keyboard/focus, errors, locale, narrow layout and reduced motion.
Shared-control changes enumerate every affected consumer and range/state.
Repeated updates and resizing require temporal/interaction proof, not one frame.

Record actions, actual viewed artifact, results and open defects in the existing
task. DOM/MCP checks and saved images alone do not prove appearance. Fix observed
causes and stop when scoped acceptance holds; feasible proof is agent-owned.

Read relevant sections of the [complete verification workflow](references/verification-workflow.md)
for reference analysis, compact/aligned chrome, full-range sliders, real numeric
feedback, icon artwork, accessibility, early nondefault presentation and independent
scroll/resize continuity. Technical checks cannot close an observed visual defect;
each named surface keeps its own evidence gate.

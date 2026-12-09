# Definition of done

Apply only the gates due for the changed scope. A small local edit needs
decisive proof, not a new task, whole-repository audit or mandatory signoff.

- The frozen observable result works on representative real input through the
  required engine/consumer. Protected behavior and exact accepted requirements
  remain intact; there is no silent substitute provider/model or fake success.
- Product native entrypoints run. Windows BAT adapters work from another cwd
  and Unicode/space paths with correct failure exit codes. Product MCP uses the
  same operations, authorization and state owner; live initialize/list/call and
  inspected results prove implemented coverage. Measure cold discovery and one
  selected branch against the [product MCP contract](PRODUCT_MCP.md), including
  the applicable mutation, paging, access and job boundaries.
- Changed contract, assembly, lifecycle, data, security and concurrency gates
  pass. JSON validity is not runtime, UI, GPU, binary ABI or packaging proof.
  Required unrun checks remain explicit open gates.
- Affected UI is captured and viewed against the operator's originals and the
  project's generated workspace and panel concepts as applicable. Repeat the
  design walkthrough with real working data. For a workstation exercise selection
  across views, a precision or batch change, preservation of unrelated objects,
  correction/undo and a recipient handoff. Every named surface/control/interaction is covered, including
  appropriate keyboard/focus, locale/font, first-visibility and responsive states.
  [APP_UI_RULES](APP_UI_RULES.md) covers temporal continuity, scroll and resizing.
- At first desktop/web integration or after localization/bootstrap changes,
  run the [catalog build check](ENTRYPOINTS.md#ui-localization) and inspect the
  first visible frame in English and Russian with the actual packaged catalogs,
  fonts and initial locale resolution. For user-managed locale preference,
  exercise the language control both ways, open an affected secondary surface
  when present, and restart to prove the selected locale is ready before display.
- Forms/panels have coherent semantic groups, reading order, suitable controls,
  labels and action placement. Shared controls are verified in each affected
  consumer; sliders retain a visible full range and distinguish near-max/max.
  Functionality and absence of clipping alone do not prove composition.
- Training, when required, performs actual updates/save/reload/inference.
  For each selected file format, import or export the promised scope and open the
  artifact in the named reader/editor. Verify editability or flattening, page/item
  order and failure recovery where relevant. Record paths, tool versions and
  observations. Verify the default workflow is convenient for the stated recipient.
  Distribution, recovery and compatibility evidence matches affected risk.
- For full tasks, the single card physically moves to the correct lifecycle
  folder and status/index/requirement paths reflect reality. Evidence depends
  on current files, fixtures, commands and environment, not an old exit code.
- The desk is clean under the
  [clean-desk skill](../.agents/skills/oleksii-clean-desk/SKILL.md): the task's
  scratch run is finished or handed off, nothing that appeared during the task
  remains except named deliverables and intended changes, and inherited
  leftovers were removed, moved to `_trash/` or reported with a reason.

Before declaring the entire product complete, reconcile all requirement IDs,
capability rows, actual incoming materials, expert edits, revision/return paths,
and each downstream user's ability to consume the prior role's output, along with
supplied sources, accepted contracts and deferred scope. Requirements are
delivered or explicitly removed by the user. Report actual checks, artifacts,
limitations and remaining gates; do not invent human acceptance or a next task.

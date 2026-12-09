# Continuous, usable application workspaces

Select the product interaction model before applying local layout rules.
New standalone creative workstations use the
[workstation design route](../.agents/skills/product-specification/references/workstation.md)
to establish specialist workspaces, coordinated views, expert commands and
state continuity. Choose the control density at the target monitor/DPI while
keeping the central document usable.

Apply to affected desktop, native, WebView and web surfaces. Each named consumer
and interaction remains part of the task; one working settings panel does not
prove preview, viewer, fullscreen or another explicitly requested surface.

## Preserve visible content

Routine data updates patch stable elements in place. Do not clear/unmount an
entire list, table, chart or panel and then show it again, or hide the flash with
opacity. Retain element identity, focus, selection, scroll and viewport. Keep
the last complete same-session result during pending/error states, clearly
identified as such. A new document/source/session may correctly reset content.

Moving indicators retarget from their current displayed position to the newest
target in one bounded animation loop, typically over 120–220 ms when appropriate.
Coalesce intermediate work; do not delay input/domain state. Numbers/text update
in place with stable geometry. Presentation interpolation never changes exact
domain/MCP values. Respect reduced motion for interface transitions, finish them in hidden views
and dispose frames/listeners when closed.

When changing transition behavior, verify the affected timing or reduced-motion
behavior in the triggering interaction. A still image proves only one frame.
Removing a genuinely removed item is valid while preserving unaffected items.

## Moving Windows desktop windows between monitors

Use the toolkit's per-monitor DPI support from the first window creation
(Per-Monitor V2 for a Win32 host). Keep normal client bounds in logical units.
Let the toolkit handle the DPI transition or, in a custom Win32 host, handle
`WM_DPICHANGED` and its suggested bounds once. Use the destination scale for
layout, fonts, rendering surfaces and pointer input. Keep the drag anchored
and preserve the window state. Fit normal bounds to the destination work area
only when necessary. A resize notification during the move must not scale the
same bounds again or overwrite the saved normal size with a transient pixel size.

For a mixed-DPI fix, reproduce the reported crossing once, for example by
dragging a restored window from a 4K monitor at 150% to a 1080p monitor at
100%. On the first crossing the window should follow the pointer, retain its
logical size where it fits, and keep controls aligned with their hit targets.
Drag back in the same session if cumulative scaling is the reported failure.

## Reduced interface motion and animated content

Use the Windows animation preference for decorative UI transitions such as
panel slides and fades. Keep playback and user-controlled content animation
(video, animated images, audio visualizers) on their own clocks and settings.
Use the saved content setting or its product default on startup.
A system preference change must not pause those clocks, suppress their frame
requests or overwrite the user's content setting. Provide an explicit pause
or static mode for a visualizer so the user can choose it independently.

When changing motion handling, use one representative scene with Windows
animations disabled. Opening a panel should respect reduced motion while the
enabled scene continues to advance. If its pause control changed, use it in
the same session.

## Independent panels and sizing

Separate independent work into bounded semantic regions. Long analysis/logs or
properties have their own scroll; headers and essential actions stay reachable.
Scrolling one panel does not drag neighboring work through a page scroll. Set
real flex/grid minimum bounds, including `min-width: 0`/`min-height: 0` where
needed. Avoid creating a scroll container for every field.

Adjacent panels competing for area have accessible draggable splitters on each
applicable axis unless a specific product constraint requires a fixed split.
Declare minima for both neighbors; preserve usable proportions across updates,
locale/model changes and window resize. Restart persistence is a separate
explicit storage contract.

Splitters use clear handles/cursors and restrained focus feedback, not a large
selection rectangle around the whole boundary. Pointer capture, per-frame
bounded updates, keyboard arrows/Home/End, reset, cancel/lost-capture and disposal
must work. Use proper named separator semantics or native equivalents. Dragging
follows the pointer without a long animation or remounting panel content.

Verify independent scroll, persistent headers, applicable splitter axes,
minima/reset, pointer/keyboard/cancel and actual narrow/resize behavior. These
are separate from a final layout screenshot.

## Compact, clear controls

Density means useful information, not zero padding. Avoid stacked parent/child
gutters, duplicate headings and decorative cards/frames around every row. Align
labels, values and units; size controls for real content. Center mixed-height
controls/text inside their actual toolbar/header/status bands. Preserve modest
edge/text insets and complete localized explanations with natural wrapping.

Sliders show the complete range and visible unfilled rail at minimum, middle,
near-maximum and maximum. Near-max must not look like max. Keep exact entry and
keyboard access. Preserve declared value/time labels and pending-seek behavior
in every affected consumer. Inspect actual SVG artwork within accessible targets,
including hover/focus/selection, state feedback and motion extremes.

Permanent prose supports the user's current decision, state, error or action.
Generic explanations belong in optional help/tooltips when useful. Required
labels and information essential to safe use stay accessible; a tooltip is not
their only home. Follow [source references](UI_DESIGN_REFERENCES.md) and use
[app-design](../.agents/skills/app-design/SKILL.md) for composition decisions.

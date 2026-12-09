# Design decisions for application interfaces

Read the section relevant to the current decision, not the entire reference for
every UI edit. These principles adapt an editorial design engine to interactive
products; existing requirements, supplied designs and platform semantics govern.

## Composition and density

Design the information hierarchy before background artwork. Identify the primary
task, nearby supporting facts and secondary actions. Group by relationship, use
consistent alignment/spacing and distinguish importance with a few purposeful
changes in size, weight, position or contrast. Avoid making every block compete.

Use a grid or existing layout primitives to preserve relationships as the window
changes. Protect useful reading and interaction order when columns collapse.
Choose density for the task: an expert table may need compact rows and visible
comparisons; a first-use flow may need more explanation and breathing room.
Consider empty, loading, error and populated content when assessing the geometry.

Ratios and focal guides are diagnostic options, not acceptance thresholds. Do not
impose a golden ratio, 60/30/10 color area allocation, cover-like title hierarchy
or a sparse card dashboard on every screen. Status colors and dense data may
legitimately require a different distribution. Preserve accessible hit areas.

## Color roles and measured contrast

Start from existing semantic tokens. Where missing, define a small set of roles
for surfaces, primary/muted text, actions, focus, boundaries and status. Check
normal, hover, active, selected, focus and disabled states as applicable; use
shape, label or other cues alongside color for meaning.

When existing tools support perceptual color spaces such as OKLCH, use lightness
and chroma deliberately to tune a palette. Gamut mapping, serialization and alpha
compositing can change the final result: measure the colors actually rendered,
not just the ideal coordinates or palette swatches. Resolve transparency against
the real backdrop. Do not add a dependency just to choose a handful of colors.

For the applicable WCAG AA contrast criteria:

- Normal text needs at least 4.5:1 foreground/background contrast.
- Large text needs at least 3:1: at least 18pt regular or 14pt bold (24 CSS px or
  approximately 18.67 CSS px respectively at 96 CSS px per inch).
- Relevant component boundaries/states and graphical objects need 3:1 against
  adjacent colors where the non-text criterion applies. A decorative separator
  need not be treated as an essential control boundary. Respect the criterion's
  actual scope and exceptions; do not use exceptions to excuse required content.

Contrast uses relative luminance, not numerical hue distance. For imagery,
gradients and variable content, inspect the worst contrast in each actual text
or control zone. Average image contrast and a center pixel cannot prove it.
For changing backdrops, provide a stable compliant ground or test a bounded set
that covers the supported variability. Sampled frames alone do not prove all
possible backgrounds.

Repair the smallest cause: adjust the role pair, add a local scrim/solid ground,
move text into a quiet region or simplify conflicting imagery. Measure again;
never reduce the required threshold to fit a preferred palette. Contrast alone
does not establish full WCAG conformance or replace keyboard/semantic checks.

## Typography and real content fit

Use text roles (page heading, section, body, label, value, supporting text) from
the product's scale. Make a few deliberate distinctions rather than styling each
element independently. Weight and line height depend on the font, language,
platform and role; a heavy display heading is not a universal requirement.

Verify the actual font loads, fallback behavior and glyph coverage. Account for
long names, localized strings, dynamic values, validation messages and required
zoom/text scaling. Avoid truncation that hides decisive values or the only
accessible label. Prefer sensible wrapping/reflow over shrinking essential text.

Distinguish evidence levels: character-count estimates, font advance metrics,
shaped glyph layout and an inspected render establish different facts. Estimates
help choose a starting point; they cannot prove final fit, line breaks, clipping
or readability. Inspect the target UI with real text and the actual loaded font.

## Imagery and effects

Reserve text/control zones before generating or placing decorative imagery.
Choose assets that support the screen's purpose and preserve readability at the
actual crop and viewport. Keep decisive content in real controls and text.
Avoid placing high-frequency detail behind labels; quiet only the affected region
instead of obscuring the whole image. Check asset permission and loading/failure
behavior when introducing real assets. No image generation is required by this
skill; use code-native shapes or existing assets when sufficient.

## Motion and attention

Give animation a purpose: acknowledge an action, explain a state transition or
preserve spatial continuity. Choose duration/easing for the distance and role,
then inspect actual responsiveness rather than imposing one timing constant.
Keep feedback immediate; animation must not delay input or conceal task status.

In a region where elements compete for attention, normally keep one primary
motion cue. Necessary concurrent progress/status indicators may coexist without
becoming decorative loops. Avoid perpetual animated action chrome. Honor reduced
motion with equivalent state information, using static changes or simpler fades
where appropriate. Handle interrupted/repeated transitions without stale state.

## Evidence and bounded refinement

Critique the result, not the number of tokens, assets or checks produced.
Example: "The secondary label disappears on the selected row (2.4:1); use the
selected-text token and remeasure both selected and focus states." For alignment
or hierarchy, name the observed region and impact; do not invent numerical
precision from a thumbnail. Preserve the accepted composition while fixing a
specific defect. Stop after acceptance instead of opening unrelated redesigns.

An unchecked background, absent font or missing state is a coverage gap even if
all evaluated rules pass. Visual evidence, automated criteria and observed user
behavior remain distinct. Empirical usability/preference claims require actual
observations; they are not prerequisites for every agent-completed UI change.

## Source and adaptation boundaries

Derived from Design MCP at commit
`7d51078ea35a54cda06ec649909376b17208cda4`, especially these source-relative files:

- `docs/AGENT_DESIGN_PLAYBOOK.md`, `src/design_mcp/agent_playbook.py`:
  brief-first direction and content/text zones before backgrounds.
- `src/design_mcp/rules/engine.py`, `rules/critique.py`:
  coverage-aware critique and incomplete checks.
- `src/design_mcp/color/roles.py`, `color/contrast.py`:
  role palettes, serialized colors, backdrop-aware contrast.
- `src/design_mcp/layout/grid.py`, `layout/recipe.py`, `composition/craft.py`:
  hierarchy, geometry and rhythm as contextual tools.
- `src/design_mcp/typography/scale.py`, `typography/measure.py`, `typography/copy.py`:
  text roles, measurement levels and real content.
- `src/design_mcp/render/art_direction.py`, `imagery/scrim.py`, `imagery/regulate.py`:
  quiet text zones and local image repair.
- `src/design_mcp/animation/a11y.py`, `animation/timing.py`, `animation/craft.py`:
  meaningful motion, reduced-motion alternatives and attention.

After the first `src/design_mcp/` path, shortened module paths use that same root.
Cover/print-specific rules, genre presets, fixed font/area ratios, mandatory MCP
calls and owner taste approval were intentionally not made application defaults.
This package contains guidance, not the source engine, its tools or a numerical
design-certification service. It has no runtime dependency on that checkout.

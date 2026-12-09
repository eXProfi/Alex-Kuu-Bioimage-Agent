# English Modular Project Template v9

A reusable application template with the full engineering method, explicit
module contracts, one application state owner, runnable-first delivery and
trustworthy handoff. A small startup kernel routes to detailed references when
their guarantees apply. Python powers local tooling and the executable native
reference; the product stack is selected in the specification.

The future product specification is **UNPREPARED**. The clean task tree contains
exactly two planned seeds and no completed product history.

1. Use [Product specification](.agents/skills/product-specification/SKILL.md)
   to identify the product class, expert or ordinary usage, working objects,
   named comparators and real handoff recipients. Follow representative data
   across roles, edits, revisions and outputs, and use the resulting capability
   map to choose the images. For a GUI, the first design
   deliverables are a viewed generated workspace image (the host's image tool,
   e.g. Codex Image or an authorized image MCP tool) and separate critical panel
   concepts. A standalone studio needs a populated professional work session.
2. Build the [technical specification](docs/TECHNICAL_SPECIFICATION.md) around
   those images and the use cases. Specify behavior, controls, help and recovery,
   modules, competitive improvements, useful file choices and downstream proof.
   See the [illustrated studio example](examples/design-specification/README.md).
3. Map requirements to detailed [outcome cards](docs/templates/task.md).
   Run `python scripts/validate_tasks.py --spec-ready` in the product copy;
   the unprepared seed is expected to fail. Use [task lifecycle](docs/TASK_LIFECYCLE.md)
   to activate the first vertical slice once the design handoff is ready.
4. Build the first actual workflow through the real engine, user surface and
   product MCP. Extend it to the full specified capability map, compare the
   running UI against the viewed concepts and open each selected file format
   in its intended consumer. Preserve [handoff state](docs/HANDOFF.md).

## Local quickstart

The tools require Python 3.10+ and `jsonschema`; the remaining direct tooling uses
the Python standard library. Dependency setup is explicit and local:

```powershell
python scripts/create_project.py ../my-app --dry-run
python scripts/create_project.py ../my-app
cd ../my-app
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python scripts/check_template.py
.venv\Scripts\python -m examples.text_app "Modular project"
.\build.bat
.\run.bat "Modular project"
```

On POSIX use `.venv/bin/python` for the Python commands. The BAT launchers are
Windows adapters. Nothing in the quickstart installs MCP servers or changes
global editor configuration. Pin production dependencies with the chosen
stack's lockfile; the template dependency range is not a production lock.

The copy destination must be new and its parent must exist. The copier rejects
links and excludes known `.env`/`.env.*` files, machine state, caches and graphs.
It cannot detect arbitrary secrets in arbitrary files, so review the source
before sharing a copy. It neither installs dependencies nor invents a product
name or specification. To check this checkout directly, skip the three
copy/navigation commands.

`build.bat` checks the template; `run.bat` runs the synchronous native Python
reference. The [reference](examples/text_app/README.md) demonstrates actual module
composition, not the future product, a universal plugin runtime or a delivered
product MCP. [ENTRYPOINTS](docs/ENTRYPOINTS.md) explains how the first product
slice replaces these commands and adds applicable MCP/training launchers.

## Read what applies

- [AGENTS](AGENTS.md) is the host-neutral kernel; `CLAUDE.md` imports it.
  Skills are canonical in `.agents/skills/`; Claude Code discovers them through
  thin `.claude/skills/` pointers ([host adapters](docs/HOST_ADAPTERS.md#claude-code)).
- [Lazy Engineer](rules/LAZY_ENGINEER.md) selects one strong, minimal causal path.
  Its [complete method](docs/ENGINEERING_METHOD.md) retains all 28 source sections,
  including brownfield decisions, complexity gates, verification and recovery.
- [TOOLS](docs/TOOLS.md) covers real MCP routing, Obsidian Markdown knowledge,
  Headroom and current-project code graphs without automatic installation.
  [Optional Obsidian MCP setup](docs/OBSIDIAN_MCP.md) connects the same vault.
- [SUBAGENTS](docs/SUBAGENTS.md) defines the user-language lead and scoped English
  worker route. [Caveman](docs/CAVEMAN.md) defaults to routine conversation
  while implementing code. Other phases and all durable documents use ordinary,
  complete prose.
- [DELIVERY](docs/DELIVERY.md), [DoD](docs/DoD.md), [UI rules](docs/APP_UI_RULES.md)
  and [localization](docs/LOCALIZATION.md) define observable acceptance.
  [Hypothesis checks](docs/HYPOTHESIS_CHECK.md) separate learning from feature
  acceptance; task activation and declared worker packets have executable guards.
- [Language profiles](docs/MODULE_LANGUAGE_PROFILES.md),
  [Windows binary packages](docs/WINDOWS_BINARY_MODULES.md) and
  [Rust profile](docs/RUST_PROFILE.md) apply only when selected by the product.
- [Clean Desk](.agents/skills/oleksii-clean-desk/SKILL.md) keeps agent debris
  out of the project. Each task gets a scratch directory outside the tree and
  a closing check of what it left behind. A leftover that an agent may not
  delete moves to `_trash/` in the project root, which only a person empties
  and which the copier never carries into a new project.
- [SVG & 3D Design](.agents/skills/svg-3d-design/SKILL.md) is a bundled local
  skill for editable SVG, icons, Blender scenes and parametric CAD. Invoke it
  with the host's skill syntax (`$svg-3d-design` in Codex, `/svg-3d-design` in
  Claude Code) in a project copied from this template.
- [VERSIONS](docs/VERSIONS.md) records reviewed dependencies;
  [PROVENANCE](docs/PROVENANCE.md) explains source identity and adaptation.
- [Migration parity](docs/MIGRATION_PARITY.md) maps full-v8 capabilities,
  restorations and explicit operational differences. The
  [optional DeepSeek backend](docs/DEEPSEEK_WORKER.md) retains its local tools and
  separate SDK checks; it is inactive until explicitly selected and configured.

Metadata checks do not prove native UI, GPU, binary ABI, distribution or live
product MCP behavior. Those gates remain open until exercised on the real path.

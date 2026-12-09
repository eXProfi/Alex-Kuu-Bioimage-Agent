---
name: product-specification
description: Turn a new product brief or substantial feature redesign into an implementable technical specification, visual concepts, file-format decisions and outcome-based task cards. Use before starting the first product slice or reopening affected design decisions.
---

# Product specification

Write for the creator, designer, implementer and tester who will work from this document independently. Use full design prose. Keep a single canonical specification at `docs/TECHNICAL_SPECIFICATION.md`; it can link a supplied specification and scoped chapters. Preserve original requests, terminology, references and later amendments.

## 1. Ground the design

First [discover the capabilities and handoffs](references/capability-discovery.md).
Trace material from intake through each specialist's real edit and revision to
the downstream consumer. Map each explicit requirement and indispensable
inferred operation to an object, action and visible or callable interface.
Use that map to decide which concept views to generate. Do not let the first
attractive screen, a tab title or a single team's role set the product scope.

Identify the person, their input, the work they repeatedly do and what they need to open, edit, share or publish afterward. Read existing constraints and user references. Pick a representative example with credible, non-sensitive data. Keep this intake short enough to leave design choices open. Record facts, assumptions and decisions separately.

Choose the interaction model from the brief and the user's comparison products. Identify platform and deployment separately. A standalone desktop studio needs a working document, specialist tools and coordinated workspaces. A focused utility may need one view. Consult evidence from comparable products at this point, before building an image prompt. For a professional tool, use the [workstation study](references/workstation.md) to identify objects, expert workflows, simultaneous tools, shortcuts and recovery. Keep this a short direction brief, not a prewritten implementation spec.

For graphical products the **first design deliverable is imagery**. Use the host's image-generation tool (built-in Codex Image/ImageGen in Codex; an authorized image-generation MCP tool in Claude Code or other hosts) to generate a full working screen, then generate distinct, legible views of the important panels, dialogs and state changes using the overview for continuity. Do this before drafting the detailed specification, task decomposition or code. Follow the [visual procedure](references/visual-concepts.md). User-supplied authoritative designs take precedence. Reuse complete originals; generate missing views in their visual language when the input may be shared. In a headless product start from a representative invocation and its consumed result.

## 2. Work from evidence into decisions

If the user requests approval of the visual design, present the versioned overview and individual panel views first. Follow the [review and revision procedure](references/visual-concepts.md) through an explicit decision on the requested scope before writing the detailed specification, decomposing tasks or starting code.

Walk the example from first launch to a useful downstream result. Review relevant existing products, manuals, standards or local implementations for the same task. Record the exact source, behavior observed, friction, idea worth adopting, and how to test a proposed improvement. A new feature count, an attractive rendering or an untested target does not establish superiority. Where a competitor cannot be exercised, label the source and the limit. Select improvements that serve the stated users within the product scope.

Study each concept at readable size. Name its regions and follow each action through data, state, response, failure and recovery. Convert those decisions into the [canonical specification](../../../docs/TECHNICAL_SPECIFICATION.md). Give each essential journey, surface, control group, file exchange and acceptance scenario a stable identifier where other artifacts need to reference it. For a material uncertainty, show the affected image and the alternatives to the user in a single focused question. Continue independent decisions; carry reversible defaults with their rationale. Record revisions and superseded views beside the affected requirements.

Design file exchange around recipient and purpose. Include import, native editable storage, interchange, publication and per-item export as applicable. Use the [format decision guide](references/file-exchange.md). Record a reason for a headless or file-free scope independently; many command-line tools exchange files.

## 3. Turn decisions into runnable work

Specify the [product MCP discovery contract](../../../docs/PRODUCT_MCP.md) for
these same journeys. Freeze the small initial catalog, on-demand branch and
operation shapes, numeric byte budgets, authorization and cold-client proof.

Trace every accepted feature to an outcome card, including later workflows. Detail the first runnable path and each independently buildable interaction where boundaries or decisions matter. Attach precisely which elements of the approved design to build, their behavior and the artifact a real consumer will inspect. The [task template](../../../docs/templates/task.md) and [worked specification excerpt](../../../examples/design-specification/README.md) illustrate the granularity. Avoid a task per button when several controls achieve one result. Keep future scope visible even when its work is sequenced later.

Before marking READY, walk the spec as a new user and as an implementer. Can both locate the first action, understand defaults, reverse mistakes, handle loading or conflicts, and obtain the promised output in their normal tool? Check every primary control against its state owner and observable result; trace every required format to a consumer and task. Correct ambiguity in the owning chapter. Run `python scripts/validate_tasks.py --spec-ready` and then the task activation check. These verify structural evidence. The actual UI still needs a captured, viewed comparison, and each delivered file still needs to open in its named consumer.

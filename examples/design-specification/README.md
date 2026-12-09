# Worked design study • Observatory Studio

This is a specification example for a standalone desktop comic workstation. The requirements and pictures belong to this example. A new product supplies its own research, concepts, decisions and measurable improvements.

**[Detailed role, data and implementation contracts](authoring.md)**

The [editable rough and delivery study](editable-rough.md) follows a difficult revision through the same chapter. It shows how to test a catalog choice, a local pose correction, approval of a rough and delivery to a second editor.

| Specialist / task | Concept showing the operation |
|---|---|
| Writer imports source, edits beats and assigns a line to the board | [Writer's room](script.webp) |
| Storyboard artist links beat and dialogue to a dynamic page and an actor pose | [Storyboard desk](board.webp) |
| Artist applies a reusable multi-shot scene with cast and line bindings | [Staging library](staging.webp) |
| Letterer edits the shape, tail, type and flow of a linked balloon | [Lettering](lettering.webp) |
| Director adjusts the rendered shot and compares candidate takes | [Director's workspace](workspace.webp) · [Take comparison](takes.webp) |
| Production operator prepares a recipient-specific output | [Delivery](delivery.webp) |

The enduring example is SC08 / beat B08.2 / shot S017 / spoken line L042 / balloon BL02. Follow Haru's “There. The shutter moved.” from its source to the final lettering layer. The generated views depict distinct working states; the [workflow contracts](authoring.md) govern behavior and [prompt record](prompts.md) identifies each visual input.

These are viewed Codex Image design references. This study specifies a workflow and its acceptance; it contains no executable comic editor.

## Brief supplied to the concept artist

The director is revising shot S017 on page 12 of a 48-page chapter. The astronomer must look towards the dome opening, while lettering remains on its own locked layer. The artist needs to inspect the page, the neighboring shots, the cast and pose references, the selected frame's controls and its layer stack together. A background image render can finish while the director works. The director must compare a candidate with the current take before applying it. Production then needs to send a proof to an editor and supply clean page art to a letterer.

Use a standalone document workspace with native-style commands, dockable or tabbed tools, selection context, named workspace presets, persistence and keyboard equivalents. An author should be able to make a precision transform, retrieve a reused reference, inspect an alternative and restore the earlier take without leaving the chapter or losing the current selection. The chapter hierarchy identifies the selected object; the canvas edits it; the shot sequence shows what precedes and follows it; layer locks and version history protect lettering. Each visible group must answer a different production question.

**Scope of the first build.** Implement one real frame-revision loop through this architecture, with only implemented actions enabled. Expose later workflows in their own task cards. The concept depicts a mature ordinary working session so the first implementation can grow into the specified workstation. Product scope, windowing, shortcuts, selection ownership and completed outputs are independent acceptance concerns.

## Comparable workflows

The product study uses documented behavior. These are manual and vendor-source observations, with proposed tests for the new product. No speed advantage has been measured.

| Source and observed behavior | Decision for this studio | Acceptance for the new design |
|---|---|---|
| After Effects exposes contextual properties and supports variants through Essential Properties. [Adobe product team](https://blog.adobe.com/en/publish/2023/04/13/nab-2023-introducing-text-based-editing-premiere-pro-properties-panel-after-effects-more) | The current selection determines the inspector and the edit target. | Change a frame border, select a balloon and change its tail. The same page stays visible; each edit changes only its target and can be undone. |
| Painter lets artists dock and group related palettes, expand them or put them away. [Corel tutorial](https://learn.corel.com/tutorials/managing-panels-and-palettes/) | Board and Lettering arrangements keep different tools close; a saved arrangement can be restored. | Collapse the layer dock, switch workspaces, return and restore it. Verify zoom, selection, useful canvas space and uncommitted edits. |
| Clip Studio Paint's Page Manager supports multi-selection, dragging a group and thumbnail scale. Its batch exporter accepts ranges and shows sequential naming. [Page Manager](https://help.clip-studio.com/en-us/manual_en/570_pages/Page_Manager.htm) · [Batch export](https://help.clip-studio.com/en-us/manual_en/570_pages/Exporting_multi-page_projects.htm) | Page management, order preview and batch publication read the same ordered page IDs. | Move two selected pages together; reopen the chapter; export current positions 12–15. Compare all four images with the preview and naming sample. |

## Workstation scenarios

| Scenario | Objects and working set | Coordinated surfaces | Edit, feedback and recovery | Acceptance |
|---|---|---|---|---|
| E1 • Direct a shot | Page 12 in a 48-page chapter; S017; a cast asset and a pose; four layers with locked lettering | Board project tree, artboard, shot inspector, layers, shot sequence | Select S017 from the strip, bind the cast/pose, move the frame by one document pixel using an arrow. Numeric X and bounds update. Undo restores the prior position. | S016 and S018 stay intact; the selected shot and coordinate system match across surfaces. Save/reopen retains the transform and layer lock. |
| E2 • Review a candidate | Two takes of S017, v03 current and v04 candidate; source revision and render job | Takes comparison, shot history, canvas and layers | Scrub the A/B divider or move it with arrows, inspect the changed gaze, apply v04 to Inks, then undo. A newly locked or stale target disables Apply with a reason. | Only the Inks asset changes. Lettering position, locked layers, shot timing/order and original v03 remain intact. |
| E3 • Deliver a chapter subset | Ordered pages 12–15, editorial recipient and page-art recipient | Page Manager multi-selection, Deliver strip, output settings, preflight and Jobs | Choose an editorial PDF, then a clean PNG batch. Resolve a duplicate filename by changing the prefix. Canceling a pending job retains the selection. | Open a four-page PDF and four named PNGs, check order after a group reorder and compare page 12 with its format-specific preview. |

## Workspace and command decisions

The original images are 1672 × 941. The runtime design targets a resizable desktop window at a typical 1920 × 1080 display. Treat raster dimensions as image evidence; record tested logical size and DPI when implementing. The center document takes priority on smaller windows. Collapse secondary docks to accessible tabs before obscuring the work. Preserve the document and use a visible Window menu to restore hidden tools.

| View and region | Design and behavior |
|---|---|
| Board • Project, Cast & Poses | Navigable chapter/page/shot hierarchy. The director can filter cast references or poses and bind an asset to the selected shot. Selection synchronizes across the tree, artboard and shot strip. Page navigation has its own undoable ordering operation. |
| Board • tools, artboard and inspector | Selection, frame and balloon tools operate on the current object; numeric inspector, canvas handles and keyboard nudges call the same transform operation. Document pixels stay independent of zoom. Focus in a text field routes arrows to text editing. |
| Board • layer stack and shot strip | Visibility, order, active layer and lock are distinct. A locked layer remains visible in the composite; actions that would change it explain the lock. Shot-sequence cards preserve the selection on queue refresh. |
| Takes • compare and history | Candidate generation is asynchronous. Keep the accepted art visible while waiting. Fit both takes to the same crop and synchronized pan/zoom; show source revision, target layer and changed fields. A failed job exposes its cause and retry with the same inputs. |
| Deliver • presets, preview, options and jobs | A destination preset sets reasonable format-specific defaults. Preserve manual settings per preset. The preview derives from the same ordered document snapshot and lettering flags as the exporter. Select a completed job to reveal its actual file. |

| Control and source region | Label, access and help | Effect, exception and proof |
|---|---|---|
| C1 • Board / inspector | X position in document px. Tab focuses the field; arrow nudges on canvas; Enter applies. Tooltip: “Horizontal position of the selected frame relative to the page.” | One committed transform updates the selected artboard object and numeric field. Reject a non-number inline; Escape restores the previous value. Undo once returns both views to the initial position. |
| C2 • Board / layers | Lock lettering; accessible toggle with pressed state. Tooltip: “Protect balloon text and positions from edits.” | Switching to Inks preserves the lock. Attempt to edit lettering shows the reason and offers navigation to Layers. Changing the art never clears the lock. |
| C3 • Takes / review | Apply to Inks. Tooltip: “Use the selected take for this shot's Inks layer.” Equivalent in the Take menu. | Enabled for a completed take and matching editable target revision. If source or lock changed, show “Target changed. Compare with current shot.” The candidate remains recoverable. |
| C4 • Deliver / scope | Page range. “12–15” selects four current positions. Keyboard multi-select in the strip gives the same scope. | Invalid or out-of-range input explains the range and preserves the last valid proof. The preview and filenames always identify the exact selected pages before writing. |
| C5 • Deliver / issue and completion | Export proof or Export 4 pages, depending on the preset. Reveal in folder is enabled after completion. | Preview included layers and naming collisions; never silently replace a file. Report produced files, failed items and retry scope. A ZIP for a batch is a separately selected packaging option. |

**Corrections from visual inspection.** The generated Board draws four shot entries under page 12 but the page art shows three frames. Specify which shots belong to the selected page and which neighboring shots come from the chapter sequence; display separate counts and identifiers. The previewed Deliver state contains balloons although “Include lettering” appears unchecked. For the editor proof default lettering on; switching it off must remove balloons in both preview and exported pages. Four selected pages means four output pages even though the two-page spread previews only two at once. GPU percentage, countdown, file paths and arbitrary timestamps in the concepts are illustrative; show real values only when a source supplies them. Generated incidental icons and tiny text require a documented command and accessible label before being accepted into the scope.

## File exchange

| Data / purpose | Selected format(s) | Direction | Contract / evidence |
|---|---|---|---|
| Editor reads or prints a proof | PDF | Export | Default for ordinary sharing. One page per selected source page, visible lettering, preserved trim/reading order and embedded fonts when text is retained. Open in a PDF reader at actual size; verify page count, text and margins. |
| Production artist needs editable paths | SVG | Export a page | Keep authored paths, panel clips and lettering as editable objects. Offer strict vector and mixed-media profiles with a list of embedded raster layers. Open in a vector editor, select a balloon, move a node and inspect the image objects. [Representation and output study](editable-rough.md) |
| Editor revises dialogue and sends comments | DOCX | Export | Native editable paragraphs for speaker and dialogue, stable shot IDs and embedded reference art; fixed print composition is delivered by PDF. Edit a line in Word or LibreOffice Writer, add a comment and reopen. Re-importing tracked changes requires its own contract. |
| Letterer needs lossless clean art | PNG | Export single or batch | Default clean preset suppresses lettering; confirm dimensions, transparency or chosen background, and ordered names. Open in a raster editor and inspect edges at 100%. |
| Collaborator needs smaller previews | JPEG (.jpg) | Export single or batch | Adjustable quality, sRGB and explicit opaque matte; show size estimate only when measured. Open in a common photo viewer, check page order, legibility and disk size. |
| Reader uses a dedicated comic library | CBZ | Export | Ordered page images inside ZIP with deterministic Unicode-safe names and reading-direction metadata where the reader supports it. Open in a comic reader and verify first/last page. |
| Artist brings a reference image | PNG or JPEG | Import | Decode and validate image dimensions and metadata, normalize orientation and preserve the original asset. A corrupt image cannot replace an existing reference. Test with a rotated portrait and a damaged source. |
| Writer imports a manuscript or notes | TXT, Markdown, DOCX, text PDF | Import | Preserve source bytes and revision, preview encoding, paragraph/heading mapping or PDF extraction by page, and flag scanned pages requiring OCR. The writer confirms the mapping before adapting a scene. Test a heading, Unicode speech, an image-only PDF and a changed source. [Detailed input contract](authoring.md) |
| Creator continues production after restart | Versioned project package | Save/open | Preserve editable layer tree, text, take IDs, page order, stable links and embedded assets or an explicit relink workflow. Interrupt a save and reopen the last complete project. |

## From the specification to work

| Outcome card | Requirements, inputs and module boundary | Actions, recovery and real acceptance |
|---|---|---|
| 01 · Make and revise one frame | E1, C1–C2. Board selection model, document command, layer-lock owner. Seed with chapter, page, frame, editable art and locked text. | Select via tree; nudge; inspect numeric feedback and unchanged text; undo; persist and reopen. Compare the actual Board with the center, right and bottom regions of the overview. |
| 02 · Compare and adopt a take | Depends on 01. E2, C3. Real renderer returns a version to the document's take history. | Keep editing during rendering, compare two real takes using pointer and keyboard, accept only on the target layer. Exercise stale target, retry and undo. Capture both compared versions and the reopened accepted page. |
| 03 · Reorder and publish selected pages | Depends on document ordering in 01. E3, C4–C5. Page Manager, format preset and output writer share ordered IDs. | Move a page group, export selected PDF and PNGs. Open each output, compare order and visible layers, then exercise collision/cancel without losing prior results. |
| 04 · Hand off editable text and reader copies | E3, C4–C5. Same selection and preview shell; DOCX, JPEG and CBZ writers each implement the selected contract. | Change a DOCX paragraph in a real editor, inspect JPEG size/quality at two settings and read the CBZ in order. Record separate recipient evidence for each. |

This downstream excerpt illustrates the direction and publishing cards. [Authoring](authoring.md) details the seven upstream and cross-role work packages, from ingestion through revision and release. A real product uses one canonical task index and expands all its own accepted modules before claiming completion. The full template carries architecture, security, localization, lifecycle, MCP and release contracts.
## Capability coverage

| Capability | Actor and input | Operations and state | Surface or interface | Downstream handoff | Task and proof |
|---|---|---|---|---|---|
| Intake and script adaptation | Writer receives versioned manuscript and cast art | Inspect import, map structure, cite an original span, split/merge beats, assign a speaker and revise L042 | [Writer's room](script.webp#source-and-adaptation) | Versioned beat and line references sent to the storyboard artist; reimport identifies affected links | Authoring work packages in [the contract](authoring.md); reopen the source, show old and new revisions and verify unaffected beats |
| Apply a scene recipe | Artist receives SC08, beats, cast, prop and speaking line | Filter multi-shot recipes, bind slots, preview insert versus replacement and undo the group | [Staging library](staging.webp#bindings) | Individually editable shot drafts with explicit links and slots | Reuse case in the authoring contract; inspect inserted order, IDs, line assignment and preserved surrounding shots |
| Construct a dynamic page | Artist receives shots, poses, phrase assignments and a page | Split or drag a diagonal edge, keep a gutter, choose a camera and actor pose, place each phrase and set reading order independently | [Storyboard desk](board.webp#geometry) | Linked polygon panel, rough art, chosen cast pose and provisional balloons go to direction and lettering | Geometry and placement cases; undo edge drag, reopen and compare shape, pose and line ownership |
| Character and camera continuity | Director receives the assigned cast, rough and page geometry | Choose compatible reference, adjust pose and shot framing, inspect preview and queue a new art take | [Director](workspace.webp#inspector) and [Pose library](board.webp#pose-library) | Take binds source revision and target layer | Compare selected character, pose, scope and revision before applying generated art |
| Fit dialogue without obscuring action | Letterer receives speaker L042, BL02 and target frame | Select or reshape balloon, move curved tail to speaker, split or link flows, measure overflow, review order | [Lettering workspace](lettering.webp#balloon) | Reversible vector lettering linked to the canonical line for final proof | Change upstream words and demonstrate overflow, correction, editability and preserved approved art |
| Review and recover one take | Reviewer receives v03, v04 and revision metadata | Compare at matched viewport, apply to editable target only, reject, restore or request revision | [Comparison dock](takes.webp#compare) | Accepted Inks asset and feedback to its owner; lettering stays separate | E2; stale and locked targets preserve the accepted composition |
| Produce a recipient-ready result | Editor, letterer or reader receives ordered selected pages | Choose format, content layers, range and quality; inspect naming, preflight, cancel or retry | [Delivery workspace](delivery.webp#presets) | Reader-ready document, editable dialogue manuscript or ordered art files | E3 and per-format acceptance in File exchange |

**Image-to-spec corrections for the authoring views.** Never treat an image model's incidental labels as the domain schema. The staging before/after strip repeats an old shot ID; newly inserted shots need fresh stable IDs, and applying a recipe once must never duplicate an existing line. The close-up in the Lettering concept differs from the pose crop on the Board concept; a production implementation uses the same page revision, image transform and panel polygon in both. L043 is marked unplaced, so it may appear as a *planned* next line but must not be reported as a placed balloon. The font named by the concept is illustrative; ship a licensed fallback and test glyph coverage. Current source revision, OCR availability, read-only import status and a recorded approval must come from application state.

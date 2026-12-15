# Product specification — Alex-Kuu Bioimage Agent Studio

Design handoff: v1
Status: READY
Surface: graphical
Interaction model: workstation
Workspace concept: design/workspace_overview_v1.png
Panel concepts: design/panel_home_wizard_v2.png|design/panel_experiment_stats_v2.png|design/panel_training_v2.png|design/panel_segmentation_v1.png|design/panel_agent_mcp_v1.png|design/panel_runs_evaluation_v1.png|design/panel_batch_deploy_v1.png
File exchange: applicable

Bioimage Agent Studio is a small, public, reproducible demonstration project.
It segments cells or nuclei in open microscopy images from the Image Data
Resource (IDR) and the BioImage Model Zoo (bioimage.io), measures the objects,
lets an LLM host run the whole analysis from a natural-language request through
a product MCP server, and shows every image, label, measurement, run, job and
agent call in a dense browser-based workstation. It ships as a Python package
with a TypeScript web client, a Docker image and a GitHub Actions pipeline.
Results also open in napari, Fiji and spreadsheet tools.

Origin legend: **explicit** = stated by the owner (brief of 2026-12-09, the
design request of the same day: "a complex, meticulously detailed interface
like Alex-Kuu Molecular Research Studio, not oversized", and the usability
decision of the same day: keep the design, move engineering panels into their
own tabs, put simpler scientist tabs and project management first, and add a
quick-analysis wizard, experiments with groups and statistics with microscope
format import, and model training with active learning, a model registry and
an object classifier); **inferred** = an
engineering decision derived from the brief and the target audience;
**hypothesis** = a claim that a named task must prove. Identifiers of external
datasets and models are inferred from public documentation and are re-verified
(reachability, licence, checksum) when the owning card is activated.

## Product definition and improvement targets

**Brief (explicit).** "A small public demo project in Python: napari or Cellpose
segmentation on open data from bioimage.io or IDR. Add an MCP server or agent
that runs the analysis from a natural-language request, a Docker image and CI."
Follow-up (explicit): design the future interface and panels with Codex Image;
the program must look complex and meticulously detailed like the owner's
Molecular Research Studio, with small, dense elements.

The project is a portfolio piece for an AI-engineering role at a research
institute. It must demonstrate, on real biological data, complete AI-enabled
systems from infrastructure to user-facing tool, LLM and agentic integration,
containers, CI/CD, GPU-aware execution, observability, reproducibility, FAIR
outputs and clear documentation.

**Users and environment (inferred).**

1. *Bench or imaging scientist*: brings a folder of own microscope files
   (Zeiss `.czi`, Nikon `.nd2`, Leica `.lif`, Olympus `.oir`/`.vsi`, TIFF) from
   an experiment with conditions and replicates, often a multiwell plate, and
   asks questions such as "does Drug A reduce the fraction of Ki-67-positive
   nuclei?". Is not an image-analysis or programming expert. Expects the
   software to detect channels and settings, run the analysis, flag doubtful
   results, compute statistics at the right unit of analysis and produce
   figures and a Methods paragraph. Works in the Studio's scientist tabs or asks
   the Assistant; occasionally opens labels in napari or Fiji and tables in
   Excel, R or Prism. Sessions of 10–60 minutes; a project lasts weeks.
2. *Research software or AI engineer*: maintains the service, compares engines
   and models, evaluates against ground truth, runs batches on a GPU
   workstation, Kubernetes or an HPC node, reads CI results. Uses the Studio,
   CLI, Docker, CI and MLflow. Sessions of hours.
3. *Reviewer or hiring panel*: reads the README, runs one Docker command, opens
   the Studio at `http://127.0.0.1:8765`, inspects the CI artifacts and the
   recorded MCP transcript. 10–15 minutes; must succeed without a GPU and
   without an API key.

**Product class and deployment.** Analysis workstation with a browser user
interface served by a local Python process, plus a CLI, a product MCP server
and an OCI container. The same process serves the UI, the REST/WebSocket API
and the MCP streamable-HTTP endpoint. Supported platforms: Windows 10/11 x64
(native venv, BAT launchers), Linux x86-64 (container, CI); macOS best effort.
Browsers: current Chrome, Edge and Firefox. GPU: optional CUDA profile; CPU is
the reference path and the CI path.

**Mature workflow (scientist).** Create a project, drop the experiment folder,
let the Studio detect format, plate layout, channels and their roles, best
focus and object size, pick an analysis preset, try it on three images, run
the whole experiment, review only the flagged wells and objects, assign
conditions and replicates, read statistics computed per well, export figures,
tables and the Methods paragraph. When the pretrained model is not good enough,
correct a few images, press Teach the model, compare the candidate with the
current model and promote it; train a small object classifier
(negative/positive/mitotic) by clicking examples. A watched folder processes
new microscope output automatically.

**Mature workflow (engineer).** Browse open images (IDR study, dataset, local
folder or OME-Zarr URL), inspect dimensions and channels, choose a plane,
segment with
Cellpose, a pinned bioimage.io model or the baseline engine, measure objects in
physical units, review the overlay and QC findings, correct labels manually or
adjust parameters and re-run as a linked child run, compare runs, evaluate
against ground truth, batch a dataset, ask questions in natural language,
export labels and tables for napari, Fiji and statistics, and keep a provenance
manifest that lets anyone reproduce the result on another machine.

**First useful release (task_0002).** The Overview workspace on one 2D plane
from one IDR OME-Zarr image or a local TIFF, segmented by Cellpose on CPU,
measured and saved as a run; the same operations reachable from the CLI and the
product MCP; the whole application packaged in a CPU Docker image.

**Working set and limits (inferred; hypothesis where marked).**

| Quantity | Limit in v1 | Reason |
|---|---|---|
| 2D plane analysed | ≤ 4096 × 4096 px, ≤ 64 MiB as float32 | Fits CPU RAM of CI runners (7 GiB) with Cellpose overhead |
| Viewer source | Any OME-Zarr pyramid; tiles streamed per level | Viewer never loads a full L0 plane larger than the analysed plane |
| Objects per run | ≤ 50 000 | Measurement table virtualised; overlay drawn from label tiles |
| 3D stack (task_0007) | ≤ 64 × 2048 × 2048 px | Single 24 GiB GPU; hypothesis |
| Remote download per run | ≤ 256 MiB | Protects CI and the IDR service |
| Batch size (task_0007) | ≤ 200 images per batch | Demo scale; queue bound documented |
| Concurrent jobs | 1 running, ≤ 8 queued per server | One GPU/CPU compute owner |
| CPU latency, 1024 × 1024 nuclei plane | ≤ 60 s on a 4-core CI runner | Hypothesis, measured in task_0002 |
| GPU latency, same plane | ≤ 5 s on an RTX 3090 | Hypothesis, measured in task_0008 |
| UI first visible content | ≤ 2 s after readiness on localhost | Hypothesis, measured in task_0002 |
| Run history kept | Unbounded on disk; prune by age from the UI or CLI | Local-first, user-owned |

**Comparators.** Desk review on 2026-12-09 of public documentation and papers;
none of these tools was exercised for this document, so each friction claim is
a hypothesis that the named proof checks on the same fixture.

| User job and comparator/source | Observed strength or friction | Product decision and reason | Target, fixture, method and proof owner |
|---|---|---|---|
| Segment nuclei in one image — Cellpose GUI and API (cellpose.readthedocs.io) | Strong generalist models and human-in-the-loop correction; the GUI works per image and parameters are not written to a portable provenance record | Reuse Cellpose as the default engine; record every parameter, model identity and package version in a run manifest; keep correction as child runs | From a natural-language request to a measured table in one host turn with at most 6 tool calls on fixture F1; the manifest alone re-creates identical labels; proof task_0002 |
| View and correct labels — napari with a Cellpose plugin (napari.org) | Excellent layered viewer and label editing; analysis state lives in the GUI session | Keep napari as a downstream consumer; one action opens a run with named image, labels and points layers; in-browser correction covers quick fixes | "Open in napari" opens F1 with three named layers and correct scale; edited labels re-import as a child run; proof task_0006 |
| Run a published model — BioImage Model Zoo and bioimageio.core (bioimage.io) | Standard model description (RDF), test inputs and outputs, multiple weight formats | Second engine loads a pinned RDF and validates it with its own test tensors before use; the engine card shows the self-test result | The pinned model reproduces its packaged test output within tolerance; proof task_0004 |
| Batch measurement — CellProfiler (cellprofiler.org) | Mature batch pipelines and per-object measurements; pipelines are authored in a GUI and are not callable by an LLM | Bounded batch job with per-item thumbnails and status, partial-failure report and stable measurement column names | 20-image IDR batch with one broken item finishes with 19 results and one structured error; proof task_0007 |
| Ask questions in natural language — BioImage.IO Chatbot (Lei et al., 2024, inferred from the literature) | Natural-language access to documentation and community tools | Focus on reproducible execution: every number the agent reports is traceable to a run ID and a CSV filter, and every tool call is inspectable with its bytes | Each numeric claim in the transcript cites run_id and filter; an independent pandas script reproduces it; proof task_0002 and task_0009 |
| Per-condition analysis of a plate — CellProfiler + CellProfiler Analyst, Harmony/Columbus (vendor HCS software) | Mature plate workflows; statistics are usually exported to R or Prism, and cell-level p-values (pseudoreplication) are a common error | Experiment tab aggregates per well, tests conditions with well as the unit of analysis, shows effect sizes and writes the Methods and statistics text | On the demo plate the per-well Kruskal–Wallis + Dunn (Holm) result equals an independent scipy/scikit-posthocs script; proof task_0014 |
| Fine-tune a segmentation model — Cellpose 2.0 human-in-the-loop training (Pachitariu and Stringer, 2022) | Few corrected images can adapt a generalist model; training is a separate expert step with manual data handling | Corrections saved in the Segmentation tab become training data automatically; Teach the model splits, trains, compares on held-out images and gates promotion | Candidate beats the current model on held-out corrected images of fixture F4 by the frozen margin; proof task_0015 |
| Object classification by examples — QuPath object classifier, ilastik object classification | Fast click-to-train classifiers on object features | Classifier on measurement features with a few clicked examples per class, confusion matrix and per-condition fractions | Accuracy on a held-out labelled subset ≥ the frozen threshold; proof task_0015 |
| Inspect experiments — MLflow UI (mlflow.org) | Mature run comparison for ML metrics | Log to MLflow optionally, but show lineage, manifest diff and segmentation-specific metrics inside the Studio | Lineage, manifest diff and F1-vs-IoU chart for F3 in one screen; proof task_0005 |

## User journeys, modules and domain objects

### Domain objects

- **ImageRef**: `idr:<image_id>`, `zarr:<https URL>` on an allow-listed host,
  or `file:<path>` inside the configured data root. Resolved metadata: axes,
  shape per resolution level, channels with names and colours, physical pixel
  size and unit, source licence string when available.
- **PlaneSelection**: `t`, `c` (one channel, or nuclear and cytoplasm pair),
  `z` or `z: max-projection`, analysis `level`; validated against ImageRef.
- **SegmentationParams**: engine (`cellpose`, `bioimageio`, `baseline`),
  model identity, diameter (px or µm), flow and probability thresholds,
  minimum size, normalisation percentiles, tile size and overlap, device.
- **Run**: immutable record `run_<UTC timestamp>_<8 hex>`: inputs, params,
  engine and package versions, input array SHA-256, timings per stage, status
  (`queued`, `running`, `succeeded`, `failed`, `cancelled`), artifacts with
  SHA-256, optional `parent_run` and `edit_source` (`parameters`,
  `manual-edit`, `engine-change`).
- **Job**: in-process execution handle for a Run or a Batch: progress stage
  (`fetch`, `normalize`, `segment`, `postprocess`, `measure`, `write`), cancel
  flag, idempotency key, owner client.
- **Object**: one label with its measurement row and QC flags
  (`over_split_candidate`, `under_merge_candidate`, `border`, `tiny`,
  `low_contrast`).
- **Project** (task_0013, task_0014): name, data folders, experiments, default
  preset, watched folder, revision counter; stored as
  `projects/<id>/project.json` with an expected-revision check on every write.
- **Experiment**: plate or slide layout, wells and fields, conditions
  (compound, concentration, unit), replicates (plates or dates), exclusions with
  reason; linked image sets and runs.
- **AnalysisPreset**: named, versioned recipe (`count-nuclei`,
  `marker-positive`, `nuclear-intensity`, `cell-ring`, `colocalization`,
  `custom`) mapping channel roles to steps, parameters and output columns.
- **DetectionReport**: auto-detected format, plate, fields, Z, channel roles
  with confidence, pixel size, best-focus plane per field, estimated diameter,
  warnings; the user confirms or overrides each item.
- **StatsResult**: per-well aggregates, test family, comparisons, effect
  sizes, adjusted p-values, curve fits, assumptions and unit of analysis.
- **ModelVersion** (task_0015): registry entry with base model, training-set
  hash, hyperparameters, metrics on the validation set, status
  (`candidate`, `production`, `archived`), lineage to runs it produced.
- **TrainingSet**: corrected images and their split (by image, fixed seed).
- **ClassifierVersion**: classes, example objects, feature list, model file
  in the `skops` format (no pickle), metrics.
- **AgentSession** (task_0009): conversation turns and the tool calls they
  caused, with request and response bytes and latency.
- **McpClientSession**: connected MCP client, transport, access level, calls.

### Modules and inward dependencies

```
web client (TypeScript) ──HTTP/WS──► api (FastAPI routes, WS events)
cli, mcp_server, api  ──►  app (composition root, operations, event bus)
app  ──►  jobs, store, sources, engines, measure, qc, tracking, agent (ports)
sources, engines, measure, qc, store, tracking  ──►  domain (types, schemas, errors)
```

| Module | Product role | Inputs → outputs | Failures and recovery |
|---|---|---|---|
| `domain` | Types, schema versions, error codes, ports | — | Pure, no I/O |
| `sources.idr` | Resolve IDR image and dataset IDs to public OME-Zarr URLs; read planes and tiles lazily (`zarr` + `fsspec` HTTP) | ImageRef → metadata, arrays, tiles | `SOURCE_UNREACHABLE` with retry; outside allow-list → `SOURCE_FORBIDDEN`; oversize → `INPUT_TOO_LARGE` |
| `sources.local` | Read TIFF, OME-TIFF, PNG, OME-Zarr under `BIA_DATA_ROOT` | path → metadata, arrays | Path escape → `SOURCE_FORBIDDEN`; unreadable → `SOURCE_INVALID` |
| `engines.baseline` | Deterministic Otsu + distance-transform watershed; offline CI engine and quality floor | array, params → labels | Never downloads weights |
| `engines.cellpose` | Cellpose `>=3.1,<4` with the `nuclei` model; weights cached and baked into the image | array, params → labels | Missing weights offline → `MODEL_UNAVAILABLE`; CUDA error → CPU retry recorded |
| `engines.bioimageio` (task_0004) | Pinned bioimage.io RDF with pre/post-processing and self-test | RDF ID + version → labels | Self-test failure → `MODEL_INVALID` |
| `measure` | `regionprops_table` with physical units | labels, intensity, pixel size → table | Missing pixel size → µm columns empty, flagged |
| `qc` | Rule-based object flags and suggested actions | labels, table, params → findings | Pure computation |
| `store` | Filesystem run store under `BIA_RUNS_DIR`; atomic write (`.partial` → rename); manifest schema `bia.run/1` | Run → directory | `.partial` swept on start |
| `jobs` | One compute worker, bounded queue, cancellation at stage boundaries, idempotency map, progress events | requests → status events | Queue full → `BUSY` with retry-after |
| `tracking` (task_0005) | Optional MLflow file-store logging | Run → MLflow run | Disabled unless `BIA_MLFLOW_URI` is set |
| `sources.microscope` (task_0014) | Vendor formats through `bioio` with native readers (`bioio-czi`, `bioio-nd2`, `bioio-lif`) and `bioio-bioformats` as the fallback for `.oir`/`.vsi`; plate and well metadata where the format carries it | files → ImageRefs, metadata | Unsupported file → listed with reason, the rest continue; Java missing for Bio-Formats → explicit `READER_UNAVAILABLE` with install hint |
| `projects` (task_0013, task_0014) | Project and experiment documents with revisions | commands → project.json revisions | Stale revision → `REVISION_CONFLICT` with the current revision |
| `autodetect` (task_0013) | Channel-role inference from names and dyes (DAPI, Hoechst, H2B → nuclei), best-focus plane by a variance-of-Laplacian score, diameter estimate with Cellpose's size model, out-of-focus wells | metadata, sample planes → DetectionReport | Low confidence → item marked "please confirm" |
| `presets` (task_0013) | Analysis recipes and their output columns | DetectionReport, preset → job plan | Missing channel role → preset disabled with reason |
| `watch` (task_0013) | Watched folder with settle time; new complete files enter the project queue | filesystem events → jobs | Partial file still growing → waits; unreadable → listed |
| `stats` (task_0014) | Per-well aggregation, Kruskal–Wallis + Dunn (Holm) by default, Welch ANOVA + Games–Howell option, Cliff's delta, four-parameter dose–response fit with confidence interval (scipy, scikit-posthocs) | per-object table, layout → StatsResult | Fewer than 3 wells per condition → test refused with reason; descriptive statistics only |
| `report` (task_0013, task_0014) | Figures (matplotlib SVG/PNG 300 dpi), HTML report, PDF via the browser print engine, Methods and statistics paragraph generated from manifests and StatsResult | results → report files | Missing pixel size → text states pixel units |
| `training` (task_0015) | Cellpose fine-tuning from the production model on the TrainingSet; GPU job through `jobs`; optional dispatch to the cluster targets of task_0008 | TrainingSet → candidate ModelVersion | No GPU → CPU training allowed with time estimate or "send to cluster" |
| `active` (task_0015) | Uncertainty ranking: low mean cell probability, flow error, disagreement between production and candidate or baseline, size outliers | runs → ranked suggestions | — |
| `registry` (task_0015) | Model versions, promotion gate, rollback, export as a bioimage.io package with `bioimageio.spec` | ModelVersion → registry state, zip | Promotion refused when the gate fails; export validated by `bioimageio.spec` |
| `classifier` (task_0015) | Object classifier (scikit-learn histogram gradient boosting) on measurement features from clicked examples | examples → ClassifierVersion, per-object class column | Fewer than 5 examples per class → training refused with reason |
| `agent` (task_0009) | Built-in tool-use loop for the Studio conversation; uses the MCP tool schemas; provider and model from configuration | prompt → tool calls → answer | No key → conversation input disabled with reason |
| `app` | Composition root and the only state owner for runs, jobs, sessions and selection-independent data; publishes domain events | — | Converts errors to `BiaError(code, message, field, recovery)` |
| `api` | REST for reads and commands, WebSocket `/events` for job progress, run creation, MCP call log | HTTP → app | 4xx carry `BiaError` JSON |
| `mcp_server` | Official `mcp` Python SDK; streamable HTTP mounted at `/mcp` in the server process; `bia mcp --transport stdio` proxies to a running server or starts an embedded `App` when none runs | MCP → app | SDK tool-error signal with `BiaError` payload |
| `cli` | `bia` command | argv → app | Exit codes 0 ok, 2 usage, 3 input, 4 engine, 5 busy/cancelled |
| `web` | TypeScript + React + Vite client; Viv (deck.gl) for OME-Zarr image and label layers; Apache ECharts for charts; TanStack Table (virtualised) for tables; i18next with English and Russian catalogs | API → screens | Keeps last complete result visible during reloads and errors |

**State ownership.** The server process owns the `App`: run store (durable,
append-only), project store (`projects/`, revisioned JSON documents, the only
mutable domain state), model registry (`models/`, append-only versions plus a
revisioned `registry.json` for status), job manager, MCP session registry and
event bus. The UI, the
REST API, the MCP endpoint and the stdio proxy all call the same `App`
operations, so a run started by an agent appears in the Studio within one
event. The web client owns only presentation state: active tab, viewer zoom and
pan, layer visibility, current object selection, table sort and filters,
splitter positions, locale. Presentation state persists in browser local
storage per user; domain state never lives in the client. A standalone CLI
invocation without a server creates its own `App` and writes new run IDs into
the same store; the server picks the runs up by watching the store directory.

### Journeys

**J1 — Natural-language analysis from an MCP host (scientist).** Entry: the
user connects Claude Code or Claude Desktop to `run-mcp.bat` or to
`docker run -i --rm -v bia-runs:/runs ghcr.io/<owner>/bioimage-agent:cpu mcp`
and asks "How many nuclei larger than 30 µm² are in IDR image 6001240?". The
host calls `overview` → `inspect_image` → `segment` → `job` (wait) →
`measurements` (filter `area_um2 > 30`) and answers with the count, run ID and
overlay link. While this happens the Studio, if open, shows the new job in the
queue, the calls in the Agent / MCP tab and the finished run in the Overview.
Alternate: no physical pixel size → `UNITS_UNAVAILABLE`, recovery "use
area_px or set pixel size". Output: run directory and traceable answer.

**J2 — Interactive analysis in the Studio (scientist).** Entry: Overview of the
last image or the IDR browser. The user selects plane Z 84 of 168 and the
Nuclei channel in the Plane & channel strip, presses Run in the Segmentation
tab with default parameters, watches the job progress, inspects the overlay,
clicks object #217 to see its properties and highlighted table row, filters the
table by area and exports CSV. Exception: network failure during `fetch` → job
fails with `SOURCE_UNREACHABLE`; the job row offers Retry; the previous run
remains displayed and marked as the last complete result.

**J3 — Correct and revise (scientist).** The QC findings list "Over-split
cluster (3 labels) #88–#90". The user either merges the three labels with the
Merge tool (undoable), then saves the edit as a child run (`manual-edit`), or
changes diameter 17 → 25 and runs as a child of the current run. The Compare
runs view shows parent and child with split, flicker and difference modes. The
parent stays unchanged; the lineage graph gains a node.

**J4 — Evaluate and compare (engineer).** In Runs & Provenance the engineer
selects two runs, reads the manifest diff, runs `reproduce` to prove identical
labels, then opens Evaluation with fixture F3 to compare Baseline, Cellpose and
the bioimage.io model by F1 vs IoU; optionally logs to MLflow.

**J5 — Batch a dataset (engineer).** In Batch the engineer selects the IDR
dataset, starts a batch with an idempotency key, watches the thumbnail grid,
cancels at the next item, resumes missing items, and exports the batch summary.
Highest-cost failure: the server stops mid-batch; after restart the batch shows
completed items as finished runs and offers Resume missing.

**J6 — Review in napari (scientist).** "Open in napari" launches napari with
image, labels and centroid layers at physical scale; edited labels saved from
napari are re-imported as a child run.

**J7 — Quick analysis from a folder (scientist, Home).** Entry: Home tab,
new project. The scientist drops `D:\Microscopy\2026-12-08_HeLa_DrugA\`
(96 `.czi` files). The Studio shows the DetectionReport: Zeiss CZI, 96-well
plate, 4 fields per well, Z 12 with the best-focus plane chosen, DAPI → nuclei,
Ki-67 AF488 → marker, Phalloidin AF647 → cytoplasm, 0.325 µm/px, diameter
31 px, warning "3 wells out of focus will be flagged". The scientist confirms,
picks the preset "% marker-positive cells", presses Try on 3 images, looks at
the result, then Analyze whole experiment. Results summary and the auto report
appear on Home when the batch finishes. Alternate: a channel role has low
confidence → the step stays amber until the scientist picks the role; an
unsupported file → listed and skipped. Output: runs per field, per-well table,
report, Methods text.

**J8 — Experiment statistics (scientist, Experiment).** The scientist imports
the plate layout CSV or paints conditions on the plate map (DMSO, Drug A 0.1,
1, 10 µM, Staurosporine control), sets 3 replicate plates, excludes flagged
wells with a reason, and reads violin plots, % positive with significance,
the Drug A dose–response with IC50 and the statistics table computed per well.
Exports figures (SVG, PNG 300 dpi), per-well CSV, a tidy table for R or Prism
and the Methods and statistics paragraph. Alternate: fewer than 3 wells in a
condition → test refused with reason, descriptive statistics shown.

**J9 — Teach the model (scientist, Training).** After correcting 14 images in
the Segmentation tab, the scientist opens Training: corrections are already
listed as training data with a train/validation split. Teach the model starts
a GPU job (loss curves, ETA). The comparison shows the candidate against the
production model on validation images with per-image deltas; the promotion
gate passes; Promote makes it production and new runs record the new model
version. Active learning lists the next images to correct. Rollback restores
the previous version. Alternate: the candidate is worse on any validation
image by more than the tolerance → Promote disabled with the reason and the
image link.

**J10 — Classify objects (scientist, Training).** The scientist clicks 5 or
more example nuclei per class (Ki-67 negative, Ki-67 positive, Mitotic), trains
the classifier, checks the confusion matrix on held-out examples and applies
it; the class column appears in Measurements and the Experiment fractions.

**Saving and reopening.** Every finished run is on disk. After a restart the
Studio reopens the last image, run, tab, viewer position and layer settings;
unfinished jobs are shown as `cancelled (server restart)` with Retry.

## Capability coverage

| Capability | Actor and input | Operations and state | Surface or interface | Downstream handoff | Task and proof |
|---|---|---|---|---|---|
| Create a project and quick-analyse a folder | Scientist; folder of microscope files | Project created; DetectionReport with confirm/override per item; preset choice; trial on 3 images; experiment batch; results summary | [Home: Quick analysis stepper, drop zone, Auto-detection, presets](design/panel_home_wizard_v2.png#quick-analysis); CLI `bia quick FOLDER --preset marker-positive` | Experiment tab, report | task_0013; J7 on fixture F5 |
| Watch a microscope output folder | Scientist or facility; folder path | New complete files queued with the project preset; status list | [Home: Watch folder panel](design/panel_home_wizard_v2.png#watch-folder); CLI `bia watch` | Runs, experiment results | task_0013; a file copied into the folder is analysed without user action |
| Generate the report and Methods text | Scientist; finished experiment | Figures, HTML/PDF report, Methods paragraph from manifests | [Home: Auto report](design/panel_home_wizard_v2.png#auto-report) | Manuscript, lab notebook | task_0013; text names model version, parameters and test used |
| Import microscope formats | Scientist; `.czi`, `.nd2`, `.lif`, `.oir`, `.vsi`, TIFF | Reader selection, metadata extraction, plate and well mapping | [Experiment: Import panel](design/panel_experiment_stats_v2.png#import); MCP `find_images` with `folder` | ImageRefs for analysis | task_0014; one sample per format opens with correct channels and pixel size |
| Define plate layout and conditions | Scientist; plate map or layout CSV | Paint or import conditions, replicates, exclusions with reason; revisioned project document | [Experiment: Plate layout, Conditions & groups](design/panel_experiment_stats_v2.png#plate-layout) | Statistics | task_0014; stale revision rejected |
| Compare conditions statistically | Scientist; experiment with results | Per-well aggregation, tests, effect sizes, dose–response fit, per-well heatmap, QC | [Experiment: Results by condition, Statistics, Per-well heatmap](design/panel_experiment_stats_v2.png#statistics); MCP `experiment_stats` | Figures, tidy tables, Methods and statistics text | task_0014; parity with an independent scipy script |
| Teach the segmentation model | Scientist; corrected images | TrainingSet from corrections, GPU fine-tuning job, comparison, gated promotion, rollback | [Training: Teach the model, Training data, Training run, Compare](design/panel_training_v2.png#teach); CLI `bia train`; `train.bat` | Model registry; later runs | task_0015; J9 on fixture F4 |
| Choose what to annotate next | Scientist; production model and runs | Uncertainty ranking with reasons; open in correction | [Training: Active learning](design/panel_training_v2.png#active-learning) | Segmentation correction | task_0015 |
| Manage model versions | Scientist or engineer; registry | Promote, reject, roll back, export bioimage.io package, lineage | [Training: Model registry, Model lineage](design/panel_training_v2.png#registry) | bioimage.io community, other labs | task_0015; exported package validates with `bioimageio.spec` |
| Classify objects by examples | Scientist; clicked examples | Feature-based classifier, confusion matrix, apply to runs | [Training: Object classifier](design/panel_training_v2.png#classifier) | Class column in Measurements and Experiment | task_0015; J10 |
| Discover scope and next step | Scientist or LLM host on start; no input | Reads engines, cached models, allow-list, last 20 runs; read-only | [Overview top bar and run summary](design/workspace_overview_v1.png); MCP `overview`; CLI `bia overview` | Host or user picks the next image operation | task_0002; cold MCP transcript with byte counts and the Overview showing the same run list |
| Browse and select images | Scientist; IDR study and dataset or local folder | Tree navigation, metadata read, thumbnail, selection becomes the current ImageRef | [IDR browser and OME-Zarr metadata](design/panel_batch_deploy_v1.png#idr-browser); MCP `find_images`; CLI `bia find` | ImageRef for inspect, segment and batch | task_0002 for single IDs and local folders; task_0007 for the tree with paging |
| View image, plane and channels | Scientist; ImageRef | Tile streaming per pyramid level; T, C, Z sliders; level choice; histogram with percentile clip; layer toggles and opacity | [Viewer and Plane & channel strip](design/workspace_overview_v1.png#viewer); MCP `inspect_image`; CLI `bia inspect` | PlaneSelection for segmentation | task_0002; F1 metadata equals the IDR viewer; screenshot compared with the concept |
| Segment a plane | Scientist in the Studio, host via MCP, engineer via CLI; ImageRef, PlaneSelection, parameters | Job with stages; immutable Run; cancellable; progress events | [Engine & model and Parameters](design/panel_segmentation_v1.png#parameters); MCP `segment` and `job`; CLI `bia segment` | Run with labels, table, overlay, manifest | task_0002 for Cellpose and baseline with Run button and job queue; task_0011 for the full parameter panel |
| Inspect objects and measurements | Scientist; run and object selection | Click object highlights row and inspector; table sort, filter, column choice; histogram and scatter linked to selection | [Inspector, Measurements, charts and KPI](design/workspace_overview_v1.png#measurements); MCP `measurements`; CLI `bia show` | Numbers in answers; CSV in Excel, R, pandas | task_0002 for table, inspector and KPI; task_0012 for the full Measurements tab |
| Review QC findings | Scientist; run | Rule-based flags with suggested actions; selecting a finding zooms the viewer | [QC findings](design/panel_segmentation_v1.png#qc) | Correction or re-run | task_0011 |
| Correct labels manually | Scientist; run and selected labels | Brush, eraser, fill, merge, split, polygon, pick label; undo history; save as child run | [Manual correction and Undo history](design/panel_segmentation_v1.png#manual-correction) | Child run `manual-edit` with re-measured table | task_0011; undo and redo across 8 steps and saved child run |
| Revise and compare runs | Scientist; parent run and changed parameters | New child run; parent untouched; split, flicker, difference and contour modes; matched-object statistics | [Compare runs](design/panel_segmentation_v1.png#compare); MCP `segment` with `parent_run` | Lineage and evaluation | task_0002 for the parent link; task_0011 for the compare view |
| Trace provenance and reproduce | Engineer; run IDs | Run history table, lineage graph, manifest diff, reproduce with hash comparison, environment table | [Run history, Lineage, Manifest diff, Reproducibility](design/panel_runs_evaluation_v1.png#lineage); CLI `bia reproduce` | FAIR record; reviewers | task_0002 for manifest and reproduce; task_0005 for the screen |
| Evaluate against ground truth | Engineer; runs and fixture F3 | F1 and AP at IoU thresholds, per-image heatmap, error overlay, frozen thresholds, MLflow logging | [Evaluation vs ground truth and MLflow](design/panel_runs_evaluation_v1.png#evaluation); MCP `compare_runs`; CLI `bia eval` | MLflow, CI summary, README table | task_0005 |
| Run a bioimage.io model | Engineer; pinned RDF ID and version | Download, checksum, self-test, then segment | [Engine card bioimage.io](design/panel_segmentation_v1.png#engine); CLI `bia models pull` | Same run artifacts | task_0004 |
| Ask the built-in agent | Scientist; question typed in the Studio | Conversation turns, tool-call cards with bytes, answer with citations, follow-up that creates a child run | [Conversation](design/panel_agent_mcp_v1.png#conversation) | Runs and answers | task_0009 |
| Monitor MCP traffic and limits | Engineer; connected clients | Tool-call inspector with request and response JSON, cold-start receipt, clients, errors with recovery, security limits, byte budget chart, transcript export | [Tool call inspector, Cold start receipt, Clients, Errors, Security](design/panel_agent_mcp_v1.png#inspector) | Evidence files for the portfolio | task_0002 for the call log feed; task_0009 for the full tab |
| Batch a dataset | Engineer or host; IDR dataset, params, idempotency key | Batch job with per-item status, cancel, resume, summary and charts | [Batch run and Batch summary](design/panel_batch_deploy_v1.png#batch); MCP `segment_batch`; CLI `bia batch` | Per-image runs and summary CSV | task_0007 |
| Review in napari | Scientist; run | Launch napari with layers and scale; import edited labels | ["Open in napari" header button](design/workspace_overview_v1.png#header); CLI `bia view`, `bia import-labels` | napari session; child run | task_0006 |
| Export results | Scientist; run | Download labels, CSV, overlay, manifest, OME-Zarr labels | [Exports list](design/workspace_overview_v1.png#exports) | napari, Fiji, Excel, R, pandas | task_0002 |
| Choose and watch compute targets | Engineer; target | Local GPU, Docker CPU and CUDA images, Kubernetes Job on kind, SLURM with Apptainer; telemetry, queue and run-store usage | [Compute targets, Resource telemetry, Queue, Run store](design/panel_batch_deploy_v1.png#deploy) | GHCR images, SIF, cluster jobs | task_0008; task_0002 for the CPU image and queue gauge |
| Continuous integration | Maintainer; push or pull request | Lint, tests, UI build and catalog check, Docker build, in-container CLI and MCP smoke, artifacts | [CI pipeline panel](design/panel_batch_deploy_v1.png#ci) | CI artifacts and status shown in the Studio | task_0003 |

## Workstation scenarios

| Scenario | Objects and working set | Coordinated surfaces | Edit, feedback and recovery | Acceptance |
|---|---|---|---|---|
| W1 Fix an over-split cluster | Run …8c7d on IDR 6001240 Z 84, 538 objects, QC finding #88–#90 | QC findings list, viewer, inspector, Undo history, Measurements table | Select finding → viewer zooms to the cluster; select three labels with Shift+click; Merge (M); inspector shows the merged area; Ctrl+Z restores three labels; Save as child run writes `manual-edit` | Child run has 536 objects, parent unchanged, lineage shows the edge "manual-edit 1 merge", table row for the merged label recomputed |
| W2 Tune diameter by comparison | Parent diameter 17, child diameter 25, same plane | Parameters, Compare runs, matched-object stats, area histogram | Run as child; switch Split, Flicker, Difference; legend counts added, removed, merged, split | Stats show matched, merged and split counts; area distributions overlay; both runs reopen after restart |
| W3 Answer a question with traceable numbers | Run …3fa2c19b, 412 objects | Conversation, tool-call cards, Tool call inspector, Measurements | Agent applies filter `area_um2 > 30`; the user opens the measurements call and sees the same filter in Request JSON; clicking the citation chip filters the table | Count in the answer equals the filtered table count and an independent pandas check |
| W4 Explain a regression | 12 runs over 3 images, two engines | Run history, Lineage, Manifest diff, Evaluation | Select two runs → diff highlights changed keys; reproduce proves identical labels; evaluation chart compares engines | Diff shows only changed keys; reproduce reports identical SHA-256; F1@0.5 values match the eval report JSON |
| W6 Folder to report in one session | 96 `.czi` files, 4 fields per well, 3 channels | Home stepper, Auto-detection, preset cards, Batch & Jobs progress, Results summary, Auto report | Override one channel role; Try on 3 images; cancel and restart the batch keeps finished fields | Report and Methods text produced; per-well CSV has 96 rows minus excluded wells with reasons |
| W7 Plate statistics | 5 conditions × 3 replicate plates, 3 flagged wells | Plate map, Conditions table, charts, Statistics, heatmap, QC | Paint a condition; undo; exclude a well with reason; change test family | Statistics table equals the independent script; figures exported as SVG open in Inkscape |
| W8 Teach, compare, promote, roll back | 14 corrected images (11 train, 3 validation) | Training data, Training run, Compare, Registry, Segmentation | Stop and resume training; reject a worse candidate; promote a better one; roll back | Registry status changes are revisioned; new runs record the model version; rollback restores the previous model for new runs only |
| W5 Batch with a failure and resume | 20 images in dataset idr0062A | IDR browser, Batch grid, Batch summary, Queue, Logs | One item fails with `SOURCE_UNREACHABLE`; Cancel at next item; Resume missing with the same key | 19 done, 1 failed with code, resume processes only missing items, summary CSV lists every item |

## Visual baseline, layout and behavior

**Design set v1 (2026-12-09).** Generated with the native Codex image tool
through the owner's Codex MCP Dispatcher; style references: the owner's
Molecular Research Studio concepts (`example_01.png` and the 13:17:41 concept,
imported as registry assets). Files in `docs/design/`:

| File | Content | Registry asset and SHA-256 |
|---|---|---|
| `workspace_overview_v1.png` | Overview tab, populated session on IDR 6001240, object #217 selected | asset_758b12f5…, 2e1d6364…a0d2 |
| `panel_segmentation_v1.png` | Segmentation tab: engines, parameters, compare runs, QC, manual correction, tiles, timings | asset_e95a74cb…, e450feb1…fb22 |
| `panel_agent_mcp_v1.png` | Agent / MCP tab: conversation, tool call inspector, cold start receipt, clients, errors, limits, byte budgets | asset_5d2d0a6c…, 8c6c59c1…ac1 |
| `panel_runs_evaluation_v1.png` | Runs & Provenance with Evaluation: history, lineage, manifest diff, reproducibility, metrics, MLflow | asset_8f7c841c…, 6236be4c…9ceb |
| `panel_batch_deploy_v1.png` | Batch with Deploy: IDR browser, batch grid, summary, compute targets, CI, telemetry, queue, run store, logs | asset_a3679ac1…, 656a2075…a06 |

**Design set v2 (2026-12-09), same style, references: the v1 overview plus
one v1 panel each.**

| File | Content | Registry asset and SHA-256 |
|---|---|---|
| `panel_home_wizard_v2.png` | Home: quick-analysis stepper, drop zone, auto-detection, preset cards, results summary, auto report, recent projects, watch folder, help | asset_37860b18…, 7e8c4c2f…78f7 |
| `panel_experiment_stats_v2.png` | Experiment: plate layout, conditions and import, results by condition, statistics, per-well heatmap and QC, figures, methods text, exports, sample gallery | asset_3847b0ee…, ef46c57c…ad9b |
| `panel_training_v2.png` | Training: teach-the-model stepper, training data, active learning, training run, comparison and promotion gate, model registry, object classifier, lineage, compute, log | asset_f71fd7fd…, 0ff0d74f…e466 |

**Corrections to the v2 concepts (decided).** Training: the Compare panel
shows "Candidate better on 3/3 validation images ✓" next to a −0.03 drop on
B07-3; under the frozen gate (no validation image may drop by more than
0.02) this candidate fails, so the implemented state shows "Gate failed:
B07-3 −0.03" with Promote disabled; the garbled column title reads
"Production". Experiment: Staurosporine wells read A12–H12; the % positive
values in the Experiment and Home concepts are independent illustrations and
will come from one StatsResult. Home: preset time estimates are computed per
preset from the plan, not one fixed value.

**Navigation v2 (explicit owner decision, supersedes the v1 tab row).** The
tab row has two groups. Scientist tabs, normal weight, first: **Home**
(projects and Quick analysis), **Experiment**, **Images** (the v1 Overview
workspace: viewer, inspector, plane and channel, measurements preview),
**Segmentation**, **Measurements**, **Training**, **Assistant** (the
conversation part of the v1 Agent / MCP concept). After a divider and a wrench
icon labelled "Engineering", smaller and dimmer: **Runs & Provenance**,
**Evaluation**, **Batch & Jobs**, **MCP Console** (tool call inspector, cold
start receipt, clients, errors, security and byte budgets from the v1 Agent /
MCP concept), **Deploy & CI**. A settings switch "Show engineering tabs"
(default on for the engineer profile, off for the scientist profile) hides the
second group; hidden tabs remain reachable from the command palette. Panels of
the v1 Overview concept that serve engineers move out of the Images tab: MCP
call log with byte sizes → MCP Console, provenance manifest table → Runs &
Provenance, GPU/CPU telemetry → Deploy & CI. The Images tab keeps a simple job
progress strip and the Assistant mini panel without byte sizes. v1 concepts
remain the reference for each panel's content and density; their tab rows are
superseded.

The concepts are 941 × 1671 px portrait compressions of long dashboards. The
real application is a landscape desktop web app designed at 1920 × 1080 and
2560 × 1440 (100 % and 125 % scaling), minimum 1440 × 900. Each tab is a
vertically scrollable dashboard with a sticky top bar, header and tab row, as
in the concepts. The viewer region and the right inspector are separated by a
draggable splitter (viewer minimum 560 px, inspector 300–480 px). Long tables
and logs scroll inside their panel; panel headers stay visible.

**Density (explicit "not oversized").** Base font 12 px Inter or system UI,
secondary 11 px, monospace 11 px JetBrains Mono; table row 22 px; panel header
26 px; panel padding 8 px; gutter 6 px; icon 14 px; pointer targets at least
22 × 22 px with keyboard focus rings. Palette: background #070b1a, panel
#0c1328 with 1 px border #1d3a6b, accent cyan #22d3ee, magenta #ff3ea5, amber
#ffb020, violet #8b5cf6, success #22c55e. Text contrast at least 4.5:1 for body
text against panels.

**Corrections to the concepts (decided).** The concepts are the reference for
composition, density and content; these details are corrected in the
implementation: model labels read `nuclei` (Cellpose 3) instead of `cyto2`;
the Runs concept's `omero-ml / unet` row reads `bioimage.io / unet`; the typo
`engie` in the manifest diff is a concept artefact; the Queue panel shows
"Concurrency 1 running / 8 queued" instead of "Concurrency limit 4"; run IDs,
counts and timings are illustrative until task evidence replaces them. The
Overview "Agent / MCP" mini console shows the MCP call log from any client; its
text input is present only when the built-in agent is configured (task_0009).

| Surface / concept region | User, task and selected object | Layout, navigation and visible controls | Shared state, events and consequences | Populated / alternate states and proof |
|---|---|---|---|---|
| S1 Top bar | Everyone; global status | Logo, search (Ctrl+K), status pills: engine, GPU, MCP clients; notifications | Status from `GET /status` and events | No GPU → pill "CPU only"; MCP 0 clients; screenshot in task_0002 |
| S2 Header and tabs | Current image or dataset | Title, chips (format, organism, licence, pixel size), Open in napari, Export; nine tabs | Current ImageRef owned by the client, persisted | Empty state "Choose an image" with IDR ID field and examples |
| S3 Viewer (Overview) | Scientist; plane and labels; object #217 | Image, Labels, Contours, Centroids toggles; opacity; zoom; fit; screenshot; split view; minimap; scale bar; callouts for selection and QC | Selection published to inspector, table, charts | Loading tiles shows previous tiles; failed tile shows a hatched cell with retry |
| S4 Inspector | Selected object or run | Object crop, properties, run summary | Reads run and object | No selection → run summary only |
| S5 Plane & channel | Current image | T, C, Z sliders with numeric fields, pyramid level radio list with sizes, channel chips with colours, histogram with p1 and p99 handles | Changes the viewer; segmentation uses the analysis plane | Image without Z hides the Z row |
| S6 Measurements block | Current run | 8-row preview table, area histogram, area vs intensity scatter, KPI tiles | Linked selection and filter | Run without pixel size shows px units and a warning badge |
| S7 Agent / MCP mini console, Run lineage, Provenance manifest | Current run and recent calls | Call chips with bytes, lineage mini graph, manifest key table | MCP call log events | No calls → "Connect an MCP client" help with the command |
| S8 Job queue, telemetry, Exports, Recent activity | All jobs | Job rows with stages and progress, GPU and CPU sparklines, export rows, activity log | Job events | Failed job row with code and Retry |
| S9 Segmentation tab | Current image and run | Engine cards, Parameters form, Compare runs viewer, QC findings, Manual correction, Undo history, Tile progress, Stage timings, Log | Parameter draft is client state until Run | Disabled Run with reason when no image is selected |
| S10 Agent / MCP tab | Agent sessions and MCP clients | Conversation, Tool call inspector, Cold start receipt, Connected clients, Errors & recovery, Security & limits, Byte budget chart, Transcript export | Call log from the server | No API key → conversation shows the configuration hint; inspector still works |
| S11 Runs & Provenance and Evaluation | Runs | Run history with filters, Lineage graph, Manifest diff, Reproducibility check, Environment, Evaluation charts and tables, MLflow, Object count drift, Area comparison, Exports | Run store | No ground truth → Evaluation shows how to attach F3 |
| S13 Home | Scientist; project and folder | Quick analysis stepper, drop zone with format chips and watch toggle, Auto-detection table with confirm/override, preset cards, Analyze whole experiment and Try on 3 images, Results summary, Auto report, Recent projects, Watch folder, Help with Assistant input | Project document and job events | Empty state: drop zone and two example projects (synthetic 6-well plate generated offline, BBBC013 96-well plate downloaded on demand; IDR pixel data was unreachable when this was built); unsupported files listed |
| S14 Experiment | Scientist; experiment | Plate map with paint and legend, Conditions & groups, Import, Results by condition, Statistics, Per-well heatmap, QC, Figures, Methods & stats text, Data export, Sample gallery | Project document revision; StatsResult recomputed on change | No layout → plate map in paint mode with hint; fewer than 3 wells → descriptive only |
| S15 Training | Scientist; production model and corrections | Teach-the-model stepper and auto-train toggle, Training data with split, Active learning, Training run charts, Compare with promotion gate, Model registry, Object classifier, Model lineage, Compute, Training log | Registry and job events | No corrections → hint linking to Segmentation correction; no GPU → CPU estimate and "send to cluster" |
| S12 Batch and Deploy | Dataset and targets | IDR browser, metadata, Batch grid and summary, compute targets, CI pipeline, telemetry, queue, run store, logs | Batch job events; CI status from GitHub API when a token is configured | No token → CI panel shows the last CI artifact link only |

### Control and feedback contracts

| ID / location | Label, tooltip and keyboard equivalent | Default, applicability, input validation | Command/owner and visible result | Undo, failure/recovery and verification |
|---|---|---|---|---|
| C1 S1 search | "Search images, runs, objects, IDR studies…"; Ctrl+K | Accepts IDR image ID, dataset ID, run ID prefix, object label `#217` | Client command palette → `App.find_images` or local lookup; jumps to the target | Unknown text → "No match" with examples; Playwright test |
| C2 S5 Z slider | "Z plane"; arrow keys ±1, PageUp/PageDown ±10 | Middle plane; range from metadata | Client state → viewer reload of tiles | Last tiles stay until new ones arrive; unit test for clamping |
| C3 S5 percentile handles | "Display range p1 / p99"; numeric fields | 1 and 99.8; p1 < p99 | Display only; segmentation normalisation is a separate parameter | Reset button; visual check |
| C4 S3 layer toggles | "Image", "Labels", "Contours", "Centroids"; keys 1–4 | All on except Centroids | Viewer layers | Persisted per user; Playwright test |
| C5 S3 object click | Click selects; Shift+click adds; Esc clears | — | Client selection → inspector, table row, chart highlight | Selection survives tab switch; test across Overview and Segmentation |
| C6 S9 Run segmentation | "Run segmentation"; Ctrl+Enter | Enabled when an image and plane are selected; params validated (diameter 3–300 px, thresholds −6–6 and 0–3) | `App.start_segmentation` → job row appears, progress events | Cancel button on the job row; failure shows `BiaError` with recovery; integration test |
| C7 S9 Run as child | "Run as child of …"; Ctrl+Shift+Enter | Enabled when a run is open | Same as C6 with `parent_run` | Parent unchanged; lineage updated |
| C8 S9 Merge / Split / Brush | Tool buttons; M, S, B, E keys; brush size [ and ] | Active only in Manual correction mode | Edits a client-side label draft | Undo Ctrl+Z, Redo Ctrl+Y, 50 steps; draft discarded with confirmation |
| C9 S9 Save as child run | "Save as child run (manual-edit)" | Enabled when the draft differs | `App.import_labels` → new run, re-measured | Failure keeps the draft; test round trip |
| C10 S8 job Cancel | "Cancel"; context menu | Running or queued jobs | `App.job(cancel)` → status `cancelled` at next stage boundary | No undo; retry button creates a new job |
| C11 S2 Open in napari | "Open in napari" | Enabled when napari is installed locally and the server runs on the same machine | `App.open_in_napari` launches napari | Disabled reason shown in tooltip otherwise |
| C12 S2 Export | "Export ▾" with labels, CSV, overlay, manifest, OME-Zarr labels | Current run | Download from `/runs/{id}/…` | Missing artifact disabled with reason |
| C13 S10 Transcript export | "Markdown", "JSON receipt" | Any session | Writes evidence files | Tested in task_0009 |
| C14 Language | Settings menu → "Language: English / Русский" | Browser locale, fallback English | i18next switch without reload | Persisted; English and Russian screenshots |
| C15 S13 drop zone | "Drop a folder or microscope files here"; also "Browse…" and Ctrl+O | Accepts folders and supported extensions; server-side path must be inside `BIA_DATA_ROOT` or explicitly added data folders | `App.scan_folder` → DetectionReport | Unsupported files listed with reason; nothing is copied or modified |
| C16 S13 detection overrides | Each detected item has "Change" | Channel role, plane choice, diameter, pixel size | Updates the project document revision | Undo per item; reset to detected value |
| C17 S13 Try on 3 images / Analyze whole experiment | Buttons; Ctrl+Enter for the primary | Enabled after all amber items are confirmed | `App.start_batch` with the preset | Cancel in Batch & Jobs; finished fields stay |
| C18 S13 Watch folder | Toggle and path | Off by default; settle time 30 s | `App.watch` | Stopping keeps queued items; disabled reason when the path is outside allowed folders |
| C19 S14 Paint condition | Plate map brush; Shift-drag selects a rectangle | Condition from the legend | Project document revision | Ctrl+Z; stale revision → reload prompt |
| C20 S14 Test family | "Kruskal–Wallis + Dunn (Holm)" default; "Welch ANOVA + Games–Howell" | Unit of analysis fixed to well; cell level only as descriptive | `App.experiment_stats` | Recomputed live; assumptions shown |
| C21 S15 Teach the model | Button; auto-train toggle "after N new corrections" (N = 10) | Enabled with ≥ 3 corrected images | `App.start_training` GPU job | Pause, Stop; partial checkpoint kept as `stopped` candidate |
| C22 S15 Promote / Reject / Roll back | Buttons in Compare and Registry | Promote enabled only when the gate passes | `App.set_model_status` with expected registry revision | Roll back is the undo; every change logged |
| C23 S15 Classifier examples | Click nuclei in the gallery or viewer with a class key 1–3 | ≥ 5 examples per class | `App.train_classifier` | Remove example; retrain |

## File exchange

| Data / purpose | Selected format(s) | Direction | Contract / evidence |
|---|---|---|---|
| Source images from IDR | OME-Zarr (NGFF 0.4) over HTTPS from the EMBL-EBI public endpoint | Import | One analysis plane within the size limit; viewer tiles per level; fixture F1; proof task_0002 compares shape and pixel size with the IDR viewer |
| Microscope vendor files | Zeiss CZI, Nikon ND2, Leica LIF through native `bioio` readers; Olympus OIR and VSI through `bioio-bioformats` | Import | Read-only; channels, pixel size, Z, tiles, plate and well metadata where present; fixture F5 (one public sample per format, licences recorded); proof task_0014 |
| Plate layout | CSV with columns `well,condition,compound,concentration,unit,replicate` | Import and export | Validated against the plate size; proof task_0014 |
| Per-well and tidy results | CSV per well; tidy long table (one row per well and measure) for R, Prism and pandas | Export | Proof task_0014 by reading in pandas and R |
| Figures | SVG (editable in Inkscape or Illustrator) and PNG at 300 dpi | Export | Proof task_0014 by opening the SVG in Inkscape |
| Report and Methods text | HTML and PDF report; plain-text Methods and statistics paragraph | Export | Proof task_0013 |
| Trained segmentation model | bioimage.io model package (zip with RDF, weights, test tensors) | Export | Validated with `bioimageio.spec`; reloaded by task_0004's engine; proof task_0015 |
| Object classifier | `skops` file with a JSON sidecar of classes and features | Export and import | No pickle loading of untrusted files; proof task_0015 |
| Local source images | TIFF, OME-TIFF, PNG, local OME-Zarr | Import | `tifffile` and `zarr`; OME pixel size when present, otherwise set in the UI or `--pixel-size`; fixture F2; proof task_0002 |
| Instance labels for viewers | OME-TIFF, uint16 or uint32, plane shape, pixel size in OME-XML | Export | Opens in napari and Fiji with correct scale; 0 = background; proof task_0002 and task_0006 |
| Labels inside an OME-Zarr image | OME-Zarr `labels/` group (NGFF 0.4 image-label) | Export | For local OME-Zarr inputs; napari-ome-zarr shows image and labels; proof task_0006 |
| Edited labels back into the Studio | OME-TIFF or PNG label image of the same shape | Import | Creates a child run `manual-edit`; shape and dtype validated; proof task_0006 and task_0011 |
| Per-object measurements | CSV, UTF-8, comma, header row, dot decimal, units in column names | Export | Contract `bia.measurements/1`; Excel, R `read.csv`, pandas; proof task_0002 |
| Review image | PNG, 8-bit RGB, contours on a percentile-normalised plane, longest side ≤ 1024 px | Export | Shown in MCP hosts, README and Exports; proof task_0002 |
| Provenance | JSON manifest `bia.run/1` with JSON Schema `schemas/run.schema.json` | Export | Inputs, plane, params, engine and model identity and hashes, versions, platform, timings, artifact SHA-256; `bia reproduce`; proof task_0002 |
| Evaluation report | JSON `bia.eval/1` and CSV | Export | Proof task_0005 |
| Batch summary | CSV, one row per item with status and error code | Export | Proof task_0007 |
| Agent and MCP transcripts | Markdown transcript and JSON receipt with byte counts | Export | Proof task_0002 (receipt) and task_0009 (transcript export) |
| Experiment tracking | MLflow file store | Export | Optional; proof task_0005 |
| Container distribution | OCI images on GHCR; Apptainer SIF built from them | Publish | Tags `cpu`, `cuda`, version; proof task_0003 and task_0008 |

Considered and omitted: HDF5 labels (superseded for the named viewers by
OME-TIFF and OME-Zarr), Parquet measurements (unnecessary at demo scale),
RO-Crate packaging (optional extension in task_0010).

## Outcome cards and acceptance walk-through

Segmentation is the costly step. A revision never recomputes the parent; it
creates a child run. Measurements, overlay and manifest belong to their run and
are never refreshed in place; QC findings are recomputed on read. A job
cancelled during a stage leaves only a swept `.partial`; a result arriving after
the client stopped waiting is stored and announced by an event.

| Journey / requirement | Screen and commands / artifact | Implementation task and dependency | Native action / reopened result and failure case |
|---|---|---|---|
| J1, J2; R-01..R-08, R-17, R-18 | Overview tab (S1–S8 subset), Run button, CLI, MCP six tools, Docker CPU | task_0002; this specification | Browser screenshot vs concept; labels in tifffile; CSV in pandas; cold MCP transcript; failure: forbidden host and cancelled job |
| R-09 CI | `ci.yml`, CI panel link | task_0003; task_0002 | Green run with artifacts, Overview screenshot from Playwright |
| R-10 bioimage.io | Engine card, `bia models pull` | task_0004; task_0002 | Self-test passes; tampered checksum rejected |
| J4, R-11 | Runs & Provenance and Evaluation tab, MLflow | task_0005; task_0002 | Metrics on F3; manifest diff; reproduce |
| J6, R-12 | Open in napari, import labels | task_0006; task_0002 | napari screenshot; child run |
| J5, R-13 | Batch tab and IDR browser | task_0007; task_0002 | 19/20 with one structured error; resume |
| R-14 | Deploy section, CUDA image, kind Job, Apptainer | task_0008; task_0003 | Job completes on kind; SIF runs |
| W3, R-15 | Agent / MCP tab with built-in agent | task_0009; task_0002 | Transcript export; answer equals pandas |
| R-16 | README, release | task_0010; task_0003..0006 | Publication only with the owner's approval |
| J3, W1, W2, R-19 | Segmentation tab | task_0011; task_0002 | Merge, undo, child run, compare modes |
| R-20 | Measurements tab | task_0012; task_0002 | Filter builder, column chooser, export |
| J8, W7, R-22, R-23 | Experiment tab, vendor import, statistics | task_0014; task_0002, task_0007 | Statistics parity with an independent script; SVG opens in Inkscape; stale layout revision rejected |
| J7, W6, R-21, R-24 | Home tab, quick analysis, watch folder, report | task_0013; task_0014 | Folder to report on F5 plate; file dropped into the watched folder analysed |
| J9, J10, W8, R-25, R-26 | Training tab, registry, classifier, `train.bat` | task_0015; task_0011 | Candidate promoted only through the gate; rollback; exported package validates |
| R-27 | Navigation v2 and engineering tabs | task_0002 shell; each tab card | Two tab groups; switch hides engineering tabs; palette still reaches them |

**First vertical slice (task_0002) exclusions.** No bioimage.io engine, batch,
napari launcher, GPU image, MLflow, built-in agent, manual correction, compare
view, Runs & Provenance screen, Measurements tab or 3D. Tabs without delivered
content are visible but disabled with the tooltip "Planned: task_XXXX".

## Outcome and scope

- Primary user, product promise and observable input → operation → result: a
  scientist, an engineer or an LLM host gives an open image reference and a
  question; the product segments, measures, shows and returns traceable numbers
  with a reproducible run directory.
- Required engine/data, user surfaces and representative fixture: Cellpose
  (`>=3.1,<4`, `nuclei`) and the baseline engine; the Studio, CLI and product
  MCP; fixtures F1 (IDR image 6001240, idr0062A, public OME-Zarr), F2
  (synthetic 256 × 256 nuclei image with known labels from a committed
  generator), F3 (annotated nuclei set with a licence that permits
  redistribution, chosen at task_0005 activation), F4 (a set where the
  pretrained model underperforms, with corrections, chosen at task_0015
  activation) and F5 (a public multiwell plate with conditions, for example an
  IDR high-content screen, plus one public sample per vendor format, chosen at
  task_0014 activation; the "HeLa Ki-67 drug screen" in the concepts is
  illustrative).
- Protected behavior/data/compatibility, authorization and exclusions: never
  write outside `BIA_RUNS_DIR`; never read local files outside `BIA_DATA_ROOT`;
  never download image data from hosts outside the allow-list (the only fixed
  exception is `https://www.cellpose.org/models` for the pinned, SHA-256-checked
  Cellpose weights); never modify a finished
  run; no telemetry leaves the machine. Excluded: user accounts, multi-user
  collaboration, cloud hosting of a public service, clinical use.
- Numeric capacity, latency, resource, cancellation and recovery limits: see
  the working-set table; cancellation at the next stage boundary; restart
  sweeps `.partial` runs and marks unfinished jobs cancelled.

## Requirements map

| ID | Source and exact condition | Observable acceptance | Task owner/path | Status | Evidence |
|---|---|---|---|---|---|
| R-01 | Brief (explicit): Cellpose segmentation | Cellpose run on F1 produces a non-empty label image | task_0002 | planned | not run |
| R-02 | Brief (explicit): open data from IDR or bioimage.io | F1 read from the public IDR OME-Zarr endpoint | task_0002 | planned | not run |
| R-03 | Brief (explicit): MCP runs the analysis from a natural-language request | Host transcript from a prompt to a numeric answer, plus SDK client smoke | task_0002 | planned | not run |
| R-04 | Inferred: measurements with physical units | CSV per `bia.measurements/1`; µm² = px × pixel area | task_0002 | planned | not run |
| R-05 | Inferred: reproducibility and FAIR provenance | `bia reproduce` gives identical label SHA-256 on CPU | task_0002 | planned | not run |
| R-06 | Inferred: one state owner for UI, CLI and MCP | A run started via MCP appears in the Studio; equal inputs give equal hashes | task_0002 | planned | not run |
| R-07 | Brief (explicit): Docker image | CPU image serves the Studio, CLI and MCP | task_0002 | planned | not run |
| R-08 | Inferred: security boundaries | Forbidden host, path escape and oversize return structured errors | task_0002 | planned | not run |
| R-09 | Brief (explicit): CI | Lint, test, UI build, Docker build and smoke on each push | task_0003 | planned | not run |
| R-10 | Brief (explicit): bioimage.io | Pinned model passes its own test and segments F2 | task_0004 | planned | not run |
| R-11 | Inferred: evaluation and MLOps | F1 and AP on F3; MLflow logging; Runs & Provenance screen | task_0005 | planned | not run |
| R-12 | Brief (explicit): napari | Open in napari with scale; edited labels re-imported | task_0006 | planned | not run |
| R-13 | Inferred: batch and jobs | Batch with partial failure, cancel and resume | task_0007 | planned | not run |
| R-14 | Inferred: GPU, Kubernetes, HPC | CUDA image, kind Job, Apptainer SIF | task_0008 | planned | not run |
| R-15 | Brief (explicit, "or agent"): built-in agent | Studio conversation answers W3 with citations | task_0009 | planned | not run |
| R-16 | Inferred: public portfolio | Public repository, README case study, release | task_0010 | planned | not run |
| R-17 | Design request (explicit): dense, meticulous workstation UI like Molecular Research Studio | Running Overview compared with `workspace_overview_v1.png` at 1920 × 1080 | task_0002 | planned | not run |
| R-18 | Template rule: English and Russian UI catalogs | Catalog check passes; first visible UI in both languages | task_0002 | planned | not run |
| R-19 | Design set v1: Segmentation workbench | W1 and W2 pass | task_0011 | planned | not run |
| R-20 | Design set v1: Measurements tab in the tab row | Filter builder and full table | task_0012 | planned | not run |
| R-21 | Owner decision: quick-analysis wizard "drop a folder → result" | J7 and W6 pass | task_0013 | planned | not run |
| R-22 | Owner decision: experiments with groups and statistics | J8 and W7 pass; per-well unit of analysis | task_0014 | planned | not run |
| R-23 | Owner decision: microscope format import | One sample of each listed format opens with correct metadata | task_0014 | planned | not run |
| R-24 | Inferred from the usability review: watch folder and auto report | New file analysed without action; report with Methods text | task_0013 | planned | not run |
| R-25 | Owner decision: model training with active learning and a model registry | J9 and W8 pass | task_0015 | planned | not run |
| R-26 | Owner decision: object classifier | J10 passes | task_0015 | planned | not run |
| R-27 | Owner decision: engineering panels in their own tabs, scientist tabs first | Navigation v2 implemented | task_0002 | planned | not run |

## Architecture and connection contracts

- Target platforms, language/runtime/UI and native build/run commands: Python
  3.12 package `bioimage_agent` (`src/` layout, `pyproject.toml`, `uv.lock`,
  `ruff`, `pytest`); web client in `web/` (TypeScript 5, React 18, Vite,
  Viv, ECharts, TanStack Table, i18next; `pnpm-lock.yaml`; `vitest`;
  Playwright for screenshots). `build.bat`: `uv sync`, `pnpm install
  --frozen-lockfile`, catalog check, `ruff`, `pytest`, `vitest`, `pnpm build`
  (static files served by FastAPI). `run.bat`: starts `bia serve` on
  127.0.0.1:8765, opens the browser after `/health/ready`, supports
  `--no-browser`. `run-mcp.bat`: `bia mcp --transport stdio`. POSIX scripts
  mirror them. Docker: `docker/Dockerfile.cpu` multi-stage (node build →
  python runtime).
- Composition root, domain/session/resource owners and identity model:
  `bioimage_agent.app.build_app(settings)` once per process; run IDs
  UTC-timestamp + random 32 bits; MCP session IDs from the SDK; the compute
  worker is the only owner of model instances.
- Cohesive modules, inward dependency graph and public ports: as in the module
  table; ports `ImageSource`, `SegmentationEngine`, `RunStore`, `Tracker`,
  `AgentProvider` in `domain/ports.py`; interfaces never import engines or
  sources; `scripts/check_architecture.py` enforces it.
- Canonical schemas, versions, permissions, migration and fixture hashes:
  `schemas/run.schema.json` (`bia.run/1`), `schemas/measurements.md`
  (`bia.measurements/1`), `schemas/events.schema.json` (`bia.events/1`),
  OpenAPI generated by FastAPI and committed as `schemas/openapi.json`; MCP
  input schemas from typed signatures; fixture identities in
  `tests/fixtures/README.md`.
- Selected execution profile and connection packets: Python server profile with
  a TypeScript client; no binary modules; the client consumes only
  `schemas/openapi.json` and `bia.events/1`.
- UI catalogs: `web/src/locales/en.json` (base) and `web/src/locales/ru.json`;
  locale precedence: saved setting → browser language → English; language
  switch in the settings menu; fonts Inter and JetBrains Mono bundled;
  catalogs loaded before first render. Accessibility target: WCAG 2.2 AA for
  text contrast, keyboard operation of every control in the control table, and
  accessible names for icon buttons.

UI and product MCP invoke the same `App` operations and live state owner. The
stdio MCP entry is a companion that proxies to the running server over HTTP; it
never creates a second store or duplicates domain logic.

## Delivery and MCP coverage

- First production slice, causal prerequisites and decisive proof: task_0002 —
  Overview workspace on F1 through the Studio, CLI and MCP inside the CPU
  image; decisive proof is the viewed screenshot compared with the concept, the
  cold MCP transcript, and the pandas cross-check of the answer.
- Native entrypoints in `docs/project-entrypoints.json`: task_0002 sets
  `kind: product`, build/run commands, `mcp.mode: separate` with
  `run-mcp.bat`, `training: false`, and the `ui` block with English and
  Russian catalogs and `node {root}web/scripts/check-catalogs.mjs`.
  task_0015 switches `training: true` and adds `train.bat` →
  `bia train --project PROJECT_ID` with the same job path as the Training tab.
- Release/distribution requirements and unproved acceptance gates: GHCR images
  (task_0003, task_0008), public repository and release (task_0010) only after
  the owner's explicit approval; GPU latency and Kubernetes open until
  task_0008.

| Implemented capability | Handler/state owner | MCP tool/resource | Authorization | Result/log access | Real smoke |
|---|---|---|---|---|---|
| Scope and next step | `App.overview` | tool `overview` | read | inline JSON ≤ 4 KiB | task_0002 cold transcript |
| Image discovery | `App.find_images` | tool `find_images` | read; network only to allow-listed hosts | page ≤ 25 items, ≤ 16 KiB, cursor | task_0002 local folder; task_0007 IDR dataset |
| Metadata | `App.inspect_image` | tool `inspect_image` | read | inline JSON ≤ 8 KiB | task_0002 on F1 |
| Segmentation job | `App.start_segmentation`, `JobManager` | tool `segment` | write to run store; idempotency key scoped to server and arguments | `job_id` and `run_id` | task_0002 on F1 and F2 |
| Job status, result, cancel | `App.job` | tool `job` with `action` `status`, `wait` (≤ 30 s), `cancel` | read; cancel is write | stage, terminal summary or `BiaError` | task_0002 including a cancel |
| Measurements | `App.measurements` | tool `measurements`; resource template `bia://runs/{run_id}/measurements.csv` | read | summary + page ≤ 50 rows, ≤ 16 KiB | task_0002 pandas cross-check |
| Overlay | `App.overlay` | resource template `bia://runs/{run_id}/overlay.png`; `measurements(include_overlay=true)` for tools-only hosts | read | PNG ≤ 512 KiB | task_0002 SHA-256 match |
| Run comparison | `App.compare_runs` | tool `compare_runs` | read | inline JSON ≤ 8 KiB | task_0005 |
| Batch | `App.start_batch` | tool `segment_batch` | write | `job_id`, per-item page | task_0007 |
| Experiment statistics | `App.experiment_stats` | tool `experiment_stats` | read | StatsResult ≤ 16 KiB with figure resource links | task_0014 |
| Model registry read and training status | `App.models`, `App.job` | tool `models` (list, describe); training jobs through `job` | read; training start stays a Studio or CLI action that the owner confirms | registry page ≤ 16 KiB | task_0015 |

**Discovery design.** Typed tools directly, grouped by workflow (`images`,
`runs`, `jobs`). The cold catalog in task_0002 contains six tools: `overview`,
`find_images`, `inspect_image`, `segment`, `job`, `measurements`; later cards
add `compare_runs`, `segment_batch`, `experiment_stats` and `models` (ten
tools in total). The first useful call is `overview`;
its reply names the next valid call with an example argument. Errors use the
SDK tool-error signal with JSON `{"code","message","field","recovery"}`;
codes: `INVALID_ARGUMENT`, `SOURCE_FORBIDDEN`, `SOURCE_UNREACHABLE`,
`SOURCE_INVALID`, `INPUT_TOO_LARGE`, `UNITS_UNAVAILABLE`, `MODEL_UNAVAILABLE`,
`MODEL_INVALID`, `BUSY`, `JOB_NOT_FOUND`, `RUN_NOT_FOUND`, `CURSOR_EXPIRED`,
`CANCELLED`, `INTERNAL`.

**Byte budgets** (UTF-8 bytes of compact JSON per server response,
`json.dumps(separators=(",", ":"), ensure_ascii=False)`): `initialize` ≤
2 KiB; complete `tools/list` ≤ 8 KiB with six tools and ≤ 12 KiB with ten;
`overview` ≤ 4 KiB; ordinary results ≤ 16 KiB; overlay PNG ≤ 512 KiB. Cursors
are opaque base64 JSON bound to the query, sort order and run-store snapshot
time; mismatch returns `CURSOR_EXPIRED` with "repeat without cursor". The
Studio's Byte budget chart displays the same measured sizes.

**Authorization.** Local single-user product. stdio needs no token. The server
binds 127.0.0.1 by default; the MCP HTTP endpoint and the REST API require a
bearer token when bound to any other interface. The token comes from
`BIA_TOKEN`; when it is unset on a non-local bind, `bia serve` generates a
random 256-bit token for that process and prints the launch URL that carries
it. The browser receives the token through that launch URL opened by `run.bat`. No per-user permission model
in v1; documented in the README.

**Cold-to-one-branch acceptance transcript (task_0002).** A fresh SDK client
(`scripts/mcp_smoke.py`) starts the real entrypoint, records `initialize`,
`tools/list` and byte sizes, calls `overview`, `inspect_image` on F1,
`segment` on F1, `job wait` until terminal, `measurements` with a filter,
reads the overlay resource, sends one invalid argument and one forbidden host,
cancels a second job, and writes `docs/evidence/mcp_smoke_task_0002.json`. The
same run is then visible in the Studio Overview (screenshot). A
natural-language transcript from an MCP host is stored beside it.

## Applicable quality and lifecycle

| Trigger/module | Applicability and reason | Current/later gate | Owner and plan/evidence |
|---|---|---|---|
| Security: network, filesystem, local web server | Remote URLs and local paths come from LLM-produced arguments; a local web server accepts requests | task_0002 | Allow-list, size caps, path confinement, localhost bind, token for non-local bind, CORS restricted to the served origin; tests per error code |
| Dependencies and licences | Cellpose BSD-3, PyTorch BSD-style, napari BSD-3, mcp SDK MIT, bioimageio.core MIT, Viv MIT, ECharts Apache-2.0, React MIT; IDR data per study licence | task_0002 lock; task_0010 notice | `docs/VERSIONS.md`, `THIRD_PARTY.md`; data licence in each manifest |
| UI quality and accessibility | Dense workstation UI is an explicit requirement | task_0002 for Overview; each tab card | Playwright screenshots at 1920 × 1080 compared with concepts; keyboard walk of the control table; axe-core scan with zero serious violations |
| Localization | English and Russian catalogs | task_0002 | Catalog check in build; screenshots in both languages |
| Learned behavior quality | Segmentation quality is model-dependent | task_0005 | Frozen F3 thresholds; mechanics proof separate from quality proof |
| Statistical validity | Scientists will cite the numbers | task_0014 | Well as the unit of analysis, multiple-comparison correction, effect sizes, assumptions text; parity test with an independent script; refusal below 3 wells |
| Model training and promotion | Trained models change future results | task_0015 | Split by image with fixed seed, frozen promotion margin, per-image regression check, registry revisions, rollback, model version in every manifest; fixture F4 (corrected subset with a licence that allows redistribution) |
| Untrusted model and classifier files | Imported packages can carry code | task_0004, task_0015 | bioimage.io packages validated and loaded through `bioimageio.core` only from pinned or locally trained sources; classifiers in `skops` format, no pickle |
| Persistence of project documents | Mutable revisioned JSON | task_0014 | Expected-revision writes, atomic replace, backup of the previous revision, migration field `schema` |
| Performance | Latency hypotheses and UI first content | task_0002 CPU and UI; task_0008 GPU | Stage timings in manifests; Playwright timing of first content |
| Observability | Service-style operation | task_0002 | JSON logs per run, MCP request log with sizes, event stream; no external telemetry |
| Retained data | Run store on user disk | task_0002 | Immutable runs, prune by age, no personal data |
| Distribution | Docker images and a public repository | task_0003, task_0008, task_0010 | Image tags, SBOM via `docker buildx --sbom`, rollback to previous tag |

- Accessibility target, criteria, exceptions and evidence: WCAG 2.2 AA
  contrast and keyboard operation for the controls in the control table; the
  image viewer canvas is exempt from text alternatives but every value it shows
  is available in the inspector and table; axe-core and keyboard walk in each
  UI card.
- Consequential usage/value claim: none beyond the portfolio; no analytics.
- Significant dependencies/model/data assets: Cellpose `nuclei` weights
  identity and SHA-256 in task_0002; bioimage.io RDF in task_0004; F3 in
  task_0005.
- Learned/generated behavior: thresholds frozen in task_0005 before the run.
- Retained data and distribution: see table; local rehearsal does not authorize
  publishing.

## Development tools and data boundaries

- Markdown vault: `knowledge/` holds verified facts (IDR endpoint behaviour,
  Cellpose version notes, MCP host quirks, Viv and OME-Zarr notes).
- Design assets: `docs/design/` with `README.md` listing each concept, prompt
  summary, registry asset ID and SHA-256; generated through the owner's Codex
  MCP Dispatcher project `proj_a2305179-c6bd-4ab0-a1e2-e7a08d3615bd`.
- Codebase graph: Graphify 0.9.91, code-only local AST extraction (no LLM, no
  data transfer) into the ignored `graphify-out/`. Corpus: `src/`, `web/src/`,
  `web/e2e/`, `scripts/`, `tests/product/`; exclusions in `.graphifyignore`
  (template references, tools, generated `schemas/`, prose, design assets,
  dependencies and build output). Refresh: `graphify update .` by the lead at
  integration points; exact current source wins over a stale graph.
- Network: development may access the IDR public endpoint, bioimage.io, PyPI,
  npm, Docker Hub, GHCR and GitHub. No API keys are needed except for the
  built-in agent (task_0009) and for publishing.
- External services and credentials: GHCR push uses the repository's
  `GITHUB_TOKEN` in CI; nothing is pushed or published without the owner's
  explicit approval.

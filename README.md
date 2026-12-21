# Bioimage Agent Studio

**Reproducible nuclei segmentation, measurement and plate statistics on open
microscopy data: one engine for a browser Studio, a command line and an MCP
server that AI agents can drive.**

Open an image from the Image Data Resource or a folder of microscope files,
segment the nuclei with Cellpose or a BioImage Model Zoo model, filter and plot
every object, compare conditions well by well, correct mistakes and teach the
model from them. Every result is an immutable run with a SHA-256 provenance
manifest that replays to identical labels, whether a person clicked the
button or an agent called the tool.

<img src="docs/media/clip_deep_zoom.webp" width="960" alt="Deep zoom into a public OME-Zarr field of nuclei streamed from the Allen Cell bucket, with Cellpose labels, contours and centroids toggled on the live viewer">

*Live Studio, not a mock-up: deep zoom into a public OME-Zarr field streamed
from the Allen Institute for Cell Science (nuc-morph dataset, FOV
`20230414_01`, DNA dye, level 1), with the Cellpose labels, contours and
centroids switched on and off. Data: Dixon et al. (2024), bioRxiv,
doi:10.1101/2024.06.28.601071, under the
[Allen Institute for Cell Science Terms of Use](https://www.allencell.org/terms-of-use.html).*

Version 0.1.0, MIT licence. Every result number on this page links to the
evidence file it was measured in; numbers in the feature-tour captions are
read off the showcase media they describe.

**Contents:**
[What and why](#what-it-is-and-why-it-was-built) ·
[Who it is for](#who-it-is-for-first-of-all) ·
[How it works](#how-it-works) ·
[Feature tour](#feature-tour) ·
[Compatibility](#compatibility) ·
[Quick start](#quick-start) ·
[MCP setup](#connect-an-mcp-host) ·
[Reproducibility](#reproducibility-and-provenance) ·
[Results](#results) ·
[Roadmap](#roadmap) ·
[Collaborators](#looking-for-collaborators) ·
[Limitations](#limitations) ·
[Reference](#reference) ·
[Licences and citation](#citation-licences-and-acknowledgements)

## What it is and why it was built

A bench scientist brings a folder of microscope files from an experiment with
conditions and replicates and asks, for example, "does the drug move FKHR into
the nucleus, and at what dose?". Answering usually takes several tools that do
not share state: a viewer, a segmentation model, a spreadsheet, a statistics
package and, increasingly, an LLM assistant whose numbers nobody can trace.
Results are hard to reproduce because the plane, normalisation, model weights
and parameters are rarely recorded together.

Bioimage Agent Studio keeps that whole path in one application with one state
owner:

- **A provenance-first workstation.** Every segmentation is an immutable run
  directory: OME-TIFF labels for napari and Fiji, a CSV table for pandas, R and
  Excel, a review overlay and a `bia.run/1` manifest with the SHA-256 of the
  input plane, the model weights and every artifact. `bia reproduce` replays it
  and succeeds only when the label hash is identical.
- **One engine, three front doors.** The Studio, the `bia` CLI and the product
  MCP server call the same application operations. A run started by an agent
  appears live in the open Studio, and every number an agent reports cites a
  run ID and a filter that pandas can recheck.
- **Open data first.** IDR OME-Zarr images stream from the allow-listed public
  host; the benchmark fixtures (BBBC013, BBBC038, BBBC039, BBBC006) download
  with SHA-256 pins; a synthetic demo image works offline.

## Who it is for, first of all

Ordered by how well version 0.1.0 fits today. The analysis unit is the 2D
nucleus (one plane of a Z-stack or time series); see [Limitations](#limitations).

1. **Bioimage analysts.** Engines, parameters, QC flags, run comparison,
   corrections and evaluation against ground truth sit in one workbench, and
   each result carries the manifest a reviewer asks for.
2. **Imaging core facilities.** Pinned models, containers, a Kubernetes Job
   and an Apptainer/SLURM path give users the same analysis on a laptop and on
   the cluster, and `bia reproduce` settles "which settings did you use?".
3. **High-content screening teams.** Plate layouts, exclusions with recorded
   reasons, per-well statistics with the well as the unit of analysis, IC50
   with confidence intervals, 300 dpi figures and a ready Methods paragraph.
4. **Wet-lab biologists without coding.** Home turns a microscope folder into
   a detected plate, a preset analysis and a report without a script; someone
   still has to install it once (Docker or `build.bat`).
5. **ML researchers who need reproducible baselines.** Frozen evaluation
   gates on BBBC039, F1/AP at IoU 0.5–0.95, MLflow logging, a model registry
   with a promotion gate and bioimage.io export.
6. **MCP and agent builders.** Ten typed tools with byte budgets, structured
   errors with recovery hints, and a console that shows every call, so an
   agent's analysis is auditable.
7. **Teachers and students.** Public data, an offline demo and every step
   visible in the UI make it a hands-on way to teach segmentation,
   measurement, statistics and reproducibility.

## How it works

```mermaid
flowchart LR
    studio["Studio<br/>browser workstation"]
    cli["bia CLI"]
    mcp["Product MCP server<br/>stdio and streamable HTTP"]
    agents["AI agents<br/>Claude Code, any MCP client"]

    app["App operations<br/>one state owner, one job queue"]

    engines["Engines<br/>Cellpose 3.1, bioimage.io model,<br/>Otsu-watershed baseline"]
    sources["Sources<br/>IDR OME-Zarr, local OME-TIFF and TIFF,<br/>CZI, ND2, LIF, OIR, VSI"]
    store[("Run store<br/>labels, CSV, overlay,<br/>bia.run/1 manifest with SHA-256")]
    tools["Consumers<br/>napari, Fiji, pandas, R, MLflow"]
    deploy["Deployment<br/>Docker CPU and CUDA, Kubernetes,<br/>Apptainer and SLURM"]

    agents --> mcp
    studio --> app
    cli --> app
    mcp --> app
    app --> engines
    app --> sources
    app --> store
    store --> tools
    app -. packaged as .-> deploy
```

A typical journey, each step shown below as a real screen or clip:

1. **Add data.** Home scans a microscope folder: formats, channels and their
   roles, wells, Z planes and pixel size, then a preset analysis
   ([clip](#quick-analysis-from-a-folder)).
2. **Look.** The Images tab streams pyramids tile by tile, from a local file
   or a remote OME-Zarr, with labels, contours and centroids on top
   ([clip](#deep-zoom-and-overlays)).
3. **Segment and correct.** The Segmentation workbench compares runs, lists
   QC findings and saves merge, split and paint corrections as child runs.
4. **Measure.** Measurements filters every object with a text or builder
   filter shared with the CLI and MCP; brushing a chart filters the table and
   selects objects in the viewer ([clip](#linked-views)).
5. **Compare conditions.** Experiment maps images to a plate, excludes wells
   with reasons and computes per-well statistics and dose–response curves
   ([clip](#plate-to-statistics)).
6. **Teach.** Corrections become training data; Training fine-tunes Cellpose
   with live loss curves, gates the candidate and promotes or rolls it back
   ([clip](#teach-the-model)).
7. **Prove.** Runs & Provenance shows the lineage and the manifest diff and
   replays any run to an identical label hash; an agent can drive all of it
   ([clips](#an-agent-drives-the-same-operations)).

Dependencies point inward: `domain` imports nothing from the package; leaf
modules (sources, engines, measurement) import only `domain` and `settings`;
services build on leaves; `app` composes everything; `api`, `mcp_server` and
`cli` reach the work only through `App`.
[`scripts/check_architecture.py`](scripts/check_architecture.py) enforces the
layers on every build. The frozen module contracts are in the
[connection packet](docs/contracts/bia_connection_packet.md), product behaviour
is in the [technical specification](docs/TECHNICAL_SPECIFICATION.md), and the
interface concepts are in [docs/design](docs/design/README.md).

## Feature tour

All media below were captured from the running Studio on public data by
[`web/e2e/showcase.spec.ts`](web/e2e/showcase.spec.ts) and can be regenerated
with [`scripts/make_showcase_media.py`](scripts/make_showcase_media.py). In the
clips, waits for a running job are sped up; clicks play in real time.

### Quick analysis from a folder

<img src="docs/media/clip_quick_analysis.webp" width="960" alt="Home: the synthetic 6-well example is detected, confirmed and analysed with Cellpose, then the results summary appears">

Home detects the plate, channels and roles of a microscope folder, saves the
confirmed mapping as an experiment revision and analyses every field with a
preset. Shown on the offline synthetic 6-well example; the waiting for the six
Cellpose jobs on a CPU is sped up.

<img src="docs/media/home.png" width="960" alt="Home tab with the BBBC013 96-well plate detected: formats, channels, wells and the analysis presets with a time estimate">

The BBBC013 drug plate (96 wells, FKHR-EGFP and DRAQ5) detected in Home, with
the preset cards and a time estimate measured from earlier runs in the same
store.

### Deep zoom and overlays

<img src="docs/media/images.png" width="960" alt="Images tab with IDR image 6001240 streamed live from livingobjects.ebi.ac.uk: two channels, a 236-plane Z stack, Cellpose labels, measurements and charts">

Images with IDR image 6001240 (study idr0062A) streamed live from
`livingobjects.ebi.ac.uk`: LaminB1 and DAPI channels, the middle of 236 Z
planes, Cellpose labels on DAPI, the object inspector, the measurement table,
the area histogram and the scatter plot. Data: Blin et al. (2019), PLoS
Biology, under CC BY 4.0.

### Segmentation workbench

<img src="docs/media/segmentation.png" width="960" alt="Segmentation workbench comparing a parent Cellpose run with a child run at a fixed diameter, with QC findings and the manual correction tools">

Two Cellpose runs of the same field compared side by side (automatic diameter
against a fixed 45 px child run), with difference counts, QC findings and the
correction tools (brush, eraser, fill, merge, split, polygon) that save a
`manual-edit` child run.

### Linked views

<img src="docs/media/clip_linked_views.webp" width="960" alt="Measurements: brushing the area histogram filters the table, a row is selected and Show in viewer zooms the Images viewer onto that nucleus">

Brushing the area histogram writes a range into the filter and updates the
table; the selected row is the selected object in the Images viewer.

<img src="docs/media/measurements.png" width="960" alt="Measurements tab with the filter builder, the filtered object table, KPI tiles, the area distribution and the scatter plot">

The `bia.filter/1` builder (`area_um2 > 150 and solidity > 0.97`) gives the
same rows in the Studio, the CLI (`bia show --filter`) and the MCP
`measurements` tool. The table is virtualised; the scale proof ran on 49 516
objects ([measurements evidence](docs/evidence/measurements_task_0012.md)).

### Plate to statistics

<img src="docs/media/clip_plate_statistics.webp" width="960" alt="Experiment: the 96-well plate map, the per-well heat map, the statistics table and switching the statistical test">

<img src="docs/media/experiment.png" width="960" alt="Experiment tab with the statistics of the BBBC013 plate: comparisons against the reference, effect sizes, adjusted p-values and the per-well heat map">

The BBBC013 plate (Wortmannin and LY294002 dose series) analysed with
Cellpose: the well is the unit of analysis, comparisons against the no-drug
reference carry Cliff's delta and Holm-adjusted p-values, and the clip
switches the test between Welch ANOVA with Games-Howell and Kruskal-Wallis
with Dunn. The panels below hold the per-well heat map, the IC50 fits, the
figures and the Methods text. Data: BBBC013 v1 by Ilya Ravkin, CC BY 3.0.

### Teach the model

<img src="docs/media/clip_teach_model.webp" width="960" alt="Training: Teach the model starts a fine-tune from corrected images, the loss curves update live, and the candidate is compared, promoted and rolled back">

<img src="docs/media/training.png" width="960" alt="Training tab: the finished 40-epoch CPU run with its loss curves, the comparison of the candidate with the production model and the model registry with the rejected, candidate and rolled-back versions">

Corrected images (here 14 BBBC038 H&E images whose ground-truth masks were
imported as corrections, split 11/3 by image) train a Cellpose candidate in a
worker process. The clip runs 40 epochs on a CPU, about six minutes squeezed
into a few seconds. On the three validation images the candidate reaches
F1@0.5 0.45 against 0.00 for the pretrained `nuclei` model, so the frozen gate
passes; the clip promotes it and rolls back to the base model. The registry
keeps every version with its gate result: in the screenshot, `v1` is an
8-epoch run that the gate rejected. The GPU evidence of the same workflow
(100 epochs, F1@0.5 0.50 to 0.59) is in
[training evidence](docs/evidence/training_task_0015.md).

### An agent drives the same operations

<img src="docs/media/clip_mcp_agent.webp" width="960" alt="MCP Console: an external MCP client inspects IDR image 6001240, starts a Cellpose segmentation, waits for the job and reads filtered measurements; every call appears live with its request and response">

An external MCP client (a plain streamable-HTTP JSON-RPC client in the
showcase spec, no LLM and no API key) inspects IDR image 6001240, segments it,
waits for the job and reads filtered measurements. Every call appears live in
the MCP Console with its latency, byte size and the CLI command that does the
same.

<img src="docs/media/clip_reproduce.webp" width="960" alt="Runs & Provenance: the agent's run is selected and Reproduce replays it; the label SHA-256 hashes are identical">

The agent's run in Runs & Provenance: **Reproduce** fetches the same plane
again, runs the same model with the same parameters and compares the label
SHA-256.

<img src="docs/media/provenance.png" width="960" alt="Runs & Provenance: run history, lineage graph, the manifest diff of a parameter child run, the reproducibility check and the environment">

Run history, lineage graph and manifest diff of the parameter child run.

<img src="docs/media/evaluation.png" width="960" alt="Evaluation tab: F1 against IoU threshold for Cellpose and the baseline on BBBC039, metrics at IoU 0.5, per-image F1 and an error overlay">

Evaluation on the 10 held-out BBBC039 images (1128 annotated nuclei): Cellpose
F1@0.5 0.941 passes the frozen gate against the baseline's 0.879, with
per-image scores and true-positive, false-positive and false-negative
overlays.

<img src="docs/media/mcp_console.png" width="960" alt="MCP Console: call log, tool call inspector with request and response JSON and byte budget, cold start receipt with the ten tools and four resource templates">

The MCP Console: call log, the tool-call inspector with the byte budget of
each response, and the cold-start receipt of the ten tools and four resource
templates.

## Compatibility

Verified against `pyproject.toml`, `uv.lock`, the source and the evidence
files. "Tested" means a recorded run; "defined" means the configuration exists
but has not run yet.

| Area | Status in v0.1.0 |
|---|---|
| Operating system | **Windows 10**: tested natively (all evidence). **Linux**: tested in the containers (`python:3.12-slim-bookworm`, Docker and Apptainer); the native Ubuntu CI job is defined, not yet run on GitHub. **macOS**: POSIX launchers exist, not tested |
| Python | 3.12 only (`requires-python >=3.12,<3.13`); uv installs it from `uv.lock` |
| Web build | Node.js 22.12 or newer and pnpm 10.34 (Corepack); not needed in the containers |
| GPU | NVIDIA CUDA through PyTorch 2.15.0+cu132 (driver 580 or newer); tested natively on an RTX 3090; the CUDA image builds and runs on the CPU, a GPU run inside a container is [planned](#roadmap) |
| Image formats | OME-TIFF and TIFF (tifffile), PNG, OME-Zarr / NGFF **0.4** (local and remote over allow-listed HTTPS). With the `microscope` extra: CZI, ND2 and LIF through bioio readers; OIR and VSI through Bio-Formats 8.5.0 (needs Java 11+). Edited labels import from OME-TIFF, TIFF, 16-bit PNG or NPY |
| Planes | 2D analysis of one plane: T, C and Z selectable, middle plane, maximum projection or best focus per field; planes up to 4096 px a side and 64 MiB |
| Data sources | IDR (`idr:<image id>`, OME-Zarr from `livingobjects.ebi.ac.uk`; IDR publishes OME-Zarr only for selected images), other allow-listed HTTPS OME-Zarr hosts (default: the IDR hosts and `allencell.s3.amazonaws.com`), local files under `BIA_DATA_ROOT` |
| Segmentation models | Cellpose 3.1.1.3 `nuclei` (weights pinned by SHA-256), the BioImage Model Zoo model `affable-shark` 1.2 through bioimageio.core 0.12, a deterministic Otsu-watershed baseline; fine-tuned Cellpose versions from the registry, exported as validated bioimage.io packages |
| Tools | napari 0.10 (`bia view`, Open in napari; labels edited in napari come back as child runs), MLflow 3.18 (extra `tracking`), tifffile for the OME-TIFF labels, pandas and R for the CSV tables (all tested); Fiji and Excel are expected to open the same files, not tested |
| Deployment | Docker CPU image (tested, 2.32 GB) and CUDA image (built, 6.99 GB); Kubernetes Job with a kind overlay (ran in a kind cluster in [CI](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50702778141): Job succeeded, 36 objects on F2); Apptainer SIF (tested, segmented F2) and a SLURM script (checked); GitHub Actions CI (defined, not yet run) |
| MCP clients | Tested: Claude Code as the host over stdio, the official MCP Python SDK client over stdio, Docker stdio and streamable HTTP, the built-in Assistant with a local Ollama model, and plain JSON-RPC over HTTP from the Playwright suites. The Claude Desktop configuration below is documented but was not executed. Any other MCP client that speaks stdio or streamable HTTP should work; it has not been tested |
| Browsers | Chrome and Chromium (Playwright suites, axe-core accessibility checks); other modern browsers are expected to work, not tested |
| Languages | English and Russian user interface |

## Quick start

```sh
git clone https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent.git
cd Alex-Kuu-Bioimage-Agent
```

### Windows

Prerequisites: [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer with
pnpm (`corepack enable pnpm`), and any Python 3.10+ on `PATH` to start the
build script (uv installs the locked Python 3.12 into `.venv`). A missing tool
stops the build with the exact install command.

```bat
build.bat
run.bat
```

`run.bat` starts the Studio on `http://127.0.0.1:8765` and opens the browser.
Then, in a second shell:

```bat
.venv\Scripts\bia demo-data
.venv\Scripts\bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
.venv\Scripts\bia reproduce RUN_ID
```

### macOS and Linux

Same prerequisites; the POSIX scripts mirror the BAT files (macOS is not
tested yet):

```sh
./build.sh
./run.sh
.venv/bin/bia demo-data
.venv/bin/bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
```

`build.bat` and `build.sh` run [`scripts/build_product.py`](scripts/build_product.py):
`uv sync --frozen --extra tracking --extra napari --extra microscope`, `pnpm
install --frozen-lockfile`, the English/Russian catalog check, `ruff`, ESLint,
`pytest`, `vitest` and the web build into `web/dist`. The first Cellpose run
downloads the pinned weights from cellpose.org unless they are cached; `bia
models pull` fetches and self-tests the bioimage.io model.

### Docker (CPU, offline, no GPU or API key)

The CPU image `ghcr.io/exprofi/alex-kuu-bioimage-agent` appears with the
v0.1.0 release. Until then, build it locally (about 2.2 GB; the build
downloads and SHA-256-checks the Cellpose weights and the bioimage.io model)
and segment the synthetic demo image without network:

```sh
docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .
docker run --rm --network none --entrypoint sh bioimage-agent:cpu \
  -c "bia demo-data && bia segment file:demo/f2_synthetic.ome.tif --engine cellpose"
```

The output ends with `objects: 36` and `area_um2: median 35.88  mean 40.99`
([walkthrough](docs/evidence/publication_task_0010.md#2-docker-demo-with-the-existing-cpu-image)).
After the release, use `ghcr.io/exprofi/alex-kuu-bioimage-agent:0.1.0`
instead of `bioimage-agent:cpu` and skip the build.

The Studio in the container:

```sh
docker run --rm -v bia-data:/data bioimage-agent:cpu demo-data
docker run --rm -p 127.0.0.1:8765:8765 -v bia-data:/data -v bia-runs:/runs bioimage-agent:cpu
# open the printed http://127.0.0.1:8765/?token=... link
```

The container binds `0.0.0.0` so that the published port works, so every
request needs the bearer token. Without `BIA_TOKEN`, the server prints a
one-time launch link that stores the token in an HttpOnly cookie;
`-e BIA_TOKEN=<secret>` lets you choose the token. The printed link names
container port 8765; if you publish another host port, change the port in the
link. Runs persist in `bia-runs`. To use your own images, mount them read-only
with `-v "<folder>:/data:ro"`. Both engines also run offline:

```sh
docker run --rm --network none -v bia-data:/data -v bia-runs:/runs bioimage-agent:cpu \
  segment file:demo/f2_synthetic.ome.tif --engine bioimageio --json
```

### GPU, Kubernetes and HPC

```sh
# NVIDIA GPU (driver >= 580, NVIDIA Container Toolkit); falls back to the CPU without a GPU
docker build -f docker/Dockerfile.cuda -t bioimage-agent:cuda .
docker run --rm --gpus all -p 127.0.0.1:8765:8765 -v bia-runs:/runs -v bia-models:/models bioimage-agent:cuda

# Kubernetes: a segmentation Job on F2 (deploy/k8s; deploy/overlays/kind for a kind cluster)
kubectl apply -k deploy/k8s && kubectl logs -f job/bia-segment

# Apptainer / SLURM: a SIF from the CPU (or CUDA) image, then sbatch
docker save bioimage-agent:cpu -o bioimage-agent-cpu.tar
apptainer build bia-cpu.sif deploy/apptainer.def
sbatch --export=ALL,BIA_REF=file:demo/f2_synthetic.ome.tif,BIA_DEMO_DATA=1,BIA_SIF=$PWD/bia-cpu.sif deploy/slurm/segment.sbatch
```

Both images use the volumes `/runs`, `/data` and `/models`. The CUDA image adds
the hash-locked PyTorch 2.15.0+cu132 layer
(`docker/cuda/requirements-cu132.txt`, checked against `uv.lock` by
`scripts/lock_cuda_layer.py --check`). Both images were built on 2026-12-18
(CPU 2.32 GB, CUDA 6.99 GB). Without a GPU, they segment F2 offline to the
same labels byte for byte
([deploy evidence](docs/evidence/deploy_task_0008.md#8-live-image-builds-2026-12-18)).

## Connect an MCP host

The server has ten tools (`overview`, `find_images`, `inspect_image`,
`segment`, `job`, `measurements`, `segment_batch`, `compare_runs`,
`experiment_stats`, `models`) and four resource templates:
`bia://runs/{run_id}/measurements.csv`, `…/overlay.png`, `…/manifest.json`
and `bia://experiments/{experiment_id}/files/{key}/{name}`. A cold
`tools/list` takes 8096 bytes. Start with `overview`; its answer names the
next call. Errors are tool errors whose text is
`{"code","message","field","recovery"}`.

`run-mcp.bat`, `run-mcp.sh` and `bia mcp --transport stdio` proxy to a running
Studio when `/health/ready` answers and that Studio serves the same run store
and data root, so the host's runs appear live in the open Studio. Otherwise
they serve an embedded application over stdio. A Studio of another `BIA_HOME`
on the same port is never bridged silently: the process embeds its own
application and logs a warning that names both stores (set `BIA_PORT` or
`--server-url` to reach the intended Studio). The launchers need the `.venv`
that `build.bat` or `build.sh` creates.

**Claude Code**, stdio through the launcher (BAT files need `cmd /c` and an
absolute path; the Studio's Images tab shows the exact command for the running
installation):

```sh
claude mcp add bioimage-agent -- cmd /c "C:\path\to\Alex-Kuu-Bioimage-Agent\run-mcp.bat"
claude mcp add bioimage-agent -- /path/to/Alex-Kuu-Bioimage-Agent/run-mcp.sh      # Linux, macOS
```

**Claude Code** against a running Studio over streamable HTTP. Add
`--header "Authorization: Bearer <token>"` when the server uses a token, for
example in the container:

```sh
claude mcp add --transport http bioimage-agent http://127.0.0.1:8765/mcp
```

**Claude Desktop** (`claude_desktop_config.json`, documented, not executed),
native or container:

```json
{
  "mcpServers": {
    "bioimage-agent": {
      "command": "cmd",
      "args": ["/c", "C:\\path\\to\\Alex-Kuu-Bioimage-Agent\\run-mcp.bat"]
    },
    "bioimage-agent-docker": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "-v", "bia-data:/data", "-v", "bia-runs:/runs",
               "bioimage-agent:cpu", "mcp", "--transport", "stdio"]
    }
  }
}
```

On Linux and macOS use `"command": "/path/to/Alex-Kuu-Bioimage-Agent/run-mcp.sh"`
with no arguments. Try: "How many nuclei larger than 30 µm² are in
file:demo/f2_synthetic.ome.tif?". Every number in the answer is traceable to a
run ID and a filter. The recorded Claude Code session is in
[nl_session_task_0002.md](docs/evidence/nl_session_task_0002.md).

## Reproducibility and provenance

- **Immutable runs.** Each run is a directory committed by an atomic rename
  and never modified: `labels.ome.tif`, `measurements.csv`, `overlay.png`,
  `manifest.json`, `run.log.jsonl` (and `labels.ome.zarr/` for local OME-Zarr
  input).
- **Manifest.** `bia.run/1` records the source, plane, the SHA-256 of the raw
  plane, every parameter, engine and model identity with weight hashes,
  package versions, platform, stage timings and the SHA-256 of every artifact
  ([JSON Schemas](schemas/), [connection packet](docs/contracts/bia_connection_packet.md)).
- **Replay.** `bia reproduce RUN_ID` and the Studio's **Reproduce** run the
  same image, plane and parameters as a new run and exit 0 only when the label
  hash is identical. The F1-S command gave identical label hashes on Windows
  and in the Linux container
  ([publication evidence](docs/evidence/publication_task_0010.md#3-cli-path-on-the-clone)).
- **Lineage.** Parameter changes, manual corrections and imported napari
  edits are child runs; the parent never changes. Runs & Provenance shows the
  lineage graph and the manifest diff of any two runs.
- **Pinned models and data.** Model files and fixture files are pinned by
  SHA-256 and verified on download; classifiers are stored in the skops
  format with a trusted-type allow-list, never as pickle.
- **Agent audit.** Every MCP request is logged with client, latency and byte
  sizes, and the built-in Assistant's answers cite run IDs and filters; numbers
  no tool returned are marked.
- **Statistics.** The well, not the cell, is the unit of analysis; exclusions
  need a reason that appears in the exports and the Methods text.

## Results

All measurements were taken on the development workstation (Windows 10, on
CPU unless a row names the RTX 3090 GPU). Each line links to its evidence.

- **Evaluation against expert annotation** (F3: BBBC039, 10 held-out images,
  1128 nuclei; thresholds frozen before the first run): Cellpose F1@0.5
  **0.9411** against the baseline floor 0.8788; bioimage.io `affable-shark`
  0.9161 ([evaluation evidence](docs/evidence/evaluation_task_0005.md)).
- **Experiment statistics** (F5: BBBC013 96-well plate; 3 wells excluded with
  reasons): Kruskal–Wallis H = 84.63, p = 2.92 × 10⁻¹⁰; Wortmannin IC50
  11.07 nM (95 % CI 10.26–11.94), LY294002 IC50 4.695 µM (95 % CI 4.41–5.00);
  an independent scipy/scikit-posthocs/statsmodels script reproduced every
  check ([experiment evidence](docs/evidence/experiment_task_0014.md)).
- **Quick analysis from a folder**: the 96-field F5 plate in about 53 minutes
  on a CPU (19,754 nuclei), with Home's per-condition medians equal to the
  Experiment REST result for all 20 conditions
  ([W6 evidence](docs/evidence/home_task_0013_w6.md)); best focus within one
  plane of a manual choice on five BBBC006 z-stacks
  ([focus evidence](docs/evidence/home_task_0013_focus.md)).
- **Training** (F4: BBBC038 H&E nuclei, RTX 3090): 100 epochs from 11
  corrected images in 26.48 s of epoch time improved validation F1@0.5 by
  0.5156 and passed the frozen gate; the gate refused a second candidate
  (+0.0108) ([training evidence](docs/evidence/training_task_0015.md)).
- **Live IDR**: image 6001240, 11 nuclei on LaminB1 with a reproducible label
  hash ([fixture register](tests/fixtures/README.md#f1-idr-image-6001240)).

<details>
<summary>All results with their evidence</summary>

**First vertical slice on a real OME-Zarr image (F1-S).** Cellpose found 167
nuclei in 36 s on CPU. tifffile read the labels and pandas read 167 rows × 28
columns, with `area_um2 = area_px × pixel area` exactly for every row
([task_0002 card](docs/tasks/done/task_0002_first_slice.md#result)). Claude
Code, as MCP host over `run-mcp.bat`, answered "167 nuclei larger than 30 µm²,
71 larger than 200 µm² off the border". Plain pandas recomputed both numbers
([NL session](docs/evidence/nl_session_task_0002.md)). The walkthrough of this
release re-ran the command natively on Windows and inside the Linux CPU
container. Both runs gave the same 167 objects, the same plane SHA-256
`7de2e13f…d5f` and the same label SHA-256 `f1066c9e…4e5f`
([publication evidence](docs/evidence/publication_task_0010.md#3-cli-path-on-the-clone)).

**Evaluation against expert annotation (F3: BBBC039, 10 held-out images, 1128
nuclei).** The thresholds were frozen before the first run. Cellpose passed
the gate with F1@0.5 0.9411 against the baseline floor of 0.8788. Every
TP/FP/FN count equals the result of Cellpose's own `average_precision` at IoU
0.5, 0.75 and 0.9
([evaluation evidence](docs/evidence/evaluation_task_0005.md)):

| Engine (model) | F1@0.5 | AP@0.5 | AP@0.75 | Precision@0.5 | Recall@0.5 | Mean matched IoU |
|---|---|---|---|---|---|---|
| baseline (`otsu-watershed`), floor | 0.8788 | 0.7838 | 0.6677 | 0.9114 | 0.8484 | 0.8939 |
| cellpose (`nuclei`, Cellpose 3.1.1.3), gated | **0.9411** | 0.8888 | 0.8515 | 0.9864 | 0.8998 | 0.9275 |
| bioimageio (`affable-shark` 1.2), reported | 0.9161 | 0.8452 | 0.7898 | 0.9656 | 0.8715 | 0.9272 |

**Second engine.** The pinned bioimage.io model `affable-shark` 1.2 passes its
own packaged test on Windows and in the container: 0 of 131 072 output
elements fall outside the tolerance, with a maximum difference of 1.37e-06.
The product refuses a tampered file
([bioimage.io evidence](docs/evidence/bioimageio_task_0004.md)).

**Experiment statistics (F5: BBBC013, 96-well FKHR-EGFP translocation
plate).** Three wells were excluded by QC with recorded reasons, so 93 of 96
wells were analysed. Kruskal–Wallis gave H = 84.63, p = 2.92 × 10⁻¹⁰. The
Wortmannin IC50 is 11.07 nM (95 % CI 10.26–11.94) and the LY294002 IC50 is
4.695 µM (95 % CI 4.41–5.00). An independent script using scipy,
scikit-posthocs and statsmodels reproduced 166 of 166 checks for one test
family and 167 of 167 for the other. Inkscape opened the SVG figures, and R
and pandas read the tables
([experiment evidence](docs/evidence/experiment_task_0014.md)).

**Quick analysis from a folder (F5 plate, F6 z-stacks).** In Home the F5
folder was detected as 96 OME-TIFF fields in 96 wells with DNA (DRAQ) as
nuclei and FKHR-EGFP as marker. After one channel override and its undo, the
marker-positive preset analysed all 96 fields on CPU in about 53 minutes
(19,754 nuclei). Home's per-condition medians equal the Experiment REST result
for all 20 conditions, and the HTML and PDF reports carry the exact Methods
text ([W6 evidence](docs/evidence/home_task_0013_w6.md)). On five BBBC006
z-stacks of 34 planes, the automatic best-focus plane was within one plane of
a manual choice recorded beforehand
([focus evidence](docs/evidence/home_task_0013_focus.md)).

**Training and model registry (F4: BBBC038 H&E nuclei).** On the RTX 3090, a
100-epoch fine-tune from 11 corrected images took 26.48 s of epoch time. It
improved validation F1@0.5 by 0.5156 over the production model and passed the
frozen gate. The gate refused a second candidate (+0.0108). Rollback restored
the base model, and the exported bioimage.io package validated
([training evidence](docs/evidence/training_task_0015.md)).

**Built-in assistant.** A local Ollama model ran at no cost. On F2 it answered
"25 of 36 nuclei larger than 30 µm²", and on F1-S "158 of 160"; each answer
cited the run and the filter. pandas recounts agree for all six turns, and the
transcripts contain 0 uncited numbers
([assistant evidence](docs/evidence/agent_task_0009.md)).

**Batches, measurements, corrections.** A 20-image batch with one corrupted
file produced 19 runs and one structured `SOURCE_INVALID` error. It survived a
cancel from a second process and resumed only the missing items
([batch evidence](docs/evidence/batch_task_0007.md)). On a 49 516-object run,
the filter `area_um2 > 30 AND solidity > 0.9` returned 14 990 rows in the
Studio, over MCP and in pandas. The table jumped to its end in 190 ms
([measurements evidence](docs/evidence/measurements_task_0012.md)). Labels
edited in napari come back as a re-measured `manual-edit` child run
([napari evidence](docs/evidence/napari_task_0006.md),
[segmentation workbench evidence](docs/evidence/segmentation_task_0011.md)).

**Deployment.** On the RTX 3090, the F1-S plane takes 2.2 s per job in a warm
process (Cellpose 1.5 s), against 27–34 s for a fresh process. An Apptainer
SIF (755 MB) built from the CPU image segmented F2 with 36 objects
([deploy evidence](docs/evidence/deploy_task_0008.md)).

The [task index](docs/tasks/task_index.md) gives the delivery status of every
outcome card. The release notes are in
[docs/release/v0.1.0.md](docs/release/v0.1.0.md).

</details>

## Roadmap

Planned work, **not yet done**. Models named here are candidate integrations
under consideration; nothing below is supported in v0.1.0 and no performance
is claimed.

- **Containerised GPU server.** A GPU run of the CUDA image inside a container
  (deferred from v0.1.0; the GPU numbers above used the same pinned PyTorch
  build natively).
- **Object classifier accuracy.** v0.1.0 scores 0.790 (256 of 324 held-out
  objects) against its 0.80 target; better features and labelling rules for
  `merged` objects are next.
- **Modern scientific AI models as pluggable engines and assistants:**
  - Cellpose-SAM and newer Cellpose releases; micro-SAM (Segment Anything for
    microscopy) for interactive correction; SAM 2 for video and time-lapse;
  - StarDist and InstanSeg as further nucleus and cell engines;
  - CellSAM-style foundation segmenters;
  - Trackastra- and ultrack-style tracking for time-lapse;
  - self-supervised feature models (DINOv2-style embeddings) for phenotypic
    profiling next to the hand-crafted measurements;
  - virtual staining;
  - wider BioImage Model Zoo coverage beyond the single pinned model;
  - LLM agents (Claude, GPT-class and local models) driving whole analyses
    through the product MCP server, with the provenance of every agent action
    recorded in the run manifests.
- **3D and time-lapse.** Volumes and tracks instead of one plane at a time.
- **Cloud-scale OME-Zarr.** NGFF 0.5 and larger-than-memory images, read
  directly from object storage.
- **Plugin SDK.** A documented contract for third-party engines, readers and
  measurements.
- **Published CUDA image.** The CPU image is published with v0.1.0; the
  CUDA image is built and checked locally only.

## Looking for collaborators

The author, **Alex Kuu** (pen name of Oleksii Akhrimenko), is looking for
like-minded people who want reproducible, agent-ready bioimage analysis:

- **biologists with datasets** that the current pipeline should handle, or
  should learn to handle;
- **core facilities** willing to pilot it with real users;
- **bioimage analysts** who can review the measurements, statistics and
  defaults;
- **ML engineers** interested in adding engines from the roadmap;
- **MCP and agent builders** who want a real scientific tool to drive.

Please get in touch through
[GitHub Issues](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/issues)
for concrete problems and proposals, and
[GitHub Discussions](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/discussions)
for ideas, datasets and pilots.

## Limitations

- **Nuclei in 2D.** The pipeline segments and measures nuclei in one plane at
  a time; whole-cell segmentation, 3D and tracking are on the roadmap.
- **Most F1 results use the substitute F1-S.** Until 2026-12-18 the IDR pixel
  host `uk1s3.embassy.ebi.ac.uk` refused connections. EMBL-EBI now serves the
  same bucket from `livingobjects.ebi.ac.uk`, and the product reads from it.
  The live IDR results are recorded in the
  [fixture register](tests/fixtures/README.md#f1-idr-image-6001240): image
  6001240, 11 nuclei, reproducible label hash. The earlier evidence
  screenshots and timings stay on F1-S. IDR publishes OME-Zarr only for
  selected images (2 of 11 in dataset 7754); the other images return
  `SOURCE_INVALID` "no public OME-Zarr".
- **CI is new.** The first public CI runs were on 2026-12-21. The first run
  failed one Linux-only test (a test bug, fixed); the
  [second run](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50702778141) passed `lint`, `web`, `test` on Ubuntu and Windows,
  `docker` and `kubernetes`. A deliberately red check run is still open.
- **No containerised GPU run yet.** The CUDA image builds and runs on the
  CPU, but Docker Desktop on the development machine has no GPU backend. The
  GPU timings above used the same pinned PyTorch build natively. The
  Kubernetes Job ran in a kind cluster in [CI](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50702778141) on 2026-12-21 (Job
  succeeded, 36 objects on F2), without a GPU.
- **Paid provider not called.** The Anthropic provider of the built-in
  Assistant is tested only against recorded reply shapes; the Assistant was
  proven with a local Ollama model.
- **Open quality items.** The object-classifier gate (held-out accuracy
  ≥ 0.80) is not met. Under a larger protocol, frozen before evaluation, the
  BBBC039 images were split into 160 building and 40 held-out images. The
  classifier scored 256/324 = 0.790 on the held-out examples (Wilson 95 %
  0.743-0.831), in line with its cross-validated 0.790. Most errors are
  `merged` objects whose second nucleus is a tiny adjacent annotation
  ([training evidence](docs/evidence/training_task_0015.md)).
  Cellpose's size model estimates different diameters on GPU and CPU (49.3
  against 65.0 px at F1-S level 0), so reproducing a run on another device
  needs a fixed diameter ([deploy evidence](docs/evidence/deploy_task_0008.md)).
- **Single-user, local application.** It has no accounts or roles; see the
  security model under [Reference](#reference).
- **Tested platforms.** Windows 10 natively and Linux in containers; macOS
  and other MCP clients are untested (see [Compatibility](#compatibility)).

## Reference

<details>
<summary>Studio, command line and run directory</summary>

### Studio

Choose an image in the Images tab, select channel, Z and pyramid level, press
**Run segmentation**, then inspect labels, contours, objects, the
measurements preview, histogram and scatter. The **Engineering** toggle shows
the engineering tabs (Runs & Provenance, Evaluation, Batch & Jobs, MCP
Console, Deploy & CI); `Ctrl+K` opens the command palette. The interface is
available in English and Russian.

| Surface | What a user does there |
|---|---|
| **Studio: scientist tabs** | **Home**: preview a microscope folder (channels, roles, wells, pixel size), confirm a plate mapping, quick analysis, watch folder. **Experiment**: plate layout, conditions, exclusions with reasons, per-well statistics, dose–response, figures (SVG, PNG 300 dpi) and Methods text. **Images**: deep-zoom viewer with labels, contours, centroids, inspector, histogram and scatter. **Segmentation**: parameters, compare runs, QC flags, merge/split/paint corrections as child runs. **Measurements**: `bia.filter/1` filter builder over 50 000-row tables, linked charts, export. **Training**: teach Cellpose from corrections, active learning, model registry with a promotion gate, object classifier. **Assistant**: a built-in agent (local Ollama or the Anthropic API) that answers with cited runs |
| **Studio: engineering tabs** | **Runs & Provenance**: lineage graph, manifest diff, reproduce. **Evaluation**: F1/AP against ground truth, error overlays, MLflow. **Batch & Jobs**: batches with cancel and resume, IDR browsing. **MCP Console**: every MCP call with client, latency and byte sizes. **Deploy & CI**: target, GPU/CPU telemetry, queue, run-store prune, logs, CI status |
| **CLI `bia`** | Every operation above from a shell: `segment`, `batch`, `eval`, `compare`, `reproduce`, `experiment`, `train`, `models`, `classify`, `quick`, `watch`, `view` (napari) and more; JSON output and fixed exit codes |
| **Product MCP** | Ten tools and four resource templates; stdio (`run-mcp.bat`, `bia mcp`) or streamable HTTP at `/mcp` |
| **Containers and deployment** | CPU image with baked, SHA-256-pinned Cellpose weights and the bioimage.io model `affable-shark`; CUDA image; Kubernetes Job with a kind overlay; Apptainer definition and SLURM script; GitHub Actions CI with in-container smoke tests and an SBOM |

### Command line

```sh
bia demo-data                                         # writes the synthetic F2 image into the data root
bia demo-data --plate                                 # also the synthetic 6-well example plate and its layout CSV
bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
bia models pull                                       # bioimage.io model: download, verify SHA-256 pins, self-test
bia segment file:demo/f2_synthetic.ome.tif --engine bioimageio
bia models list                                       # pinned models, licences, cache state
bia runs --limit 5
bia show RUN_ID --filter "area_um2 > 30 and solidity >= 0.9" --sort area_um2 --desc
bia reproduce RUN_ID                                  # exit 0 only when the labels are identical
bia compare RUN_A RUN_B                               # count delta, area distributions, matched objects, manifest diff
bia fixtures fetch f3 && bia eval --gt f3 --segment-missing   # F1/AP against BBBC039 ground truth
bia batch --folder FOLDER --engine cellpose           # per-item status, --cancel and resume by idempotency key
bia inspect idr:6001240 --json                        # live IDR image from livingobjects.ebi.ac.uk
```

CLI exit codes: 0 success, 2 usage, 3 input, 4 engine, 5 busy or cancelled;
`--json` prints the domain model.

A remote OME-Zarr image works the same way. The default allow-list contains
`allencell.s3.amazonaws.com` as well as the IDR hosts, so the F1-S image needs
no extra setting:

```sh
bia segment zarr:https://allencell.s3.amazonaws.com/aics/nuc-morph-dataset/hipsc_fov_nuclei_timelapse_dataset/hipsc_fov_nuclei_timelapse_data_used_for_analysis/pcna_dna_dye_fov_timelapse_dataset/20230414_01/raw.ome.zarr --t 0 --channel 1 --z mid --level 2
```

To add another host, set `BIA_ALLOWED_HOSTS` to the complete comma-separated
list, because it replaces the default.

Each run is a directory `<runs_dir>/<run_id>/`:

| File | Content | Opens in |
|---|---|---|
| `labels.ome.tif` | Instance labels, uint16/uint32, YX, OME pixel size in µm, 0 = background | napari, Fiji, tifffile |
| `measurements.csv` | One row per object, `bia.measurements/1`: `*_px` in analysis-plane pixels, `*_um`/`*_um2` in physical units | pandas, R `read.csv`, Excel |
| `overlay.png` | Contours on the percentile-normalised plane, longest side ≤ 1024 px | any image viewer, MCP hosts |
| `manifest.json` | `bia.run/1` provenance: source, plane, raw-plane SHA-256, parameters, engine and model identity, versions, platform, stage timings, artifact SHA-256 | `bia reproduce`, any JSON tool |
| `run.log.jsonl` | Structured stage log | any JSON-lines tool |
| `labels.ome.zarr/` | Runs of a local OME-Zarr image only: NGFF 0.4 image plane with its `labels/segmentation` group | napari (`napari-ome-zarr`), `ome-zarr-py` |

### napari, corrections and training

napari is an optional extra (`uv sync --frozen --extra tracking --extra
napari`, which `build.bat` installs). It opens a run as three named layers at
the manifest's physical scale. Labels edited in napari, Fiji or any other tool
come back as a re-measured child run, and the original run never changes:

```sh
bia view RUN_ID                                       # napari window; --screenshot out.png captures it
bia import-labels RUN_ID edited_labels.tif           # OME-TIFF, TIFF, PNG or NPY of the same shape
```

Corrections are training data. With at least three corrected images in a
data-root folder, the Training tab's **Teach the model**, `train.bat` or `bia
train` fine-tunes the production Cellpose model in a worker process. It scores
the candidate on held-out images and registers it. Promotion needs the frozen
gate: F1@0.5 at least 0.03 better, and no image more than 0.02 worse.

```sh
bia fixtures fetch f4                                 # F4: 20 BBBC038 H&E images with masks (CC0)
bia train --project F4 --epochs 5 --dry-run           # split, base model and job plan
bia train --project F4 --device cuda                  # Ctrl+C stops with a checkpoint (stopped candidate)
bia models registry                                   # versions, status, gate, runs that used them
bia models promote v2                                 # --expected-revision N guards against concurrent edits
bia models rollback                                   # previous production model, for new runs only
bia models export v2                                  # bioimage.io package, validated and self-tested
bia classify train examples.csv --name shape          # run_id,label,class rows; >= 5 examples per class
bia classify apply CLASSIFIER_ID RUN_ID               # class column in measurements, class fractions
```

### Plates, quick analysis and vendor formats

Home previews a microscope folder under the data root. With no saved
experiment it offers two example projects: a synthetic 6-well plate generated
offline (`bia demo-data --plate`) and the BBBC013 96-well plate (a 32.4 MB
download, CC BY 3.0). Preset cards and `bia quick … --dry-run` show a time
estimate taken from earlier comparable runs in the store, and no number when
there are none. `bia quick f5/plate --preset marker-positive --dry-run --json`
prints the same detection and job plan without creating runs. `bia watch`
analyses files dropped into a folder. The Experiment tab and `bia experiment`
describe a plate, map images to wells, analyse the plate as one batch and
compare conditions per well; the well, not the cell, is the unit of analysis.
Vendor formats (CZI, ND2, LIF; OIR and VSI with a Java runtime) need the
optional extra `uv sync --frozen --extra microscope`:

```sh
bia fixtures fetch f5                                 # BBBC013 plate (CC BY 3.0) and one sample per vendor format
bia experiment create "BBBC013 plate 1"
bia experiment layout EXP --import layout.csv         # well,condition,compound,concentration,unit,replicate
bia experiment images EXP --folder f5/plate --confirm
bia experiment analyze EXP --nuclear 1 --marker 0
bia experiment exclude EXP H12 --reason "out of focus"
bia experiment stats EXP --test welch_games_howell --out results/   # figures, per_well.csv, tidy.csv, methods.txt, result.json
```

### Operations

The **Deploy & CI** tab shows the target, live GPU/CPU telemetry, the queue
and the run store. Its prune runs as a dry run first (`bia runs prune
--older-than DAYS [--apply]`). The tab also shows JSON logs and, when
`BIA_GITHUB_REPO` and `BIA_GITHUB_TOKEN` are set, the latest CI run.

</details>

<details>
<summary>Security model</summary>

Bioimage Agent Studio is a local, single-user application; there are no user
accounts or roles in this version.

- **Bind and authentication.** The server binds `127.0.0.1:8765` by default
  and then needs no token. It accepts only `Host` headers for `127.0.0.1`,
  `localhost` or `[::1]`, which protects against DNS rebinding. Any other
  bind always enforces a bearer token for `/api`, `/mcp` and WebSocket
  requests. The token comes from `BIA_TOKEN`, or the server generates it and
  prints a one-time launch link that sets an HttpOnly `SameSite=Strict`
  cookie. The web client is same-origin; no CORS headers are sent and the
  WebSocket `Origin` must match.
- **Remote data.** Only HTTPS hosts in the allow-list are read. Certificates
  are verified through the operating-system trust store. Timeouts are 10 s to
  connect and 60 s per chunk. A run reads at most 256 MiB, and a plane is
  limited to 4096 px and 64 MiB. `BIA_OFFLINE=true` disables every remote
  read.
- **Local files.** `file:` references must resolve inside `BIA_DATA_ROOT`,
  symlinks included. Runs are written only under `BIA_RUNS_DIR`, committed by
  an atomic rename and never modified afterwards.
- **MCP.** stdio needs no token; the HTTP endpoint follows the server rule
  above. Every MCP request is recorded with client, latency and byte sizes.
  Arguments are validated; failures return structured error codes
  (`SOURCE_FORBIDDEN`, `INPUT_TOO_LARGE`, ...).
- **Models.** Model files are pinned by SHA-256. Classifiers are stored in the
  skops format with a trusted-type allow-list, never as pickle.
- **Container.** The container runs as the non-root user `bia` (uid 10001)
  with no build tools. Model weights are read-only and checksum-verified at
  build time.
- **Telemetry.** None. The application sends requests only to the
  allow-listed image hosts and the pinned model hosts. It contacts the
  assistant provider and the GitHub API only when they are configured.

</details>

<details>
<summary>Configuration (<code>BIA_*</code> environment variables)</summary>

All settings are `BIA_*` environment variables (see
[`settings.py`](src/bioimage_agent/settings.py)):

| Variable | Default | Meaning |
|---|---|---|
| `BIA_HOME` | per-user data directory (`%LOCALAPPDATA%\AlexKuu\bioimage-agent`, `~/.local/share/bioimage-agent`) | Root of user-owned state |
| `BIA_RUNS_DIR`, `BIA_DATA_ROOT`, `BIA_CACHE_DIR` | `<home>/runs`, `<home>/data`, `<home>/cache` | Run store, readable images, remote metadata cache |
| `BIA_HOST`, `BIA_PORT` | `127.0.0.1`, `8765` | Bind address and port |
| `BIA_TOKEN` | unset | Bearer token; always enforced when set |
| `BIA_ALLOWED_HOSTS` | IDR hosts and `allencell.s3.amazonaws.com` | HTTPS hosts for remote images, comma-separated or as a JSON list; replaces the default |
| `BIA_OFFLINE` | `false` | Disable every remote source |
| `BIA_MAX_PLANE_SIDE`, `BIA_MAX_PLANE_BYTES`, `BIA_MAX_DOWNLOAD_BYTES` | 4096, 64 MiB, 256 MiB | Input limits |
| `BIA_MAX_LABELS_UPLOAD_BYTES` | 160 MiB | Largest edited label file accepted by `import-labels` |
| `BIA_QUEUE_CAPACITY` | 8 | Queued jobs besides the running one |
| `BIA_DEVICE` | `cpu` | `cpu`, `cuda` or `auto`; the device of segmentation requests that name none |
| `BIA_LOG_LEVEL` | `INFO` | Log level |
| `BIA_WEB_DIR` | packaged or repository `web/dist` | Built web client |
| `BIA_AGENT_PROVIDER`, `BIA_AGENT_MODEL` | unset | Built-in assistant: `ollama` (local, free; a tool-calling model pulled with `ollama pull`) or `anthropic` (paid Messages API, key from `ANTHROPIC_API_KEY`, never stored or logged). Unset: the input is disabled with a hint; the MCP Console works |
| `BIA_AGENT_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server of the `ollama` provider |
| `BIA_MODELS_DIR` | `<cache_dir>/models` | Pinned bioimage.io model files (`/opt/bia-models` in the image); in a checkout the test suite uses the git-ignored `.cache/models` unless `BIA_MODELS_DIR` or `BIA_CACHE_DIR` is set |
| `BIA_MLFLOW_URI`, `BIA_MLFLOW_UI_URL` | unset | MLflow tracking (extra `tracking`), for example `sqlite:///<path>/mlflow.db`, and the MLflow UI link of the Evaluation tab |
| `BIA_TRAINING_PYTHON` | the server's interpreter | Interpreter of the training worker process (needs the pinned Cellpose and a CPU or CUDA PyTorch) |
| `CELLPOSE_LOCAL_MODELS_PATH` | `~/.cellpose/models` | Cellpose weight directory (`/opt/cellpose-models` in the image) |
| `BIA_GITHUB_REPO`, `BIA_GITHUB_TOKEN`, `BIA_GITHUB_WORKFLOW` | unset, unset, `ci.yml` | CI pipeline panel: `owner/name`, a token with read access to Actions, the workflow file; without both the panel shows "Not configured" and GitHub is never contacted |
| `BIA_TELEMETRY_INTERVAL_S` | 5 | Resource telemetry sampling interval of `bia serve` (1–60 s) |
| `BIA_IMAGE_VARIANT` | unset (`cpu`/`cuda` in the images) | Image the server runs in, shown in the Deploy & CI tab |

</details>

<details>
<summary>Development and continuous integration</summary>

```sh
uv sync --frozen                                   # Python 3.12 environment from uv.lock
uv run --frozen pytest tests/product               # Python tests
uv run --frozen ruff check src tests/product scripts/build_product.py
pnpm --dir web install --frozen-lockfile
pnpm --dir web dev                                 # Vite on 127.0.0.1:5173, proxies /api, /mcp, /health to :8765
pnpm --dir web lint                                # ESLint, warnings fail
pnpm --dir web test                                # vitest
node web/scripts/check-catalogs.mjs                # English and Russian catalogs: parse and identical keys
python scripts/check_architecture.py               # import layer rules
python scripts/project_entrypoints.py check        # launchers match docs/project-entrypoints.json
```

Browser tests run against a live server (`run.bat` or `bia serve`).
`BIA_E2E_REF` and `BIA_E2E_RUN` choose the image and run, and
`BIA_E2E_CHANNEL=chrome` (or `msedge`) uses an installed browser:

```sh
pnpm --dir web exec playwright install chromium    # once, or set BIA_E2E_CHANNEL
BIA_E2E_REF=file:demo/f2_synthetic.ome.tif pnpm --dir web e2e
```

The README media come from `web/e2e/showcase.spec.ts`, which the normal e2e
run ignores. To regenerate them (about an hour on a CPU, mostly the plate
analysis; ffmpeg on `PATH` or in `FFMPEG`):

```sh
python scripts/make_showcase_media.py prepare --home ../showcase-home
python scripts/make_showcase_media.py record  --home ../showcase-home --out ../showcase-out
python scripts/make_showcase_media.py convert --out ../showcase-out
```

`record --grep "<regex>"` re-records some tests with a fresh server. The MCP
call log lives in server memory, so record `clip_mcp_agent` and the
`mcp-console` screenshot in the same pass.

The launchers are generated from
[docs/project-entrypoints.json](docs/project-entrypoints.json) with `python
scripts/project_entrypoints.py generate --replace`; edit the manifest, not the
BAT files. `scripts/mcp_smoke.py` records a cold MCP transcript against a real
entrypoint: initialize, tools/list, every tool, resources, failure cases and
byte sizes. With `--offline` it needs no network:

```sh
python scripts/mcp_smoke.py --offline --stdio-cmd "bia mcp --transport stdio" --out smoke.json
```

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push, pull
request and manual dispatch. It has read-only permissions, and every
third-party action is pinned to a commit SHA:

| Job | What it proves |
|---|---|
| `lint` | `ruff check`, `ruff format --check`, ESLint of `web/`, the English/Russian catalog check |
| `web` | vitest, `pnpm build`, a Playwright screenshot of the Images workspace on F2 served by `bia serve` |
| `test` | `pytest tests/product` on Ubuntu and Windows, then F2 through `bia segment` with the `baseline`, `cellpose` and `bioimageio` engines offline |
| `docker` | builds `docker/Dockerfile.cpu`, segments F2 with both engines inside the container without network, runs `scripts/mcp_smoke.py --offline` against `docker run -i ... mcp --transport stdio`, writes a CycloneDX SBOM |
| `kubernetes` | loads the CPU image into a kind cluster, validates `deploy/overlays/kind` and requires a succeeded `bia-segment` Job with objects in its log |
| `publish` | only for tags `v*` while the repository variable `PUBLISH_IMAGES` is `true`: pushes `ghcr.io/exprofi/alex-kuu-bioimage-agent:<version>` and `:latest` (CPU image) |

Each run uploads the artifacts `bia-run-f2`, `mcp-smoke`, `sbom`,
`overview-screenshot` and `kind-job-log`.
[`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) runs
`bia inspect` and `bia segment` on F1 (`idr:6001240`) every night. An IDR
outage fails with an "IDR unreachable" annotation, so it is not mistaken for a
regression.

Engineering rules for contributors and agents start at [AGENTS.md](AGENTS.md);
task cards follow the [task lifecycle](docs/TASK_LIFECYCLE.md).

```text
src/bioimage_agent/      Python package: domain/, sources/, engines/, measure, qc, pipeline, store, jobs,
                         batches, experiments, stats, training, registry, classifier, agent/, app,
                         api/, mcp_server/, cli
web/                     Studio client (Vite, React, TypeScript, i18next en/ru)
docker/                  Dockerfile.cpu, Dockerfile.cuda and the hash-locked CUDA layer
deploy/                  Kubernetes Job and kind overlay, Apptainer definition, SLURM script
schemas/                 bia.run/1, bia.events/1, bia.eval/1, bia.transcript/1, OpenAPI and more
scripts/                 build orchestration, schema export, MCP smoke, statistics parity, showcase media, checks
tests/product/           product tests; tests/fixtures/ fixture register
docs/                    specification, contracts, design concepts, task cards, evidence, release notes, media
```

</details>

<details>
<summary>Inside the package: module layers</summary>

```mermaid
flowchart TB
    browser["Studio web client<br/>React 19, OpenSeadragon, ECharts"]
    host["MCP host<br/>Claude Code, any MCP client"]
    shell["Shell user"]

    subgraph interface["Interface layer"]
        api["api<br/>REST, WebSocket events, static Studio"]
        mcp["mcp_server<br/>10 tools, /mcp streamable HTTP"]
        stdio["bia mcp --transport stdio<br/>run-mcp.bat, run-mcp.sh"]
        cli["cli<br/>bia, embeds its own App"]
    end

    app["app: App<br/>composition root, single state owner"]

    subgraph service["Service layer"]
        jobs["jobs, events, batches<br/>one compute worker, bounded queue"]
        pipeline["pipeline<br/>fetch, normalise, segment, measure, write"]
        store["store<br/>immutable run directories"]
        exps["projects, experiments, report"]
        training["training, registry"]
        agent["agent<br/>built-in assistant via ToolCaller port"]
    end

    subgraph leaf["Leaf layer"]
        sources["sources, render<br/>IDR, OME-Zarr, TIFF, PNG, CZI, ND2, LIF"]
        engines["engines<br/>Cellpose, bioimage.io, baseline"]
        measure["measure, qc, labels_io"]
        analysis["evaluation, stats, classifier,<br/>tracking, telemetry"]
    end

    domain["domain and settings<br/>types, error codes, ports, BIA_* settings"]

    runs[("Run store<br/>BIA_RUNS_DIR")]
    remote[("Allow-listed HTTPS<br/>OME-Zarr hosts")]
    local[("Local images<br/>BIA_DATA_ROOT")]

    browser -- "HTTP, WebSocket" --> api
    host -- "streamable HTTP" --> mcp
    host -- "stdio" --> stdio
    stdio -- "bridges to a running server,<br/>else embeds an App" --> mcp
    shell --> cli
    api --> app
    mcp --> app
    cli --> app
    app --> jobs & exps & training & agent
    jobs --> pipeline
    pipeline --> sources & engines & measure
    pipeline -- "atomic commit" --> store
    exps --> analysis
    training --> engines
    store --> runs
    sources --> remote & local
    leaf --> domain
```

</details>

## Citation, licences and acknowledgements

Bioimage Agent Studio is released under the [MIT licence](LICENSE). To cite
the software, use [CITATION.cff](CITATION.cff) (GitHub's "Cite this
repository" button reads it), and cite the models and datasets you used.

Data and models keep their own licences:

| Asset | Licence |
|---|---|
| IDR images, e.g. IDR 6001240 (study idr0062A, Blin et al. 2019) | Per IDR study; idr0062: CC BY 4.0, copyright Blin et al.; streamed, not redistributed |
| Allen Cell nuc-morph dataset (F1-S, Dixon et al. 2024) | Allen Institute for Cell Science Terms of Use; streamed, not redistributed |
| Synthetic F2, F2-XL and the 6-well example plate | Generated by this project (MIT) |
| BBBC039 (F3, b20, f3b, f3h), BBBC038 (F4), BBBC006 (F6) | CC0 1.0 |
| BBBC013 (F5) and OME vendor samples | CC BY 3.0 (Ilya Ravkin); CC BY 4.0 per sample creator |
| Cellpose `nuclei` weights | BSD-3-Clause (Cellpose) |
| bioimage.io `affable-shark` 1.2 | CC-BY-4.0 (Constantin Pape, EMBL Heidelberg) |

The screenshots and clips in [docs/media](docs/media) show IDR image 6001240
(CC BY 4.0, Blin et al.), the Allen Cell nuc-morph field `20230414_01` (Allen
Institute for Cell Science Terms of Use, Dixon et al. 2024), BBBC013 (CC BY
3.0, Ilya Ravkin), BBBC038 and BBBC039 (CC0) and the synthetic example plate.
The Broad Bioimage Benchmark Collection images are used as "image sets from
the Broad Bioimage Benchmark Collection [Ljosa et al., Nature Methods,
2012]".

Thanks to the teams behind the Image Data Resource, the Allen Institute for
Cell Science, the Broad Bioimage Benchmark Collection, Cellpose, the
BioImage Model Zoo, napari, OME-NGFF and OpenSeadragon, whose open data and
software this project builds on. [THIRD_PARTY.md](THIRD_PARTY.md) gives the
exact wording, the attributions and every runtime dependency; the
[fixture register](tests/fixtures/README.md) records fixture identities, URLs
and pins, and [docs/VERSIONS.md](docs/VERSIONS.md) lists the locked versions.

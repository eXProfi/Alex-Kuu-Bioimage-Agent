# Bioimage Agent Studio

Reproducible nuclei segmentation, measurement and plate statistics on open
microscopy images, driven from a dense browser workstation, a command line and
a product MCP server that an LLM host such as Claude can call.

Version 0.1.0, MIT licence. A portfolio case study: every number on this page
links to the evidence file it was measured in.

<img src="docs/evidence/publication_task_0010_f1s_overlay.png" width="420" alt="Cellpose contours of 167 nuclei on the Allen Cell nuc-morph field 20230414_01">

*167 nuclei segmented by Cellpose 3.1.1.3 `nuclei` on CPU in a public
OME-Zarr image (Allen Institute for Cell Science nuc-morph dataset, FOV
`20230414_01`, DNA dye, t 0, z 75, level 2, 0.580 µm per pixel). The same
command produced identical label hashes on 2026-12-09 and 2026-12-14, on
Windows and in the Linux container
([walkthrough](docs/evidence/publication_task_0010.md#3-cli-path-on-the-clone)).
Data: Dixon et al. (2024), bioRxiv, doi:10.1101/2024.06.28.601071, under the
[Allen Institute for Cell Science Terms of Use](https://www.allencell.org/terms-of-use.html).
This image substitutes for the preferred IDR image, whose pixel host is
unreachable from the development network; see
[Limitations](#limitations-and-open-owner-gates).*

**Contents:**
[Problem](#the-problem-and-who-it-serves) ·
[What it does](#what-it-does) ·
[Architecture](#architecture) ·
[Quick start](#quick-start) ·
[MCP setup](#connect-an-mcp-host) ·
[Results](#results) ·
[Limitations](#limitations-and-open-owner-gates) ·
[Usage reference](#usage-reference) ·
[Security](#security-model) ·
[Configuration](#configuration) ·
[Development and CI](#development-and-continuous-integration) ·
[Licences and citation](#licences-and-citation)

## The problem and who it serves

A bench scientist brings a folder of microscope files from an experiment with
conditions and replicates and asks, for example, "does the drug move FKHR into
the nucleus, and at what dose?". Answering takes several tools that do not
share state: a viewer, a segmentation model, a spreadsheet, a statistics
package and, increasingly, an LLM assistant whose numbers nobody can trace.
Results are hard to reproduce because the plane, normalisation, model weights
and parameters are rarely recorded together.

Bioimage Agent Studio keeps that whole path in one application with one state
owner:

- **Bench and imaging scientists** use the scientist tabs (Home, Experiment,
  Images, Segmentation, Measurements, Training, Assistant) to go from a folder
  or a plate to per-well statistics, figures and a Methods paragraph, and to
  correct segmentations and teach the model from those corrections.
- **Research software and AI engineers** use the engineering tabs (Runs &
  Provenance, Evaluation, Batch & Jobs, MCP Console, Deploy & CI), the `bia`
  CLI, the container images and the MCP server to compare engines against
  ground truth, batch datasets, deploy on GPU, Kubernetes or HPC, and audit
  every agent call.
- **LLM hosts** (Claude Code, Claude Desktop or the built-in assistant) call
  the same operations through ten typed MCP tools; every number in an answer
  cites a run ID and a filter that pandas can recheck.

Every segmentation is an immutable run directory: OME-TIFF labels for napari
and Fiji, a CSV table for pandas, R and Excel, a review overlay and a
`bia.run/1` provenance manifest that `bia reproduce` replays to an identical
label hash.

## What it does

| Surface | What a user does there |
|---|---|
| **Studio: scientist tabs** | **Home**: preview a microscope folder (channels, roles, wells, pixel size), confirm a plate mapping, quick analysis, watch folder. **Experiment**: plate layout, conditions, exclusions with reasons, per-well statistics, dose–response, figures (SVG, PNG 300 dpi) and Methods text. **Images**: deep-zoom viewer with labels, contours, centroids, inspector, histogram and scatter. **Segmentation**: parameters, compare runs, QC flags, merge/split/paint corrections as child runs. **Measurements**: `bia.filter/1` filter builder over 50 000-row tables, linked charts, export. **Training**: teach Cellpose from corrections, active learning, model registry with a promotion gate, object classifier. **Assistant**: a built-in agent (local Ollama or the Anthropic API) that answers with cited runs |
| **Studio: engineering tabs** | **Runs & Provenance**: lineage graph, manifest diff, reproduce. **Evaluation**: F1/AP against ground truth, error overlays, MLflow. **Batch & Jobs**: batches with cancel and resume, IDR browsing. **MCP Console**: every MCP call with client, latency and byte sizes. **Deploy & CI**: target, GPU/CPU telemetry, queue, run-store prune, logs, CI status |
| **CLI `bia`** | Every operation above from a shell: `segment`, `batch`, `eval`, `compare`, `reproduce`, `experiment`, `train`, `models`, `classify`, `quick`, `watch`, `view` (napari) and more; JSON output and fixed exit codes |
| **Product MCP** | Ten tools — `overview`, `find_images`, `inspect_image`, `segment`, `job`, `measurements`, `segment_batch`, `compare_runs`, `experiment_stats`, `models` — and resources for run CSV, overlay, manifest and experiment files; stdio (`run-mcp.bat`, `bia mcp`) or streamable HTTP at `/mcp` |
| **Containers and deployment** | CPU image with baked, SHA-256-pinned Cellpose weights and the bioimage.io model `affable-shark`; CUDA image; Kubernetes Job with a kind overlay; Apptainer definition and SLURM script; GitHub Actions CI with in-container smoke tests and an SBOM |

The Images workspace on the substitute F1 image
([task_0002 evidence](docs/tasks/done/task_0002_first_slice.md#result)):

<img src="docs/evidence/images_task_0002_en.png" width="900" alt="Images workspace of the Studio with a Cellpose run on the Allen Cell field">

## Architecture

```mermaid
flowchart TB
    browser["Studio web client<br/>React 19, OpenSeadragon, ECharts"]
    host["MCP host<br/>Claude Code, Claude Desktop"]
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

Dependencies point inward: `domain` imports nothing from the package; leaf
modules import only `domain` and `settings`; services build on leaves; `app`
composes everything; `api`, `mcp_server` and `cli` reach the work only through
`App`, so a run started by an agent appears live in the open Studio.
[`scripts/check_architecture.py`](scripts/check_architecture.py) enforces the
layers on every build. The frozen module contracts are in the
[connection packet](docs/contracts/bia_connection_packet.md); product behaviour
is in the [technical specification](docs/TECHNICAL_SPECIFICATION.md); the
interface concepts are in [docs/design](docs/design/README.md).

## Quick start

```sh
git clone https://github.com/OWNER/Alex-Kuu-Bioimage-Agent.git
cd Alex-Kuu-Bioimage-Agent
```

### Docker demo (CPU, offline, no GPU or API key)

Build the CPU image once (about 2.2 GB; the build downloads and SHA-256-checks
the Cellpose weights and the bioimage.io model), then segment the synthetic
demo image with one command and no network:

```sh
docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .
docker run --rm --network none --entrypoint sh bioimage-agent:cpu \
  -c "bia demo-data && bia segment file:demo/f2_synthetic.ome.tif --engine cellpose"
```

The output ends with `objects: 36` and `area_um2: median 35.88  mean 40.99`
([walkthrough](docs/evidence/publication_task_0010.md#2-docker-demo-with-the-existing-cpu-image)).
Once the owner has published the image, use
`ghcr.io/OWNER/alex-kuu-bioimage-agent:0.1.0` instead of `bioimage-agent:cpu`
and skip the build.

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
container port 8765. If you publish another host port, change the port in the
link. Runs persist in `bia-runs`. To use your own images, mount them read-only
with `-v "<folder>:/data:ro"`. Both engines also run offline:

```sh
docker run --rm --network none -v bia-data:/data -v bia-runs:/runs bioimage-agent:cpu \
  segment file:demo/f2_synthetic.ome.tif --engine bioimageio --json
```

### Local run (Windows, Linux, macOS)

Prerequisites: [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer with
pnpm (`corepack enable pnpm`), and any Python 3.10+ on `PATH` to start the
build script (uv installs the locked Python 3.12 environment into `.venv`).
A missing tool stops the build with the exact install command.

```bat
build.bat
run.bat
```

```sh
./build.sh
./run.sh
```

`build.bat` runs [`scripts/build_product.py`](scripts/build_product.py):
`uv sync --frozen --extra tracking --extra napari --extra microscope`, `pnpm install
--frozen-lockfile`, the English/Russian catalog check, `ruff check`, `ruff
format --check`, ESLint, `pytest`, `vitest` and the web build into `web/dist`.
The first failing step stops the build with its exit code. `run.bat` starts
`bia serve` on `http://127.0.0.1:8765` and opens the browser once
`/health/ready` answers. It forwards `--no-browser`, `--port 8770` and the
other `bia serve` options. Without `web/dist`, the server still serves the API
and MCP, but `/` answers 503 "Web client not built". The first Cellpose run
downloads the pinned weights from cellpose.org unless they are cached.
`bia models pull` fetches and self-tests the bioimage.io model. The launchers
work from any working directory and from paths with spaces or non-ASCII
characters, and they return the exact exit code. The POSIX scripts mirror
them.

Then, in a second shell (`.venv\Scripts\bia` on Windows, `.venv/bin/bia` on
POSIX):

```sh
bia demo-data
bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
bia reproduce RUN_ID                                  # exit 0 only when the labels are identical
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

The server has ten tools and four resource templates:
`bia://runs/{run_id}/measurements.csv`, `…/overlay.png`, `…/manifest.json`
and `bia://experiments/{experiment_id}/files/{key}/{name}`. A cold
`tools/list` takes 8096 bytes. Start with `overview`; its answer names the
next call. Errors are tool errors whose text is
`{"code","message","field","recovery"}`.

`run-mcp.bat`, `run-mcp.sh` and `bia mcp --transport stdio` proxy to a running
Studio when `/health/ready` answers and that Studio serves the same run store
and data root. The host's runs then appear live in the open Studio.
Otherwise they serve an embedded application over stdio. A Studio of another
`BIA_HOME` on the same port is never bridged silently: the process embeds its
own application and logs a warning that names both stores (set `BIA_PORT` or
`--server-url` to reach the intended Studio). The launchers need the `.venv`
that `build.bat` or `build.sh` creates.

**Claude Code**, stdio through the launcher. BAT files require `cmd /c` and
an absolute path. The Studio's Assistant panel shows the same command with the
exact path of the running installation:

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

**Claude Desktop** (`claude_desktop_config.json`), native or container:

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
file:demo/f2_synthetic.ome.tif?" — every number in the answer is traceable to a
run ID and a filter. The recorded Claude Code session on the substitute F1
image is in [nl_session_task_0002.md](docs/evidence/nl_session_task_0002.md).

## Results

All measurements were taken on the development workstation: Windows 10, on
CPU unless a row names the RTX 3090 GPU. Each paragraph links to its evidence
file.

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

| | | |
|---|---|---|
| <img src="docs/evidence/evaluation_task_0005_evaluation.png" width="280" alt="Evaluation tab"><br>[Evaluation](docs/evidence/evaluation_task_0005_evaluation.png) | <img src="docs/evidence/experiment_task_0014_studio.png" width="280" alt="Experiment tab"><br>[Experiment](docs/evidence/experiment_task_0014_studio.png) | <img src="docs/evidence/experiment_task_0014_f5_dose_response.png" width="280" alt="Dose-response figure"><br>[Dose–response figure](docs/evidence/experiment_task_0014_f5_dose_response.png) |
| <img src="docs/evidence/training_task_0015_w8.png" width="280" alt="Training tab"><br>[Training](docs/evidence/training_task_0015_w8.png) | <img src="docs/evidence/agent_task_0009_assistant.png" width="280" alt="Assistant tab"><br>[Assistant](docs/evidence/agent_task_0009_assistant.png) | <img src="docs/evidence/deploy_task_0008_studio.png" width="280" alt="Deploy and CI tab"><br>[Deploy & CI](docs/evidence/deploy_task_0008_studio.png) |
| <img src="docs/evidence/home_task_0013_w6_en.png" width="280" alt="Home tab with F5 plate results"><br>[Home](docs/evidence/home_task_0013_w6.md) | <img src="docs/evidence/measurements_task_0012.png" width="280" alt="Measurements tab"><br>[Measurements](docs/evidence/measurements_task_0012.png) | <img src="docs/evidence/segmentation_task_0011_w2.png" width="280" alt="Segmentation tab"><br>[Segmentation](docs/evidence/segmentation_task_0011_w2.png) |

The [task index](docs/tasks/task_index.md) gives the delivery status of every
outcome card. The release notes are in
[docs/release/v0.1.0.md](docs/release/v0.1.0.md).

## Limitations and open owner gates

- **Most F1 results use the substitute F1-S.** Until 2026-12-18 the IDR pixel
  host `uk1s3.embassy.ebi.ac.uk` refused connections. EMBL-EBI now serves the
  same bucket from `livingobjects.ebi.ac.uk`, and the product reads from it.
  The live IDR results are recorded in the
  [fixture register](tests/fixtures/README.md#f1-idr-image-6001240): image
  6001240, 11 nuclei, reproducible label hash. The earlier screenshots and
  timings stay on F1-S. IDR publishes OME-Zarr only for selected images (2
  of 11 in dataset 7754); the other images return `SOURCE_INVALID` "no public
  OME-Zarr".
- **GitHub CI has never run.** The workflows exist, and the commands of each
  job were executed locally. The project has no GitHub repository yet, so the
  first green run, its artifacts and the GHCR images need the owner's approval
  ([owner checklist](docs/release/OWNER_PUBLISH_CHECKLIST.md)).
- **No containerised GPU run yet.** The CUDA image builds and runs on the
  CPU, but Docker Desktop on the development machine has no GPU backend. A GPU
  run inside a container is planned for a later version; the GPU timings above
  used the same pinned PyTorch build natively. The kind Kubernetes Job is
  wired into CI and its containers were run under the Job's security settings
  in Docker, but no cluster has run it yet.
- **Paid provider not called.** The Anthropic provider of the Assistant is
  tested only against recorded reply shapes. A live call needs the owner's
  key and approval.
- **Open quality items.** The object-classifier gate (held-out accuracy
  ≥ 0.80) is not met. Under a larger protocol, frozen before evaluation, the
  BBBC039 images were split into 160 building and 40 held-out images. The
  classifier scored 256/324 = 0.790 on the held-out examples (Wilson 95 %
  0.743-0.831), in line with its cross-validated 0.790. Most errors are
  `merged` objects whose second nucleus is a tiny adjacent annotation.
  Changing the labelling rule or threshold is an owner decision
  ([training evidence](docs/evidence/training_task_0015.md)).
  Cellpose's size model estimates different diameters on GPU and CPU (49.3
  against 65.0 px at F1-S level 0), so reproducing a run on another device
  needs a fixed diameter ([deploy evidence](docs/evidence/deploy_task_0008.md)).
- **Single-user, local application.** It has no accounts or roles; see the
  [security model](#security-model).

## Usage reference

### Studio

Choose an image in the Images tab, select channel, Z and pyramid level, press
**Run segmentation**, then inspect labels, contours, objects, the
measurements preview, histogram and scatter. The **Engineering** toggle shows
the engineering tabs; `Ctrl+K` opens the command palette. The MCP Console tab
lists every MCP call with client, latency and byte sizes. The interface is
available in English and Russian.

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
bia inspect idr:6001240 --json                        # IDR image (pixel host currently unreachable, see Limitations)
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
there are none.
`bia quick f5/plate --preset marker-positive --dry-run --json` prints the same
detection and job plan without creating runs. `bia watch` analyses files
dropped into a folder. The Experiment tab and `bia experiment` describe a
plate, map images to wells, analyse the plate as one batch and compare
conditions per well; the well, not the cell, is the unit of analysis. Vendor
formats (CZI, ND2, LIF; OIR and VSI with a Java runtime) need the optional
extra `uv sync --frozen --extra microscope`:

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

## Security model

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

## Configuration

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

## Development and continuous integration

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
| `publish` | only for tags `v*` while the repository variable `PUBLISH_IMAGES` is `true`: pushes `ghcr.io/<owner>/<repository>:<version>` and `:latest` (CPU image) |

Each run uploads the artifacts `bia-run-f2`, `mcp-smoke`, `sbom`,
`overview-screenshot` and `kind-job-log`.
[`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) runs
`bia inspect` and `bia segment` on F1 (`idr:6001240`) every night. An IDR
outage fails with an "IDR unreachable" annotation, so it is not mistaken for a
regression. The status badge will be added once the GitHub repository exists.

Engineering rules for contributors and agents start at [AGENTS.md](AGENTS.md);
task cards follow the [task lifecycle](docs/TASK_LIFECYCLE.md).

Project layout:

```text
src/bioimage_agent/      Python package: domain/, sources/, engines/, measure, qc, pipeline, store, jobs,
                         batches, experiments, stats, training, registry, classifier, agent/, app,
                         api/, mcp_server/, cli
web/                     Studio client (Vite, React, TypeScript, i18next en/ru)
docker/                  Dockerfile.cpu, Dockerfile.cuda and the hash-locked CUDA layer
deploy/                  Kubernetes Job and kind overlay, Apptainer definition, SLURM script
schemas/                 bia.run/1, bia.events/1, bia.eval/1, bia.transcript/1, OpenAPI and more
scripts/                 build orchestration, schema export, MCP smoke, statistics parity, checks
tests/product/           product tests; tests/fixtures/ fixture register
docs/                    specification, contracts, design concepts, task cards, evidence, release notes
```

## Licences and citation

Bioimage Agent Studio is released under the [MIT licence](LICENSE). Data and
models keep their own licences:

| Asset | Licence |
|---|---|
| IDR images, e.g. IDR 6001240 (study idr0062A) | Per IDR study; idr0062: CC BY 4.0, copyright Blin et al. |
| Allen Cell nuc-morph dataset (F1-S) | Allen Institute for Cell Science Terms of Use; streamed, not redistributed |
| Synthetic F2 and F2-XL | Generated by this project (MIT) |
| BBBC039 (F3, b20), BBBC038 (F4) | CC0 1.0 |
| BBBC013 (F5) and OME vendor samples | CC BY 3.0 (Ilya Ravkin); CC BY 4.0 per sample creator |
| Cellpose `nuclei` weights | BSD-3-Clause (Cellpose) |
| bioimage.io `affable-shark` 1.2 | CC-BY-4.0 (Constantin Pape, EMBL Heidelberg) |

[THIRD_PARTY.md](THIRD_PARTY.md) gives the exact wording, the attributions and
every runtime dependency. The [fixture register](tests/fixtures/README.md)
records fixture identities, URLs and pins, and
[docs/VERSIONS.md](docs/VERSIONS.md) lists the locked versions. To cite this
software, use [CITATION.cff](CITATION.cff).

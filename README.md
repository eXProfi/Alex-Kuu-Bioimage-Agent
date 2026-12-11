# Bioimage Agent Studio

Reproducible nuclei segmentation and measurement on open microscopy images,
driven from a dense browser workstation, a command line and a product MCP
server that an LLM host can call.

Give it an image reference — an IDR image ID, an OME-Zarr URL on an
allow-listed HTTPS host, or a TIFF/OME-TIFF/PNG/OME-Zarr file in your data
folder — pick a plane, and it segments nuclei with Cellpose, a pinned BioImage Model Zoo
model or a deterministic baseline engine, measures every object in physical units, flags doubtful
objects and stores the result as an immutable run directory: OME-TIFF labels
for napari and Fiji, a CSV table for pandas, R and Excel, a review overlay PNG
and a provenance manifest that `bia reproduce` replays to identical label
hashes. The Studio, the CLI and the MCP server call the same application
operations on the same state, so a run started by an agent appears live in
the Studio.

Status: the first vertical slice (task_0002) is in progress — Images
workspace, MCP Console call log, CLI, product MCP and the CPU container. Its
card and the planned capabilities are listed in the
[task index](docs/tasks/task_index.md).

## Quick start

### Docker (CPU, no GPU or API key needed)

```sh
docker build -f docker/Dockerfile.cpu -t bioimage-agent:cpu .
docker run --rm -p 127.0.0.1:8765:8765 -v bia-runs:/runs bioimage-agent:cpu
# open the printed http://127.0.0.1:8765/?token=... link
```

The container binds `0.0.0.0` so the published port works, therefore every
request needs the bearer token. When `BIA_TOKEN` is not set the server creates
one and prints a one-time launch link; opening it stores the token in an
HttpOnly cookie. Pass `-e BIA_TOKEN=<secret>` to choose it yourself. Runs persist
in the `bia-runs` volume; mount local images read-only with
`-v "<folder>:/data:ro"`. The image contains the Cellpose `nuclei` weights
and the pinned bioimage.io model `affable-shark` (each file SHA-256-pinned in
the engine code; the model passes its own test at build time), so segmentation
also works offline:

```sh
docker run --rm --network none -v bia-data:/data -v bia-runs:/runs bioimage-agent:cpu demo-data
docker run --rm --network none -v bia-data:/data -v bia-runs:/runs bioimage-agent:cpu \
  segment file:demo/f2_synthetic.ome.tif --engine cellpose --json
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
`scripts/lock_cuda_layer.py --check`). The Studio's **Deploy & CI** tab shows
which target the server runs on, live GPU/CPU telemetry, the queue, the run
store with a dry-run-first prune (`bia runs prune --older-than DAYS [--apply]`),
the JSON logs and, when `BIA_GITHUB_REPO` and `BIA_GITHUB_TOKEN` are set, the
latest CI run. Measurements: [deploy evidence](docs/evidence/deploy_task_0008.md).

### Windows (native)

```bat
build.bat
run.bat
run-mcp.bat
train.bat --project F4 --dry-run
```

`build.bat` checks the English and Russian UI catalogs, then runs
[`scripts/build_product.py`](scripts/build_product.py): `uv sync --frozen --extra tracking --extra napari`,
`pnpm install --frozen-lockfile`, catalog check, `ruff check`, `ruff format
--check`, ESLint, `pytest`, `vitest` and the web build into `web/dist`; the first failing step stops the build with its
exit code. `run.bat` starts `bia serve` on `http://127.0.0.1:8765` and opens the
browser once `/health/ready` answers (`run.bat --no-browser`, `--port 8770` and
the other `bia serve` options are forwarded). `run-mcp.bat` is the stdio MCP
server for an MCP host. `train.bat` runs `bia train` (the Training tab's
Teach the model; arguments are forwarded). The launchers work from any working directory and from
paths with spaces or non-ASCII characters, and return the exact exit code.

Prerequisites: [uv](https://docs.astral.sh/uv/), Node.js 22.12 or newer with
pnpm (`corepack enable pnpm`), and any Python 3.10+ on `PATH` to start the
build script (uv installs the locked Python 3.12 environment into `.venv`).
A missing tool stops the build with the exact install command.

### Linux and macOS

```sh
./build.sh
./run.sh
./run-mcp.sh
./train.sh --project F4 --dry-run
```

The POSIX scripts mirror the BAT launchers (`.venv/bin/python`, same steps,
same exit codes).

## Using it

From the Studio: choose an image in the Images tab, select channel, Z and
pyramid level, press **Run segmentation**, then inspect labels, contours,
objects, the measurements preview, histogram and scatter. The MCP Console tab
lists every MCP call with client, latency and byte sizes.

From the command line (`.venv\Scripts\bia` on Windows, `.venv/bin/bia` on POSIX,
`bia` in the container):

```sh
bia demo-data                                         # writes the synthetic F2 image into the data root
bia segment file:demo/f2_synthetic.ome.tif --engine cellpose
bia models pull                                       # bioimage.io model: download, verify SHA-256 pins, self-test
bia segment file:demo/f2_synthetic.ome.tif --engine bioimageio
bia models list                                       # pinned models, licences, cache state
bia runs --limit 5
bia show RUN_ID --filter "area_um2 > 30 and solidity >= 0.9" --sort area_um2 --desc
bia reproduce RUN_ID                                  # exit 0 only when the labels are identical
bia inspect idr:6001240 --json
```

napari is an optional extra (`uv sync --frozen --extra tracking --extra napari`,
which `build.bat` installs). It opens a run as three named layers at the
manifest's physical scale (`image` with the run's contrast, `labels`,
`centroids` carrying the measurement table as point features). Labels edited
and saved in napari, Fiji or any tool come back as a re-measured child run;
the original run is never changed:

```sh
bia view RUN_ID                                       # napari window; --screenshot out.png captures it
bia import-labels RUN_ID edited_labels.tif           # OME-TIFF, TIFF, PNG or NPY of the same shape
```

Corrections (manual-edit child runs) are training data. With at least three
corrected images of a data-root folder, the Training tab's **Teach the model**
or `bia train` fine-tunes the production Cellpose model in a worker process,
scores the candidate against the production model on the held-out images and
registers it; promotion needs the frozen gate (F1@0.5 at least 0.03 better, no
image more than 0.02 worse), and later runs record the model version:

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

The child run's engine is `manual-edit`; its manifest records the parent run,
the file name and SHA-256 and the added, removed and changed labels. The
Studio header's **Open in napari** starts the same viewer on the server
machine (loopback-bound servers only) and `POST
/api/runs/RUN_ID/import-labels?filename=NAME` accepts the file over REST.

Home previews a microscope folder under the Studio data root. Enter its
relative path, for example `f5/plate`, then scan to inspect channels and
plate positions. To print the same detection with a marker-positive job
plan without creating runs, use
`bia quick f5/plate --preset marker-positive --dry-run --json`.

Plate experiments (Experiment tab, task_0014): describe a plate (conditions,
replicates, exclusions with reasons), map a plate folder to wells, analyse it
as one batch and compare conditions per well (Kruskal–Wallis + Dunn with Holm
by default, Welch ANOVA + Games–Howell as option, Cliff's delta, 4PL IC50 with
95 % CI, QC), with SVG and PNG (300 dpi) figures, a tidy table for pandas, R
and Prism and a Methods text. Vendor formats (CZI, ND2, LIF; OIR and VSI with a
Java runtime) need the optional extra `uv sync --frozen --extra microscope`:

```sh
bia fixtures fetch f5                                 # BBBC013 plate (CC BY 3.0) and one sample per vendor format
bia experiment create "BBBC013 plate 1"
bia experiment layout EXP --import layout.csv         # well,condition,compound,concentration,unit,replicate
bia experiment images EXP --folder f5/plate --confirm
bia experiment analyze EXP --nuclear 1 --marker 0
bia experiment exclude EXP H12 --reason "out of focus"
bia experiment stats EXP --test welch_games_howell --out results/   # figures, per_well.csv, tidy.csv, methods.txt, result.json
```

A remote OME-Zarr image works the same way. The reachable public image used
for the first-slice proof is recorded in the
[fixture register](tests/fixtures/README.md) with its licence, levels and
chosen plane:

```sh
set BIA_ALLOWED_HOSTS=uk1s3.embassy.ebi.ac.uk,idr.openmicroscopy.org,allencell.s3.amazonaws.com
bia segment zarr:https://allencell.s3.amazonaws.com/aics/nuc-morph-dataset/hipsc_fov_nuclei_timelapse_dataset/hipsc_fov_nuclei_timelapse_data_used_for_analysis/pcna_dna_dye_fov_timelapse_dataset/20230414_01/raw.ome.zarr --t 0 --channel 1 --z mid --level 2
```

(`export BIA_ALLOWED_HOSTS=...` on POSIX.) CLI exit codes: 0 success, 2 usage,
3 input, 4 engine, 5 busy or cancelled; `--json` prints the domain model.

Each run is a directory `<runs_dir>/<run_id>/`:

| File | Content | Opens in |
|---|---|---|
| `labels.ome.tif` | Instance labels, uint16/uint32, YX, OME pixel size in µm, 0 = background | napari, Fiji, tifffile |
| `measurements.csv` | One row per object, `bia.measurements/1`: `*_px` in analysis-plane pixels, `*_um`/`*_um2` in physical units | pandas, R `read.csv`, Excel |
| `overlay.png` | Contours on the percentile-normalised plane, longest side ≤ 1024 px | any image viewer, MCP hosts |
| `manifest.json` | `bia.run/1` provenance: source, plane, raw-plane SHA-256, parameters, engine and model identity, versions, platform, stage timings, artifact SHA-256 | `bia reproduce`, any JSON tool |
| `run.log.jsonl` | Structured stage log | any JSON-lines tool |
| `labels.ome.zarr/` | Runs of a local OME-Zarr image only: NGFF 0.4 image plane with its `labels/segmentation` group (downloaded from the Studio as a ZIP) | napari (`napari-ome-zarr`), `ome-zarr-py`, any NGFF 0.4 reader |

## Connect an MCP host

The product MCP server has six tools — `overview`, `find_images`,
`inspect_image`, `segment`, `job`, `measurements` — and resources
`bia://runs/{run_id}/measurements.csv`, `bia://runs/{run_id}/overlay.png` and
`bia://runs/{run_id}/manifest.json`. Start with `overview`; its answer names the
next call. Errors are tool errors whose text is
`{"code","message","field","recovery"}`. `run-mcp.bat` / `bia mcp --transport stdio`
proxies to a running Studio when `/health/ready` answers and that Studio serves
the same run store and data root as the launching settings, so the host's runs
appear in the open Studio; otherwise it serves an embedded application over
stdio. A Studio of another `BIA_HOME` on the same port is never bridged to
silently: the process embeds its own application and logs a warning that names
both stores (set `BIA_PORT` or `--server-url` to reach the intended Studio).

Claude Code (stdio through the launcher; `cmd /c` and an absolute path are required
for BAT files). The Studio's Assistant panel shows a ready-to-copy command with the
exact interpreter and server URL of the running installation:

```sh
claude mcp add bioimage-agent -- cmd /c "C:\path\to\Alex-Kuu-Bioimage-Agent\run-mcp.bat"
```

Claude Code against a running Studio (streamable HTTP; add
`--header "Authorization: Bearer <token>"` when the server uses a token):

```sh
claude mcp add --transport http bioimage-agent http://127.0.0.1:8765/mcp
```

Claude Desktop (`claude_desktop_config.json`), native or container:

```json
{
  "mcpServers": {
    "bioimage-agent": {
      "command": "cmd",
      "args": ["/c", "C:\\path\\to\\Alex-Kuu-Bioimage-Agent\\run-mcp.bat"]
    },
    "bioimage-agent-docker": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "-v", "bia-runs:/runs", "bioimage-agent:cpu", "mcp", "--transport", "stdio"]
    }
  }
}
```

On Linux and macOS use `"command": "/path/to/Alex-Kuu-Bioimage-Agent/run-mcp.sh"`
with no arguments. Try: "How many nuclei larger than 30 µm² are in the demo
image?" — every number in the answer is traceable to a run ID and a filter.

## Architecture

```mermaid
flowchart LR
    browser["Studio web client<br/>React 19, OpenSeadragon, ECharts"]
    host["MCP host<br/>Claude Code, Claude Desktop"]
    proxy["bia mcp --transport stdio<br/>run-mcp.bat, run-mcp.sh"]
    cli["bia CLI<br/>embeds its own App"]

    subgraph server["bia serve: one Python process"]
        api["api<br/>REST and WebSocket events"]
        mcp["mcp_server<br/>streamable HTTP at /mcp"]
        app["App<br/>composition root and single state owner"]
        jobs["jobs and events<br/>one compute worker, bounded queue"]
        pipeline["pipeline<br/>fetch, normalize, segment, postprocess, measure, write"]
        sources["sources and render<br/>IDR, OME-Zarr, TIFF, PNG; tiles"]
        engines["engines<br/>Cellpose nuclei, bioimage.io, baseline"]
        measure["measure, qc, labels_io"]
    end

    store[("Run store<br/>BIA_RUNS_DIR")]
    remote[("Allow-listed HTTPS<br/>OME-Zarr hosts")]
    local[("Local images<br/>BIA_DATA_ROOT")]

    browser -- "HTTP, WebSocket" --> api
    host -- "streamable HTTP" --> mcp
    host -- "stdio" --> proxy -- "HTTP /mcp" --> mcp
    api --> app
    mcp --> app
    app --> jobs --> pipeline
    pipeline --> sources & engines & measure
    pipeline -- "atomic commit" --> store
    app -- "reads, watches" --> store
    cli -- "writes runs" --> store
    sources --> remote & local
```

Dependencies point inward: `domain` (types, error codes, ports) imports nothing
from the package; sources, engines, measurement and rendering import only
`domain` and `settings`; the job, event and store services build on them; `app`
composes everything; `api`, `mcp_server` and `cli` reach the work only through
`App`. [`scripts/check_architecture.py`](scripts/check_architecture.py) enforces
these layers on every build. The frozen module contracts are in the
[connection packet](docs/contracts/bia_connection_packet.md); product behaviour
is specified in the [technical specification](docs/TECHNICAL_SPECIFICATION.md).

The interface design is documented as generated concepts (not screenshots of
the running product) in [docs/design](docs/design/README.md); evidence
screenshots of the running Studio are added by task_0002.

![Images workspace design concept (generated, not a screenshot)](docs/design/workspace_overview_v1.png)

## Data sources and licences

| Source | Use | Licence |
|---|---|---|
| [Image Data Resource](https://idr.openmicroscopy.org) OME-Zarr (EMBL-EBI) | `idr:<id>` references; default example IDR 6001240 (idr0062A) | Per study, recorded with the image |
| Allen Institute for Cell Science, nuc-morph dataset (public S3) | Reachable substitute nuclei image for the first-slice proof | [Allen Cell Terms of Use](https://www.allencell.org/terms-of-use.html): non-commercial research use with attribution |
| Synthetic nuclei image F2 | Offline tests, demo data, container offline check | Generated by this project |
| Cellpose `nuclei` weights (cellpose.org) | Default segmentation model, baked into the image | BSD-3-Clause (Cellpose) |
| bioimage.io model `affable-shark` 1.2, TorchScript ([BioImage Model Zoo](https://bioimage.io)) | Engine `bioimageio`, baked into the image; pins in [VERSIONS](docs/VERSIONS.md) | CC-BY-4.0 (Constantin Pape, EMBL Heidelberg) |

Fixture identities, URLs and the recorded IDR outage are in
[tests/fixtures/README.md](tests/fixtures/README.md). Software licences of the
runtime dependencies are in [THIRD_PARTY.md](THIRD_PARTY.md); locked versions
are in [docs/VERSIONS.md](docs/VERSIONS.md).

## Security model

Bioimage Agent Studio is a local, single-user application; there are no user
accounts or roles in this version.

- **Bind and authentication.** The server binds `127.0.0.1:8765` by default and
  then needs no token; it accepts only `Host` headers for `127.0.0.1`,
  `localhost` or `[::1]` (DNS-rebinding protection). Any other bind always
  enforces a bearer token for `/api`, `/mcp` and WebSocket requests, taken from
  `BIA_TOKEN` or generated and printed as a one-time launch link that sets an
  HttpOnly `SameSite=Strict` cookie. The web client is same-origin; no CORS
  headers are sent and WebSocket `Origin` must match.
- **Remote data.** Only HTTPS hosts in the allow-list (`BIA_ALLOWED_HOSTS`,
  comma-separated, replaces the default IDR hosts) are read, with certificate
  verification, 10 s connect / 60 s per-chunk timeouts, at most 256 MiB per run
  and a 4096 px / 64 MiB plane limit. `BIA_OFFLINE=true` disables every remote
  read.
- **Local files.** `file:` references must resolve (symlinks included) inside
  `BIA_DATA_ROOT`; runs are written only under `BIA_RUNS_DIR`, committed by an
  atomic rename and never modified afterwards.
- **MCP.** stdio needs no token; the HTTP endpoint follows the server rule above.
  Every MCP request is recorded with client, latency and byte sizes and shown in
  the MCP Console. Arguments are validated; failures return structured error
  codes (`SOURCE_FORBIDDEN`, `INPUT_TOO_LARGE`, ...).
- **Container.** Runs as the non-root user `bia` (uid 10001) with no build
  tools; model weights are read-only and checksum-verified at build time.
- **Telemetry.** None. Nothing leaves the machine except requests to the
  allow-listed image hosts.

## Configuration

All settings are `BIA_*` environment variables (see
[`settings.py`](src/bioimage_agent/settings.py)):

| Variable | Default | Meaning |
|---|---|---|
| `BIA_HOME` | per-user data directory (`%LOCALAPPDATA%\AlexKuu\bioimage-agent`, `~/.local/share/bioimage-agent`) | Root of user-owned state |
| `BIA_RUNS_DIR`, `BIA_DATA_ROOT`, `BIA_CACHE_DIR` | `<home>/runs`, `<home>/data`, `<home>/cache` | Run store, readable images, remote metadata cache |
| `BIA_HOST`, `BIA_PORT` | `127.0.0.1`, `8765` | Bind address and port |
| `BIA_TOKEN` | unset | Bearer token; always enforced when set |
| `BIA_ALLOWED_HOSTS` | IDR hosts and `allencell.s3.amazonaws.com` | HTTPS hosts for remote images, comma-separated or as a JSON list |
| `BIA_OFFLINE` | `false` | Disable every remote source |
| `BIA_MAX_PLANE_SIDE`, `BIA_MAX_PLANE_BYTES`, `BIA_MAX_DOWNLOAD_BYTES` | 4096, 64 MiB, 256 MiB | Input limits |
| `BIA_MAX_LABELS_UPLOAD_BYTES` | 160 MiB | Largest edited label file accepted by `import-labels` |
| `BIA_QUEUE_CAPACITY` | 8 | Queued jobs besides the running one |
| `BIA_DEVICE` | `cpu` | `cpu`, `cuda` or `auto`; the device of segmentation requests that name none |
| `BIA_LOG_LEVEL` | `INFO` | Log level |
| `BIA_WEB_DIR` | packaged or repository `web/dist` | Built web client |
| `BIA_AGENT_PROVIDER`, `BIA_AGENT_MODEL` | unset | Built-in assistant (Assistant tab): `ollama` (local, free; e.g. a tool-calling model pulled with `ollama pull`) or `anthropic` (paid Messages API, key from `ANTHROPIC_API_KEY`, never stored or logged). Unset: the input is disabled with a hint; the MCP Console works |
| `BIA_AGENT_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama server of the `ollama` provider |
| `BIA_MODELS_DIR` | `<cache_dir>/models` | Pinned bioimage.io model files (`/opt/bia-models` in the image); in a checkout the test suite uses the git-ignored `.cache/models` unless `BIA_MODELS_DIR` or `BIA_CACHE_DIR` is set; set `BIA_MODELS_DIR=.cache/models` to share it with the CLI and server |
| `BIA_TRAINING_PYTHON` | the server's interpreter | Interpreter of the training worker process (needs the pinned Cellpose and a CPU or CUDA PyTorch) |
| `CELLPOSE_LOCAL_MODELS_PATH` | `~/.cellpose/models` | Cellpose weight directory (`/opt/cellpose-models` in the image) |
| `BIA_GITHUB_REPO`, `BIA_GITHUB_TOKEN`, `BIA_GITHUB_WORKFLOW` | unset, unset, `ci.yml` | CI pipeline panel: `owner/name`, a token with read access to Actions, the workflow file; without both the panel shows "Not configured" and GitHub is never contacted |
| `BIA_TELEMETRY_INTERVAL_S` | 5 | Resource telemetry sampling interval of `bia serve` (1–60 s; one hour of history is kept in memory) |
| `BIA_IMAGE_VARIANT` | unset (`cpu`/`cuda` in the images) | Image the server runs in, shown in the Deploy & CI tab |

## Development

```sh
uv sync --frozen                                   # Python 3.12 environment from uv.lock
uv run --frozen pytest tests/product               # Python tests
uv run --frozen ruff check src tests/product scripts/build_product.py
pnpm --dir web install --frozen-lockfile
pnpm --dir web dev                                 # Vite on 127.0.0.1:5173, proxies /api, /mcp, /health to :8765
pnpm --dir web lint                                # ESLint (typescript-eslint, react-hooks), warnings fail
pnpm --dir web test                                # vitest
node web/scripts/check-catalogs.mjs                # English and Russian catalogs: parse and identical keys
python scripts/check_architecture.py               # import layer rules
python scripts/project_entrypoints.py check        # launchers match docs/project-entrypoints.json
```

Browser tests run against a live server (`run.bat` or `bia serve`). `BIA_E2E_REF`
and `BIA_E2E_RUN` choose the image and run; `BIA_E2E_CHANNEL=chrome` (or `msedge`)
uses an installed browser instead of Playwright's own Chromium build:

```sh
pnpm --dir web exec playwright install chromium    # once, or set BIA_E2E_CHANNEL
BIA_E2E_REF=file:demo/f2_synthetic.ome.tif pnpm --dir web e2e
```

The launchers are generated from [docs/project-entrypoints.json](docs/project-entrypoints.json)
with `python scripts/project_entrypoints.py generate --replace`; edit the
manifest, not the BAT files. `scripts/mcp_smoke.py` records the cold MCP
transcript (initialize, tools/list, calls, byte sizes) against a real
entrypoint; `--offline` writes the F2 demo image with `bia demo-data` and needs
no network; `--experiment EXP` also calls `experiment_stats` for both test
families and reads a CSV and a PNG figure of the result as resources:

```sh
python scripts/mcp_smoke.py --offline --stdio-cmd "bia mcp --transport stdio" --out smoke.json
```

Engineering rules for contributors and agents start at
[AGENTS.md](AGENTS.md); task cards follow the [task lifecycle](docs/TASK_LIFECYCLE.md).

## Continuous integration

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs on every push, pull
request and manual dispatch (a newer push to the same pull request cancels the
older run). It uses only read access to the repository, and every third-party
action is pinned to a commit SHA.

| Job | What it proves |
|---|---|
| `lint` | `ruff check` and `ruff format --check` on the paths of `scripts/build_product.py`, ESLint of `web/`, the English/Russian catalog check |
| `web` | vitest, `pnpm build`, then a Playwright screenshot of the Images workspace on the F2 demo image with a baseline run, served by `bia serve` |
| `test` | `pytest tests/product` on Ubuntu and Windows, then F2 through `bia segment` with the `baseline`, `cellpose` and `bioimageio` engines in offline mode; the Cellpose weights and the bioimage.io model are cached under keys derived from their pins in `engines/cellpose.py` and `engines/bioimageio.py`, and `bia models pull` verifies and self-tests the model |
| `docker` | builds `docker/Dockerfile.cpu` with the GitHub Actions layer cache, runs `bia demo-data` and `bia segment --engine cellpose` and `--engine bioimageio` on F2 inside the container without network, runs `scripts/mcp_smoke.py --offline` against `docker run -i ... mcp --transport stdio`, and writes a CycloneDX SBOM of the image |
| `kubernetes` | builds the CPU image, starts a kind cluster (`helm/kind-action`, pinned by commit), loads the image, validates `deploy/overlays/kind` with a server-side dry run, runs the `bia-segment` Job on F2 and requires a succeeded run with objects in the Job log (artifact `kind-job-log`) |

Artifacts of each run: `bia-run-f2` (the run directory with manifest, labels,
measurements and overlay, plus the CLI JSON), `mcp-smoke` (the MCP transcript),
`sbom` (CycloneDX JSON) and `overview-screenshot` (the Studio screenshot).

[`.github/workflows/nightly.yml`](.github/workflows/nightly.yml) runs every
night and on manual dispatch, never on pull requests: `bia inspect` and
`bia segment --engine cellpose` on F1 (`idr:6001240`) from the public IDR. When
IDR is unreachable the run fails with an "IDR unreachable" annotation and job
summary, so an outage is not mistaken for a regression.

Publishing the image to GHCR (`ghcr.io/<owner>/<repository>:<version>` and
`:latest`) is configured in the `publish` job, the only job with
`packages: write`. It runs only for tags `v*` and only while the repository
variable `PUBLISH_IMAGES` is `true`, which the owner sets once publication is
approved. The status badge is added to this README when the GitHub repository
exists.

## Project structure

```text
src/bioimage_agent/      Python package (bia CLI, server, MCP)
  domain/                types, error codes, ports
  sources/ render.py     image readers (IDR, OME-Zarr, TIFF, PNG) and tile rendering
  engines/               Cellpose, bioimage.io and baseline segmentation
  measure.py qc.py labels_io.py fixtures.py
  store.py jobs.py events.py pipeline.py paging.py filters.py environment.py
  app.py                 composition root and single state owner
  api/ mcp_server/ cli.py interfaces
web/                     Studio client (Vite, React, TypeScript, i18next en/ru)
docker/Dockerfile.cpu    multi-stage CPU image (Dockerfile.cuda: the CUDA variant)
deploy/                  Kubernetes Job and kind overlay, Apptainer definition, SLURM script
schemas/                 bia.run/1, bia.events/1, OpenAPI
scripts/                 build orchestration, schema export, MCP smoke, checks
tests/product/           product tests; tests/fixtures/ fixture register
docs/                    specification, contracts, design concepts, tasks
```

## Roadmap

The [task index](docs/tasks/task_index.md) lists every outcome card: CI with
in-container smoke tests (task_0003), a pinned bioimage.io engine (task_0004),
evaluation and MLflow (task_0005), napari round trip (task_0006), batch jobs
(task_0007), GPU, Kubernetes and Apptainer (task_0008), a built-in assistant
(task_0009), publication (task_0010), and the scientist workflows:
segmentation workbench, measurements, quick analysis, experiment statistics and
training (task_0011 to task_0015).

## Licence

Bioimage Agent Studio is released under the [MIT licence](LICENSE) (also declared in
`pyproject.toml`). Third-party software and data licences are listed in
[THIRD_PARTY.md](THIRD_PARTY.md).

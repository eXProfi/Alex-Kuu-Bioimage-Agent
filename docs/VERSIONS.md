# Reviewed versions

Version pins identify reviewed upstream packages, not proof that a server is
connected, running or exercised in this checkout. Keep tool runtimes separate
from product dependencies. Setup and upgrades require their own authorized task.

| Component | Reviewed version | Meaning |
|---|---|---|
| Python tooling | 3.10+ | Template tooling minimum; product/tool servers may require newer interpreters. |
| jsonschema | See `requirements-dev.txt` | Direct validation dependency; not a production lockfile. |
| Graphify | See `.graphify-version` | Reviewed package reference; no implicit install or graph coverage. |
| Headroom | See `.headroom-version` | Reviewed package reference; no implicit proxy or server setup. |
| Rust stable | 1.100.0 (`0ef1bc386`, compiler date 2026-11-09) | Stable channel manifest dated 2026-11-12; use only for a selected Rust product. |
| Obsidian application | 1.15.1 | Official desktop release published 2026-11-12; app installation is optional for Markdown file access. |
| `obsidian-mcp` | 2.0.1 | npm package version; Node.js 22+, MIT; third-party file-based server, separate from the app. |
| Caveman | 4.1.0 source package | Vendored commit `b4ee71d557d96e3cbc14f88fa6e953a1362865f5`; main revision after release tag v4.1.0. |

## Product runtime (Bioimage Agent Studio, task_0002)

Locked versions of the product, read on 2026-12-09 from `uv.lock` (Python,
resolved for Python 3.12, CPU PyTorch index) and `web/pnpm-lock.yaml` (web).
The lockfiles are the source of truth; this table names the packages that
matter for behaviour, provenance and licences ([THIRD_PARTY](../THIRD_PARTY.md)).

| Component | Locked version | Meaning |
|---|---|---|
| Python | 3.12 (`requires-python >=3.12,<3.13`) | Product interpreter; uv installs it for `.venv`, the image uses `python:3.12-slim-bookworm`. |
| uv | 0.11.26 | Produced `uv.lock`; pinned in `docker/Dockerfile.cpu` as `ghcr.io/astral-sh/uv:0.11.26` with index digest `sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5`. |
| Cellpose | 3.1.1.3 | Default engine, `nuclei` model. |
| Cellpose `nuclei` weights | `nucleitorch_0` SHA-256 `89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303`; `size_nucleitorch_0.npy` SHA-256 `a79107c9f284b569dd65f3a7363014d613a3403241c062822f07b6f026b4d3ef` | Downloaded by Cellpose 3.1.1.3 from `https://www.cellpose.org/models/` on 2026-12-09; the image build verifies both hashes. |
| PyTorch | 2.15.0+cpu (`uv.lock`); 2.15.0+cu132 (CUDA image) | CPU build from `https://download.pytorch.org/whl/cpu`; the CUDA image replaces it with the hash-locked layer `docker/cuda/requirements-cu132.txt` (section below). |
| psutil | 7.2.2 (`psutil>=7.2,<8`, task_0008) | Host telemetry of the Deploy & CI tab; already in the lock through napari's tree, so the lock change only adds it to the product's own dependencies. |
| NumPy, SciPy, scikit-image | 2.0.2, 1.18.1, 0.26.0 | Arrays, baseline engine, measurements. |
| pandas | 3.1.2 | Measurement tables. |
| zarr, numcodecs, fsspec, aiohttp | 3.4.2, 0.17.1, 2026.9.0, 3.14.5 | Remote and local OME-Zarr (NGFF 0.4, zarr v2 layout). |
| tifffile, imagecodecs, Pillow | 2026.4.11, 2026.3.6, 13.0.0 | TIFF/OME-TIFF, compression, PNG. |
| opencv-python-headless, fastremap, fill-voids | 5.1.0.95, 1.21.0, 2.1.2 | Cellpose dependencies. |
| FastAPI, Starlette, Uvicorn | 0.166.0, 1.10.0, 0.56.0 | Server and REST/WebSocket API. |
| mcp | 2.3.0 | Official MCP Python SDK. |
| Pydantic, pydantic-settings | 2.14.4, 2.16.4 | Domain models and settings. |
| httpx, Typer, platformdirs | 0.29.0, 0.29.3, 4.14.10 | HTTP client, CLI, data directory. |
| Ruff, pytest, jsonschema | 0.17.6, 9.2.0, 4.26.0 | Development group only (not in the image). |
| Node.js | 22.12 or newer (`engines`); image build stage `node:24-bookworm-slim`; development machine 24.22.1 | Web build only; not in the runtime image. |
| pnpm | 10.34.0 (`packageManager`, through Corepack) | Web dependency manager. |
| React, React DOM | 19.3.1 | Web UI. |
| OpenSeadragon | 6.1.1 | Image and label viewer. |
| Apache ECharts, ZRender | 6.1.0, 6.1.0 | Charts. |
| TanStack Query, Table, Virtual | 5.108.7, 9.3.1, 3.14.33 | Server state and the measurement table. |
| i18next, react-i18next | 27.2.11, 18.0.3 | English and Russian catalogs. |
| zustand, lucide-react | 5.1.0, 1.89.0 | Presentation state, icons. |
| `@fontsource/inter`, `@fontsource/jetbrains-mono` | 5.3.1, 5.3.1 | Bundled fonts. |
| Vite, TypeScript, Vitest | 8.4.2, 7.0.2, 5.1.2 | Web build and unit tests. |
| Playwright, `@axe-core/playwright` | 1.65.2, 4.14.1 | Screenshots and accessibility scan. |
| napari, napari-ome-zarr, PyQt6 (optional extra `napari`, task_0006) | 0.10.0 (`napari[pyqt6]>=0.6,<0.11`), 0.10.0 (`>=0.10,<0.11`), 6.12.1 | `bia view`, Open in napari and the OME-Zarr labels reader; installed by `uv sync --extra napari` and the local build gate, not by CI or the CPU image. The lock change is additive (no locked version of an existing package moved). On Windows napari renders only in a shown window, so `bia view --screenshot` needs a desktop session. |
| Matplotlib | 3.11.2 (`matplotlib>=3.9`) | Experiment figures (task_0014), Agg backend, SVG with text kept as text and PNG at 300 dpi. |
| bioio readers (optional extra `microscope`, task_0014) | bioio 4.0.1, bioio-czi 5.0.1, bioio-nd2 2.5.0, bioio-lif 3.2.0, bioio-bioformats 1.3.2 (scyjava 1.12.5, jgo 3.3.3, JPype1 1.8.1) | CZI, ND2, LIF natively; OIR and VSI through Bio-Formats. Installed with `uv sync --extra microscope`, not by default and not in the CPU image. |
| Bio-Formats (Java, extra `microscope`) | `ome:formats-gpl` 8.5.0 | Pinned in `sources/microscope.py`; fetched by jgo from Maven Central and `artifacts.openmicroscopy.org` into `<cache_dir>/bioformats` on first use, with `fetch="never"` for the JRE (Java 11+ from `JAVA_HOME` or PATH; verified with Oracle JDK 21.0.8). Without Java, OIR/VSI return `READER_UNAVAILABLE`. |
| scikit-posthocs, statsmodels | 0.19.0, 0.15.0 | Development group only: the independent statistics check (`scripts/stats_parity.py`, `tests/product/test_experiments.py`). |
| MLflow (optional extra `tracking`, task_0005) | 3.18.1 (`mlflow>=3.18,<4`) | Run and evaluation tracking when `BIA_MLFLOW_URI` is set; installed with `uv sync --extra tracking`, not part of the default environment or the CPU image. MLflow 3.18 refuses the legacy `file:` store, so local tracking uses `sqlite:///<path>/mlflow.db`. Its pin `cryptography<51` moved the locked cryptography from 51.0.1 to 50.0.2 for every install. |

## CUDA image and deployment tools (task_0008)

Read on 2026-12-10.

| Component | Version | Meaning |
|---|---|---|
| PyTorch CUDA build | 2.15.0+cu132 from `https://download.pytorch.org/whl/cu132` | PyTorch 2.15.0 publishes CUDA wheels only for CUDA 13.2 (`cu132`) and 13.4 (`cu134`). cu132 is the oldest, so it needs the oldest driver (CUDA 13.x, R580+). Architectures sm_75 to sm_120, including the RTX 3090 (sm_86). |
| NVIDIA runtime wheels | cuda-toolkit 13.2.2, cuda-bindings 13.5.1, nvidia-cudnn-cu13 9.26.0.51, nvidia-cublas 13.4.1.3, nvidia-nccl-cu13 2.30.7, triton 3.9.0 and 13 more | The torch cu132 dependency set. All are pinned with SHA-256 hashes in `docker/cuda/requirements-cu132.txt`, for Linux x86_64 manylinux_2_28 and Python 3.12. |
| Driver check on the development machine | NVIDIA 591.86 (reports CUDA 13.1), RTX 3090 24 GB | torch 2.15.0+cu132 runs on it through CUDA minor-version compatibility: `torch.cuda.is_available()` is true, cuDNN 92600, and Cellpose inference ran (evidence `docs/evidence/deploy_task_0008.md`). |
| kind / kubectl (CI) | kind v0.33.0, kubectl v1.37.1 (defaults of the action) | The cluster for the CI `kubernetes` job. |
| `helm/kind-action` | v1.15.2 = commit `ea822c7bf1874f08e5a491df991c228edffc3376` | Pinned by SHA in `.github/workflows/ci.yml`. The tag-to-commit mapping was verified with `gh api repos/helm/kind-action/git/ref/tags/v1.15.2` (object type `commit`). |
| Apptainer | 1.6.0 (`ghcr.io/apptainer/apptainer:1.6.0`, used for the local SIF proof) | Builds `deploy/apptainer.def`; the SLURM script also accepts SingularityCE. |
| kubeconform, shellcheck, actionlint | v0.7.0, v0.11.0, 1.7.7 (official container images, local checks only) | Validate the manifests (Kubernetes 1.33 schemas, `-strict`), `deploy/slurm/segment.sbatch` and the workflow. |

Lock strategy for CUDA. A single `uv.lock` cannot carry both torch builds for
the same platform. Two layouts were tried:

- Extra-scoped indexes (`cpu` and `cuda` extras). Without an extra, torch then
  resolves from PyPI.
- A CPU index without a scope next to an extra-scoped CUDA index. uv rejects
  this as "conflicting indexes for package torch".

The CUDA layer is therefore a separate, hash-locked requirements file:

- It holds only the packages that `uv.lock` does not have, plus `torch`
  itself, so every shared package keeps its `uv.lock` version.
- `scripts/lock_cuda_layer.py` regenerates it with
  `uv pip compile --generate-hashes` for Linux x86_64 and Python 3.12.
- `scripts/lock_cuda_layer.py --check` fails if `uv.lock` and the layer
  disagree, or if `docker/Dockerfile.cuda` does not install the layer with
  the PyTorch cu132 index (`--extra-index-url https://download.pytorch.org/whl/cu132
  --index-strategy unsafe-best-match`: torch+cu132 exists only there and the
  NVIDIA wheels only on PyPI; the hashes still pin every file).
- `--check --resolve` also dry-runs that install for Linux x86_64 and
  Python 3.12; the CI lint job runs it.

The image build runs three steps:

1. `uv sync --frozen --no-install-package torch`.
2. `uv pip install --require-hashes --no-deps` of the layer, with the PyTorch
   cu132 index as an extra index.
3. `uv sync --inexact --no-install-package torch`. This step keeps the CUDA
   torch and verifies the rest against `uv.lock`, and `uv pip check` then
   checks the whole environment.

## Pinned bioimage.io model (engine `bioimageio`, task_0004)

The pins live in `src/bioimage_agent/engines/bioimageio.py` (`AFFABLE_SHARK`),
the single pin source. `bia models pull`, the Docker image build and the CI test
job all verify against it; this table repeats it for review. Read on 2026-12-10.

| Field | Value |
|---|---|
| RDF ID | `affable-shark` (BioImage Model Zoo; name "NucleiSegmentationBoundaryModel") |
| RDF version | `1.2` (format_version 0.5.7; zoo artifact version `v0`) |
| Licence | CC-BY-4.0 (model by Constantin Pape, EMBL Heidelberg; trained with torch-em on Data Science Bowl 2018 fluorescence nuclei) |
| Weights format | `torchscript` (the RDF also offers `pytorch_state_dict`, which would import the package's `unet.py`; not used) |
| Source | `https://hypha.aicell.io/bioimage-io/artifacts/affable-shark/files/<name>?version=v0` |
| `rdf.yaml` | 4,656 bytes, SHA-256 `d918f2015f272d3a146ac7dfc4c25486377f6d6703bc1b3421f531c7b3a2ba15` (equals the zoo collection's `file_sha256`) |
| `weights-torchscript.pt` | 115,899,173 bytes, SHA-256 `8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0` (equals the RDF's declared `sha256`; recorded as `engine.model.sha256`) |
| `test_input_0.npy` | 262,272 bytes, SHA-256 `c29bd6e16e3f7856217b407ba948222b1c2a0da41922a0f79297e25588614fe2` |
| `test_output_0.npy` | 524,416 bytes, SHA-256 `510181f38930e59e4fd8ecc03d6ea7c980eb6609759655f2d4a41fe36108d5f5` |
| Self-test tolerance | RDF declares none; `bioimageio.spec` defaults: rtol 1e-3, atol 1e-3, at most 100 mismatched elements per million |
| Post-processing | Seeded watershed of torch-em `watershed_from_components`: seeds `foreground - boundary > 0.5` (8-connected), mask `foreground > 0.5`, then `min_size_px`; recorded in `engine.effective_params.postprocessing` |

Choice. Of the zoo's 2-D nuclei models with TorchScript or state-dict weights,
`affable-shark` is the most used one under a permissive licence whose output
becomes instances without outside code (StarDist-style models need polygon NMS
outside the RDF; `naked-rabbit` carries the SAM licence, `happy-elephant` a
non-commercial one, `sneaky-panda` is 3-D, `merry-gorilla` needs the Cellpose
architecture code, `romantic-shark` duplicates `affable-shark`).

Runtime decision: `bioimageio.core` 0.12.0 with `bioimageio.spec` 0.5.15.0
(`bioimageio.core>=0.12,<0.13` in `pyproject.toml`). It pays off: the spec loads
and validates the RDF, and the core applies the declared preprocessing
(`zero_mean_unit_variance`), runs the TorchScript adapter, and tiles with the
declared halo, so none of that is reimplemented. The package-level
`bioimageio.core.test_model` is not used because it insists on file-IO checks
of every package file (covers, documentation, the state-dict weights and
`unet.py`, about 232 MB); the engine instead runs the same reproduction steps
(preprocess, whole-tensor forward, postprocess, `np.isclose` with the RDF
tolerance) on the four pinned files. Cost, read from `uv lock`: 18 packages
added, none changed or removed: bioimageio-core 0.12.0, bioimageio-spec
0.5.15.0, cloudpickle 3.1.3, dask 2026.11.0, distro 1.9.0, dnspython 2.9.2,
email-validator 2.4.0, exceptiongroup 1.3.2, genericache 0.5.2, locket 1.0.0,
loguru 0.8.0, markdown 3.11.4, partd 1.4.2, ruyaml 0.91.0, toolz 1.2.0,
win32-setctime 1.2.1 (Windows only), xarray 2026.9.0, zipp 4.1.2.

The Docker Hub tags `python:3.12-slim-bookworm` and `node:24-bookworm-slim`
could not be checked against Docker Hub from the development machine on
2026-12-09 (its TLS certificate failed verification there); the first image
build records their digests.

## Upstream verification

Release metadata was checked on 2026-11-15 in Europe/Kyiv (2026-11-14 UTC).
These are a reviewed snapshot, not a promise that the versions remain latest.

- Rust: [official stable manifest](https://static.rust-lang.org/dist/channel-rust-stable.toml).
- Obsidian: [official v1.15.1 release](https://github.com/obsidianmd/obsidian-releases/releases/tag/v1.15.1)
  and [desktop metadata](https://raw.githubusercontent.com/obsidianmd/obsidian-releases/master/desktop-releases.json).
- `obsidian-mcp`: [npm version metadata](https://registry.npmjs.org/obsidian-mcp/latest)
  and [source repository](https://github.com/StevenStavrakis/obsidian-mcp).
  npm reports 2.0.1 while the repository's latest tagged release is v2.0.0;
  npm is the version source here. No REST plugin is required for this server.
  [Optional setup and verification](OBSIDIAN_MCP.md) uses the pinned package.
- Caveman: [release metadata](https://api.github.com/repos/JuliusBrussee/caveman/releases/latest)
  and [vendored commit](https://github.com/JuliusBrussee/caveman/commit/b4ee71d557d96e3cbc14f88fa6e953a1362865f5).

Runtime acceptance is separate: successful initialize/list/call proves only the
actual tested package, configured root and operation. Release metadata alone
does not prove a connected host, real UI, product MCP or binary compatibility.

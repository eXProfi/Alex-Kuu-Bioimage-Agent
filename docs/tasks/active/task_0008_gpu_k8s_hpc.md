# task_0008 — GPU image, Kubernetes Job and Apptainer for HPC

## Status
blocked

## Goal
Show that the same product runs on a GPU workstation, on Kubernetes and on an
HPC node, with measured GPU latency.

## Requirements
R-14; capability row "Containerised execution"; depends on task_0003.

## Scope
`docker/Dockerfile.cuda`, `deploy/k8s/job.yaml` and a values-free kustomize
overlay, `deploy/apptainer.def`, `deploy/slurm/segment.sbatch`, CI job with
kind running the CPU image as a Kubernetes Job; web: Deploy section of
`docs/design/panel_batch_deploy_v1.png` (compute targets, CI pipeline,
resource telemetry, queue gauge, run store with prune, JSON logs) and the
Overview telemetry sparklines.

## Acceptance
On the local RTX 3090 the CUDA image segments F1 within 5 s (hypothesis
recorded with the measured value either way). A kind cluster in CI runs the
Kubernetes Job and the job log shows a succeeded run. `apptainer build` from
the CPU image produces a SIF that runs `bia segment` on F2; the sbatch script
is syntax-checked. Optional: evaluate Cellpose-SAM (Cellpose 4) on GPU and
record quality and latency against Cellpose 3.

## Contracts
Image tags `cpu`, `cuda`; volume layout `/runs`, `/data`, `/models`.

## Checks
GPU timing in the manifest; kind job log; SIF run.

## Risks
CUDA base image size; driver compatibility recorded in `docs/VERSIONS.md`.

## Result
Implemented 2026-12-10 (`docs/evidence/deploy_task_0008.md`, GPU timing JSON
and three viewed screenshots). Delivered: `docker/Dockerfile.cuda` with a
separate hash-locked CUDA layer (`docker/cuda/requirements-cu132.txt`, torch
2.15.0+cu132, checked by `scripts/lock_cuda_layer.py --check`; one `uv.lock`
cannot hold both torch builds), `deploy/k8s` Job, PVC and kustomize overlay
(kubeconform strict 5/5 valid), `deploy/apptainer.def`,
`deploy/slurm/segment.sbatch`, the CI `kubernetes` job on kind, and the
Deploy & CI tab: compute targets, GPU/CPU sparklines, CI panel
(`BIA_GITHUB_REPO` plus `BIA_GITHUB_TOKEN`, not-configured state otherwise),
telemetry with 5/15/60 min windows, queue gauge, run store with a
preview-bound prune (`bia runs prune`, REST; parents of kept runs and of
queued jobs protected; prune also removes the deleted runs' saved filters)
and the JSON log ring. Proven here:
- Apptainer 1.6.0 SIF from the CPU image runs `segment` on F2 (36 objects,
  plane hash equal to the native run).
- `bash -n` and shellcheck 0.11.0 pass on the sbatch script.
- GPU hypothesis "F1 within 5 s": on F1-S (IDR F1 unreachable) a warm process
  takes 2.2 s per job on the RTX 3090 (Cellpose 1.5 s) against 13.7 s on CPU.
  A fresh `bia segment` process takes 27 to 34 s, mostly CUDA initialisation
  and model load. Driver 591.86 / CUDA 13.1 is recorded in `docs/VERSIONS.md`.
- The Job's containers ran under the same security settings in Docker
  (`segment` succeeded).
- Verifiers found 17 defects, all fixed. After the merge, the live Playwright
  Deploy specs gave 3 passed. Gate: pytest 484 passed, 2 skipped (they need a
  POSIX bash), vitest 206, lint, catalogs, schemas and architecture.

Open question for the owner: Cellpose's size model estimates 49.3 px on GPU
against 65.0 px on CPU at F1-S level 0 (126 against 160 objects). Each device
repeats exactly, so for cross-device reproducibility the diameter has to be
fixed.

Blocked 2026-12-10. Every agent-controlled item is proven. What remains needs
owner settings on this machine:
1. Building the CUDA image and the rebuilt CPU image. Docker Desktop's VM disk
   has 2.2 GB free of 63 GB (`docker builder prune` would reclaim about 22.6
   GB of build cache).
2. A live kind cluster. The VM has 2 GB RAM.
3. A containerised GPU run. Docker Desktop has no GPU backend: enable the WSL2
   GPU backend.
4. The CI `docker` and `kubernetes` jobs on GitHub. There is no remote; this is
   the task_0003 owner gate.

Owner: machine owner. Retry signal: at least 15 GB free and at least 6 GB of
VM RAM, then:
- `docker build -f docker/Dockerfile.cuda -t bioimage-agent:cuda .`
- `bia segment` in it with `--network none`, plus `--gpus all` once the GPU
  backend works;
- the kind Job via `deploy/overlays/kind`;
- move this card to `done/`.
Re-run 2026-12-18 (`docs/evidence/deploy_task_0008.md`, section 8). The
owner freed the build cache, raised the VM to 16 GB RAM, and deferred a GPU
run inside a container to a later version. Results:
- `bioimage-agent:cpu` (2.32 GB) and `bioimage-agent:cuda` (6.99 GB, torch
  2.15.0+cu132) are built.
- The CUDA build had a defect and could never have succeeded: `.dockerignore`
  dropped `docker/cuda/requirements-cu132.txt`. Fixed.
- The Job's two containers (read-only, non-root, `--network none`) ran in
  both images: F2 gives 36 objects with identical label SHA-256.
- A privacy scan of both images found no personal data.
- The gate's environment now includes the `microscope` extra, and the
  Java-missing test also covers an install without it (as in CI).

Still open:
1. The live kind run waits for the owner's approval to download `kind` and
   `kindest/node`.
2. The CI jobs run on the first push (task_0003).
3. The containerised GPU run is deferred to a later version.

Retry signal: approval of the kind download, then the cluster run via
`deploy/overlays/kind` (tag the fresh `cpu` image as `ci`), then move this
card to `done/`.
2026-12-21: the Kubernetes Job ran in a kind cluster in the public [CI run](https://github.com/eXProfi/Alex-Kuu-Bioimage-Agent/actions/runs/50702778141): `job succeeded`, 36 objects on F2, log artifact `kind-job-log`. No local kind download was needed. Still open: the containerised GPU run, deferred by the owner to a later version.

NO_PRIMARY_PROGRESS_CYCLES: 0

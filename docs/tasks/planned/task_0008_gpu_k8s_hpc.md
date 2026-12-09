# task_0008 — GPU image, Kubernetes Job and Apptainer for HPC

## Status
planned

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
Planned.
NO_PRIMARY_PROGRESS_CYCLES: 0

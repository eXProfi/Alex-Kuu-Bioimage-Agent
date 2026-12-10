"""Compute targets of the Deploy & CI tab (task_0008): where this process runs and how to run elsewhere.

The product runs unchanged on four targets: the local workstation (``bia``,
``run.bat``/``run.sh``), Docker (images ``cpu`` and ``cuda`` from
``docker/Dockerfile.cpu`` and ``docker/Dockerfile.cuda``), Kubernetes (the Job
in ``deploy/k8s``) and SLURM with Apptainer (``deploy/apptainer.def`` and
``deploy/slurm/segment.sbatch``). :func:`detect_targets` reports which one this
process runs on from the environment variables and marker files those
runtimes set; the composition root passes the environment in, so the module
never reads it itself.
"""

from __future__ import annotations

import platform
from collections.abc import Callable, Mapping
from importlib import metadata

from .domain.types import ComputeTarget, ComputeTargetKind, DeployInfo

DOCKER_MARKERS = ("/.dockerenv", "/run/.containerenv")
K8S_NAMESPACE_FILE = "/var/run/secrets/kubernetes.io/serviceaccount/namespace"

LOCAL_COMMAND = "bia segment <ref> --json"
DOCKER_COMMAND = (
    "docker run --rm [--gpus all] -v bia-runs:/runs -v bia-data:/data bioimage-agent:<cpu|cuda> segment <ref> --json"
)
K8S_COMMAND = "kubectl apply -k deploy/k8s && kubectl logs -f job/bia-segment"
SLURM_COMMAND = "sbatch --export=ALL,BIA_REF=<ref> deploy/slurm/segment.sbatch"


def _torch_build() -> str | None:
    try:
        return metadata.version("torch")
    except metadata.PackageNotFoundError:
        return None


def environment_kind(environ: Mapping[str, str], exists: Callable[[str], bool]) -> ComputeTargetKind:
    """The runtime of this process: Kubernetes, SLURM, a Docker/Podman container, or the local machine."""
    if environ.get("KUBERNETES_SERVICE_HOST"):
        return "kubernetes"
    if environ.get("SLURM_JOB_ID"):
        return "slurm"
    if any(exists(marker) for marker in DOCKER_MARKERS):
        return "docker"
    return "local"


def detect_targets(
    environ: Mapping[str, str],
    *,
    exists: Callable[[str], bool],
    read_text: Callable[[str], str | None],
    image_variant: str | None,
    gpu_name: str | None,
) -> DeployInfo:
    """Every compute target with this process's facts on the one it runs on."""
    kind = environment_kind(environ, exists)
    torch = _torch_build()
    variant = image_variant if image_variant in ("cpu", "cuda") else None

    local_facts = {"os": f"{platform.system()} {platform.release()}", "python": platform.python_version()}
    if torch:
        local_facts["torch"] = torch
    if gpu_name:
        local_facts["gpu"] = gpu_name

    docker_facts: dict[str, str] = {}
    if kind == "docker" or (kind in ("kubernetes", "slurm") and variant):
        docker_facts["image"] = f"bioimage-agent:{variant}" if variant else "container"
    k8s_facts: dict[str, str] = {}
    if kind == "kubernetes":
        namespace = environ.get("POD_NAMESPACE") or (read_text(K8S_NAMESPACE_FILE) or "").strip()
        for key, value in (
            ("pod", environ.get("POD_NAME") or environ.get("HOSTNAME")),
            ("namespace", namespace),
            ("node", environ.get("NODE_NAME")),
        ):
            if value:
                k8s_facts[key] = value
    slurm_facts: dict[str, str] = {}
    if kind == "slurm":
        for key, name in (
            ("job", "SLURM_JOB_ID"),
            ("partition", "SLURM_JOB_PARTITION"),
            ("nodes", "SLURM_JOB_NODELIST"),
            ("gpus", "SLURM_GPUS_ON_NODE"),
        ):
            if environ.get(name):
                slurm_facts[key] = environ[name]
        sif = environ.get("APPTAINER_CONTAINER") or environ.get("SINGULARITY_CONTAINER")
        if sif:
            slurm_facts["sif"] = sif

    return DeployInfo(
        environment=kind,
        image_variant=variant,
        torch=torch,
        targets=[
            ComputeTarget(
                kind="local",
                active=kind == "local",
                facts=local_facts if kind == "local" else {},
                artifacts=["run.bat", "run.sh", "bia"],
                command=LOCAL_COMMAND,
            ),
            ComputeTarget(
                kind="docker",
                active=kind == "docker",
                facts=docker_facts,
                artifacts=[
                    "bioimage-agent:cpu (docker/Dockerfile.cpu)",
                    "bioimage-agent:cuda (docker/Dockerfile.cuda)",
                ],
                command=DOCKER_COMMAND,
            ),
            ComputeTarget(
                kind="kubernetes",
                active=kind == "kubernetes",
                facts=k8s_facts,
                artifacts=["deploy/k8s/job.yaml", "deploy/k8s/kustomization.yaml", "deploy/overlays/kind"],
                command=K8S_COMMAND,
            ),
            ComputeTarget(
                kind="slurm",
                active=kind == "slurm",
                facts=slurm_facts,
                artifacts=["deploy/apptainer.def", "deploy/slurm/segment.sbatch"],
                command=SLURM_COMMAND,
            ),
        ],
    )

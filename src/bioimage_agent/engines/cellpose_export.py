"""Export a Cellpose network as a bioimage.io model package (task_0015).

The package holds TorchScript weights (no Python source), so the task_0004
``bioimageio`` engine and any bioimage.io consumer load it without importing
Cellpose. Input ``raw``: one plane as two channels (the image and a zero
channel, Cellpose ``channels=[0, 0]``), scaled per channel by the 1st and 99.8th
percentiles (the product's analysis normalisation). Output ``flows``: three
channels, the Y and X flows and the cell-probability logits of Cellpose's network
at the same size. Instance masks need Cellpose's flow dynamics, which are not
part of the package (``README.md`` says so). The test input is a crop of a
validation image; the test output is the network's own prediction on it,
computed here with the RDF's preprocessing.

The package is written with ``bioimageio.spec.save_bioimageio_package`` and
validated again from the zip with file checks on; the engine's self-test then
runs it through ``bioimageio.core`` (``BioimageioEngine.test_package``).
"""

from __future__ import annotations

import hashlib
import shutil
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from .cellpose import NUCLEI_DIAM_MEAN

INPUT_ID = "raw"
OUTPUT_ID = "flows"
TEST_SIDE = 256
PERCENTILES = (1.0, 99.8)
EPS = 1e-6
CITATIONS = (
    (
        "Stringer, C., Wang, T., Michaelos, M. & Pachitariu, M. Cellpose: a generalist algorithm for cellular "
        "segmentation. Nat Methods 18, 100-106 (2021).",
        "10.1038/s41592-020-01018-x",
    ),
    (
        "Pachitariu, M. & Stringer, C. Cellpose 2.0: how to train your own model. Nat Methods 19, 1634-1641 (2022).",
        "10.1038/s41592-022-01663-4",
    ),
)


@dataclass(frozen=True)
class PackageMetadata:
    version: str
    name: str
    description: str
    base_model: str
    cellpose_version: str
    training_set_hash: str | None
    training_data: str
    diam_labels: float | None


@dataclass(frozen=True)
class ExportedPackage:
    path: Path
    bytes: int
    sha256: str
    format_version: str
    validation: str


def export_package(weights: Path, test_image: np.ndarray, meta: PackageMetadata, out_dir: Path) -> ExportedPackage:
    """Write ``<out_dir>/<version>.zip`` and validate it with ``bioimageio.spec`` (file checks on)."""
    import torch
    from bioimageio.spec import load_description, save_bioimageio_package
    from bioimageio.spec.model import v0_5
    from cellpose import models as cellpose_models

    work = out_dir / "build"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    torch.manual_seed(0)
    model = cellpose_models.CellposeModel(
        gpu=False,
        pretrained_model=str(weights),
        model_type=None,
        diam_mean=NUCLEI_DIAM_MEAN,
        device=torch.device("cpu"),
        nchan=2,
    )
    net = model.net.eval()

    class FlowsOnly(torch.nn.Module):
        def __init__(self, inner: Any) -> None:
            super().__init__()
            self.inner = inner

        def forward(self, x: Any) -> Any:
            return self.inner(x)[0]

    raw = _test_input(test_image)
    scaled = _scale_range(raw)
    wrapper = FlowsOnly(net).eval()
    with torch.no_grad(), warnings.catch_warnings():
        # TorchScript is the weights format bioimage.io consumers load; its deprecation notice in
        # recent PyTorch concerns the authoring API, not the package.
        warnings.filterwarnings("ignore", message=r"`torch\.jit\.trace", category=FutureWarning)
        traced = torch.jit.trace(wrapper, torch.from_numpy(scaled))
        expected = traced(torch.from_numpy(scaled)).numpy().astype(np.float32)
    traced.save(str(work / "weights-torchscript.pt"))
    np.save(work / "test_input.npy", raw)
    np.save(work / "test_output.npy", expected)
    (work / "README.md").write_text(_readme(meta), encoding="utf-8")
    _cover(raw, expected, work / "cover.png")

    space = v0_5.ParameterizedSize(min=64, step=16)
    descr = v0_5.ModelDescr(
        name=meta.name,
        description=meta.description,
        version=meta.version.removeprefix("v") + ".0",
        authors=[v0_5.Author(name="Bioimage Agent Studio user (trained with Bioimage Agent Studio)")],
        cite=[v0_5.CiteEntry(text=text, doi=v0_5.Doi(doi)) for text, doi in CITATIONS],
        license=v0_5.LicenseId("BSD-3-Clause"),
        documentation=v0_5.FileDescr(source=work / "README.md"),
        covers=[v0_5.FileDescr(source=work / "cover.png")],
        tags=["cellpose", "nuclei", "segmentation", "fine-tuned", "2d", "pytorch"],
        inputs=[
            v0_5.InputTensorDescr(
                id=v0_5.TensorId(INPUT_ID),
                description="One image plane and a zero channel (Cellpose channels [0, 0])",
                axes=[
                    v0_5.BatchAxis(),
                    v0_5.ChannelAxis(channel_names=[v0_5.Identifier("image"), v0_5.Identifier("zeros")]),
                    v0_5.SpaceInputAxis(id=v0_5.AxisId("y"), size=space),
                    v0_5.SpaceInputAxis(id=v0_5.AxisId("x"), size=space),
                ],
                test_tensor=v0_5.FileDescr(source=work / "test_input.npy"),
                preprocessing=[
                    v0_5.ScaleRangeDescr(
                        kwargs=v0_5.ScaleRangeKwargs(
                            axes=[v0_5.AxisId("y"), v0_5.AxisId("x")],
                            min_percentile=PERCENTILES[0],
                            max_percentile=PERCENTILES[1],
                            eps=EPS,
                        )
                    )
                ],
            )
        ],
        outputs=[
            v0_5.OutputTensorDescr(
                id=v0_5.TensorId(OUTPUT_ID),
                description="Cellpose flows (Y, X) and cell-probability logits; masks need Cellpose dynamics",
                axes=[
                    v0_5.BatchAxis(),
                    v0_5.ChannelAxis(
                        channel_names=[
                            v0_5.Identifier("flow_y"),
                            v0_5.Identifier("flow_x"),
                            v0_5.Identifier("cellprob"),
                        ]
                    ),
                    v0_5.SpaceOutputAxis(
                        id=v0_5.AxisId("y"),
                        size=v0_5.SizeReference(tensor_id=v0_5.TensorId(INPUT_ID), axis_id=v0_5.AxisId("y")),
                    ),
                    v0_5.SpaceOutputAxis(
                        id=v0_5.AxisId("x"),
                        size=v0_5.SizeReference(tensor_id=v0_5.TensorId(INPUT_ID), axis_id=v0_5.AxisId("x")),
                    ),
                ],
                test_tensor=v0_5.FileDescr(source=work / "test_output.npy"),
            )
        ],
        weights=v0_5.WeightsDescr(
            torchscript=v0_5.TorchscriptWeightsDescr(
                source=work / "weights-torchscript.pt",
                pytorch_version=v0_5.Version(torch.__version__.split("+")[0]),
            )
        ),
        config={
            "bioimage_agent": {
                "registry_version": meta.version,
                "base_model": meta.base_model,
                "cellpose_version": meta.cellpose_version,
                "training_set_hash": meta.training_set_hash,
                "diam_mean": NUCLEI_DIAM_MEAN,
                "diam_labels": meta.diam_labels,
            }
        },
    )
    target = out_dir / f"{meta.version}.zip"
    target.unlink(missing_ok=True)
    save_bioimageio_package(descr, output_path=target)
    shutil.rmtree(work, ignore_errors=True)
    loaded = load_description(target, perform_io_checks=True)
    summary = loaded.validation_summary
    if summary.status not in ("passed", "valid-format"):
        raise BiaError(
            ErrorCode.MODEL_INVALID,
            f"bioimageio.spec rejected the exported package: {summary.status}: "
            + "; ".join(str(d.errors) for d in summary.details if d.errors)[:800],
        )
    data = target.read_bytes()
    return ExportedPackage(
        path=target,
        bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        format_version=str(loaded.format_version),
        validation=str(summary.status),
    )


def _test_input(image: np.ndarray) -> np.ndarray:
    """A centred crop of at most TEST_SIDE px (multiple of 16) as ``(1, 2, y, x)`` float32."""
    plane = np.asarray(image, dtype=np.float32)
    h = max(64, min(TEST_SIDE, plane.shape[0]) // 16 * 16)
    w = max(64, min(TEST_SIDE, plane.shape[1]) // 16 * 16)
    padded = np.zeros((max(h, plane.shape[0]), max(w, plane.shape[1])), dtype=np.float32)
    padded[: plane.shape[0], : plane.shape[1]] = plane
    y0, x0 = (padded.shape[0] - h) // 2, (padded.shape[1] - w) // 2
    crop = padded[y0 : y0 + h, x0 : x0 + w]
    return np.ascontiguousarray(np.stack([crop, np.zeros_like(crop)])[np.newaxis])


def _scale_range(raw: np.ndarray) -> np.ndarray:
    """bioimage.io ``scale_range`` over y and x per channel: (x - p_lo) / (p_hi - p_lo + eps)."""
    out = np.empty_like(raw)
    for c in range(raw.shape[1]):
        low, high = np.percentile(raw[0, c], PERCENTILES)
        out[0, c] = (raw[0, c] - low) / (high - low + EPS)
    return out.astype(np.float32)


def _cover(raw: np.ndarray, flows: np.ndarray, path: Path) -> None:
    from PIL import Image

    image = _scale_range(raw)[0, 0]
    prob = 1.0 / (1.0 + np.exp(-flows[0, 2]))
    left = (np.clip(image, 0, 1) * 255).astype(np.uint8)
    right = (np.clip(prob, 0, 1) * 255).astype(np.uint8)
    Image.fromarray(np.concatenate([left, right], axis=1)).convert("RGB").save(path)


def _readme(meta: PackageMetadata) -> str:
    diam = f"{meta.diam_labels:.1f} px" if meta.diam_labels else "not recorded"
    return (
        f"# {meta.name}\n\n{meta.description}\n\n"
        f"- Registry version: {meta.version}\n- Base model: {meta.base_model}\n"
        f"- Cellpose version used for training: {meta.cellpose_version}\n"
        f"- Training set hash: {meta.training_set_hash or 'n/a'}\n- Training data: {meta.training_data}\n"
        f"- Mean object diameter of the training labels: {diam} "
        f"(Cellpose rescales inputs to {NUCLEI_DIAM_MEAN:g} px)\n\n"
        "## Use\n\nThe network predicts Cellpose flows and cell-probability logits. Instance masks are "
        "obtained with Cellpose's dynamics (`cellpose.dynamics.compute_masks`) or by loading `weights.pt` of "
        "the source registry in Cellpose 3.1 (`CellposeModel(pretrained_model=...)`).\n"
    )

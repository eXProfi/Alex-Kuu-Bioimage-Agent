"""BioImage Model Zoo engine: a pinned bioimage.io model run through ``bioimageio.core``.

Importing this module imports neither ``bioimageio`` nor PyTorch; both load on the
first segmentation, self-test or pull, which the compute worker thread (or the
``bia models pull`` command) makes.

Pinned model. :data:`AFFABLE_SHARK` is the zoo resource ``affable-shark``
("NucleiSegmentationBoundaryModel", CC-BY-4.0, RDF version 1.2): a 2-D U-Net
trained by torch-em on the Data Science Bowl 2018 fluorescence nuclei, predicting
a foreground and a boundary probability map. The engine downloads only the four
files it uses (``rdf.yaml``, the TorchScript weights and the packaged test input
and output) from the versioned zoo artifact (hypha.aicell.io, artifact version
``v0``). Each file is pinned by size and SHA-256 in this module, the one pin
source: ``docs/VERSIONS.md`` repeats it for review, and the Docker image and CI
fetch through ``bia models pull``, which checks against it. A missing file
is downloaded with TLS verification against the OS trust store (unless
``settings.offline``), streamed to a temporary file, checked and moved into place;
a cached file that does not match its pin raises ``MODEL_INVALID``. The TorchScript
weights are used because they carry no Python source: the ``pytorch_state_dict``
alternative would import the architecture file ``unet.py`` from the package.

Official runtime. ``bioimageio.spec`` loads and validates the RDF (format checks;
its file-IO checks are off because the pins above already verified every file the
engine uses, and the other package files are never fetched). The engine also
checks that the RDF declares exactly the pinned weights and test tensors.
``bioimageio.core`` applies the RDF's preprocessing (``zero_mean_unit_variance``
over channel, y and x), runs the TorchScript adapter and tiles the plane into
``64 + 16 n`` blocks with the declared output halo.

Self-test. Before a loaded model is used (first segmentation in a process, and
every ``pull``), the packaged test input runs through the same pipeline as
``bioimageio.core.test_model`` does (preprocess, whole-tensor forward without
padding or cropping, postprocess) and the output is compared with the packaged
test output under the RDF's reproducibility tolerance (``rtol``, ``atol`` and
mismatched elements per million; ``bioimageio.spec`` fills in its defaults,
1e-3, 1e-3 and 100 ppm, when the RDF declares none). A failure raises
``MODEL_INVALID``; the result is recorded in every manifest.

Instance post-processing (not part of the RDF; documented here and recorded in
``effective_params["postprocessing"]``): the seeded watershed of torch-em's
``watershed_from_components``, the library that trained the model. Seeds are the
8-connected components of ``foreground - boundary > seed_threshold``; they grow by
watershed on the boundary map inside ``foreground > mask_threshold``. Objects
smaller than ``params.min_size_px`` are removed by the pipeline's postprocess
stage. Cellpose-specific parameters (diameter, flow and cell-probability
thresholds, tile overlap) do not apply; the model runs at the plane's native scale
and ``effective_params["ignored_params"]`` names them in every manifest.

Devices. A CUDA failure (load, self-test or inference) unloads the CUDA pipeline
and retries on the CPU, recorded in ``effective_params["device_fallback"]`` as for
Cellpose. ``MODEL_INVALID`` means a file, RDF or self-test result that does not
match the pins or tolerance; a model that cannot be loaded or tested on a device
with verified files is ``MODEL_UNAVAILABLE``.

Determinism. PyTorch's intra-op thread count is fixed per process, blocks run on
the synchronous Dask scheduler in a fixed order with a fixed block size, and
TorchScript inference draws no random numbers, so equal input and device give
identical labels.
"""

from __future__ import annotations

import logging
import threading
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from importlib import util
from pathlib import Path
from typing import Any, Literal

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken, ProgressFn, TileFn
from ..domain.types import (
    EngineDescriptor,
    ModelIdentity,
    ModelPullReport,
    ModelSelfTest,
    PinnedFileInfo,
    PinnedModelInfo,
    SegmentationOutput,
    SegmentationParams,
)
from ..settings import Settings
from ._common import PinnedFile, download_pinned, file_matches, package_version, torch_threads, validate_plane

logger = logging.getLogger(__name__)

ENGINE_NAME = "bioimageio"
GENERIC_MODEL = "nuclei"  # SegmentationParams.model default; selects the engine's pinned nuclei model

# Tiling: blocks of 64 + 16 * 28 = 512 px per side (the RDF's parameterized input size).
BLOCKSIZE_PARAMETER = 28

DeviceName = Literal["cpu", "cuda"]

# SegmentationParams fields this engine never applies (the model runs at native scale with the
# RDF's tiling and its own post-processing); every manifest lists them in effective_params.
IGNORED_PARAMS = ("diameter_px", "flow_threshold", "cellprob_threshold", "tile_overlap")

_RUNTIME_RECOVERY = (
    "The pinned files are verified; check the PyTorch and bioimageio.core installation and free memory, "
    "or use engine=cellpose or engine=baseline."
)


@dataclass(frozen=True)
class Postprocessing:
    """Seeded watershed from foreground and boundary maps (torch-em ``watershed_from_components``)."""

    foreground_channel: int = 0
    boundary_channel: int = 1
    seed_threshold: float = 0.5
    mask_threshold: float = 0.5
    seed_connectivity: int = 8

    def as_record(self, min_size_px: int) -> dict[str, Any]:
        return {
            "method": "seeded_watershed",
            "reference": "torch-em watershed_from_components (the model's training library)",
            "foreground_channel": self.foreground_channel,
            "boundary_channel": self.boundary_channel,
            "seeds": f"{self.seed_connectivity}-connected components of foreground - boundary > seed_threshold",
            "seed_threshold": self.seed_threshold,
            "mask": "foreground > mask_threshold",
            "mask_threshold": self.mask_threshold,
            "min_size_px": min_size_px,
            "min_size_applied_by": "pipeline postprocess stage",
        }


@dataclass(frozen=True)
class PinnedModel:
    """A bioimage.io model pinned by RDF ID, version and the SHA-256 of every file the engine uses."""

    rdf_id: str
    version: str
    name: str
    licence: str
    source: str  # versioned artifact base URL; files are at f"{source}/files/{name}?version=..."
    artifact_version: str
    weights_format: Literal["torchscript"]
    rdf: PinnedFile
    weights: PinnedFile
    test_input: PinnedFile
    test_output: PinnedFile
    input_id: str
    output_id: str
    input_dims: tuple[str, ...]
    postprocessing: Postprocessing

    @property
    def files(self) -> tuple[PinnedFile, ...]:
        return (self.rdf, self.weights, self.test_input, self.test_output)

    @property
    def identity(self) -> ModelIdentity:
        return ModelIdentity(
            rdf_id=self.rdf_id, version=self.version, weights_format=self.weights_format, sha256=self.weights.sha256
        )

    def url(self, file: PinnedFile) -> str:
        return f"{self.source}/files/{file.name}?version={self.artifact_version}"


# Pinned from https://hypha.aicell.io/bioimage-io/artifacts/affable-shark (artifact version v0,
# RDF version 1.2, format_version 0.5.7) on 2026-12-10; rdf.yaml matches the zoo's file_sha256.
AFFABLE_SHARK = PinnedModel(
    rdf_id="affable-shark",
    version="1.2",
    name="NucleiSegmentationBoundaryModel",
    licence="CC-BY-4.0",
    source="https://hypha.aicell.io/bioimage-io/artifacts/affable-shark",
    artifact_version="v0",
    weights_format="torchscript",
    rdf=PinnedFile("rdf.yaml", 4_656, "d918f2015f272d3a146ac7dfc4c25486377f6d6703bc1b3421f531c7b3a2ba15"),
    weights=PinnedFile(
        "weights-torchscript.pt", 115_899_173, "8410950508655a300793b389c815dc30b1334062fc1dadb1e15e55a93cbb99a0"
    ),
    test_input=PinnedFile(
        "test_input_0.npy", 262_272, "c29bd6e16e3f7856217b407ba948222b1c2a0da41922a0f79297e25588614fe2"
    ),
    test_output=PinnedFile(
        "test_output_0.npy", 524_416, "510181f38930e59e4fd8ecc03d6ea7c980eb6609759655f2d4a41fe36108d5f5"
    ),
    input_id="input0",
    output_id="output0",
    input_dims=("batch", "channel", "y", "x"),
    postprocessing=Postprocessing(),
)
PINNED_MODELS: dict[str, PinnedModel] = {AFFABLE_SHARK.rdf_id: AFFABLE_SHARK}
DEFAULT_MODEL = AFFABLE_SHARK


@dataclass(frozen=True)
class PackageModel:
    """A local bioimage.io package under test (an exported registry version), not a pinned zoo model."""

    rdf_id: str
    version: str
    output_id: str
    weights_format: Literal["torchscript"] = "torchscript"


@dataclass
class _Loaded:
    pipeline: Any
    description: Any
    self_test: ModelSelfTest


def seeded_watershed(foreground: np.ndarray, boundary: np.ndarray, post: Postprocessing) -> np.ndarray:
    """Instance labels (uint32, 0 = background) from foreground and boundary probability maps."""
    from skimage.measure import label
    from skimage.segmentation import watershed

    connectivity = 2 if post.seed_connectivity == 8 else 1
    seeds = label((foreground - boundary) > post.seed_threshold, connectivity=connectivity)
    labels = watershed(boundary, seeds, mask=foreground > post.mask_threshold)
    return np.ascontiguousarray(labels, dtype=np.uint32)


def _weights_text(model: PinnedModel) -> str:
    return f"{model.rdf_id} {model.version} {model.weights_format} (sha256 {model.weights.sha256[:8]}…)"


class BioimageioEngine:
    """Pinned bioimage.io models through ``bioimageio.core``; implements ``SegmentationEngine``
    and ``PinnedModelProvider``.

    ``models_dir`` overrides ``settings.resolved_models_dir`` (deployment and tests);
    files live in ``<models_dir>/bioimageio/<rdf_id>/<version>/``.
    """

    def __init__(self, settings: Settings, *, models_dir: Path | None = None) -> None:
        self._settings = settings
        self._models_dir = Path(models_dir) if models_dir is not None else settings.resolved_models_dir
        self._version = f"bioimageio.core {package_version('bioimageio.core')}, torch {package_version('torch')}"
        self._lock = threading.Lock()  # serialises loading, inference and pulls
        self._loaded: dict[tuple[str, DeviceName], _Loaded] = {}
        self._verified: dict[str, tuple[int, int]] = {}  # path -> (size, mtime_ns) whose hash matched
        self._torch: Any = None

    @property
    def name(self) -> str:
        return ENGINE_NAME

    def model_dir(self, model: PinnedModel) -> Path:
        return self._models_dir / "bioimageio" / model.rdf_id / model.version

    def files_cached(self, model: PinnedModel) -> bool:
        """True when every pinned file exists in the model directory (no hashing)."""
        return all((self.model_dir(model) / f.name).is_file() for f in model.files)

    # ------------------------------------------------------------------ descriptors

    def describe(self) -> EngineDescriptor:
        devices: list[Literal["cpu", "cuda"]] = ["cpu"]
        installed = bool(util.find_spec("torch")) and _core_installed()
        if not installed:
            return EngineDescriptor(
                name=ENGINE_NAME,
                version=self._version,
                models=[DEFAULT_MODEL.rdf_id],
                available=False,
                reason="bioimageio.core or PyTorch is not installed.",
                weights_cached=False,
                devices=devices,
                weights=_weights_text(DEFAULT_MODEL),
                licence=DEFAULT_MODEL.licence,
            )
        if self._torch is not None and self._torch.cuda.is_available():
            devices.append("cuda")
        cached = self.files_cached(DEFAULT_MODEL)
        unavailable = not cached and self._settings.offline
        return EngineDescriptor(
            name=ENGINE_NAME,
            version=self._version,
            models=[DEFAULT_MODEL.rdf_id],
            available=not unavailable,
            reason=(
                f"The bioimage.io model {DEFAULT_MODEL.rdf_id} {DEFAULT_MODEL.version} is not cached and offline "
                "mode is on; run `bia models pull` once with network access."
                if unavailable
                else None
            ),
            weights_cached=cached,
            devices=devices,
            weights=_weights_text(DEFAULT_MODEL),
            licence=DEFAULT_MODEL.licence,
        )

    def pinned_models(self) -> list[PinnedModelInfo]:
        return [self._info(model) for model in PINNED_MODELS.values()]

    def _info(self, model: PinnedModel) -> PinnedModelInfo:
        directory = self.model_dir(model)
        files = [
            PinnedFileInfo(name=f.name, bytes=f.size, sha256=f.sha256, cached=(directory / f.name).is_file())
            for f in model.files
        ]
        return PinnedModelInfo(
            engine=ENGINE_NAME,
            identity=model.identity,
            name=model.name,
            licence=model.licence,
            source=f"{model.source} (artifact version {model.artifact_version})",
            cache_dir=str(directory),
            files=files,
            cached=all(f.cached for f in files),
        )

    # ------------------------------------------------------------------ pull

    def pull_model(self, rdf_id: str, cancel: CancelToken, progress: ProgressFn) -> ModelPullReport:
        """Download missing files, verify every pin and run the packaged self-test on the CPU."""
        model = _pinned(rdf_id, field="model")
        with self._lock:
            progress(0.0)
            downloaded = self._ensure_files(model, cancel, lambda fraction: progress(0.8 * fraction))
            cancel.raise_if_cancelled()
            # A fresh load always re-runs the self-test; a cached pipeline was tested when it loaded
            # and its files were verified again just above.
            self._loaded.pop((model.rdf_id, "cpu"), None)
            loaded = self._load(model, "cpu")
            progress(1.0)
        return ModelPullReport(model=self._info(model), downloaded=downloaded, self_test=loaded.self_test)

    def test_package(self, package: Path, device: DeviceName = "cpu") -> ModelSelfTest:
        """Validate a local package with ``bioimageio.spec`` (file checks on) and run its own test tensors
        through ``bioimageio.core`` exactly as pinned models are self-tested (task_0015 export proof).

        A package that does not validate, has no TorchScript weights or fails the test raises ``MODEL_INVALID``.
        """
        with self._lock:
            self._import_torch()
            try:
                from bioimageio.core import create_prediction_pipeline
                from bioimageio.spec import load_model_description
            except ImportError as exc:
                raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"bioimageio.core cannot be imported: {exc}") from exc
            try:
                description = load_model_description(package, perform_io_checks=True)
            except Exception as exc:
                raise BiaError(
                    ErrorCode.MODEL_INVALID,
                    f"The package {package.name} does not validate: {type(exc).__name__}: {exc}"[:1000],
                ) from exc
            if getattr(description.weights, "torchscript", None) is None:
                raise BiaError(ErrorCode.MODEL_INVALID, f"The package {package.name} has no TorchScript weights.")
            target = PackageModel(
                rdf_id=str(description.name),
                version=str(description.version),
                output_id=str(description.outputs[0].id),
            )
            pipeline: Any = None
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message=r"`torch\.jit\.load` is deprecated", category=FutureWarning)
                try:
                    pipeline = create_prediction_pipeline(description, devices=[device], weight_format="torchscript")
                    pipeline.load()
                    result = run_self_test(pipeline, description, target, device)
                finally:
                    _unload(pipeline)
        if result.status != "passed":
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"The package {package.name} failed its own test: {result.mismatched_elements} of "
                f"{result.elements} elements differ beyond the tolerance.",
            )
        return result

    # ------------------------------------------------------------------ segmentation

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
        tiles: TileFn | None = None,  # bioimageio.core tiles internally without per-tile callbacks
    ) -> SegmentationOutput:
        plane = validate_plane(image)
        model = DEFAULT_MODEL if params.model == GENERIC_MODEL else _pinned(params.model, field="params.model")
        with self._lock:
            cancel.raise_if_cancelled()
            progress(0.0)
            self._ensure_files(model, cancel, lambda fraction: progress(0.3 * fraction))
            cancel.raise_if_cancelled()
            torch = self._import_torch()
            fallback: dict[str, str] | None = None
            use_cuda = params.device in ("cuda", "auto") and bool(torch.cuda.is_available())
            if params.device == "cuda" and not use_cuda:
                fallback = {"from": "cuda", "to": "cpu", "reason": "CUDA is not available to PyTorch."}
            device: DeviceName = "cuda" if use_cuda else "cpu"
            try:
                loaded, maps, inference_s = self._run(model, device, plane, cancel, progress)
            except Exception as exc:
                # As for Cellpose: any CUDA failure (driver, out of memory, a self-test that cannot
                # run or does not reproduce on the GPU) retries on the CPU, where the same checks
                # decide; the pinned files were verified above, before any device was touched.
                if device != "cuda" or (isinstance(exc, BiaError) and exc.code is ErrorCode.CANCELLED):
                    raise
                if isinstance(exc, BiaError):
                    reason = f"{exc.code.value}: {exc.message}"[:300]
                else:
                    reason = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("bioimage.io model %s failed on CUDA, retrying on CPU: %s", model.rdf_id, reason)
                self._release_cuda(model, torch)
                fallback = {"from": "cuda", "to": "cpu", "reason": reason}
                device = "cpu"
                loaded, maps, inference_s = self._run(model, device, plane, cancel, progress)
            progress(0.9)
            cancel.raise_if_cancelled()
            post = model.postprocessing
            labels = seeded_watershed(maps[post.foreground_channel], maps[post.boundary_channel], post)
            progress(1.0)

        effective: dict[str, Any] = {
            "rdf_id": model.rdf_id,
            "rdf_version": model.version,
            "rdf_sha256": model.rdf.sha256,
            "source": model.url(model.rdf),
            "weights_format": model.weights_format,
            "preprocessing": [op.id for op in loaded.description.inputs[0].preprocessing],
            "blocksize_parameter": BLOCKSIZE_PARAMETER,
            "block_px": 64 + 16 * BLOCKSIZE_PARAMETER,
            "output_halo_px": _output_halo(loaded.description),
            "postprocessing": post.as_record(params.min_size_px),
            "input_scale": 1.0,
            "ignored_params": list(IGNORED_PARAMS),
            "self_test": loaded.self_test.model_dump(mode="json"),
            "inference_s": round(inference_s, 3),
            "torch_threads": torch_threads(),
            "torch_version": str(torch.__version__),
            "bioimageio_core_version": package_version("bioimageio.core"),
            "bioimageio_spec_version": package_version("bioimageio.spec"),
            "device_requested": params.device,
        }
        if fallback is not None:
            effective["device_fallback"] = fallback
        return SegmentationOutput(
            labels=labels,
            engine_version=self._version,
            model_id=model.rdf_id,
            model_sha256=model.weights.sha256,
            model=model.identity,
            device=device,
            effective_params=effective,
        )

    def _run(
        self, model: PinnedModel, device: DeviceName, plane: np.ndarray, cancel: CancelToken, progress: ProgressFn
    ) -> tuple[_Loaded, np.ndarray, float]:
        """The loaded (self-tested) model, its probability maps for ``plane`` and the inference seconds."""
        loaded = self._load(model, device)
        progress(0.5)
        cancel.raise_if_cancelled()
        started = time.perf_counter()
        maps = self._predict(loaded, model, plane)
        return loaded, maps, time.perf_counter() - started

    def _release_cuda(self, model: PinnedModel, torch: Any) -> None:
        """Drop the CUDA pipeline after a CUDA failure so the CPU retry does not compete for its memory."""
        stale = self._loaded.pop((model.rdf_id, "cuda"), None)
        if stale is not None:
            _unload(stale.pipeline)
        try:
            torch.cuda.empty_cache()
        except Exception as exc:  # the device may be in an error state; the CPU retry does not need it
            logger.debug("torch.cuda.empty_cache failed after a CUDA error: %s", exc)

    def _predict(self, loaded: _Loaded, model: PinnedModel, plane: np.ndarray) -> np.ndarray:
        """``(channels, y, x)`` float32 probability maps for one plane, tiled by bioimageio.core."""
        import dask
        from bioimageio.core import Sample, Tensor
        from bioimageio.core.common import MemberId

        tensor = Tensor.from_numpy(plane[None, None], dims=model.input_dims)
        sample = Sample(members={MemberId(model.input_id): tensor}, stat={}, id="plane")
        try:
            with dask.config.set(scheduler="synchronous"):
                result = loaded.pipeline.predict_with_blocking(sample, ns=BLOCKSIZE_PARAMETER)
                output = np.asarray(result.members[MemberId(model.output_id)].to_numpy(), dtype=np.float32)
        except Exception as exc:
            raise BiaError(
                ErrorCode.INTERNAL, f"bioimage.io model {model.rdf_id} failed: {type(exc).__name__}: {exc}"
            ) from exc
        if output.ndim != 4 or output.shape[0] != 1 or output.shape[2:] != plane.shape:
            raise BiaError(
                ErrorCode.INTERNAL,
                f"bioimage.io model {model.rdf_id} returned shape {output.shape} for a plane of shape {plane.shape}.",
            )
        return output[0]

    # ------------------------------------------------------------------ loading and self-test

    def _import_torch(self) -> Any:
        if self._torch is None:
            try:
                import torch
            except ImportError as exc:
                raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"PyTorch cannot be imported: {exc}") from exc
            self._torch = torch
        threads = torch_threads()
        if self._torch.get_num_threads() != threads:
            self._torch.set_num_threads(threads)
        return self._torch

    def _load(self, model: PinnedModel, device: DeviceName) -> _Loaded:
        key = (model.rdf_id, device)
        cached = self._loaded.get(key)
        if cached is not None:
            return cached
        self._import_torch()
        try:
            from bioimageio.core import create_prediction_pipeline
            from bioimageio.spec import load_model_description
        except ImportError as exc:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"bioimageio.core cannot be imported: {exc}") from exc
        directory = self.model_dir(model)
        try:
            description = load_model_description(directory / model.rdf.name, perform_io_checks=False)
        except Exception as exc:
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"The RDF of bioimage.io model {model.rdf_id} does not validate: {type(exc).__name__}: {exc}"[:1000],
            ) from exc
        _check_description(description, model)
        with warnings.catch_warnings():
            # PyTorch deprecates torch.jit.load in favour of torch.export; the notice concerns
            # bioimageio.core's TorchScript adapter, not this run.
            warnings.filterwarnings("ignore", message=r"`torch\.jit\.load` is deprecated", category=FutureWarning)
            pipeline: Any = None
            try:
                pipeline = create_prediction_pipeline(
                    description,
                    devices=[device],
                    weight_format=model.weights_format,
                    default_blocksize_parameter=BLOCKSIZE_PARAMETER,
                )
                pipeline.load()
            except Exception as exc:
                _unload(pipeline)
                # The files matched their pins and the RDF validated: a load failure is the runtime's
                # (PyTorch, device, memory), not the model's.
                raise BiaError(
                    ErrorCode.MODEL_UNAVAILABLE,
                    f"bioimage.io model {model.rdf_id} could not be loaded on {device}: {type(exc).__name__}: {exc}"[
                        :1000
                    ],
                    recovery=_RUNTIME_RECOVERY,
                ) from exc
        try:
            self_test = run_self_test(pipeline, description, model, device)
        except BaseException:
            _unload(pipeline)
            raise
        if self_test.status != "passed":
            _unload(pipeline)
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"bioimage.io model {model.rdf_id} {model.version} failed its own test: "
                f"{self_test.mismatched_elements} of {self_test.elements} elements of {self_test.output} "
                f"({self_test.mismatched_ppm:.1f} ppm, allowed {self_test.allowed_mismatched_ppm:g}) differ "
                f"beyond rtol {self_test.relative_tolerance:g} / atol {self_test.absolute_tolerance:g}; "
                f"max |diff| {self_test.max_abs_diff:.3g}.",
                recovery="Use a pinned model whose self-test passes, or engine=cellpose.",
            )
        logger.info(
            "Loaded bioimage.io model %s %s on %s; self-test passed (%d mismatched elements)",
            model.rdf_id,
            model.version,
            device,
            self_test.mismatched_elements,
        )
        loaded = _Loaded(pipeline=pipeline, description=description, self_test=self_test)
        self._loaded[key] = loaded
        return loaded

    # ------------------------------------------------------------------ files

    def _ensure_files(self, model: PinnedModel, cancel: CancelToken, progress: Callable[[float], None]) -> list[str]:
        """Make every pinned file present and verified; return the names downloaded by this call."""
        directory = self.model_dir(model)
        missing = [f for f in model.files if not (directory / f.name).is_file()]
        if missing and self._settings.offline:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"bioimage.io model {model.rdf_id} {model.version} files ({', '.join(f.name for f in missing)}) "
                f"are not cached in {directory} and offline mode is on.",
                recovery="Run `bia models pull` once with network access, or use engine=baseline.",
            )
        total = sum(f.size for f in missing) or 1
        done = 0
        for file in model.files:
            path = directory / file.name
            if file in missing:
                base = done
                download_pinned(
                    model.url(file),
                    path,
                    file,
                    label=f"bioimage.io model {model.rdf_id}",
                    cancel=cancel,
                    report=lambda received, base=base: progress((base + received) / total),
                )
                done += file.size
            self._verify(model, file, path)
        progress(1.0)
        return [f.name for f in missing]

    def _verify(self, model: PinnedModel, file: PinnedFile, path: Path) -> None:
        try:
            stat = path.stat()
            key = (stat.st_size, stat.st_mtime_ns)
            if self._verified.get(str(path)) == key:
                return
            matches = file_matches(path, file)
        except OSError as exc:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"Model file {path} cannot be read: {exc}") from exc
        if not matches:
            self._verified.pop(str(path), None)
            # Any pipeline built from earlier bytes of this model is no longer trusted.
            for loaded_key in [k for k in self._loaded if k[0] == model.rdf_id]:
                self._loaded.pop(loaded_key)
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"Cached file {path} of bioimage.io model {model.rdf_id} {model.version} does not match "
                f"its pinned SHA-256 {file.sha256} ({file.size} bytes).",
                recovery=f"Delete {path}; `bia models pull` downloads the pinned file again.",
            )
        self._verified[str(path)] = key


# --------------------------------------------------------------------------- helpers


def run_self_test(
    pipeline: Any, description: Any, model: PinnedModel | PackageModel, device: DeviceName
) -> ModelSelfTest:
    """Reproduce the packaged test output from the packaged test input, as ``bioimageio.core.test_model`` does."""
    import dask
    from bioimageio.core.common import MemberId
    from bioimageio.core.digest_spec import get_test_input_sample, get_test_output_sample

    started = time.perf_counter()
    try:
        test_input = get_test_input_sample(description)
        expected_sample = get_test_output_sample(description)
        with dask.config.set(scheduler="synchronous"):
            pipeline.apply_preprocessing(test_input)
            result = pipeline.predict_without_blocking(
                test_input,
                skip_preprocessing=True,
                skip_postprocessing=True,
                skip_input_padding=True,
                skip_output_cropping=True,
            )
            result.members = {m: t.as_numpy() for m, t in result.members.items()}
            pipeline.apply_postprocessing(result)
            member = MemberId(model.output_id)
            actual = np.asarray(result.members[member].to_numpy(), dtype=np.float32)
            expected = np.asarray(expected_sample.members[member].to_numpy(), dtype=np.float32)
    except Exception as exc:
        # The test tensors matched their pins; a run that raises is a runtime failure (device,
        # memory, PyTorch), while a run that finishes outside the tolerance is MODEL_INVALID below.
        raise BiaError(
            ErrorCode.MODEL_UNAVAILABLE,
            f"The self-test of bioimage.io model {model.rdf_id} could not run on {device}: {type(exc).__name__}: {exc}"[
                :1000
            ],
            recovery=_RUNTIME_RECOVERY,
        ) from exc
    rtol, atol, allowed_ppm, source = _tolerance(description, model)
    if actual.shape != expected.shape:
        mismatched = expected.size
        max_abs = float("inf")
    else:
        mismatched = int((~np.isclose(actual, expected, rtol=rtol, atol=atol)).sum())
        max_abs = float(np.abs(actual - expected).max()) if expected.size else 0.0
    ppm = mismatched / max(expected.size, 1) * 1e6
    return ModelSelfTest(
        status="passed" if ppm <= allowed_ppm else "failed",
        output=model.output_id,
        elements=int(expected.size),
        mismatched_elements=mismatched,
        mismatched_ppm=ppm,
        max_abs_diff=max_abs if np.isfinite(max_abs) else 1e30,
        relative_tolerance=rtol,
        absolute_tolerance=atol,
        allowed_mismatched_ppm=allowed_ppm,
        tolerance_source=source,
        device=device,
        seconds=round(time.perf_counter() - started, 3),
    )


def _tolerance(description: Any, model: PinnedModel | PackageModel) -> tuple[float, float, float, str]:
    """``(rtol, atol, mismatched ppm, source)`` for the model's float output and weights format.

    Mirrors ``bioimageio.core``'s selection: the first ``config.bioimageio.reproducibility_tolerance``
    entry that applies to the weights format and output, else the spec's continuous default.
    """
    from bioimageio.spec.model import v0_5

    for entry in description.config.bioimageio.reproducibility_tolerance:
        formats = tuple(entry.weights_formats or ())
        outputs = entry.output_ids
        applies_to_output = (
            not outputs
            or outputs == "any_continuous_output"
            or (not isinstance(outputs, str) and model.output_id in outputs)
        )
        if (not formats or model.weights_format in formats) and applies_to_output:
            return (
                float(entry.relative_tolerance),
                float(entry.absolute_tolerance),
                float(entry.mismatched_elements_per_million),
                "RDF config.bioimageio.reproducibility_tolerance (bioimageio.spec defaults where not declared)",
            )
    default = v0_5.ContinuousReproducibilityTolerance()
    return (
        float(default.relative_tolerance),
        float(default.absolute_tolerance),
        float(default.mismatched_elements_per_million),
        "bioimageio.spec ContinuousReproducibilityTolerance default",
    )


def _check_description(description: Any, model: PinnedModel) -> None:
    """The RDF must describe the pinned model and declare the pinned weights and test tensors."""
    weights = getattr(description.weights, model.weights_format, None)
    declared = {
        "id": str(description.id),
        "version": str(description.version),
        "weights": getattr(weights, "sha256", None),
        "test_input": description.inputs[0].test_tensor.sha256 if description.inputs else None,
        "test_output": description.outputs[0].test_tensor.sha256 if description.outputs else None,
        "input_id": str(description.inputs[0].id) if description.inputs else None,
        "output_id": str(description.outputs[0].id) if description.outputs else None,
    }
    pinned = {
        "id": model.rdf_id,
        "version": model.version,
        "weights": model.weights.sha256,
        "test_input": model.test_input.sha256,
        "test_output": model.test_output.sha256,
        "input_id": model.input_id,
        "output_id": model.output_id,
    }
    differing = sorted(k for k in pinned if declared[k] != pinned[k])
    if differing:
        raise BiaError(
            ErrorCode.MODEL_INVALID,
            f"The RDF of bioimage.io model {model.rdf_id} does not match its pins: {', '.join(differing)}.",
        )


def _unload(pipeline: Any) -> None:
    """Release a prediction pipeline's weights; best effort, since it may sit on a failed device."""
    if pipeline is None:
        return
    try:
        pipeline.unload()
    except Exception as exc:
        logger.debug("Unloading a bioimage.io pipeline failed: %s", exc)


def _output_halo(description: Any) -> int:
    halos = [int(getattr(axis, "halo", 0) or 0) for axis in description.outputs[0].axes]
    return max(halos, default=0)


def _pinned(rdf_id: str, *, field: str) -> PinnedModel:
    model = PINNED_MODELS.get(rdf_id)
    if model is None:
        raise BiaError(
            ErrorCode.INVALID_ARGUMENT,
            f"bioimage.io model {rdf_id!r} is not pinned in this release.",
            field=field,
            recovery="Use one of: " + ", ".join([GENERIC_MODEL, *PINNED_MODELS]) + ".",
        )
    return model


def _core_installed() -> bool:
    try:
        return util.find_spec("bioimageio.core") is not None
    except (ImportError, ValueError):
        return False

"""Cellpose 3.1 ``nuclei`` engine.

Importing this module does not import PyTorch or Cellpose; both load on the first
:meth:`CellposeEngine.segment` call, which only the compute worker thread makes.

Weights. The engine uses Cellpose's model directory: ``CELLPOSE_LOCAL_MODELS_PATH``
when set, otherwise ``~/.cellpose/models`` (the rule ``cellpose.models.MODEL_DIR``
applies at import; the Docker image bakes the weights there). The two files of
the nuclei model are pinned by size and SHA-256. A missing file is downloaded
from ``https://www.cellpose.org/models`` with TLS verification (Cellpose's own
helper disables certificate checks process-wide, so it is not used), streamed
to a temporary file, checked against the pin and moved into place atomically.
A missing file while ``settings.offline`` is set, or a failed download, raises
``MODEL_UNAVAILABLE``; a cached file that does not match its pin raises
``MODEL_INVALID``. Model files are loaded by explicit path, so Cellpose never
downloads anything itself. The size model is a pickled NumPy file and is only
loaded after its hash matches the pin.

Determinism. NumPy and PyTorch seeds are reset before model construction and
before each evaluation, PyTorch's intra-op thread count is fixed per process
(:func:`torch_threads`), cuDNN autotuning is disabled on CUDA, and Cellpose runs
without test-time augmentation. Repeated runs with equal input, parameters,
device and thread count therefore give identical labels.

Diameter. A null ``diameter_px`` is estimated by Cellpose's size model on the
central crop of at most :data:`SIZE_ESTIMATE_MAX_SIDE` px per side (recorded as
``effective_params["diameter_estimate_region"]``), which bounds its cost and memory.

Tiles. The network runs on overlapping ``TILE_SIZE`` px tiles of the plane rescaled by
``diam_mean / diameter``; :func:`tile_grid` computes that grid exactly as
``cellpose.core.run_net`` does, and a forward hook on the network counts the tiles of
each batch, so ``tiles`` reports done of total live (recorded as
``effective_params["tiles"]``). The size estimate's own network pass is not counted.

Diameter estimate. :meth:`CellposeEngine.estimate_diameter` runs the same size model on
the same central crop as a run with a null ``diameter_px``, so the estimate equals the
diameter such a run would use.

Registry models (task_0015). When the App binds its model registry
(:meth:`CellposeEngine.bind_models`), ``params.model`` ``nuclei`` runs the
registry's production version and ``nuclei@<version>`` a pinned version. ``base``
is the pinned pretrained model above; a trained version is a Cellpose state dict
in the registry, loaded only after its SHA-256 matches the registry record. A
trained model has no size model: a null ``diameter_px`` uses the mean label
diameter of its training set (``diameter_source`` ``model_diam_labels``). The
version is recorded as ``SegmentationOutput.model_version``.

Uncertainty signals (task_0015 active learning) are recorded in
``effective_params["uncertainty"]``: the mean cell probability (sigmoid of the
network's cell-probability map) inside the masks, the share of mask pixels below
0.5, and Cellpose's mean flow error of the masks (planes up to
:data:`FLOW_ERROR_MAX_PIXELS` only; larger planes record null).

Device. ``cpu`` always uses the CPU; ``cuda`` and ``auto`` use CUDA only when
``torch.cuda.is_available()``. A failure on CUDA is retried once on the CPU and
recorded in ``effective_params["device_fallback"]``; so is a ``cuda`` request on
a machine without CUDA.
"""

from __future__ import annotations

import logging
import math
import os
import sys
import threading
import warnings
from collections.abc import Callable
from importlib import util
from pathlib import Path
from typing import Any, Literal

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken, ModelResolver, ProgressFn, TileFn, TrainedWeights
from ..domain.types import EngineDescriptor, SegmentationOutput, SegmentationParams, TileProgress
from ..settings import Settings
from ._common import PinnedFile, download_pinned, file_matches, package_version, torch_threads, validate_plane

logger = logging.getLogger(__name__)

ENGINE_NAME = "cellpose"
MODEL_TYPE = "nuclei"
WEIGHTS_URL = "https://www.cellpose.org/models"
NUCLEI_DIAM_MEAN = 17.0  # Cellpose's built-in mean diameter of the nuclei model, in pixels

SEED = 0
BATCH_SIZE = 8
TILE_SIZE = 224  # Cellpose ``bsize``; the network was trained on 224 px tiles
MAX_SIZE_FRACTION = 0.4  # Cellpose default: masks above 40 % of the plane are discarded
# The size model estimates the diameter on a central crop of at most this side. Its second
# pass upsamples the input by up to 17 / 5 = 3.4 (the style estimate is floored at 5 px), so
# a full 4096 px plane could need about 14k x 14k px of network input and flows.
SIZE_ESTIMATE_MAX_SIDE = 512
# A diameter estimate waits at most this long for a running segmentation to release the model.
ESTIMATE_LOCK_TIMEOUT_S = 30.0
LICENCE = "BSD-3-Clause"
CELLPOSE_PIN = "3.1.1.3"  # the version every trained ModelVersion records (training worker checks it)
FLOW_ERROR_MAX_PIXELS = 2048 * 2048
TRAINED_CACHE = 2  # trained models kept loaded per device

DeviceName = Literal["cpu", "cuda"]


WeightFile = PinnedFile


# Pinned from https://www.cellpose.org/models on 2026-12-09 (both files unchanged since December 2020).
NUCLEI_WEIGHTS = WeightFile(
    "nucleitorch_0", 26_563_614, "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303"
)
NUCLEI_SIZE_MODEL = WeightFile(
    "size_nucleitorch_0.npy", 3_627, "a79107c9f284b569dd65f3a7363014d613a3403241c062822f07b6f026b4d3ef"
)
WEIGHT_FILES: tuple[WeightFile, ...] = (NUCLEI_WEIGHTS, NUCLEI_SIZE_MODEL)


def default_model_dir() -> Path:
    """Cellpose's model directory, resolved exactly as ``cellpose.models.MODEL_DIR`` is.

    When Cellpose is already imported its value is used; otherwise the same rule is
    applied without importing it (``CELLPOSE_LOCAL_MODELS_PATH`` is Cellpose's own
    setting, not a ``BIA_*`` one).
    """
    loaded = sys.modules.get("cellpose.models")
    if loaded is not None and hasattr(loaded, "MODEL_DIR"):
        return Path(loaded.MODEL_DIR)
    configured = os.environ.get("CELLPOSE_LOCAL_MODELS_PATH")
    return Path(configured) if configured else Path.home() / ".cellpose" / "models"


def tile_grid(shape: tuple[int, ...], diameter: float, diam_mean: float, tile_overlap: float) -> tuple[int, int]:
    """``(rows, cols)`` of network tiles for a 2-D plane, as ``cellpose.core.run_net`` (3.1) tiles it."""
    from cellpose import transforms  # loaded with Cellpose, only on the segmentation path

    rescale = diam_mean / diameter
    height, width = int(shape[0]), int(shape[1])
    if rescale != 1.0:
        height, width = int(height * rescale), int(width * rescale)
    ypad1, ypad2, xpad1, xpad2 = transforms.get_pad_yx(height, width)
    height, width = height + ypad1 + ypad2, width + xpad1 + xpad2

    def count(extent: int) -> int:
        return 1 if extent <= TILE_SIZE else math.ceil((1.0 + 2 * tile_overlap) * extent / TILE_SIZE)

    return count(height), count(width)


def size_estimate_region(shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """Central ``(y0, x0, y1, x1)`` window, at most :data:`SIZE_ESTIMATE_MAX_SIDE` per side."""
    height, width = int(shape[0]), int(shape[1])
    h, w = min(height, SIZE_ESTIMATE_MAX_SIDE), min(width, SIZE_ESTIMATE_MAX_SIDE)
    y0, x0 = (height - h) // 2, (width - w) // 2
    return y0, x0, y0 + h, x0 + w


class CellposeEngine:
    """Cellpose ``nuclei`` model; implements ``SegmentationEngine``.

    ``model_dir`` overrides Cellpose's model directory and ``weights_url`` the
    download base URL (both for deployment and tests). ``gpu_driver`` reads the
    NVIDIA driver version (the composition root passes an ``nvidia-smi`` probe);
    it is called once, on the first CUDA run, for the manifest's ``gpu`` record.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        model_dir: Path | None = None,
        weights_url: str = WEIGHTS_URL,
        gpu_driver: Callable[[], str | None] | None = None,
    ) -> None:
        self._settings = settings
        self._gpu_driver = gpu_driver
        self._gpu_record: dict[str, Any] | None = None
        self._model_dir = Path(model_dir) if model_dir is not None else default_model_dir()
        self._weights_url = weights_url.rstrip("/")
        self._version = f"cellpose {package_version('cellpose')}, torch {package_version('torch')}"
        self._lock = threading.Lock()  # serialises segment(); model instances are not thread-safe
        self._models: dict[DeviceName, tuple[Any, Any]] = {}
        self._verified: dict[str, tuple[int, int]] = {}  # path -> (size, mtime_ns) whose hash matched
        self._resolve: ModelResolver | None = None
        self._trained: dict[tuple[DeviceName, str], Any] = {}  # (device, sha256) -> CellposeModel

    @property
    def name(self) -> str:
        return ENGINE_NAME

    def bind_models(self, resolve: ModelResolver) -> None:
        """Use the App's model registry for ``params.model`` (``nuclei`` = production version)."""
        self._resolve = resolve

    def base_weights(self) -> Path:
        """Path of the pinned pretrained nuclei weights (downloaded and verified when missing)."""
        return self.ensure_weights()[NUCLEI_WEIGHTS.name]

    @property
    def model_dir(self) -> Path:
        return self._model_dir

    def weights_cached(self) -> bool:
        """True when every pinned weight file exists in the model directory (no hashing)."""
        return all((self._model_dir / w.name).is_file() for w in WEIGHT_FILES)

    def describe(self) -> EngineDescriptor:
        devices: list[Literal["cpu", "cuda"]] = ["cpu"]
        if not (util.find_spec("cellpose") and util.find_spec("torch")):
            return EngineDescriptor(
                name=ENGINE_NAME,
                version=self._version,
                models=[MODEL_TYPE],
                available=False,
                reason="Cellpose or PyTorch is not installed.",
                weights_cached=False,
                devices=devices,
                weights=f"{NUCLEI_WEIGHTS.name} (sha256 {NUCLEI_WEIGHTS.sha256[:8]}…)",
                licence=LICENCE,
            )
        # Report CUDA only once _import_torch() has finished; never import PyTorch here.
        # sys.modules would expose a partially initialised module while a worker thread
        # is still importing it.
        torch = _TORCH
        if torch is not None and torch.cuda.is_available():
            devices.append("cuda")
        cached = self.weights_cached()
        unavailable = not cached and self._settings.offline
        return EngineDescriptor(
            name=ENGINE_NAME,
            version=self._version,
            models=[MODEL_TYPE],
            available=not unavailable,
            reason="Cellpose nuclei weights are not cached and offline mode is on." if unavailable else None,
            weights_cached=cached,
            devices=devices,
            weights=f"{NUCLEI_WEIGHTS.name} (sha256 {NUCLEI_WEIGHTS.sha256[:8]}…)",
            licence=LICENCE,
        )

    # ------------------------------------------------------------------ segmentation

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
        tiles: TileFn | None = None,
    ) -> SegmentationOutput:
        plane = validate_plane(image)
        if self._resolve is not None:
            trained: TrainedWeights | None = self._resolve(params.model)
        elif params.model == MODEL_TYPE:
            trained = None
        else:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The Cellpose engine supports the {MODEL_TYPE!r} model; got {params.model!r}.",
                field="params.model",
            )
        if trained is not None and trained.path is None:
            trained_or_none: TrainedWeights | None = None
        else:
            trained_or_none = trained
        with self._lock:
            cancel.raise_if_cancelled()
            progress(0.0)
            paths = self.ensure_weights(cancel, lambda fraction: progress(0.3 * fraction))
            torch = _import_torch()
            threads = torch_threads()
            if torch.get_num_threads() != threads:
                torch.set_num_threads(threads)

            fallback: dict[str, str] | None = None
            use_cuda = params.device in ("cuda", "auto") and bool(torch.cuda.is_available())
            if params.device == "cuda" and not use_cuda:
                fallback = {"from": "cuda", "to": "cpu", "reason": "CUDA is not available to PyTorch."}
            device: DeviceName = "cuda" if use_cuda else "cpu"
            try:
                labels, diameter, region, grid, signals = self._run(
                    torch, plane, params, device, paths, cancel, progress, tiles, trained_or_none
                )
            except BiaError:
                raise
            except Exception as exc:
                if device != "cuda":
                    raise
                reason = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("Cellpose failed on CUDA, retrying on CPU: %s", reason)
                self._models.pop("cuda", None)
                self._trained = {k: v for k, v in self._trained.items() if k[0] != "cuda"}
                _release_cuda(torch)
                fallback = {"from": "cuda", "to": "cpu", "reason": reason}
                device = "cpu"
                labels, diameter, region, grid, signals = self._run(
                    torch, plane, params, device, paths, cancel, progress, tiles, trained_or_none
                )
            progress(1.0)

        if params.diameter_px is not None:
            diameter_source = "params"
        elif trained_or_none is not None:
            diameter_source = "model_diam_labels"
        else:
            diameter_source = "size_model"
        effective: dict[str, Any] = {
            "model_type": MODEL_TYPE,
            "diameter_px": diameter,
            "diameter_source": diameter_source,
            "diam_mean": NUCLEI_DIAM_MEAN,
            "flow_threshold": params.flow_threshold,
            "cellprob_threshold": params.cellprob_threshold,
            "min_size": params.min_size_px,
            "tile_overlap": params.tile_overlap,
            "channels": [0, 0],
            "normalize": False,
            "batch_size": BATCH_SIZE,
            "bsize": TILE_SIZE,
            "augment": False,
            "resample": True,
            "max_size_fraction": MAX_SIZE_FRACTION,
            "seed": SEED,
            "torch_threads": threads,
            "torch_version": str(torch.__version__),
            "device_requested": params.device,
            "size_model_sha256": NUCLEI_SIZE_MODEL.sha256,
            "uncertainty": signals,
        }
        effective["tiles"] = {"rows": grid[0], "cols": grid[1], "total": grid[0] * grid[1]}
        if region is not None:
            effective["diameter_estimate_region"] = list(region)
        if fallback is not None:
            effective["device_fallback"] = fallback
        if device == "cuda":
            effective["gpu"] = self._gpu(torch)
        return SegmentationOutput(
            labels=labels,
            engine_version=self._version,
            model_id=MODEL_TYPE,
            model_sha256=trained_or_none.sha256 if trained_or_none is not None else NUCLEI_WEIGHTS.sha256,
            model_version=trained.version if trained is not None else None,
            device=device,
            effective_params=effective,
        )

    def _gpu(self, torch: Any) -> dict[str, Any]:
        """The GPU, driver and CUDA libraries a CUDA run used (read once per process)."""
        if self._gpu_record is None:
            index = torch.cuda.current_device()
            major, minor = torch.cuda.get_device_capability(index)
            driver: str | None = None
            if self._gpu_driver is not None:
                try:
                    driver = self._gpu_driver()
                except Exception:  # the record is informative; never fail a finished run for it
                    logger.debug("reading the NVIDIA driver version failed", exc_info=True)
            self._gpu_record = {
                "name": str(torch.cuda.get_device_name(index)),
                "compute_capability": f"{major}.{minor}",
                "driver_version": driver,
                "cuda_runtime": torch.version.cuda,
                "cudnn": torch.backends.cudnn.version(),
            }
        return dict(self._gpu_record)

    def _run(
        self,
        torch: Any,
        plane: np.ndarray,
        params: SegmentationParams,
        device: DeviceName,
        paths: dict[str, Path],
        cancel: CancelToken,
        progress: ProgressFn,
        tiles: TileFn | None = None,
        trained: TrainedWeights | None = None,
    ) -> tuple[np.ndarray, float, tuple[int, int, int, int] | None, tuple[int, int], dict[str, float | None]]:
        """Labels, the diameter used, the size-estimate region ``(y0, x0, y1, x1)`` if estimated, the tile
        grid and the uncertainty signals."""
        model, size_model = self._load(torch, device, paths)
        if trained is not None:
            model = self._load_trained(torch, device, trained)
        progress(0.4)
        cancel.raise_if_cancelled()
        region: tuple[int, int, int, int] | None = None
        if params.diameter_px is None and trained is not None:
            diameter = float(trained.diam_labels or NUCLEI_DIAM_MEAN)
        elif params.diameter_px is None:
            region = size_estimate_region(plane.shape)
            y0, x0, y1, x1 = region
            _seed(torch, device)
            estimate, _ = size_model.eval(
                np.ascontiguousarray(plane[y0:y1, x0:x1]), channels=[0, 0], normalize=False, batch_size=BATCH_SIZE
            )
            diameter = float(estimate)
            progress(0.6)
            cancel.raise_if_cancelled()
        else:
            diameter = float(params.diameter_px)
        grid = tile_grid(plane.shape, diameter, float(model.diam_mean), params.tile_overlap)
        total = grid[0] * grid[1]
        done = 0

        def count_tiles(_module: Any, inputs: tuple[Any, ...], _output: Any) -> None:
            nonlocal done
            done = min(total, done + int(inputs[0].shape[0]))
            progress(0.6 + 0.3 * done / total)  # first, so the tile report below publishes this progress
            if tiles is not None:
                tiles(TileProgress(done=done, total=total, rows=grid[0], cols=grid[1]))

        if tiles is not None:
            tiles(TileProgress(done=0, total=total, rows=grid[0], cols=grid[1]))
        hook = model.net.register_forward_hook(count_tiles)
        _seed(torch, device)
        try:
            masks, flows, _styles = model.eval(
                plane,
                batch_size=BATCH_SIZE,
                channels=[0, 0],
                normalize=False,
                diameter=diameter,
                flow_threshold=params.flow_threshold,
                cellprob_threshold=params.cellprob_threshold,
                min_size=params.min_size_px,
                max_size_fraction=MAX_SIZE_FRACTION,
                tile_overlap=params.tile_overlap,
                bsize=TILE_SIZE,
                augment=False,
                resample=True,
            )
        finally:
            hook.remove()
        labels = np.asarray(masks)
        if labels.shape != plane.shape or not np.issubdtype(labels.dtype, np.integer):
            raise BiaError(
                ErrorCode.INTERNAL,
                f"Cellpose returned masks of shape {labels.shape} and dtype {labels.dtype} "
                f"for a plane of shape {plane.shape}.",
            )
        return (
            np.ascontiguousarray(labels, dtype=np.uint32),
            diameter,
            region,
            grid,
            uncertainty_signals(labels, flows[1], flows[2]),
        )

    def _load_trained(self, torch: Any, device: DeviceName, trained: TrainedWeights) -> Any:
        """A registry version's network, loaded after its file matched the recorded SHA-256."""
        assert trained.path is not None and trained.sha256 is not None
        key = (device, trained.sha256)
        cached = self._trained.get(key)
        if cached is not None:
            return cached
        self._verify(WeightFile(trained.path.name, trained.path.stat().st_size, trained.sha256), trained.path)
        from cellpose import models as cellpose_models

        _seed(torch, device)
        try:
            model = cellpose_models.CellposeModel(
                gpu=device == "cuda",
                pretrained_model=str(trained.path),
                model_type=None,
                diam_mean=NUCLEI_DIAM_MEAN,
                device=torch.device(device),
                nchan=2,
            )
        except Exception as exc:
            if device == "cuda":
                raise
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"Cellpose could not load registry version {trained.version}: {type(exc).__name__}: {exc}",
            ) from exc
        if len(self._trained) >= TRAINED_CACHE:
            self._trained.pop(next(iter(self._trained)))
        self._trained[key] = model
        logger.info("Loaded registry model %s on %s", trained.version, device)
        return model

    def estimate_diameter(self, image: np.ndarray, cancel: CancelToken) -> tuple[float, tuple[int, int, int, int]]:
        """Diameter in pixels by the nuclei size model on :func:`size_estimate_region`, on the CPU.

        ``image`` is the normalised plane (as :meth:`segment` receives it). Waits at most
        :data:`ESTIMATE_LOCK_TIMEOUT_S` for a running segmentation, then raises ``BUSY``.
        """
        plane = validate_plane(image)
        if not self._lock.acquire(timeout=ESTIMATE_LOCK_TIMEOUT_S):
            raise BiaError(
                ErrorCode.BUSY,
                "Cellpose is busy with a segmentation; the diameter estimate waits for it.",
                retry_after_s=10,
            )
        try:
            cancel.raise_if_cancelled()
            paths = self.ensure_weights(cancel)
            torch = _import_torch()
            threads = torch_threads()
            if torch.get_num_threads() != threads:
                torch.set_num_threads(threads)
            _model, size_model = self._load(torch, "cpu", paths)
            region = size_estimate_region(plane.shape)
            y0, x0, y1, x1 = region
            _seed(torch, "cpu")
            estimate, _ = size_model.eval(
                np.ascontiguousarray(plane[y0:y1, x0:x1]), channels=[0, 0], normalize=False, batch_size=BATCH_SIZE
            )
            return float(estimate), region
        finally:
            self._lock.release()

    def _load(self, torch: Any, device: DeviceName, paths: dict[str, Path]) -> tuple[Any, Any]:
        cached = self._models.get(device)
        if cached is not None:
            return cached
        try:
            from cellpose import models as cellpose_models
        except ImportError as exc:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"Cellpose cannot be imported: {exc}") from exc
        _seed(torch, device)
        torch_device = torch.device(device)
        try:
            # The path ends in "nucleitorch_0", which Cellpose recognises as its built-in nuclei model.
            model = cellpose_models.CellposeModel(
                gpu=device == "cuda",
                pretrained_model=str(paths[NUCLEI_WEIGHTS.name]),
                model_type=None,
                diam_mean=NUCLEI_DIAM_MEAN,
                device=torch_device,
                nchan=2,
            )
            size_model = cellpose_models.SizeModel(
                cp_model=model, device=torch_device, pretrained_size=str(paths[NUCLEI_SIZE_MODEL.name])
            )
        except Exception as exc:
            if device == "cuda":
                raise  # the caller retries on the CPU
            raise BiaError(
                ErrorCode.MODEL_INVALID, f"Cellpose could not load the nuclei weights: {type(exc).__name__}: {exc}"
            ) from exc
        logger.info("Loaded Cellpose %s model on %s from %s", MODEL_TYPE, device, self._model_dir)
        self._models[device] = (model, size_model)
        return model, size_model

    # ------------------------------------------------------------------ weights

    def ensure_weights(
        self, cancel: CancelToken | None = None, progress: Callable[[float], None] | None = None
    ) -> dict[str, Path]:
        """Make every pinned weight file present and verified; return their paths by file name.

        Downloads missing files unless offline. Also usable to prefetch weights, e.g. when
        building an image: ``CellposeEngine(settings, model_dir=path).ensure_weights()``.
        """
        cancel = cancel if cancel is not None else CancelToken()
        report = progress if progress is not None else (lambda _fraction: None)
        missing = [w for w in WEIGHT_FILES if not (self._model_dir / w.name).is_file()]
        if missing and self._settings.offline:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"Cellpose nuclei weights ({', '.join(w.name for w in missing)}) are not cached in "
                f"{self._model_dir} and offline mode is on.",
            )
        total = sum(w.size for w in missing)
        done = 0
        paths: dict[str, Path] = {}
        for weight in WEIGHT_FILES:
            path = self._model_dir / weight.name
            if weight in missing:
                offset = done
                self._download(weight, path, cancel, lambda received, base=offset: report((base + received) / total))
                done += weight.size
            self._verify(weight, path)
            paths[weight.name] = path
        return paths

    def _verify(self, weight: WeightFile, path: Path) -> None:
        try:
            stat = path.stat()
            key = (stat.st_size, stat.st_mtime_ns)
            if self._verified.get(str(path)) == key:
                return
            matches = file_matches(path, weight)
        except OSError as exc:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"Cellpose weights {path} cannot be read: {exc}") from exc
        if not matches:
            raise BiaError(
                ErrorCode.MODEL_INVALID,
                f"Cached Cellpose weights {path} do not match the pinned SHA-256 {weight.sha256}.",
                recovery=f"Delete {path}; the pinned file downloads again on the next Cellpose run.",
            )
        self._verified[str(path)] = key

    def _download(
        self, weight: WeightFile, destination: Path, cancel: CancelToken, report: Callable[[int], None]
    ) -> None:
        url = f"{self._weights_url}/{weight.name}"
        download_pinned(url, destination, weight, label="Cellpose weights", cancel=cancel, report=report)


_TORCH: Any = None
"""The fully imported ``torch`` module, published by :func:`_import_torch`; ``None`` before."""


def _import_torch() -> Any:
    global _TORCH
    if _TORCH is not None:
        return _TORCH
    try:
        import torch
    except ImportError as exc:
        raise BiaError(ErrorCode.MODEL_UNAVAILABLE, f"PyTorch cannot be imported: {exc}") from exc
    # Cellpose 3.1 decorates its network with torch.jit.script_method, deprecated in recent
    # PyTorch; the notice concerns Cellpose's source, not this run, so it is not shown to users.
    warnings.filterwarnings("ignore", message=r"`torch\.jit\.script_method` is deprecated", category=FutureWarning)
    # Cellpose builds sparse COO tensors from valid indices; opting out explicitly keeps the
    # PyTorch default (no invariant checks) and silences the "implicitly disabled" notice.
    torch.sparse.check_sparse_tensor_invariants.disable()
    _TORCH = torch
    return torch


def uncertainty_signals(labels: np.ndarray, flows: Any, cellprob: Any) -> dict[str, float | None]:
    """Active-learning signals of one Cellpose result (see the module notes)."""
    mask = labels > 0
    if not mask.any():
        return {"mean_cellprob": None, "low_cellprob_fraction": None, "mean_flow_error": None}
    probability = 1.0 / (1.0 + np.exp(-np.asarray(cellprob, dtype=np.float64)[mask]))
    flow_error: float | None = None
    if labels.size <= FLOW_ERROR_MAX_PIXELS and np.asarray(flows).shape[1:] == labels.shape:
        from cellpose import metrics

        # Cellpose's default device is None, which masks_to_flows cannot use: compute on the CPU.
        # Tiny objects give empty means inside Cellpose (NaN errors); they are left out of the mean.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            errors, _ = metrics.flow_error(
                np.asarray(labels, dtype=np.int32), np.asarray(flows), device=_import_torch().device("cpu")
            )
        present = np.bincount(labels.ravel(), minlength=int(labels.max()) + 1)[1:] > 0
        valid = errors[present & np.isfinite(errors)]
        flow_error = round(float(valid.mean()), 6) if valid.size else None
    return {
        "mean_cellprob": round(float(probability.mean()), 6),
        "low_cellprob_fraction": round(float((probability < 0.5).mean()), 6),
        "mean_flow_error": flow_error,
    }


def _seed(torch: Any, device: DeviceName) -> None:
    np.random.seed(SEED)  # Cellpose code paths may draw from the legacy global generator
    torch.manual_seed(SEED)
    if device == "cuda":
        torch.cuda.manual_seed_all(SEED)
        torch.backends.cudnn.deterministic = True
        torch.backends.cudnn.benchmark = False


def _release_cuda(torch: Any) -> None:
    try:
        torch.cuda.empty_cache()
    except Exception as exc:  # the device may be in an error state; the CPU retry does not need it
        logger.debug("torch.cuda.empty_cache failed after a CUDA error: %s", exc)

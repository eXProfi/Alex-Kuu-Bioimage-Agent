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

Device. ``cpu`` always uses the CPU; ``cuda`` and ``auto`` use CUDA only when
``torch.cuda.is_available()``. A failure on CUDA is retried once on the CPU and
recorded in ``effective_params["device_fallback"]``; so is a ``cuda`` request on
a machine without CUDA.
"""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import tempfile
import threading
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from importlib import util
from pathlib import Path
from typing import Any, Literal

import numpy as np

from ..domain.errors import BiaError, ErrorCode
from ..domain.ports import CancelToken, ProgressFn
from ..domain.types import EngineDescriptor, SegmentationOutput, SegmentationParams
from ..settings import Settings
from ._common import package_version, validate_plane

logger = logging.getLogger(__name__)

ENGINE_NAME = "cellpose"
MODEL_TYPE = "nuclei"
WEIGHTS_URL = "https://www.cellpose.org/models"
NUCLEI_DIAM_MEAN = 17.0  # Cellpose's built-in mean diameter of the nuclei model, in pixels

SEED = 0
BATCH_SIZE = 8
TILE_SIZE = 224  # Cellpose ``bsize``; the network was trained on 224 px tiles
MAX_SIZE_FRACTION = 0.4  # Cellpose default: masks above 40 % of the plane are discarded
MAX_TORCH_THREADS = 8
# The size model estimates the diameter on a central crop of at most this side. Its second
# pass upsamples the input by up to 17 / 5 = 3.4 (the style estimate is floored at 5 px), so
# a full 4096 px plane could need about 14k x 14k px of network input and flows.
SIZE_ESTIMATE_MAX_SIDE = 512

_CHUNK_BYTES = 1 << 20
_CONNECT_TIMEOUT_S = 10.0
_READ_TIMEOUT_S = 60.0  # per read; cellpose.org can be slow (about 100 KB/s observed)

DeviceName = Literal["cpu", "cuda"]


@dataclass(frozen=True)
class WeightFile:
    name: str
    size: int
    sha256: str


# Pinned from https://www.cellpose.org/models on 2026-12-09 (both files unchanged since December 2020).
NUCLEI_WEIGHTS = WeightFile(
    "nucleitorch_0", 26_563_614, "89ca45e4a45048d5010d29621466b1274b91b3dcb9714dce9f9e90a9a8671303"
)
NUCLEI_SIZE_MODEL = WeightFile(
    "size_nucleitorch_0.npy", 3_627, "a79107c9f284b569dd65f3a7363014d613a3403241c062822f07b6f026b4d3ef"
)
WEIGHT_FILES: tuple[WeightFile, ...] = (NUCLEI_WEIGHTS, NUCLEI_SIZE_MODEL)


class _DownloadFailed(Exception):
    """A download that finished but cannot be used (status, size or hash)."""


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


def size_estimate_region(shape: tuple[int, ...]) -> tuple[int, int, int, int]:
    """Central ``(y0, x0, y1, x1)`` window, at most :data:`SIZE_ESTIMATE_MAX_SIDE` per side."""
    height, width = int(shape[0]), int(shape[1])
    h, w = min(height, SIZE_ESTIMATE_MAX_SIDE), min(width, SIZE_ESTIMATE_MAX_SIDE)
    y0, x0 = (height - h) // 2, (width - w) // 2
    return y0, x0, y0 + h, x0 + w


def torch_threads() -> int:
    """PyTorch intra-op threads used for every Cellpose run in this process."""
    return max(1, min(os.cpu_count() or 1, MAX_TORCH_THREADS))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(_CHUNK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


class CellposeEngine:
    """Cellpose ``nuclei`` model; implements ``SegmentationEngine``.

    ``model_dir`` overrides Cellpose's model directory and ``weights_url`` the
    download base URL (both for deployment and tests).
    """

    def __init__(self, settings: Settings, *, model_dir: Path | None = None, weights_url: str = WEIGHTS_URL) -> None:
        self._settings = settings
        self._model_dir = Path(model_dir) if model_dir is not None else default_model_dir()
        self._weights_url = weights_url.rstrip("/")
        self._version = f"cellpose {package_version('cellpose')}, torch {package_version('torch')}"
        self._lock = threading.Lock()  # serialises segment(); model instances are not thread-safe
        self._models: dict[DeviceName, tuple[Any, Any]] = {}
        self._verified: dict[str, tuple[int, int]] = {}  # path -> (size, mtime_ns) whose hash matched

    @property
    def name(self) -> str:
        return ENGINE_NAME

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
        )

    # ------------------------------------------------------------------ segmentation

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
    ) -> SegmentationOutput:
        plane = validate_plane(image)
        if params.model != MODEL_TYPE:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The Cellpose engine supports the {MODEL_TYPE!r} model; got {params.model!r}.",
                field="params.model",
            )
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
                labels, diameter, region = self._run(torch, plane, params, device, paths, cancel, progress)
            except BiaError:
                raise
            except Exception as exc:
                if device != "cuda":
                    raise
                reason = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("Cellpose failed on CUDA, retrying on CPU: %s", reason)
                self._models.pop("cuda", None)
                _release_cuda(torch)
                fallback = {"from": "cuda", "to": "cpu", "reason": reason}
                device = "cpu"
                labels, diameter, region = self._run(torch, plane, params, device, paths, cancel, progress)
            progress(1.0)

        effective: dict[str, Any] = {
            "model_type": MODEL_TYPE,
            "diameter_px": diameter,
            "diameter_source": "params" if region is None else "size_model",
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
        }
        if region is not None:
            effective["diameter_estimate_region"] = list(region)
        if fallback is not None:
            effective["device_fallback"] = fallback
        return SegmentationOutput(
            labels=labels,
            engine_version=self._version,
            model_id=MODEL_TYPE,
            model_sha256=NUCLEI_WEIGHTS.sha256,
            device=device,
            effective_params=effective,
        )

    def _run(
        self,
        torch: Any,
        plane: np.ndarray,
        params: SegmentationParams,
        device: DeviceName,
        paths: dict[str, Path],
        cancel: CancelToken,
        progress: ProgressFn,
    ) -> tuple[np.ndarray, float, tuple[int, int, int, int] | None]:
        """Labels, the diameter used and the size-estimate region ``(y0, x0, y1, x1)`` if estimated."""
        model, size_model = self._load(torch, device, paths)
        progress(0.4)
        cancel.raise_if_cancelled()
        region: tuple[int, int, int, int] | None = None
        if params.diameter_px is None:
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
        _seed(torch, device)
        masks, _flows, _styles = model.eval(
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
        labels = np.asarray(masks)
        if labels.shape != plane.shape or not np.issubdtype(labels.dtype, np.integer):
            raise BiaError(
                ErrorCode.INTERNAL,
                f"Cellpose returned masks of shape {labels.shape} and dtype {labels.dtype} "
                f"for a plane of shape {plane.shape}.",
            )
        return np.ascontiguousarray(labels, dtype=np.uint32), diameter, region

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
            matches = stat.st_size == weight.size and _sha256_file(path) == weight.sha256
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
        import httpx  # loaded only when weights are missing, to keep server start fast

        url = f"{self._weights_url}/{weight.name}"
        logger.info("Downloading Cellpose weights %s (%d bytes) to %s", url, weight.size, destination)
        partial: Path | None = None
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(prefix=f".{weight.name}.", suffix=".part", dir=destination.parent)
            partial = Path(name)
            digest = hashlib.sha256()
            received = 0
            timeout = httpx.Timeout(_READ_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S)
            with (
                os.fdopen(handle, "wb") as out,
                httpx.Client(timeout=timeout, follow_redirects=True) as client,
                client.stream("GET", url) as response,
            ):
                if response.status_code != 200:
                    raise _DownloadFailed(f"HTTP status {response.status_code}")
                for chunk in response.iter_bytes(_CHUNK_BYTES):
                    cancel.raise_if_cancelled()
                    received += len(chunk)
                    if received > weight.size:
                        raise _DownloadFailed(f"the response is larger than the pinned {weight.size} bytes")
                    digest.update(chunk)
                    out.write(chunk)
                    report(received)
            if received != weight.size:
                raise _DownloadFailed(f"received {received} of {weight.size} bytes")
            if digest.hexdigest() != weight.sha256:
                raise _DownloadFailed("the content does not match the pinned SHA-256")
            os.replace(partial, destination)
            partial = None
        except BiaError:
            raise
        except (httpx.HTTPError, OSError, _DownloadFailed) as exc:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"Could not download Cellpose weights {weight.name} from {url}: {type(exc).__name__}: {exc}",
            ) from exc
        finally:
            if partial is not None:
                partial.unlink(missing_ok=True)
        logger.info("Downloaded Cellpose weights %s (sha256 %s)", weight.name, weight.sha256)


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

"""Ports: the narrow interfaces the App composes. Implementations live in
``sources``, ``engines``, ``store``, ``tracking`` and ``agent`` (the
``ToolCaller`` in ``mcp_server``); interfaces (api, mcp_server, cli) never
import those implementations directly, only the App.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol, runtime_checkable

import numpy as np

from .errors import BiaError, ErrorCode
from .types import (
    AgentMessage,
    AgentProviderName,
    AgentReply,
    EngineDescriptor,
    EvalReport,
    ImageMetadata,
    ModelPullReport,
    PinnedModelInfo,
    RunManifest,
    SegmentationOutput,
    SegmentationParams,
    TileProgress,
    ToolCallOutcome,
    ToolDefinition,
    TrackingRecord,
    TrackingStatus,
)

ProgressFn = Callable[[float], None]
"""Reports progress of the current stage as a fraction in [0, 1]."""

TileFn = Callable[[TileProgress], None]
"""Reports the network tiles of a tiled engine: done of total in the grid (task_0011 Tile progress)."""


class CancelToken:
    """Cooperative cancellation flag checked at stage boundaries."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise BiaError(ErrorCode.CANCELLED, "The job was cancelled.")


@runtime_checkable
class ImageSource(Protocol):
    """Read-only access to one image. Arrays use the 5-D (t, c, z, y, x) convention.

    Implementations enforce the size limits from Settings and raise BiaError with
    INPUT_TOO_LARGE, SOURCE_UNREACHABLE or SOURCE_INVALID. They are safe to call
    from several threads (viewer tiles and the compute worker read concurrently).
    """

    @property
    def ref(self) -> str: ...

    def metadata(self) -> ImageMetadata: ...

    def read_plane(self, t: int, c: int, z: int | Literal["max"], level: int) -> np.ndarray:
        """Return one 2-D (y, x) plane at a pyramid level in its native dtype."""
        ...

    def read_region(self, t: int, c: int, z: int, level: int, y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
        """Return a 2-D window [y0:y1, x0:x1] (level coordinates, clipped to bounds)."""
        ...

    def close(self) -> None: ...


@runtime_checkable
class SegmentationEngine(Protocol):
    """Instance segmentation of one normalised 2-D plane.

    ``image`` is float32 scaled so that the configured percentiles map to [0, 1];
    values outside that range are kept, not clipped. Engines must be deterministic
    for equal inputs, parameters and device. They may only be called from the
    single compute worker thread, which owns model instances. An engine that runs
    its network tile by tile reports the tiles through ``tiles`` when it is given.
    """

    @property
    def name(self) -> str: ...

    def describe(self) -> EngineDescriptor: ...

    def segment(
        self,
        image: np.ndarray,
        params: SegmentationParams,
        cancel: CancelToken,
        progress: ProgressFn,
        tiles: TileFn | None = None,
    ) -> SegmentationOutput: ...


@runtime_checkable
class PinnedModelProvider(Protocol):
    """An engine whose published models are pinned in code (ID, version, file SHA-256).

    ``pull_model`` downloads missing files (unless offline), verifies every file
    against its pin and runs the model's packaged self-test; a file or a test
    that does not match raises ``MODEL_INVALID``, a missing file that cannot be
    fetched ``MODEL_UNAVAILABLE``.
    """

    def pinned_models(self) -> list[PinnedModelInfo]: ...

    def pull_model(self, rdf_id: str, cancel: CancelToken, progress: ProgressFn) -> ModelPullReport: ...


@runtime_checkable
class Tracker(Protocol):
    """Experiment tracking (MLflow) of finished runs and evaluations.

    Logging never fails a run: implementations log their own errors and return.
    ``log_run`` may return before the record is written and is idempotent per run;
    ``close`` flushes. ``sync`` logs stored runs a short-lived process finished
    without flushing (for example a killed stdio MCP server); ``load`` runs on the
    tracker's own thread.
    """

    def status(self, limit: int) -> TrackingStatus: ...

    def log_run(self, manifest: RunManifest, run_dir: Path) -> None: ...

    def sync(self, load: Callable[[], list[tuple[RunManifest, Path]]]) -> None: ...

    def log_evaluation(self, report: EvalReport, eval_dir: Path) -> TrackingRecord: ...

    def close(self) -> None: ...


@runtime_checkable
class DiameterEstimator(Protocol):
    """An engine that estimates the object diameter of a normalised plane (Estimate diameter).

    Returns the diameter in pixels and the ``(y0, x0, y1, x1)`` window it evaluated; raises
    ``BUSY`` when the model is held by a running segmentation for too long.
    """

    def estimate_diameter(self, image: np.ndarray, cancel: CancelToken) -> tuple[float, tuple[int, int, int, int]]: ...


@runtime_checkable
class AgentProvider(Protocol):
    """A language model that answers with text or asks for tool calls (built-in assistant, task_0009).

    ``complete`` sends the whole provider-neutral conversation each time and
    returns one reply; it raises ``BiaError`` ``MODEL_UNAVAILABLE`` when the
    provider cannot be reached or rejects the request. Credentials stay inside
    the implementation and never appear in messages, errors or logs.
    """

    @property
    def name(self) -> AgentProviderName: ...

    @property
    def model(self) -> str: ...

    @property
    def endpoint(self) -> str: ...

    @property
    def local(self) -> bool:
        """True when the model runs on this machine (no per-token cost)."""
        ...

    async def complete(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> AgentReply: ...


@runtime_checkable
class ToolCaller(Protocol):
    """Tool access of the built-in assistant: an MCP client session on the product MCP server.

    Calls go through the same handlers, recorder and traffic log as any other
    MCP client; ``list_tools`` returns the server's ``tools/list`` catalog.
    """

    @property
    def client(self) -> str: ...

    async def list_tools(self) -> list[ToolDefinition]: ...

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolCallOutcome: ...


@dataclass(frozen=True)
class TrainedWeights:
    """A model registry version resolved for the cellpose engine (task_0015).

    ``path`` is ``None`` for ``base``, the pinned pretrained weights the engine owns. A trained
    version's file must have ``sha256`` before it is loaded.
    """

    version: str
    path: Path | None
    sha256: str | None
    diam_labels: float | None


ModelResolver = Callable[[str], TrainedWeights]
"""Resolves ``SegmentationParams.model`` (``nuclei`` or ``nuclei@<version>``) to registry weights."""


@runtime_checkable
class RegistryBoundEngine(Protocol):
    """An engine whose model comes from the App's model registry (the cellpose engine)."""

    def bind_models(self, resolve: ModelResolver) -> None: ...

    def base_weights(self) -> Path:
        """Path of the engine's pinned pretrained weights (the ``base`` registry version)."""
        ...

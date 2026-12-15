"""Example projects of the Home empty state (task_0013): prepare their data, then Home scans the folder.

* ``synthetic-plate`` — offline: a complete 6-well plate generated from the F2
  synthetic nuclei (``fixtures.write_synthetic_plate``) with a nuclear marker in
  0 %, 30 % and 70 % of the nuclei per column, plus its layout CSV, written into
  ``<data_root>/demo``. It takes about a second, so it is prepared in the call.
* ``bbbc013`` — the plate of fixture F5 (BBBC013, CC BY 3.0) and its layout,
  downloaded from the pinned host and SHA-256 checked into ``<data_root>/f5``.
  The download (about 32 MB) runs on a background thread with byte progress and
  cooperative cancellation (``CancelToken``), so no request blocks on it.

Nothing is written outside the data root. Preparation state lives in this
process only; files already verified on disk make an example ready at once.
"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from typing import Final

from . import fixtures
from .domain.errors import BiaError, ErrorCode
from .domain.ports import CancelToken
from .domain.types import ExamplePreparation, JobState, QuickExample, QuickExampleId
from .groundtruth import f5
from .settings import Settings

logger = logging.getLogger(__name__)

SYNTHETIC_FOLDER: Final = "demo/plate"
SYNTHETIC_LAYOUT: Final = "demo/plate_layout.csv"
CANCEL_MESSAGE: Final = "Cancelled by request."
EXAMPLE_IDS: Final[tuple[QuickExampleId, ...]] = ("synthetic-plate", "bbbc013")


class QuickExamples:
    """Owner of the example data preparations of one App (thread-safe)."""

    def __init__(self, settings: Settings, fixture_lock: threading.Lock) -> None:
        self._settings = settings
        self._fixture_lock = fixture_lock  # shared with App.fetch_plate_fixture
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()  # one synthetic write at a time; never waits for a download
        self._state: dict[QuickExampleId, ExamplePreparation] = {}
        self._tokens: dict[QuickExampleId, CancelToken] = {}
        self._threads: dict[QuickExampleId, threading.Thread] = {}
        self._closed = False

    def list(self) -> list[QuickExample]:
        return [self.get(example_id) for example_id in EXAMPLE_IDS]

    def get(self, example_id: str) -> QuickExample:
        root = self._settings.resolved_data_root
        with self._lock:
            preparation = self._state.get(_known(example_id))
            preparation = preparation.model_copy() if preparation else None
        if example_id == "synthetic-plate":
            ready = (root / SYNTHETIC_LAYOUT).is_file() and all(
                (root / SYNTHETIC_FOLDER / f"synthetic_{well}.ome.tif").is_file()
                for well in fixtures.SYNTHETIC_PLATE_WELLS
            )
            return QuickExample(
                id="synthetic-plate",
                folder=SYNTHETIC_FOLDER,
                layout_csv=SYNTHETIC_LAYOUT,
                network=False,
                licence="Generated locally (fixture F2 generator)",
                ready=ready,
                preparation=preparation,
            )
        info = f5.f5_info(self._settings)
        return QuickExample(
            id="bbbc013",
            folder=info.plate_folder,
            layout_csv=info.layout_csv,
            network=True,
            download_bytes=f5.plate_download_bytes(),
            licence=info.licence.split(" (", 1)[0],
            source=info.source,
            citation=info.citation,
            ready=f5.plate_ready(self._settings),
            unavailable="offline" if self._settings.offline else None,
            preparation=preparation,
        )

    def prepare(self, example_id: str) -> QuickExample:
        """Make the example's data present: at once (synthetic) or by starting the download (F5)."""
        example = self.get(example_id)
        if example.ready:
            return example
        if example.id == "synthetic-plate":
            self._write_synthetic()
            return self.get(example_id)
        if self._settings.offline:
            raise BiaError(
                ErrorCode.SOURCE_UNREACHABLE,
                "The BBBC013 example must be downloaded, and the server runs in offline mode.",
                field="example_id",
                recovery="Use the synthetic example, or unset BIA_OFFLINE and restart the server.",
            )
        with self._lock:
            if self._closed:
                raise BiaError(ErrorCode.BUSY, "The application is closing.")
            current = self._state.get("bbbc013")
            if current is not None and current.state in ("queued", "running"):
                return example
            token = CancelToken()
            self._tokens["bbbc013"] = token
            self._state["bbbc013"] = ExamplePreparation(
                state="running", stage="download", bytes_total=example.download_bytes, started_at=datetime.now(UTC)
            )
            thread = threading.Thread(target=self._download, args=(token,), name="bia-example-bbbc013", daemon=True)
            self._threads["bbbc013"] = thread
            thread.start()
        logger.info("example bbbc013: download started")
        return self.get(example_id)

    def cancel(self, example_id: str) -> QuickExample:
        """Ask a running download to stop at its next block or image; finished files are kept."""
        known = _known(example_id)
        with self._lock:
            current = self._state.get(known)
            token = self._tokens.get(known)
            if current is not None and current.state == "running" and token is not None:
                token.cancel()
                self._state[known] = current.model_copy(update={"cancel_requested": True})
        return self.get(example_id)

    def close(self, timeout_s: float = 10.0) -> None:
        with self._lock:
            self._closed = True
            for token in self._tokens.values():
                token.cancel()
            threads = list(self._threads.values())
        for thread in threads:
            thread.join(timeout_s)

    # -- internals ----------------------------------------------------------------

    def _write_synthetic(self) -> None:
        root = self._settings.resolved_data_root
        started = datetime.now(UTC)
        try:
            with self._write_lock:
                fixtures.write_synthetic_plate(root / SYNTHETIC_FOLDER, root / SYNTHETIC_LAYOUT)
        except OSError as exc:
            error = BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"The data root {root} is not writable: {exc.strerror or exc}.",
                field="data_root",
                recovery="Point BIA_DATA_ROOT at a writable directory.",
            )
            self._set("synthetic-plate", started, "failed", error=error)
            raise error from exc
        self._set("synthetic-plate", started, "succeeded", stage="write")
        logger.info("example synthetic-plate written to %s", root / SYNTHETIC_FOLDER)

    def _download(self, token: CancelToken) -> None:
        state: JobState = "succeeded"
        error: BiaError | None = None
        try:
            with self._fixture_lock:
                f5.fetch_f5(self._settings, samples=False, cancel=token, received=self._received)
        except BiaError as exc:
            state = "cancelled" if exc.code is ErrorCode.CANCELLED else "failed"
            error = BiaError(ErrorCode.CANCELLED, CANCEL_MESSAGE) if state == "cancelled" else exc
        except Exception as exc:  # reported in the example state; the server keeps running
            logger.exception("example bbbc013: download crashed")
            state, error = "failed", BiaError(ErrorCode.INTERNAL, f"Unexpected error: {type(exc).__name__}: {exc}")
        with self._lock:
            current = self._state["bbbc013"]
            self._state["bbbc013"] = current.model_copy(
                update={
                    "state": state,
                    "progress": 1.0 if state == "succeeded" else current.progress,
                    "finished_at": datetime.now(UTC),
                    "error": error.payload() if error else None,
                }
            )
            self._threads.pop("bbbc013", None)
        logger.info("example bbbc013: download %s", state)

    def _received(self, done: int) -> None:
        with self._lock:
            current = self._state["bbbc013"]
            total = max(current.bytes_total, 1)
            # Downloading is 90 % of the work; converting the 96 wells to OME-TIFF (the last step) the rest.
            self._state["bbbc013"] = current.model_copy(
                update={
                    "bytes_done": min(done, current.bytes_total),
                    "progress": round(0.9 * min(done / total, 1), 4),
                    "stage": "convert" if done >= current.bytes_total else "download",
                }
            )

    def _set(
        self,
        example_id: QuickExampleId,
        started: datetime,
        state: JobState,
        *,
        stage: str | None = None,
        error: BiaError | None = None,
    ) -> None:
        with self._lock:
            self._state[example_id] = ExamplePreparation.model_validate(
                {
                    "state": state,
                    "stage": stage,
                    "progress": 1.0 if state == "succeeded" else 0.0,
                    "started_at": started,
                    "finished_at": datetime.now(UTC),
                    "error": error.payload() if error else None,
                }
            )


def _known(example_id: str) -> QuickExampleId:
    for known in EXAMPLE_IDS:
        if example_id == known:
            return known
    raise BiaError(
        ErrorCode.INVALID_ARGUMENT,
        f"Unknown example {example_id!s:.80}.",
        field="example_id",
        recovery=f"Use one of: {', '.join(EXAMPLE_IDS)}.",
    )


__all__ = ["EXAMPLE_IDS", "SYNTHETIC_FOLDER", "SYNTHETIC_LAYOUT", "QuickExamples"]

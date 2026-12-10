"""napari launcher of the server machine (control C11 "Open in napari").

napari is an optional dependency (``uv sync --extra napari``) and runs in its
own process: ``python -m bioimage_agent view RUN_ID`` with the server's run
store, data root and cache, so the viewer reads the same runs through its own
embedded ``App``. The launcher is offered only when napari and a Qt binding are
importable, a desktop display exists and the server is bound to loopback (the
browser and the server then share one machine; a remote client must never
start windows on the server's desktop).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import logging
import os
import subprocess
import sys
import threading

from .domain.errors import BiaError, ErrorCode
from .domain.types import NapariLaunch, NapariStatus
from .settings import Settings

logger = logging.getLogger(__name__)

QT_BINDINGS = ("PyQt6", "PySide6", "PyQt5", "PySide2")
INSTALL_HINT = "Install the optional napari extra on the server machine: uv sync --extra tracking --extra napari."
EARLY_EXIT_WAIT_S = 1.5
VIEWERS_KEPT = 32


def napari_installed() -> tuple[str | None, str | None]:
    """``(napari version, None)`` when napari and a Qt binding are importable, else ``(None, reason)``."""
    if importlib.util.find_spec("napari") is None:
        return None, "napari is not installed on the server machine."
    if not any(importlib.util.find_spec(name) is not None for name in QT_BINDINGS):
        return None, "napari is installed without a Qt binding (PyQt6, PySide6, PyQt5 or PySide2)."
    try:
        return importlib.metadata.version("napari"), None
    except importlib.metadata.PackageNotFoundError:
        return "unknown", None


def napari_status(settings: Settings) -> NapariStatus:
    version, reason = napari_installed()
    if reason is None and not settings.is_loopback_bind:
        reason = "The server is bound to a non-loopback address; napari would open on the server's desktop."
    if (
        reason is None
        and sys.platform.startswith("linux")
        and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    ):
        reason = "The server machine has no desktop display (DISPLAY or WAYLAND_DISPLAY is unset)."
    return NapariStatus(available=reason is None, version=version, reason=reason)


def viewer_command(run_id: str) -> list[str]:
    return [sys.executable, "-m", "bioimage_agent", "view", run_id]


def viewer_environment(settings: Settings) -> dict[str, str]:
    """The current environment with this server's store, data and cache locations made explicit."""
    env = dict(os.environ)
    env.update(
        {
            "BIA_HOME": str(settings.home),
            "BIA_RUNS_DIR": str(settings.resolved_runs_dir),
            "BIA_DATA_ROOT": str(settings.resolved_data_root),
            "BIA_CACHE_DIR": str(settings.resolved_cache_dir),
            "BIA_MODELS_DIR": str(settings.resolved_models_dir),
            "BIA_OFFLINE": "true" if settings.offline else "false",
            # pydantic-settings decodes tuple-typed variables as JSON.
            "BIA_ALLOWED_HOSTS": json.dumps(list(settings.allowed_hosts)),
        }
    )
    return env


class ViewerLauncher:
    """Starts napari viewer processes and reaps the ones that exited. Thread-safe."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._processes: list[subprocess.Popen[bytes]] = []
        self._status: NapariStatus | None = None

    def status(self) -> NapariStatus:
        with self._lock:
            if self._status is None:  # package presence is fixed for the life of the process
                self._status = napari_status(self._settings)
            return self._status

    def launch(self, run_id: str) -> NapariLaunch:
        status = self.status()
        if not status.available:
            code = ErrorCode.UNAUTHORIZED if not self._settings.is_loopback_bind else ErrorCode.INVALID_ARGUMENT
            raise BiaError(
                code,
                status.reason or "napari cannot be launched on this server.",
                field="napari",
                recovery=INSTALL_HINT if status.version is None else "Run `bia view RUN_ID` on the server machine.",
            )
        command = viewer_command(run_id)
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        process = subprocess.Popen(  # noqa: S603 - fixed argv: this interpreter, module and a validated run ID
            command,
            env=viewer_environment(self._settings),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
            start_new_session=sys.platform != "win32",
        )
        try:
            code = process.wait(EARLY_EXIT_WAIT_S)
        except subprocess.TimeoutExpired:
            code = None
        if code is not None:
            raise BiaError(
                ErrorCode.INTERNAL,
                f"napari exited immediately with code {code}.",
                field="napari",
                recovery=f"Run `bia view {run_id}` in a terminal on the server machine to see the reason.",
            )
        with self._lock:
            self._processes = [p for p in self._processes if p.poll() is None][-VIEWERS_KEPT:]
            self._processes.append(process)
        logger.info("napari viewer started for %s (pid %d)", run_id, process.pid)
        return NapariLaunch(run_id=run_id, pid=process.pid, command=command)

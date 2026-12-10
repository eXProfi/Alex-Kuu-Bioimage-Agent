"""Resource telemetry of the server machine for the Deploy & CI tab (task_0008).

A daemon thread samples, every ``interval_s`` seconds, whole-machine CPU and
memory, disk and network throughput (``psutil``), the NVIDIA GPU through
``nvidia-smi`` (utilisation and memory; absent GPUs give ``null`` values and a
reason), the job queue and the run-store size (both through callables the
composition root passes in). The newest ``history_s`` seconds are kept in a
bounded ring; :meth:`TelemetrySampler.series` returns one window of it as
parallel columns. Nothing leaves the machine.

In a container ``psutil`` reads the kernel's whole-machine counters, so CPU
and memory describe the node (or the Docker VM), not the container's cgroup.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import psutil

from .domain.types import GpuInfo, QueueStatus, TelemetrySeries

logger = logging.getLogger(__name__)

MIB = 1024 * 1024
NVIDIA_SMI_TIMEOUT_S = 5.0
GPU_RETRY_S = 60.0  # after nvidia-smi fails, try again at most this often
_QUERY = "name,driver_version,memory.total,memory.used,utilization.gpu"


@dataclass(frozen=True)
class GpuSample:
    info: GpuInfo
    percent: float | None
    memory_used_bytes: int | None


def _number(text: str) -> float | None:
    text = text.strip()
    try:
        return float(text)
    except ValueError:  # "[N/A]" or "[Not Supported]"
        return None


def parse_nvidia_smi(output: str) -> GpuSample | None:
    """First GPU of ``nvidia-smi --query-gpu=<_QUERY> --format=csv,noheader,nounits`` (MiB and %)."""
    for line in output.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 5 or not parts[0]:
            continue
        total, used, util = _number(parts[2]), _number(parts[3]), _number(parts[4])
        info = GpuInfo(
            name=parts[0],
            driver_version=parts[1] or None,
            memory_total_bytes=int((total or 0) * MIB),
            source="nvidia-smi",
        )
        return GpuSample(info, util, None if used is None else int(used * MIB))
    return None


class NvidiaSmi:
    """Reads the first NVIDIA GPU with the driver's ``nvidia-smi``; ``reason`` says why not."""

    def __init__(self, executable: str | None = None, *, run: Callable[..., str] | None = None) -> None:
        self._exe = executable if executable is not None else shutil.which("nvidia-smi")
        self._run = run or self._run_process
        self.reason: str | None = None if self._exe else "nvidia-smi was not found (no NVIDIA driver on this machine)"
        self._failed_at: float | None = None

    @staticmethod
    def _run_process(argv: list[str]) -> str:
        return subprocess.run(  # noqa: S603 - fixed argv; the executable comes from PATH lookup of nvidia-smi
            argv,
            capture_output=True,
            text=True,
            timeout=NVIDIA_SMI_TIMEOUT_S,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # no console window on Windows
        ).stdout

    def sample(self) -> GpuSample | None:
        if not self._exe:
            return None
        if self._failed_at is not None and time.monotonic() - self._failed_at < GPU_RETRY_S:
            return None
        try:
            sample = parse_nvidia_smi(self._run([self._exe, f"--query-gpu={_QUERY}", "--format=csv,noheader,nounits"]))
        except (OSError, subprocess.SubprocessError) as exc:
            self._failed_at = time.monotonic()
            self.reason = f"nvidia-smi failed: {type(exc).__name__}"
            logger.debug("nvidia-smi failed", exc_info=True)
            return None
        if sample is None:
            self._failed_at = time.monotonic()
            self.reason = "nvidia-smi reported no GPU"
            return None
        self._failed_at = None
        self.reason = None
        return sample


def gpu_driver_version() -> str | None:
    """NVIDIA driver version of the first GPU from ``nvidia-smi``; None without one."""
    sample = NvidiaSmi().sample()
    return sample.info.driver_version if sample is not None else None


@dataclass(frozen=True)
class Sample:
    t: datetime
    cpu_percent: float | None
    memory_used_bytes: int | None
    disk_read_bps: float | None
    disk_write_bps: float | None
    net_recv_bps: float | None
    gpu_percent: float | None
    gpu_memory_used_bytes: int | None
    queue_running: int
    queue_queued: int
    store_bytes: int


class HostProbe:
    """Whole-machine CPU, memory, disk and network counters; rates are deltas between calls."""

    def __init__(self) -> None:
        self.cpu_count = psutil.cpu_count(logical=True) or 1
        self.memory_total_bytes = int(psutil.virtual_memory().total)
        psutil.cpu_percent(interval=None)  # the first call only sets the reference point
        self._last: tuple[float, int | None, int | None, int | None] | None = None
        self._last = self._counters()

    @staticmethod
    def _counters() -> tuple[float, int | None, int | None, int | None]:
        try:
            disk = psutil.disk_io_counters()
        except (OSError, RuntimeError):  # no disk counters (some containers)
            disk = None
        try:
            net = psutil.net_io_counters()
        except (OSError, RuntimeError):
            net = None
        return (
            time.monotonic(),
            None if disk is None else int(disk.read_bytes),
            None if disk is None else int(disk.write_bytes),
            None if net is None else int(net.bytes_recv),
        )

    def sample(self) -> tuple[float | None, int | None, float | None, float | None, float | None]:
        """``(cpu_percent, memory_used_bytes, disk_read_bps, disk_write_bps, net_recv_bps)``."""
        cpu = float(psutil.cpu_percent(interval=None))
        memory = psutil.virtual_memory()
        now = self._counters()
        previous, self._last = self._last, now

        def rate(index: int) -> float | None:
            if previous is None or previous[index] is None or now[index] is None:
                return None
            elapsed = now[0] - previous[0]
            delta = now[index] - previous[index]  # type: ignore[operator]
            return max(0.0, delta / elapsed) if elapsed > 0 else None

        return cpu, int(memory.total - memory.available), rate(1), rate(2), rate(3)


class TelemetrySampler:
    """Bounded in-memory history of machine samples, filled by one daemon thread."""

    def __init__(
        self,
        *,
        queue: Callable[[], QueueStatus],
        store_bytes: Callable[[], int],
        interval_s: float = 5.0,
        history_s: int = 3600,
        gpu: NvidiaSmi | None = None,
        host: HostProbe | None = None,
    ) -> None:
        self.interval_s = float(interval_s)
        self.history_s = int(history_s)
        self._queue = queue
        self._store_bytes = store_bytes
        self._gpu = gpu or NvidiaSmi()
        self._host = host or HostProbe()
        self._samples: deque[Sample] = deque(maxlen=max(2, int(history_s / interval_s) + 1))
        self._gpu_info: GpuInfo | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def cpu_count(self) -> int:
        return self._host.cpu_count

    @property
    def memory_total_bytes(self) -> int:
        return self._host.memory_total_bytes

    @property
    def gpu(self) -> tuple[GpuInfo | None, str | None]:
        with self._lock:
            info = self._gpu_info
        return info, (None if info is not None and self._gpu.reason is None else self._gpu.reason)

    def start(self) -> None:
        with self._lock:
            if self._thread is not None:
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="bia-telemetry", daemon=True)
            self._thread.start()

    def close(self) -> None:
        with self._lock:
            thread, self._thread = self._thread, None
        if thread is not None:
            self._stop.set()
            thread.join(timeout=NVIDIA_SMI_TIMEOUT_S + 1)

    def sample_now(self) -> Sample:
        """Take one sample and append it to the history."""
        cpu, memory, disk_read, disk_write, net_recv = self._host.sample()
        gpu = self._gpu.sample()
        try:
            queue = self._queue()
            running, queued = queue.running, queue.queued
        except Exception:
            logger.debug("queue status unavailable", exc_info=True)
            running = queued = 0
        try:
            store = int(self._store_bytes())
        except Exception:
            logger.debug("store size unavailable", exc_info=True)
            store = 0
        sample = Sample(
            t=datetime.now(UTC),
            cpu_percent=cpu,
            memory_used_bytes=memory,
            disk_read_bps=disk_read,
            disk_write_bps=disk_write,
            net_recv_bps=net_recv,
            gpu_percent=None if gpu is None else gpu.percent,
            gpu_memory_used_bytes=None if gpu is None else gpu.memory_used_bytes,
            queue_running=running,
            queue_queued=queued,
            store_bytes=store,
        )
        with self._lock:
            if gpu is not None:
                self._gpu_info = gpu.info
            self._samples.append(sample)
        return sample

    def series(self, window_s: int) -> TelemetrySeries:
        """Samples of the newest ``window_s`` seconds, oldest first."""
        with self._lock:
            samples = list(self._samples)
        if samples:
            newest = samples[-1].t.timestamp()
            samples = [s for s in samples if newest - s.t.timestamp() <= window_s]
        return TelemetrySeries(
            t=[s.t for s in samples],
            cpu_percent=[_round(s.cpu_percent) for s in samples],
            memory_used_bytes=[s.memory_used_bytes for s in samples],
            disk_read_bps=[_round(s.disk_read_bps) for s in samples],
            disk_write_bps=[_round(s.disk_write_bps) for s in samples],
            net_recv_bps=[_round(s.net_recv_bps) for s in samples],
            gpu_percent=[_round(s.gpu_percent) for s in samples],
            gpu_memory_used_bytes=[s.gpu_memory_used_bytes for s in samples],
            queue_running=[s.queue_running for s in samples],
            queue_queued=[s.queue_queued for s in samples],
            store_bytes=[s.store_bytes for s in samples],
        )

    def _loop(self) -> None:
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.sample_now()
            except Exception:
                logger.exception("telemetry sample failed")
            self._stop.wait(max(0.1, self.interval_s - (time.monotonic() - started)))


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)

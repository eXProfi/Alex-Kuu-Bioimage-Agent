"""Cold end-to-end smoke of the product MCP surface through the real MCP SDK client.

Runs the J1 chain the way an agent host would, from a cold connection:
initialize and tools/list (sizes and budgets), overview, inspect_image,
segment, job wait loop, measurements, the overlay, manifest and CSV resources,
a child run (``parent_run`` with a changed ``diameter_px``) compared to its
parent with ``compare_runs``, then the failure boundaries (invalid argument, forbidden remote host, path
escape) and a second job that is cancelled. The batch steps (task_0007) page ``find_images`` over the data
root (limit 1) and, online, over the IDR project ``idr-project:801`` (limit 2) by following the server's
cursors to the end (pages disjoint, union = ``total``), send an issued cursor with another query and a forged
one (``CURSOR_EXPIRED``), run ``segment_batch`` over the image plus one missing file (one run and one
structured error, item pages by cursor), resume it with the same idempotency key (only the failed item runs
again), and cancel a second batch at the next item boundary. With ``--experiment ID`` (task_0014) it also
calls ``experiment_stats`` for both test families (``bia.stats/1``, within the result budget) and reads a
per-well CSV and a PNG figure through the ``files.uri`` resources. Every JSON-RPC exchange is
measured on the client side with the same compact serializer the server uses
for its traffic log. The transcript (sizes, latencies, summaries and every
check) is written as JSON; the exit code is 0 only when every check passed.

``--offline`` needs no network: before the session it writes the synthetic F2
demo image with the product's ``bia demo-data --json`` command (by default the
``--stdio-cmd`` with its ``mcp`` subcommand replaced, so it runs with the same
image, mounts and environment as the server), checks through ``find_images``
that the server sees that image, and segments it with the ``baseline`` engine
unless ``--engine`` says otherwise (``cellpose``, or ``bioimageio``, whose run
manifest must then carry the pinned model identity and a passed self-test).

Examples::

    python scripts/mcp_smoke.py --stdio-cmd "bia mcp --transport stdio"
    python scripts/mcp_smoke.py --url http://127.0.0.1:8765/mcp   # token from --token or BIA_TOKEN
    python scripts/mcp_smoke.py --offline --stdio-cmd "bia mcp --transport stdio" --out smoke.json
    python scripts/mcp_smoke.py --offline --engine cellpose \
        --stdio-cmd "docker run -i --rm -v bia-runs:/runs -v bia-data:/data bioimage-agent:cpu mcp --transport stdio"
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import sys
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import anyio
import httpx2
import mcp_types as types
from mcp import Client
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.message import SessionMessage

from bioimage_agent import __version__
from bioimage_agent.mcp_server.wire import (
    COMPARE_BUDGET,
    INITIALIZE_BUDGET,
    OVERLAY_PNG_BUDGET,
    OVERVIEW_BUDGET,
    RESULT_BUDGET,
    TOOLS_LIST_BUDGET,
    size,
)

SCHEMA: Final = "bia.mcp_smoke/1"
CLIENT_NAME: Final = "bia-mcp-smoke"
EXPECTED_TOOLS: Final = (
    "overview",
    "find_images",
    "inspect_image",
    "segment",
    "job",
    "measurements",
    "segment_batch",
    "compare_runs",
    "experiment_stats",
    "models",
)
TEST_FAMILIES: Final = ("kruskal_dunn", "welch_games_howell")
BATCH_TERMINAL: Final = frozenset({"succeeded", "partial", "failed", "cancelled"})
MISSING_IMAGE: Final = "file:smoke-missing/absent.ome.tif"
# A well-formed cursor the server never issued for the query it is sent with ({"o":1,"q":"0000000000000000"}).
# Server-issued cursors are paged too; this one covers a data root with a single image (no cursor issued).
STALE_CURSOR: Final = "eyJvIjoxLCJxIjoiMDAwMDAwMDAwMDAwMDAwMCJ9"
CHILD_DIAMETER_PX: Final = 25.0
TERMINAL_STATES: Final = frozenset({"succeeded", "failed", "cancelled"})
JOB_WAIT_S: Final = 30.0
PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
NUCLEAR_STAIN: Final = re.compile(r"dapi|hoechst|dna|nuc", re.IGNORECASE)
FORBIDDEN_REMOTE: Final = "zarr:https://example.com/x.zarr"
FORBIDDEN_PATH: Final = "file:../../outside.tif"
ONLINE_REF: Final = "idr:6001240"
IDR_PAGING_QUERY: Final = "idr-project:801"  # idr0062 experiment A: 5 datasets
MAX_PAGES: Final = 100
DEMO_DATA_ARGS: Final = ("demo-data", "--json")
DEMO_DATA_TIMEOUT_S: Final = 300.0
OUTPUT_TAIL: Final = 2000
ONLINE_OUT: Final = Path("docs/evidence/mcp_smoke_task_0002.json")
OFFLINE_OUT: Final = Path("docs/evidence/mcp_smoke_offline.json")


# --------------------------------------------------------------------------- client-side measurement


@dataclass
class Exchange:
    """One JSON-RPC request and its answer, measured as compact UTF-8 JSON."""

    method: str
    target: str | None
    request_bytes: int
    response_bytes: int = 0
    latency_ms: float = 0.0
    ok: bool = False
    error_code: str | None = None


def _message_size(message: types.JSONRPCMessage) -> int:
    return size(message.model_dump(mode="json", by_alias=True, exclude_none=True))


def _tool_error_code(result: dict[str, Any]) -> str | None:
    content = result.get("content") or []
    if content and isinstance(content[0], dict) and isinstance(content[0].get("text"), str):
        try:
            payload = json.loads(content[0]["text"])
        except ValueError:
            return "UNPARSEABLE"
        if isinstance(payload, dict) and isinstance(payload.get("code"), str):
            return payload["code"]
    return "UNKNOWN"


class Tap:
    """Pairs outgoing requests with their answers by id."""

    def __init__(self) -> None:
        self.exchanges: list[Exchange] = []
        self._pending: dict[types.RequestId, tuple[Exchange, float]] = {}

    def outbound(self, item: SessionMessage) -> None:
        message = item.message
        if not isinstance(message, types.JSONRPCRequest):
            return
        params = message.params or {}
        target = params.get("name") if message.method == "tools/call" else params.get("uri")
        exchange = Exchange(message.method, target if isinstance(target, str) else None, _message_size(message))
        self._pending[message.id] = (exchange, time.perf_counter())

    def inbound(self, item: SessionMessage | Exception) -> None:
        if isinstance(item, Exception):
            return
        message = item.message
        if not isinstance(message, types.JSONRPCResponse | types.JSONRPCError) or message.id is None:
            return
        pending = self._pending.pop(message.id, None)
        if pending is None:
            return
        exchange, started = pending
        exchange.latency_ms = round((time.perf_counter() - started) * 1000, 2)
        exchange.response_bytes = _message_size(message)
        if isinstance(message, types.JSONRPCError):
            data = message.error.data
            exchange.error_code = (
                data["code"]
                if isinstance(data, dict) and isinstance(data.get("code"), str)
                else str(message.error.code)
            )
        elif message.result.get("isError") is True:
            exchange.error_code = _tool_error_code(message.result)
        else:
            exchange.ok = True
        self.exchanges.append(exchange)


class _TapRead:
    def __init__(self, inner: Any, tap: Tap) -> None:
        self._inner = inner
        self._tap = tap

    async def receive(self) -> SessionMessage | Exception:
        item = await self._inner.receive()
        self._tap.inbound(item)
        return item  # type: ignore[no-any-return]

    def __aiter__(self) -> _TapRead:
        return self

    async def __anext__(self) -> SessionMessage | Exception:
        item = await self._inner.__anext__()
        self._tap.inbound(item)
        return item  # type: ignore[no-any-return]

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def __aenter__(self) -> _TapRead:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    def __getattr__(self, name: str) -> Any:  # e.g. ``last_context`` of context-aware streams
        return getattr(self._inner, name)


class _TapWrite:
    def __init__(self, inner: Any, tap: Tap) -> None:
        self._inner = inner
        self._tap = tap

    async def send(self, item: SessionMessage, /) -> None:
        self._tap.outbound(item)
        await self._inner.send(item)

    async def aclose(self) -> None:
        await self._inner.aclose()

    async def __aenter__(self) -> _TapWrite:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()


def _command(text: str) -> list[str]:
    if os.name != "nt":
        return shlex.split(text)
    tokens = shlex.split(text, posix=False)
    return [t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'" else t for t in tokens]


@asynccontextmanager
async def open_transport(args: argparse.Namespace, tap: Tap) -> AsyncIterator[tuple[_TapRead, _TapWrite]]:
    async with AsyncExitStack() as stack:
        if args.stdio_cmd:
            argv = _command(args.stdio_cmd)
            params = StdioServerParameters(command=argv[0], args=argv[1:], env=dict(os.environ), cwd=os.getcwd())
            read, write = await stack.enter_async_context(stdio_client(params))
        else:
            headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
            http = await stack.enter_async_context(
                httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30.0, read=120.0), trust_env=False)
            )
            read, write = await stack.enter_async_context(streamable_http_client(args.url, http_client=http))
        yield _TapRead(read, tap), _TapWrite(write, tap)


# --------------------------------------------------------------------------- transcript


@dataclass
class Check:
    name: str
    passed: bool
    detail: Any = None


@dataclass
class Step:
    name: str
    budget_bytes: int | None
    checks: list[Check] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)
    exchanges: list[Exchange] = field(default_factory=list)
    duration_ms: float = 0.0

    def check(self, name: str, passed: bool, detail: Any = None) -> bool:
        self.checks.append(Check(name, bool(passed), detail))
        return bool(passed)

    @property
    def passed(self) -> bool:
        return bool(self.checks) and all(c.passed for c in self.checks)

    def as_dict(self) -> dict[str, Any]:
        return {
            "step": self.name,
            "passed": self.passed,
            "budget_bytes": self.budget_bytes,
            "duration_ms": self.duration_ms,
            "exchanges": [asdict(e) for e in self.exchanges],
            "summary": self.summary,
            "checks": [asdict(c) for c in self.checks],
        }


class StepAborted(Exception):
    """A step cannot continue; its reason is already recorded as a failed check."""


def _describe(exc: BaseException) -> str:
    """The leaf cause of ``exc``: transports report failures wrapped in task-group exception groups."""
    while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
        exc = exc.exceptions[0]
    return f"{type(exc).__name__}: {exc}"


class Smoke:
    def __init__(self, tap: Tap) -> None:
        self.tap = tap
        self.steps: list[Step] = []

    @asynccontextmanager
    async def step(self, name: str, budget: int | None = RESULT_BUDGET) -> AsyncIterator[Step]:
        step = Step(name, budget)
        mark = len(self.tap.exchanges)
        started = time.perf_counter()
        try:
            yield step
        except StepAborted:
            pass
        except Exception as exc:
            step.check("completed without exception", False, _describe(exc))
        finally:
            step.duration_ms = round((time.perf_counter() - started) * 1000, 2)
            step.exchanges = self.tap.exchanges[mark:]
            if budget is not None:
                for exchange in step.exchanges:
                    label = exchange.method + (f" {exchange.target}" if exchange.target else "")
                    step.check(
                        f"{label} response <= {budget} B", exchange.response_bytes <= budget, exchange.response_bytes
                    )
            if not step.checks:
                step.check("ran", False, "no check was reached")
            self.steps.append(step)

    def failed(self, name: str, detail: str) -> None:
        """Record a step that could not run, or a failure outside any step."""
        step = Step(name, None)
        step.check("ran", False, detail)
        self.steps.append(step)


def _payload(step: Step, result: types.CallToolResult) -> dict[str, Any]:
    blocks = [b for b in result.content if isinstance(b, types.TextContent)]
    if not step.check("JSON text content", bool(blocks), [b.type for b in result.content]):
        raise StepAborted
    try:
        data = json.loads(blocks[0].text)
    except ValueError as exc:
        step.check("text is JSON", False, str(exc))
        raise StepAborted from exc
    if not step.check("JSON object", isinstance(data, dict), type(data).__name__):
        raise StepAborted
    return data  # type: ignore[no-any-return]


def _expect_success(step: Step, result: types.CallToolResult) -> dict[str, Any]:
    data = _payload(step, result)
    if not step.check("is_error false", result.is_error is not True, data if result.is_error else None):
        raise StepAborted
    return data


def _expect_error(step: Step, result: types.CallToolResult, code: str, field_name: str | None = None) -> None:
    data = _payload(step, result)
    step.check("is_error true", result.is_error is True)
    step.check(f"code {code}", data.get("code") == code, data.get("code"))
    step.check("message and recovery present", bool(data.get("message")) and bool(data.get("recovery")))
    if field_name is not None:
        step.check(f"field {field_name}", data.get("field") == field_name, data.get("field"))
    step.summary["error"] = data


def _single[T](step: Step, contents: Sequence[object], kind: type[T]) -> T:
    """The only resource contents item, which must be of ``kind``."""
    found = contents[0] if len(contents) == 1 else None
    if not isinstance(found, kind):
        step.check(f"one {kind.__name__}", False, [type(c).__name__ for c in contents])
        raise StepAborted
    return found


def _choose_channel(args: argparse.Namespace, channels: list[dict[str, Any]]) -> tuple[int, str]:
    if args.channel is not None:
        return args.channel, "--channel"
    for channel in channels:
        name = str(channel.get("name", ""))
        if NUCLEAR_STAIN.search(name):
            return int(channel["index"]), f"nuclear stain by name ({name})"
    return 0, "first channel (no channel name looks like a nuclear stain)"


async def _wait(client: Client, step: Step, job_id: str, deadline: float) -> dict[str, Any]:
    """Repeat ``job action=wait`` until a terminal state or the transcript deadline."""
    polls = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            step.check("finished before --timeout", False, f"{polls} wait calls")
            raise StepAborted
        timeout_s = round(min(JOB_WAIT_S, max(1.0, remaining)), 1)
        job = _expect_success(
            step, await client.call_tool("job", {"job_id": job_id, "action": "wait", "timeout_s": timeout_s})
        )
        polls += 1
        step.summary["wait_calls"] = polls
        if job.get("state") in TERMINAL_STATES:
            return job


def _artifact_digest(contents: types.BlobResourceContents, data: bytes) -> str:
    """SHA-256 of the stored artifact: the server names it when it had to reduce the PNG for MCP."""
    original = (contents.meta or {}).get("bia/artifact_sha256")
    return original if isinstance(original, str) else hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- the transcript


def derive_demo_data_cmd(stdio_cmd: str) -> list[str] | None:
    """``stdio_cmd`` with its ``mcp`` subcommand and options replaced by ``demo-data --json``.

    ``bia mcp --transport stdio`` becomes ``bia demo-data --json``; a ``docker run``
    prefix keeps its mounts and environment, so the demo image lands in the data
    root the server reads. ``None`` when the command has no ``mcp`` token.
    """
    argv = _command(stdio_cmd)
    positions = [i for i, token in enumerate(argv) if token == "mcp"]
    return [*argv[: positions[-1]], *DEMO_DATA_ARGS] if positions else None


def _executable(argv: list[str]) -> list[str]:
    """``argv`` with its program resolved on PATH (and a relative path made absolute), as the stdio client does."""
    found = shutil.which(argv[0])
    return [os.path.abspath(found) if found else argv[0], *argv[1:]]


def _tail(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")[-OUTPUT_TAIL:]


async def _ensure_demo_data(args: argparse.Namespace, smoke: Smoke, deadline: float) -> bool:
    """Write the F2 demo image through the product CLI and take its reference as ``args.ref``."""
    async with smoke.step("demo_data", None) as step:
        argv: list[str] = args.demo_data_argv
        step.summary["command"] = argv
        remaining = max(1.0, min(DEMO_DATA_TIMEOUT_S, deadline - time.monotonic()))
        with anyio.fail_after(remaining):
            # stdin is closed at once: a `docker run -i` prefix must not wait for input.
            done = await anyio.run_process(_executable(argv), input=b"", check=False)
        step.summary["exit_code"] = done.returncode
        if not step.check("exit code 0", done.returncode == 0, _tail(done.stderr) or None):
            raise StepAborted
        try:
            refs = json.loads(done.stdout)
        except ValueError as exc:
            step.check("stdout is JSON", False, f"{exc}: {_tail(done.stdout)}")
            raise StepAborted from exc
        step.summary["refs"] = refs
        if not step.check(
            "a list of local image references",
            isinstance(refs, list) and bool(refs) and all(isinstance(r, str) and r.startswith("file:") for r in refs),
            refs,
        ):
            raise StepAborted
        args.ref = refs[0]
        return True
    return False


async def run(args: argparse.Namespace) -> dict[str, Any]:
    tap = Tap()
    smoke = Smoke(tap)
    started_at = datetime.now(UTC)
    server: dict[str, Any] = {}
    client = Client(
        open_transport(args, tap),
        mode="legacy",
        cache=None,
        client_info=types.Implementation(name=CLIENT_NAME, version=__version__),
    )
    try:
        async with AsyncExitStack() as stack:
            await _transcript(args, smoke, client, stack, server, time.monotonic() + args.timeout)
    except Exception as exc:
        smoke.failed("session", _describe(exc))
    return _report(args, smoke, started_at, server)


async def _transcript(
    args: argparse.Namespace,
    smoke: Smoke,
    client: Client,
    stack: AsyncExitStack,
    server: dict[str, Any],
    deadline: float,
) -> None:
    state: dict[str, Any] = {}

    if args.offline and not await _ensure_demo_data(args, smoke, deadline):
        smoke.failed("session", "the demo image could not be written; nothing else can run")
        return

    async with smoke.step("initialize", INITIALIZE_BUDGET) as step:
        await stack.enter_async_context(client)
        info = client.server_info
        instructions = client.instructions or ""
        server.update(
            name=info.name if info else None,
            title=info.title if info else None,
            version=info.version if info else None,
            protocol_version=client.protocol_version,
            instructions_bytes=len(instructions.encode()),
        )
        step.summary = dict(server)
        step.check("server name bioimage-agent", server["name"] == "bioimage-agent", server["name"])
        step.check("instructions name overview", "overview" in instructions, instructions)
        step.check("tools capability", client.server_capabilities.tools is not None)
        step.check("resources capability", client.server_capabilities.resources is not None)
        state["connected"] = True
    if not state.get("connected"):
        smoke.failed("session", "initialize failed; nothing else can run")
        return

    async with smoke.step("tools_list", TOOLS_LIST_BUDGET) as step:
        listed = await client.list_tools()
        names = [tool.name for tool in listed.tools]
        step.summary = {"tools": names}
        step.check("exactly the ten product tools", sorted(names) == sorted(EXPECTED_TOOLS), names)
        step.check("object input schemas", all(tool.input_schema.get("type") == "object" for tool in listed.tools))

    if args.experiment:
        await _experiment_steps(client, smoke, args.experiment)

    async with smoke.step("overview", OVERVIEW_BUDGET) as step:
        data = _expect_success(step, await client.call_tool("overview", {}))
        engines = {e.get("name"): e for e in data.get("engines", []) if isinstance(e, dict)}
        step.summary = {
            "version": data.get("version"),
            "engines": {name: e.get("available") for name, e in engines.items()},
            "recent_runs": len(data.get("recent_runs", [])),
            "queue": data.get("queue"),
            "next": data.get("next"),
        }
        step.check("next call suggested", bool(data.get("next")))
        engine = engines.get(args.engine, {})
        step.check(f"engine {args.engine} available", engine.get("available") is True, engine.get("reason"))

    if args.offline:
        async with smoke.step("find_demo_image") as step:
            name = args.ref.rsplit("/", 1)[-1]
            page = _expect_success(step, await client.call_tool("find_images", {"query": name}))
            refs = [item.get("ref") for item in page.get("items", []) if isinstance(item, dict)]
            step.summary = {"query": name, "refs": refs, "total": page.get("total")}
            step.check("server lists the demo image", args.ref in refs, refs)

    async with smoke.step("inspect_image") as step:
        image = _expect_success(step, await client.call_tool("inspect_image", {"ref": args.ref}))
        channels = [c for c in image.get("channels", []) if isinstance(c, dict)]
        channel, reason = _choose_channel(args, channels)
        state["channel"] = channel
        step.summary = {
            "ref": image.get("ref"),
            "name": image.get("name"),
            "format": image.get("format"),
            "shape_tczyx": [image.get(f"size_{axis}") for axis in "tczyx"],
            "dtype": image.get("dtype"),
            "levels": len(image.get("levels", [])),
            "channels": [c.get("name") for c in channels],
            "pixel_size": image.get("pixel_size"),
            "channel_choice": {"index": channel, "reason": reason},
        }
        step.check("channel in range", 0 <= channel < int(image.get("size_c") or 0), channel)

    segment_args: dict[str, Any] = {
        "ref": args.ref,
        "channel": state.get("channel", args.channel or 0),
        "engine": args.engine,
        "idempotency_key": f"smoke-{uuid.uuid4().hex}",
    }
    if args.level is not None:
        segment_args["level"] = args.level

    async with smoke.step("segment") as step:
        started = _expect_success(step, await client.call_tool("segment", segment_args))
        step.summary = {"arguments": segment_args, "result": started}
        step.check(
            "result is {job_id,run_id,state,queue_position}",
            {"job_id", "run_id", "state"} <= set(started) <= {"job_id", "run_id", "state", "queue_position"},
            sorted(started),
        )
        state["job_id"], state["run_id"] = started.get("job_id"), started.get("run_id")

    if state.get("job_id"):
        async with smoke.step("job_wait") as step:
            wait_started = time.perf_counter()
            job = await _wait(client, step, str(state["job_id"]), deadline)
            step.summary.update(
                state=job.get("state"),
                object_count=job.get("object_count"),
                error=job.get("error"),
                seconds=round(time.perf_counter() - wait_started, 2),
            )
            state["succeeded"] = step.check("state succeeded", job.get("state") == "succeeded", job.get("state"))
            if state["succeeded"]:
                step.check("objects found", int(job.get("object_count") or 0) > 0, job.get("object_count"))
    else:
        smoke.failed("job_wait", "skipped: segment returned no job_id")

    if state.get("succeeded"):
        await _run_outputs(client, smoke, args, str(state["run_id"]))
        await _compare_child(client, smoke, segment_args, str(state["run_id"]), deadline)
    else:
        for name in ("measurements", "manifest_resource", "overlay_resource", "measurements_csv", "compare_runs"):
            smoke.failed(name, "skipped: no succeeded run")

    async with smoke.step("invalid_argument") as step:
        arguments = {"ref": args.ref, "z": -1}
        step.summary["arguments"] = arguments
        _expect_error(step, await client.call_tool("segment", arguments), "INVALID_ARGUMENT", "z")

    async with smoke.step("forbidden_remote_host") as step:
        step.summary["ref"] = FORBIDDEN_REMOTE
        _expect_error(step, await client.call_tool("inspect_image", {"ref": FORBIDDEN_REMOTE}), "SOURCE_FORBIDDEN")

    async with smoke.step("forbidden_path_escape") as step:
        step.summary["ref"] = FORBIDDEN_PATH
        _expect_error(step, await client.call_tool("inspect_image", {"ref": FORBIDDEN_PATH}), "SOURCE_FORBIDDEN")

    async with smoke.step("cancel_second_job") as step:
        second_args = {**segment_args, "idempotency_key": f"smoke-{uuid.uuid4().hex}"}
        second = _expect_success(step, await client.call_tool("segment", second_args))
        job_id = str(second.get("job_id"))
        cancelled = _expect_success(step, await client.call_tool("job", {"job_id": job_id, "action": "cancel"}))
        step.summary.update(job_id=job_id, state_after_cancel=cancelled.get("state"))
        final = cancelled if cancelled.get("state") in TERMINAL_STATES else await _wait(client, step, job_id, deadline)
        step.summary["final_state"] = final.get("state")
        step.check("state cancelled", final.get("state") == "cancelled", final.get("state"))

    await _batch_steps(client, smoke, segment_args, deadline, online=not args.offline)


async def _batch_wait(client: Client, step: Step, batch_id: str, deadline: float) -> dict[str, Any]:
    """Repeat ``segment_batch action=wait`` until the batch stops or the transcript deadline."""
    polls = 0
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            step.check("batch stopped before --timeout", False, f"{polls} wait calls")
            raise StepAborted
        timeout_s = round(min(JOB_WAIT_S, max(1.0, remaining)), 1)
        arguments = {"batch_id": batch_id, "action": "wait", "timeout_s": timeout_s}
        batch = _expect_success(step, await client.call_tool("segment_batch", arguments))
        polls += 1
        step.summary["wait_calls"] = polls
        if batch.get("state") in BATCH_TERMINAL:
            return batch


def _items(data: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in data.get("items", []) if isinstance(item, dict)]


async def _page_all(client: Client, step: Step, arguments: dict[str, Any], label: str) -> str | None:
    """Follow ``find_images`` cursors to the end; check pages are disjoint and complete; return the first cursor."""
    refs: list[str] = []
    cursors: list[str] = []
    total: Any = None
    cursor: str | None = None
    for _ in range(MAX_PAGES):
        call = {**arguments, "cursor": cursor} if cursor else arguments
        page = _expect_success(step, await client.call_tool("find_images", call))
        total = page.get("total")
        items = _items(page)
        refs.extend(str(item.get("ref")) for item in items)
        full = len(items) == arguments["limit"] or not page.get("next_cursor")  # only the last page may be short
        step.check(f"{label}: page size", full and len(items) <= arguments["limit"], len(items))
        cursor = page.get("next_cursor")
        if not cursor:
            break
        cursors.append(str(cursor))
    step.summary[label] = {"arguments": arguments, "total": total, "pages": len(cursors) + 1, "refs": refs}
    step.check(f"{label}: pages disjoint", len(set(refs)) == len(refs), refs)
    step.check(f"{label}: pages complete", len(refs) == total, {"seen": len(refs), "total": total})
    return cursors[0] if cursors else None


async def _batch_steps(
    client: Client, smoke: Smoke, segment_args: dict[str, Any], deadline: float, *, online: bool
) -> None:
    """task_0007: paging with cursors, a batch with one broken item, resume by key, cancel at an item boundary."""
    ref = str(segment_args["ref"])
    options = {key: segment_args[key] for key in ("channel", "engine", "level") if key in segment_args}
    state: dict[str, Any] = {}

    async with smoke.step("find_images_paging") as step:
        step.summary = {}
        issued = await _page_all(client, step, {"limit": 1}, "data_root")
        if online:
            idr = await _page_all(client, step, {"query": IDR_PAGING_QUERY, "limit": 2}, "idr_project")
            step.check("idr project pages with a cursor", idr is not None)
            issued = issued or idr
        step.summary["issued_cursor_checked"] = issued is not None
        if issued is not None:  # a real cursor sent with other query arguments
            other = {"query": "smoke-other-query", "limit": 1, "cursor": issued}
            _expect_error(step, await client.call_tool("find_images", other), "CURSOR_EXPIRED", "cursor")
        stale = await client.call_tool("find_images", {"limit": 1, "cursor": STALE_CURSOR})
        _expect_error(step, stale, "CURSOR_EXPIRED", "cursor")

    async with smoke.step("segment_batch_partial") as step:
        key = f"smoke-batch-{uuid.uuid4().hex}"
        start = {"refs": [ref, MISSING_IMAGE], **options, "idempotency_key": key, "limit": 1}
        started = _expect_success(step, await client.call_tool("segment_batch", start))
        batch_id = str(started.get("batch_id"))
        step.summary = {"arguments": start, "started": started}
        step.check("idempotency key echoed", started.get("idempotency_key") == key, started.get("idempotency_key"))
        step.check("two items", (started.get("counts") or {}).get("total") == 2, started.get("counts"))
        step.check(
            "first page holds one item and a cursor", len(_items(started)) == 1 and bool(started.get("next_cursor"))
        )
        final = await _batch_wait(client, step, batch_id, deadline)
        counts = final.get("counts") or {}
        step.summary["final"] = {"state": final.get("state"), "counts": counts}
        step.check("state partial", final.get("state") == "partial", final.get("state"))
        step.check("one run and one failed item", (counts.get("succeeded"), counts.get("failed")) == (1, 1), counts)
        arguments = {"batch_id": batch_id, "limit": 1, "cursor": started.get("next_cursor")}
        second = _expect_success(step, await client.call_tool("segment_batch", arguments))
        items = _items(second)
        error = items[0].get("error") if items else None
        step.summary["second_page"] = items
        step.check("page two is the broken item", bool(items) and items[0].get("ref") == MISSING_IMAGE, items)
        step.check(
            "structured item error",
            isinstance(error, dict) and error.get("code") in ("SOURCE_INVALID", "SOURCE_FORBIDDEN"),
            error,
        )
        first = _items(final)[0] if _items(final) else {}
        state.update(batch_id=batch_id, start=start, run_id=first.get("run_id"), cursor=started.get("next_cursor"))

    if state.get("batch_id"):
        async with smoke.step("segment_batch_resume") as step:
            start = {**state["start"], "limit": 2}
            resumed = _expect_success(step, await client.call_tool("segment_batch", start))
            step.check("same batch", resumed.get("batch_id") == state["batch_id"], resumed.get("batch_id"))
            step.check("resumes counted", resumed.get("resumes") == 1, resumed.get("resumes"))
            final = await _batch_wait(client, step, state["batch_id"], deadline)
            items = _items(
                _expect_success(step, await client.call_tool("segment_batch", {"batch_id": state["batch_id"]}))
            )
            step.summary = {"state": final.get("state"), "items": items}
            done = [item for item in items if item.get("state") == "succeeded"]
            step.check("succeeded item kept its run", bool(done) and done[0].get("run_id") == state["run_id"], done)
            step.check(
                "still one structured error", (final.get("counts") or {}).get("failed") == 1, final.get("counts")
            )

        async with smoke.step("segment_batch_cursor_expired") as step:
            arguments = {"query": "x", "cursor": state["cursor"]}
            _expect_error(step, await client.call_tool("find_images", arguments), "CURSOR_EXPIRED", "cursor")
    else:
        for name in ("segment_batch_resume", "segment_batch_cursor_expired"):
            smoke.failed(name, "skipped: segment_batch did not start")

    async with smoke.step("segment_batch_cancel") as step:
        refs = [ref, "file:smoke-missing/a.ome.tif", "file:smoke-missing/b.ome.tif"]
        start = {"refs": refs, **options, "idempotency_key": f"smoke-cancel-{uuid.uuid4().hex}"}
        started = _expect_success(step, await client.call_tool("segment_batch", start))
        batch_id = str(started.get("batch_id"))
        cancel = {"batch_id": batch_id, "action": "cancel"}
        requested = _expect_success(step, await client.call_tool("segment_batch", cancel))
        final = (
            requested
            if requested.get("state") in BATCH_TERMINAL
            else await _batch_wait(client, step, batch_id, deadline)
        )
        counts = final.get("counts") or {}
        step.summary = {"after_cancel": requested.get("state"), "final": final.get("state"), "counts": counts}
        step.check("cancel requested", requested.get("cancel_requested") is True)
        step.check("state cancelled", final.get("state") == "cancelled", final.get("state"))
        step.check("items not started are cancelled", int(counts.get("cancelled") or 0) >= 1, counts)
        step.check("no item left queued or running", not counts.get("queued") and not counts.get("running"), counts)


async def _compare_child(
    client: Client, smoke: Smoke, segment_args: dict[str, Any], parent: str, deadline: float
) -> None:
    """Revise the parent run with a different diameter, then compare parent and child read-only."""
    child: str | None = None
    async with smoke.step("child_segment") as step:
        child_args = {
            **segment_args,
            "diameter_px": CHILD_DIAMETER_PX,
            "parent_run": parent,
            "idempotency_key": f"smoke-{uuid.uuid4().hex}",
        }
        started = _expect_success(step, await client.call_tool("segment", child_args))
        job = await _wait(client, step, str(started.get("job_id")), deadline)
        step.summary.update(arguments=child_args, run_id=started.get("run_id"), state=job.get("state"))
        if step.check("state succeeded", job.get("state") == "succeeded", job.get("state")):
            child = str(started.get("run_id"))
    if child is None:
        smoke.failed("compare_runs", "skipped: the child run did not succeed")
        return

    async with smoke.step("compare_runs", COMPARE_BUDGET) as step:
        report = _expect_success(step, await client.call_tool("compare_runs", {"run_a": parent, "run_b": child}))
        area = report.get("area") or {}
        matching = report.get("matching") or {}
        diff_keys = [c.get("key") for c in report.get("manifest_diff", []) if isinstance(c, dict)]
        step.summary = {
            "run_a": parent,
            "run_b": child,
            "relation": report.get("relation"),
            "object_counts": [report.get("object_count_a"), report.get("object_count_b")],
            "object_count_delta": report.get("object_count_delta"),
            "area_unit": area.get("unit"),
            "wasserstein": area.get("wasserstein"),
            "matching": matching,
            "manifest_diff_keys": diff_keys,
            "unchanged_keys": report.get("unchanged_keys"),
        }
        step.check("bia.compare/1", report.get("schema") == "bia.compare/1", report.get("schema"))
        step.check("relation a-parent-of-b", report.get("relation") == "a-parent-of-b", report.get("relation"))
        step.check("same input plane", report.get("same_input") is True)
        counts = (report.get("object_count_a"), report.get("object_count_b"), report.get("object_count_delta"))
        step.check(
            "delta == count_b - count_a",
            None not in counts and counts[2] == counts[1] - counts[0],  # type: ignore[operator]
            counts,
        )
        step.check("Wasserstein distance present", isinstance(area.get("wasserstein"), int | float), area)
        step.check("objects matched", int(matching.get("matched") or 0) > 0, matching)
        step.check("diameter change in diff", "params.diameter_px" in diff_keys, diff_keys)
        step.check("parent_run in diff", "parent_run" in diff_keys, diff_keys)


async def _experiment_steps(client: Client, smoke: Smoke, experiment_id: str) -> None:
    """task_0014: ``experiment_stats`` for both test families, then a CSV and a PNG figure as resources."""
    results: dict[str, dict[str, Any]] = {}
    for family in TEST_FAMILIES:
        async with smoke.step(f"experiment_stats_{family}") as step:
            arguments = {"experiment_id": experiment_id, "test_family": family}
            data = _expect_success(step, await client.call_tool("experiment_stats", arguments))
            results[family] = data
            files = data.get("files") or {}
            step.summary = {
                "result": data,
                "result_bytes": size(data),
            }
            step.check("schema bia.stats/1", data.get("schema") == "bia.stats/1", data.get("schema"))
            step.check("same experiment", data.get("experiment_id") == experiment_id, data.get("experiment_id"))
            step.check(f"test_family {family}", data.get("test_family") == family, data.get("test_family"))
            unit = data.get("unit_of_analysis")
            step.check("unit of analysis is the well", unit == "well", unit)
            step.check(
                "files.uri names the experiment",
                str(files.get("uri", "")).startswith(f"bia://experiments/{experiment_id}/files/"),
                files.get("uri"),
            )
            step.check("comparisons present", bool(data.get("comparisons")), len(data.get("comparisons") or []))
    data = results.get("kruskal_dunn")
    if not data:
        return
    files = data.get("files") or {}
    async with smoke.step("experiment_resources", None) as step:  # files, not tool results: no JSON budget
        read = await client.read_resource(f"{files['uri']}per_well.csv")
        text = _single(step, read.contents, types.TextResourceContents)
        header = text.text.splitlines()[0] if text.text else ""
        tested = [g for g in data.get("groups", []) if g.get("n_wells")]
        rows = len(text.text.splitlines()) - 1
        step.summary = {"per_well_header": header, "per_well_rows": rows}
        step.check("per_well.csv starts with the well column", header.startswith("well,"), header)
        step.check("one row per assigned well", rows >= sum(int(g["n_wells"]) for g in tested), rows)
        figure = next((name for name in files.get("figures", []) if name.endswith(".png")), None)
        if not step.check("a PNG figure is listed", figure is not None, files.get("figures")):
            raise StepAborted
        read = await client.read_resource(f"{files['uri']}{figure}")
        blob = _single(step, read.contents, types.BlobResourceContents)
        png = base64.b64decode(blob.blob)
        step.summary.update(figure=figure, png_bytes=len(png), mime=blob.mime_type)
        step.check("PNG signature", png.startswith(PNG_SIGNATURE), png[:8].hex())
        step.check(f"PNG <= {OVERLAY_PNG_BUDGET} B", len(png) <= OVERLAY_PNG_BUDGET, len(png))
        phys = png.find(b"pHYs")
        dpm = int.from_bytes(png[phys + 4 : phys + 8], "big") if phys > 0 else None
        step.check("PNG at 300 dpi (11811 px/m)", dpm == 11811, dpm)


async def _run_outputs(client: Client, smoke: Smoke, args: argparse.Namespace, run_id: str) -> None:
    """Measurements page, then the manifest, overlay and CSV resources of the succeeded run."""
    state: dict[str, Any] = {}

    async with smoke.step("measurements") as step:
        page = _expect_success(step, await client.call_tool("measurements", {"run_id": run_id, "filter": args.filter}))
        rows, columns = page.get("rows", []), page.get("columns", [])
        total, matched = int(page.get("total", -1)), int(page.get("matched", -1))
        state["total"] = total
        step.summary = {
            "total": total,
            "matched": matched,
            "rows": len(rows),
            "next_cursor": page.get("next_cursor") is not None,
            "units_available": page.get("units_available"),
            "filter": page.get("filter"),
            "summary": page.get("summary"),
        }
        step.check("0 <= matched <= total", 0 <= matched <= total, [matched, total])
        step.check("rows <= matched", len(rows) <= matched, len(rows))
        step.check("rows match columns", all(len(row) == len(columns) for row in rows), len(columns))
        step.check("next_cursor iff rows remain", (page.get("next_cursor") is not None) == (len(rows) < matched))

    async with smoke.step("manifest_resource") as step:
        read = await client.read_resource(f"bia://runs/{run_id}/manifest.json")
        text = _single(step, read.contents, types.TextResourceContents)
        manifest = json.loads(text.text)
        artifacts = {a["name"]: a for a in manifest.get("artifacts", [])}
        state["overlay"] = artifacts.get("overlay.png", {})
        engine = manifest.get("engine") or {}
        step.summary = {
            "schema": manifest.get("schema"),
            "status": manifest.get("status"),
            "object_count": manifest.get("object_count"),
            "artifacts": sorted(artifacts),
            "engine": {k: engine.get(k) for k in ("name", "version", "model_id", "model_sha256", "model", "device")},
        }
        step.check("application/json", text.mime_type == "application/json", text.mime_type)
        step.check("bia.run/1", manifest.get("schema") == "bia.run/1", manifest.get("schema"))
        step.check("run succeeded", manifest.get("status") == "succeeded", manifest.get("status"))
        step.check("engine as requested", engine.get("name") == args.engine, engine.get("name"))
        if args.engine == "bioimageio":
            model = engine.get("model") or {}
            step.check(
                "engine.model has rdf_id, version, weights_format and sha256",
                all(model.get(k) for k in ("rdf_id", "version", "weights_format", "sha256")),
                model,
            )
            self_test = (engine.get("effective_params") or {}).get("self_test") or {}
            step.check("model self-test passed", self_test.get("status") == "passed", self_test.get("status"))

    async with smoke.step("overlay_resource", None) as step:
        read = await client.read_resource(f"bia://runs/{run_id}/overlay.png")
        blob = _single(step, read.contents, types.BlobResourceContents)
        png = base64.b64decode(blob.blob)
        artifact = state.get("overlay", {})
        step.summary = {
            "mime_type": blob.mime_type,
            "bytes": len(png),
            "sha256": hashlib.sha256(png).hexdigest(),
            "reduced_for_mcp": "bia/artifact_sha256" in (blob.meta or {}),
            "manifest_bytes": artifact.get("bytes"),
            "manifest_sha256": artifact.get("sha256"),
        }
        step.check("image/png", blob.mime_type == "image/png", blob.mime_type)
        step.check("PNG signature", png.startswith(PNG_SIGNATURE))
        step.check(f"PNG <= {OVERLAY_PNG_BUDGET} B", len(png) <= OVERLAY_PNG_BUDGET, len(png))
        step.check(
            "SHA-256 matches the manifest artifact",
            _artifact_digest(blob, png) == artifact.get("sha256"),
            artifact.get("sha256"),
        )

    async with smoke.step("measurements_csv", None) as step:
        read = await client.read_resource(f"bia://runs/{run_id}/measurements.csv")
        text = _single(step, read.contents, types.TextResourceContents)
        table = list(csv.reader(io.StringIO(text.text)))
        step.summary = {
            "bytes": len(text.text.encode()),
            "rows": len(table) - 1,
            "columns": len(table[0]) if table else 0,
        }
        step.check("text/csv", text.mime_type == "text/csv", text.mime_type)
        step.check("CSV rows == measurements total", len(table) - 1 == state.get("total"), state.get("total"))


def _report(args: argparse.Namespace, smoke: Smoke, started_at: datetime, server: dict[str, Any]) -> dict[str, Any]:
    exchanges = smoke.tap.exchanges
    by_method: dict[str, int] = {}
    for exchange in exchanges:
        key = exchange.method + (f" {exchange.target}" if exchange.method == "tools/call" else "")
        by_method[key] = max(by_method.get(key, 0), exchange.response_bytes)
    failures = [f"{s.name}: {c.name} ({c.detail})" for s in smoke.steps for c in s.checks if not c.passed]
    finished_at = datetime.now(UTC)
    target: dict[str, Any] = (
        {"transport": "stdio", "command": _command(args.stdio_cmd)}
        if args.stdio_cmd
        else {"transport": "http", "url": args.url, "token": args.token is not None}
    )
    return {
        "schema": SCHEMA,
        "passed": not failures,
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_s": round((finished_at - started_at).total_seconds(), 2),
        "target": target,
        "client": {"name": CLIENT_NAME, "version": __version__, "mode": "legacy (initialize handshake)"},
        "server": server,
        "options": {
            "offline": args.offline,
            "demo_data_command": args.demo_data_argv,
            "ref": args.ref,
            "channel": args.channel,
            "engine": args.engine,
            "level": args.level,
            "timeout_s": args.timeout,
            "filter": args.filter,
        },
        "budgets_bytes": {
            "initialize": INITIALIZE_BUDGET,
            "tools/list": TOOLS_LIST_BUDGET,
            "overview": OVERVIEW_BUDGET,
            "other results": RESULT_BUDGET,
            "overlay png": OVERLAY_PNG_BUDGET,
        },
        "totals": {
            "requests": len(exchanges),
            "request_bytes": sum(e.request_bytes for e in exchanges),
            "response_bytes": sum(e.response_bytes for e in exchanges),
            "max_response_bytes": by_method,
        },
        "steps": [s.as_dict() for s in smoke.steps],
        "failures": failures,
    }


# --------------------------------------------------------------------------- entry point


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--stdio-cmd", help='Command serving MCP on stdio, e.g. "bia mcp --transport stdio"')
    target.add_argument("--url", help="Streamable HTTP endpoint, e.g. http://127.0.0.1:8765/mcp")
    parser.add_argument("--token", default=os.environ.get("BIA_TOKEN"), help="Bearer token (default: BIA_TOKEN)")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only the synthetic F2 demo image (written with `bia demo-data`); no network access",
    )
    parser.add_argument(
        "--demo-data-cmd",
        help="With --offline: command that writes the demo image into the server's data root and prints its "
        "references as JSON (default: --stdio-cmd with `mcp ...` replaced by `demo-data --json`)",
    )
    parser.add_argument("--ref", help=f"Image to segment (default {ONLINE_REF}; with --offline the demo image)")
    parser.add_argument("--channel", type=int, help="Channel index (default: nuclear stain by name, else 0)")
    parser.add_argument(
        "--engine",
        choices=["cellpose", "bioimageio", "baseline"],
        help="Segmentation engine (default cellpose; baseline offline)",
    )
    parser.add_argument("--level", type=int, help="Pyramid level (default: the server's)")
    parser.add_argument(
        "--experiment", help="Experiment ID: also call experiment_stats and read its figure and CSV resources"
    )
    parser.add_argument("--timeout", type=float, default=600.0, help="Seconds the whole transcript may take")
    parser.add_argument("--filter", default="area_um2 > 30", help="measurements filter")
    parser.add_argument(
        "--out",
        type=Path,
        help=f"Transcript JSON (default {ONLINE_OUT}; with --offline {OFFLINE_OUT})",
    )
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    args.demo_data_argv = None
    if args.offline:
        if args.ref is not None:
            parser.error("--offline segments the demo image; --ref cannot be combined with it")
        if args.demo_data_cmd:
            args.demo_data_argv = _command(args.demo_data_cmd)
        elif args.stdio_cmd:
            args.demo_data_argv = derive_demo_data_cmd(args.stdio_cmd)
        if not args.demo_data_argv:
            parser.error(
                "--offline needs --demo-data-cmd (a command such as `bia demo-data --json` that writes into the "
                "server's data root) when it cannot be derived from an `... mcp ...` --stdio-cmd"
            )
    elif args.demo_data_cmd:
        parser.error("--demo-data-cmd is used only with --offline")
    if args.out is None:
        args.out = OFFLINE_OUT if args.offline else ONLINE_OUT
    if args.engine is None:
        args.engine = "baseline" if args.offline else "cellpose"
    if args.ref is None and not args.offline:
        args.ref = ONLINE_REF
    return args


def redact_local_paths(text: str, roots: Sequence[tuple[str, str]]) -> str:
    """``text`` with each local root (plain, forward-slash and JSON-escaped spellings) replaced by its label.

    The transcript is published as evidence; absolute paths would reveal the user name and
    folder layout of the machine that ran it. Byte sizes in the report stay as measured.
    """
    for root, label in roots:
        for spelling in {root, root.replace("\\", "/"), root.replace("\\", "\\\\")}:
            if len(spelling) > 3:
                text = text.replace(spelling, label)
    return text


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    report = anyio.run(run, args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    roots = [(str(Path.cwd().resolve()), "<repo>"), (str(Path.home()), "<home>")]
    args.out.write_text(redact_local_paths(text, roots), encoding="utf-8")
    for step in report["steps"]:
        largest = max((e["response_bytes"] for e in step["exchanges"]), default=0)
        print(
            f"{'PASS' if step['passed'] else 'FAIL'} {step['step']:<22} {step['duration_ms']:>10.1f} ms "
            f"{len(step['exchanges']):>3} requests, largest response {largest} B"
        )
    for failure in report["failures"]:
        print(f"  failed: {failure}", file=sys.stderr)
    print(f"{'PASSED' if report['passed'] else 'FAILED'}: transcript written to {args.out}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

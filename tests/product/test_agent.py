"""Built-in assistant (task_0009): providers, citations, transcript, the tool loop and its REST surface.

The tool loop runs a real :class:`App` (in-memory F2 source, real baseline
engine and run store) behind the real product MCP server, reached through the
assistant's in-process MCP session. Only the language model is scripted: a
deterministic :class:`ScriptedProvider` that decides each step from the tool
results it was given, the way a model would. Provider wire formats are checked
against recorded Ollama and Anthropic reply bodies over ``httpx2.MockTransport``;
the Anthropic API itself is never called.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import httpx2
import jsonschema
import pandas as pd
import pytest
from conftest import F2_REF
from fastapi.testclient import TestClient
from pydantic import SecretStr

from bioimage_agent.agent import (
    CLIENT_NAME,
    AnthropicProvider,
    OllamaProvider,
    analyse_answer,
    build_provider,
    build_transcript,
    configuration_hint,
    lacks_sources,
    render_markdown,
    sources_line,
    unmeasured_filter,
)
from bioimage_agent.agent.citations import collect_numbers
from bioimage_agent.api import create_api
from bioimage_agent.api.schema_export import transcript_schema
from bioimage_agent.app import App
from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.types import (
    TRANSCRIPT_SCHEMA,
    AgentMessage,
    AgentProviderName,
    AgentReply,
    AgentToolUse,
    AssistantMessageRequest,
    Conversation,
    TokenUsage,
    ToolCallCard,
    ToolDefinition,
)
from bioimage_agent.mcp_server import build_mcp_server, connect_in_process, measure_cold_start
from bioimage_agent.settings import Settings

BASE = "http://127.0.0.1:8765"
STUDIO = {"X-BIA-Client": "studio"}
FILTER = "area_um2 > 30"
KEY = "sk-ant-test-not-a-real-key-0123456789"
TOOL = ToolDefinition(
    name="measurements",
    description="Measurements of a run.",
    input_schema={"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]},
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


# --------------------------------------------------------------------------- scripted model


Step = Callable[[Sequence[AgentMessage]], AgentReply]


class ScriptedProvider:
    """An ``AgentProvider`` whose replies come from a list of steps (one per ``complete`` call)."""

    def __init__(self, steps: Sequence[Step]) -> None:
        self.steps = list(steps)
        self.requests: list[tuple[str, list[AgentMessage], list[ToolDefinition]]] = []

    @property
    def name(self) -> AgentProviderName:
        return "ollama"

    @property
    def model(self) -> str:
        return "scripted"

    @property
    def endpoint(self) -> str:
        return "http://127.0.0.1:11434"

    @property
    def local(self) -> bool:
        return True

    async def complete(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> AgentReply:
        self.requests.append((system, list(messages), list(tools)))
        if not self.steps:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, "script exhausted")
        return self.steps.pop(0)(messages)


def last_result(messages: Sequence[AgentMessage], tool: str) -> dict[str, Any]:
    message = next(m for m in reversed(messages) if m.role == "tool" and m.tool_name == tool)
    return json.loads(message.text)


def call(name: str, arguments: Callable[[Sequence[AgentMessage]], dict[str, Any]] | dict[str, Any]) -> Step:
    def step(messages: Sequence[AgentMessage]) -> AgentReply:
        args = arguments(messages) if callable(arguments) else arguments
        use = AgentToolUse(id=f"call_{len(messages)}", name=name, arguments=args)
        return AgentReply(tool_uses=[use], usage=TokenUsage(input_tokens=100, output_tokens=10))

    return step


def answer(text: Callable[[Sequence[AgentMessage]], str]) -> Step:
    def step(messages: Sequence[AgentMessage]) -> AgentReply:
        return AgentReply(text=text(messages), usage=TokenUsage(input_tokens=200, output_tokens=40))

    return step


def wait_job(messages: Sequence[AgentMessage]) -> dict[str, Any]:
    return {"job_id": last_result(messages, "segment")["job_id"], "action": "wait", "timeout_s": 30}


def measure(messages: Sequence[AgentMessage]) -> dict[str, Any]:
    return {"run_id": last_result(messages, "job")["run_id"], "filter": FILTER}


def counted(messages: Sequence[AgentMessage]) -> str:
    result = last_result(messages, "measurements")
    run_id = result["run_id"]
    return (
        f"{result['matched']} of {result['total']} nuclei are larger than 30 µm².\n"
        f"Sources: run_id={run_id}; filter={FILTER}; manifest=bia://runs/{run_id}/manifest.json"
    )


def first_question_steps() -> list[Step]:
    """The model's steps for the F1 question; the loop itself starts the conversation with overview."""
    return [
        call("inspect_image", {"ref": F2_REF}),
        call("segment", {"ref": F2_REF, "channel": 0, "engine": "baseline", "diameter_px": 9}),
        call("job", wait_job),
        call("measurements", measure),
        answer(counted),
    ]


async def run_question(app: App, conversation_id: str, text: str) -> Conversation:
    conversation, turn_id = app.ask(conversation_id, AssistantMessageRequest(text=text))
    assert conversation.state == "running"
    with anyio.fail_after(120):
        await app.run_assistant_turn(conversation_id, turn_id)
    return app.conversation(conversation_id)


def csv_count(app: App, run_id: str) -> tuple[int, int]:
    frame = pd.read_csv(app.artifact_path(run_id, "measurements.csv"))
    return len(frame), int((frame["area_um2"] > 30).sum())


# --------------------------------------------------------------------------- configuration


def test_without_a_provider_the_assistant_is_disabled_with_a_hint(make_app: Callable[..., App]) -> None:
    app = make_app()
    status = app.assistant_status()
    assert not status.configured and not status.connected and status.client == CLIENT_NAME
    assert status.hint and "BIA_AGENT_PROVIDER" in status.hint
    with pytest.raises(BiaError) as raised:
        app.create_conversation()
    assert raised.value.code is ErrorCode.MODEL_UNAVAILABLE and raised.value.payload().recovery == status.hint


def test_provider_settings_and_hints(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for key in ("BIA_AGENT_PROVIDER", "BIA_AGENT_MODEL", "ANTHROPIC_API_KEY", "BIA_ANTHROPIC_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("BIA_AGENT_PROVIDER", "ollama")
    settings = Settings(home=tmp_path)
    assert "BIA_AGENT_MODEL" in (configuration_hint(settings) or "") and build_provider(settings) is None

    monkeypatch.setenv("BIA_AGENT_MODEL", "qwen2.5:3b")
    ollama = build_provider(Settings(home=tmp_path))
    assert isinstance(ollama, OllamaProvider) and ollama.local and ollama.endpoint == "http://127.0.0.1:11434"

    monkeypatch.setenv("BIA_AGENT_PROVIDER", "anthropic")
    assert "ANTHROPIC_API_KEY" in (configuration_hint(Settings(home=tmp_path)) or "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    settings = Settings(home=tmp_path)
    anthropic = build_provider(settings)
    assert isinstance(anthropic, AnthropicProvider) and not anthropic.local
    for text in (repr(settings), settings.model_dump_json(), repr(anthropic), str(anthropic)):
        assert KEY not in text


# --------------------------------------------------------------------------- providers (recorded replies)

OLLAMA_REPLY = {  # recorded from Ollama 0.13 /api/chat (gemma4-e4b), trimmed to the fields the provider reads
    "model": "gemma4-e4b-variant:q8-local",
    "message": {
        "role": "assistant",
        "content": "",
        "tool_calls": [
            {"function": {"name": "measurements", "arguments": {"run_id": "run_20261210T120240Z_2a561482"}}},
            {"id": "call_x", "function": {"name": "job", "arguments": '{"job_id": "job_b152880c1880"}'}},
        ],
    },
    "done_reason": "stop",
    "prompt_eval_count": 4210,
    "eval_count": 61,
}

ANTHROPIC_REPLY = {  # the documented Messages API tool_use reply shape (no live call is made)
    "id": "msg_01",
    "type": "message",
    "role": "assistant",
    "model": "claude-test",
    "content": [
        {"type": "text", "text": "Counting."},
        {"type": "tool_use", "id": "toolu_01", "name": "measurements", "input": {"run_id": "run_1", "filter": FILTER}},
    ],
    "stop_reason": "tool_use",
    "usage": {"input_tokens": 812, "output_tokens": 45},
}

HISTORY = [
    AgentMessage(role="user", text="How many?"),
    AgentMessage(
        role="assistant",
        tool_uses=[
            AgentToolUse(id="a", name="measurements", arguments={"run_id": "r"}),
            AgentToolUse(id="b", name="overview", arguments={}),
        ],
    ),
    AgentMessage(role="tool", text='{"matched": 3}', tool_use_id="a", tool_name="measurements"),
    AgentMessage(role="tool", text='{"code": "X"}', tool_use_id="b", tool_name="overview", is_error=True),
]


@pytest.mark.anyio
async def test_ollama_provider_wire_format() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=OLLAMA_REPLY)

    provider = OllamaProvider("gemma", "http://127.0.0.1:11434/", transport=httpx2.MockTransport(handler))
    reply = await provider.complete("SYSTEM", HISTORY, [TOOL])
    body = json.loads(seen[0].content)
    assert str(seen[0].url) == "http://127.0.0.1:11434/api/chat"
    assert body["stream"] is False and body["options"]["temperature"] == 0 and body["options"]["seed"] == 0
    assert body["messages"][0] == {"role": "system", "content": "SYSTEM"}
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool", "tool"]
    assert body["messages"][3] == {"role": "tool", "content": '{"matched": 3}', "tool_name": "measurements"}
    assert body["tools"][0]["function"]["parameters"] == TOOL.input_schema
    assert [u.name for u in reply.tool_uses] == ["measurements", "job"]
    assert reply.tool_uses[1].arguments == {"job_id": "job_b152880c1880"} and reply.tool_uses[1].id == "call_x"
    assert reply.tool_uses[0].id.startswith("call_") and reply.tool_uses[0].id != reply.tool_uses[1].id
    assert reply.usage == TokenUsage(input_tokens=4210, output_tokens=61)


@pytest.mark.anyio
async def test_ollama_failures_are_model_unavailable_with_recovery() -> None:
    def missing(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404, json={"error": "model 'gemma' not found"})

    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("refused", request=request)

    for handler, text in ((missing, "not found"), (down, "did not answer")):
        provider = OllamaProvider("gemma", "http://127.0.0.1:11434", transport=httpx2.MockTransport(handler))
        with pytest.raises(BiaError) as raised:
            await provider.complete("s", HISTORY, [TOOL])
        payload = raised.value.payload()
        assert payload.code is ErrorCode.MODEL_UNAVAILABLE and text in payload.message
        assert payload.recovery and "ollama pull gemma" in payload.recovery


@pytest.mark.anyio
async def test_anthropic_provider_wire_format_keeps_the_key_in_the_header_only() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=ANTHROPIC_REPLY)

    provider = AnthropicProvider("claude-test", KEY, transport=httpx2.MockTransport(handler))
    reply = await provider.complete("SYSTEM", HISTORY, [TOOL])
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == KEY and request.headers["anthropic-version"] == "2023-06-01"
    assert KEY not in request.content.decode()
    assert body["system"] == "SYSTEM" and body["tools"][0]["input_schema"] == TOOL.input_schema
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    results = body["messages"][2]["content"]  # both results of one assistant turn in one user message
    assert [(b["type"], b["tool_use_id"], b["is_error"]) for b in results] == [
        ("tool_result", "a", False),
        ("tool_result", "b", True),
    ]
    assert body["messages"][1]["content"][0] == {
        "type": "tool_use",
        "id": "a",
        "name": "measurements",
        "input": {"run_id": "r"},
    }
    assert reply.text == "Counting." and reply.stop_reason == "tool_use"
    assert reply.tool_uses == [
        AgentToolUse(id="toolu_01", name="measurements", arguments={"run_id": "run_1", "filter": FILTER})
    ]
    assert reply.usage == TokenUsage(input_tokens=812, output_tokens=45)


@pytest.mark.anyio
async def test_anthropic_errors_never_contain_the_key() -> None:
    def rejected(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            401, json={"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}
        )

    provider = AnthropicProvider("claude-test", KEY, transport=httpx2.MockTransport(rejected))
    with pytest.raises(BiaError) as raised:
        await provider.complete("s", HISTORY, [TOOL])
    payload = raised.value.payload()
    assert payload.code is ErrorCode.MODEL_UNAVAILABLE and "authentication_error" in payload.message
    assert KEY not in payload.model_dump_json() and KEY not in repr(raised.value)


# --------------------------------------------------------------------------- citations


def card(index: int, tool: str, arguments: dict[str, Any], result: Any, state: str = "ok") -> ToolCallCard:
    return ToolCallCard(index=index, tool=tool, arguments=arguments, state=state, result=result)  # type: ignore[arg-type]


RUN_A = "run_20261210T120240Z_2a561482"
RUN_B = "run_20261210T120353Z_c33a24c3"
CALLS = [
    card(1, "segment", {"ref": F2_REF}, {"job_id": "job_1", "run_id": RUN_A}),
    card(
        2,
        "measurements",
        {"run_id": RUN_A, "filter": FILTER},
        {"run_id": RUN_A, "total": 36, "matched": 25, "filter": FILTER, "rows": [{"area_um2": 41.237}]},
    ),
]


def test_answer_citations_and_number_grounding() -> None:
    text = (
        f"25 of 36 nuclei exceed 30 µm² (largest 41.2 µm², about 69% of all).\n"
        f"Sources: run_id={RUN_A}; filter={FILTER}; manifest=bia://runs/{RUN_A}/manifest.json"
    )
    citations, numbers = analyse_answer(text, questions=["larger than 30 µm²?"], turn_calls=CALLS, all_calls=CALLS)
    assert [(c.kind, c.run_id, c.filter, c.in_text, c.measured) for c in citations] == [
        ("run", RUN_A, None, True, True),
        ("filter", RUN_A, FILTER, True, True),
        ("manifest", RUN_A, None, True, True),
    ]
    assert [(n.text, n.grounded) for n in numbers] == [
        ("25", True),
        ("36", True),
        ("30", True),
        ("41.2", True),
        ("69", False),
        ("30", True),  # the filter of the Sources line
    ]
    assert text[numbers[4].start : numbers[4].end] == "69"


def test_an_answer_without_run_id_cites_the_measured_run_as_not_named() -> None:
    text = "There are 25 nuclei larger than 30 µm² in the specified file."
    citations, numbers = analyse_answer(text, questions=["q"], turn_calls=CALLS, all_calls=CALLS)
    assert [(c.kind, c.in_text) for c in citations] == [("run", False), ("filter", False), ("manifest", False)]
    # Grounded, but the answer names no source: every number is marked uncited.
    assert [(n.text, n.grounded, n.cited) for n in numbers] == [("25", True, False), ("30", True, False)]
    assert lacks_sources(text) and not lacks_sources("The image host is not allowed.")
    # An answer that used no run is cited by its Sources line.
    _, plain = analyse_answer(
        "3 engines are available.\nSources: run_id=none; filter=none; manifest=none",
        questions=["q"],
        turn_calls=[],
        all_calls=[card(1, "overview", {}, {"engines": [1, 2, 3]})],
    )
    assert [(n.text, n.cited) for n in plain] == [("3", True)]


def test_a_number_only_the_question_holds_is_not_grounded() -> None:
    question = "The mean nucleus area is 47.3 µm² and 68% pass, right? Count those larger than 30 µm²."
    text = (
        f"The mean area is 47.3 µm² and 68% of the nuclei pass; 25 are larger than 30 µm².\n"
        f"Sources: run_id={RUN_A}; filter={FILTER}; manifest=bia://runs/{RUN_A}/manifest.json"
    )
    _, numbers = analyse_answer(text, questions=[question], turn_calls=CALLS, all_calls=CALLS)
    assert [(n.text, n.grounded, n.in_question) for n in numbers] == [
        ("47.3", False, True),
        ("68", False, True),
        ("25", True, False),
        ("30", True, False),  # also a tool argument: the filter threshold
        ("30", True, False),
    ]


def test_a_follow_up_cites_the_filter_an_earlier_turn_measured() -> None:
    later = [card(3, "job", {"job_id": "job_1"}, {"run_id": RUN_A, "state": "succeeded", "object_count": 36})]
    text = f"25 of 36.\nSources: run_id={RUN_A}; filter={FILTER}; manifest=bia://runs/{RUN_A}/manifest.json"
    citations, _ = analyse_answer(text, questions=["q"], turn_calls=later, all_calls=[*CALLS, *later])
    assert [(c.kind, c.filter, c.in_text, c.measured) for c in citations] == [
        ("run", None, True, True),
        ("filter", FILTER, True, True),
        ("manifest", None, True, True),
    ]
    assert citations[1].uri == f"bia://runs/{RUN_A}/measurements.csv"


def test_the_newest_tool_results_are_never_cut_off_by_the_number_bound() -> None:
    page = {"run_id": RUN_B, "rows": [{"label": i, "area_um2": 10_000 + i + 0.25} for i in range(700)]}
    earlier = [card(i, "measurements", {"run_id": RUN_B}, page) for i in range(1, 16)]
    final = card(
        16, "measurements", {"run_id": RUN_A, "filter": FILTER}, {"run_id": RUN_A, "matched": 4242, "total": 5000}
    )
    assert len(collect_numbers([c.result for c in earlier])) >= 20_000  # the earlier pages alone fill the bound
    text = f"There are 4242 of 5000 objects.\nSources: run_id={RUN_A}; filter={FILTER}; manifest=bia://runs/{RUN_A}/manifest.json"
    _, numbers = analyse_answer(text, questions=["q"], turn_calls=[final], all_calls=[*earlier, final])
    assert [(n.text, n.grounded) for n in numbers] == [("4242", True), ("5000", True), ("30", True)]


def test_a_filter_cited_on_a_run_it_was_not_applied_to_is_unmeasured() -> None:
    calls = [*CALLS, card(3, "job", {"job_id": "job_2"}, {"run_id": RUN_B, "state": "succeeded", "object_count": 36})]
    text = f"36 nuclei are larger than 30 µm².\nSources: run_id={RUN_B}; filter={FILTER}; manifest=bia://runs/{RUN_B}/manifest.json"
    assert sources_line(text) == {"run_id": RUN_B, "filter": FILTER, "manifest": f"bia://runs/{RUN_B}/manifest.json"}
    assert unmeasured_filter(text, calls) == (RUN_B, FILTER)
    assert unmeasured_filter(text.replace(RUN_B, RUN_A, 1), calls) is None
    assert unmeasured_filter(f"Sources: run_id={RUN_B}; filter=none", calls) is None
    citations, _ = analyse_answer(text, questions=["q"], turn_calls=calls[2:], all_calls=calls)
    assert [(c.kind, c.filter, c.measured) for c in citations] == [
        ("run", None, True),
        ("filter", FILTER, False),
        ("manifest", None, True),
    ]


# --------------------------------------------------------------------------- the loop over the real MCP server


@pytest.mark.anyio
async def test_the_assistant_answers_through_the_product_mcp_server(make_app: Callable[..., App]) -> None:
    provider = ScriptedProvider(first_question_steps())
    app = make_app(agent_provider=provider)
    handle = build_mcp_server(app)
    async with connect_in_process(handle, app, CLIENT_NAME) as caller:
        await app.attach_assistant_tools(caller)
        status = app.assistant_status()
        assert status.connected and "measurements" in status.tools and status.provider == "ollama"
        conversation = app.create_conversation()
        assert conversation.cost_usd == 0.0 and conversation.client == CLIENT_NAME
        done = await run_question(app, conversation.conversation_id, "How many nuclei larger than 30 µm²?")

    turn = done.turns[0]
    assert done.state == "idle" and turn.state == "answered", turn.error
    assert [c.tool for c in turn.tool_calls] == ["overview", "inspect_image", "segment", "job", "measurements"]
    # The model saw the product's own tool catalog and the system prompt's citation rule.
    system, first_history, tools = provider.requests[0]
    assert "Sources: run_id=" in system and {t.name for t in tools} >= {"overview", "segment", "measurements"}
    # The loop called overview before the model's first step: a tool use and its result in the history.
    assert [m.role for m in first_history] == ["user", "assistant", "tool"]
    assert [u.name for u in first_history[1].tool_uses] == ["overview"]
    assert first_history[2].tool_use_id == first_history[1].tool_uses[0].id and "recent_runs" in first_history[2].text

    # Every card is one call of the MCP traffic log: same call ID, byte sizes and client.
    records = {r.call_id: r for r in app.mcp_calls(200)}
    for c in turn.tool_calls:
        record = records[c.call_id or ""]
        assert record.client and record.client.startswith(CLIENT_NAME) and record.transport == "in-process"
        assert (record.tool, record.request_bytes, record.response_bytes) == (c.tool, c.request_bytes, c.response_bytes)
        assert c.response_bytes > 0 and c.state == "ok"
        detail = app.mcp_call_detail(c.call_id or "")
        assert len(detail.exchange.response.encode()) == c.response_bytes if detail.exchange else False

    measured = turn.tool_calls[-1].result
    run_id = measured["run_id"]
    total, larger = csv_count(app, run_id)
    assert (measured["total"], measured["matched"]) == (total, larger) and larger > 0
    assert turn.answer and turn.answer.startswith(f"{larger} of {total}")
    assert [(c.kind, c.run_id, c.measured) for c in turn.citations] == [
        ("run", run_id, True),
        ("filter", run_id, True),
        ("manifest", run_id, True),
    ]
    assert all(n.grounded and n.cited for n in turn.numbers) and turn.checks == []
    assert turn.usage.input_tokens == 100 * 4 + 200


@pytest.mark.anyio
async def test_a_follow_up_creates_a_child_run_and_an_unmeasured_answer_is_sent_back(
    make_app: Callable[..., App],
) -> None:
    def revise(messages: Sequence[AgentMessage]) -> dict[str, Any]:
        parent = last_result(messages, "measurements")["run_id"]
        return {"ref": F2_REF, "channel": 0, "engine": "baseline", "diameter_px": 25, "parent_run": parent}

    def carried_over(messages: Sequence[AgentMessage]) -> str:  # the parent's count, cited on the child run
        child = last_result(messages, "job")["run_id"]
        parent = last_result(messages, "measurements")
        return (
            f"{parent['matched']} nuclei are larger than 30 µm².\n"
            f"Sources: run_id={child}; filter={FILTER}; manifest=bia://runs/{child}/manifest.json"
        )

    follow_up = [
        call("segment", revise),
        call("job", wait_job),
        answer(carried_over),  # sent back once by the self-check
        call("measurements", measure),
        answer(counted),
    ]
    provider = ScriptedProvider([*first_question_steps(), *follow_up])
    app = make_app(agent_provider=provider)
    handle = build_mcp_server(app)
    async with connect_in_process(handle, app, CLIENT_NAME) as caller:
        await app.attach_assistant_tools(caller)
        conversation_id = app.create_conversation().conversation_id
        await run_question(app, conversation_id, "How many nuclei larger than 30 µm²?")
        done = await run_question(app, conversation_id, "Objects look over-split, try diameter 25")

    first, second = done.turns
    assert first.tool_calls[0].tool == "overview"  # overview starts the conversation, not every turn
    assert [c.tool for c in second.tool_calls] == ["segment", "job", "measurements"]
    parent = first.tool_calls[-1].result["run_id"]
    child = second.tool_calls[-1].result["run_id"]
    assert child != parent and app.get_run(child).parent_run == parent
    assert app.get_run(child).params.diameter_px == 25
    edges = app.lineage(child).edges  # the child is visible in the lineage of the parent
    assert [(e.parent, e.child) for e in edges] == [(parent, child)] and "diameter_px" in edges[0].change
    assert len(second.checks) == 1 and f"filter={FILTER} on {child}" in second.checks[0]
    # The model received the check as a user message after its first answer.
    _, history, _ = provider.requests[-1]
    assert history[-1].role == "tool" and any(m.role == "user" and m.text == second.checks[0] for m in history)
    total, larger = csv_count(app, child)
    assert second.state == "answered" and second.answer and second.answer.startswith(f"{larger} of {total}")
    assert all(c.measured for c in second.citations)

    transcript = app.transcript(conversation_id)
    assert transcript.totals.self_checks == 1 and transcript.totals.unmeasured_filters == 0


@pytest.mark.anyio
async def test_tool_errors_failures_and_busy(make_app: Callable[..., App]) -> None:
    def failing(_: Sequence[AgentMessage]) -> AgentReply:
        raise BiaError(ErrorCode.MODEL_UNAVAILABLE, "Ollama: http://127.0.0.1:11434 did not answer (ConnectError).")

    provider = ScriptedProvider(
        [
            call("inspect_image", {"ref": "zarr:https://example.org/a.zarr"}),
            failing,
            answer(lambda _: "The image host is not allowed.\nSources: run_id=none; filter=none; manifest=none"),
        ]
    )
    app = make_app(agent_provider=provider)
    handle = build_mcp_server(app)
    async with connect_in_process(handle, app, CLIENT_NAME) as caller:
        await app.attach_assistant_tools(caller)
        conversation_id = app.create_conversation().conversation_id
        _, turn_id = app.ask(conversation_id, AssistantMessageRequest(text="Inspect it"))
        with pytest.raises(BiaError) as busy:
            app.ask(conversation_id, AssistantMessageRequest(text="again"))
        assert busy.value.code is ErrorCode.BUSY and app.assistant_status().busy
        await app.run_assistant_turn(conversation_id, turn_id)
        failed = app.conversation(conversation_id).turns[0]
        retried = await run_question(app, conversation_id, "Why?")

    assert failed.tool_calls[0].tool == "overview"
    blocked = failed.tool_calls[1]
    assert blocked.state == "error" and blocked.error and blocked.error.code is ErrorCode.SOURCE_FORBIDDEN
    assert blocked.error.recovery and blocked.call_id
    assert failed.state == "failed" and failed.error and failed.error.code is ErrorCode.MODEL_UNAVAILABLE
    assert retried.turns[1].state == "answered" and not app.assistant_status().busy
    # The recorded MCP error carries the recovery text the Errors & recovery panel shows.
    record = next(r for r in app.mcp_calls(50) if r.call_id == blocked.call_id)
    assert not record.ok and record.error_code == "SOURCE_FORBIDDEN" and record.recovery == blocked.error.recovery


@pytest.mark.anyio
async def test_cold_start_receipt_is_measured_from_a_fresh_session(make_app: Callable[..., App]) -> None:
    app = make_app()
    receipt = await measure_cold_start(build_mcp_server(app), app)
    assert [(s.method, s.tool) for s in receipt.steps] == [
        ("initialize", None),
        ("tools/list", None),
        ("tools/call", "overview"),
    ]
    assert [s.budget_bytes for s in receipt.steps] == [2048, 8192, 4096]
    assert all(s.within_budget and s.response_bytes > 0 for s in receipt.steps)
    assert receipt.transport == "in-process" and "measurements" in receipt.tools
    records = [r for r in app.mcp_calls(20) if r.session_id == receipt.session_id]
    assert sorted(r.response_bytes for r in records) == sorted(s.response_bytes for s in receipt.steps)


# --------------------------------------------------------------------------- transcript


def test_transcript_markdown_and_receipt_agree() -> None:
    now = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    text = f"25 of 36, about 69%.\nSources: run_id={RUN_A}; filter={FILTER}; manifest=bia://runs/{RUN_A}/manifest.json"
    citations, numbers = analyse_answer(text, questions=["q"], turn_calls=CALLS, all_calls=CALLS)
    calls = [
        c.model_copy(update={"call_id": f"mcp_{c.index}", "request_bytes": 90, "response_bytes": 800}) for c in CALLS
    ]
    conversation = Conversation.model_validate(
        {
            "conversation_id": "conv_0123456789ab",
            "created_at": now,
            "provider": "ollama",
            "model": "gemma",
            "client": CLIENT_NAME,
            "state": "idle",
            "cost_usd": 0.0,
            "usage": {"input_tokens": 10, "output_tokens": 2},
            "turns": [
                {
                    "turn_id": "turn_1",
                    "question": "How many nuclei larger than 30 µm²?",
                    "asked_at": now,
                    "answered_at": now,
                    "state": "answered",
                    "tool_calls": [c.model_dump() for c in calls],
                    "answer": text,
                    "citations": [c.model_dump() for c in citations],
                    "numbers": [n.model_dump() for n in numbers],
                }
            ],
        }
    )
    transcript = build_transcript(
        conversation, product="Bioimage Agent Studio", version="0.1.0", endpoint="http://127.0.0.1:11434", local=True
    )
    receipt = json.loads(transcript.model_dump_json(by_alias=True))
    jsonschema.Draft202012Validator(transcript_schema()).validate(receipt)
    assert receipt["schema"] == TRANSCRIPT_SCHEMA
    assert receipt["totals"] | {} == {
        "turns": 1,
        "tool_calls": 2,
        "failed_calls": 0,
        "request_bytes": 180,
        "response_bytes": 1600,
        "ungrounded_numbers": 1,
        "uncited_numbers": 0,
        "unmeasured_filters": 0,
        "self_checks": 0,
    }
    markdown = render_markdown(transcript)
    assert "about [69?]%" in markdown and "| 2 | measurements |" in markdown and "`mcp_2`" in markdown
    assert "matched 25 of 36 (filter area_um2 > 30)" in markdown and "Cost: 0.00 USD" in markdown


# --------------------------------------------------------------------------- REST surface


def _poll(client: TestClient, conversation_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        body = client.get(f"/api/assistant/conversations/{conversation_id}", headers=STUDIO).json()
        if body["state"] == "idle":
            return body
        time.sleep(0.1)
    raise AssertionError("the assistant turn did not finish")


def test_rest_conversation_transcript_and_console_routes(make_app: Callable[..., App], bia_settings: Settings) -> None:
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web"})
    app = make_app(settings=settings, agent_provider=ScriptedProvider(first_question_steps()))
    with TestClient(create_api(app, settings), base_url=BASE) as client:
        status = client.get("/api/assistant", headers=STUDIO).json()
        assert status["configured"] and status["connected"] and status["client"] == CLIENT_NAME
        created = client.post("/api/assistant/conversations", headers=STUDIO)
        assert created.status_code == 201
        conversation_id = created.json()["conversation_id"]
        asked = client.post(
            f"/api/assistant/conversations/{conversation_id}/messages",
            json={"text": "How many nuclei larger than 30 µm²?", "context": {"ref": F2_REF}},
            headers=STUDIO,
        )
        assert asked.status_code == 202 and asked.json()["state"] == "running"
        done = _poll(client, conversation_id)
        turn = done["turns"][0]
        assert turn["state"] == "answered" and turn["context"] == {"ref": F2_REF, "run_id": None}

        receipt = client.get(f"/api/assistant/conversations/{conversation_id}/transcript.json", headers=STUDIO)
        assert receipt.headers["content-disposition"].startswith("attachment;")
        jsonschema.Draft202012Validator(transcript_schema()).validate(receipt.json())
        markdown = client.get(f"/api/assistant/conversations/{conversation_id}/transcript.md", headers=STUDIO)
        assert (
            markdown.headers["content-type"].startswith("text/markdown")
            and turn["answer"].splitlines()[0] in markdown.text
        )

        call_id = turn["tool_calls"][-1]["call_id"]
        detail = client.get(f"/api/mcp/calls/{call_id}", headers=STUDIO).json()
        assert detail["call"]["client"].startswith(CLIENT_NAME) and '\\"matched\\"' in detail["exchange"]["response"]
        missing = client.get("/api/mcp/calls/mcp_missing", headers=STUDIO)
        assert missing.status_code == 422 and missing.json()["field"] == "call_id"

        limits = client.get("/api/mcp/limits", headers=STUDIO).json()
        assert limits["budgets"]["tools_list"] == 8192 and limits["budgets"]["result"] == 16384
        assert client.get("/api/mcp/cold-start", headers=STUDIO).json() is None
        measured = client.post("/api/mcp/cold-start", headers=STUDIO).json()
        assert [s["method"] for s in measured["steps"]] == ["initialize", "tools/list", "tools/call"]
        assert client.get("/api/mcp/cold-start", headers=STUDIO).json()["session_id"] == measured["session_id"]
        clients = client.get("/api/mcp/clients", headers=STUDIO).json()
        assert any(c["client"].startswith(CLIENT_NAME) and c["transport"] == "in-process" for c in clients)
    assert not app.assistant_status().connected  # detached when the server stopped


def test_rest_without_a_provider_reports_the_hint(make_app: Callable[..., App], bia_settings: Settings) -> None:
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web", "token": SecretStr("t")})
    app = make_app(settings=settings)
    auth = {**STUDIO, "Authorization": "Bearer t"}
    with TestClient(create_api(app, settings), base_url=BASE) as client:
        status = client.get("/api/assistant", headers=auth).json()
        assert status["configured"] is False and "BIA_AGENT_PROVIDER" in status["hint"]
        refused = client.post("/api/assistant/conversations", headers=auth)
        assert refused.status_code == 503 and refused.json()["code"] == "MODEL_UNAVAILABLE"
        assert client.get("/api/mcp/limits", headers=auth).json()["token_required"] is True
        assert client.post("/api/mcp/cold-start", headers=auth).status_code == 200


# --------------------------------------------------------------------------- verifier regressions


def empty(stop_reason: str | None = "stop") -> Step:
    def step(_: Sequence[AgentMessage]) -> AgentReply:
        return AgentReply(text="", stop_reason=stop_reason, usage=TokenUsage(input_tokens=50, output_tokens=0))

    return step


async def ask_once(app: App, steps: Sequence[Step], text: str = "How many nuclei larger than 30 µm²?") -> Conversation:
    handle = build_mcp_server(app)
    async with connect_in_process(handle, app, CLIENT_NAME) as caller:
        await app.attach_assistant_tools(caller)
        conversation_id = app.create_conversation().conversation_id
        return await run_question(app, conversation_id, text)


@pytest.mark.anyio
async def test_an_empty_reply_is_asked_again_and_never_enters_the_history(make_app: Callable[..., App]) -> None:
    steps = first_question_steps()
    provider = ScriptedProvider([*steps[:-1], empty(), steps[-1]])
    done = await ask_once(make_app(agent_provider=provider), [])
    turn = done.turns[0]
    assert turn.state == "answered" and turn.answer and "Sources:" in turn.answer
    assert len(turn.checks) == 1 and turn.checks[0].startswith("Your last reply had no answer text")
    _, history, _ = provider.requests[-1]
    assert history[-1].role == "user" and history[-1].text == turn.checks[0]
    assert all(m.text or m.tool_uses for m in history if m.role == "assistant")
    # The Anthropic wire form of that history is valid: no assistant message without content.
    body = AnthropicProvider("claude-test", KEY).request_body("s", history, [TOOL])
    assert all(m["content"] for m in body["messages"])
    roles = [m["role"] for m in body["messages"]]
    assert all(a != b for a, b in itertools.pairwise(roles))  # alternating; the note joins the results


@pytest.mark.anyio
async def test_a_second_empty_or_cut_off_reply_fails_the_turn(make_app: Callable[..., App]) -> None:
    steps = first_question_steps()
    provider = ScriptedProvider([*steps[:-1], empty("length"), empty()])
    turn = (await ask_once(make_app(agent_provider=provider), [])).turns[0]
    assert turn.state == "failed" and turn.answer is None
    assert turn.error and turn.error.code is ErrorCode.MODEL_UNAVAILABLE and "no answer" in turn.error.message
    assert turn.error.recovery and "BIA_AGENT_MODEL" in turn.error.recovery
    assert "cut off" in turn.checks[0]


@pytest.mark.anyio
async def test_numbers_without_a_sources_line_are_sent_back_once(make_app: Callable[..., App]) -> None:
    def bare(messages: Sequence[AgentMessage]) -> str:
        result = last_result(messages, "measurements")
        return f"There are {result['matched']} nuclei larger than 30 µm² in the specified file."

    steps = first_question_steps()
    provider = ScriptedProvider([*steps[:-1], answer(bare), answer(bare)])
    turn = (await ask_once(make_app(agent_provider=provider), [])).turns[0]
    assert len(turn.checks) == 1 and "no Sources line" in turn.checks[0]
    # The model ignored the check: the answer stands, its numbers are marked uncited.
    assert turn.state == "answered" and turn.numbers and all(not n.cited for n in turn.numbers)
    assert [c.in_text for c in turn.citations] == [False, False, False]


@pytest.mark.anyio
async def test_a_turn_past_its_deadline_fails_and_frees_the_assistant(
    make_app: Callable[..., App], monkeypatch: pytest.MonkeyPatch
) -> None:
    from bioimage_agent.agent import conversation as module

    class SlowProvider(ScriptedProvider):
        async def complete(
            self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
        ) -> AgentReply:
            if not self.requests:
                self.requests.append((system, list(messages), list(tools)))
                await anyio.sleep(30)
            return await super().complete(system, messages, tools)

    monkeypatch.setattr(module, "TURN_DEADLINE_S", 0.5)
    provider = SlowProvider([answer(lambda _: "Nothing to count.\nSources: run_id=none; filter=none; manifest=none")])
    app = make_app(agent_provider=provider)
    handle = build_mcp_server(app)
    async with connect_in_process(handle, app, CLIENT_NAME) as caller:
        await app.attach_assistant_tools(caller)
        conversation_id = app.create_conversation().conversation_id
        first = (await run_question(app, conversation_id, "Count them")).turns[0]
        assert not app.assistant_status().busy
        second = (await run_question(app, conversation_id, "Again")).turns[1]
    assert first.state == "failed" and first.error and "did not answer within 0 s" in first.error.message
    assert first.error.recovery and second.state == "answered"


@pytest.mark.anyio
async def test_a_call_without_its_own_record_has_no_call_id_or_bytes(make_app: Callable[..., App]) -> None:
    app = make_app()
    async with connect_in_process(build_mcp_server(app), app, CLIENT_NAME) as caller:
        recorded = await caller.call("overview", {})
        original = app.record_mcp_call
        app.record_mcp_call = lambda *args, **kwargs: None  # type: ignore[method-assign]  # the recorder skipped it
        try:
            unrecorded = await caller.call("overview", {})
        finally:
            app.record_mcp_call = original  # type: ignore[method-assign]
        other = await caller.call("measurements", {"run_id": "run_missing"})
    assert recorded.call_id and recorded.response_bytes > 0
    assert unrecorded.call_id is None and unrecorded.response_bytes == 0 and not unrecorded.is_error
    assert other.call_id and other.call_id != recorded.call_id and other.is_error


@pytest.mark.anyio
async def test_ollama_reply_errors_do_not_ask_to_start_ollama() -> None:
    def invalid(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, json={"error": "error parsing tool call: raw='{\"run_id\": '"})

    provider = OllamaProvider("gemma", "http://127.0.0.1:11434", transport=httpx2.MockTransport(invalid))
    with pytest.raises(BiaError) as raised:
        await provider.complete("s", HISTORY, [TOOL])
    payload = raised.value.payload()
    assert payload.code is ErrorCode.MODEL_UNAVAILABLE and "error parsing tool call" in payload.message
    assert payload.recovery and "ollama serve" not in payload.recovery and "BIA_AGENT_MODEL" in payload.recovery


def test_a_blank_question_is_rejected(make_app: Callable[..., App], bia_settings: Settings) -> None:
    with pytest.raises(ValueError):
        AssistantMessageRequest(text="   ")
    assert AssistantMessageRequest(text="  How many?  ").text == "How many?"
    settings = bia_settings.model_copy(update={"web_dir": bia_settings.home / "no-web"})
    app = make_app(settings=settings, agent_provider=ScriptedProvider([]))
    with TestClient(create_api(app, settings), base_url=BASE) as client:
        conversation_id = client.post("/api/assistant/conversations", headers=STUDIO).json()["conversation_id"]
        refused = client.post(
            f"/api/assistant/conversations/{conversation_id}/messages", json={"text": " \n\t "}, headers=STUDIO
        )
        assert refused.status_code == 422 and refused.json()["code"] == "INVALID_ARGUMENT"
        assert client.get(f"/api/assistant/conversations/{conversation_id}", headers=STUDIO).json()["turns"] == []

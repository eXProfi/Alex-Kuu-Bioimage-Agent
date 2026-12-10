"""The built-in assistant: conversations and the tool-calling loop.

The loop sends the conversation and the tool definitions (copied from the
product MCP server's own ``tools/list``) to an :class:`AgentProvider`, executes
every tool call the model asks for through a :class:`ToolCaller` — an MCP client
session on the same server, so the traffic log, byte sizes and errors are those
of any MCP client — and repeats until the model answers in text. The first turn
of a conversation starts with an ``overview`` call the loop makes itself, so the
model always sees the engines, references and recent runs.

The answer is then checked for citations and ungrounded numbers. An answer whose
Sources line names a filter that no measurements call applied to the named run,
or that states numbers without a Sources line, is sent back to the model once
with that finding (a self-check recorded on the turn). An empty or cut-off reply
is asked for again once; a second one fails the turn instead of passing for an
answer.

State lives in memory for the server's lifetime (the transcript export is the
durable form). One turn runs at a time; a second request gets ``BUSY``. A turn
has an overall deadline (:data:`TURN_DEADLINE_S`) so a slow or looping model
cannot hold the assistant.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Final

import anyio

from bioimage_agent.domain.errors import BiaError, ErrorCode, ErrorPayload
from bioimage_agent.domain.ports import AgentProvider, ToolCaller
from bioimage_agent.domain.types import (
    AgentMessage,
    AgentToolUse,
    AssistantContext,
    AssistantMessageRequest,
    AssistantStatus,
    AssistantTurn,
    Conversation,
    TokenUsage,
    ToolCallCard,
    ToolCallOutcome,
    ToolDefinition,
)

from .citations import analyse_answer, lacks_sources, unmeasured_filter

__all__ = [
    "CLIENT_NAME",
    "MAX_CONVERSATIONS",
    "MAX_SELF_CHECKS",
    "MAX_TOOL_CALLS_PER_TURN",
    "SYSTEM_PROMPT",
    "TURN_DEADLINE_S",
    "Assistant",
    "system_prompt",
]

logger = logging.getLogger(__name__)

CLIENT_NAME: Final = "studio-assistant"
MAX_CONVERSATIONS: Final = 20
MAX_TOOL_CALLS_PER_TURN: Final = 20
MAX_SELF_CHECKS: Final = 1
TURN_DEADLINE_S: float = 600.0  # the whole turn: provider requests and tool calls together
_CUT_OFF: Final = frozenset({"length", "max_tokens"})
_CHECK: Final = "Check:"
_ANSWER_AGAIN: Final = (
    "Your last reply had no answer text{reason}. Answer now in text: one to three short sentences with the numbers "
    "from the tool results, ending with the Sources line."
)

SYSTEM_PROMPT: Final = """You are the assistant of Bioimage Agent Studio. You answer questions about microscopy \
images only with numbers returned by the Studio's tools in this conversation; never estimate or invent a number.

How to work:
- The conversation starts with an overview call the Studio makes for you (engines, accepted references and \
recent runs); its result is in the history.
- Never answer with a run taken from overview's recent_runs: their parameters are unknown to the user. For a \
question about an image, segment it (steps below). Use an existing run only when the user names its run_id, \
the Studio shows it, or an earlier turn of this conversation created or measured it.
- For a new image: inspect_image (choose the nuclear channel and keep the default z unless asked), then segment \
with its ref and channel only (segment has no filter or size argument). segment returns job_id and run_id. Then \
call job with action=wait and that job_id; repeat job wait while the state is queued or running. When it is \
succeeded call measurements with the run_id.
- Use only job_id and run_id values that a tool returned; never make one up.
- To count objects that satisfy a condition, call measurements with a filter such as "area_um2 > 30" (clauses \
<column> <op> <number> joined by and). The count is the result's "matched" field; "total" is all objects of the run.
- To revise a run (for example objects look over-split: try a larger diameter), call segment with the same ref and \
channel, parent_run set to the previous run_id and the changed parameter (diameter_px), wait for the job, then \
call measurements on the new run with the same filter. Numbers of one run never apply to another run.
- When a tool returns an error, read its recovery and follow it, or explain it to the user.

How to answer:
- Answer in one to three short sentences with the numbers from the tool results.
- Always end with one line exactly in this form:
Sources: run_id=<run_id>; filter=<filter used, or none>; manifest=bia://runs/<run_id>/manifest.json"""


def system_prompt(context: AssistantContext | None) -> str:
    """The system prompt plus what the Studio has open (when the question was asked with context)."""
    if context is None or (context.ref is None and context.run_id is None):
        return SYSTEM_PROMPT
    parts = []
    if context.ref:
        parts.append(f"image ref {context.ref}")
    if context.run_id:
        parts.append(f"run {context.run_id}")
    return f"{SYSTEM_PROMPT}\n\nThe Studio currently shows {' and '.join(parts)}."


def _now() -> datetime:
    return datetime.now(UTC)


def _parse(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        return text


def _add(a: TokenUsage, b: TokenUsage) -> TokenUsage:
    return TokenUsage(input_tokens=a.input_tokens + b.input_tokens, output_tokens=a.output_tokens + b.output_tokens)


@dataclass
class _State:
    conversation: Conversation
    history: list[AgentMessage] = field(default_factory=list)


class Assistant:
    """Conversations of the Studio's built-in assistant over one provider and one ToolCaller."""

    def __init__(self, provider: AgentProvider | None, *, hint: str | None) -> None:
        self._provider = provider
        self._hint = hint
        self._lock = threading.Lock()
        self._states: OrderedDict[str, _State] = OrderedDict()
        self._caller: ToolCaller | None = None
        self._tools: list[ToolDefinition] = []
        self._running: str | None = None

    # ------------------------------------------------------------------ wiring

    @property
    def provider(self) -> AgentProvider | None:
        return self._provider

    async def attach(self, caller: ToolCaller) -> None:
        """Connect the tool session; the tool definitions are the server's ``tools/list``."""
        tools = await caller.list_tools()
        with self._lock:
            self._caller, self._tools = caller, tools

    def detach(self) -> None:
        with self._lock:
            self._caller, self._tools = None, []

    def status(self) -> AssistantStatus:
        provider = self._provider
        with self._lock:
            connected, tools, busy = self._caller is not None, [t.name for t in self._tools], self._running is not None
        if provider is None:
            return AssistantStatus(configured=False, hint=self._hint, client=CLIENT_NAME, connected=False)
        return AssistantStatus(
            configured=True,
            provider=provider.name,
            model=provider.model,
            endpoint=provider.endpoint,
            local=provider.local,
            client=CLIENT_NAME,
            connected=connected,
            tools=tools,
            busy=busy,
        )

    # ------------------------------------------------------------------ conversations

    def _require_provider(self) -> AgentProvider:
        if self._provider is None:
            raise BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                "The assistant has no language model provider configured.",
                recovery=self._hint,
            )
        return self._provider

    def create(self) -> Conversation:
        provider = self._require_provider()
        conversation = Conversation(
            conversation_id=f"conv_{uuid.uuid4().hex[:12]}",
            created_at=_now(),
            provider=provider.name,
            model=provider.model,
            client=CLIENT_NAME,
            state="idle",
            cost_usd=0.0 if provider.local else None,
        )
        with self._lock:
            self._states[conversation.conversation_id] = _State(conversation)
            while len(self._states) > MAX_CONVERSATIONS:
                oldest = next(iter(self._states))
                if oldest == self._running:
                    break
                del self._states[oldest]
        return conversation.model_copy(deep=True)

    def _state(self, conversation_id: str) -> _State:
        state = self._states.get(conversation_id)
        if state is None:
            raise BiaError(
                ErrorCode.INVALID_ARGUMENT,
                f"Conversation {conversation_id!r} does not exist.",
                field="conversation_id",
                recovery="Start a new conversation; conversations are kept until the server restarts.",
            )
        return state

    def get(self, conversation_id: str) -> Conversation:
        with self._lock:
            return self._state(conversation_id).conversation.model_copy(deep=True)

    def begin_turn(self, conversation_id: str, request: AssistantMessageRequest) -> tuple[Conversation, str]:
        """Register the question; the caller then runs :meth:`run_turn` on the event loop."""
        self._require_provider()
        with self._lock:
            state = self._state(conversation_id)
            if self._caller is None:
                raise BiaError(
                    ErrorCode.MODEL_UNAVAILABLE,
                    "The assistant's MCP session is not connected.",
                    recovery="Restart the server; the session opens when the server starts.",
                )
            if self._running is not None:
                raise BiaError(
                    ErrorCode.BUSY,
                    "The assistant is answering another question.",
                    recovery="Wait for the current answer, then ask again.",
                    retry_after_s=5.0,
                )
            turn = AssistantTurn(
                turn_id=f"turn_{uuid.uuid4().hex[:8]}",
                question=request.text.strip(),
                context=request.context,
                asked_at=_now(),
                state="running",
            )
            state.conversation.turns.append(turn)
            state.conversation.state = "running"
            state.history.append(AgentMessage(role="user", text=turn.question))
            self._running = conversation_id
            return state.conversation.model_copy(deep=True), turn.turn_id

    async def run_turn(self, conversation_id: str, turn_id: str) -> None:
        """Run the tool loop of a registered turn until the model answers or fails. Never raises a BiaError."""
        try:
            with anyio.fail_after(TURN_DEADLINE_S):
                await self._loop(conversation_id, turn_id)
        except TimeoutError:
            error = BiaError(
                ErrorCode.MODEL_UNAVAILABLE,
                f"The assistant did not answer within {TURN_DEADLINE_S:.0f} s.",
                recovery="Ask a narrower question, or choose a faster model (BIA_AGENT_MODEL).",
            )
            self._fail(conversation_id, turn_id, error.payload())
        except BiaError as exc:
            self._fail(conversation_id, turn_id, exc.payload())
        except anyio.get_cancelled_exc_class():
            self._fail(conversation_id, turn_id, BiaError(ErrorCode.CANCELLED, "The server stopped.").payload())
            raise
        except Exception:
            logger.exception("assistant turn %s failed", turn_id)
            self._fail(conversation_id, turn_id, BiaError(ErrorCode.INTERNAL, "The assistant turn failed.").payload())
        finally:
            with self._lock:
                if self._running == conversation_id:
                    self._running = None
                state = self._states.get(conversation_id)
                if state is not None:
                    state.conversation.state = "idle"

    # ------------------------------------------------------------------ the loop

    def _turn(self, state: _State, turn_id: str) -> AssistantTurn:
        for turn in state.conversation.turns:
            if turn.turn_id == turn_id:
                return turn
        raise BiaError(ErrorCode.INTERNAL, f"Turn {turn_id} is missing.")

    async def _loop(self, conversation_id: str, turn_id: str) -> None:
        provider = self._require_provider()
        with self._lock:
            state = self._state(conversation_id)
            caller, tools = self._caller, list(self._tools)
            context = self._turn(state, turn_id).context
        if caller is None:
            raise BiaError(ErrorCode.MODEL_UNAVAILABLE, "The assistant's MCP session is not connected.")
        system = system_prompt(context)
        calls = 0
        asked_again = False
        with self._lock:
            first_turn = state.conversation.turns[0].turn_id == turn_id
        if first_turn:
            # Deterministic start: the model always sees the overview, whatever it would have called first.
            use = AgentToolUse(id=f"bia_overview_{uuid.uuid4().hex[:12]}", name="overview", arguments={})
            with self._lock:
                state.history.append(AgentMessage(role="assistant", tool_uses=[use]))
            calls += 1
            await self._call_tool(state, turn_id, caller, use)
        while True:
            with self._lock:
                history = list(state.history)
            reply = await provider.complete(system, history, tools)
            empty = not reply.tool_uses and not reply.text.strip()
            cut_off = not reply.tool_uses and reply.stop_reason in _CUT_OFF
            with self._lock:
                turn = self._turn(state, turn_id)
                turn.usage = _add(turn.usage, reply.usage)
                state.conversation.usage = _add(state.conversation.usage, reply.usage)
                if not empty:  # an assistant message without content is invalid in a provider history
                    state.history.append(AgentMessage(role="assistant", text=reply.text, tool_uses=reply.tool_uses))
            if empty or cut_off:
                if asked_again:
                    stop = f" (stop reason {reply.stop_reason})" if reply.stop_reason else ""
                    raise BiaError(
                        ErrorCode.MODEL_UNAVAILABLE,
                        f"The model returned no answer{stop}.",
                        recovery="Ask again, or choose a model with reliable tool calling (BIA_AGENT_MODEL).",
                    )
                asked_again = True
                reason = " (it was cut off at the length limit)" if cut_off else ""
                self._send_back(state, turn_id, _ANSWER_AGAIN.format(reason=reason))
                continue
            if not reply.tool_uses:
                check = self._self_check(state, turn_id, reply.text)
                if check is None:
                    self._answer(state, turn_id, reply.text)
                    return
                continue
            for use in reply.tool_uses:
                if calls >= MAX_TOOL_CALLS_PER_TURN:
                    raise BiaError(
                        ErrorCode.INTERNAL,
                        f"The assistant stopped after {MAX_TOOL_CALLS_PER_TURN} tool calls without an answer.",
                        recovery="Ask a narrower question or name the image and run.",
                    )
                calls += 1
                await self._call_tool(state, turn_id, caller, use)

    async def _call_tool(self, state: _State, turn_id: str, caller: ToolCaller, use: AgentToolUse) -> None:
        """One tool call: a card on the turn, the call through the MCP session, the result in the history."""
        with self._lock:
            turn = self._turn(state, turn_id)
            card = ToolCallCard(index=len(turn.tool_calls) + 1, tool=use.name, arguments=use.arguments, state="running")
            turn.tool_calls.append(card)
        outcome = await caller.call(use.name, use.arguments)
        self._finish_card(state, turn_id, card.index, outcome)
        with self._lock:
            state.history.append(
                AgentMessage(
                    role="tool", text=outcome.text, tool_use_id=use.id, tool_name=use.name, is_error=outcome.is_error
                )
            )

    def _send_back(self, state: _State, turn_id: str, note: str) -> None:
        """A note to the model before it answers again; recorded on the turn (``AssistantTurn.checks``)."""
        with self._lock:
            self._turn(state, turn_id).checks.append(note)
            state.history.append(AgentMessage(role="user", text=note))

    def _self_check(self, state: _State, turn_id: str, answer: str) -> str | None:
        """Send an answer back once when it cites a filter not applied to its run, or states numbers without Sources."""
        with self._lock:
            turn = self._turn(state, turn_id)
            if sum(1 for c in turn.checks if c.startswith(_CHECK)) >= MAX_SELF_CHECKS:
                return None
            all_calls = [card for t in state.conversation.turns for card in t.tool_calls]
            found = unmeasured_filter(answer, all_calls)
        if found is not None:
            run_id, value = found
            note = (
                f"{_CHECK} your answer cites filter={value} on {run_id}, but no measurements call applied that "
                f"filter to {run_id} in this conversation, so its numbers are not measured. Call measurements with "
                f"run_id={run_id} and that filter, then answer again with the numbers it returns."
            )
        elif lacks_sources(answer):
            note = (
                f"{_CHECK} your answer states numbers but has no Sources line. Answer again with the numbers from the "
                "tool results and end with the line: Sources: run_id=<run_id>; filter=<filter used, or none>; "
                "manifest=bia://runs/<run_id>/manifest.json"
            )
        else:
            return None
        self._send_back(state, turn_id, note)
        return note

    def _finish_card(self, state: _State, turn_id: str, index: int, outcome: ToolCallOutcome) -> None:
        with self._lock:
            turn = self._turn(state, turn_id)
            card = turn.tool_calls[index - 1]
            card.state = "error" if outcome.is_error else "ok"
            card.call_id = outcome.call_id
            card.request_bytes = outcome.request_bytes
            card.response_bytes = outcome.response_bytes
            card.latency_ms = outcome.latency_ms
            card.error = outcome.error
            card.result = _parse(outcome.text)

    def _answer(self, state: _State, turn_id: str, text: str) -> None:
        with self._lock:
            turn = self._turn(state, turn_id)
            answer = text.strip()
            all_calls = [card for t in state.conversation.turns for card in t.tool_calls]
            questions = [t.question for t in state.conversation.turns]
            citations, numbers = analyse_answer(
                answer, questions=questions, turn_calls=turn.tool_calls, all_calls=all_calls
            )
            turn.answer, turn.answered_at, turn.state = answer, _now(), "answered"
            turn.citations, turn.numbers = citations, numbers

    def _fail(self, conversation_id: str, turn_id: str, error: ErrorPayload) -> None:
        with self._lock:
            state = self._states.get(conversation_id)
            if state is None:
                return
            try:
                turn = self._turn(state, turn_id)
            except BiaError:
                return
            if turn.state != "running":
                return
            turn.state, turn.error, turn.answered_at = "failed", error, _now()
            for card in turn.tool_calls:
                if card.state == "running":
                    card.state = "error"
            # Every requested tool call needs a result (providers reject dangling tool uses), and the
            # model must see that the question ended so a follow-up starts cleanly.
            last = next((m for m in reversed(state.history) if m.role == "assistant"), None)
            if last is not None and last.tool_uses:
                answered = {m.tool_use_id for m in state.history if m.role == "tool"}
                for use in last.tool_uses:
                    if use.id not in answered:
                        state.history.append(
                            AgentMessage(
                                role="tool", text="Not executed.", tool_use_id=use.id, tool_name=use.name, is_error=True
                            )
                        )
            state.history.append(AgentMessage(role="assistant", text=f"(The previous request failed: {error.message})"))

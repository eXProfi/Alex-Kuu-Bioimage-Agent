"""Transcript export of an assistant conversation: the ``bia.transcript/1`` JSON receipt and its Markdown form.

Both are generated from the same :class:`Transcript`, so the Markdown table and
the JSON receipt always agree; the Markdown is the human-readable evidence,
the JSON the machine-checkable one (tool arguments, results, byte sizes, call
IDs of the MCP traffic log, citations and number grounding).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Final

from bioimage_agent.domain.types import (
    AssistantTurn,
    Conversation,
    ToolCallCard,
    Transcript,
    TranscriptProvider,
    TranscriptTotals,
)

__all__ = ["build_transcript", "render_markdown", "summarize_call"]

_ARGUMENT_CHARS: Final = 160


def build_transcript(
    conversation: Conversation, *, product: str, version: str, endpoint: str, local: bool
) -> Transcript:
    calls = [card for turn in conversation.turns for card in turn.tool_calls]
    return Transcript(
        conversation_id=conversation.conversation_id,
        created_at=conversation.created_at,
        exported_at=datetime.now(UTC),
        product=product,
        version=version,
        mcp_client=conversation.client,
        provider=TranscriptProvider(
            name=conversation.provider,
            model=conversation.model,
            endpoint=endpoint,
            local=local,
            cost_usd=conversation.cost_usd,
            input_tokens=conversation.usage.input_tokens,
            output_tokens=conversation.usage.output_tokens,
        ),
        turns=conversation.turns,
        totals=TranscriptTotals(
            turns=len(conversation.turns),
            tool_calls=len(calls),
            failed_calls=sum(1 for card in calls if card.state == "error"),
            request_bytes=sum(card.request_bytes for card in calls),
            response_bytes=sum(card.response_bytes for card in calls),
            ungrounded_numbers=sum(1 for turn in conversation.turns for n in turn.numbers if not n.grounded),
            uncited_numbers=sum(1 for turn in conversation.turns for n in turn.numbers if not n.cited),
            unmeasured_filters=sum(1 for turn in conversation.turns for c in turn.citations if not c.measured),
            self_checks=sum(len(turn.checks) for turn in conversation.turns),
        ),
    )


def summarize_call(card: ToolCallCard) -> str:
    """One line of what a tool result says (English evidence text)."""
    if card.error is not None:
        return f"{card.error.code.value}: {card.error.message}"
    result: Any = card.result
    if not isinstance(result, dict):
        return "" if result is None else str(result)[:_ARGUMENT_CHARS]
    if card.tool == "overview":
        return f"{len(result.get('recent_runs') or [])} recent runs; next: {result.get('next', '')}"
    if card.tool == "inspect_image":
        channels = ", ".join(str(c.get("name", i)) for i, c in enumerate(result.get("channels") or []))
        pixel = result.get("pixel_size") or {}
        dims = " × ".join(str(result.get(f"size_{axis}")) for axis in "tczyx")
        return f"tczyx {dims}; channels [{channels}]; pixel x {pixel.get('x')} µm"
    if card.tool == "segment":
        return f"job {result.get('job_id')}, run {result.get('run_id')}, {result.get('state')}"
    if card.tool == "job":
        objects = result.get("object_count")
        suffix = f", {objects} objects" if objects is not None else ""
        return f"{result.get('state')} (stage {result.get('stage')}), run {result.get('run_id')}{suffix}"
    if card.tool == "measurements":
        return (
            f"matched {result.get('matched')} of {result.get('total')} "
            f"(filter {result.get('filter') or 'none'}), run {result.get('run_id')}"
        )
    keys = ", ".join(list(result)[:6])
    return f"{{{keys}}}"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _arguments(card: ToolCallCard) -> str:
    text = json.dumps(card.arguments, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) <= _ARGUMENT_CHARS else text[: _ARGUMENT_CHARS - 1] + "…"


def _answer_markdown(turn: AssistantTurn) -> str:
    """The answer with ungrounded numbers marked ``[n?]`` and the other numbers of an uncited answer ``[n*]``."""
    text = turn.answer or ""
    for check in sorted(turn.numbers, key=lambda n: n.start, reverse=True):
        mark = "?" if not check.grounded else "" if check.cited else "*"
        if mark:
            text = f"{text[: check.start]}[{check.text}{mark}]{text[check.end :]}"
    return text


def _ts(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC") if value else "—"


def render_markdown(transcript: Transcript) -> str:
    p = transcript.provider
    cost = "not computed (paid API)" if p.cost_usd is None else f"{p.cost_usd:.2f} USD"
    t = transcript.totals
    lines = [
        f"# Assistant transcript {transcript.conversation_id}",
        "",
        f"- Schema: `{transcript.schema_}` (JSON receipt beside this file)",
        f"- Product: {transcript.product} {transcript.version}",
        f"- Started: {_ts(transcript.created_at)}; exported: {_ts(transcript.exported_at)}",
        f"- Provider: {p.name} · model `{p.model}` · {'local' if p.local else 'remote'} endpoint {p.endpoint}",
        f"- Cost: {cost}; tokens in {p.input_tokens}, out {p.output_tokens}",
        f"- MCP client: `{transcript.mcp_client}` (in-process session on the product MCP server)",
        f"- Totals: {t.turns} turns, {t.tool_calls} tool calls ({t.failed_calls} failed), "
        f"{t.request_bytes} request bytes, {t.response_bytes} response bytes, {t.ungrounded_numbers} ungrounded "
        f"numbers, {t.uncited_numbers} numbers in answers without a source, {t.unmeasured_filters} unmeasured "
        f"filters, {t.self_checks} self-checks",
    ]
    for number, turn in enumerate(transcript.turns, start=1):
        lines += ["", f"## Turn {number} — {_ts(turn.asked_at)}", "", f"**User:** {turn.question}"]
        if turn.context is not None and (turn.context.ref or turn.context.run_id):
            lines.append(f"Studio context: image `{turn.context.ref or '—'}`, run `{turn.context.run_id or '—'}`")
        if turn.tool_calls:
            lines += [
                "",
                "| # | Tool | Arguments | Result | Request B | Response B | Latency ms | Call ID |",
                "|---|---|---|---|---:|---:|---:|---|",
            ]
            for card in turn.tool_calls:
                lines.append(
                    f"| {card.index} | {card.tool} | `{_cell(_arguments(card))}` | {_cell(summarize_call(card))} | "
                    f"{card.request_bytes} | {card.response_bytes} | {card.latency_ms:.1f} | `{card.call_id or '—'}` |"
                )
        for check in turn.checks:
            lines += ["", f"Sent back to the model: {check}"]
        lines.append("")
        if turn.state == "answered":
            lines.append(f"**Agent:** {_answer_markdown(turn)}")
        elif turn.error is not None:
            recovery = f" Recovery: {turn.error.recovery}" if turn.error.recovery else ""
            lines.append(f"**Failed:** {turn.error.code.value}: {turn.error.message}{recovery}")
        else:
            lines.append("**Agent:** (still running when exported)")
        if turn.citations:
            cited = []
            for c in turn.citations:
                label = {"run": "run_id", "filter": "CSV filter", "manifest": "manifest"}[c.kind]
                value = f"`{c.filter}` on `{c.run_id}`" if c.kind == "filter" else f"`{c.uri}`"
                notes = ("" if c.in_text else " (not named in the answer)") + (
                    "" if c.measured else " (NOT MEASURED: no measurements call applied it to this run)"
                )
                cited.append(f"{label} {value}{notes}")
            lines += ["", "Citations: " + "; ".join(cited)]
        ungrounded = [
            f"{n.text} (from the question)" if n.in_question else n.text for n in turn.numbers if not n.grounded
        ]
        if turn.state == "answered" and any(not n.cited for n in turn.numbers):
            lines.append(
                "Sources: the answer cites no run or Sources line; the citations were inferred from the tool calls "
                "(numbers marked [n*])."
            )
        if turn.state == "answered":
            lines.append(
                "Ungrounded numbers: "
                + (", ".join(ungrounded) if ungrounded else "none")
                + f"; tokens in {turn.usage.input_tokens}, out {turn.usage.output_tokens}"
            )
    return "\n".join(lines) + "\n"

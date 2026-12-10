"""Traceability of an assistant answer: which runs and filters it cites, and which numbers no tool returned.

A number in the answer is *grounded* when a tool argument or a tool result of
the conversation contains the same value at the precision the answer shows
(``41.2`` matches ``41.237``; ``45%`` derived by the model from two counts does
not). A number only the user's question contains is not grounded: it is marked
``in_question`` (the user's number, not a measurement). The newest tool calls are
searched first, so the values an answer cites are never cut off by the bound.

An answer is *cited* when it names a run the tools returned, or when it carries a
``Sources:`` line and no run was used. Numbers of an uncited answer are marked
``cited=false``; the Studio marks them and the transcript counts them.

The ``Sources:`` line is checked as well: a filter it names must have been
applied by a measurements call on the run it names (``measured``), so a count
carried over from another run is not presented as measured.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Iterable, Iterator, Sequence
from typing import Any, Final

from bioimage_agent.domain.types import Citation, NumberCheck, ToolCallCard

__all__ = [
    "RUN_ID_PATTERN",
    "analyse_answer",
    "collect_numbers",
    "lacks_sources",
    "normalize_filter",
    "sources_line",
    "unmeasured_filter",
]

RUN_ID_PATTERN: Final = re.compile(r"\brun_\d{8}T\d{6}Z_[0-9a-f]{8}\b")
# Spans whose digits are identifiers, not quantities: run IDs, image references, URLs and bia:// URIs.
_IDENTIFIER = re.compile(r"\brun_\w+|\b(?:idr|zarr|file):\S+|\bhttps?://\S+|\bbia://\S+|\b[A-Za-z_]+\d+\w*")
_NUMBER = re.compile(r"(?<![\w.])[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w])|(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w])")
_MAX_VALUES: Final = 20_000
_RUN_TOOLS: Final = ("segment", "job", "measurements", "compare_runs")
_SOURCES = re.compile(r"^\W*sources\W*:(?P<body>.*)$", re.IGNORECASE | re.MULTILINE)
_SOURCE_FIELD = re.compile(r"(?P<key>run_id|filter|manifest)\s*=\s*(?P<value>[^;\n]*)", re.IGNORECASE)
_NO_FILTER: Final = frozenset({"", "none", "no filter", "n/a", "-"})


def normalize_filter(text: str) -> str:
    return re.sub(r"\s+", "", text).lower()


def sources_line(answer: str) -> dict[str, str]:
    """The fields of the answer's last ``Sources: run_id=…; filter=…; manifest=…`` line (empty when absent)."""
    matches = list(_SOURCES.finditer(answer))
    if not matches:
        return {}
    fields: dict[str, str] = {}
    for match in _SOURCE_FIELD.finditer(matches[-1].group("body")):
        fields[match.group("key").lower()] = match.group("value").strip().strip("`'\"").strip()
    return fields


def lacks_sources(answer: str) -> bool:
    """The answer states numbers but has no ``Sources:`` line."""
    return not sources_line(answer) and bool(_quantities(answer))


def _measured_filters(run_id: str, calls: Sequence[ToolCallCard]) -> list[str]:
    found: list[str] = []
    for card in calls:
        if card.tool != "measurements" or card.state != "ok" or card.arguments.get("run_id") != run_id:
            continue
        value = card.arguments.get("filter")
        if isinstance(value, str) and value.strip() and value.strip() not in found:
            found.append(value.strip())
    return found


def unmeasured_filter(answer: str, all_calls: Sequence[ToolCallCard]) -> tuple[str, str] | None:
    """``(run_id, filter)`` when the Sources line names a filter no measurements call applied to that run."""
    fields = sources_line(answer)
    run_id, value = fields.get("run_id", ""), fields.get("filter", "")
    if not RUN_ID_PATTERN.fullmatch(run_id) or value.lower() in _NO_FILTER:
        return None
    wanted = normalize_filter(value)
    if any(normalize_filter(f) == wanted for f in _measured_filters(run_id, all_calls)):
        return None
    return run_id, value


def _parse_number(text: str) -> float:
    return float(text.replace(",", ""))


def _decimals(text: str) -> int:
    return len(text.split(".", 1)[1]) if "." in text else 0


def _walk(value: Any) -> Iterator[float]:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        if math.isfinite(value):
            yield float(value)
    elif isinstance(value, str):
        for match in _NUMBER.finditer(value):
            yield _parse_number(match.group())
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from _walk(item)


def collect_numbers(sources: Iterable[Any]) -> list[float]:
    """Every number in the given texts and JSON values, in order, up to a bound (give the newest first)."""
    values: list[float] = []
    for source in sources:
        for value in _walk(source):
            values.append(value)
            if len(values) >= _MAX_VALUES:
                return values
    return values


def _grounded(text: str, known: Sequence[float]) -> bool:
    x = _parse_number(text)
    tolerance = 0.5 * 10 ** (-_decimals(text)) + 1e-9
    return any(abs(v - x) <= tolerance for v in known)


def _quantities(answer: str) -> list[re.Match[str]]:
    """Numbers of the answer that are quantities (not digits of run IDs, references or URIs)."""
    skipped = [m.span() for m in _IDENTIFIER.finditer(answer)]
    return [m for m in _NUMBER.finditer(answer) if not any(a <= m.start() < b for a, b in skipped)]


def _number_checks(answer: str, known: Sequence[float], asked: Sequence[float], *, cited: bool) -> list[NumberCheck]:
    checks: list[NumberCheck] = []
    for match in _quantities(answer):
        grounded = _grounded(match.group(), known)
        checks.append(
            NumberCheck(
                text=match.group(),
                start=match.start(),
                end=match.end(),
                grounded=grounded,
                in_question=not grounded and _grounded(match.group(), asked),
                cited=cited,
            )
        )
    return checks


def _result_runs(card: ToolCallCard) -> list[str]:
    found: list[str] = []
    for source in (card.arguments, card.result):
        text = source if isinstance(source, str) else json.dumps(source, ensure_ascii=False)
        found.extend(RUN_ID_PATTERN.findall(text))
    return found


def analyse_answer(
    answer: str,
    *,
    questions: Sequence[str],
    turn_calls: Sequence[ToolCallCard],
    all_calls: Sequence[ToolCallCard],
) -> tuple[list[Citation], list[NumberCheck]]:
    """Citations of the answer (runs, CSV filters, manifests) and the grounding of each number in it.

    ``turn_calls`` are the calls of the answered turn, ``all_calls`` those of the
    whole conversation (a follow-up may cite a run found earlier).
    """
    known_runs: list[str] = []
    for card in all_calls:
        for run_id in _result_runs(card):
            if run_id not in known_runs:
                known_runs.append(run_id)
    mentioned = [r for r in dict.fromkeys(RUN_ID_PATTERN.findall(answer)) if r in known_runs]
    cited = list(mentioned)
    if not cited:
        # The answer names no run: cite the run its numbers came from, flagged as not named in the text.
        for card in reversed(turn_calls):
            if card.state == "ok" and card.tool in _RUN_TOOLS:
                runs = _result_runs(card)
                if runs:
                    cited = [runs[-1] if card.tool != "measurements" else str(card.arguments.get("run_id", runs[-1]))]
                    break

    normalized_answer = normalize_filter(answer)
    unmeasured = unmeasured_filter(answer, all_calls)
    named_filter = sources_line(answer).get("filter", "")
    citations: list[Citation] = []
    for run_id in cited:
        in_text = run_id in mentioned
        citations.append(Citation(kind="run", run_id=run_id, uri=f"bia://runs/{run_id}/overlay.png", in_text=in_text))
        filters = _measured_filters(run_id, turn_calls)
        # A follow-up may cite a filter an earlier turn measured on this run: the chip still opens it.
        filters += [
            f
            for f in _measured_filters(run_id, all_calls)
            if normalize_filter(f) == normalize_filter(named_filter) and f not in filters
        ]
        for value in filters:
            citations.append(
                Citation(
                    kind="filter",
                    run_id=run_id,
                    filter=value,
                    uri=f"bia://runs/{run_id}/measurements.csv",
                    in_text=normalize_filter(value) in normalized_answer,
                )
            )
        if unmeasured is not None and unmeasured[0] == run_id:
            citations.append(
                Citation(
                    kind="filter",
                    run_id=run_id,
                    filter=unmeasured[1],
                    uri=f"bia://runs/{run_id}/measurements.csv",
                    in_text=True,
                    measured=False,
                )
            )
        citations.append(
            Citation(kind="manifest", run_id=run_id, uri=f"bia://runs/{run_id}/manifest.json", in_text=in_text)
        )

    # The answer cites a source when it names a run the tools returned, or has a Sources line and used no run.
    is_cited = bool(mentioned) or (not cited and bool(sources_line(answer)))
    newest_first = [*turn_calls, *(c for c in reversed(all_calls) if not any(c is t for t in turn_calls))]
    known = collect_numbers(value for c in newest_first for value in (c.arguments, c.result))
    asked = collect_numbers(questions)
    return citations, _number_checks(answer, known, asked, cited=is_cited)

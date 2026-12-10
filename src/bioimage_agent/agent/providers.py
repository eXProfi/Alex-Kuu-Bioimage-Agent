"""Language model providers of the built-in assistant (``AgentProvider`` port).

* :class:`OllamaProvider` — a local Ollama server (``/api/chat`` with ``tools``);
  free, the default proof provider.
* :class:`AnthropicProvider` — the Anthropic Messages API with tool use. The key
  comes from ``Settings.anthropic_api_key`` (``ANTHROPIC_API_KEY``) and is used
  only in the request header: it never enters messages, errors, logs or the
  run store. Paid calls need the owner's approval; the product never calls it
  on its own.

Both translate the provider-neutral :class:`AgentMessage` history and the tool
definitions copied from the MCP ``tools/list`` catalog to their wire format.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Sequence
from ipaddress import ip_address
from typing import Any, Final
from urllib.parse import urlsplit

import httpx2

from bioimage_agent.domain.errors import BiaError, ErrorCode
from bioimage_agent.domain.ports import AgentProvider
from bioimage_agent.domain.types import (
    AgentMessage,
    AgentProviderName,
    AgentReply,
    AgentToolUse,
    TokenUsage,
    ToolDefinition,
)
from bioimage_agent.settings import Settings

__all__ = [
    "ANTHROPIC_URL",
    "ANTHROPIC_VERSION",
    "AnthropicProvider",
    "OllamaProvider",
    "build_provider",
    "configuration_hint",
]

logger = logging.getLogger(__name__)

ANTHROPIC_URL: Final = "https://api.anthropic.com"
ANTHROPIC_VERSION: Final = "2023-06-01"
ANTHROPIC_MAX_TOKENS: Final = 2048
OLLAMA_CONTEXT_TOKENS: Final = 32768
OLLAMA_MAX_TOKENS: Final = 1024  # a runaway generation ends instead of hitting the timeout
REQUEST_TIMEOUT_S: Final = 300.0
_CONNECT_TIMEOUT_S: Final = 10.0
_INVALID_REPLY_RECOVERY: Final = (
    "The model produced a reply the provider could not use; ask again, or choose a model with reliable tool "
    "calling (BIA_AGENT_MODEL)."
)


def configuration_hint(settings: Settings) -> str | None:
    """What is missing for the assistant to run, or ``None`` when a provider is fully configured."""
    if settings.agent_provider is None:
        return (
            "Set BIA_AGENT_PROVIDER=ollama (local, free) or anthropic and BIA_AGENT_MODEL, "
            "then restart the server; monitoring panels work without it."
        )
    if not settings.agent_model:
        example = "qwen2.5:3b" if settings.agent_provider == "ollama" else "the Claude model ID"
        return f"Set BIA_AGENT_MODEL (for example {example}) and restart the server."
    if settings.agent_provider == "anthropic" and settings.anthropic_api_key is None:
        return "Set ANTHROPIC_API_KEY for the anthropic provider (paid API; needs the owner's approval)."
    return None


def build_provider(settings: Settings, *, transport: httpx2.AsyncBaseTransport | None = None) -> AgentProvider | None:
    """The configured provider, or ``None`` when ``configuration_hint`` reports something missing."""
    if configuration_hint(settings) is not None or settings.agent_model is None:
        return None
    if settings.agent_provider == "ollama":
        return OllamaProvider(settings.agent_model, settings.agent_ollama_url, transport=transport)
    assert settings.anthropic_api_key is not None  # checked by configuration_hint
    return AnthropicProvider(settings.agent_model, settings.anthropic_api_key.get_secret_value(), transport=transport)


def _is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def _unavailable(provider: str, message: str, recovery: str) -> BiaError:
    return BiaError(ErrorCode.MODEL_UNAVAILABLE, f"{provider}: {message}", recovery=recovery)


def _arguments(value: Any) -> dict[str, Any]:
    """Tool arguments as a dict; some models send them as a JSON string."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


class OllamaProvider:
    """Ollama ``/api/chat`` (non-streaming) with function tools; temperature 0 and a fixed seed."""

    def __init__(self, model: str, base_url: str, *, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        self._model = model
        self._base = base_url.rstrip("/")
        self._transport = transport

    @property
    def name(self) -> AgentProviderName:
        return "ollama"

    @property
    def model(self) -> str:
        return self._model

    @property
    def endpoint(self) -> str:
        return self._base

    @property
    def local(self) -> bool:
        return _is_loopback(self._base)

    def request_body(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> dict[str, Any]:
        wire: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for message in messages:
            if message.role == "tool":
                wire.append({"role": "tool", "content": message.text, "tool_name": message.tool_name or ""})
            elif message.role == "assistant":
                entry: dict[str, Any] = {"role": "assistant", "content": message.text}
                if message.tool_uses:
                    entry["tool_calls"] = [
                        {"function": {"name": use.name, "arguments": use.arguments}} for use in message.tool_uses
                    ]
                wire.append(entry)
            else:
                wire.append({"role": "user", "content": message.text})
        return {
            "model": self._model,
            "stream": False,
            "messages": wire,
            "tools": [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
                }
                for t in tools
            ],
            "options": {
                "temperature": 0,
                "seed": 0,
                "num_ctx": OLLAMA_CONTEXT_TOKENS,
                "num_predict": OLLAMA_MAX_TOKENS,
            },
        }

    @staticmethod
    def parse_reply(data: dict[str, Any]) -> AgentReply:
        message = data.get("message") or {}
        uses: list[AgentToolUse] = []
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            name = function.get("name")
            if not isinstance(name, str) or not name:
                continue
            # Older Ollama versions send no ID; a unique one keeps results of different steps apart.
            given = call.get("id")
            call_id = given if isinstance(given, str) and given else f"call_{uuid.uuid4().hex[:12]}"
            uses.append(AgentToolUse(id=call_id, name=name, arguments=_arguments(function.get("arguments"))))
        usage = TokenUsage(
            input_tokens=int(data.get("prompt_eval_count") or 0), output_tokens=int(data.get("eval_count") or 0)
        )
        text = message.get("content") if isinstance(message.get("content"), str) else ""
        return AgentReply(text=text or "", tool_uses=uses, usage=usage, stop_reason=data.get("done_reason"))

    async def complete(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> AgentReply:
        body = self.request_body(system, messages, tools)
        recovery = f"Start Ollama (ollama serve) at {self._base} and pull the model: ollama pull {self._model}."
        timeout = httpx2.Timeout(REQUEST_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S)
        try:
            async with httpx2.AsyncClient(transport=self._transport, timeout=timeout, trust_env=False) as http:
                response = await http.post(f"{self._base}/api/chat", json=body)
        except httpx2.HTTPError as exc:
            raise _unavailable("Ollama", f"{self._base} did not answer ({type(exc).__name__}).", recovery) from None
        if response.status_code != 200:
            detail = _error_text(response)
            if response.status_code != 404:
                # Ollama runs and has the model, but could not use the reply (e.g. a malformed tool call).
                recovery = _INVALID_REPLY_RECOVERY
            raise _unavailable("Ollama", f"HTTP {response.status_code}: {detail}", recovery)
        try:
            data = response.json()
        except ValueError:
            raise _unavailable("Ollama", "the reply was not JSON.", _INVALID_REPLY_RECOVERY) from None
        return self.parse_reply(data)


def _error_text(response: httpx2.Response) -> str:
    """A short provider error message from the body (never the request headers)."""
    try:
        data = response.json()
    except ValueError:
        return response.reason_phrase or "error"
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        kind, message = error.get("type"), error.get("message")
        return f"{kind}: {message}" if kind else str(message)
    return str(error or data)[:300]


class AnthropicProvider:
    """Anthropic Messages API (``POST /v1/messages``) with tool use."""

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str = ANTHROPIC_URL,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._model = model
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._transport = transport

    def __repr__(self) -> str:  # never show the key
        return f"AnthropicProvider(model={self._model!r})"

    @property
    def name(self) -> AgentProviderName:
        return "anthropic"

    @property
    def model(self) -> str:
        return self._model

    @property
    def endpoint(self) -> str:
        return self._base

    @property
    def local(self) -> bool:
        return False

    def request_body(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> dict[str, Any]:
        wire: list[dict[str, Any]] = []
        for message in messages:
            if message.role == "tool":
                block = {
                    "type": "tool_result",
                    "tool_use_id": message.tool_use_id or "",
                    "content": message.text,
                    "is_error": message.is_error,
                }
                previous = wire[-1] if wire else None
                # Results of one assistant turn travel together in the next user message.
                if previous is not None and previous["role"] == "user" and isinstance(previous["content"], list):
                    previous["content"].append(block)
                else:
                    wire.append({"role": "user", "content": [block]})
            elif message.role == "assistant":
                content: list[dict[str, Any]] = []
                if message.text:
                    content.append({"type": "text", "text": message.text})
                content.extend(
                    {"type": "tool_use", "id": use.id, "name": use.name, "input": use.arguments}
                    for use in message.tool_uses
                )
                if content:  # the API rejects an assistant message without content
                    wire.append({"role": "assistant", "content": content})
            else:
                previous = wire[-1] if wire else None
                if previous is not None and previous["role"] == "user":
                    # Consecutive user messages (results, then a note to the model) travel as one message.
                    if isinstance(previous["content"], str):
                        previous["content"] = [{"type": "text", "text": previous["content"]}]
                    previous["content"].append({"type": "text", "text": message.text})
                else:
                    wire.append({"role": "user", "content": message.text})
        return {
            "model": self._model,
            "max_tokens": ANTHROPIC_MAX_TOKENS,
            "temperature": 0,
            "system": system,
            "messages": wire,
            "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools],
        }

    @staticmethod
    def parse_reply(data: dict[str, Any]) -> AgentReply:
        texts: list[str] = []
        uses: list[AgentToolUse] = []
        for block in data.get("content") or []:
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                texts.append(block["text"])
            elif block.get("type") == "tool_use" and isinstance(block.get("name"), str):
                uses.append(
                    AgentToolUse(
                        id=str(block.get("id") or ""), name=block["name"], arguments=_arguments(block.get("input"))
                    )
                )
        usage = data.get("usage") or {}
        return AgentReply(
            text="\n".join(texts),
            tool_uses=uses,
            usage=TokenUsage(
                input_tokens=int(usage.get("input_tokens") or 0), output_tokens=int(usage.get("output_tokens") or 0)
            ),
            stop_reason=data.get("stop_reason"),
        )

    async def complete(
        self, system: str, messages: Sequence[AgentMessage], tools: Sequence[ToolDefinition]
    ) -> AgentReply:
        body = self.request_body(system, messages, tools)
        headers = {"x-api-key": self._key, "anthropic-version": ANTHROPIC_VERSION, "content-type": "application/json"}
        recovery = "Check ANTHROPIC_API_KEY, BIA_AGENT_MODEL and the account's usage limits."
        timeout = httpx2.Timeout(REQUEST_TIMEOUT_S, connect=_CONNECT_TIMEOUT_S)
        try:
            async with httpx2.AsyncClient(transport=self._transport, timeout=timeout) as http:
                response = await http.post(f"{self._base}/v1/messages", json=body, headers=headers)
        except httpx2.HTTPError as exc:
            raise _unavailable("Anthropic", f"the API did not answer ({type(exc).__name__}).", recovery) from None
        if response.status_code != 200:
            raise _unavailable("Anthropic", f"HTTP {response.status_code}: {_error_text(response)}", recovery)
        try:
            data = response.json()
        except ValueError:
            raise _unavailable("Anthropic", "the reply was not JSON.", recovery) from None
        return self.parse_reply(data)

"""Built-in assistant of the Studio (task_0009): providers, the tool-calling loop, citations and transcripts.

* :func:`build_provider` — the ``AgentProvider`` chosen by ``BIA_AGENT_PROVIDER``
  and ``BIA_AGENT_MODEL`` (Ollama or Anthropic), or ``None`` with a hint.
* :class:`Assistant` — conversations; its tools are the product MCP tools,
  called through a ``ToolCaller`` session the HTTP interface attaches.
* :func:`build_transcript` / :func:`render_markdown` — ``bia.transcript/1`` export.
"""

from .citations import analyse_answer, lacks_sources, sources_line, unmeasured_filter
from .conversation import CLIENT_NAME, SYSTEM_PROMPT, Assistant, system_prompt
from .providers import AnthropicProvider, OllamaProvider, build_provider, configuration_hint
from .transcript import build_transcript, render_markdown, summarize_call

__all__ = [
    "CLIENT_NAME",
    "SYSTEM_PROMPT",
    "AnthropicProvider",
    "Assistant",
    "OllamaProvider",
    "analyse_answer",
    "build_provider",
    "build_transcript",
    "configuration_hint",
    "lacks_sources",
    "render_markdown",
    "sources_line",
    "summarize_call",
    "system_prompt",
    "unmeasured_filter",
]

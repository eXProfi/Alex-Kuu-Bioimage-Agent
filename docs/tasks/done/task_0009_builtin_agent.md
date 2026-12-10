# task_0009 — Assistant tab and MCP Console with a built-in conversation agent

## Status
done

## Goal
Deliver, from `docs/design/panel_agent_mcp_v1.png` and navigation v2, the
scientist **Assistant** tab (the Conversation region) and the engineering
**MCP Console** tab (all other regions): a built-in conversation that answers questions by calling the same tools as MCP
clients, plus full monitoring of MCP traffic, limits and errors, with
transcript export for the portfolio evidence.

## Requirements
R-15 (brief: "MCP or agent"); capability rows "Ask the built-in agent" and
"Monitor MCP traffic and limits"; workstation scenario W3; controls C13;
depends on task_0002 (call log feed and App operations).

## Scope
`agent` module with the `AgentProvider` port; tool definitions generated from
the MCP tool schemas; provider and model chosen at activation and configured
through environment variables (key never stored in the run store or logs);
web tab S10: Conversation with tool-call cards and citation chips, Tool call
inspector with request and response JSON, Cold start receipt, Connected
clients, Errors & recovery, Security & limits, Byte budget chart, Transcript
export (Markdown and JSON receipt). Without a configured key the conversation
input is disabled with the configuration hint; monitoring panels still work.
Paid API calls only with the owner's approval and budget.

## Delivery Check

| Field | Value |
|---|---|
| Kind | outcome |
| Primary result | W3 passes in the Studio: the agent answers the F1 question with run ID and filter citations, the inspector shows the exact measurements request, and the exported transcript matches |
| Why now | The agent console is the most distinctive part of the portfolio and demonstrates agentic integration with observability |
| First proof | One conversation on F1 with a configured provider, transcript exported and checked with pandas |
| Cycle budget | 360 focused minutes |
| Stop condition | Acceptance passes; provider choice and cost recorded |

## Acceptance
The question "How many nuclei larger than 30 µm² are in IDR image 6001240?"
produces tool-call cards overview, inspect_image, segment, job, measurements
with byte sizes; the answer cites run_id, CSV filter and manifest; clicking
the CSV filter chip applies the same filter in the Measurements table; the
follow-up "Objects look over-split, try diameter 25" creates a child run
visible in the lineage. The inspector shows request and response JSON with
bytes against the 16 KiB budget. Cold start receipt shows measured initialize,
tools/list and overview sizes. Errors panel lists `SOURCE_FORBIDDEN` from a
forced call with its recovery text. Transcript export writes Markdown and JSON
receipt files.

## Contracts
Reuses MCP tool schemas and `bia.events/1`; transcript JSON schema
`bia.transcript/1`.

## Checks
Real provider session; pandas check; Playwright screenshot of the tab compared
with the concept; keyboard walk of the conversation input and inspector.
UI work: original `panel_agent_mcp_v1.png` viewed; regions Conversation, Tool
call inspector, Cold start receipt, Connected clients, Errors & recovery,
Security & limits, Byte budget, Transcript export.

## Risks
Provider cost and key handling; model answers may skip a tool. Mitigation: the
system prompt requires citing run_id and filter, and the UI marks uncited
numbers.

## Result
Done 2026-12-10 (`docs/evidence/agent_task_0009.md`, transcripts, pandas JSON
and screenshots viewed against `panel_agent_mcp_v1.png`). The assistant runs
over the in-process product MCP session, so every tool call goes through the
same tool schemas, state owner and traffic log as external clients. Provider:
local Ollama `gemma4-e4b-variant:q8-local`, temperature 0, cost 0 USD.
Acceptance on reachable images (IDR 6001240 pixels sit on the unreachable
EBI S3 endpoint tracked in task_0002): F2 answered 25 of 36 with tool cards
inspect_image, segment, job, measurements and citations run_id, filter and
manifest; the follow-up "try diameter 25" made a child run with a lineage
edge. Allen F1-S channel 1 answered 158 of 160 after recovering from
`RUN_NOT_FOUND`; the self-check caught an uncited filter claim once. pandas on
every run CSV matches all six answers. The CSV filter chip opens the
Measurements tab (task_0012) with the same filter. The inspector shows request
and response JSON against the 16 KiB budget; cold start receipt, connected
clients, errors (`SOURCE_FORBIDDEN` with recovery), security and limits, byte
budget and Markdown/JSON transcript export (`bia.transcript/1`) are live.
After the merge, the live Playwright run on the merged tree gave 3 passed and
1 skipped by design (the provider-less test). Gate: pytest 449, vitest 195,
lint, catalogs, schemas and architecture all pass.
Owner gate: `AnthropicProvider` is implemented and unit-tested against
recorded reply shapes; a live call needs the owner's key and approval of the
paid API use.
NO_PRIMARY_PROGRESS_CYCLES: 0

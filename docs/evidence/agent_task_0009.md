# Built-in assistant and MCP Console evidence — task_0009

Recorded on 2026-12-10. The setup:

- a live `bia serve` on port 8820 with its own `BIA_HOME` (F2 written by `bia demo-data`);
- the production web build (`pnpm --dir web build`);
- installed Chrome (`BIA_E2E_CHANNEL=chrome`);
- a local Ollama 0.40.21 server.

Every number below was read from a real run, the REST API or the MCP traffic log. Nothing is mocked. Only the Python unit tests script the language model (see "Tests").

## Provider and model choice (cost 0)

| Item | Value |
|---|---|
| Provider | `ollama` (`BIA_AGENT_PROVIDER=ollama`), endpoint `http://127.0.0.1:11434`, local |
| Model | `gemma4-e4b-variant:q8-local` (`BIA_AGENT_MODEL`): gemma4 family, 7.5 B parameters, Q8_0 GGUF, llama.cpp runner. The local tag of this community variant of Gemma 4 E4B was neutralised for publication in this file, the transcripts and the screenshots |
| Decoding | temperature 0, seed 0, `num_ctx` 32768, `num_predict` 1024 |
| Cost | **0 USD**: the model runs locally. The transcript records `cost_usd: 0.0` and the token counts. |
| Rejected | `qwen2.5:3b` (also installed). It chained tools wrongly: it invented a `job_id`, passed a filter to `segment`, and one generation ran into the 300 s read timeout. The 1024-token `num_predict` cap and the prompt rules "segment has no filter argument" and "use only IDs a tool returned" came out of these runs. |
| Anthropic | `AnthropicProvider` (Messages API tool use, key from `ANTHROPIC_API_KEY`) is implemented and unit-tested against recorded reply shapes only. **It was never called live; this is an owner gate.** A live check needs the owner's key and approval of the paid call: `BIA_AGENT_PROVIDER=anthropic BIA_AGENT_MODEL=<model> ANTHROPIC_API_KEY=… bia serve`. |

## W3 — F2 (`file:demo/f2_synthetic.ome.tif`)

The REST conversation `conv_8f1415386301` was asked through `/api/assistant/...`, the same path the Studio uses.

- Question: "How many nuclei larger than 30 µm² are in file:demo/f2_synthetic.ome.tif?"
  - Tool calls: `inspect_image`, `segment {ref, channel 0}`, `job wait` ×3 (each `job wait` returns after at most 30 s), `measurements {run_id, filter "area_um2 > 30"}`.
  - Answer: "There are 25 nuclei larger than 30 µm² … The total number of segmented objects in this run was 36. Sources: run_id=run_20261210T122633Z_8118af11; filter=area_um2 > 30; manifest=bia://runs/run_20261210T122633Z_8118af11/manifest.json".
- Follow-up: "Objects look over-split, try diameter 25"
  - Tool calls: `segment {diameter_px 25, parent_run run_20261210T122633Z_8118af11}` → `run_20261210T122757Z_040ca2eb`, then `job wait` and `measurements` with the same filter.
  - Answer: 25 of 36.
  - Lineage edge: `run_20261210T122633Z_8118af11 → run_20261210T122757Z_040ca2eb`, `edit_source` `parameters`, change "diameter_px 11.8881→25".

The parent's diameter was estimated automatically (11.9 px). Cellpose at 25 px finds the same 36 nuclei on this synthetic image.

## W3 — Allen F1-S OME-Zarr, channel 1

Image: `zarr:https://allencell.s3.amazonaws.com/aics/nuc-morph-dataset/hipsc_fov_nuclei_timelapse_dataset/hipsc_fov_nuclei_timelapse_data_used_for_analysis/pcna_dna_dye_fov_timelapse_dataset/20230414_01/raw.ome.zarr`.

The conversation is `conv_b55e7d14b104`.

- Question: "How many nuclei larger than 30 µm² are in <ref> (channel 1)?"
  - The model inspected the image and segmented channel 1 (`Spy650`, the DNA dye) at t 0, middle z 75, level 0 (0.145 µm/px). Cellpose estimated the diameter at 65 px.
  - It called `measurements` while the job was still running and received `RUN_NOT_FOUND` twice, with the recovery "Call overview for recent run IDs.".
  - It recovered: it called `overview`, checked `job status`, waited until `succeeded`, then measured.
  - Answer: **158 of 160** objects with `area_um2 > 30`, citing `run_20261210T122820Z_d69f6c2b`.
- Follow-up: "Objects look over-split, try diameter 25"
  - The child run `run_20261210T123046Z_22cafaed` has `parent_run` set to the run above. Lineage change: "diameter_px 64.9903→25".
  - The model's first answer named `filter=area_um2 > 30` on the child before any measurements call on it. The **self-check** sent that answer back once. The note is recorded in the transcript ("Self-check sent to the model: …").
  - The model then called `measurements` and answered **3 of 10**.
  - At level 0 a 25 px diameter is about a third of these nuclei (≈ 65 px), so Cellpose finds only 10 objects. The instruction suits images near 0.5 µm/px, not this one. The numbers are what the run measured.

## Check with pandas on the run CSVs

`agent_task_0009_pandas.json` has one row per answered turn. Each row recounts `measurements.csv` with `len(df)` and `(df.area_um2 > 30).sum()`. All six turns agree with the tool result and the answer:

| Conversation | Run | Parent | Tool matched/total | pandas matched/total |
|---|---|---|---|---|
| `conv_8f1415386301` (F2) | `run_20261210T122633Z_8118af11` | — | 25 / 36 | 25 / 36 |
| `conv_8f1415386301` (F2) | `run_20261210T122757Z_040ca2eb` | `…8118af11` | 25 / 36 | 25 / 36 |
| `conv_b55e7d14b104` (Allen) | `run_20261210T122820Z_d69f6c2b` | — | 158 / 160 | 158 / 160 |
| `conv_b55e7d14b104` (Allen) | `run_20261210T123046Z_22cafaed` | `…d69f6c2b` | 3 / 10 | 3 / 10 |
| `conv_67d6eca2d659` (F2, Studio e2e) | `run_20261210T123338Z_fe8aadc1` | — | 25 / 36 | 25 / 36 |
| `conv_67d6eca2d659` (F2, Studio e2e) | `run_20261210T123405Z_5b6986a1` | `…fe8aadc1` | 25 / 36 | 25 / 36 |

## Transcript export (`bia.transcript/1`)

Each conversation was exported as Markdown and as a JSON receipt:

- `agent_task_0009_conv_8f1415386301.md` / `.json`: F2 REST.
- `agent_task_0009_conv_b55e7d14b104.md` / `.json`: Allen REST. It has 14 tool calls, 2 of them failed (`RUN_NOT_FOUND`), and 1 self-check.
- `agent_task_0009_conv_67d6eca2d659.md` / `.json`: the conversation driven in the Studio by Playwright.

All three JSON receipts validate against `schemas/transcript.schema.json` (jsonschema Draft 2020-12). In all three, `uncited_numbers` = 0 and `unmeasured_filters` = 0.

Each tool row carries the call ID of the server's MCP traffic log, together with the request bytes, response bytes and latency.

## Forced SOURCE_FORBIDDEN

`agent_task_0009_source_forbidden.json`: a real MCP client (clientInfo `bia-forced-check`, streamable HTTP `/mcp`) called `inspect_image {"ref": "zarr:https://example.org/a.zarr"}`.

- The result was `isError: true` with `SOURCE_FORBIDDEN`.
- The recovery text was "Use idr:<image id>, a zarr: URL on an allow-listed host, or file:<path> inside the data root.".
- The recorded call carries `error_message` and `recovery`.

The Errors & recovery panel lists this row with that recovery text, next to the two `RUN_NOT_FOUND` rows from the Allen conversation (`agent_task_0009_mcp_console_full.png`).

## Playwright (Chrome, 1920 × 1080)

`web/e2e/assistant.spec.ts` was run with `BIA_URL=http://127.0.0.1:8820 BIA_E2E_CHANNEL=chrome`. Result: **1 passed (1.2 min)**. The second test skips by design on a server that has a provider.

It asks both questions in the Studio:

- Enter in the question input sends the question.
- Cards: `inspect_image`, `segment`, `job`, `measurements`, then `segment`, `job`, `measurements`.
- The follow-up `segment` has `parent_run` = the first run and `diameter_px` 25.
- The child chip shows the child run, and `/api/runs/{child}/lineage` has the edge.
- The CSV filter chip switches to Images, and the "Filter objects" input holds `area_um2 > 30`.
- Inspect on the measurements card selects the MCP Console tab. The inspector shows `"measurements"` in the request, `"matched": ` in the decoded response, and "/ 16,384 budget".
- The Cold start receipt (`tools/list`), Connected clients (`studio-assistant`), Errors & recovery, Security & limits (allow-list), Byte budget chart and Transcript export links are all present.
- Keyboard walk: the conversation's Tab stops include "Question for the assistant" and "Send question". The inspector's include "Call to inspect", "Request JSON" and "Response JSON".
- axe-core finds no serious or critical WCAG 2.1 A/AA violations on either tab.

A second server on port 8821 without `BIA_AGENT_PROVIDER` gave **1 passed**:

- The input is `aria-disabled`. The conversation shows the hint "Set BIA_AGENT_PROVIDER=ollama …".
- Typing and Enter send nothing.
- axe finds nothing on the tab.
- The MCP Console still measures the cold start and shows limits and the inspector.

Screenshots:

- `agent_task_0009_assistant.png`: first answer.
- `agent_task_0009_assistant_follow_up.png`: follow-up with the child chip.
- `agent_task_0009_mcp_console.png`: the 1080 px viewport.
- `agent_task_0009_mcp_console_full.png`: the whole tab.
- `agent_task_0009_no_provider.png`.
- `agent_task_0009_mcp_console_no_provider.png`.

### Region-by-region comparison with `docs/design/panel_agent_mcp_v1.png`

| Concept region | Delivered | Differences |
|---|---|---|
| Conversation (Assistant tab, navigation v2) | User/Agent messages with times; numbered tool-call cards with a state icon, summary, bytes and an expand chevron; the answer card with the overlay thumbnail and `run_id` / `CSV filter` / `manifest` chips; the child-run chip; the input with a Send button. | The right column holds Session (provider, model, cost, tokens, MCP client, tools) and Context instead of the inspector, which per navigation v2 is in the MCP Console. Stage chips inside a running `job wait` card are not shown: each card is one MCP call, and progress is in the job result. |
| Tool call inspector | Call selector; Request/Response JSON with line numbers (tool result text decoded and labelled as such); bytes against the 16,384 budget with a meter; a latency chip; "Same App operation as CLI". | The JSON shows the whole JSON-RPC message, not only arguments and result, because those are the bytes counted. |
| Cold start receipt | initialize / tools/list / overview with bytes and budget meters; tool chips; resource templates; protocol, server, client and time. | Measured live from a fresh in-process session (`bia-cold-start`). |
| Connected clients | Client, transport, access, session ID, last call, calls, last seen. | Only sessions that are actually open are listed. |
| Errors & recovery | Code, condition, recovery, tool · client, calls, last. | Rows come from the traffic log, not a static catalogue. |
| Security & limits | Allow-listed hosts, data root, runs dir, max download, queue, HTTP bind and token, byte budgets. | — |
| Byte budget per response | Bars for the last 40 calls with a dashed 16 KB budget line. | — |
| Transcript export | Markdown and JSON receipt buttons for the current conversation. | — |

## Tests

- `tests/product/test_agent.py` (26 tests) uses a real App, the real MCP server and the in-process session, with a scripted model. It covers:
  - cards equal the call log;
  - pandas count = answer;
  - child run and lineage;
  - the self-check;
  - `SOURCE_FORBIDDEN` recovery;
  - `BUSY`;
  - provider failure;
  - the cold start receipt;
  - transcript schema validation;
  - the REST routes;
  - no provider → 503 with the hint.
- Recorded Ollama and Anthropic reply bodies go over `httpx2.MockTransport`. The tests check that the key appears only in the `x-api-key` header, and never in `repr`, the settings dump or errors.
- `web/src/lib/assistant.test.ts` covers answer segmentation, card summaries, budgets, error rows and decoded MCP JSON.

## Verifier round 1: fixes and re-runs (2026-12-10)

All runs below used `bia serve` from this worktree with `BIA_AGENT_PROVIDER=ollama`,
`BIA_AGENT_MODEL=gemma4-e4b-variant:q8-local` and the Studio in installed Chrome (Playwright).

- **Overview first.** The loop now calls `overview` itself at the start of a conversation (card 1), so the
  card list no longer depends on the model. `e2e/assistant.spec.ts` on a fresh server passed with turn 1
  `overview, inspect_image, segment, job, measurements` and turn 2 `segment, job, measurements` (child run,
  lineage, CSV filter chip, Inspect, axe on both tabs). Transcript: `agent_task_0009_conv_612fadb325fa.json`
  / `.md`; screenshots `agent_task_0009_assistant.png`, `agent_task_0009_assistant_follow_up.png`,
  `agent_task_0009_mcp_console.png`, `agent_task_0009_mcp_console_full.png`. Every card's call ID and byte
  sizes equal the MCP call log (0 mismatches), and pandas on `measurements.csv` gives 25 of 36.
- **Uncited answers.** An answer that states numbers without a Sources line is sent back once. Of three
  forced runs ("skip the Sources line"), the self-check fired in two and the model then cited the run; in
  the third the model cited it at once. If a model still does not cite, its numbers are `cited: false`, shown with a dotted mark and the label "no source cited", plus a
  note that the sources were inferred; uncited chips carry "not named in the answer" in their accessible
  name. Transcript totals: `ungrounded_numbers` and `uncited_numbers`. Older transcripts in this folder were
  exported before this change and carry only `uncited_numbers`, which then counted ungrounded numbers.
- **The user's numbers.** A number only the question holds is no longer grounded. Asked "I believe the
  mean nucleus area is 47.3 µm² and 68% pass", the answer's `47.3` is marked "only in your question, not
  in a tool result" and the model-derived `69.44` "not found in any tool result"
  (`agent_task_0009_question_numbers.png`); the measured mean 49.59 is grounded.
- **Follow-up filter chip.** A follow-up answered without tool calls, whose Sources line names the filter an
  earlier turn measured, now gets the CSV filter chip (`in_text`, `measured`).
- **Blank question.** `{"text": "   "}` → `422 INVALID_ARGUMENT` (field `text`); no turn is stored.
- **Empty or cut-off replies** are asked for again once and then fail the turn with `MODEL_UNAVAILABLE`;
  empty assistant messages never enter the history (the Anthropic wire form stays valid). Covered by tests
  only: the model did not return an empty reply in these runs.
- **MCP Console.** With the Console open, an HTTP client made 4 `overview` calls: Calls and Last seen
  followed the server within one refresh (≤ 1 s). Three cellpose jobs posted over REST: the Queue row showed
  1 running / 2 queued, then 1 / 1, then 1 / 0, in step with `/api/status` and the top bar. The budget chart
  uses the UI language's unit (KB / КБ), "Last N calls" counts the bars shown, the axis runs 0–20 in steps
  of 4, and a `resources/read` (an 80,012 B overlay) is drawn neutral with "no wire budget for resource
  reads" in the inspector.

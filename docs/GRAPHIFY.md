# Project graph coverage and freshness

Graphify is a derived navigation/impact aid, not authority or a replacement for
canonical requirements, source and tests. [TOOLS](TOOLS.md) selects live tools;
use an available suitable fresh current-project Codebase Memory index when it
already answers the question. Do not create a second mutable project truth store
or rebuild a working index merely to populate another tool.

## Project decision before extraction

The reviewed upstream package is `graphifyy`; its CLI commands are `graphify`
and `graphify-mcp`. The reviewed version is in `.graphify-version`; runtime
identity is separate from an MCP SDK version reported in `serverInfo`.
Do not substitute a similarly named package. Setup is optional and explicit
under [HOST_ADAPTERS](HOST_ADAPTERS.md), never automatic bootstrap/hooks.

Before extraction, fill the specification's corpus roots, explicit exclusions,
local/shared artifact policy, freshness owner, build/refresh commands and
verification. For semantic extraction also record the approved backend/model,
transferred data and environment/secret injection. Review `.graphifyignore` for
the real stack and data classification: generated/build/dependency trees,
credentials, environment/config secrets, private datasets, tool caches, provider
sessions, browser traces and recovery/trash are normally outside the corpus.
Ignored graph output may itself reveal source names/content/relationships;
never assume it is publishable. Shared graphs need explicit provenance, privacy,
refresh ownership and size policy.

## Coverage is not a boolean

| State | What it establishes and what remains open |
|---|---|
| `missing` / `not_ready` | No useful extraction for this question; read canonical files directly. |
| `code_only` | Supported local AST relationships; prose requirements, PDFs, images and unsupported languages remain outside coverage. |
| `semantic` | Approved extracted corpus only, with backend/provenance and source freshness verified. |
| `stale` | Relevant inputs changed after extraction or identity/provenance is uncertain; exact current source wins. |
| `not_applicable` | This bounded lookup has no relationship/impact question. |

Check `graphify-out/graph.json`, project identity, extraction provenance and the
affected source/requirements. Modification times alone are weak if copied or
restored files can preserve them; compare known revision/content identities when
available. A successful code refresh cannot prove semantic documents current.
A graph from another repository never supplies current-project coverage.

For architecture/requirements decomposition, cross-module diagnosis, shared
contract changes or change impact, state the relationship question, make a
bounded query when useful, and inspect the exact returned source and consumers.
Each distinct question may justify a query; there is no request-wide query quota.
Reuse unchanged evidence and stop once answered. Do not dump the whole graph,
call stats ceremonially, or repair the graph before a feasible real product
attempt when bounded source/caller inspection already answers the question.

## Real query and refresh protocol

Discover actual schemas. Tools commonly include `query_graph`, `get_node`,
`get_neighbors`, `shortest_path`, `god_nodes` and `graph_stats`. Use explicit
`project_path` where supported and bound depth, node/result count or output
budget. Verify returned path identity. Inspect text as well as `isError`:
`Error executing query_graph: ...` is failure even when the flag is false.
An error or empty result with missing coverage is not evidence of absence.

For the reviewed CLI, confirm the installed version's `--help` before using
these examples. Authorized local code extraction/refresh can use:

```text
graphify extract . --code-only
graphify update .
```

Code-only extraction needs no LLM but does not understand the technical
assignment. Documentation-first projects can remain `not_ready` and use exact
source. An approved semantic command may use:

```text
graphify extract . --backend <approved-backend> --model <approved-model>
```

That command can transmit selected corpus content. Missing approval/backend is
not permission to upload. For relevant changed semantic inputs, repeat the
approved incremental extraction; use `graphify check-update .` only when the
installed CLI advertises it. Keep semantic inputs stale if they cannot refresh.

Bounded CLI examples, only if present in the installed help:

```text
graphify query "where is authorization enforced?" --budget 2000
graphify path "RequestHandler" "AuditLog"
graphify affected "UserRepository" --depth 2
```

After indexed structural/contract edits, refresh affected inputs and repeat the
relevant impact query when useful. Confirm exact current source/tests before
acceptance. Query success proves only the queried graph, never runtime behavior.

## Failure and lifecycle boundaries

Missing/wrong CLI: record the real identity and use bounded source fallback;
install only in an explicitly requested setup. MCP connected but failing:
inspect project selection/graph readiness once; a working CLI fallback is not
successful MCP use. Stale graph: refresh only when it serves an unresolved
question; otherwise inspect current exact files. Wrong corpus/privacy decision:
stop that extraction and continue safe independent work. Contradictory source:
source/tests win; preserve the discrepancy if it is a reusable tool limitation.

Do not enable watchers, repository hooks, URL ingestion, live database
introspection, HTTP transports or global cross-project graphs implicitly. Do not
run `graphify codex install`, `graphify cursor install`, `graphify claude install` or generic agent-install
commands over this repository's owned instructions. Tool setup must preserve
unrelated host processes/configuration. Bound bulky graph output before optional
[Headroom](HEADROOM_MCP.md). When coverage is unavailable, state the material
limit and use `rg`, scoped symbol/caller reads and native package checks. Retry
only for a changed cause; fallback remains useful evidence but is not graph
coverage. Development graph MCP never replaces product initialize/list/call.

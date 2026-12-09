# Optional supervised API-worker backend

Native English workers are the default under [SUBAGENTS](SUBAGENTS.md). This
inactive optional DeepSeek backend preserves full-v8's real implementation; it
does not replace the lead, product engine/state or mandatory product MCP. A
native local-delegation grant never by itself authorizes source disclosure to
another provider, paid calls, remote storage or arbitrary parallelism.

## Identity and explicit setup

The reviewed customized `deepseek-mcp` wheel is **0.8.3**, Python **3.12+**, MIT.
The [bundle README](../tools/deepseek-worker/README.md) records provenance and
exact preservation/adaptation. `manifest.json` verifies wheel, dependency lock
and launcher before setup. Wheel/license are unchanged. One inert absolute-path
export comment was normalized in the lock; dependency pins/hashes are unchanged.
The launcher now preserves operator settings and defaults state to the project.
The similarly named public package/upstream need not contain this customized
build. Model names in it are artifact behavior, not current availability claims.

Default inspection is offline, needs no SDK and writes no runtime/config:

```powershell
python scripts/setup_deepseek_worker.py
```

Only during an explicitly authorized setup, using existing Python 3.12+ and uv:

```powershell
python scripts/setup_deepseek_worker.py --install --emit-config --probe
```

`--install` creates a versioned environment under `.agent/deepseek/tools/` and
installs hash-locked dependencies. It may download them; add `--offline` to
require cached distributions. No Python/runtime manager is installed. No
tokenizer assets are distributed or downloaded by this helper; exact provider
token accounting needs the artifact's real tokenizer assets as a separate
explicit prerequisite. A missing asset remains an open gate.

`--emit-config` writes `.agent/deepseek/connection.toml` with `enabled = false`.
It is an inactive Codex `config.toml`-format fragment, not an automatically
loaded connection; see [HOST_ADAPTERS](HOST_ADAPTERS.md#claude-code) for Claude Code.
Inspect it and explicitly configure only the chosen host using its native
format/permissions. No user/global configuration, active profile, main model,
auth setting, unrelated server or hook is changed. Custom fragments are
preserved. `--upgrade-worker --emit-config` changes only reviewed managed runtime
fields with backup and concurrent-content checks; custom commands/import roots
are not silently migrated. `--check` verifies an existing local runtime only.

`--probe` uses real initialize/list and local `deepseek_workflow_plan` status
with an explicitly empty API key and isolated temporary data/session DB. It
uses only verified installed runtime/launcher paths and an isolated Python
environment; editable fragment commands, argv, cwd and import overrides cannot
redirect it. The fragment itself is preserved.
This proves transport/catalog/planner, not credentials, generation, provider model,
billing, tokenizer readiness or actual API acceptance. No provider request is
made. [HOST_ADAPTERS](HOST_ADAPTERS.md) describes explicit optional host wiring.

Keep credentials in approved environment/OS injection, never argv, packet,
logs or fragments. Explicitly empty `DEEPSEEK_API_KEY` disables OS-credential
fallback. The artifact recognizes `DEEPSEEK_BASE_URL`, `DEEPSEEK_MODEL`,
`DEEPSEEK_ADVISOR_MODEL`, `DEEPSEEK_WORKER_REASONING_EFFORT`,
`DEEPSEEK_MAX_INFLIGHT`, `DEEPSEEK_DATA_DIR`, `DEEPSEEK_SESSION_DB` and
`DEEPSEEK_SESSION_NAMESPACE`. Inspect real schemas on upgrades. Adapters default
durable state under `.agent/deepseek/data`; preserve explicit approved data and
namespace settings. A local ignored DB can contain source/attempt history and
is neither public nor curated project knowledge.

## Frozen English packets

The lead owns latest intent, accepted design/interaction, canonical contracts,
trusted checks, integration and final proof. Give the worker one bounded
English task, exact allowed files and read-only snapshots rather than broad
shell/filesystem/Git tools or full chat. Freeze versions/hashes, permissions,
owner/lifetime rules, fixtures and actual acceptance. No alternate bus/store,
copied schema, demo engine or unsolicited shared-file change is allowed.

Use the existing task's Execution Packet in [task template](templates/task.md)
and explicit checks JSON. Executor selects `deepseek` or historical alias
`deepseek-flash`; this label does not force the API model. Exact file arrays
have no globs. The builder rejects traversal, absolute/ADS/reserved Windows
aliases, case overlaps, excluded credential paths, symlink/junction components,
non-UTF-8 and excessive snapshots. Exact bytes/hashes, CRLF and explicit absence
for new files are retained. It does not scan the repository or upload by default.
Snapshot content follows the pinned SDK's 160,000-Unicode-character per-file and
aggregate limit, excludes NUL and is never truncated. Instructions/test argv
follow its 4,000-character string bound. These wire limits are separate from
model context and completion-token settings.

```text
python scripts/deepseek_task.py --project PROJECT --task TASK.md --checks CHECKS.json --output .agent/deepseek/packet
```

Default mode creates a new `request.json` output directory and prints metadata
without source. Existing output is not overwritten. Inspect source payload and
destination before an authorized API run. `--max-output-tokens` retains the
operator's explicit total completion cap. This artifact defaults to **131,072**,
accepts **128–393,216**, including reasoning in that total. Context accounting
is separate. These artifact bounds are not provider pricing/availability claims
or limits on native workers. Adapters preserve explicit model/reasoning values;
the wheel validates them. Do not silently coerce low/none into high or replace a
required model. Historical package defaults are flash/high for implementation
and v4-pro for advice; they do not select project policy. Inspect actual settings
and provider response in any separately authorized live run.

## Real candidate checks and reviewed application

Supported checks use supplied read-only snapshots and fixed argv:

```json
{"test_commands":[["python","-m","unittest","discover","-s","checks","-p","test_decoder.py"]],"verification":{"kind":"python-unittest","timeout_seconds":30}}
```

```json
{"test_commands":[["cargo","test","--offline","--manifest-path","checks/Cargo.toml","--lib"]],"verification":{"kind":"cargo-test","timeout_seconds":120}}
```

Profiles permit one to three commands and 1–180 seconds each. Python selects
one exact test file; Cargo is offline/manifest-scoped with an optional safe
filter. Shells, arbitrary executables, Python `-c`, Cargo `run` and model-selected
argv are rejected. The backend materializes only snapshots in a disposable
candidate, checks Python syntax, runs approved tests, rejects empty/skipped
success, bounds output and checks exact test/manifest/postimage integrity after
execution. API secrets and Python injection variables are excluded from the
curated child environment. This is candidate isolation, not an OS sandbox:
generated code runs as the caller; Cargo offline does not sandbox test code.

For unsupported checks/docs, use
`{"test_commands":[],"verification":null,"verification_reason":"concrete lead-check reason"}`.
The compatibility client retains `LEAD_VERIFICATION_REQUIRED` and exits **3**
for an unverified proposal, never PASS. Do not create a fake framework/dependency
to fit a profile. Missing cached Cargo dependencies return unavailable, not pass.

Only an explicitly authorized API run adds `--run --worker-python ABSOLUTE_PYTHON`
to packet preparation. The interpreter must contain this reviewed SDK. Verified
packets use the wheel's stdio task client; unverified packets use
`scripts/deepseek_unverified_client.py`. Both retain full result/diff and never
apply automatically. Provider errors/unknown-billing interruptions are not blind
retry opportunities. Durable session/revision/attempt state survives restart;
automatic/manual local repairs share the initial-plus-two-repairs budget.

Require `status: proposed` and actual `verification.status: passed` for a
verified candidate. Inspect exact argv, exits, timeout/truncation/output,
base/postimage hashes, task/session/revision, changed scope and unresolved items.
Model prose is not check evidence. A proposal, compile or candidate PASS does
not establish assembled product/UI/MCP acceptance.

Use the runtime interpreter for dry-run, then an authorized application:

```text
PYTHON scripts/deepseek_apply.py --request REQUEST.json --result RESULT.json --project PROJECT
PYTHON scripts/deepseek_apply.py --request REQUEST.json --result RESULT.json --project PROJECT --apply
```

The helper validates canonical request/result, proposed status, allowed scope,
context/base/postimage hashes and safe paths before writes. Apply rechecks
context and uses per-file atomic replacements. It is not a multi-file
transaction: a filesystem error can leave earlier writes applied, reported with
the partial result. The lead reviews current hashes/diff, preserves unrelated
work, integrates shared wiring sequentially and proves the real consumer,
product MCP and due security/data/UI gates. Reuse unchanged candidate evidence.

## Capacity and honest proof limits

The local planner reports reservations, file conflicts, dependencies, namespace
and runtime budget. It does not grant authority or prove semantic independence.
Validate named waves using `scripts/validate_worker_packets.py --wave W1`;
use disjoint writers and one integration owner. Shared lockfiles, migrations
and mutable build/test resources serialize. Available slots do not authorize
filling them, raising account limits or recursive delegation. Host/team limits
still apply. Provider prompt caching, local artifacts and Headroom are distinct;
configured caps do not prove savings or actual current quota.

Core pure-Python helper tests need no SDK. SDK tests live in
`tests/optional_deepseek/` without `__init__.py`, separate from default core
discovery. Run them explicitly with a reviewed Python 3.12+ worker environment:

```text
PYTHON -m unittest discover -s tests/optional_deepseek -v
```

They exercise real patch/candidate execution and local upgrade/preservation
boundaries offline. Provider-generation acceptance is a separate authorized
gate; offline tests or local MCP calls never prove a successful remote run.

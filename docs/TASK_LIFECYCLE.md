# One task, one card

Each task has one stable `task_XXXX` ID and one Markdown card. Keep
`planned/`, `active/`, `done/` and `rolled_back/` directories even when empty.
The filename starts with its ID; `## Status` agrees with its directory.
Blocked work stays in `active/` with status `blocked` and an actionable cause.

Move the card physically at a transition; never leave copies. Update status,
requirement/checkpoint links and paths, then synchronize the generated index:

```powershell
python scripts/validate_tasks.py --sync-index
python scripts/validate_tasks.py
python scripts/validate_tasks.py --delivery-ready
```

The index derives from cards, not a second backlog. The validator checks
identity, required sections, folder/status and index alignment; it cannot prove
acceptance. `--delivery-ready` requires an active filled card and Delivery Check. Complete the
[template](templates/task.md) before activation; active/done cards cannot retain
`TBD` or angle-bracket placeholders. Done needs actual results and due
[DoD](DoD.md) proof.

Quick route: one clear local edit with no new public contract, dependency,
permission, format/parser, concurrency behavior or substantial unresolved risk.
Change, verify the affected boundary and report; no extra card/state ceremony.
If scope expands, use the full route: read requirements, map IDs, activate a
ready card, deliver the real slice, prove it and move it to completion.

Before implementation, every core workflow needs a planned outcome with its
inputs, role, module boundaries, user interaction and acceptance. Implementation
details that depend on later decisions can be refined at activation. The latest user priority outranks
numeric task order. Preserve deferred requirement IDs and blockers with cause,
input/environment, attempts, owner, next action and retry signal. Active handoff
state points to the card; it does not duplicate the backlog.

The clean template contains **exactly two planned seeds** and empty
active/done/rolled_back folders. Maintainer work and donor product histories do
not become tasks of a future product. The first seed carries
`Design task: specification` and can be activated to prepare the design from
the brief. It is non-product work. Map the completed spec to detailed outcome
cards, including later modules and user-facing formats. The implementation seed
carries `Design task: implementation` and requires the ready handoff.
Run `python scripts/validate_tasks.py --spec-ready` to check it directly.
For the opting-in v1 template, ordinary lifecycle validation also checks the
handoff for active or completed implementation; existing non-adopting
projects retain their lifecycle. Structural checks do not judge design quality.

## Activation and completion contracts

Before a full task is activated, fill Delivery Check `Kind`, `Why now` and
`Stop condition`. Product work also fills `Primary result`, `First proof` and
positive-minute `Cycle budget`; an `unblock` task fills `Unblocks` with the
downstream runnable task, missing guarantee and why no smaller path suffices.
Kinds are `outcome`, `unblock`, `hardening`, `release`, `experiment` and
`non-product`. Non-product states why no runtime is affected; maintenance does
not exempt behavior changes. The validator checks declared structure and
decisions, not priority, causal truth or evidence quality. Planned outlines and
older done history without new optional sections need no retroactive expansion.

Move the same card and update status/index/links at each transition. Check for
destination collisions; never overwrite another task or reset unrelated work.
In-scope corrections stay in the current task. After actual acceptance, record
commands/results/artifacts, move the card to `done/` and synchronize links/index
in one completion batch. `review` is not a routine waiting room. No unsolicited
human approval or user-run test gate is required for verified local work.

An affected product task cannot be done while its indispensable native
entrypoint, user result, product MCP or visual/quality check is unproved. Mark
the card blocked in `active/` with cause, owner, attempts and retry signal when
external access is indispensable. `not run` can describe an optional/later gate;
it cannot satisfy a current required one. Missing feasible agent access to
inspect the UI/result/logs belongs in the slice rather than a standing request
for the user to perform technical verification.

## Conditional learning and delegated packets

Use [HYPOTHESIS_CHECK](HYPOTHESIS_CHECK.md) when a consequential unverified
assumption can change the next decision. `Kind: experiment` requires the table;
ordinary known work does not. Freeze the learning criterion and protocol, not a
desired positive outcome. An experiment can finish with supported, rejected or
predefined permitted inconclusive evidence plus a final action/scope impact.
Missing measurements is not accepted learning. An unimplemented feature cannot
finish merely because its experiment did. Explicit requirements remain binding;
retained product operations still require the normal user/MCP/runtime path.

When using workers, declare exact Execution Packet arrays in the existing card
under [SUBAGENTS](SUBAGENTS.md). One owner integrates shared schemas, wiring,
dependencies and combined acceptance. Lead work is serial; a named wave needs
real independence, completed dependencies, scoped authority and available
capacity. The read-only validator catches declared overlaps/dependencies; it
cannot infer semantic independence, dispatch a worker or grant permission:

```powershell
python scripts/validate_worker_packets.py
python scripts/validate_worker_packets.py --wave W1
```

Do not add a second schedule/registry. Synchronize lifecycle/index changes at
integration and preserve all history. Use [AGENT_WORKFLOWS](AGENT_WORKFLOWS.md)
for read/proof reuse, process ownership, recovery and batching.

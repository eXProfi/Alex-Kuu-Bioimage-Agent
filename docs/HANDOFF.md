# Fresh handoff without replaying history

One ignored active state file is `.agent/state.json`. One sealed snapshot is
`.agent/handoff.json` plus generated `.agent/HANDOFF.md`. Cross-machine transfer
requires explicitly carrying the package and work files. Do not include secrets,
full transcripts, giant logs or private paths outside the project.

At meaningful phase boundaries, after large output and before costly work,
check native context metrics when the host exposes them. The script cannot read
hidden host context. Pass measured usage/window values to `handoff.py status`
only if available; no supplied examples or compression statistics are measured
usage. With no metrics, preserve state at completed slices and respond to real
context warnings. Do not lower model/worker limits or impose token caps.

`python scripts/check_context_budget.py` can audit the static project-owned
instruction closure when routing/policy changes. It reports characters/lines
and follows supported native imports; it cannot measure hidden host history,
tool-schema tokens, provider caches or live context. Optional explicit review
limits are not model limits. An over-budget static report calls for routing
review, never deletion of protected requirements to make a number pass.

```powershell
python scripts/handoff.py init
python scripts/handoff.py seal
python scripts/handoff.py verify
```

Initialize only when state is absent. Fill latest intent/clarifications,
authorization scope, protected constraints, active task, completed/remaining
work, next action, blockers, decisions and evidence. Record commands/results and
dependency files. Watch canonical contracts, changed code, fixtures and local
artifacts supporting conclusions, including untracked content.

Seal validates state/paths and stores SHA-256 for watched/evidence files, state
digest, timestamps and available Git HEAD/status/diff fingerprints. It does not
commit, stash, checkout or run a stored command. Changed/deleted files, state or
Git fingerprints make the package stale. Hashes prove freshness, not trust.

Before handoff, finish the atomic write, inspect the diff, preserve open checks
and owned active processes, then seal. Report the absolute HANDOFF path and next
safe action without falsely closing the original task or inventing a new-chat
API. Never stop another person's process.

An open [clean-desk](../.agents/skills/oleksii-clean-desk/SKILL.md) run belongs
to the handoff. Record it with the skill's `handoff --note` and name its run ID
in the state, so the next agent resumes the same scratch directory instead of
starting a second one. Scratch lives outside the project and is not carried to
another machine: move what the next step needs into the project first.

After compaction/new chat: latest applicable user request → AGENTS → state and
handoff → verify → actual diff/contracts/files → next authorized action. A new
status question or clarification normally steers the current task. A summary
does not revive completed work or replace chronological user intent.

When stale, inspect only changed affected areas, invalidate their evidence and
reseal current state. A stale snapshot does not revoke existing authorization;
it also cannot grant new authority. Inspect current external state before
replaying destructive/paid effects. `verify` never executes `next_action`.

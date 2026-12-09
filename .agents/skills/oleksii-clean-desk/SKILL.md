---
name: oleksii-clean-desk
description: Keep the project free of agent debris. Use before the first write of any file-producing task and before the final answer - audit leftovers from earlier agents, keep temporary files in a task-owned scratch directory outside the project, check what appeared during the task, clean up, and move a leftover that may not be deleted into the project's `_trash/` folder. Also for handoff, interrupted work, project intake and workspace hygiene.
---

# Clean Desk

After a task the project should look as it did before, plus the deliverables.
Folders such as `tmp2`, `.build-work` or `audit-final` pile up because each
agent picks its own name and does not tidy, and the next agent can no longer
tell debris from someone's unfinished work. This skill gives every task one
disposable directory outside the project, a record of who owns it, and a check
before delivery.

Apply the cycle to one task in the local working copy. Reading and advice need
no run; `audit` is enough when an overview helps. The bundled script needs
Python 3.9+ and only the standard library.

## Before the first write

1. Read the task and the project instructions. Fix the exact project root, the
   expected deliverables and their permanent paths. In a Git project run
   `git --no-optional-locks status --short`. Treat changes that already exist
   as the user's or another session's work.
2. Run `status`. When you continue an explicitly handed-off task, match its
   description, ID and note against the current request and call
   `resume --run ID`. For a new task call `start --task "short description"`.
   One task, one run. Each parallel agent with an independent task gets its own.
3. Read the JSON. Keep `run`, `owner` and `scratch` until the task ends.
   `audit.candidates` lists paths that look like leftovers, with reasons.
   `previous` lists earlier registered runs and `sweep` reports the cleanup of
   closed ones. `truncated: true` means the overview is partial. Pass the owner
   token only to this command. Keep secrets out of task names and notes.
4. Triage the findings under "Leftovers from earlier agents". Triage is not a
   project of its own: handle what is evident and name the rest in the report.

## During the task

- Put everything disposable under the absolute `scratch` path you were given:
  probe scripts, logs, screenshots, trial exports, downloaded copies and
  intermediate builds. Hand that path to a tool as its output or temporary
  directory. Do not create your own `tmp`, `work`, `audit`, `evidence` or dated
  folders in the project or beside it.
- Sources, unique data, user-facing results and test fixtures live at their
  permanent project paths. Move a result that was born in `scratch` to its
  agreed place and open it from there before cleanup. Make sure nothing
  permanent refers to `scratch`.
- Build caches that are reused across tasks (`.venv`, `target`,
  `node_modules`, `graphify-out`) stay in their usual ignored locations, and
  active handoff state stays in `.agent/`. Those are tool state, not scratch.
  Run one-off Python checks with `-B` so they leave no `__pycache__`.
- Run a tool with a fixed output path in a temporary copy when the task allows
  it. When it must write into the project, note the exact path and remove it
  yourself before delivery.
- Tell a worker its directory in the packet. Wait for processes and workers
  that still write to `scratch` before you close the run.

## Before the final answer

1. Run `check --run ID`. `desk.new_entries` lists everything that appeared near
   the project root during the task. Each item is a named deliverable or an
   intended change, another open run's file (compare with `status`), or your
   own leftover to remove now. `audit.candidates` lists the suspicious names
   that remain. The check looks two levels deep; use `git status` below that.
2. Make sure the result opens from its permanent place.
3. Close the run in one of these ways.
   - **The result is ready.** `finish --run ID --owner TOKEN` verifies the
     inventory of the scratch directory and deletes it. Expect
     `state: cleaned` and an empty or explainable `desk.new_entries`. `absent`
     on a repeat after a successful cleanup is normal; otherwise check the ID
     and the root.
   - **The work is handed off or paused.** Keep what the next step needs and
     call `handoff --run ID --owner TOKEN --note "What is done, where the
     result is, what to check next"`. The next agent receives a new token
     through `resume`.
   - **Cleanup is deferred.** When the disposable files are ready to go and
     nothing writes to them any more, `seal --run ID --owner TOKEN` records the
     inventory, and the next `start` or `resume` verifies it and removes the
     directory. Do the same checks before `seal` as before `finish`.
4. Tell the user what was deleted, what was moved to `_trash/` and what was
   left in place, with the reason.

When a command reports a mismatch or denied access, keep what remains, show the
path, state and reason, fix the cause and repeat the normal closing step. Broad
deletion patterns, cleaning the whole repository and manual recursive walks are
out of bounds here.

## Leftovers from earlier agents

Sources are `audit.candidates`, `previous`, `git status` and anything you notice
while working. For each path go down this list and stop at the first match.

1. **Someone's work in progress.** The path belongs to an open run in `status`,
   to a parallel agent or to the user's unfinished work. Leave it. Age does not
   prove that a run was abandoned.
2. **Still needed.** Code, the build, documents or a task card refer to it, or
   it is a result nobody moved. Move it to its permanent place, or leave it and
   name it in the report.
3. **Provably disposable, and deletion is allowed.** Its origin is established
   (a run record, a command, a known tool) or it is a cache that can be
   regenerated, and the host and project rules permit deletion. Delete the
   exact path.
4. **An evident leftover that you may not delete.** A host or project rule
   forbids it, the owner is unknown, or you lack permission to delete. Do not
   leave it in place: `trash --reason "why" PATH...` renames it to
   `_trash/<time>-<id>/files/<original path>` in the project root and writes
   `manifest.json`. The move is reversible.
5. **It cannot even be moved.** A process holds the file, Git tracks it, it is
   a link, or it lies outside the project. Leave it and name the exact path
   with the reason.

When you are not sure that something is a leftover at all rather than the
user's data, use item 2, not item 4. Only a person empties `_trash/`. Files
tracked by Git do not go to the trash: change them as part of the task, and
history keeps the old version. Leave secrets, `.git` and the contents of
`_trash/` alone.

## An interrupted run

Open files stay at the path shown by `status`, and `inspect --run ID` shows
what is there. Resume an explicitly handed-off task with `resume`. Without a
recorded handoff, first confirm from the run data or with the user that the
previous agent and every writer stopped, then follow the `recover` procedure in
the [usage reference](references/usage.md).

## Running the commands

Run from the project root, or pass the same absolute root to `--workspace`
every time. Relative paths given to `trash` are relative to that root.

```text
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py status
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py start --task "Prepare the review build"
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py check --run ID
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py trash --reason "Earlier agent's leftover, owner unknown" "old-audit" "docs/debug-preview.png"
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py finish --run ID --owner TOKEN
```

The ledger and scratch directories live outside the project; `_trash/` lives in
its root. When the environment restricts disk access, set an allowed persistent
directory in `CLEAN_DESK_STATE_DIR`: every agent of the project must see the
same one. When Python is unavailable, follow the same rules by hand: one
temporary directory outside the project, `git status` compared before and
after, and a move to `_trash/<date>-<task>/` with a short note instead of a
forbidden deletion. See the [usage reference](references/usage.md) for the
trash layout, manual audit and recovery.

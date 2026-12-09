# Clean Desk: commands, trash and recovery

## How it is wired into this project

The kernel rule in [AGENTS](../../../../AGENTS.md) makes the cycle part of
every file-producing task, and the [skill](../SKILL.md) holds the procedure.
Claude Code finds the skill through its pointer in `.claude/skills/`. The
project's `.gitignore` ignores `_trash/`, and `scripts/create_project.py` never
copies it into a new project. Nothing is installed and no hook runs: the rule
works in any host that loads the instruction file and can run Python. It acts
at task boundaries. A process that is killed may skip the last step, so state
is saved after every transition.

All commands below run from the project root. Pass `--workspace PATH` before
the subcommand to name another root.

## Check the project now

```powershell
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py audit
```

`audit` prints JSON and writes nothing. The default depth is two levels; use
`audit --depth 4` to look deeper. The list holds up to 30 candidates, and the
report states its other limits. A directory that contains any file tracked by
Git is omitted. Paths that Git ignores can appear among the findings and need
the same ownership check. The exception is tool caches that Git ignores
(`__pycache__`, `.pytest_cache`, `.ruff_cache`, `.mypy_cache`): they are only
counted in `ignored_caches_omitted`. The script also works without Git.

A candidate is a name that looks like scratch: `tmp`, `.tmp`, `_tmp2`,
`temp_out`, `scratch`, `scratchpad`, `agent-tmp`, `tmpclaude-1a2b-cwd`, files
such as `*.tmp`, `*.bak`, `*.orig` and `*.log`, screenshots and previews, the
output of test tools such as `test-results` and `.playwright-mcp`, and a file
named `nul`, which appears on Windows after `> nul` is typed in a POSIX shell.
`template`, `temporary` and `tempfile` do not match. The audit cannot recognise
a folder with an arbitrary name. `check` catches those by comparing the project
with its state at the start of the task.

Establish where a finding came from: the earlier task's record, command
arguments, current references in the project. Move anything a result still
needs to a permanent place. The general permission to clean your own scratch
covers only the assigned temporary directories. Everything else follows the
order in the skill: delete what is provably disposable, move to `_trash/` what
may not be deleted, leave and name what must not be touched.

## Commands

| Command | When | What happens |
|---|---|---|
| `status` | Before starting, when agents change | Shows the runs of this working copy only, their notes and paths, and the trash when it exists. Creates nothing in a new project. |
| `start --task "..."` | A new task | Audits the project, removes verified leftovers of closed runs, creates a separate directory and records what lies near the project root. |
| `check --run ID` | Before the final answer, as often as needed | Shows what appeared near the project root since the task began, and the current audit candidates. Writes nothing. |
| `trash --reason "..." PATH...` | A leftover may not be deleted | Moves the named paths into `_trash/` in the project root and writes a manifest. |
| `inspect --run ID` | To understand one leftover run | Shows the entry count, the first 80 paths and the fingerprint used for recovery. |
| `finish --run ID --owner TOKEN` | The result is in its permanent place and every writer has stopped | Verifies and deletes the scratch directory, then shows what appeared in the project during the task. |
| `handoff --run ID --owner TOKEN --note "..."` | The next agent continues | Keeps the materials and a note about the next step. |
| `resume --run ID` | A matching task was explicitly handed off | Gives a new token to one agent and audits the project. |
| `seal --run ID --owner TOKEN` | A finished directory will be removed at the next start | Records the inventory. New or changed files stop the later cleanup. |
| `recover --run ID --fingerprint HASH --stopped` | The previous run broke off and you confirmed that no writer is alive | Returns control and gives a new token. Continue, hand off or close the task. |

JSON output can contain `\uXXXX` sequences for non-ASCII paths; a JSON decoder
restores the characters. Exit codes: 0 means the command completed, 2 means
invalid arguments, a stopped operation, or a move to the trash that was only
partly done. After `start` or `resume` the cleanup of other runs is in `sweep`.
A `preserved` entry points to a problem with that closed run only; the new task
can go on.

`check` and `finish` return `desk`. `desk.new_entries` lists paths up to two
levels deep that were absent at `start`. A new folder is one line without its
contents. Paths added to the Git index count as intended and are only counted
in `tracked_new_omitted`. `hint` marks a name that looks like scratch. With
parallel agents the list also holds files of other open runs, so compare it
with `status`.

## The `_trash/` quarantine

The trash exists for an evident leftover that an agent may not delete: a host
or project rule forbids it, the owner is unknown, or permission to delete is
missing. Leaving such a leftover where it lies is worse than moving it to one
known place from which it is easy to bring back.

```powershell
python -B .agents/skills/oleksii-clean-desk/scripts/clean_desk.py trash --reason "Earlier agent's leftover, owner unknown" "old-audit" "docs/debug-preview.png"
```

Every call creates `_trash/<UTC time>-<id>/`. It holds `manifest.json` with the
date, the reason, the run ID (when `--run` is passed) and the original paths.
The items themselves are under `files/` at their original relative paths. To
restore an item, move it back to the path in the manifest. To empty the trash,
delete batch folders or the whole `_trash/`. An agent never empties it.

A move is a rename inside one volume: nothing is copied, read or deleted. On
first use `_trash/` receives `README.md` and a `.gitignore` containing `*`, so
Git does not see the trash even where the root `.gitignore` has no rule for it.
`audit` and `check` do not show the trash; `status` reports it.

The command checks every named path first and moves nothing when any of them is
refused. Refused are paths outside the project, the root itself, `.git` and
everything in it, the contents of `_trash/`, the folder of this skill, links
and reparse points, paths on another volume, and everything Git tracks. Tracked
files need no trash: change them as part of the task, and history keeps the old
version. When some paths could not be moved, usually because a process holds a
file, the answer has `state: partial`, the `moved` and `failed` lists and exit
code 2.

On Windows paths are passed to the system literally, so `trash` also moves a
file with a device name such as `nul`, and long paths. To delete such a file
later, run `cmd /c rd /s /q "\\?\<full path of the folder>"`.

## When an agent was interrupted

1. Run `status` and compare the task name, ID, path and note. Open runs are
   kept regardless of age. A start time alone does not show whether another
   agent is still working.
2. For the `handoff` state use `resume`. For `open` with a lost token, confirm
   that the earlier process and every write have ended. A `sealed` run whose
   files changed can also be examined with `inspect`.
3. Run `inspect --run ID` and look at the materials at the reported path. Save
   what is valuable. If you changed the contents, run `inspect` again. Pass the
   current `fingerprint` to `recover`. `--stopped` is your statement that the
   writers have stopped.
4. With the new token continue the task or call `finish`. `unregistered` means
   a directory was left without a ledger record, for example after a crash
   during creation. Hand it over for manual review. Access errors, changed data
   and special file types are shown in the command's answer.

The scratch directory is for disposable ordinary files. Links, junctions, a
nested `.git`, files with several hard links and special devices stop the
normal cleanup. Read-only files and directories without write permission are
removed. A need for long history, backup or republication is a reason to keep
an artifact in a permanent place before the task ends.

## Where the data lives

The folder `oleksii-clean-desk-v1` in the user profile is used:
`%LOCALAPPDATA%` on Windows, `~/Library/Application Support` on macOS,
`$XDG_STATE_HOME` or `~/.local/state` on Linux. It holds one directory per
physical working copy. A task's subdirectory disappears after cleanup, and a
small SQLite ledger stays for later runs. After a working copy is moved or
recreated, the old state directory may need separate review. The trash
`_trash/` lives in the project itself.

`CLEAN_DESK_STATE_DIR` sets another absolute base directory outside the
project. Choose a local disk with stable file identifiers and SQLite locking
that every participating session of the same user can reach. A container needs
a persistent volume with the same paths and project identifiers after restart.
On Linux the mount check also needs `/proc/self/fdinfo`. State of different
machines and users is separate. On Windows a run started by one Python version
is visible to, and can be closed by, any other version from 3.9.

## Limits

- The audit judges by name, and `check` by the appearance of paths no deeper
  than two levels. Both miss a file with an ordinary name deep in the tree;
  `git status` shows it.
- `check` reports what appeared while the run was open, not who created it.
  With parallel agents compare it with `status`.
- `finish` reads and hashes the scratch contents twice and locks the project's
  ledger meanwhile. Keep one-off files there, not multi-gigabyte builds:
  reusable caches stay in the project's ignored directories.
- The skill is an instruction and a tool. It does not intercept system calls
  and cannot stop an agent that ignores the rules from creating a folder in
  the project.

## Checking the skill itself

```powershell
python -B -m unittest discover -s .agents/skills/oleksii-clean-desk/tests
```

The tests create temporary projects and a separate state directory. They do not
touch the ledger in the user profile. The template check runs a short smoke
test of the same commands.

## Sources of the ideas

The Clean Desk code was written for this kit; its origin and adaptation are
recorded in [PROVENANCE](../../../../docs/PROVENANCE.md). The lifecycle of
temporary directories uses the idea of separate groups and an inventory check
after closing:
[ShiYuPro / project-artifact-cleanup](https://github.com/ShiYuPro/project-artifact-cleanup/blob/main/SKILL.md).

Checking where files came from and verifying again before deletion protects
parallel tasks: [thebpandey / session-cleanup](https://github.com/thebpandey/session-cleanup).

The handoff uses a short note that the next agent compares with the actual
state of the project:
[alexjiaguo / agent-handoff](https://github.com/alexjiaguo/agent-handoff/blob/main/SKILL.md).

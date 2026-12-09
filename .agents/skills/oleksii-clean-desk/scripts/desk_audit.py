"""Read-only inventory of possible leftovers elsewhere in a project (Python 3.9+)."""

import os
import re
import stat
import subprocess
import time
from collections import deque
from pathlib import Path


# Limit both filesystem work and the report an agent needs to read at startup.
MAX_ENTRIES = 3000
MAX_PER_DIRECTORY = 600
MAX_MATCHES = 80
MAX_RESULTS = 30
MAX_DEPTH = 6
GIT_BUDGET_SECONDS = 4.0
# Quarantine for leftovers that may not be deleted. It is reported by `status`.
TRASH = "_trash"

# Never named in a report and never entered.
PRIVATE_DIRECTORIES = {
    ".ssh", ".aws", ".gnupg", ".azure", ".kube", "credentials", "secrets", ".secrets",
}
# Listed as an entry, never entered: metadata, tool configuration, dependencies,
# build output and delivery trees are not places to look for stray files.
SKIP_DIRECTORIES = {
    ".git", ".hg", ".svn", ".agents", ".agent", ".claude", ".codex", ".cursor",
    ".workbuddy", ".windsurf", ".vscode", ".idea", ".config", ".local", ".cache",
    ".venv", "venv", "vendor", "node_modules", "site-packages", ".tox", ".nox",
    ".next", "target", "build", "dist", ".gradle", ".terraform", "__snapshots__",
    "fixtures", "golden", "deliverables", "exports",
}
TOOL_OUTPUT = {
    ".playwright-mcp", "playwright-report", "test-results", "blob-report",
    "htmlcov", ".nyc_output", "allure-results",
}
# Regenerated on demand. Not worth a decision when Git already ignores them.
TOOL_CACHES = {".pytest_cache", ".ruff_cache", ".mypy_cache", "__pycache__"}
CAPTURE_DIRECTORIES = {
    "screenshots", "debug-previews", "temp-previews", "tmp-screenshots",
    "test-screenshots", "debug-screenshots",
}
# tmp, .tmp, _tmp, tmp2, tmp-build, temp_out, scratch, scratchpad, agent-tmp,
# tmpclaude-1a2b-cwd. Not template, temporary or tempfile.
SCRATCH_NAME = re.compile(
    r"^[._]*(?:tmpclaude|(?:agent[-_])?(?:tmp|temp|scratch(?:pad)?))(?:$|[-_.\d])"
)
DIAGNOSTIC_NAME = re.compile(r"^(?:debug|console|trace|preview|dump)(?:$|[-_.])")
IMAGE_NAME = re.compile(
    r"(?:^|[ ._-])(?:screenshot|screen-shot|preview|debug|test-render|test-shot)"
    r"(?:$|[ ._\d-])"
)
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
WORKING_COPIES = {".tmp", ".temp", ".swp", ".swo", ".orig", ".rej", ".bak"}
# A shell redirect to the Windows null device, typed in a POSIX shell, creates a
# real file with this name.
DEVICE_NAMES = {"nul"}
SECRET_TOKENS = {"env", "pem", "key", "p12", "pfx", "keystore", "kdbx"}
LIMITATIONS = [
    "Filename and directory hints only. A candidate can be an intended output. "
    "Its name or Git status does not establish ownership or authorize removal.",
    "Depth and item limits apply. Linked, nested-repository, dependency, "
    "configuration, fixture and common delivery trees are not entered. "
    "A matched directory is reported as a single item.",
    "Git classification uses only the index and ignore rules when available. "
    "Directories containing any indexed path are omitted, and so are tool "
    "caches that Git ignores.",
]


def _redirects(info):
    """Junctions may look like normal directories on Windows."""
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) &
                 getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))


def _sensitive(name):
    lowered = name.casefold()
    return (lowered.startswith((".env", "id_rsa", "id_ed25519", "credentials",
                                "secrets.", "secrets-", "secrets_"))
            or bool(set(lowered.split(".")).intersection(SECRET_TOKENS)))


def _reason(name, directory):
    name = name.casefold()
    if directory:
        if SCRATCH_NAME.match(name):
            return "Directory name commonly used for agent or task scratch space."
        if name in TOOL_OUTPUT:
            return "Directory commonly produced by test, browser or analysis tools."
        if name in TOOL_CACHES:
            return "Tool cache that is regenerated on demand."
        if name in CAPTURE_DIRECTORIES:
            return "Directory name indicates previews or test captures."
        return None

    stem, extension = os.path.splitext(name)
    if name in DEVICE_NAMES:
        return "File named like a Windows device, usually left by a mistyped redirect."
    if extension in WORKING_COPIES or name.endswith("~"):
        return "Filename suggests an editor, patch, backup or temporary working file."
    if SCRATCH_NAME.match(name):
        return "Filename commonly used for agent or task scratch files."
    if extension in IMAGE_TYPES and IMAGE_NAME.search(stem):
        return "Image name suggests a screenshot, debug capture or preview."
    if extension == ".log" or (extension in {".jsonl", ".txt", ".html", ".json"}
                               and DIAGNOSTIC_NAME.match(stem)):
        return "Filename suggests a diagnostic log or generated preview."
    return None


def _git_info(root, paths):
    """A tracked descendant protects a whole directory. Avoid enumerating its output."""
    statuses = {path: "unknown" for path in paths}
    if not statuses:
        return None, statuses

    # A parent process may have bound Git to another worktree or index.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    prefix = ["git", "--no-pager", "-c", "core.fsmonitor=false", "-C", os.fspath(root)]
    deadline = time.monotonic() + GIT_BUDGET_SECONDS

    def invoke(args, output=subprocess.PIPE, input_data=None):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        try:
            return subprocess.run(prefix + args, input=input_data, stdout=output,
                                  stderr=subprocess.DEVNULL, timeout=remaining, env=env)
        except (OSError, subprocess.TimeoutExpired):
            return None

    probe = invoke(["rev-parse", "--is-inside-work-tree"])
    if probe is None or probe.returncode or probe.stdout.strip() != b"true":
        return False, statuses

    unindexed = []
    for path in statuses:
        index = invoke(["--literal-pathspecs", "ls-files", "--cached", "--error-unmatch",
                        "--", path], output=subprocess.DEVNULL)
        if index is None:
            break
        if index.returncode == 0:
            statuses[path] = "tracked"
        elif index.returncode == 1:
            unindexed.append(path)

    if unindexed:
        # NUL-delimited literal paths also handle newlines, wildcard characters and
        # a leading colon or dash in a filename. check-ignore doesn't accept Git's
        # --literal-pathspecs global option, so use a ./ prefix for its stdin.
        encoded = {b"./" + os.fsencode(path): path for path in unindexed}
        checked = invoke(["check-ignore", "--stdin", "-z"],
                         input_data=b"\0".join(encoded) + b"\0")
        if checked is not None and checked.returncode in (0, 1):
            ignored = set(checked.stdout.split(b"\0"))
            for raw, path in encoded.items():
                statuses[path] = "ignored" if raw in ignored else "untracked"
    return True, statuses


def classify(workspace: Path, paths: list) -> tuple:
    """Whether Git answered for this workspace, and each path's status in its index."""
    return _git_info(Path(workspace).absolute(), paths)


def _survey(workspace, depth):
    """Walk names and metadata only. Depth 1 covers the root directory's entries."""
    if not isinstance(depth, int) or not 1 <= depth <= MAX_DEPTH:
        raise ValueError(f"depth must be between 1 and {MAX_DEPTH}")
    root = Path(workspace).absolute()
    # Refuse an explicitly linked root or ancestor before opening the scan tree.
    for parent in (*reversed(root.parents), root):
        if _redirects(parent.lstat()):
            raise ValueError("workspace path crosses a symbolic link or reparse point")
    root_stat = root.stat()
    if not stat.S_ISDIR(root_stat.st_mode):
        raise ValueError("workspace must be a directory")

    queue = deque([(root, 1)])
    examined = errors = 0
    truncated = False
    matches, entries = [], {}
    while queue and examined < MAX_ENTRIES and len(matches) < MAX_MATCHES:
        directory, level = queue.popleft()
        try:
            # Check again when consuming the queue. An entry may have been renamed.
            current = directory.lstat()
            if _redirects(current) or not stat.S_ISDIR(current.st_mode):
                continue
            with os.scandir(directory) as found:
                batch = []
                budget = min(MAX_PER_DIRECTORY, MAX_ENTRIES - examined)
                for entry in found:
                    if len(batch) == budget:
                        truncated = True
                        break
                    batch.append(entry)
            examined += len(batch)
            for entry in sorted(batch, key=lambda item: item.name):
                name = entry.name.casefold()
                if (name in PRIVATE_DIRECTORIES or _sensitive(name)
                        or (level == 1 and name == TRASH)):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                    path = Path(entry.path)
                    relative = path.relative_to(root).as_posix()
                    if _redirects(info):
                        entries[relative] = "link"
                        continue
                    # Windows leaves st_dev at zero in a directory listing. There a
                    # folder on another volume is a reparse point, skipped above.
                    if os.name != "nt" and info.st_dev != root_stat.st_dev:
                        continue
                    is_dir = stat.S_ISDIR(info.st_mode)
                    if not is_dir and not stat.S_ISREG(info.st_mode):
                        continue
                    entries[relative] = "directory" if is_dir else "file"
                    # A .git file also identifies a linked worktree or submodule.
                    if is_dir and (name in SKIP_DIRECTORIES or name.endswith(".git")
                                   or os.path.lexists(path / ".git")):
                        continue
                    reason = _reason(name, is_dir)
                    if reason:
                        matches.append({"path": relative, "kind": entries[relative],
                                        "reason": reason,
                                        "cache": is_dir and name in TOOL_CACHES})
                        if len(matches) >= MAX_MATCHES:
                            truncated = True
                            break
                    elif is_dir and level < depth:
                        queue.append((path, level + 1))
                except OSError:
                    errors += 1
        except OSError:
            errors += 1
    return {"root": root, "depth": depth, "matches": matches, "entries": entries,
            "examined": examined, "errors": errors, "truncated": truncated or bool(queue)}


def _report(survey):
    root, matches = survey["root"], survey["matches"]
    git_available, statuses = _git_info(root, [match["path"] for match in matches])
    candidates = []
    tracked_count = caches = 0
    for match in matches:
        status = statuses[match["path"]]
        if status == "tracked":
            tracked_count += 1
        elif match["cache"] and status == "ignored":
            caches += 1
        else:
            candidates.append({"path": match["path"], "kind": match["kind"],
                               "reason": match["reason"], "git": status})
    return {
        "candidates": candidates[:MAX_RESULTS],
        "depth": survey["depth"],
        "entries_examined": survey["examined"],
        "truncated": survey["truncated"] or len(candidates) > MAX_RESULTS,
        "skipped_errors": survey["errors"],
        "tracked_candidates_omitted": tracked_count,
        "ignored_caches_omitted": caches,
        "git_available_for_workspace": git_available,
        "limitations": LIMITATIONS.copy(),
    }


def scan(workspace: Path, depth: int = 2) -> dict:
    """Report leftover candidates by name. Nothing is read, written or removed."""
    return _report(_survey(workspace, depth))


def baseline(workspace: Path, depth: int = 2) -> tuple:
    """One walk for a task start: the leftover report and the entries present now."""
    survey = _survey(workspace, depth)
    listing = {"depth": depth, "truncated": survey["truncated"],
               "entries": sorted(survey["entries"])}
    return _report(survey), listing


def appeared(workspace: Path, listing: dict) -> dict:
    """Entries near the root that were absent when the listing was recorded."""
    survey = _survey(workspace, listing["depth"])
    known = set(listing["entries"])
    fresh = {path: kind for path, kind in survey["entries"].items() if path not in known}
    # A new directory already implies its contents.
    top = sorted(path for path in fresh if path.rpartition("/")[0] not in fresh)
    examined = top[:MAX_MATCHES]
    _, statuses = _git_info(survey["root"], examined)
    found = []
    committed = 0
    for path in examined:
        if statuses[path] == "tracked":
            committed += 1
            continue
        item = {"path": path, "kind": fresh[path], "git": statuses[path]}
        hint = _reason(path.rpartition("/")[2], fresh[path] == "directory")
        if hint:
            item["hint"] = hint
        found.append(item)
    return {
        "new_entries": found[:MAX_RESULTS],
        "depth": listing["depth"],
        "truncated": (survey["truncated"] or listing["truncated"]
                      or len(top) > MAX_MATCHES or len(found) > MAX_RESULTS),
        "tracked_new_omitted": committed,
        "note": "Entries that appeared at this depth while the run was open. Each is "
                "a deliverable, an intended change, another open run's file, or a "
                "leftover to remove. Deeper files are covered by `git status`.",
    }

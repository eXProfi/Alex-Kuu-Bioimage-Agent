"""Quarantine named leftovers in the project instead of deleting them (Python 3.9+)."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import stat

from desk_audit import TRASH, classify


FORMAT = "oleksii-clean-desk-trash/1"
SERVICE_FILES = {
    # Keeps the quarantine out of Git in a project that has no ignore rule for it.
    ".gitignore": "*\n",
    "README.md": """# _trash

Quarantine created by Clean Desk. An agent moves a leftover here when it is not
allowed to delete it or cannot prove who owns it. The project does not use
anything in this folder, and Git ignores it.

Each batch folder holds `manifest.json` (when, why and the original paths) and
the moved items under `files/` at their original relative paths. To restore an
item, move it back to that path. To empty the trash, delete batch folders or
this whole folder. Agents never empty it on their own.

If Windows refuses to delete an item with a device name such as `nul`, run
`cmd /c rd /s /q "\\\\?\\<full path of this folder>"`.
""",
}


def _extended(path):
    """Address a Windows path literally, so a device name or a long path works."""
    text = os.fspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return text
    return ("\\\\?\\UNC\\" + text[2:]) if text.startswith("\\\\") else ("\\\\?\\" + text)


def _linked(info):
    return (stat.S_ISLNK(info.st_mode) or
            bool(getattr(info, "st_file_attributes", 0) &
                 getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))


def _relative(workspace, raw):
    """Read a path lexically. Resolving it would follow links and device names."""
    path = Path(raw)
    if path.is_absolute():
        try:
            path = path.relative_to(workspace)
        except ValueError:
            raise ValueError("outside the workspace") from None
    if not path.parts or path.anchor or ".." in path.parts:
        raise ValueError("name an entry inside the workspace")
    return path


def _refusal(workspace, root_info, relative, skill):
    """Why this entry stays where it is, or its kind when it may be moved."""
    names = [part.rstrip(" .").casefold() for part in relative.parts]
    if ".git" in names:
        raise ValueError("Git metadata is protected")
    if names[0] == TRASH:
        raise ValueError("already in the trash")
    target = workspace / relative
    if target == skill or target in skill.parents or skill in target.parents:
        raise ValueError("part of this skill")
    current = workspace
    for part in relative.parts[:-1]:
        current = current / part
        info = os.lstat(_extended(current))
        if _linked(info) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("reached through a link or a non-directory")
    info = os.lstat(_extended(target))
    if _linked(info):
        raise ValueError("links and reparse points are not moved; remove the link "
                         "itself, never its target")
    if os.name != "nt" and info.st_dev != root_info.st_dev:
        raise ValueError("on another filesystem")
    if stat.S_ISDIR(info.st_mode):
        return "directory"
    if stat.S_ISREG(info.st_mode):
        return "file"
    raise ValueError("not a regular file or directory")


def _prepare(folder):
    try:
        os.mkdir(_extended(folder))
    except FileExistsError:
        pass
    info = os.lstat(_extended(folder))
    if _linked(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("The trash folder must be a real directory: {}".format(folder))
    for name, text in SERVICE_FILES.items():
        try:
            with open(_extended(folder / name), "x", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
        except FileExistsError:
            pass


def move(workspace: Path, paths: list, reason: str, run=None) -> dict:
    """Rename entries into a new batch. Nothing is copied, read or deleted."""
    root_info = os.lstat(workspace)
    skill = Path(__file__).resolve().parents[1]
    chosen, problems = {}, []
    for raw in paths:
        try:
            relative = _relative(workspace, raw)
            chosen[relative] = _refusal(workspace, root_info, relative, skill)
        except FileNotFoundError:
            problems.append("{}: not found".format(raw))
        except (OSError, ValueError) as exc:
            problems.append("{}: {}".format(raw, exc))
    # An entry inside another named entry travels with it.
    items = {path: kind for path, kind in chosen.items()
             if not any(parent in chosen for parent in path.parents)}
    available, statuses = classify(workspace, [path.as_posix() for path in items])
    for path in items:
        status = statuses[path.as_posix()]
        if status == "tracked":
            problems.append("{}: tracked by Git. Change it as part of the task; "
                            "history keeps the old version".format(path.as_posix()))
        elif available and status == "unknown":
            problems.append("{}: Git did not classify it in time. Retry".format(path.as_posix()))
    if problems:
        raise ValueError("Nothing was moved. " + "; ".join(problems))

    folder = workspace / TRASH
    _prepare(folder)
    created = datetime.now(timezone.utc)
    batch = folder / "{}-{}".format(created.strftime("%Y%m%dT%H%M%SZ"), secrets.token_hex(3))
    os.mkdir(_extended(batch))
    moved, failed = [], []
    for relative, kind in items.items():
        destination = batch / "files" / relative
        try:
            os.makedirs(_extended(destination.parent), exist_ok=True)
            # A rename stays on one filesystem: atomic, reversible, no traversal.
            os.rename(_extended(workspace / relative), _extended(destination))
            moved.append({"path": relative.as_posix(), "kind": kind})
        except OSError as exc:
            failed.append({"path": relative.as_posix(), "error": str(exc)})
    result = {"state": "trashed" if not failed else "partial" if moved else "failed",
              "moved": moved, "failed": failed}
    if moved:
        manifest = batch / "manifest.json"
        with open(_extended(manifest), "x", encoding="utf-8", newline="\n") as stream:
            json.dump({"format": FORMAT, "created": created.isoformat(), "reason": reason,
                       "run": run, "items": moved,
                       "restore": "Move files/<path> back to <path> in the project root."},
                      stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        result.update(trash=str(batch), manifest=str(manifest))
    else:
        # Only the empty directories made above. A non-empty one stays.
        for parent, _, _ in os.walk(_extended(batch), topdown=False):
            try:
                os.rmdir(parent)
            except OSError:
                pass
    if failed:
        result["error"] = ("Some entries stayed in place, usually because a process "
                           "still uses them. Report each path with its reason.")
    return result


def summary(workspace: Path):
    """What `status` shows, so a person knows there is something to review."""
    folder = workspace / TRASH
    try:
        names = [name for name in os.listdir(folder) if name not in SERVICE_FILES]
    except (FileNotFoundError, NotADirectoryError):
        return None
    return {"path": str(folder), "batches": len(names),
            "note": "Quarantined leftovers. A person reviews and empties this folder."}

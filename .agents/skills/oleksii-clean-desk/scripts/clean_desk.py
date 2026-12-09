"""Task-scoped scratch, leftover checks and handoff. Run from any working directory
with Python 3.9+. Relative paths given to `trash` are relative to --workspace."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import sys

# The installed skill may be read-only. Do not produce caches beside its modules.
sys.dont_write_bytecode = True
from desk_audit import appeared, baseline, scan
from desk_trash import move, summary
from desk_tree import clear_tree, folder_id, inspect_tree

FORMAT = "oleksii-clean-desk/1"
RUN_ID = re.compile(r"[0-9a-f]{32}")
SCHEMA = """CREATE TABLE sessions (
    run TEXT PRIMARY KEY, state TEXT NOT NULL, task TEXT NOT NULL, note TEXT NOT NULL,
    created TEXT NOT NULL, owner_hash TEXT NOT NULL, identity TEXT NOT NULL, seal TEXT
)"""
# What the project held near its root when a run began. Added after the first
# release, so a ledger or a run may lack it.
LISTINGS = "CREATE TABLE IF NOT EXISTS listings (run TEXT PRIMARY KEY, listing TEXT NOT NULL)"
SAFE_ERRORS = (ValueError, OSError, sqlite3.Error, RuntimeError)


def emit(data):
    print(json.dumps(data, ensure_ascii=True, indent=2))


def digest(text):
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def normalized(path):
    return os.path.normcase(os.fspath(path))


def workspace_path(value):
    base = Path(value).expanduser().resolve(strict=True)
    if not base.is_dir():
        raise ValueError("Workspace must be a directory.")
    return base


def state_base():
    override = os.environ.get("CLEAN_DESK_STATE_DIR")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("CLEAN_DESK_STATE_DIR requires an absolute directory.")
        return path
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    xdg = os.environ.get("XDG_STATE_HOME")
    return Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".local/state"


def private_folder(path, create):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    if path.is_symlink():
        raise ValueError("Managed storage must not be a symbolic link.")
    if path.exists():
        folder_id(path)
        info = path.stat()
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o022):
            raise ValueError("Managed storage must be owned by this user and not group/world writable.")


def project_store(workspace, create=False):
    # Resolve the OS/user-selected base once. Never allocate scratch inside the project.
    base = state_base().resolve()
    root = base / "oleksii-clean-desk-v1"
    if root == workspace or root in workspace.parents or workspace in root.parents:
        raise ValueError("Choose CLEAN_DESK_STATE_DIR outside this workspace.")
    key = digest(json.dumps([normalized(workspace), folder_id(workspace)]))
    project = root / key
    if create:
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
    private_folder(root, create)
    private_folder(project, create)
    return project


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


@contextmanager
def ledger(project, workspace, create=False, readonly=False):
    path = project / "ledger.sqlite3"
    for target in (path, *(project / ("ledger.sqlite3" + suffix) for suffix in ("-journal", "-wal", "-shm"))):
        try:
            info = target.lstat()
        except FileNotFoundError:
            continue
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                getattr(info, "st_file_attributes", 0) & 0x400):
            raise ValueError("Unexpected ledger file type. Storage preserved.")
    if not path.exists() and not create:
        yield None
        return
    mode = "ro" if readonly else ("rwc" if create else "rw")
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, isolation_level=None, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        if create:
            with transaction(db):
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not tables:
                    db.execute("CREATE TABLE project (format TEXT NOT NULL, workspace TEXT NOT NULL)")
                    db.execute("INSERT INTO project VALUES (?,?)", (FORMAT, normalized(workspace)))
                    db.execute(SCHEMA)
        row = db.execute("SELECT format,workspace FROM project").fetchone()
        if row is None or tuple(row) != (FORMAT, normalized(workspace)):
            raise ValueError("Ledger format or workspace identity mismatch.")
        yield db
    finally:
        db.close()


def scratch_path(project, run):
    if not isinstance(run, str) or not RUN_ID.fullmatch(run):
        raise ValueError("Invalid run ID.")
    return project / ("run-" + run)


def record(db, run):
    return db.execute("SELECT * FROM sessions WHERE run=?", (run,)).fetchone() if db else None


def require_session(db, run):
    row = record(db, run)
    if row is None:
        raise ValueError("Run is not registered in this workspace.")
    return row


def check_owner(row, owner):
    if not hmac.compare_digest(row["owner_hash"], digest(owner)):
        raise ValueError("Owner token does not match this run.")


def public(row, project):
    data = {k: row[k] for k in ("run", "state", "task", "note", "created")}
    data["scratch"] = str(scratch_path(project, row["run"]))
    return data


def inventory(db, project):
    rows = db.execute("SELECT * FROM sessions ORDER BY created,run").fetchall() if db else []
    known = {r["run"] for r in rows}
    result = [public(r, project) for r in rows]
    if project.exists():
        for path in sorted(project.glob("run-*")):
            if path.name[4:] not in known:
                result.append(dict(state="unregistered", scratch=str(path)))
    return result


def read_tree(row, project):
    return inspect_tree(scratch_path(project, row["run"]), json.loads(row["identity"]))


def stable_json(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def tree_review(row, project):
    tree = read_tree(row, project)
    # Include the ownership epoch. A second recovery with the same reviewed
    # inventory must not revoke the owner who just claimed this task.
    fingerprint = digest(stable_json([row["run"], row["state"], row["owner_hash"],
                                      row["identity"], tree]))
    return dict(**public(row, project), entries=len(tree), paths=sorted(tree)[:80],
                paths_truncated=len(tree) > 80, fingerprint=fingerprint)


def start_listing(db, run):
    if db is None or not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='listings'").fetchone():
        return None
    row = db.execute("SELECT listing FROM listings WHERE run=?", (run,)).fetchone()
    return json.loads(row[0]) if row else None


def desk(workspace, listing):
    """What appeared in the project while the run was open. Read-only."""
    if listing is None:
        return dict(new_entries=None, note="This run has no start listing. Compare the "
                                           "project with `git status` instead.")
    return appeared(workspace, listing)


def clean_closed(db, project, run):
    # Each removal is recoverable even if the process dies between disk and ledger updates.
    with transaction(db):
        row = record(db, run)
        if row is None:
            return dict(run=run, state="absent", removed=0)
        if row["state"] != "sealed" or row["seal"] is None:
            raise ValueError("Run has not been sealed as disposable.")
        seal = json.loads(row["seal"])
        if not isinstance(seal, dict):
            raise ValueError("Invalid sealed inventory.")
        count = clear_tree(scratch_path(project, run), json.loads(row["identity"]), seal)
        db.execute("DELETE FROM sessions WHERE run=?", (run,))
        db.execute(LISTINGS)
        db.execute("DELETE FROM listings WHERE run=?", (run,))
        return dict(run=run, state="cleaned", removed=count)


def sweep(db, project):
    results = []
    for row in db.execute("SELECT run FROM sessions WHERE state='sealed' ORDER BY created").fetchall():
        try:
            results.append(clean_closed(db, project, row["run"]))
        except (OSError, ValueError, RuntimeError) as e:
            results.append(dict(run=row["run"], state="preserved", reason=str(e)))
    return results


def start(db, project, args, audit, listing):
    swept = sweep(db, project)
    with transaction(db):
        previous = inventory(db, project)
        run, owner = secrets.token_hex(16), secrets.token_hex(24)
        path = scratch_path(project, run)
        path.mkdir(mode=0o700)
        db.execute("INSERT INTO sessions VALUES (?,?,?,?,?,?,?,NULL)",
                   (run, "open", args.task, "", datetime.now(timezone.utc).isoformat(),
                    digest(owner), stable_json(folder_id(path))))
        db.execute(LISTINGS)
        db.execute("INSERT INTO listings VALUES (?,?)", (run, stable_json(listing)))
        return dict(**public(require_session(db, run), project), owner=owner,
                    previous=previous, sweep=swept, audit=audit)


def finalize(db, project, workspace, args):
    with transaction(db):
        row = record(db, args.run)
        if row is None:
            return dict(run=args.run, state="absent", removed=0)
        check_owner(row, args.owner)
        if row["state"] == "open":
            seal = stable_json(read_tree(row, project))
            db.execute("UPDATE sessions SET state='sealed',seal=? WHERE run=?", (seal, args.run))
        elif row["state"] != "sealed":
            raise ValueError("Resume a handed-off run before finishing it.")
    listing = start_listing(db, args.run)
    result = (dict(run=args.run, state="sealed") if args.command == "seal"
              else clean_closed(db, project, args.run))
    # The scratch is settled. A failed look at the project must not hide that.
    try:
        result["desk"] = desk(workspace, listing)
    except SAFE_ERRORS as exc:
        result["desk_error"] = str(exc)
    return result


def transfer(db, project, args):
    with transaction(db):
        row = require_session(db, args.run)
        if args.command == "handoff":
            check_owner(row, args.owner)
            if row["state"] != "open":
                raise ValueError("Only an open task can be handed off.")
            db.execute("UPDATE sessions SET state='handoff', note=? WHERE run=?", (args.note, args.run))
            return public(require_session(db, args.run), project)
        if args.command == "resume":
            if row["state"] != "handoff":
                raise ValueError("Only an explicitly handed-off task can be resumed.")
        else:
            if not args.stopped:
                raise ValueError("Verify the previous agent and writers stopped, then pass --stopped.")
            if args.fingerprint != tree_review(row, project)["fingerprint"]:
                raise ValueError("The reviewed snapshot changed. Inspect the run again.")
        # Check the same physical directory still exists before transferring the task.
        if folder_id(scratch_path(project, args.run)) != json.loads(row["identity"]):
            raise ValueError("Scratch directory identity changed.")
        owner = secrets.token_hex(24)
        db.execute("UPDATE sessions SET state='open', owner_hash=?, seal=NULL WHERE run=?",
                   (digest(owner), args.run))
        return dict(**public(require_session(db, args.run), project), owner=owner)


def nonempty(value):
    if not value.strip() or len(value) > 2000:
        raise argparse.ArgumentTypeError("Use 1–2000 characters of task description or handoff text.")
    return value


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", default=".", help="exact project directory; default: current directory")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "audit", "status", "inspect", "check", "handoff", "resume",
                 "recover", "seal", "finish", "trash"):
        child = sub.add_parser(name)
        if name in {"audit", "start"}:
            child.add_argument("--depth", default=2, type=int, choices=range(1, 5))
        if name == "start":
            child.add_argument("--task", required=True, type=nonempty)
        if name == "trash":
            child.add_argument("--reason", required=True, type=nonempty)
            child.add_argument("--run", help="run to name in the manifest")
            child.add_argument("paths", nargs="+", metavar="PATH")
        elif name not in {"start", "audit", "status"}:
            child.add_argument("--run", required=True)
        if name in {"finish", "seal", "handoff"}:
            child.add_argument("--owner", required=True)
        if name == "handoff":
            child.add_argument("--note", required=True, type=nonempty)
        if name == "recover":
            child.add_argument("--fingerprint", required=True)
            child.add_argument("--stopped", action="store_true")
    return parser.parse_args()


def main(args):
    workspace = workspace_path(args.workspace)
    if args.command == "audit":
        return scan(workspace, args.depth)
    if args.command == "trash":
        if args.run is not None and not RUN_ID.fullmatch(args.run):
            raise ValueError("Invalid run ID.")
        return move(workspace, args.paths, args.reason, args.run)
    audit = listing = None
    if args.command == "start":
        audit, listing = baseline(workspace, args.depth)
    elif args.command in {"resume", "recover"}:
        audit = scan(workspace)
    project = project_store(workspace, create=args.command == "start")
    if hasattr(args, "run"):
        scratch_path(project, args.run)
    with ledger(project, workspace, create=args.command == "start",
                readonly=args.command in {"status", "inspect", "check"}) as db:
        if args.command == "status":
            report = dict(workspace=str(workspace), sessions=inventory(db, project))
            trash = summary(workspace)
            if trash:
                report["trash"] = trash
            return report
        if args.command == "start":
            return start(db, project, args, audit, listing)
        if args.command == "inspect":
            return tree_review(require_session(db, args.run), project)
        if args.command == "check":
            row = require_session(db, args.run)
            listing = start_listing(db, args.run)
            return dict(**public(row, project), desk=desk(workspace, listing),
                        audit=scan(workspace, listing["depth"] if listing else 2))
        if db is None:
            if args.command in {"finish", "seal"}:
                return dict(run=args.run, state="absent", removed=0)
            raise ValueError("No sessions are registered in this workspace.")
        if args.command in {"finish", "seal"}:
            return finalize(db, project, workspace, args)
        result = transfer(db, project, args)
        if args.command in {"resume", "recover"}:
            result["audit"] = audit
            # Ownership has committed; still deliver the new token if a different
            # run's maintenance encounters a database error or a busy filesystem.
            try:
                result["sweep"] = sweep(db, project)
            except SAFE_ERRORS as exc:
                result["sweep_error"] = str(exc)
        return result


if __name__ == "__main__":
    try:
        outcome = main(arguments())
    except SAFE_ERRORS as exc:
        outcome = dict(error=str(exc))
    emit(outcome)
    sys.exit(2 if "error" in outcome else 0)

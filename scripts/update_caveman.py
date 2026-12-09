#!/usr/bin/env python3
"""Check or explicitly replace the small, repository-local Caveman skill bundle."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import urllib.request


REPOSITORY = "https://github.com/JuliusBrussee/caveman"
API = "https://api.github.com/repos/JuliusBrussee/caveman/commits/main"
RAW = "https://raw.githubusercontent.com/JuliusBrussee/caveman"
MANIFEST = "third_party/caveman/UPSTREAM.json"
FILES = {
    "skills/caveman/SKILL.md": ".agents/skills/caveman/SKILL.md",
    "LICENSE": "third_party/caveman/LICENSE",
    "LICENSE-MIT": "third_party/caveman/LICENSE-MIT",
    "NOTICE": "third_party/caveman/NOTICE",
    "LICENSING.md": "third_party/caveman/LICENSING.md",
}
MAX_BYTES = 2_000_000
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")


class UpdateError(Exception):
    """A failed check that must leave the installed bundle unchanged."""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def filesystem_link(path: Path) -> bool:
    """Detect Windows junctions and symlinks without Python 3.12-only helpers."""
    try:
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
    except FileNotFoundError:
        return False
    return path.is_symlink() or bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def safe_path(root: Path, relative: str) -> Path:
    """Reject traversal and links before any managed path is read or written."""
    path = PurePosixPath(relative)
    if (not relative or "\\" in relative or ":" in relative
            or path.is_absolute() or any(p in {"", ".", ".."} for p in relative.split("/"))):
        raise UpdateError(f"Unsafe managed path: {relative!r}")
    base = root.resolve()
    target = base.joinpath(*path.parts)
    for candidate in (target, *target.parents):
        if candidate == base:
            break
        if filesystem_link(candidate):
            raise UpdateError(f"Managed path contains a filesystem link: {relative}")
    if not target.resolve().is_relative_to(base):
        raise UpdateError(f"Managed path leaves the project: {relative}")
    return target


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": "repository-local-caveman-updater/1",
        "Accept": "application/vnd.github+json" if url == API else "text/plain",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        if not response.url.startswith("https://"):
            raise UpdateError("Refusing a download redirected outside HTTPS")
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise UpdateError("Upstream response exceeds the bundle size limit")
    return data


def load_manifest(root: Path) -> dict:
    try:
        manifest = json.loads(safe_path(root, MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise UpdateError(f"Cannot read the installed provenance manifest: {exc}") from exc
    if (not isinstance(manifest, dict) or manifest.get("schema_version") != 1
            or manifest.get("repository") != REPOSITORY
            or not isinstance(manifest.get("commit"), str)
            or not COMMIT.fullmatch(manifest["commit"])):
        raise UpdateError("Invalid provenance identity or commit")
    records = manifest.get("files", {})
    if not isinstance(records, dict) or set(records) != set(FILES):
        raise UpdateError("The manifest does not describe the expected file allowlist")
    for source, destination in FILES.items():
        record = records[source]
        if (not isinstance(record, dict) or record.get("destination") != destination
                or not isinstance(record.get("sha256"), str)
                or not SHA256.fullmatch(record["sha256"])):
            raise UpdateError(f"Invalid provenance for {source}")
        safe_path(root, destination)
    return manifest


def snapshot(root: Path, manifest: dict, *, force: bool = False) -> dict[str, bytes | None]:
    original: dict[str, bytes | None] = {}
    changed = []
    for source, destination in FILES.items():
        target = safe_path(root, destination)
        data = target.read_bytes() if target.exists() else None
        original[destination] = data
        if data is None or digest(data) != manifest["files"][source]["sha256"]:
            changed.append(destination)
    if changed and not force:
        raise UpdateError("Local changes or missing files; preserved: " + ", ".join(changed)
                          + ". Review them, or use --force explicitly to back up and replace.")
    original[MANIFEST] = safe_path(root, MANIFEST).read_bytes()
    return original


def validate_bundle(bundle: dict[str, bytes], manifest: dict) -> None:
    if set(bundle) != set(FILES):
        raise UpdateError("Incomplete upstream bundle")
    for source, data in bundle.items():
        if not data or len(data) > MAX_BYTES or b"\x00" in data:
            raise UpdateError(f"Invalid text file: {source}")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UpdateError(f"Upstream {source} is not UTF-8") from exc
    skill = bundle["skills/caveman/SKILL.md"].decode("utf-8")
    if not skill.startswith("---\n") or not re.search(r"^name: caveman$", skill, re.M):
        raise UpdateError("Upstream native skill identity/frontmatter changed")
    # A license change needs an explicit implementation review, even with --force.
    if digest(bundle["LICENSE"]) != manifest["files"]["LICENSE"]["sha256"]:
        raise UpdateError("Upstream LICENSE changed; review the license before changing this updater")
    if (b"MIT License" not in bundle["LICENSE-MIT"]
            or b"Julius Brussee" not in bundle["NOTICE"]
            or b"Apache" not in bundle["LICENSING.md"]):
        raise UpdateError("Expected upstream license or attribution text is missing")


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".caveman-write-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def install(root: Path, replacements: dict[str, bytes], original: dict[str, bytes | None]) -> None:
    """Replace only verified files; roll back completed writes on ordinary errors."""
    written = []
    try:
        for relative, data in replacements.items():
            target = safe_path(root, relative)
            current = target.read_bytes() if target.exists() else None
            if current != original[relative]:
                raise UpdateError(f"Concurrent edit detected; preserved: {relative}")
            atomic_write(target, data)
            written.append(relative)
    except Exception as exc:
        failures = []
        for relative in reversed(written):
            try:
                target = safe_path(root, relative)
                # Do not roll back over a separate writer's newer content.
                if target.read_bytes() != replacements[relative]:
                    failures.append(relative)
                    continue
                if original[relative] is None:
                    target.unlink()
                else:
                    atomic_write(target, original[relative])
            except (OSError, UpdateError):
                failures.append(relative)
        suffix = " Rollback needs attention: " + ", ".join(failures) if failures else " Previous files restored."
        raise UpdateError(f"Bundle replacement failed: {exc}.{suffix}") from exc


def discard_incomplete_stage(staging: Path, expected: Path, project: Path) -> None:
    """Delete only our unchanged external download directory, before backups exist."""
    if (filesystem_link(staging) or staging.resolve() != expected
            or expected.is_relative_to(project) or project.is_relative_to(expected)):
        raise UpdateError("Refusing cleanup outside the checked external staging boundary")
    shutil.rmtree(staging)


def update(root: Path, commit: str, *, force: bool = False, downloader=fetch) -> dict:
    if not COMMIT.fullmatch(commit):
        raise UpdateError("--commit must be an exact lowercase 40-character Git commit")
    manifest = load_manifest(root)
    original = snapshot(root, manifest, force=force)
    if commit == manifest["commit"] and not force:
        return {"status": "already-pinned", "commit": commit}
    # Downloaded source and backups stay outside the template. No upstream code runs.
    staging = Path(tempfile.mkdtemp(prefix="caveman-review-"))
    checked_staging, project = staging.resolve(), root.resolve()
    if checked_staging.is_relative_to(project) or project.is_relative_to(checked_staging):
        staging.rmdir()
        raise UpdateError("The system temporary directory must be outside this project")
    bundle = {}
    try:
        for source in FILES:
            data = downloader(f"{RAW}/{commit}/{source}")
            path = safe_path(staging / "download", source)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            bundle[source] = data
        validate_bundle(bundle, manifest)
    except Exception as exc:
        try:
            discard_incomplete_stage(staging, checked_staging, project)
        except (OSError, UpdateError) as cleanup:
            raise UpdateError(f"{exc}. Incomplete staging preserved at {staging}: {cleanup}") from exc
        raise
    try:
        for relative, data in original.items():
            if data is not None:
                backup = safe_path(staging / "previous", relative)
                backup.parent.mkdir(parents=True, exist_ok=True)
                backup.write_bytes(data)
    except (OSError, UpdateError) as exc:
        raise UpdateError(f"Cannot prepare recovery backup: {exc}. External staging/backup: {staging}") from exc
    new_manifest = dict(manifest)
    new_manifest.update({
        "commit": commit,
        "checked_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "review_status": manifest.get("review_status", "unreviewed") if commit == manifest["commit"] else "unreviewed",
        "files": {source: {"destination": destination, "sha256": digest(bundle[source]),
                            "url": f"{RAW}/{commit}/{source}"}
                  for source, destination in FILES.items()},
    })
    if commit != manifest["commit"]:
        new_manifest["upstream_version"] = None
        new_manifest["source_ref"] = "explicit immutable commit selected by updater"
        new_manifest["integrity"] = (
            "Allowlisted files downloaded over HTTPS from immutable commit URLs; SHA-256 recorded. "
            "No Git object fsck, branch/tag relationship or upstream signature was verified for this revision."
        )
        new_manifest["review_scope"] = (
            "This installed revision has not been source-reviewed; reviewed_commit identifies the prior review."
        )
        new_manifest.pop("evidence_local_date", None)
    replacements = {destination: bundle[source] for source, destination in FILES.items()}
    replacements[MANIFEST] = (json.dumps(new_manifest, indent=2) + "\n").encode("utf-8")
    try:
        install(root, replacements, original)
    except UpdateError as exc:
        raise UpdateError(f"{exc} External staging/backup: {staging}") from exc
    return {"status": "updated", "commit": commit, "review_status": new_manifest["review_status"],
            "staging_and_backup": str(staging)}


def check(root: Path, *, offline: bool = False, downloader=fetch) -> dict:
    manifest = load_manifest(root)
    snapshot(root, manifest)
    result = {"status": "intact", "commit": manifest["commit"],
              "review_status": manifest.get("review_status", "unreviewed")}
    if not offline:
        latest = json.loads(downloader(API))
        commit = latest.get("sha", "")
        if not COMMIT.fullmatch(commit):
            raise UpdateError("GitHub did not return an exact upstream commit")
        result.update({"latest_commit": commit, "update_available": commit != manifest["commit"]})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Read-only integrity/latest check (default)")
    mode.add_argument("--update", action="store_true", help="Explicitly replace the vendored bundle")
    parser.add_argument("--offline", action="store_true", help="Only verify local pinned file hashes")
    parser.add_argument("--commit", help="Exact upstream commit required by --update")
    parser.add_argument("--force", action="store_true", help="Explicitly back up and replace local edits")
    args = parser.parse_args()
    if args.update and (not args.commit or args.offline):
        parser.error("--update requires --commit SHA and cannot use --offline")
    if not args.update and (args.commit or args.force):
        parser.error("--commit and --force require --update")
    root = Path(__file__).resolve().parents[1]
    try:
        result = update(root, args.commit, force=args.force) if args.update else check(root, offline=args.offline)
    except (UpdateError, OSError, ValueError) as exc:
        print(json.dumps({"status": "error", "error": str(exc)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Bound local output and retain a verified original; exact reads never use lossy mode."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = None
DEFAULT_CONTEXT = {
    "slice_context_lines": 2, "slice_max_lines": 120, "slice_max_chars_per_line": 320,
    "default_patterns": [r"(?i)\berror\b", r"(?i)\bfail(?:ed|ure|ing)?\b",
                         r"(?i)\bexception\b", r"(?i)\bpanic(?:ked)?\b",
                         r"(?i)\bwarning\b", r"(?i)\bcaused by\b"],
}
DEFAULT_CACHE = ROOT / ".agent/output-cache"
MAX_INPUT_BYTES = 64 * 1024 * 1024


def load_context_policy(path: Path | None) -> dict[str, Any]:
    if path is None:
        return dict(DEFAULT_CONTEXT)
    document = json.loads(read_bounded(path).decode("utf-8-sig"))
    context = document.get("context") if isinstance(document, dict) else None
    if not isinstance(context, dict):
        raise ValueError("policy.context must be a mapping")
    return dict(DEFAULT_CONTEXT, **context)


def selected_indices(lines: list[str], patterns: Iterable[str], context: int) -> list[int]:
    compiled = [re.compile(pattern) for pattern in patterns]
    selected: set[int] = set()
    for index, line in enumerate(lines):
        if any(pattern.search(line) for pattern in compiled):
            selected.update(range(max(0, index - context), min(len(lines), index + context + 1)))
    return sorted(selected)


def ranges(indices: list[int]) -> list[list[int]]:
    if not indices:
        return []
    result: list[list[int]] = []
    start = previous = indices[0]
    for value in indices[1:]:
        if value != previous + 1:
            result.append([start + 1, previous + 1])
            start = value
        previous = value
    result.append([start + 1, previous + 1])
    return result


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_bounded(path: Path) -> bytes:
    with path.open("rb") as source:
        data = source.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise ValueError("Input exceeds 64 MiB; narrow the producer or split at the producer")
    return data


def snapshot_path(cache: Path, sha: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Artifact id must be a lowercase SHA-256")
    return cache / "objects" / (sha + ".bin")


def read_snapshot(cache: Path, sha: str) -> bytes:
    path = snapshot_path(cache, sha)
    if path.is_symlink() or path.parent.is_symlink() or path.parent.resolve() != cache.resolve() / "objects":
        raise ValueError("Artifact must not redirect outside its cache")
    data = read_bounded(path)
    if digest(data) != sha:
        raise ValueError("Artifact checksum mismatch; do not trust this cache")
    return data


def retain_snapshot(cache: Path, data: bytes) -> tuple[str, bool]:
    """Publish once, atomically; concurrent writers can only share identical bytes."""
    sha = digest(data)
    path = snapshot_path(cache, sha)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.is_symlink() or path.parent.resolve() != cache.resolve() / "objects":
        raise ValueError("Artifact directory must not redirect outside the cache")
    if path.exists() or path.is_symlink():
        read_snapshot(cache, sha)
        return sha, True
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # CRITICAL: do not overwrite an existing object or expose a partial write.
        # Hard-link publication is atomic on local NTFS/APFS/ext4; concurrency tests
        # verify that repeated captures reuse a checksum-verified immutable object.
        try:
            os.link(temporary, path)
            reused = False
        except FileExistsError:
            reused = True
        read_snapshot(cache, sha)
        return sha, reused
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def slice_output(data: bytes, source_name: str, patterns: list[str], context: int,
                 max_lines: int, max_chars_per_line: int = 320) -> dict[str, Any]:
    if context < 0 or max_lines < 1 or max_chars_per_line < 80:
        raise ValueError("Invalid slice bounds")
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    all_indices = selected_indices(lines, patterns, context)
    kept_indices = all_indices[:max_lines]
    content = []
    for index in kept_indices:
        original = lines[index]
        truncated = len(original) > max_chars_per_line
        suffix = f"… [truncated; original_chars={len(original)}]"
        rendered = original[:max(0, max_chars_per_line - len(suffix))] + suffix if truncated else original
        content.append({"line": index + 1, "text": rendered,
                        "original_chars": len(original), "line_truncated": truncated})
    return {
        "schema_version": 2, "kind": "log", "source_name": source_name,
        "source_sha256": digest(data), "source_bytes": len(data), "source_lines": len(lines),
        "matched_context_lines": len(all_indices), "selected_lines": len(kept_indices),
        "selected_ranges": ranges(kept_indices),
        "truncated": len(all_indices) > len(kept_indices) or any(c["line_truncated"] for c in content),
        "decoding_lossy": text.encode("utf-8") != data,
        "patterns": patterns, "content": content,
    }


def exact_range(data: bytes, name: str, start: int, end: int | None, max_lines: int) -> dict:
    """Read one contiguous UTF-8 range, preserving BOM/newlines and long lines."""
    lines = data.decode("utf-8", errors="strict").splitlines(keepends=True)
    if not lines and start == 1 and end is None and max_lines > 0:
        return {"schema_version": 2, "kind": "exact", "source_name": name,
                "source_sha256": digest(data), "source_bytes": 0, "source_lines": 0,
                "selected_lines": 0, "selected_ranges": [], "truncated": False,
                "decoding_lossy": False, "text": ""}
    stop = min(len(lines), start + max_lines - 1) if end is None else end
    if start < 1 or stop < start or stop > len(lines) or stop - start + 1 > max_lines:
        raise ValueError("Exact range is outside the file or exceeds max-lines")
    return {
        "schema_version": 2, "kind": "exact", "source_name": name,
        "source_sha256": digest(data), "source_bytes": len(data), "source_lines": len(lines),
        "selected_lines": stop - start + 1, "selected_ranges": [[start, stop]],
        "truncated": start != 1 or stop != len(lines), "decoding_lossy": False,
        "text": "".join(lines[start - 1:stop]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?")
    parser.add_argument("--artifact", help="Read this retained SHA-256; a snapshot, not proof of current source")
    parser.add_argument("--expect-sha256", help="Refuse a changed live file before reading a cached decision")
    parser.add_argument("--cache-dir", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--kind", choices=("log", "exact"), default="log")
    parser.add_argument("--start-line", type=int, default=1)
    parser.add_argument("--end-line", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--pattern", action="append", dest="patterns")
    parser.add_argument("--context", type=int)
    parser.add_argument("--max-lines", type=int)
    parser.add_argument("--max-chars-per-line", type=int)
    parser.add_argument("--max-output-chars", type=int, default=24000)
    args = parser.parse_args()
    try:
        if bool(args.input) == bool(args.artifact):
            raise ValueError("Choose one live input or --artifact SHA-256")
        if args.artifact and args.expect_sha256:
            raise ValueError("A snapshot cannot verify live source; use input --expect-sha256")
        policy = load_context_policy(args.policy)
        limit = args.max_lines if args.max_lines is not None else policy["slice_max_lines"]
        data = read_snapshot(args.cache_dir, args.artifact) if args.artifact else read_bounded(args.input)
        sha = digest(data)
        if args.expect_sha256 and args.expect_sha256 != sha:
            raise ValueError("Live source changed; invalidate the old read/proof and inspect the affected range")
        name = args.input.name if args.input else sha
        if args.kind == "exact":
            if args.patterns or args.context is not None or args.max_chars_per_line is not None:
                raise ValueError("Exact mode uses contiguous line ranges, without log filters or line truncation")
            result = exact_range(data, name, args.start_line, args.end_line, limit)
        else:
            if args.start_line != 1 or args.end_line is not None:
                raise ValueError("Use --kind exact for contiguous source ranges")
            context = args.context if args.context is not None else policy["slice_context_lines"]
            chars = args.max_chars_per_line if args.max_chars_per_line is not None else policy["slice_max_chars_per_line"]
            result = slice_output(data, name, args.patterns or policy["default_patterns"], context, limit, chars)
        sha, reused = retain_snapshot(args.cache_dir, data)
        result.update({"artifact_path": str(snapshot_path(args.cache_dir, sha).resolve()),
                       "artifact_reused": reused, "live_source_checked": args.input is not None})
        rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        if args.max_output_chars < 256:
            raise ValueError("max-output-chars must be at least 256")
        if args.output:
            destination = args.output.resolve()
            if (args.input and destination == args.input.resolve()) or destination.is_relative_to(args.cache_dir.resolve()):
                raise ValueError("Output must not overwrite the input or artifact cache")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8", newline="\n")
            print(json.dumps({"slice_path": str(destination), "source_sha256": sha,
                              "selected_ranges": result["selected_ranges"], "truncated": result["truncated"]}))
        elif len(rendered) > args.max_output_chars:
            raise ValueError(f"Result exceeds stdout budget; original retained as {sha}. Narrow the range or use --output")
        else:
            print(rendered, end="")
        return 0
    except (OSError, ValueError, re.error) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=__import__("sys").stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

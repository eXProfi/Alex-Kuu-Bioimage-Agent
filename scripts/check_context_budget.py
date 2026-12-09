"""Audit project-owned native instruction imports, not provider token usage.

Follow native project memory imports and unscoped rules. Limits apply only when
explicitly supplied; this helper never trims or rewrites instructions. Never read user/global
memory or count this static character budget as a measured model token total.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]


def without_code(text: str) -> str:
    """Native imports inside Markdown code examples are literal, not instructions."""
    result = []
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            continue
        if fence is None:
            result.append(re.sub(r"(`+).*?\1", "", line))
    return "\n".join(result)


def scoped_rule(text: str) -> bool:
    """Only explicit nonempty paths frontmatter removes a rule from this base set."""
    if not text.startswith("---\n"):
        return False
    parts = text.split("---", 2)
    if len(parts) != 3:
        raise ValueError("Unclosed rule frontmatter")
    frontmatter = parts[1]
    match = re.search(r"(?m)^paths:[ \t]*([^\n]*)", frontmatter)
    if not match:
        return False
    value = match.group(1).split("#", 1)[0].strip()
    if value in ("[]", "null", "~", "''", '\"\"'):
        return False
    if re.fullmatch(r"\[\s*\]", value):
        return False
    entries = re.findall(r"(?m)^\s+-[ \t]+([^\n]+)", frontmatter)
    return bool(value or any(item.split("#", 1)[0].strip() for item in entries))


def audit(root: Path, max_chars: int | None = None, max_file_lines: int | None = None) -> dict:
    root = root.resolve()
    if any(value is not None and (type(value) is not int or value < 1) for value in (max_chars, max_file_lines)):
        raise ValueError("Instruction budgets must be positive")
    if (root / ".claude/CLAUDE.md").exists():
        raise ValueError("Duplicate .claude/CLAUDE.md: keep the root native import as the single entrypoint")
    files: dict[Path, str] = {}
    active: set[Path] = set()

    def visit(path: Path, depth: int = 0) -> None:
        path = path.resolve()
        # CRITICAL: a memory import must not cause this audit to ingest secrets or
        # unrelated home instructions. External imports need an explicit host audit.
        # Tests cover traversal and code-fenced imports before any file read.
        if not path.is_relative_to(root):
            raise ValueError("External memory import: audit it in the host; do not copy it into project context")
        if path in active:
            raise ValueError("Cyclic memory import")
        if path in files:
            return
        if depth > 5:
            raise ValueError("Memory import depth exceeds the supported native limit")
        if path.stat().st_size > 256 * 1024:
            raise ValueError("Instruction file exceeds 256 KiB; split on-demand material")
        text = path.read_text(encoding="utf-8-sig")
        active.add(path)
        files[path] = text
        for match in re.finditer(r"(?<![\w@])@([^\s<>\"'`]+)", without_code(text)):
            name = match.group(1).rstrip(",;)")
            if name.startswith("~") or ":" in name:
                raise ValueError("External or unsupported native memory import")
            visit(path.parent / name, depth + 1)
        active.remove(path)

    visit(root / ("CLAUDE.md" if (root / "CLAUDE.md").is_file() else "AGENTS.md"))
    excluded = []
    for rule in sorted((root / ".claude/rules").rglob("*.md")):
        if not rule.resolve().is_relative_to(root):
            raise ValueError("External scoped rule: audit it in the host")
        if scoped_rule(rule.read_text(encoding="utf-8-sig")):
            excluded.append(rule.relative_to(root).as_posix())
        else:
            visit(rule)
    if root / "AGENTS.md" not in files:
        raise ValueError("Root CLAUDE.md must import the shared AGENTS.md kernel")
    entries = [{"path": path.relative_to(root).as_posix(), "chars": len(text),
                "lines": len(text.splitlines())} for path, text in sorted(files.items())]
    total = sum(item["chars"] for item in entries)
    oversized = [item["path"] for item in entries if max_file_lines is not None and item["lines"] > max_file_lines]
    return {"scope": "project_static_instructions_only", "chars": total,
            "max_chars": max_chars, "max_file_lines": max_file_lines,
            "files": entries, "scoped_rules_excluded": excluded,
            "passed": (max_chars is None or total <= max_chars) and not oversized, "oversized_files": oversized,
            "not_measured": ["host_global_managed_memory", "skill_catalog", "tool_schemas",
                             "runtime_messages", "provider_cache_or_tokens"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--max-chars", type=int)
    parser.add_argument("--max-file-lines", type=int)
    args = parser.parse_args()
    try:
        result = audit(args.root, args.max_chars, args.max_file_lines)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["passed"] else 1
    except (OSError, ValueError, KeyError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

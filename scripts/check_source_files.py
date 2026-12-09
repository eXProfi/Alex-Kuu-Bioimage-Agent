"""Check physical-line limits of explicitly selected handwritten code files."""
from __future__ import annotations

import argparse
import re
from pathlib import Path


REVIEW_AT = 2800
NORMAL_MAX = 3000
EXCEPTION_MAX = 4000
HEADER_LINES = 40
EXCEPTION = re.compile(
    r"^\s*(?:#|//|\*|--|;|%)\s*file-size-exception:\s*"
    r"reason=([^;\r\n]+);\s*owner=([^;\r\n]+);\s*split-trigger=([^;\r\n]+)\s*$",
    re.MULTILINE,
)


def inspect_file(path: Path) -> tuple[int, str, str]:
    """Return physical count, pass/review/exception/error and actionable evidence."""
    count = 0
    header: list[str] = []
    with path.open(encoding="utf-8-sig") as source:
        for count, line in enumerate(source, 1):
            if count <= HEADER_LINES:
                header.append(line)
    if count > EXCEPTION_MAX:
        return count, "error", "above hard maximum 4000; split before acceptance"
    if count > NORMAL_MAX:
        matches = EXCEPTION.findall("".join(header))
        valid = len(matches) == 1 and all(
            value.strip() and not re.search(r"[<>]|\b(?:TBD|TODO)\b", value, re.IGNORECASE)
            for value in matches[0]
        )
        if not valid:
            return count, "error", "above normal maximum 3000; split or record one concrete header exception"
        reason, owner, trigger = (value.strip() for value in matches[0])
        return count, "exception", f"reason={reason}; owner={owner}; split-trigger={trigger}; verify justification in task"
    if count >= REVIEW_AT:
        return count, "review", "assess cohesive extraction before further growth; record decision in task"
    return count, "pass", "within ordinary size limit"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="Explicit handwritten code paths; no recursive scan or auto-exclusions.")
    args = parser.parse_args()
    failed = False
    for path in dict.fromkeys(args.files):
        try:
            count, status, detail = inspect_file(path)
        except (OSError, UnicodeError) as error:
            failed = True
            print(f"ERROR: {path}: cannot inspect selected code file: {error}")
            continue
        failed |= status == "error"
        print(f"{status.upper()}: {path}: {count} lines; {detail}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())

"""Regenerate the committed public schemas in ``schemas/`` from the domain models.

Usage::

    uv run --frozen python scripts/export_schemas.py           # write the files
    uv run --frozen python scripts/export_schemas.py --check   # exit 1 when a file is stale

Writes ``run.schema.json`` (``bia.run/1``), ``events.schema.json``
(``bia.events/1``) and ``openapi.json``, and verifies that ``measurements.md``
documents every column of ``bia.measurements/1``. Same code as
``bia export-schemas``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bioimage_agent.api.schema_export import MEASUREMENTS_DOC, export_schemas  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=ROOT / "schemas", help="Output directory (default: schemas/).")
    parser.add_argument("--check", action="store_true", help="Compare instead of writing; exit 1 on drift.")
    args = parser.parse_args(argv)

    result = export_schemas(args.out, check=args.check, require_measurements_doc=True)
    for path in result.written:
        print(f"wrote {path}")
    for path in result.stale:
        print(f"out of date: {path} (run scripts/export_schemas.py)", file=sys.stderr)
    if result.missing_columns:
        doc = args.out / MEASUREMENTS_DOC
        print(f"{doc} does not document: {', '.join(result.missing_columns)}", file=sys.stderr)
    if result.ok and args.check:
        print("schemas are up to date")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

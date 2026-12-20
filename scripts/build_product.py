"""Build and verify Bioimage Agent Studio from a checkout, failing fast.

``build.bat`` (generated from ``docs/project-entrypoints.json``), ``build.sh``
and CI call this script. It runs, in order and from the project root:

1. ``uv sync --frozen --extra tracking --extra napari --extra microscope``
                                             Python environment from ``uv.lock`` with the MLflow,
                                             napari (Qt) and vendor-reader extras, so the napari layer
                                             and Bio-Formats tests run locally; CI installs
                                             ``--extra tracking`` only and skips or adapts them
2. ``pnpm install --frozen-lockfile`` (web/)  web dependencies from ``pnpm-lock.yaml``
3. ``node web/scripts/check-catalogs.mjs``    English and Russian catalogs parse and match
4. ``ruff check ...``                         lint of the product sources and scripts
5. ``ruff format --check ...``                formatting of the same paths
6. ``pnpm --dir web lint``                    ESLint of the web client, its tests and tooling
7. ``pytest tests/product``                   Python tests
8. ``pnpm --dir web test``                    web unit tests (vitest)
9. ``pnpm --dir web build``                   static client into ``web/dist``

The CI ``lint`` job (.github/workflows/ci.yml) runs steps 3 to 6 with the same
paths, so a local build and CI agree on lint.

Required tools are located before the first step; a missing tool stops the
build with an exact install command. The first failing step stops the build
and its exit code becomes the exit code of this script.

The script uses only the standard library so that it runs before the project
environment exists (the launchers fall back to any available Python).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXIT_PRECONDITION = 2
EXIT_TOOL_MISSING = 9009 if os.name == "nt" else 127
EXIT_INTERRUPTED = 130

MIN_NODE = (22, 12)

# Files whose absence means the checkout is incomplete; checked before any step runs.
REQUIRED_FILES = (
    "pyproject.toml",
    "uv.lock",
    "web/package.json",
    "web/pnpm-lock.yaml",
    "web/scripts/check-catalogs.mjs",
    "web/src/locales/en.json",
    "web/src/locales/ru.json",
)

LINT_PATHS = (
    "src",
    "tests/product",
    "scripts/build_product.py",
    "scripts/export_schemas.py",
    "scripts/mcp_smoke.py",
    "scripts/make_dense_fixture.py",
    "scripts/classifier_examples.py",
)

INSTALL_HINTS = {
    "uv": (
        "Install uv: Windows PowerShell: "
        'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
        " (or: winget install --id astral-sh.uv -e); "
        "Linux/macOS: curl -LsSf https://astral.sh/uv/install.sh | sh"
    ),
    "node": (
        "Install Node.js 22.12 or newer (LTS): Windows: winget install --id OpenJS.NodeJS.LTS -e; "
        "Linux/macOS: https://nodejs.org/en/download"
    ),
    "pnpm": (
        "Enable pnpm through Corepack (bundled with Node.js 22 and 24): corepack enable pnpm "
        "(or: npm install --global pnpm@10); the version is pinned by web/package.json packageManager"
    ),
}


class BuildError(Exception):
    """A build precondition failed; ``code`` becomes the process exit code."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Step:
    title: str
    argv: tuple[str, ...]
    cwd: Path


def find_tool(name: str) -> str:
    """Absolute path of an executable on PATH (resolves ``pnpm.cmd`` on Windows)."""
    path = shutil.which(name)
    if path is None:
        raise BuildError(f"Required tool '{name}' was not found on PATH. {INSTALL_HINTS[name]}", EXIT_TOOL_MISSING)
    return path


def parse_node_version(text: str) -> tuple[int, int] | None:
    match = re.match(r"\s*v?(\d+)\.(\d+)", text)
    return (int(match[1]), int(match[2])) if match else None


def check_node_version(node: str) -> None:
    result = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30, check=False)
    version = parse_node_version(result.stdout) if result.returncode == 0 else None
    if version is None:
        raise BuildError(f"Could not read the Node.js version from '{node} --version'.", EXIT_TOOL_MISSING)
    if version < MIN_NODE:
        found = result.stdout.strip()
        raise BuildError(
            f"Node.js {MIN_NODE[0]}.{MIN_NODE[1]} or newer is required, found {found}. {INSTALL_HINTS['node']}",
            EXIT_TOOL_MISSING,
        )


def check_required_files(root: Path) -> None:
    missing = [name for name in REQUIRED_FILES if not (root / name).is_file()]
    if missing:
        raise BuildError("Missing required project files: " + ", ".join(missing), EXIT_PRECONDITION)


def plan(root: Path, uv: str, pnpm: str, node: str) -> list[Step]:
    web = root / "web"
    tool = (uv, "run", "--frozen", "--no-sync")
    return [
        Step(
            "Python environment (uv sync --frozen --extra tracking --extra napari --extra microscope)",
            (uv, "sync", "--frozen", "--extra", "tracking", "--extra", "napari", "--extra", "microscope"),
            root,
        ),
        Step("Web dependencies (pnpm install --frozen-lockfile)", (pnpm, "install", "--frozen-lockfile"), web),
        Step("UI catalog check", (node, str(root / "web/scripts/check-catalogs.mjs")), root),
        Step("Lint (ruff)", (*tool, "ruff", "check", *LINT_PATHS), root),
        Step("Format check (ruff format --check)", (*tool, "ruff", "format", "--check", *LINT_PATHS), root),
        Step("Web lint (ESLint)", (pnpm, "--dir", "web", "lint"), root),
        Step("Python tests (pytest)", (*tool, "pytest", "tests/product"), root),
        Step("Web unit tests (vitest)", (pnpm, "--dir", "web", "test"), root),
        Step("Web client build (web/dist)", (pnpm, "--dir", "web", "build"), root),
    ]


def display(argv: tuple[str, ...]) -> str:
    """Readable command line: executable by name, arguments quoted only when needed."""
    head = Path(argv[0]).stem if os.path.isabs(argv[0]) else argv[0]
    return subprocess.list2cmdline([head, *argv[1:]])


def exit_status(returncode: int) -> int:
    """Map a child status to a process exit code; POSIX signals become 128 + signal."""
    return 128 - returncode if returncode < 0 else returncode


def run_steps(steps: list[Step], env: dict[str, str]) -> int:
    total = len(steps)
    started = time.monotonic()
    for index, step in enumerate(steps, start=1):
        label = f"[{index}/{total}] {step.title}"
        print(f"\n==> {label}\n    $ {display(step.argv)}", flush=True)
        began = time.monotonic()
        returncode = subprocess.run(step.argv, cwd=step.cwd, env=env, check=False).returncode
        elapsed = time.monotonic() - began
        if returncode != 0:
            code = exit_status(returncode)
            print(f"\n!!! {label} failed with exit code {code} after {elapsed:.1f} s", file=sys.stderr, flush=True)
            return code
        print(f"<== {label} passed in {elapsed:.1f} s", flush=True)
    print(
        f"\nBuild passed: {total} steps in {time.monotonic() - started:.1f} s. Start the Studio with run.bat or "
        "./run.sh.",
        flush=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n")[0],
        epilog="Exit codes: 0 success; the failing step's code; 2 missing project files; "
        f"{EXIT_TOOL_MISSING} missing tool; 130 interrupted.",
    )
    parser.parse_args(argv)
    try:
        check_required_files(ROOT)
        uv, pnpm, node = find_tool("uv"), find_tool("pnpm"), find_tool("node")
        check_node_version(node)
        env = dict(os.environ)
        # A Corepack pnpm shim must not wait for an interactive download confirmation.
        env.setdefault("COREPACK_ENABLE_DOWNLOAD_PROMPT", "0")
        return run_steps(plan(ROOT, uv, pnpm, node), env)
    except BuildError as exc:
        print(f"build error: {exc}", file=sys.stderr, flush=True)
        return exc.code
    except KeyboardInterrupt:
        print("\nbuild interrupted", file=sys.stderr, flush=True)
        return EXIT_INTERRUPTED


if __name__ == "__main__":
    raise SystemExit(main())

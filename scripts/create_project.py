"""Copy the template into a new project without local state or tool artifacts."""
from __future__ import annotations

import argparse
from pathlib import Path
import os
import shutil
import stat
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = frozenset({
    '.git', '.agent', '.venv', 'venv', '__pycache__', '.pytest_cache',
    '.headroom', '.codebase-memory', 'graphify-out', 'node_modules',
    'target', 'dist', 'build', 'artifacts', '.obsidian', '.obsidian-mcp',
    # Clean Desk quarantine: one project's leftovers must not seed the next.
    '_trash',
})


# Claude Code machine-local state; shared .claude/skills pointers are copied.
CLAUDE_LOCAL = (('.claude', 'settings.local.json'), ('.claude', 'worktrees'))


def excluded(relative: Path) -> bool:
    parts = tuple(part.casefold() for part in relative.parts)
    if any(part in EXCLUDED_DIRS for part in parts):
        return True
    if any(parts[:len(prefix)] == prefix for prefix in CLAUDE_LOCAL):
        return True
    name = relative.name.casefold()
    return (name in {'.env', '.ds_store', 'thumbs.db', 'claude.local.md'}
            or name.startswith('.env.') and name != '.env.example'
            or relative.suffix.casefold() in {'.pyc', '.pyo'})


def filesystem_link(path: Path) -> bool:
    """Reject Windows junctions as well as symlinks, including on Python 3.10."""
    attributes = getattr(path.lstat(), 'st_file_attributes', 0)
    return path.is_symlink() or bool(attributes & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0))


def inventory(source: Path) -> list[Path]:
    """Do not follow symlinks: a template must not copy an unrelated directory."""
    files = []
    def read_error(error):
        raise error
    for folder, directories, names in os.walk(source, followlinks=False, onerror=read_error):
        base = Path(folder)
        directories[:] = sorted(
            name for name in directories
            if not excluded((base / name).relative_to(source))
        )
        for name in directories + names:
            path = base / name
            relative = path.relative_to(source)
            if excluded(relative):
                continue
            if filesystem_link(path):
                raise ValueError(f'template contains a filesystem link: {relative}')
            if path.is_file():
                files.append(relative)
    return sorted(files)


def cleanup_stage(stage: Path, parent: Path) -> None:
    resolved = stage.resolve()
    # CRITICAL: recursive deletion is limited to our checked staging directory.
    # A wrong target could remove user data; verify parent and generated prefix.
    if resolved.parent != parent or not resolved.name.startswith('.project-stage-'):
        raise RuntimeError('refusing cleanup outside the staging boundary')

    def readonly_retry(function, name, error):
        path = Path(name)
        if (not isinstance(error[1], PermissionError)
                or not path.resolve().is_relative_to(resolved)
                or filesystem_link(path)):
            raise error[1]
        attributes = getattr(path.stat(), 'st_file_attributes', 0)
        if not attributes & getattr(stat, 'FILE_ATTRIBUTE_READONLY', 0):
            raise error[1]
        path.chmod(path.stat().st_mode | stat.S_IWUSR)
        function(name)

    shutil.rmtree(resolved, onerror=readonly_retry)


def create(source: Path, target: Path, *, dry_run: bool = False) -> int:
    source = source.resolve(strict=True)
    # Resolve the parent separately so an existing destination link is rejected.
    target = target.absolute()
    if target.exists() or target.is_symlink():
        raise ValueError(f'destination already exists: {target}')
    target = target.parent.resolve(strict=True) / target.name
    if target == source or target.is_relative_to(source):
        raise ValueError('destination must be outside the template')
    files = inventory(source)
    if not files or not (source / 'AGENTS.md').is_file():
        raise ValueError('source is not an application project template')
    if dry_run:
        return len(files)
    stage = Path(tempfile.mkdtemp(prefix='.project-stage-', dir=target.parent))
    try:
        for relative in files:
            origin = source / relative
            # Recheck after inventory to fail on a changed filesystem boundary.
            if filesystem_link(origin) or not origin.resolve().is_relative_to(source):
                raise ValueError(f'template changed during copy: {relative}')
            output = stage / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origin, output)
        if target.exists() or target.is_symlink():
            raise ValueError(f'destination appeared during copy: {target}')
        stage.rename(target)
    except BaseException as original_error:
        if stage.exists():
            try:
                cleanup_stage(stage, target.parent)
            except OSError as cleanup_error:
                raise OSError(f'{original_error}; cleanup also failed at {stage}: {cleanup_error}') from original_error
        raise
    return len(files)


def main(argv=None) -> int:
    # A completed copy must not fail while reporting a path the console cannot encode.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is not None:
            reconfigure(errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path, help='new directory; parent must exist')
    parser.add_argument('--dry-run', action='store_true', help='validate and count without writing')
    args = parser.parse_args(argv)
    try:
        count = create(ROOT, args.destination, dry_run=args.dry_run)
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Project creation failed: {exc}\n')
    action = 'Would copy' if args.dry_run else 'Copied'
    print(f'{action} {count} files to {args.destination.absolute()}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

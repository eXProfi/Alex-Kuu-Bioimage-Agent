"""One local entrypoint: parse files, check boundaries, run behavioral tests."""
from pathlib import Path
import argparse
import ast
import json
import importlib.util
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_architecture import check
from scripts.project_entrypoints import check as check_entrypoints
from scripts.validate_tasks import check as check_tasks
from scripts.validate_worker_packets import validate as check_workers
from scripts.create_project import excluded, inventory
from scripts.update_caveman import check as check_caveman, UpdateError


def skill_frontmatter(path: Path):
    """Frontmatter text that a host-specific skill pointer must mirror exactly."""
    text = path.read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    head, separator, _ = text.partition('\n---\n')
    return head if text.startswith('---\n') and separator else None


def distribution_checks():
    """Validate the distributable seed, not a future product's runtime."""
    failures = []
    text_suffixes = {'.md', '.py', '.json', '.txt', '.toml', '.bat', '.sh', '.ps1', '.yml', '.yaml'}
    for relative in inventory(ROOT):
        path = ROOT / relative
        if re.search(r'[\u0400-\u04ff]', relative.as_posix()):
            failures.append(f'non-English filename: {relative}')
        if path.suffix in text_suffixes:
            text = path.read_text(encoding='utf-8-sig')
            if re.search(r'[\u0400-\u04ff]', text):
                failures.append(f'untranslated Cyrillic text: {relative}')
    for directory in ('active', 'done', 'rolled_back'):
        folder = ROOT / 'docs/tasks' / directory
        if folder.is_dir() and any(path.name != '.gitkeep' for path in folder.iterdir()):
            failures.append(f'template contains product task history: {directory}')
    planned = list((ROOT / 'docs/tasks/planned').glob('task_*.md'))
    if len(planned) != 2:
        failures.append('template must contain exactly two planned startup seeds')
    pointers = ROOT / '.claude/skills'
    if pointers.is_dir():
        names = {p.parent.name for p in (ROOT / '.agents/skills').glob('*/SKILL.md')}
        names |= {p.parent.name for p in pointers.glob('*/SKILL.md')}
        for name in sorted(names):
            canonical = ROOT / '.agents/skills' / name / 'SKILL.md'
            pointer = pointers / name / 'SKILL.md'
            if (not canonical.is_file() or not pointer.is_file()
                    or skill_frontmatter(canonical) != skill_frontmatter(pointer)
                    or f'.agents/skills/{name}/SKILL.md' not in pointer.read_text(encoding='utf-8-sig')):
                failures.append(f'Claude Code skill pointer missing, orphaned or stale: {name}')
    try:
        check_caveman(ROOT, offline=True)
    except (OSError, ValueError, UpdateError) as exc:
        failures.append(f'Caveman integrity: {exc}')
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--distribution', action='store_true', help='also reject local artifacts in the template')
    args = parser.parse_args(argv)
    if importlib.util.find_spec('jsonschema') is None:
        print('Missing jsonschema. Install reviewed dependencies: python -m pip install -r requirements-dev.txt')
        return 2
    for directory in ('scripts', 'examples', 'tests'):
        for path in (ROOT / directory).rglob('*.py'):
            ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
    for path in (ROOT / 'docs/contracts').glob('*.json'):
        json.loads(path.read_text(encoding='utf-8'))
    for path in ROOT.rglob('*.md'):
        relative = path.relative_to(ROOT)
        if excluded(relative) or any(part.startswith('.') and part not in ('.agents', '.claude') for part in relative.parts):
            continue
        for target in re.findall(r'\]\(([^)\s]+)\)', path.read_text(encoding='utf-8')):
            if ':' not in target and not target.startswith('#'):
                assert (path.parent / target.split('#')[0]).exists(), f'broken link: {path}: {target}'
    failures = check() + check_entrypoints(ROOT) + check_tasks(ROOT) + check_workers(ROOT) + distribution_checks()
    if args.distribution:
        for path in ROOT.rglob('*'):
            relative = path.relative_to(ROOT)
            if excluded(relative):
                failures.append(f'local artifact in distribution: {relative}')
                if len(failures) >= 12:
                    break
    if failures:
        print('\n'.join(failures))
        return 1
    suite = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
    passed = unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful()
    if passed:
        print('Template checks passed. Product runtime acceptance remains project-specific.')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())

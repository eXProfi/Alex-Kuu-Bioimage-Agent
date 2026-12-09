"""Enforce the reference's static imports, independently of runtime manifests."""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
def import_targets(node, package):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    module = node.module or ''
    if node.level:
        module = importlib.util.resolve_name('.' * node.level + module, package)
    return [module, *(f'{module}.{alias.name}' for alias in node.names)]


def check_source(source: str, name: str):
    """Feature may import stdlib/own feature/public contracts, never host/sibling.

    No dynamic import/exec/eval escape in features. This is a source convention
    for trusted code, not a sandbox. Native package visibility is preferred in
    languages where it can express the same rule.
    """
    package = name if name.endswith('.__init__') else name.rsplit('.', 1)[0]
    if package.endswith('.__init__'):
        package = package.removesuffix('.__init__')
    errors = []
    for node in ast.walk(ast.parse(source)):
        for target in import_targets(node, package):
            if target == 'examples.text_app.contracts' or target.startswith('examples.text_app.contracts.'):
                continue
            if target == name or target.startswith(name + '.'):
                continue
            if target in ('examples', 'examples.text_app', 'examples.text_app.modules') or target.startswith('examples.text_app.'):
                errors.append(f'{name}:{node.lineno}: forbidden feature import {target}')
            if target in ('importlib', 'runpy') or target.startswith(('importlib.', 'runpy.')):
                errors.append(f'{name}:{node.lineno}: dynamic import bypass')
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ('__import__', 'exec', 'eval'):
            errors.append(f'{name}:{node.lineno}: dynamic code bypass')
    return errors


def check(root: Path = ROOT):
    errors = []
    for path in sorted((root / 'examples/text_app/modules').rglob('*.py')):
        name = '.'.join(path.relative_to(root).with_suffix('').parts)
        errors.extend(check_source(path.read_text(encoding='utf-8'), name))
    return errors


if __name__ == '__main__':
    failures = check()
    print('\n'.join(failures) if failures else 'reference import boundaries: passed')
    raise SystemExit(bool(failures))

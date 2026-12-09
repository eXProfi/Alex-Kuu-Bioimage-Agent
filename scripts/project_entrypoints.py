"""Generate and verify Windows launchers from reviewed native project commands.

Generation is local and uses only the standard library. Generated launchers run
native commands directly; non-Python products do not acquire a Python dependency.
The manifest is trusted executable project configuration, never user input.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'docs/project-entrypoints.json'
NAMES = ('build', 'run', 'run-mcp', 'train')
TOKEN = re.compile(r'[\x00-\x1f\x7f"%!&|<>^]')


def load_manifest(root: Path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f'duplicate manifest key: {key}')
            result[key] = value
        return result
    with (root / MANIFEST).open('rb') as stream:
        data = stream.read(65537)
    if len(data) > 65536:
        raise ValueError('entrypoint manifest exceeds 64 KiB')
    value = json.loads(data.decode('utf-8-sig'), object_pairs_hook=pairs)
    validate(value)
    if value.get('ui') is not None:
        package = root.resolve()
        resources = set()
        for locale, source in value['ui']['catalogs'].items():
            path = (package / source).resolve()
            if not path.is_relative_to(package) or not path.is_file():
                raise ValueError(f'UI catalog for {locale} must be a file inside the project: {source}')
            if path in resources:
                raise ValueError(f'UI locales must use distinct catalog files: {source}')
            resources.add(path)
    return value


def validate(value):
    fields = {'version', 'kind', 'training', 'mcp', 'commands'}
    if (not isinstance(value, dict) or not fields <= value.keys() <= fields | {'ui'}
            or type(value['version']) is not int or value['version'] != 1):
        raise ValueError('entrypoint manifest requires version 1 fields and a product UI declaration')
    if value['kind'] not in ('template-reference', 'product') or type(value['training']) is not bool:
        raise ValueError('kind must be template-reference/product; training must be boolean')
    if value['kind'] == 'product' and 'ui' not in value:
        raise ValueError('declare ui with localized catalogs for GUI/web products, or null for headless products')
    if value.get('ui') is not None:
        validate_ui(value['ui'])
    mcp = value['mcp']
    if not isinstance(mcp, dict) or set(mcp) != {'mode', 'reason'} or mcp['mode'] not in ('none', 'embedded', 'separate'):
        raise ValueError('mcp needs mode none/embedded/separate and reason')
    if not isinstance(mcp['reason'], str) or not mcp['reason'].strip():
        raise ValueError('explain MCP placement or the template exemption')
    if value['kind'] == 'product' and mcp['mode'] == 'none':
        raise ValueError('a product requires a real embedded or separate MCP entrypoint')
    commands = value['commands']
    required = {'build', 'run'}
    if value['training']:
        required.add('train')
    if mcp['mode'] == 'separate':
        required.add('run-mcp')
    if not isinstance(commands, dict) or set(commands) != required:
        raise ValueError(f'commands must match applicable entrypoints: {sorted(required)}')
    for name, command in commands.items():
        validate_command(name, command)


def validate_ui(ui):
    if not isinstance(ui, dict) or set(ui) != {'base_locale', 'catalogs', 'catalog_check'}:
        raise ValueError('ui needs base_locale, catalogs and catalog_check')
    catalogs = ui['catalogs']
    if not isinstance(catalogs, dict) or not 2 <= len(catalogs) <= 128:
        raise ValueError('UI needs complete English and Russian catalogs and may declare additional complete locales')
    for locale, source in catalogs.items():
        if (not isinstance(locale, str) or len(locale) > 64
                or not re.fullmatch(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*', locale)):
            raise ValueError('UI catalog keys must be locale tags')
        if (not isinstance(source, str) or not re.fullmatch(r'[A-Za-z0-9_./ -]{1,240}', source)
                or any(part in ('', '.', '..') or part.endswith((' ', '.')) for part in source.split('/'))):
            raise ValueError(f'UI catalog for {locale} must be a portable project-relative file path')
    tags = {locale.casefold() for locale in catalogs}
    if len(tags) != len(catalogs) or not {'en', 'ru'} <= {tag.split('-')[0] for tag in tags}:
        raise ValueError('UI needs distinct complete English (en) and Russian (ru) locale catalogs')
    if not isinstance(ui['base_locale'], str) or ui['base_locale'] not in catalogs:
        raise ValueError('UI base_locale must name a declared complete catalog')
    validate_command('catalog_check', ui['catalog_check'])
    if ui['catalog_check']['forward_args']:
        raise ValueError('catalog_check always runs without forwarded build arguments')


def validate_command(name, command):
    if not isinstance(command, dict) or set(command) != {'argv', 'batch', 'forward_args'}:
        raise ValueError(f'{name}: declare argv, batch and forward_args')
    if type(command['batch']) is not bool or type(command['forward_args']) is not bool:
        raise ValueError(f'{name}: batch and forward_args must be booleans')
    argv = command['argv']
    if not isinstance(argv, list) or not 1 <= len(argv) <= 64:
        raise ValueError(f'{name}: argv needs 1..64 tokens')
    for index, token in enumerate(argv):
        if not isinstance(token, str) or not token or len(token) > 2048 or TOKEN.search(token):
            raise ValueError(f'{name}: unsupported shell/control characters in token')
        if token == '{python}':
            if index != 0 or command['batch']:
                raise ValueError('{python} is only a native executable token')
        elif '{' in token or '}' in token:
            if not token.startswith('{root}') or any(c in token[6:] for c in '{}'):
                raise ValueError('only a leading {root} placeholder is supported')
            relative = token[6:].replace('\\', '/')
            if not relative or relative.startswith('/') or '..' in relative.split('/') or ':' in relative:
                raise ValueError('{root} must address a contained project path')
        elif re.match(r'^(?:[A-Za-z]:|/|\\)', token):
            raise ValueError('private absolute paths are not portable; use {root}')
    is_batch = argv[0].lower().endswith(('.bat', '.cmd'))
    if command['batch'] != is_batch:
        raise ValueError(f'{name}: batch must match the .bat/.cmd executable suffix')


def invocation(command):
    tokens = []
    for token in command['argv']:
        if token == '{python}':
            tokens.append('"%PROJECT_PYTHON%" %PROJECT_PYTHON_FLAGS%')
        else:
            if token.startswith('{root}'):
                token = '%~dp0' + token[6:].replace('/', '\\')
            tokens.append('"' + token + '"')
    prefix = 'call ' if command['batch'] else ''
    suffix = ' %*' if command['forward_args'] else ''
    return prefix + ' '.join(tokens) + suffix


def render(command, ui=None):
    lines = ['@echo off', 'setlocal DisableDelayedExpansion', 'pushd "%~dp0"',
             'if errorlevel 1 exit /b 1']
    catalog_check = ui['catalog_check'] if ui else None
    needs_python = (command['argv'][0] == '{python}' or
                    catalog_check is not None and catalog_check['argv'][0] == '{python}')
    if ui:
        for locale, source in ui['catalogs'].items():
            resource = source.replace('/', '\\')
            lines.extend([
                f'if not exist "%~dp0{resource}" (',
                f'    >&2 echo Missing required UI catalog for {locale}: {source}',
                '    popd', '    exit /b 2', ')',
            ])
    if needs_python:
        lines.extend([
            'set "PROJECT_PYTHON="', 'set "PROJECT_PYTHON_FLAGS="',
            'if exist "%~dp0.venv\\Scripts\\python.exe" set "PROJECT_PYTHON=%~dp0.venv\\Scripts\\python.exe"',
            'if defined PROJECT_PYTHON goto python_ready',
            'where python >nul 2>nul',
            'if not errorlevel 1 set "PROJECT_PYTHON=python"',
            'if defined PROJECT_PYTHON goto python_ready',
            'where py >nul 2>nul',
            'if errorlevel 1 goto python_missing',
            'set "PROJECT_PYTHON=py"', 'set "PROJECT_PYTHON_FLAGS=-3"',
            ':python_ready',
        ])
    if catalog_check:
        lines.extend([invocation(catalog_check), 'set "PROJECT_EXIT_CODE=%ERRORLEVEL%"',
                      'if not "%PROJECT_EXIT_CODE%"=="0" goto build_done'])
    lines.extend([invocation(command), 'set "PROJECT_EXIT_CODE=%ERRORLEVEL%"'])
    if catalog_check:
        lines.append(':build_done')
    lines.extend(['popd', 'exit /b %PROJECT_EXIT_CODE%'])
    if needs_python:
        lines.extend([':python_missing',
                      '>&2 echo Python is unavailable. Install Python 3.10+ or create .venv in the project.',
                      'popd', 'exit /b 9009'])
    # ASCII commands make BAT decoding independent of the current Windows code page.
    # Unicode project paths and user arguments are expanded by cmd at runtime.
    return ('\r\n'.join(lines) + '\r\n').encode('ascii')


def expected(root: Path):
    value = load_manifest(root)
    return {name + '.bat': render(command, value.get('ui') if name == 'build' else None)
            for name, command in value['commands'].items()}


def check(root: Path):
    wanted = expected(root)
    problems = []
    for name, content in wanted.items():
        path = root / name
        if not path.is_file():
            problems.append(f'missing launcher: {name}')
        elif path.is_symlink() or path.read_bytes() != content:
            problems.append(f'launcher differs from reviewed manifest: {name}')
    for name in NAMES:
        if name + '.bat' not in wanted and (root / (name + '.bat')).exists():
            problems.append(f'non-applicable launcher remains: {name}.bat; inspect before removing')
    return problems


def generate(root: Path, replace=False):
    wanted = expected(root)
    # Preflight every destination before writing any file. Never follow symlinks.
    for name, content in wanted.items():
        path = root / name
        if path.is_symlink():
            raise ValueError(f'refusing symlink destination: {name}')
        if path.exists() and path.read_bytes() != content and not replace:
            raise ValueError(f'{name} exists; inspect it before explicit --replace')
    for name, content in wanted.items():
        (root / name).write_bytes(content)
    return list(wanted)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('generate', 'check'))
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--replace', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.command == 'generate':
            print('generated: ' + ', '.join(generate(args.root.resolve(), args.replace)))
        else:
            problems = check(args.root.resolve())
            print('\n'.join(problems) if problems else 'Windows entrypoints: passed')
            return 1 if problems else 0
        return 0
    except (OSError, ValueError) as exc:
        print(f'entrypoint error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

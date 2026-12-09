"""Bounded snapshot packet builder and thin stdio worker launcher.

Builds a single deterministic ``TaskRequest`` JSON for an explicitly selected API
worker from an existing task markdown file plus an explicit trusted checks
document. No environment, secrets, or arbitrary filesystem scan is embedded.

CLI:
    python scripts/deepseek_task.py --project ROOT --task TASK.md \
        --checks checks.json --output OUT [--run --worker-python PY]

Offline (default) mode creates a NEW output directory containing
``request.json`` and prints compact JSON metadata only (never file contents).
``--run`` additionally launches the worker module ``deepseek_mcp.task_client``
via ``[worker-python, -m, ...]`` with ``shell=False`` and propagates its return
code. Results are never auto-applied.
"""
import argparse
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

MAX_FILES = 32
# Pinned SDK 0.8.3 contracts.ContextFile/TaskRequest use Unicode characters,
# not completion tokens. Four UTF-8 bytes per code point bounds the initial read.
MAX_CONTEXT_CHARS = 160000
MAX_FILE_BYTES = MAX_CONTEXT_CHARS * 4
MAX_TOTAL_BYTES = MAX_FILE_BYTES
MAX_COMMANDS = 3
MAX_TIMEOUT = 180
MAX_OBJECTIVE = 16000
MAX_NAME_CHARS = 255
DEFAULT_OUTPUT_TOKENS = 131072
MIN_OUTPUT_TOKENS = 128
MAX_OUTPUT_TOKENS = 393216
DEFAULT_OUTPUT_FORMAT = 'unified_diff'
ALLOWED_EXECUTORS = frozenset({'deepseek', 'deepseek-flash'})
FIELD_ORDER = ('Executor', 'Wave', 'Writable files', 'Read-only files',
               'Exclusive resources', 'Depends on', 'Contract',
               'Acceptance command', 'Integration owner')
VERIFICATION_KINDS = ('python-unittest', 'cargo-test')
TASK_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')
FORBIDDEN_PARTS = frozenset({'.git', '.env'})
FORBIDDEN_NAMES = frozenset({'credentials', 'credential', 'secrets', 'secret',
                             'id_rsa', 'id_ed25519', '.npmrc', '.netrc', '.env'})
SECRET_PREFIX = '.env'
WINDOWS_RESERVED = frozenset(
    {'con', 'prn', 'aux', 'nul', 'clock$'} |
    {'com%d' % i for i in range(0, 10)} |
    {'lpt%d' % i for i in range(0, 10)})
WINDOWS_SPECIAL = frozenset('<>|"')
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]')
GLOB_CHARS = frozenset('*?[]{}')


class PacketError(ValueError):
    """Expected input failure; surfaced concisely to the caller."""


def _is_relative_to(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _task_id_from(task):
    slug = re.sub(r'[^A-Za-z0-9._-]+', '-', task.stem).strip('.-_')[:80]
    if not TASK_ID_RE.match(slug):
        raise PacketError('cannot derive a valid task_id from %r' % task.name)
    return slug


def _safe_relative(value, label):
    if not isinstance(value, str) or not value:
        raise PacketError('%s must be a non-empty string' % label)
    if CONTROL_RE.search(value) or '\\' in value or ':' in value:
        raise PacketError('unsafe %s %r' % (label, value))
    if value.startswith('/') or re.match(r'^[A-Za-z]:', value):
        raise PacketError('absolute %s %r' % (label, value))
    if '..' in value.split('/'):
        raise PacketError('traversal in %s %r' % (label, value))
    return _validate_relpath(value)


def _python_command(command, readonly):
    # [python, -m, unittest, discover, -s, REL_DIR, -p, REL_FILE_GLOB]
    if (len(command) != 8 or command[0] != 'python'
            or command[1:5] != ['-m', 'unittest', 'discover', '-s']
            or command[6] != '-p'):
        raise PacketError('python-unittest command has unexpected shape')
    start_dir = _safe_relative(command[5], 'start dir')
    pattern = command[7]
    if (not pattern or '/' in pattern or '\\' in pattern or any(c in pattern for c in '*?[]')
            or CONTROL_RE.search(pattern) or not pattern.endswith('.py')):
        raise PacketError('pattern must name one exact python test filename')
    prefix = start_dir.rstrip('/') + '/'
    if not any(relpath.startswith(prefix) and
               fnmatch.fnmatchcase(Path(relpath).name, pattern)
               for relpath in readonly):
        raise PacketError('python start dir %r is not a declared test path' % start_dir)


def _cargo_command(command, readonly):
    # [cargo, test, --offline, --manifest-path, REL_Cargo.toml, --lib, [filter]]
    if not 6 <= len(command) <= 7:
        raise PacketError('cargo-test command has unexpected shape')
    if command[:3] != ['cargo', 'test', '--offline'] or command[3] != '--manifest-path' or command[5] != '--lib':
        raise PacketError('cargo-test command has unexpected shape')
    manifest = _safe_relative(command[4], 'manifest path')
    if not manifest.endswith('Cargo.toml'):
        raise PacketError('cargo-test requires a Cargo.toml manifest')
    if manifest not in readonly:
        raise PacketError('cargo manifest %r is not a declared test path' % manifest)
    if len(command) == 7:
        flt = command[6]
        if not re.fullmatch(r'[A-Za-z0-9_:]+', flt):
            raise PacketError('unsafe cargo filter %r' % flt)


def _load_checks(checks, readonly):
    if not isinstance(checks, dict):
        raise PacketError('checks must be a JSON object')
    commands = checks.get('test_commands')
    verification = checks.get('verification')
    if verification is None:
        return _load_unverified_checks(checks, commands)
    if 'verification_reason' in checks:
        raise PacketError('verification_reason is only valid with null verification')
    if not isinstance(commands, list) or not 1 <= len(commands) <= MAX_COMMANDS:
        raise PacketError('test_commands must be a list of 1..%d entries' % MAX_COMMANDS)
    if not isinstance(verification, dict):
        raise PacketError('verification must be a JSON object')
    kind = verification.get('kind')
    if kind not in VERIFICATION_KINDS:
        raise PacketError('verification.kind must be one of %s' % (VERIFICATION_KINDS,))
    timeout = verification.get('timeout_seconds')
    if isinstance(timeout, bool) or not isinstance(timeout, int) or not 1 <= timeout <= MAX_TIMEOUT:
        raise PacketError('verification.timeout_seconds must be an integer 1..%d' % MAX_TIMEOUT)
    normalized = []
    for command in commands:
        if (not isinstance(command, list) or not command
                or not all(isinstance(p, str) for p in command)):
            raise PacketError('each test command must be a non-empty list of strings')
        if any(not arg.strip() or len(arg) > 4000 for arg in command):
            raise PacketError('SDK test argv must be nonempty and at most 4000 characters')
        if kind == 'python-unittest':
            _python_command(command, readonly)
        else:
            _cargo_command(command, readonly)
        normalized.append(list(command))
    return {'test_commands': normalized,
            'verification': {'kind': kind, 'timeout_seconds': timeout},
            'verification_reason': None}


def _load_unverified_checks(checks, commands):
    if 'verification_reason' not in checks:
        raise PacketError('verification_reason is required when verification is null')
    reason = checks['verification_reason']
    if not isinstance(reason, str):
        raise PacketError('verification_reason must be a string')
    reason = reason.strip()
    if not reason:
        raise PacketError('verification_reason must not be blank')
    if commands != []:
        raise PacketError('test_commands must be empty when verification is null')
    return {'test_commands': [], 'verification': None,
            'verification_reason': reason}


def _parse_packet(text):
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == '## Execution Packet']
    if len(starts) != 1:
        raise PacketError('task must contain exactly one ## Execution Packet table')
    index = starts[0] + 1
    while (index < len(lines) and not lines[index].lstrip().startswith('|')
           and not lines[index].startswith('## ')):
        index += 1
    if index >= len(lines) or not lines[index].lstrip().startswith('|'):
        raise PacketError('Execution Packet table missing')
    header = False
    fields = {}
    while index < len(lines) and lines[index].lstrip().startswith('|'):
        cells = [c.strip() for c in lines[index].strip().strip('|').split('|')]
        if not header:
            if [c.lower() for c in cells] != ['field', 'value']:
                raise PacketError('Execution Packet header must be Field/Value')
            header = True
            index += 1
            continue
        if set(''.join(cells)) <= set('-: '):
            index += 1
            continue
        if len(cells) != 2 or not cells[0]:
            raise PacketError('malformed Execution Packet row')
        if cells[0] in fields:
            raise PacketError('duplicate Execution Packet field %r' % cells[0])
        fields[cells[0]] = cells[1]
        index += 1
    missing = [name for name in FIELD_ORDER if name not in fields]
    if missing:
        raise PacketError('missing Execution Packet fields: %s' % ', '.join(missing))
    return fields


def _validate_relpath(raw):
    if not isinstance(raw, str) or not raw:
        raise PacketError('paths must be non-empty strings')
    if CONTROL_RE.search(raw):
        raise PacketError('path contains control characters: %r' % raw)
    if '\\' in raw:
        raise PacketError('backslash paths are not allowed: %r' % raw)
    if GLOB_CHARS & set(raw):
        raise PacketError('glob patterns are not allowed: %r' % raw)
    if ':' in raw:
        raise PacketError('ADS/absolute paths are not allowed: %r' % raw)
    if raw.startswith('/') or re.match(r'^[A-Za-z]:', raw):
        raise PacketError('absolute paths are not allowed: %r' % raw)
    parts = raw.split('/')
    for part in parts:
        if len(part.encode('utf-16-le')) // 2 > MAX_NAME_CHARS:
            raise PacketError('component exceeds 255 UTF-16 units: %r' % raw)
        if part in ('', '.', '..'):
            raise PacketError('unsafe path segment in %r' % raw)
        if part.endswith('.') or part.endswith(' '):
            raise PacketError('Windows trailing alias in %r' % raw)
        if WINDOWS_SPECIAL & set(part):
            raise PacketError('reserved character in %r' % raw)
        lowered = part.lower()
        if lowered in FORBIDDEN_PARTS or lowered in FORBIDDEN_NAMES:
            raise PacketError('forbidden path %r' % raw)
        if lowered == SECRET_PREFIX or lowered.startswith(SECRET_PREFIX + '.'):
            raise PacketError('secret .env path %r' % raw)
        base = lowered.split('.', 1)[0].rstrip('. ')
        if base in WINDOWS_RESERVED or re.fullmatch(r'(com|lpt)[\u00b9\u00b2\u00b3]', base):
            raise PacketError('reserved Windows device name in %r' % raw)
    return '/'.join(parts)


def _parse_path_list(field, name):
    try:
        value = json.loads(field)
    except (TypeError, ValueError):
        raise PacketError('%s must be a JSON array' % name)
    if not isinstance(value, list):
        raise PacketError('%s must be a JSON array' % name)
    return [_validate_relpath(item) for item in value]


def _safe_target(root, relpath):
    # CRITICAL: reject aliases before reading snapshots. A harmless-looking
    # source symlink could otherwise disclose an excluded credential inside root.
    current = root
    for part in relpath.split('/'):
        current = current / part
        is_junction = getattr(current, 'is_junction', None)
        if current.is_symlink() or (is_junction is not None and is_junction()):
            raise PacketError('symlink/junction component rejected: %r' % relpath)
    target = root / relpath
    resolved_root = root.resolve()
    try:
        resolved = target.resolve()
    except OSError:
        raise PacketError('unresolvable path %r' % relpath)
    if not _is_relative_to(resolved, resolved_root):
        raise PacketError('path escapes project root: %r' % relpath)
    return target


def _criteria(fields):
    criteria = [c.strip() for c in (fields['Contract'], fields['Acceptance command']) if c.strip()]
    constraints = [c.strip() for c in (fields['Exclusive resources'], fields['Depends on']) if c.strip()]
    if any(len(value) > 4000 for value in criteria + constraints):
        raise PacketError('SDK task instructions must not exceed 4000 characters each')
    return criteria, constraints


def _output_tokens(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PacketError('max_output_tokens must be an integer')
    if not MIN_OUTPUT_TOKENS <= value <= MAX_OUTPUT_TOKENS:
        raise PacketError('max_output_tokens must be within %d..%d'
                          % (MIN_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS))
    return value


def build_request(project, task, checks,
                  max_output_tokens=DEFAULT_OUTPUT_TOKENS):
    """Return a bounded TaskRequest dict; raise ValueError on expected failures."""
    try:
        tokens = _output_tokens(max_output_tokens)
        return _build_request(Path(project), Path(task), checks, tokens)
    except PacketError as exc:
        raise ValueError(str(exc)) from None


def _build_request(project, task, checks,
                   max_output_tokens=DEFAULT_OUTPUT_TOKENS):
    project = project.resolve()
    if not project.is_dir():
        raise PacketError('project root is not a directory: %s' % project)
    if not task.is_file():
        raise PacketError('task file not found: %s' % task)
    try:
        text = task.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        raise PacketError('task file must be UTF-8 text')
    objective = text.strip()
    if not objective:
        raise PacketError('task objective is empty')
    if len(objective) > MAX_OBJECTIVE:
        raise PacketError('task objective exceeds %d characters' % MAX_OBJECTIVE)
    fields = _parse_packet(text)
    if fields['Executor'] not in ALLOWED_EXECUTORS:
        raise PacketError('executor must explicitly select deepseek or deepseek-flash')
    writable = _parse_path_list(fields['Writable files'], 'Writable files')
    readonly = _parse_path_list(fields['Read-only files'], 'Read-only files')
    if not writable:
        raise PacketError('Writable files must be non-empty')
    seen = set()
    for relpath in writable + readonly:
        key = relpath.casefold()
        if key in seen:
            raise PacketError('duplicate or overlapping path %r' % relpath)
        seen.add(key)
    if len(seen) > MAX_FILES:
        raise PacketError('packet declares more than %d files' % MAX_FILES)
    checks = _load_checks(checks, readonly)
    acceptance, constraints = _criteria(fields)
    if not acceptance:
        raise PacketError('acceptance criteria are empty')
    if checks['verification'] is None:
        constraints.append('LEAD_VERIFICATION_REQUIRED: ' + checks['verification_reason'])

    writable_set = set(writable)
    context = []
    total = 0
    total_chars = 0
    for relpath in readonly + writable:
        target = _safe_target(project, relpath)
        if target.exists() and not target.is_file():
            raise PacketError('not a regular file: %r' % relpath)
        if relpath in writable_set and not target.exists():
            context.append({'path': relpath, 'content': None, 'sha256': None})
            continue
        try:
            with target.open('rb') as snapshot:
                data = snapshot.read(MAX_FILE_BYTES + 1)
        except OSError:
            raise PacketError('cannot read file %r' % relpath)
        if len(data) > MAX_FILE_BYTES:
            raise PacketError('file exceeds SDK UTF-8 snapshot safety limit: %r' % relpath)
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise PacketError('aggregate snapshot exceeds SDK UTF-8 safety limit')
        try:
            content = data.decode('utf-8')
        except UnicodeDecodeError:
            raise PacketError('file must be UTF-8 text: %r' % relpath)
        if '\x00' in content:
            raise PacketError('SDK context must not contain NUL: %r' % relpath)
        if len(content) > MAX_CONTEXT_CHARS:
            raise PacketError('file exceeds SDK 160000-character context limit: %r' % relpath)
        total_chars += len(content)
        if total_chars > MAX_CONTEXT_CHARS:
            raise PacketError('aggregate context exceeds SDK 160000-character limit')
        context.append({'path': relpath, 'content': content,
                        'sha256': hashlib.sha256(data).hexdigest()})
        note = _eol_note(relpath, data)
        if note is not None:
            constraints.append(note)

    if any(not value.strip() or len(value) > 4000 for value in constraints + acceptance):
        raise PacketError('SDK task instructions must be nonempty and at most 4000 characters')
    return {
        'task_id': _task_id_from(task),
        'objective': objective,
        'context': context,
        'allowed_files': list(writable),
        'forbidden_files': list(readonly),
        'constraints': constraints,
        'acceptance_criteria': acceptance,
        'test_commands': checks['test_commands'],
        'verification': checks['verification'],
        'output_format': DEFAULT_OUTPUT_FORMAT,
        'max_output_tokens': max_output_tokens,
    }


def _eol_note(relpath, data):
    crlf = data.count(b'\r\n')
    lf = data.count(b'\n') - crlf
    cr = data.count(b'\r') - crlf
    if crlf and (lf or cr):
        return ('%s has mixed line endings; preserve CRLF anchors exactly'
                ' (do not normalize CR).') % relpath
    if crlf:
        return '%s uses CRLF line endings; preserve CR exactly' % relpath
    if cr:
        return '%s uses bare CR line endings; preserve CR exactly' % relpath
    return None


def prepare(project, task, checks, output,
            max_output_tokens=DEFAULT_OUTPUT_TOKENS):
    request = build_request(project, task, checks, max_output_tokens)
    output = Path(output)
    if output.exists():
        raise ValueError('output directory already exists: %s' % output)
    output.mkdir(parents=True)
    request_path = output / 'request.json'
    request_path.write_text(json.dumps(request, indent=2, sort_keys=True) + '\n',
                             encoding='utf-8', newline='\n')
    return request_path, request


def _metadata(path, request):
    return {
        'request': str(path),
        'task_id': request['task_id'],
        'files': len(request['context']),
        'absent': sum(1 for f in request['context'] if f['content'] is None),
        'commands': len(request['test_commands']),
        'snapshot_bytes': sum(len(f['content'].encode('utf-8'))
                              for f in request['context']
                              if f['content'] is not None),
        'verification': ('worker' if request['verification'] is not None
                         else 'lead-required'),
    }


def _run_worker(worker_python, request_path, output, project, unverified=False):
    if unverified:
        helper = Path(__file__).resolve().parent / 'deepseek_unverified_client.py'
        command = [worker_python, str(helper),
                   '--request', str(request_path),
                   '--output', str(output / 'result'),
                   '--project', str(project)]
    else:
        command = [worker_python, '-m', 'deepseek_mcp.task_client',
                   '--request', str(request_path),
                   '--output', str(output / 'result'),
                   '--project', str(project)]
    environment = os.environ.copy()
    environment.setdefault('DEEPSEEK_DATA_DIR', str(Path(project).resolve() / '.agent/deepseek/data'))
    # Preserve explicit operator model/reasoning settings. The immutable backend
    # validates supported values; this adapter must not silently replace them.
    result = subprocess.run(command, shell=False, check=False, env=environment)
    return result.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Build and optionally launch a bounded optional DeepSeek packet.')
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--task', required=True, type=Path)
    parser.add_argument('--checks', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--max-output-tokens', type=int,
                        default=DEFAULT_OUTPUT_TOKENS,
                        metavar='%d..%d' % (MIN_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS))
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--worker-python', type=Path)
    args = parser.parse_args(argv)
    if not MIN_OUTPUT_TOKENS <= args.max_output_tokens <= MAX_OUTPUT_TOKENS:
        parser.error('--max-output-tokens must be %d..%d'
                     % (MIN_OUTPUT_TOKENS, MAX_OUTPUT_TOKENS))
    if args.run:
        if args.worker_python is None:
            parser.error('--run requires --worker-python')
        if not args.worker_python.is_absolute() or not args.worker_python.is_file():
            parser.error('--worker-python must be an existing absolute file')
    try:
        checks = json.loads(args.checks.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print('error: cannot read checks: %s' % exc, file=sys.stderr)
        return 2
    try:
        request_path, request = prepare(args.project, args.task, checks,
                                        args.output, args.max_output_tokens)
    except (ValueError, OSError) as exc:
        print('error: %s' % exc, file=sys.stderr)
        return 2
    print(json.dumps(_metadata(request_path, request), sort_keys=True))
    if args.run:
        return _run_worker(str(args.worker_python), request_path, args.output,
                            args.project.resolve(),
                            unverified=request['verification'] is None)
    return 0


if __name__ == '__main__':
    sys.exit(main())

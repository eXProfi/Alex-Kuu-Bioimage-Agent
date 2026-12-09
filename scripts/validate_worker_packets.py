"""Validate declared local worker boundaries; never dispatch, run commands or grant rights."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys

try:
    from .validate_tasks import ROOT, inventory, table_fields, unresolved
except ImportError:
    from validate_tasks import ROOT, inventory, table_fields, unresolved

PACKET = re.compile(r'^## Execution Packet[ \t]*\n(.*?)(?=^## |\Z)', re.MULTILINE | re.DOTALL)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _path(value, root):
    if (not isinstance(value, str) or not value or re.search(r'[\\:*?\x00]', value)
            or any(part in {'', '.', '..'} or part != part.rstrip(' .')
                   or re.fullmatch(r'(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', part, re.IGNORECASE)
                   for part in value.split('/'))):
        raise ValueError('paths must be exact relative files using forward slashes')
    path = root / value
    probe = root
    for component in value.split('/'):
        probe = probe / component
        try:
            info = probe.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
            raise ValueError('managed file boundaries must not contain links or reparse points')
    if not path.resolve().is_relative_to(root.resolve()) or path.is_dir():
        raise ValueError('file boundary escapes root or names a directory')
    return value.casefold()


def array(value, *, root=None):
    values = json.loads(value, object_pairs_hook=_object)
    if not isinstance(values, list) or any(not isinstance(item, str) or not item for item in values):
        raise ValueError('expected a JSON string array')
    result = {_path(item, root) if root is not None else item.casefold() for item in values}
    if len(result) != len(values):
        raise ValueError('duplicate or case-aliased entries')
    return result


def validate(root: Path, wave: str | None = None):
    root = root.resolve()
    records, errors = inventory(root)
    tasks = {identity: (status, root / path) for identity, _, status, path in records}
    selected = []
    for identity, (status, path) in tasks.items():
        if status not in {'planned', 'active'}:
            continue
        sections = PACKET.findall(path.read_text(encoding='utf-8'))
        fields, problems = table_fields(sections[0], 'Execution Packet') if len(sections) == 1 else ({}, [])
        if (wave is None and status == 'active' and sections) or (wave is not None and fields.get('Wave') == wave):
            selected.append((identity, fields, problems, len(sections)))
    if wave is not None and (wave == 'serial' or not selected):
        return errors + ['Select a named nonempty parallel wave; serial tasks are not a batch']
    claims = []
    for identity, fields, problems, count in selected:
        errors.extend(f'{identity}: {error}' for error in problems)
        if count != 1:
            errors.append(f'{identity}: needs exactly one Execution Packet')
            continue
        executor, group = fields.get('Executor', ''), fields.get('Wave', '')
        if (unresolved(executor) or not re.fullmatch(r'[a-z][a-z0-9._-]*', executor)
                or unresolved(group) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', group)):
            errors.append(f'{identity}: choose a concrete Executor identifier and Wave')
        if executor == 'lead' and group != 'serial':
            errors.append(f'{identity}: lead integration/architecture runs serially')
        for field in ('Contract', 'Acceptance command', 'Integration owner'):
            if unresolved(fields.get(field, '')):
                errors.append(f'{identity}: needs concrete {field}')
        try:
            for dependency in array(fields.get('Depends on', '')):
                if dependency not in tasks or tasks[dependency][0] != 'done':
                    errors.append(f'{identity}: dependency is not accepted/done: {dependency}')
            writes = array(fields.get('Writable files', ''), root=root)
            reads = array(fields.get('Read-only files', ''), root=root)
            locks = array(fields.get('Exclusive resources', ''))
            if not writes or writes & reads:
                errors.append(f'{identity}: needs exclusive writable files separate from read-only inputs')
            # Optional machine-readable hashes add freshness proof without inventing
            # schemas from the human Contract description or granting write access.
            if 'Contract hashes' in fields:
                hashes = json.loads(fields['Contract hashes'], object_pairs_hook=_object)
                if not isinstance(hashes, dict) or not hashes:
                    raise ValueError('Contract hashes must map exact read-only paths to SHA-256')
                checked = set()
                for path, sha in hashes.items():
                    normalized = _path(path, root)
                    if normalized in checked or normalized not in reads or not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{64}', sha):
                        raise ValueError('Contract hashes must uniquely name read-only paths and lowercase SHA-256')
                    checked.add(normalized)
                    if hashlib.sha256((root / path).read_bytes()).hexdigest() != sha:
                        errors.append(f'{identity}: changed canonical contract: {path}')
            for other, other_group, other_writes, other_reads, other_locks in claims:
                if group != 'serial' and group == other_group:
                    if writes & (other_writes | other_reads) or reads & other_writes or locks & other_locks:
                        errors.append(f'{identity}/{other}: conflicting wave files or exclusive resources')
            claims.append((identity, group, writes, reads, locks))
        except (OSError, ValueError, TypeError) as exc:
            errors.append(f'{identity}: invalid packet boundaries: {exc}')
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--wave', help='Validate a declared planned/active batch, not serial work')
    args = parser.parse_args(argv)
    try:
        errors = validate(args.root, args.wave)
    except (OSError, ValueError) as exc:
        print(f'packet validation error: {exc}', file=sys.stderr)
        return 2
    print('\n'.join(errors) if errors else 'Declared packet boundaries pass; authorization and real consumer proof remain due.')
    return int(bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())

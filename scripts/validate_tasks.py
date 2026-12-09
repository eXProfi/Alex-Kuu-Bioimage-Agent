"""Validate one Markdown card per task ID and physical lifecycle/index alignment."""
from __future__ import annotations
import argparse
from pathlib import Path
import re
import sys

if __package__:
    from .spec_readiness import spec_problems
else:
    from spec_readiness import spec_problems

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ('planned', 'active', 'done', 'rolled_back')
SECTIONS = ('Status', 'Goal', 'Requirements', 'Scope', 'Acceptance', 'Contracts', 'Checks', 'Risks', 'Result')
DELIVERY_KINDS = {'outcome', 'unblock', 'hardening', 'release', 'experiment', 'non-product'}
HYPOTHESIS_TYPES = {'value', 'usability', 'feasibility', 'quality', 'viability', 'integration', 'performance'}


def table_fields(section: str, label: str):
    """Read a two-column decision table without splitting escaped command pipes."""
    fields, errors = {}, []
    for line in section.splitlines():
        if not line.lstrip().startswith('|'):
            continue
        cells = [cell.strip().strip('`').replace(r'\|', '|')
                 for cell in re.split(r'(?<!\\)\|', line.strip().strip('|'))]
        if len(cells) != 2:
            errors.append(f'{label} rows need Field/Value columns')
            continue
        name, value = cells
        if name == 'Field' or re.fullmatch(r':?-+:?', name):
            continue
        if name in fields:
            errors.append(f'duplicate {label} field: {name}')
        fields[name] = value
    return fields, errors


def unresolved(value: str):
    return not value or bool(
        re.search(r'<[^>]+>', value)
        or re.match(r'(?:TBD|TODO|pending)\b|(?:N/?A|not_applicable)$', value, re.IGNORECASE)
        or re.fullmatch(r'[-–—.]+', value)
    )


def delivery_problems(sections):
    """Validate frozen activation decisions; their claims still need real proof."""
    if 'Delivery Check' not in sections:
        return ['needs exactly one Delivery Check section']
    fields, errors = table_fields(sections['Delivery Check'], 'Delivery Check')
    kind = fields.get('Kind', '')
    if kind not in DELIVERY_KINDS:
        errors.append('Delivery Check Kind must choose outcome/unblock/hardening/release/experiment/non-product')
    required = ['Why now', 'Stop condition']
    if kind != 'non-product':
        required += ['Primary result', 'First proof', 'Cycle budget']
    if kind == 'unblock':
        required.append('Unblocks')
    for name in required:
        if unresolved(fields.get(name, '').strip()):
            errors.append(f'Delivery Check needs concrete {name}')
    if kind != 'non-product' and not re.search(
            r'(?<![\w.+-])[1-9]\d*\s+(?:focused\s+)?minutes?\b', fields.get('Cycle budget', '')):
        errors.append('Delivery Check Cycle budget needs positive minutes to a result/decision')
    if kind == 'unblock' and not re.search(r'task[_-]\d+', fields.get('Unblocks', ''), re.IGNORECASE):
        errors.append('Delivery Check Unblocks needs a downstream task ID and missing guarantee')
    return errors


def hypothesis_problems(sections, *, completed=False):
    """Allow completed learning experiments without accepting an unbuilt feature."""
    delivery = table_fields(sections.get('Delivery Check', ''), 'Delivery Check')[0]
    experiment = delivery.get('Kind') == 'experiment'
    if 'Hypothesis Check' not in sections and not experiment:
        return []
    if 'Hypothesis Check' not in sections:
        return ['needs exactly one Hypothesis Check section']
    fields, errors = table_fields(sections['Hypothesis Check'], 'Hypothesis Check')
    for name in ('Hypothesis', 'Current evidence', 'Smallest experiment', 'Learning criterion',
                 'Success threshold', 'Rejection signal'):
        if unresolved(fields.get(name, '')):
            errors.append(f'Hypothesis Check needs concrete {name}')
    if fields.get('Type') not in HYPOTHESIS_TYPES:
        errors.append('Hypothesis Check Type must choose one supported hypothesis type')
    decision, action = fields.get('Decision', ''), fields.get('Action', '')
    decisions = {'supported', 'rejected', 'inconclusive'}
    actions = {'continue', 'pivot', 'simplify', 'stop', 'research'}
    if decision not in decisions | ({'pending'} if not completed else set()):
        errors.append('Hypothesis Check Decision must choose supported/rejected/inconclusive (pending only before completion)')
    if action not in actions | ({'pending'} if not completed else set()):
        errors.append('Hypothesis Check Action must choose continue/pivot/simplify/stop/research (pending only before completion)')
    final = completed or decision in decisions
    for name in ('Evidence', 'Scope impact'):
        value = fields.get(name, '')
        if unresolved(value) and (final or value != 'pending'):
            errors.append(f'Hypothesis Check needs concrete {name}' + (' or pending before a decision' if not final else ''))
    if final and action == 'pending':
        errors.append('Hypothesis Check needs a final Action with its decision')
    if decision == 'pending' and action not in {'', 'pending'}:
        errors.append('Hypothesis Check Action must stay pending until a decision exists')
    if decision in {'rejected', 'inconclusive'} and action == 'continue':
        errors.append('Hypothesis Check cannot continue on a rejected/inconclusive claim')
    # Learning can close an experiment; it cannot waive an outcome requirement.
    if completed and decision != 'supported' and not experiment:
        errors.append('only Kind experiment can complete with a rejected/inconclusive hypothesis')
    if completed and experiment:
        errors.extend(delivery_problems(sections))
    return errors


def inventory(root: Path, delivery_ready=False):
    tasks = root / 'docs/tasks'
    errors, records, seen = [], [], set()
    design_role_present = False
    needs_handoff = False
    for directory in DIRECTORIES:
        folder = tasks / directory
        if not folder.is_dir():
            errors.append(f'missing task directory: {directory}')
            continue
        for path in sorted(folder.rglob('*.md')):
            if path.name == 'README.md':
                continue
            if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
                errors.append(f'task escapes lifecycle directory: {path.name}')
                continue
            text = path.read_text(encoding='utf-8')
            title = re.match(r'# (task_[0-9]{4}) — ([^\n]+)', text)
            if not title or not path.name.startswith(title[1] + '_'):
                errors.append(f'expected stable task_XXXX identity/title: {path.name}')
                continue
            task_id = title[1]
            if task_id in seen:
                errors.append(f'duplicate task ID: {task_id}; move the card, never copy it')
            seen.add(task_id)
            parts = re.split(r'^## ([^\n]+)\n', text, flags=re.MULTILINE)
            role = re.search(r'^Design task: (specification|implementation)[ \t]*$', parts[0], re.MULTILINE)
            if role:
                design_role_present = True
            sections = dict(zip(parts[1::2], (part.strip() for part in parts[2::2])))
            if len(parts[1::2]) != len(sections):
                errors.append(f'{task_id}: duplicate section')
            if any(not sections.get(section) for section in SECTIONS):
                errors.append(f'{task_id}: missing section; required {SECTIONS}')
            status = sections.get('Status', '')
            allowed = ('active', 'blocked') if directory == 'active' else (directory,)
            if status not in allowed:
                errors.append(f'{task_id}: status {status!r} disagrees with {directory}/')
            if directory in ('active', 'done'):
                # The design card prepares the handoff. Every implementation
                # card consumes it, including a later card started out of order.
                if role and role[1] == 'specification':
                    needs_handoff |= directory == 'done'
                else:
                    delivery, _ = table_fields(sections.get('Delivery Check', ''), 'Delivery Check')
                    if role or delivery.get('Kind') != 'non-product':
                        needs_handoff = True
                for section in SECTIONS[1:]:
                    if re.search(r'\bTBD\b|<[^>]+>', sections.get(section, ''), re.IGNORECASE):
                        errors.append(f'{task_id}: fill {section} before activation')
            if delivery_ready and directory == 'active':
                errors.extend(f'{task_id}: {error}' for error in delivery_problems(sections))
            if (delivery_ready and directory == 'active') or directory == 'done':
                errors.extend(f'{task_id}: {error}' for error in hypothesis_problems(
                    sections, completed=directory == 'done'))
            records.append((task_id, title[2].strip(), status, path.relative_to(root).as_posix()))
    if needs_handoff:
        errors.extend(spec_problems(root, required=design_role_present))
    if delivery_ready and not any(record[2] == 'active' for record in records):
        errors.append('--delivery-ready requires an active task with filled boundaries')
    return sorted(records), errors


def index_text(records):
    lines = ['# Task index', '', 'Generated from single task cards; update after physical moves.', '',
             '| ID | Task | Status | File |', '|---|---|---|---|']
    for task_id, title, status, path in records:
        lines.append(f'| {task_id} | {title.replace("|", "/")} | {status} | `{path}` |')
    return '\n'.join(lines) + '\n'


def check(root: Path, delivery_ready=False, sync=False):
    records, errors = inventory(root, delivery_ready)
    if errors:
        return errors
    index = root / 'docs/tasks/task_index.md'
    if index.is_symlink():
        return ['task index must not be a symlink']
    wanted = index_text(records)
    if sync:
        with index.open('w', encoding='utf-8', newline='\n') as stream:
            stream.write(wanted)
    elif not index.is_file() or index.read_text(encoding='utf-8') != wanted:
        errors.append('task index is stale; inspect cards and run --sync-index')
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--delivery-ready', action='store_true')
    parser.add_argument('--sync-index', action='store_true')
    parser.add_argument('--spec-ready', action='store_true', help='check only the canonical design handoff')
    args = parser.parse_args(argv)
    if args.spec_ready and (args.delivery_ready or args.sync_index):
        parser.error('--spec-ready is a standalone read-only check')
    try:
        if args.spec_ready:
            errors = spec_problems(args.root.resolve())
            success = 'specification handoff structure: passed'
        else:
            errors = check(args.root.resolve(), args.delivery_ready, args.sync_index)
            success = 'task lifecycle/index: passed'
        print('\n'.join(errors) if errors else success)
        return 1 if errors else 0
    except (OSError, ValueError) as exc:
        print(f'task validation error: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

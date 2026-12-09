"""Reject conflicting worker boundaries and stale declared canonical contracts."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import validate_tasks
from scripts import validate_worker_packets as packets


class WorkerPacketTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='worker packet ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for folder in validate_tasks.DIRECTORIES:
            (self.root / 'docs/tasks' / folder).mkdir(parents=True)
        (self.root / 'contract.json').write_text('{"version":1}', encoding='utf-8')
        self.card(1, status='done', packet=False)

    def card(self, number, *, status='planned', packet=True, **changes):
        identity = f'task_{number:04d}'
        path = self.root / f'docs/tasks/{status}/{identity}_feature.md'
        text = f'# {identity} — Implement feature\n\n'
        for section in validate_tasks.SECTIONS:
            text += f'## {section}\n' + (status if section == 'Status' else 'Concrete boundary and evidence') + '\n\n'
        if packet:
            fields = {'Executor': 'native-worker', 'Wave': 'W1', 'Depends on': '["task_0001"]',
                      'Writable files': json.dumps([f'src/block{number}.py']), 'Read-only files': '["contract.json"]',
                      'Exclusive resources': '[]', 'Contract': 'contract.json: exact v1 owner contract',
                      'Acceptance command': 'python -m unittest tests.test_feature', 'Integration owner': 'lead',
                      'Contract hashes': json.dumps({'contract.json': hashlib.sha256((self.root / 'contract.json').read_bytes()).hexdigest()})}
            fields.update(changes)
            text += '## Execution Packet\n\n| Field | Value |\n|---|---|\n'
            text += ''.join(f'| {key} | {value} |\n' for key, value in fields.items())
        path.write_text(text, encoding='utf-8')
        return path

    def test_independent_workers_share_frozen_read_only_contract(self):
        self.card(2)
        self.card(3, Executor='deepseek-flash')
        self.assertEqual(packets.validate(self.root, 'W1'), [])
        before = {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()}
        result = subprocess.run([sys.executable, str(Path(packets.__file__)), '--root', str(self.root), '--wave', 'W1'],
                                cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.rglob('*') if path.is_file()})

    def test_writes_reads_and_exclusive_resources_cannot_conflict(self):
        self.card(2, **{'Writable files': '["src/Block.py"]', 'Exclusive resources': '["database"]'})
        for changes in ({'Writable files': '["src/block.py"]'}, {'Read-only files': '["src/block.py", "contract.json"]'},
                        {'Exclusive resources': '["database"]'}):
            with self.subTest(changes=changes):
                self.card(3, **changes)
                self.assertTrue(any('conflicting wave' in error for error in packets.validate(self.root, 'W1')))

    def test_dependency_must_be_accepted_and_done_peer_is_not_redispatched(self):
        self.card(2, **{'Depends on': '["task_0003"]'})
        self.card(3)
        self.assertTrue(any('dependency is not accepted' in error for error in packets.validate(self.root, 'W1')))
        (self.root / 'docs/tasks/planned/task_0003_feature.md').unlink()
        self.card(3, status='done')
        self.assertEqual(packets.validate(self.root, 'W1'), [])

    def test_unsafe_ambiguous_and_overlapping_boundaries_fail(self):
        for value in ('["../escape.py"]', '["/absolute.py"]', '["src/*.py"]', '["C:/outside.py"]',
                      '["src/a.py", "src/A.py"]', '["src/a.py."]', '["src/a.py "]', '["src/NUL.py"]',
                      '["contract.json"]', '{}'):
            with self.subTest(value=value):
                self.card(2, **{'Writable files': value})
                self.assertTrue(packets.validate(self.root, 'W1'))

    def test_changed_contract_and_duplicate_hash_keys_fail(self):
        self.card(2)
        (self.root / 'contract.json').write_text('{"version":2}', encoding='utf-8')
        self.assertTrue(any('changed canonical contract' in error for error in packets.validate(self.root, 'W1')))
        self.card(2, **{'Contract hashes': '{"contract.json":"a","contract.json":"b"}'})
        self.assertTrue(any('duplicate JSON key' in error for error in packets.validate(self.root, 'W1')))

    def test_inside_root_directory_alias_cannot_hide_shared_writes(self):
        actual = self.root / 'actual'
        actual.mkdir()
        (actual / 'shared.py').write_text('original = True\n', encoding='utf-8')
        alias = self.root / 'alias'
        if os.name == 'nt':
            created = subprocess.run(['cmd', '/c', 'mklink', '/J', str(alias), str(actual)],
                                     capture_output=True, text=True, timeout=10)
            self.assertEqual(created.returncode, 0, created.stderr)
        else:
            alias.symlink_to(actual, target_is_directory=True)
        self.card(2, **{'Writable files': '["actual/shared.py"]'})
        self.card(3, **{'Writable files': '["alias/shared.py"]'})
        errors = packets.validate(self.root, 'W1')
        self.assertTrue(any('links or reparse points' in error for error in errors), errors)
        self.assertEqual((actual / 'shared.py').read_text(encoding='utf-8'), 'original = True\n')

    def test_serial_tasks_need_no_worker_packet_and_empty_wave_cannot_pass(self):
        self.card(2, status='active', packet=False)
        self.assertEqual(packets.validate(self.root), [])
        self.assertTrue(packets.validate(self.root, 'unknown'))
        self.assertTrue(packets.validate(self.root, 'serial'))

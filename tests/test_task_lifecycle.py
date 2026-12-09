"""Guard physical moves, duplicate IDs, activation boundaries and index freshness."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import validate_tasks as tasks


class TaskLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for directory in tasks.DIRECTORIES:
            (self.root / 'docs/tasks' / directory).mkdir(parents=True)

    def card(self, directory='planned', status='planned'):
        path = self.root / 'docs/tasks' / directory / 'task_0001_feature.md'
        text = '# task_0001 — Build feature\n\n'
        for section in tasks.SECTIONS:
            text += f'## {section}\n' + (status if section == 'Status' else 'Concrete boundary and evidence') + '\n\n'
        path.write_text(text, encoding='utf-8')
        return path

    def decision(self, path, *, kind='outcome', delivery=None, learning=None):
        fields = {'Kind': kind, 'Primary result': 'Required operation through one state owner',
                  'Why now': 'First unproved required boundary', 'First proof': r'run.bat fixture \| inspect result',
                  'Cycle budget': '20 minutes to inspect evidence', 'Stop condition': 'Real result and due checks pass'}
        fields.update(delivery or {})
        text = path.read_text(encoding='utf-8')
        text += '\n## Delivery Check\n\n| Field | Value |\n|---|---|\n'
        text += ''.join(f'| {key} | {value} |\n' for key, value in fields.items())
        if learning is not None:
            hypothesis = {'Hypothesis': 'Native operation meets required interactive latency',
                          'Type': 'performance', 'Current evidence': 'No representative measurements exist',
                          'Smallest experiment': 'Measure 20 fixed representative inputs on target environment',
                          'Learning criterion': 'Retain 20 raw measurements and report P95 with limitations',
                          'Success threshold': 'P95 at most 2 seconds', 'Rejection signal': 'P95 exceeds 2 seconds',
                          'Evidence': 'pending', 'Decision': 'pending', 'Action': 'pending', 'Scope impact': 'pending'}
            hypothesis.update(learning)
            text += '\n## Hypothesis Check\n\n| Field | Value |\n|---|---|\n'
            text += ''.join(f'| {key} | {value} |\n' for key, value in hypothesis.items())
        path.write_text(text, encoding='utf-8')

    def test_transition_moves_one_file_and_invalidates_index_until_synced(self):
        path = self.card()
        self.assertEqual(tasks.check(self.root, sync=True), [])
        target = self.root / 'docs/tasks/active' / path.name
        path.rename(target)
        self.assertTrue(tasks.check(self.root))
        target.write_text(target.read_text(encoding='utf-8').replace('## Status\nplanned', '## Status\nactive'), encoding='utf-8')
        self.assertTrue(tasks.check(self.root))
        self.decision(target)
        self.assertEqual(tasks.check(self.root, delivery_ready=True, sync=True), [])
        self.assertEqual(tasks.check(self.root, delivery_ready=True), [])

    def test_duplicate_identity_and_unfilled_active_contract_fail(self):
        self.card()
        path = self.card('active', 'active')
        self.assertTrue(any('duplicate task ID' in error for error in tasks.check(self.root)))
        (self.root / 'docs/tasks/planned' / path.name).unlink()
        path.write_text(path.read_text(encoding='utf-8').replace('## Contracts\nConcrete boundary and evidence', '## Contracts\nTBD'), encoding='utf-8')
        self.assertTrue(any('fill Contracts' in error for error in tasks.check(self.root)))

    def test_activation_requires_concrete_delivery_decisions(self):
        path = self.card('active', 'active')
        self.assertTrue(any('Delivery Check' in error for error in tasks.check(self.root, delivery_ready=True)))
        for changes, expected in (({'Kind': 'outcome / hardening'}, 'Kind must choose'),
                                  ({'First proof': 'TBD with owner'}, 'concrete First proof'),
                                  ({'Primary result': '<fill result>'}, 'concrete Primary result'),
                                  ({'Cycle budget': '0 minutes'}, 'positive minutes'),
                                  ({'Cycle budget': '-10 minutes'}, 'positive minutes'),
                                  ({'Cycle budget': '0.5 minutes'}, 'positive minutes'),
                                  ({'Kind': 'unblock', 'Unblocks': 'any future task'}, 'downstream task ID')):
            with self.subTest(changes=changes):
                path = self.card('active', 'active')
                self.decision(path, delivery=changes)
                self.assertTrue(any(expected in error for error in tasks.check(self.root, delivery_ready=True)))
        path = self.card('active', 'active')
        self.decision(path, kind='non-product', delivery={'Why now': 'Documentation only',
                      'Stop condition': 'Links resolve', 'Primary result': '', 'First proof': '', 'Cycle budget': ''})
        self.assertEqual(tasks.check(self.root, delivery_ready=True, sync=True), [])

    def test_duplicate_sections_and_decision_fields_cannot_replace_frozen_criteria(self):
        path = self.card('active', 'active')
        self.decision(path)
        with path.open('a', encoding='utf-8') as stream:
            stream.write('| Why now | replaced value |\n')
        self.assertTrue(any('duplicate Delivery Check field' in error
                            for error in tasks.check(self.root, delivery_ready=True)))
        with path.open('a', encoding='utf-8') as stream:
            stream.write('\n## Delivery Check\nReplacement\n')
        self.assertTrue(any('duplicate section' in error for error in tasks.check(self.root, delivery_ready=True)))

    def test_experiment_requires_frozen_criteria_before_activation(self):
        path = self.card('active', 'active')
        self.decision(path, kind='experiment')
        self.assertTrue(any('Hypothesis Check section' in error for error in tasks.check(self.root, delivery_ready=True)))
        for name in ('Hypothesis', 'Current evidence', 'Smallest experiment', 'Learning criterion',
                     'Success threshold', 'Rejection signal'):
            with self.subTest(field=name):
                path = self.card('active', 'active')
                self.decision(path, kind='experiment', learning={name: 'pending'})
                self.assertTrue(any(f'concrete {name}' in error for error in tasks.check(self.root, delivery_ready=True)))
        path = self.card('active', 'active')
        self.decision(path, kind='experiment', learning={})
        self.assertEqual(tasks.check(self.root, delivery_ready=True, sync=True), [])

    def test_negative_learning_closes_experiment_without_accepting_feature(self):
        final = {'Evidence': 'results.csv: 20 samples; P95 8.7 seconds on stated environment',
                 'Decision': 'rejected', 'Action': 'pivot',
                 'Scope impact': 'Keep required latency and propose alternate implementation'}
        path = self.card('done', 'done')
        self.decision(path, kind='experiment', learning=final)
        self.assertEqual(tasks.check(self.root, sync=True), [])
        before = path.read_bytes()
        command = [sys.executable, str(Path(tasks.__file__)), '--root', str(self.root)]
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(path.read_bytes(), before)
        path = self.card('done', 'done')
        self.decision(path, kind='outcome', learning=final)
        self.assertTrue(any('only Kind experiment' in error for error in tasks.check(self.root)))
        path = self.card('done', 'done')
        self.decision(path, kind='experiment', learning=dict(final, Action='continue'))
        self.assertTrue(any('cannot continue' in error for error in tasks.check(self.root)))
        path = self.card('done', 'done')
        self.decision(path, kind='experiment', learning={})
        self.assertTrue(any('Decision must choose' in error for error in tasks.check(self.root)))

    def test_history_outlines_and_read_only_cli_preserve_lightweight_route(self):
        path = self.card()
        self.decision(path, kind='experiment', learning={'Hypothesis': '<future outline>'})
        self.assertEqual(tasks.check(self.root, sync=True), [])
        before = {file: file.read_bytes() for file in self.root.rglob('*.md')}
        command = [sys.executable, str(Path(tasks.__file__)), '--root', str(self.root)]
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({file: file.read_bytes() for file in self.root.rglob('*.md')}, before)
        path.write_text(path.read_text(encoding='utf-8').replace('## Status\nplanned', '## Status\ndone'), encoding='utf-8')
        result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('Traceback', result.stderr)
        path.unlink()
        self.card('done', 'done')
        self.assertEqual(tasks.check(self.root, sync=True), [])

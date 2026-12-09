"""Smoke-test the bundled Clean Desk commands on a real temporary project.

The full lifecycle suite lives beside the skill in
.agents/skills/oleksii-clean-desk/tests and runs on demand.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.create_project import excluded

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / '.agents/skills/oleksii-clean-desk/scripts/clean_desk.py'


class CleanDeskTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='clean desk ')
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.project = base / 'project'
        self.project.mkdir()
        # The user's real ledger must stay untouched by the template check.
        self.environment = dict(os.environ, CLEAN_DESK_STATE_DIR=str(base / 'state'),
                                PYTHONDONTWRITEBYTECODE='1')

    def run_cli(self, *arguments):
        result = subprocess.run(
            [sys.executable, '-B', str(CLI), '--workspace', str(self.project), *arguments],
            env=self.environment, capture_output=True, text=True, encoding='utf-8', timeout=40)
        return result.returncode, json.loads(result.stdout)

    def test_scratch_is_removed_and_project_leftovers_are_reported_then_quarantined(self):
        leftover = self.project / 'tmp-old-agent' / 'notes.txt'
        leftover.parent.mkdir()
        leftover.write_text('earlier agent', encoding='utf-8')
        code, run = self.run_cli('start', '--task', 'Smoke')
        self.assertEqual(code, 0, run)
        self.assertIn('tmp-old-agent', [item['path'] for item in run['audit']['candidates']])
        scratch = Path(run['scratch'])
        self.assertFalse(scratch.is_relative_to(self.project))
        (scratch / 'probe.log').write_text('disposable', encoding='utf-8')
        (self.project / 'stray-output').mkdir()

        code, check = self.run_cli('check', '--run', run['run'])
        self.assertEqual(code, 0, check)
        self.assertEqual([item['path'] for item in check['desk']['new_entries']], ['stray-output'])

        code, moved = self.run_cli('trash', '--reason', 'Leftovers', 'tmp-old-agent', 'stray-output')
        self.assertEqual((code, moved['state']), (0, 'trashed'), moved)
        kept = Path(moved['trash']) / 'files/tmp-old-agent/notes.txt'
        self.assertEqual(kept.read_text(encoding='utf-8'), 'earlier agent')

        code, done = self.run_cli('finish', '--run', run['run'], '--owner', run['owner'])
        self.assertEqual((code, done['state'], done['desk']['new_entries']), (0, 'cleaned', []), done)
        self.assertFalse(scratch.exists())
        self.assertEqual([path.name for path in self.project.iterdir()], ['_trash'])

    def test_trash_refuses_git_metadata_and_paths_outside_the_project(self):
        (self.project / '.git').mkdir()
        outside = self.project.parent / 'outside.txt'
        outside.write_text('keep', encoding='utf-8')
        for target in ('.git', str(outside), '..'):
            code, refused = self.run_cli('trash', '--reason', 'Wrong target', target)
            self.assertEqual(code, 2, refused)
            self.assertIn('Nothing was moved', refused['error'])
        self.assertTrue((self.project / '.git').is_dir())
        self.assertEqual(outside.read_text(encoding='utf-8'), 'keep')
        self.assertFalse((self.project / '_trash').exists())

    def test_copier_never_carries_a_trash_folder_into_a_new_project(self):
        self.assertTrue(excluded(Path('_trash/20260101T000000Z-abc123/manifest.json')))


if __name__ == '__main__':
    unittest.main()

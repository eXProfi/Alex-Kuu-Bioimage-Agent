"""Exercise clean-copy boundaries and preservation of existing destinations."""
from pathlib import Path
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts.create_project import create


class CreateProjectTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / 'template'
        self.source.mkdir()
        (self.source / 'AGENTS.md').write_text('English project rules', encoding='utf-8')
        (self.source / '.env.example').write_text('TOKEN=', encoding='utf-8')

    def test_copy_preserves_seed_and_excludes_private_state(self):
        for name in ('.ENV', '.env.local', '.AGENT/state.json',
                     'graphify-out/graph.json', '__pycache__/module.pyc',
                     'knowledge/.obsidian/workspace.json',
                     '.claude/settings.local.json', '.claude/worktrees/w/AGENTS.md',
                     'CLAUDE.local.md', '_trash/20260101T000000Z-abc123/files/old.log'):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('private', encoding='utf-8')
        keep = self.source / 'docs/tasks/active/.gitkeep'
        keep.parent.mkdir(parents=True)
        keep.touch()
        pointer = self.source / '.claude/skills/demo/SKILL.md'
        pointer.parent.mkdir(parents=True)
        pointer.write_text('---\nname: demo\n---\n', encoding='utf-8')
        target = self.root / 'new project'
        self.assertEqual(create(self.source, target), 4)
        actual = {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()}
        self.assertEqual(actual, {'AGENTS.md', '.env.example', 'docs/tasks/active/.gitkeep',
                                  '.claude/skills/demo/SKILL.md'})

    def test_existing_destination_is_preserved(self):
        target = self.root / 'existing'
        target.mkdir()
        protected = target / 'keep.txt'
        protected.write_text('keep', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            create(self.source, target)
        self.assertEqual(protected.read_text(encoding='utf-8'), 'keep')

    def test_nested_destination_and_missing_parent_fail(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            create(self.source, self.source / 'nested')
        with self.assertRaises(OSError):
            create(self.source, self.root / 'missing/child')

    def test_dry_run_does_not_write(self):
        target = self.root / 'dry-run'
        self.assertEqual(create(self.source, target, dry_run=True), 2)
        self.assertFalse(target.exists())

    def test_cli_preserves_unicode_destination_with_ascii_output(self):
        script = self.source / 'scripts/create_project.py'
        script.parent.mkdir()
        shutil.copy2(Path(__file__).resolve().parents[1] / 'scripts/create_project.py', script)
        target = self.root / 'project-\u03bb'
        environment = dict(os.environ, PYTHONIOENCODING='ascii:strict',
                           PYTHONDONTWRITEBYTECODE='1')
        command = [sys.executable, str(script), str(target)]
        result = subprocess.run(command, env=environment, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr.decode('ascii', errors='backslashreplace'))
        self.assertEqual((target / 'AGENTS.md').read_bytes(),
                         (self.source / 'AGENTS.md').read_bytes())
        self.assertIn(b'\\u03bb', result.stdout)
        rejected = subprocess.run(command, env=environment, capture_output=True)
        self.assertEqual(rejected.returncode, 1)
        self.assertIn(b'destination already exists', rejected.stderr)
        self.assertNotIn(b'Traceback', rejected.stderr)
        self.assertTrue((target / 'AGENTS.md').is_file())

    def test_links_fail_before_writing(self):
        external = self.root / 'external'
        external.write_text('private', encoding='utf-8')
        try:
            (self.source / 'link').symlink_to(external)
        except OSError:
            self.skipTest('symlink creation requires OS support or Windows developer mode')
        target = self.root / 'new'
        with self.assertRaisesRegex(ValueError, 'filesystem link'):
            create(self.source, target)
        self.assertFalse(target.exists())

    @unittest.skipUnless(os.name == 'nt', 'Windows read-only deletion behavior')
    def test_copy_failure_cleans_readonly_stage_and_preserves_cause(self):
        (self.source / 'z.txt').write_text('last file', encoding='utf-8')
        copy_file = shutil.copy2

        def fail_after_readonly_file(source, target):
            if Path(source).name == 'z.txt':
                raise OSError('injected copy failure')
            result = copy_file(source, target)
            if Path(source).name == 'AGENTS.md':
                Path(target).chmod(stat.S_IREAD)
            return result

        target = self.root / 'new'
        with mock.patch('scripts.create_project.shutil.copy2', side_effect=fail_after_readonly_file):
            with self.assertRaisesRegex(OSError, 'injected copy failure'):
                create(self.source, target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob('.project-stage-*')), [])


if __name__ == '__main__':
    unittest.main()

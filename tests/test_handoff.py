"""Freshness, confinement and recovery behavior, using isolated local projects."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from scripts import handoff as h


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / 'source.py').write_text('value = 1\n', encoding='utf-8')
        (self.root / '.gitignore').write_text('.agent/\n', encoding='utf-8')
        h.initialize(self.root)
        self.state = h.read_json(self.root / h.STATE)
        self.state.update(intent='Implement module', authorization='Local changes only',
                          next_action='Integrate consumer', remaining=['Consumer smoke'],
                          watched_files=['source.py'], evidence=[{'command': 'python source.py',
                          'result': 'not run; fixture only', 'files': ['source.py']}])
        self.save()

    def save(self):
        h.atomic_text(self.root / h.STATE, h.json_text(self.state))

    def test_round_trip_and_detect_uncommitted_content_change(self):
        h.seal(self.root)
        self.assertEqual(h.verify(self.root), [])
        (self.root / 'source.py').write_text('value = 2\n', encoding='utf-8')
        self.assertIn('file changed: source.py', h.verify(self.root))

    def test_latest_intent_invalidates_old_handoff_and_init_never_clobbers(self):
        h.seal(self.root)
        self.state['intent'] = 'Latest steering'
        self.save()
        self.assertIn('active state changed', h.verify(self.root))
        with self.assertRaises(h.HandoffError):
            h.initialize(self.root)
        self.assertEqual(h.read_json(self.root / h.STATE)['intent'], 'Latest steering')

    def test_missing_files_and_escape_fail_closed(self):
        for name in ('../outside', 'C:/secret', '/outside', '.agent/state.json', 'missing.py'):
            with self.subTest(name=name):
                self.state['watched_files'] = [name]
                self.save()
                with self.assertRaises(h.HandoffError):
                    h.seal(self.root)

    def test_duplicate_keys_and_incomplete_state_are_rejected(self):
        (self.root / h.STATE).write_text('{"intent":"a","intent":"b"}', encoding='utf-8')
        with self.assertRaises(h.HandoffError):
            h.seal(self.root)
        self.state['next_action'] = ''
        self.save()
        with self.assertRaises(h.HandoffError):
            h.seal(self.root)

    def test_packet_dependency_removal_is_not_a_fresh_handoff(self):
        h.seal(self.root)
        packet = h.read_json(self.root / h.SNAPSHOT)
        packet['files'].clear()
        h.atomic_text(self.root / h.SNAPSHOT, h.json_text(packet))
        with self.assertRaises(h.HandoffError):
            h.verify(self.root)

    def test_deleted_input_reports_stale_without_replaying_any_command(self):
        h.seal(self.root)
        (self.root / 'source.py').unlink()
        self.assertIn('file missing: source.py', h.verify(self.root))

    @unittest.skipUnless(shutil.which('git'), 'Git unavailable')
    def test_git_observation_includes_changes_outside_watched_files(self):
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True, capture_output=True)
        # Checkpoint files must not invalidate themselves, even without ignore rules.
        (self.root / '.gitignore').unlink()
        h.seal(self.root)
        self.assertEqual(h.verify(self.root), [])
        (self.root / 'new-unwatched.txt').write_text('new', encoding='utf-8')
        self.assertIn('Git HEAD/status/diff changed', h.verify(self.root))

    def test_real_usage_threshold_reserve_and_unknown_metrics(self):
        self.assertEqual(h.context_status()['decision'], 'usage_unknown')
        self.assertEqual(h.context_status(75000, 100000)['decision'], 'handoff')
        self.assertEqual(h.context_status(60000, 100000, 30000)['decision'], 'handoff')
        self.assertEqual(h.context_status(10000, 100000)['decision'], 'continue')
        for args in ((-1, 1000), (1001, 1000), (None, 1000), (0, 0)):
            with self.assertRaises(h.HandoffError):
                h.context_status(*args)

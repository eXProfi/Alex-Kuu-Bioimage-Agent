"""Trusted packet-builder contract; worker must pass without modifying it."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location('deepseek_task', Path(__file__).resolve().parents[1] / 'scripts/deepseek_task.py')
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class PacketTests(unittest.TestCase):
    def test_worker_entrypoints_preserve_explicit_operator_settings(self):
        for explicit in (None, 'high', 'max', 'none', 'low', ''):
            for unverified in (False, True):
                environment = {} if explicit is None else {'DEEPSEEK_WORKER_REASONING_EFFORT': explicit}
                with self.subTest(explicit=explicit, unverified=unverified), \
                        mock.patch.dict(mod.os.environ, environment, clear=True), \
                        mock.patch.object(mod.subprocess, 'run', return_value=mock.Mock(returncode=0)) as run, \
                        mock.patch.object(mod.sys, 'stderr') as diagnostics:
                    mod._run_worker('python', Path('request.json'), Path('out'), Path('project'), unverified)
                    actual = run.call_args.kwargs['env']
                    self.assertEqual(actual['DEEPSEEK_DATA_DIR'], str(Path('project').resolve() / '.agent/deepseek/data'))
                    self.assertEqual({k: v for k, v in actual.items() if k != 'DEEPSEEK_DATA_DIR'}, environment)
                    diagnostics.write.assert_not_called()
                    self.assertEqual(dict(mod.os.environ), environment)

    def test_bundled_launcher_preserves_model_and_reasoning_before_server_start(self):
        import os
        import runpy
        import types
        server = types.ModuleType('deepseek_mcp.server')
        observed = []
        server.main = lambda: observed.append((os.environ.get('DEEPSEEK_WORKER_REASONING_EFFORT'),
                                               os.environ.get('DEEPSEEK_MODEL')))
        launcher = Path(__file__).resolve().parents[1] / 'tools/deepseek-worker/launch.py'
        for explicit in (None, 'high', 'max', 'none', 'low', ''):
            environment = {'DEEPSEEK_MODEL': 'operator-selected-model'}
            if explicit is not None:
                environment['DEEPSEEK_WORKER_REASONING_EFFORT'] = explicit
            with mock.patch.dict(os.environ, environment, clear=True), \
                    mock.patch.dict('sys.modules', {'deepseek_mcp.server': server}), \
                    mock.patch('sys.stderr') as diagnostics:
                runpy.run_path(str(launcher), run_name='__main__')
                self.assertEqual(observed[-1], (explicit, 'operator-selected-model'))
                diagnostics.write.assert_not_called()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'src').mkdir()
        (self.root / 'tests').mkdir()
        (self.root / 'src/main.py').write_bytes(b'x = 1\r\n')
        (self.root / 'tests/test_main.py').write_text('import unittest\n', encoding='utf-8')
        self.task = self.root / 'task.md'
        self.checks = {'test_commands': [['python', '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_main.py']], 'verification': {'kind': 'python-unittest', 'timeout_seconds': 30}}
        self.write_task()

    def write_task(self, writes=None, reads=None, executor='deepseek-flash'):
        writes = ['src/main.py', 'src/new.py'] if writes is None else writes
        reads = ['tests/test_main.py'] if reads is None else reads
        self.task.write_text('# Example task\n\nImplement the narrow decoder.\n\n## Execution Packet\n\n| Field | Value |\n| --- | --- |\n| Executor | ' + executor + ' |\n| Wave | utility |\n| Writable files | ' + json.dumps(writes) + ' |\n| Read-only files | ' + json.dumps(reads) + ' |\n| Exclusive resources | [] |\n| Depends on | [] |\n| Contract | Preserve decoder semantics. |\n| Acceptance command | trusted checks JSON |\n| Integration owner | lead |\n', encoding='utf-8')

    def build(self):
        return mod.build_request(self.root, self.task, self.checks)

    def test_exact_snapshots_and_absent_postimage(self):
        req = self.build()
        required = {'task_id', 'objective', 'context', 'allowed_files', 'forbidden_files', 'constraints', 'acceptance_criteria', 'test_commands', 'verification'}
        permitted = required | {'output_format', 'max_output_tokens'}
        self.assertTrue(required <= set(req))
        self.assertTrue(set(req) <= permitted)
        self.assertEqual(req['allowed_files'], ['src/main.py', 'src/new.py'])
        self.assertTrue(req['acceptance_criteria'])
        ctx = {f['path']: f for f in req['context']}
        self.assertEqual(set(ctx), {'src/main.py', 'src/new.py', 'tests/test_main.py'})
        self.assertEqual(ctx['src/main.py']['content'], 'x = 1\r\n')
        self.assertEqual(ctx['src/main.py']['sha256'], hashlib.sha256(b'x = 1\r\n').hexdigest())
        self.assertIsNone(ctx['src/new.py']['content'])
        self.assertIsNone(ctx['src/new.py']['sha256'])
        self.assertEqual(req['test_commands'], self.checks['test_commands'])
        self.assertEqual(req['forbidden_files'], ['tests/test_main.py'])

    def test_missing_readonly_and_foreign_executor_rejected(self):
        self.write_task(reads=['tests/missing.py'])
        with self.assertRaises(ValueError): self.build()
        self.write_task(executor='lead')
        with self.assertRaises(ValueError): self.build()

    def test_sdk_character_budget_and_nul_are_rejected_without_truncation(self):
        self.write_task(writes=['src/main.py'], reads=[])
        checks = {'test_commands': [], 'verification': None, 'verification_reason': 'Lead checks source.'}
        for content in ('x' * 180000, 'x' * 160001, 'prefix\x00suffix'):
            with self.subTest(length=len(content)):
                (self.root / 'src/main.py').write_text(content, encoding='utf-8')
                with self.assertRaises(ValueError):
                    mod.build_request(self.root, self.task, checks)
                self.assertEqual((self.root / 'src/main.py').read_text(encoding='utf-8'), content)

    def test_sdk_exact_unicode_and_aggregate_character_boundaries(self):
        self.write_task(writes=['src/main.py'], reads=[])
        checks = {'test_commands': [], 'verification': None, 'verification_reason': 'Lead checks source.'}
        content = '\u03bb' * 160000
        (self.root / 'src/main.py').write_text(content, encoding='utf-8')
        request = mod.build_request(self.root, self.task, checks, 393216)
        self.assertEqual(request['context'][0]['content'], content)
        self.assertEqual(request['max_output_tokens'], 393216)
        self.write_task(writes=['src/main.py', 'src/new.py'], reads=[])
        (self.root / 'src/main.py').write_text('x' * 80000, encoding='utf-8')
        (self.root / 'src/new.py').write_text('y' * 80001, encoding='utf-8')
        with self.assertRaises(ValueError):
            mod.build_request(self.root, self.task, checks)

    def test_sdk_instruction_and_argv_string_limits_fail_before_snapshot_read(self):
        fields = {name: 'ok' for name in ('Contract', 'Acceptance command', 'Exclusive resources', 'Depends on')}
        fields['Contract'] = 'x' * 4001
        with self.assertRaises(ValueError):
            mod._criteria(fields)
        checks = {'test_commands': [['python', '-m', 'unittest', 'discover', '-s', 'x' * 4001,
                                     '-p', 'test_main.py']],
                  'verification': {'kind': 'python-unittest', 'timeout_seconds': 30}}
        with self.assertRaises(ValueError):
            mod._load_checks(checks, ['tests/test_main.py'])

    def test_unsafe_paths_and_case_aliases_rejected(self):
        for path in ['../escape.py', 'F:/outside.py', '/outside.py', 'src\\main.py', 'src/main.py:ads', 'src/NUL.py', 'src/COM\u00b9.py', 'src/LPT\u00b2.py', 'src/trailing.', 'src/*.py', 'src/{a,b}.py', '.env', '.env.production']:
            with self.subTest(path=path):
                self.write_task(writes=[path])
                with self.assertRaises(ValueError): self.build()
        self.write_task(writes=['src/main.py', 'SRC/Main.py'])
        with self.assertRaises(ValueError): self.build()
        self.write_task(reads=['SRC/Main.py'])
        with self.assertRaises(ValueError): self.build()

    def test_checks_are_explicit_and_bounded(self):
        for checks in [{}, {'test_commands': [['cmd', '/c', 'echo hi']], 'verification': {'kind': 'python-unittest'}}, {'test_commands': self.checks['test_commands'], 'verification': {'kind': 'python-unittest', 'timeout_seconds': 181}}]:
            with self.subTest(checks=checks):
                with self.assertRaises(ValueError): mod.build_request(self.root, self.task, checks)

    def test_unverified_packets_require_reason_and_cannot_carry_commands(self):
        valid = {'test_commands': [], 'verification': None,
                 'verification_reason': 'TypeScript browser checks are outside the worker profiles.'}
        request = mod.build_request(self.root, self.task, valid)
        self.assertIsNone(request['verification'])
        self.assertEqual(request['test_commands'], [])
        self.assertIn('LEAD_VERIFICATION_REQUIRED: ' + valid['verification_reason'], request['constraints'])
        self.assertNotIn('verification_reason', request)
        for change in [{'verification_reason': ''}, {'verification_reason': '   '},
                       {'verification_reason': None}, {'verification_reason': 12},
                       {'test_commands': [['python', '-c', 'unsafe()']]}]:
            with self.subTest(change=change):
                with self.assertRaises(ValueError):
                    mod.build_request(self.root, self.task, {**valid, **change})
        with self.assertRaises(ValueError):
            mod.build_request(self.root, self.task, {'test_commands': [], 'verification': None})

    def test_readonly_prefix_and_mixed_endings_are_retained(self):
        raw = b'first\r\nsecond\nthird\r\n'
        (self.root / 'src/main.py').write_bytes(raw)
        request = self.build()
        self.assertEqual(request['context'][0]['path'], 'tests/test_main.py')
        source = next(item for item in request['context'] if item['path'] == 'src/main.py')
        self.assertEqual(source['content'].encode(), raw)
        self.assertEqual(source['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertTrue(any('src/main.py' in line and 'mixed' in line.lower()
                            for line in request['constraints']))

    def test_metadata_exposes_size_and_verification_status_without_source(self):
        request = self.build()
        metadata = mod._metadata(Path('packet/request.json'), request)
        self.assertEqual(metadata['snapshot_bytes'], sum(len(item['content'].encode('utf-8'))
                         for item in request['context'] if item['content'] is not None))
        self.assertEqual(metadata['verification'], 'worker')
        request = mod.build_request(self.root, self.task,
            {'test_commands': [], 'verification': None, 'verification_reason': 'Documentation only.'})
        self.assertEqual(mod._metadata(Path('packet/request.json'), request)['verification'], 'lead-required')
        self.assertNotIn('x = 1', json.dumps(mod._metadata(Path('packet/request.json'), request)))

    def test_blocked_command_and_unbounded_task_inputs(self):
        import copy
        for argv in [['python', '-c', 'print(1)'], ['cargo', 'run'], ['python', '-m', 'unittest', 'discover', '-s', '../outside']]:
            checks = copy.deepcopy(self.checks)
            checks['test_commands'] = [argv]
            with self.subTest(argv=argv):
                with self.assertRaises(ValueError): mod.build_request(self.root, self.task, checks)
        self.write_task(writes=[])
        with self.assertRaises(ValueError): self.build()

    def test_size_and_packet_ambiguity_rejected(self):
        (self.root / 'src/main.py').write_bytes(b'x' * (256 * 1024 + 1))
        with self.assertRaises(ValueError): self.build()
        (self.root / 'src/main.py').write_bytes(b'x = 1\n')
        self.task.write_text(self.task.read_text() + '\n## Execution Packet\n', encoding='utf-8')
        with self.assertRaises(ValueError): self.build()

    def test_symlink_escape_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as other:
            outside = Path(other) / 'secret.py'
            outside.write_text('secret', encoding='utf-8')
            link = self.root / 'src/link.py'
            try: link.symlink_to(outside)
            except OSError: return  # Windows often disables creating symlinks.
            self.write_task(reads=['src/link.py'])
            with self.assertRaises(ValueError): self.build()

    def test_cli_prepares_without_paid_call_or_overwrite(self):
        import contextlib
        import io
        checks = self.root / 'checks.json'
        checks.write_text(json.dumps(self.checks), encoding='utf-8')
        output = self.root / 'evidence'
        argv = ['--project', str(self.root), '--task', str(self.task), '--checks', str(checks), '--output', str(output)]
        with mock.patch.object(mod.subprocess, 'run') as run, contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(mod.main(argv), 0)
            run.assert_not_called()
        self.assertNotIn('x = 1', stdout.getvalue())
        request = json.loads((output / 'request.json').read_text(encoding='utf-8'))
        self.assertEqual(request['allowed_files'], ['src/main.py', 'src/new.py'])
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(mod.main(argv), 2)

    def test_cli_launches_real_client_contract_and_propagates_exit(self):
        import contextlib
        import io
        import sys
        checks = self.root / 'checks.json'
        checks.write_text(json.dumps(self.checks), encoding='utf-8')
        output = self.root / 'evidence'
        argv = ['--project', str(self.root), '--task', str(self.task), '--checks', str(checks), '--output', str(output), '--run', '--worker-python', sys.executable]
        with mock.patch.object(mod.subprocess, 'run', return_value=mock.Mock(returncode=7)) as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(argv), 7)
        command = run.call_args.args[0]
        self.assertEqual(command[:3], [sys.executable, '-m', 'deepseek_mcp.task_client'])
        self.assertFalse(run.call_args.kwargs['shell'])
        self.assertEqual(command[command.index('--output') + 1], str(output / 'result'))

    def test_cli_routes_unverified_to_explicit_compat_client(self):
        import contextlib
        import io
        import sys
        checks = self.root / 'checks.json'
        checks.write_text(json.dumps({'test_commands': [], 'verification': None,
            'verification_reason': 'Documentation only.'}), encoding='utf-8')
        argv = ['--project', str(self.root), '--task', str(self.task), '--checks', str(checks),
                '--output', str(self.root / 'unverified'), '--run', '--worker-python', sys.executable]
        with mock.patch.object(mod.subprocess, 'run', return_value=mock.Mock(returncode=3)) as run, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(mod.main(argv), 3)
        command = run.call_args.args[0]
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(Path(command[1]).name, 'deepseek_unverified_client.py')
        self.assertNotIn('-c', command)
        self.assertFalse(run.call_args.kwargs['shell'])


if __name__ == '__main__':
    unittest.main()

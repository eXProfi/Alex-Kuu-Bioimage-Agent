"""Core inspection stays offline and cannot activate a host connection."""
import hashlib
import asyncio
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    'deepseek_setup', Path(__file__).resolve().parents[1] / 'scripts/setup_deepseek_worker.py')
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class BundleInspectionTests(unittest.TestCase):
    def test_default_verifies_without_subprocess_runtime_or_host_write(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(setup.subprocess, 'run') as run, \
                mock.patch('builtins.print'):
            project = Path(directory)
            self.assertEqual(setup.main(['--project', str(project)]), 0)
            run.assert_not_called()
            self.assertEqual(list(project.iterdir()), [])

    def test_config_fragment_is_inactive_and_never_forces_model_or_effort(self):
        text = setup.config_block(Path('python'), Path('launch.py'), None)
        self.assertIn('enabled = false', text)
        self.assertNotIn('DEEPSEEK_MODEL =', text)
        self.assertNotIn('DEEPSEEK_WORKER_REASONING_EFFORT =', text)
        self.assertNotIn('DEEPSEEK_API_KEY =', text)

    def test_tamper_or_path_escape_is_rejected_before_any_install(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'tools/deepseek-worker'
            bundle.mkdir(parents=True)
            names = ['worker.whl', 'requirements.lock', 'launch.py']
            for name in names:
                (bundle / name).write_bytes(b'reviewed')
            manifest = {'version': 'fixture', 'wheel': names[0],
                        'sha256': {name: hashlib.sha256(b'reviewed').hexdigest() for name in names}}
            (bundle / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            setup.checked_bundle(root)
            (bundle / names[0]).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                setup.checked_bundle(root)
            manifest['wheel'] = '../outside.whl'
            (bundle / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaises(ValueError):
                setup.checked_bundle(root)

    def test_explicit_config_or_probe_needs_installed_runtime(self):
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(setup.sys, 'version_info', (3, 12, 0)), \
                mock.patch.object(setup.subprocess, 'run') as run:
            # This checks missing-runtime admission after the independent SDK
            # version gate, even when the core suite runs on Python 3.10.
            for flag in ('--emit-config', '--probe', '--check'):
                with self.subTest(flag=flag), self.assertRaises(ValueError):
                    setup.main(['--project', directory, flag])
            run.assert_not_called()

    def test_sdk_actions_reject_unsupported_versions_before_effects(self):
        actions = (['--install'], ['--emit-config'], ['--upgrade-worker'],
                   ['--check'], ['--probe'], ['--probe-config', 'fragment.toml'])
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(setup.subprocess, 'run') as run, \
                mock.patch.object(setup, 'checked_bundle') as inspect_bundle:
            for version in ((3, 10, 20), (3, 11, 0)):
                for action in actions:
                    diagnostics = io.StringIO()
                    with self.subTest(version=version, action=action), \
                            mock.patch.object(setup.sys, 'version_info', version), \
                            contextlib.redirect_stderr(diagnostics), \
                            self.assertRaises(SystemExit) as rejected:
                        setup.main(['--project', directory, *action])
                    self.assertEqual(rejected.exception.code, 2)
                    self.assertIn('requires Python 3.12+', diagnostics.getvalue())
            inspect_bundle.assert_not_called()
            run.assert_not_called()
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_internal_probe_rejects_local_executable_config_without_runtime(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            _, config = setup.local_paths(project, 'a' * 16)
            config.parent.mkdir(parents=True)
            config.write_text('[mcp_servers.deepseekWorker]\ncommand="unreviewed-executable"\n'
                              'args=["--run"]\ncwd="outside"\n'
                              '[mcp_servers.deepseekWorker.env]\nPYTHONPATH="outside"\n', encoding='utf-8')
            with mock.patch.object(setup.subprocess, 'run') as run, self.assertRaises(ValueError):
                asyncio.run(setup.probe(config, project))
            run.assert_not_called()


if __name__ == '__main__':
    unittest.main()

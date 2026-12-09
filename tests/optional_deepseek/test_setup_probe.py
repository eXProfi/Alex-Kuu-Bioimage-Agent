"""Editable connection fragments cannot redefine the reviewed offline probe."""
import asyncio
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location(
    'optional_setup', Path(__file__).resolve().parents[2] / 'scripts/setup_deepseek_worker.py')
setup = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(setup)


class StopBeforeLaunch(Exception):
    pass


class ProbeBoundaryTests(unittest.TestCase):
    def test_custom_fragment_command_args_cwd_and_import_environment_are_not_executed(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            bundle, manifest, identity = setup.checked_bundle(setup.ROOT)
            runtime, config = setup.local_paths(project, identity)
            python = runtime / ('venv/Scripts/python.exe' if setup.os.name == 'nt' else 'venv/bin/python')
            python.parent.mkdir(parents=True)
            python.write_bytes(b'never executed fixture interpreter')
            launcher = runtime / 'launch.py'
            launcher.write_bytes((bundle / 'launch.py').read_bytes())
            (runtime / 'ready.json').write_text(json.dumps(manifest), encoding='utf-8')
            original = ('[mcp_servers.deepseekWorker]\ncommand="unreviewed-executable"\n'
                        'args=["--run"]\ncwd="outside"\nenabled=true\n'
                        '[mcp_servers.deepseekWorker.env]\nPYTHONPATH="outside"\n'
                        'DEEPSEEK_API_KEY="fixture-not-real"\nDEEPSEEK_DATA_DIR="outside"\n')
            config.write_text(original, encoding='utf-8')
            with mock.patch('mcp.client.stdio.stdio_client', side_effect=StopBeforeLaunch) as launch, \
                    mock.patch.dict(setup.os.environ, {'PYTHONPATH': 'inherited-unreviewed-import'}), \
                    self.assertRaises(StopBeforeLaunch):
                asyncio.run(setup.probe(config, project))
            params = launch.call_args.args[0]
            self.assertEqual(params.command, str(python))
            self.assertEqual(params.args, ['-I', '-B', str(launcher)])
            self.assertEqual(params.cwd, str(project))
            self.assertNotIn('PYTHONPATH', params.env)
            self.assertEqual(params.env['DEEPSEEK_API_KEY'], '')
            self.assertTrue(Path(params.env['DEEPSEEK_DATA_DIR']).is_relative_to(config.parent))
            self.assertEqual(config.read_text(encoding='utf-8'), original)


if __name__ == '__main__':
    unittest.main()

"""Exercise actual Windows launchers, not just their generated wording."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts import project_entrypoints as ep


class EntrypointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='unicode \u03bb launch ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'docs').mkdir()
        self.manifest = {
            'version': 1, 'kind': 'template-reference', 'training': False,
            'mcp': {'mode': 'none', 'reason': 'isolated launcher fixture'},
            'commands': {
                name: {'argv': ['{python}', '{root}' + name + '.py'],
                       'batch': False, 'forward_args': name == 'run'}
                for name in ('build', 'run')}}
        (self.root / 'build.py').write_text('raise SystemExit(37)\n', encoding='utf-8')
        (self.root / 'run.py').write_text(
            'import json, os, sys\nprint(json.dumps({"args": sys.argv[1:], "cwd": os.getcwd()}))\n', encoding='utf-8')
        self.save()

    def save(self):
        (self.root / ep.MANIFEST).write_text(json.dumps(self.manifest), encoding='utf-8')

    def batch(self, name, *args, env=None):
        launcher = self.root / name
        command = '"' + os.environ.get('COMSPEC', 'cmd.exe') + '" /d /s /c ""' + str(launcher) + '" ' + subprocess.list2cmdline(args) + '"'
        return subprocess.run(command, cwd=self.root.parent, env=env, capture_output=True,
                              text=True, timeout=20, shell=False)

    def test_generate_check_and_refuse_unreviewed_overwrite(self):
        ep.generate(self.root)
        self.assertEqual(ep.check(self.root), [])
        (self.root / 'run.bat').write_text('custom launcher', encoding='ascii')
        with self.assertRaises(ValueError):
            ep.generate(self.root)
        self.assertEqual((self.root / 'run.bat').read_text(), 'custom launcher')
        self.assertTrue(ep.check(self.root))

    def test_product_requires_mcp_and_conditional_training_entrypoints(self):
        self.manifest['kind'] = 'product'
        with self.assertRaisesRegex(ValueError, 'declare ui'):
            ep.validate(self.manifest)
        self.manifest['ui'] = None
        with self.assertRaisesRegex(ValueError, 'real embedded or separate MCP'):
            ep.validate(self.manifest)
        self.manifest['mcp']['mode'] = 'embedded'
        ep.validate(self.manifest)
        self.manifest['training'] = True
        with self.assertRaises(ValueError):
            ep.validate(self.manifest)
        self.manifest['commands']['train'] = deepcopy(self.manifest['commands']['run'])
        ep.validate(self.manifest)
        self.manifest['mcp']['mode'] = 'separate'
        with self.assertRaises(ValueError):
            ep.validate(self.manifest)
        self.manifest['commands']['run-mcp'] = deepcopy(self.manifest['commands']['run'])
        ep.validate(self.manifest)

    def ui_product(self):
        self.manifest['kind'] = 'product'
        self.manifest['mcp']['mode'] = 'embedded'
        self.manifest['ui'] = {
            'base_locale': 'en',
            'catalogs': {'en': 'locales/en.json', 'ru': 'locales/ru.json'},
            'catalog_check': {'argv': ['{python}', '{root}check_catalogs.py'],
                              'batch': False, 'forward_args': False},
        }
        (self.root / 'locales').mkdir()
        for locale, label in [('en', 'Open'), ('ru', '\u041e\u0442\u043a\u0440\u044b\u0442\u044c')]:
            (self.root / f'locales/{locale}.json').write_text(
                json.dumps({'app.open': label}), encoding='utf-8')
        self.save()

    def test_ui_requires_complete_catalog_sources_inside_root(self):
        self.ui_product()
        catalogs = self.manifest['ui']['catalogs']
        catalogs['de'] = catalogs.pop('ru')
        with self.assertRaisesRegex(ValueError, 'Russian'):
            ep.validate(self.manifest)
        del catalogs['de']
        catalogs['ru'] = '../ru.json'
        with self.assertRaisesRegex(ValueError, 'project-relative'):
            ep.validate(self.manifest)
        catalogs['ru'] = 'locales/en.json'
        self.save()
        with self.assertRaisesRegex(ValueError, 'distinct catalog'):
            ep.generate(self.root)
        catalogs['ru'] = 'locales/ru.json'
        self.save()
        (self.root / catalogs['ru']).unlink()
        with self.assertRaisesRegex(ValueError, 'UI catalog for ru'):
            ep.generate(self.root)

    @unittest.skipUnless(os.name == 'nt', 'native Windows BAT proof')
    def test_ui_build_runs_catalog_parser_and_keeps_failure_exit(self):
        self.ui_product()
        (self.root / 'check_catalogs.py').write_text(
            "from pathlib import Path\n"
            "import json\n"
            "en, ru = (json.loads(Path('locales', tag + '.json').read_text(encoding='utf-8'))\n"
            "          for tag in ('en', 'ru'))\n"
            "raise SystemExit(0 if en and en.keys() == ru.keys() else 27)\n",
            encoding='utf-8')
        (self.root / 'build.py').write_text(
            "from pathlib import Path\nPath('built').touch()\n", encoding='utf-8')
        ep.generate(self.root)
        self.assertEqual(ep.check(self.root), [])
        result = self.batch('build.bat')
        self.assertEqual(result.returncode, 0, result.stderr)
        built = self.root / 'built'
        self.assertTrue(built.is_file())
        built.unlink()
        russian = self.root / 'locales/ru.json'
        russian.write_text('{"app.other": "wrong key"}', encoding='utf-8')
        self.assertEqual(self.batch('build.bat').returncode, 27)
        self.assertFalse(built.exists())
        russian.unlink()
        result = self.batch('build.bat')
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn('Missing required UI catalog for ru', result.stderr)
        self.assertFalse(built.exists())

    def test_reject_shell_expressions_and_private_paths(self):
        for token in ('echo & whoami', '%SECRET%', 'C:/private/file', '{root}../outside', 'line\nbreak'):
            self.manifest['commands']['run']['argv'] = [token]
            with self.subTest(token=token), self.assertRaises(ValueError):
                ep.validate(self.manifest)

    @unittest.skipUnless(os.name == 'nt', 'native Windows BAT proof')
    def test_native_unicode_spaces_other_cwd_args_and_failure_exit(self):
        ep.generate(self.root)
        result = self.batch('run.bat', 'hello world', 'unicode \u03bb')
        self.assertEqual(result.returncode, 0, result.stderr)
        value = json.loads(result.stdout)
        self.assertEqual(value['args'], ['hello world', 'unicode \u03bb'])
        self.assertEqual(Path(value['cwd']), self.root)
        self.assertEqual(self.batch('build.bat').returncode, 37)

    @unittest.skipUnless(os.name == 'nt', 'native Windows BAT proof')
    def test_child_cmd_returns_to_parent_and_propagates_failure(self):
        (self.root / 'child.cmd').write_bytes(b'@echo off\r\nexit /b 23\r\n')
        self.manifest['commands']['run'] = {'argv': ['{root}child.cmd'], 'batch': True, 'forward_args': False}
        self.save()
        ep.generate(self.root)
        self.assertEqual(self.batch('run.bat').returncode, 23)

    @unittest.skipUnless(os.name == 'nt', 'native Windows BAT proof')
    def test_missing_runtime_fails_with_actionable_diagnostic(self):
        ep.generate(self.root)
        env = os.environ.copy()
        env['PATH'] = ''
        result = self.batch('run.bat', env=env)
        self.assertEqual(result.returncode, 9009)
        self.assertIn('Python is unavailable', result.stderr)

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location(
    'deepseek_task', Path(__file__).resolve().parents[1] / 'scripts/deepseek_task.py')
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'src').mkdir()
        (self.root / 'src/main.py').write_text('x = 1\n', encoding='utf-8')
        self.task = self.root / 'task.md'
        self.task.write_text('# T\n\n## Execution Packet\n\n| Field | Value |\n| --- | --- |\n'
            '| Executor | deepseek-flash |\n| Wave | w |\n'
            '| Writable files | ["src/main.py"] |\n| Read-only files | [] |\n'
            '| Exclusive resources | [] |\n| Depends on | [] |\n'
            '| Contract | c |\n| Acceptance command | a |\n'
            '| Integration owner | lead |\n', encoding='utf-8')
        self.checks = {'test_commands': [], 'verification': None,
                       'verification_reason': 'Documentation only.'}

    def test_default(self):
        req = mod.build_request(self.root, self.task, self.checks)
        self.assertEqual(req['max_output_tokens'], 131072)

    def test_override(self):
        for value in (128, 512, 20000):
            req = mod.build_request(self.root, self.task, self.checks, value)
            self.assertEqual(req['max_output_tokens'], value)

    def test_invalid(self):
        for value in [127, 393217, True, '512', 512.0, None]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    mod.build_request(self.root, self.task, self.checks, value)

    def test_cli_rejects_bounds(self):
        checks = self.root / 'checks.json'
        checks.write_text(json.dumps(self.checks), encoding='utf-8')
        base = ['--project', str(self.root), '--task', str(self.task),
                '--checks', str(checks), '--output', str(self.root / 'out')]
        for bad in ('127', '393217'):
            with self.subTest(bad=bad):
                with self.assertRaises(SystemExit):
                    mod.main(base + ['--max-output-tokens', bad])

    def test_cli_override_forwarded(self):
        checks = self.root / 'checks.json'
        checks.write_text(json.dumps(self.checks), encoding='utf-8')
        out = self.root / 'out'
        argv = ['--project', str(self.root), '--task', str(self.task),
                '--checks', str(checks), '--output', str(out),
                '--max-output-tokens', '256']
        self.assertEqual(mod.main(argv), 0)
        request = json.loads((out / 'request.json').read_text(encoding='utf-8'))
        self.assertEqual(request['max_output_tokens'], 256)


if __name__ == '__main__':
    unittest.main()

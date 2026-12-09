"""Real offline candidate execution; no provider requests or repository writes."""
import asyncio
import hashlib
import os
import unittest
from unittest import mock

from deepseek_mcp.contracts import TaskRequest
from deepseek_mcp.verification import validate_verification, verify_candidate


def request(test_body):
    contents = {'decoder.py': 'VALUE = 1\n', 'checks/test_decoder.py': test_body}
    return TaskRequest(task_id='offline-candidate', objective='Change the decoder value.',
                       context=[{'path': path, 'content': content,
                                 'sha256': hashlib.sha256(content.encode()).hexdigest()}
                                for path, content in contents.items()],
                       allowed_files=['decoder.py'], forbidden_files=['checks/test_decoder.py'],
                       constraints=[], acceptance_criteria=['Read-only tests pass.'],
                       test_commands=[['python', '-m', 'unittest', 'discover', '-s', 'checks',
                                       '-p', 'test_decoder.py']],
                       verification={'kind': 'python-unittest', 'timeout_seconds': 10},
                       output_format='unified_diff', max_output_tokens=131072)


PATCH = ('--- a/decoder.py\n+++ b/decoder.py\n@@ -1 +1 @@\n-VALUE = 1\n+VALUE = 2\n')


class CandidateVerificationTests(unittest.TestCase):
    def test_actual_candidate_and_readonly_test_pass_without_provider_environment(self):
        task = request('import os, unittest, decoder\n'
                       'class Check(unittest.TestCase):\n'
                       '    def test_value(self):\n'
                       '        self.assertEqual(decoder.VALUE, 2)\n'
                       '        self.assertNotIn("DEEPSEEK_API_KEY", os.environ)\n')
        with mock.patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'fixture-do-not-forward'}):
            result = asyncio.run(verify_candidate(task, PATCH))
        self.assertEqual(result.status, 'passed', result.model_dump())
        self.assertEqual(result.checks[0].exit_code, 0)
        self.assertIn('Ran 1 test', result.checks[0].output)

    def test_assertion_failure_is_not_passed(self):
        task = request('import unittest, decoder\nclass Check(unittest.TestCase):\n'
                       '    def test_value(self): self.assertEqual(decoder.VALUE, 999)\n')
        result = asyncio.run(verify_candidate(task, PATCH))
        self.assertEqual(result.status, 'failed')
        self.assertNotEqual(result.checks[0].exit_code, 0)

    def test_empty_and_skipped_suites_cannot_pass(self):
        for body in ('import unittest\n',
                     'import unittest\nclass Check(unittest.TestCase):\n'
                     '    @unittest.skip("fixture")\n    def test_skip(self): pass\n'):
            with self.subTest(body=body):
                result = asyncio.run(verify_candidate(request(body), PATCH))
                self.assertEqual(result.status, 'failed')

    def test_candidate_cannot_redefine_its_postimage(self):
        task = request('import unittest\nfrom pathlib import Path\n'
                       'class Check(unittest.TestCase):\n'
                       '    def test_tamper(self): Path("decoder.py").write_text("VALUE = 8\\n")\n')
        result = asyncio.run(verify_candidate(task, PATCH))
        self.assertEqual(result.status, 'failed')
        self.assertTrue(any(check.command == ['verify', 'snapshot-integrity'] for check in result.checks))

    def test_arbitrary_shell_or_python_code_is_rejected_before_execution(self):
        task = request('import unittest\n')
        for command in (['cmd', '/c', 'echo unsafe'], ['python', '-c', 'print(1)']):
            changed = task.model_copy(update={'test_commands': [command]})
            with self.subTest(command=command), self.assertRaises(ValueError):
                validate_verification(changed)


if __name__ == '__main__':
    unittest.main()

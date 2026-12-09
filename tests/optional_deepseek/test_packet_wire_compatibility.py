"""Pure preparation must produce requests accepted by the pinned immutable SDK."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from deepseek_mcp.contracts import TaskRequest

SPEC = importlib.util.spec_from_file_location(
    'packet_builder', Path(__file__).resolve().parents[2] / 'scripts/deepseek_task.py')
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class PacketWireCompatibilityTests(unittest.TestCase):
    def test_unicode_character_boundary_roundtrips_with_full_completion_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'source.py').write_text('\u03bb' * 160000, encoding='utf-8')
            task = root / 'task.md'
            task.write_text('# Exact SDK boundary\n\n## Execution Packet\n\n'
                            '| Field | Value |\n|---|---|\n| Executor | deepseek |\n'
                            '| Wave | serial |\n| Writable files | ["source.py"] |\n'
                            '| Read-only files | [] |\n| Exclusive resources | [] |\n'
                            '| Depends on | [] |\n| Contract | Preserve exact content. |\n'
                            '| Acceptance command | Lead inspects exact content. |\n'
                            '| Integration owner | lead |\n', encoding='utf-8')
            checks = {'test_commands': [], 'verification': None,
                      'verification_reason': 'Source-only boundary fixture.'}
            packet = builder.build_request(root, task, checks, 393216)
            actual = TaskRequest.model_validate(packet)
            self.assertEqual(actual.max_output_tokens, 393216)
            self.assertEqual(len(actual.context[0].content), 160000)
            for content in ('x' * 180000, 'x' * 160001, 'binary\x00text'):
                (root / 'source.py').write_text(content, encoding='utf-8')
                with self.subTest(length=len(content)), self.assertRaises(ValueError):
                    builder.build_request(root, task, checks)


if __name__ == '__main__':
    unittest.main()

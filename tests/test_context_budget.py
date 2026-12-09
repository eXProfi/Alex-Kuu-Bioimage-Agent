"""Protect the actual import closure and preserve scope/quality on budget failures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_context_budget import audit, scoped_rule


class ContextBudgetTests(unittest.TestCase):
    def make_project(self, directory):
        root = Path(directory)
        (root / "CLAUDE.md").write_text("@AGENTS.md\n@shared.md\n", encoding="utf-8")
        (root / "AGENTS.md").write_text("@shared.md\nProtected invariants\n", encoding="utf-8")
        (root / "shared.md").write_text("Read once, preserve originals\n", encoding="utf-8")
        rules = root / ".claude/rules"
        rules.mkdir(parents=True)
        (rules / "always.md").write_text("Always-on routing\n")
        (rules / "scoped.md").write_text('---\npaths:\n  - "docs/**"\n---\nOn demand\n')
        return root

    def test_closure_deduplicates_imports_and_excludes_only_scoped_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_project(directory)
            result = audit(root, 10000, 200)
            paths = {f["path"] for f in result["files"]}
            self.assertEqual({"CLAUDE.md", "AGENTS.md", "shared.md", ".claude/rules/always.md"}, paths)
            self.assertEqual([".claude/rules/scoped.md"], result["scoped_rules_excluded"])
            self.assertTrue(result["passed"])
            self.assertEqual(sum(len((root / p).read_text()) for p in paths), result["chars"])

    def test_code_examples_are_not_native_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_project(directory)
            with (root / "CLAUDE.md").open("a") as stream:
                stream.write("`@missing.md`\n```text\n@also-missing\n```\n")
            self.assertTrue(audit(root, 10000, 200)["passed"])

    def test_external_cycle_missing_and_duplicate_entrypoint_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_project(directory)
            for content, exception, message in [
                ("@../outside-secret\n", ValueError, "External memory"),
                ("@missing.md\n", FileNotFoundError, "missing.md"),
                ("@CLAUDE.md\n", ValueError, "Cyclic memory"),
            ]:
                (root / "shared.md").write_text(content)
                with self.assertRaisesRegex(exception, message):
                    audit(root, 10000, 200)
            (root / "shared.md").write_text("safe")
            (root / ".claude/CLAUDE.md").write_text("duplicate")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                audit(root, 10000, 200)

    def test_over_budget_reports_failure_without_modifying_instructions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.make_project(directory)
            source = root / "AGENTS.md"
            before = source.read_bytes()
            result = audit(root, 1, 1)
            self.assertFalse(result["passed"])
            self.assertIn("AGENTS.md", result["oversized_files"])
            self.assertEqual(before, source.read_bytes())

    def test_empty_paths_cannot_hide_an_always_on_rule(self):
        for header in ["paths: []", "paths: [ ] # comment", "paths:",
                       "paths: null # comment", "paths: # comment\nother: x",
                       "paths:\n  - # comment only"]:
            self.assertFalse(scoped_rule("---\n" + header + "\n---\nbody"))
        self.assertTrue(scoped_rule('---\npaths: ["docs/**"]\n---\nbody'))

    def test_cli_uses_explicit_limits_and_agents_fallback_without_rewriting(self):
        with tempfile.TemporaryDirectory(prefix='native context ') as directory:
            root = Path(directory)
            source = root / 'AGENTS.md'
            source.write_text('Protected invariants\n' * 500, encoding='utf-8')
            before = source.read_bytes()
            command = [sys.executable, str(ROOT / 'scripts/check_context_budget.py'), '--root', str(root)]
            result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual([{'path': 'AGENTS.md', 'chars': len(source.read_text(encoding='utf-8')), 'lines': 500}], report['files'])
            self.assertIsNone(report['max_chars'])
            self.assertIsNone(report['max_file_lines'])
            self.assertIn('provider_cache_or_tokens', report['not_measured'])
            result = subprocess.run(command + ['--max-chars', '1'], cwd=root, capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertEqual(source.read_bytes(), before)



if __name__ == "__main__":
    unittest.main()

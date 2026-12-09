from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.check_source_files import inspect_file


class CodeOrganizationTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory(prefix="code file size ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def source(self, count: int, header: str = "", newline: str = "\n") -> Path:
        path = self.root / "cohesive_module.py"
        lines = [header] if header else []
        lines += ["# physical code line"] * (count - len(lines))
        path.write_bytes(newline.join(lines).encode("utf-8"))
        return path

    def test_exact_thresholds_include_unterminated_final_line_and_crlf(self) -> None:
        for count, expected in ((0, "pass"), (2799, "pass"), (2800, "review"), (3000, "review"), (3001, "error"), (4001, "error")):
            for newline in ("\n", "\r\n"):
                with self.subTest(count=count, newline=newline):
                    actual, status, _ = inspect_file(self.source(count, newline=newline))
                    self.assertEqual(actual, count)
                    self.assertEqual(status, expected)

    def test_valid_exception_caps_at_4000_and_is_reported(self) -> None:
        header = "# file-size-exception: reason=native parser production ordering is externally consumed; owner=parser module; split-trigger=replace positional dispatch with stable production IDs"
        for count in (3001, 4000):
            actual, status, detail = inspect_file(self.source(count, header))
            self.assertEqual((actual, status), (count, "exception"))
            self.assertIn("native parser", detail)
        self.assertEqual(inspect_file(self.source(4001, header))[1], "error")
        for prefix in ("//", "*", "--"):
            self.assertEqual(inspect_file(self.source(4000, header.replace("#", prefix, 1)))[1], "exception")

    def test_invalid_duplicate_or_late_exception_does_not_waive_limit(self) -> None:
        valid = "# file-size-exception: reason=external parser ordering; owner=parser; split-trigger=stable IDs"
        for header in (
            "# file-size-exception: reason=TBD; owner=parser; split-trigger=stable IDs",
            "# file-size-exception: reason=external parser ordering; owner=<module>; split-trigger=stable IDs",
            "# file-size-exception: reason=external parser ordering; owner=parser",
            valid.removeprefix("# "),
        ):
            self.assertEqual(inspect_file(self.source(3001, header))[1], "error", header)
        path = self.source(3001)
        lines = path.read_text(encoding="utf-8").splitlines()
        lines[40] = valid
        path.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(inspect_file(path)[1], "error", "exception on line 41 must not count")
        lines[40] = "# ordinary code"
        lines[39] = valid
        path.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(inspect_file(path)[1], "exception", "exception on line 40 must count")
        lines[0] = lines[1] = valid
        path.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual(inspect_file(path)[1], "error", "duplicate header exception is ambiguous")

    def test_cli_is_read_only_explicit_and_returns_errors(self) -> None:
        path = self.source(3000)
        before = path.read_bytes()
        command = [sys.executable, "-B", str(ROOT / "scripts/check_source_files.py")]
        result = subprocess.run(command + [str(path)], cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("REVIEW:", result.stdout)
        self.assertEqual(before, path.read_bytes())
        self.source(3001)
        result = subprocess.run(command + [str(path)], cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        for arguments in ([], [str(self.root)], [str(self.root / "missing.py")]):
            result = subprocess.run(command + arguments, cwd=self.root, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0, arguments)



if __name__ == "__main__":
    unittest.main()

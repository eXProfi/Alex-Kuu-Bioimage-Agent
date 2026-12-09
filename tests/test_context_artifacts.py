"""Exercise retained originals, stale reads and exact-vs-lossy output boundaries."""
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import slice_tool_output as output


class ContextArtifactTests(unittest.TestCase):
    def test_concurrent_capture_reuses_one_complete_object(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            data = b"error: complete log\r\n" * 2000
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                receipts = list(pool.map(lambda _: output.retain_snapshot(cache, data), range(16)))
            self.assertEqual(1, sum(not reused for _, reused in receipts))
            self.assertEqual(data, output.read_snapshot(cache, receipts[0][0]))
            self.assertEqual(1, len(list((cache / "objects").iterdir())))

    def test_corrupt_or_invalid_artifact_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            sha, _ = output.retain_snapshot(cache, b"original")
            output.snapshot_path(cache, sha).write_bytes(b"corrupt")
            for operation in (lambda: output.read_snapshot(cache, sha),
                              lambda: output.retain_snapshot(cache, b"original"),
                              lambda: output.read_snapshot(cache, "../outside")):
                with self.assertRaises(ValueError):
                    operation()

    def test_exact_keeps_unicode_bom_crlf_and_long_lines(self):
        data = ("\ufefffirst\r\n" + "\u0434\u0430\u043d\u043d\u044b\u0435 🦀" * 100 + "\r\nlast\n").encode()
        exact = output.exact_range(data, "source", 2, 2, 10)
        self.assertEqual(data.decode().splitlines(keepends=True)[1], exact["text"])
        self.assertTrue(exact["truncated"])
        whole = output.exact_range(data, "source", 1, 3, 10)
        self.assertEqual(data, whole["text"].encode())
        self.assertFalse(whole["decoding_lossy"])
        self.assertEqual("", output.exact_range(b"", "empty", 1, None, 10)["text"])
        with self.assertRaises(UnicodeDecodeError):
            output.exact_range(b"\xff", "invalid", 1, 1, 10)

    def test_log_marks_long_line_and_invalid_utf8_loss(self):
        sliced = output.slice_output(b"error:" + b"x" * 500 + b"\xff", "log", ["error"], 0, 4, 80)
        self.assertTrue(sliced["truncated"])
        self.assertTrue(sliced["decoding_lossy"])
        self.assertLessEqual(len(sliced["content"][0]["text"]), 80)

    def test_cli_snapshot_survives_live_change_and_stale_read_fails(self):
        with tempfile.TemporaryDirectory(prefix="context space ") as directory:
            folder = Path(directory)
            source = folder / "source.txt"
            source.write_bytes(b"one\r\ntwo\r\n")
            base = [sys.executable, str(ROOT / "scripts/slice_tool_output.py"),
                    "--cache-dir", str(folder / "cache"), "--kind", "exact"]
            first = subprocess.run(base + [str(source)], capture_output=True, text=True, check=True)
            receipt = json.loads(first.stdout)
            source.write_bytes(b"changed")
            stale = subprocess.run(base + [str(source), "--expect-sha256", receipt["source_sha256"]],
                                   capture_output=True, text=True)
            self.assertEqual(2, stale.returncode)
            self.assertNotIn('"text":', stale.stdout)
            snapshot = subprocess.run(base + ["--artifact", receipt["source_sha256"]],
                                      capture_output=True, text=True, check=True)
            retained = json.loads(snapshot.stdout)
            self.assertEqual("one\r\ntwo\r\n", retained["text"])
            self.assertFalse(retained["live_source_checked"])
            self.assertTrue(retained["artifact_reused"])

    def test_cli_refuses_overwrite_and_mixed_exact_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source"
            source.write_bytes(b"exact\n")
            base = [sys.executable, str(ROOT / "scripts/slice_tool_output.py"), str(source),
                    "--cache-dir", str(Path(directory) / "cache"), "--kind", "exact"]
            for flags in (["--output", str(source)], ["--pattern", "exact"], ["--end-line", "50"]):
                result = subprocess.run(base + flags, capture_output=True, text=True)
                self.assertEqual(2, result.returncode)
                self.assertEqual(b"exact\n", source.read_bytes())


if __name__ == "__main__":
    unittest.main()

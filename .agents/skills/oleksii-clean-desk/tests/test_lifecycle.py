"""Black-box lifecycle tests for Clean Desk. Set CLEAN_DESK_TEST_CLI to the script path."""
import concurrent.futures
import json
import os
import shutil
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import time
import unittest

# A non-ASCII name with a space exercises every path. The escape keeps this file ASCII.
NAME = "\u043f\u0440\u043e\u0435\u043a\u0442 QA"


class CleanDeskLifecycle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        configured = os.environ.get("CLEAN_DESK_TEST_CLI", Path(__file__).resolve().parents[1] / "scripts/clean_desk.py")
        cls.cli = Path(configured).resolve(strict=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="clean desk QA ")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.workspace = self.base / NAME
        self.workspace.mkdir()
        self.state = self.base / (NAME + " state")
        self.environment = dict(os.environ)
        self.environment["CLEAN_DESK_STATE_DIR"] = str(self.state)
        self.environment["PYTHONDONTWRITEBYTECODE"] = "1"

    def call(self, *args, workspace=None, env=None):
        return subprocess.run(
            [sys.executable, "-B", str(self.cli), "--workspace",
             str(self.workspace if workspace is None else workspace), *args],
            cwd=self.base,
            env=self.environment if env is None else env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=40, check=False,
        )

    def ok(self, *args, **kwargs):
        result = self.call(*args, **kwargs)
        self.assertEqual(result.returncode, 0, (args, result.stdout, result.stderr))
        return result.stdout

    def start(self, title=NAME + " task", **kwargs):
        result = json.loads(self.ok("start", "--task", title, **kwargs))
        self.assertRegex(result["run"], r"^[0-9a-f]{32}$")
        self.assertRegex(result["owner"], r"^[0-9a-fA-F]+$")
        self.assertIsInstance(result["previous"], list)
        self.assertIsInstance(result["audit"], dict)
        scratch = Path(result["scratch"])
        self.assertTrue(scratch.is_absolute() and scratch.is_dir(), scratch)
        return result

    def owner_args(self, record):
        return ("--run", record["run"], "--owner", record["owner"])

    def file_in_run(self, record, name, data=b"scratch"):
        path = Path(record["scratch"]) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_status_on_new_project_has_no_side_effects(self):
        expected = sorted(self.base.rglob("*"))
        self.ok("status")
        self.assertEqual(sorted(self.base.rglob("*")), expected)

    def test_normal_cleanup_preserves_deliverables_and_unowned_leftovers(self):
        final = self.workspace / "result.svg"
        final.write_text("<svg/>", encoding="utf-8")
        unowned = self.workspace / "tmp" / "draft user.txt"
        unowned.parent.mkdir()
        unowned.write_bytes(b"valuable")
        imported = self.workspace / "legacy-agent.log"
        imported.write_bytes(b"original")
        first = self.start()
        checkpoint = self.file_in_run(first, "nested/preview.svg")
        self.ok("finish", *self.owner_args(first))
        self.assertFalse(checkpoint.exists())
        self.assertEqual(final.read_text(encoding="utf-8"), "<svg/>")
        self.assertEqual(unowned.read_bytes(), b"valuable")
        self.assertEqual(imported.read_bytes(), b"original")
        self.ok("finish", *self.owner_args(first))

    def test_abrupt_exit_and_wrong_owner_do_not_clear_another_run(self):
        prev = self.start("Interrupted task")
        left = self.file_in_run(prev, "debug/last.txt")
        current = self.start("Next task")
        self.assertNotEqual(prev["run"], current["run"])
        self.assertNotEqual(prev["scratch"], current["scratch"])
        self.assertIn(prev["run"], json.dumps(current["previous"]))
        self.assertNotIn(prev["owner"], json.dumps(current["previous"]))
        self.assertEqual(left.read_bytes(), b"scratch")
        for command, extra in (("finish", []), ("seal", []), ("handoff", ["--note", "mistake"])):
            with self.subTest(command=command):
                wrong = self.call(command, "--run", prev["run"], "--owner", current["owner"], *extra)
                self.assertNotEqual(wrong.returncode, 0)
                self.assertEqual(left.read_bytes(), b"scratch")
        self.ok("finish", *self.owner_args(current))
        self.assertEqual(left.read_bytes(), b"scratch")

    def test_sealed_session_swept_by_next_start(self):
        prev = self.start()
        left = self.file_in_run(prev, "notes/tmp.txt")
        self.ok("seal", *self.owner_args(prev))
        self.assertEqual(left.read_bytes(), b"scratch")
        self.start()
        self.assertFalse(left.exists())
        self.start("Repeated start")

    def test_modified_sealed_payload_survives_next_start(self):
        prev = self.start()
        left = self.file_in_run(prev, "output-unique-to-test.blob", b"before")
        self.ok("seal", *self.owner_args(prev))
        left.write_bytes(b"edited!")
        self.start()
        # A guarded implementation may move the edited data to a recovery area.
        survivors = [p for p in self.base.rglob(left.name) if p.is_file()]
        self.assertIn(b"edited!", [p.read_bytes() for p in survivors])

    def test_explicit_handoff_has_one_new_owner(self):
        prev = self.start()
        left = self.file_in_run(prev, "keep.evidence", b"progress")
        note = NAME + ": recalculate the last table"
        self.ok("handoff", *self.owner_args(prev), "--note", note)
        next_run = self.start()
        self.assertIn(prev["run"], json.dumps(next_run["previous"]))
        self.assertEqual(left.read_bytes(), b"progress")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.call, "resume", "--run", prev["run"])
                       for _ in range(2)]
            attempts = [task.result() for task in futures]
        winners = [r for r in attempts if r.returncode == 0]
        self.assertEqual(len(winners), 1,
                         [(r.returncode, r.stdout, r.stderr) for r in attempts])
        claimed = json.loads(winners[0].stdout)
        self.assertIn(note, json.dumps([claimed, next_run["previous"]], ensure_ascii=False))
        token = claimed["owner"]
        self.assertNotEqual(token, prev["owner"])
        self.assertNotEqual(self.call("finish", *self.owner_args(prev)).returncode, 0)
        self.assertEqual(left.read_bytes(), b"progress")
        self.ok("finish", "--run", prev["run"], "--owner", token)
        self.assertFalse(left.exists())

    def test_concurrent_starts_preserve_independent_payloads(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(self.start, str(n)) for n in range(3)]
            runs = [task.result() for task in futures]
        self.assertEqual(len({r["run"] for r in runs}), 3)
        paths = [self.file_in_run(r, "job.dat") for r in runs]
        self.ok("finish", *self.owner_args(runs[1]))
        self.assertEqual([p.exists() for p in paths], [True, False, True])

    def test_workspace_isolation(self):
        other = self.base / "second project"
        other.mkdir()
        first = self.start()
        pending = self.file_in_run(first, "artifact.tmp")
        self.ok("seal", *self.owner_args(first))
        foreign = self.start(workspace=other)
        self.assertNotIn(first["run"], json.dumps(foreign["previous"]))
        self.assertEqual(pending.read_bytes(), b"scratch")
        self.start()
        self.assertFalse(pending.exists())

    def test_recover_checks_snapshot_stopped_and_rotates_ownership(self):
        previous = self.start()
        left = self.file_in_run(previous, "progress", b"previous")
        run_args = ("--run", previous["run"])
        before = json.loads(self.ok("inspect", *run_args))
        self.assertIn("progress", before["paths"])
        self.assertNotIn(previous["owner"], json.dumps(before))
        self.assertNotEqual(self.call("recover", *run_args, "--fingerprint", before["fingerprint"]).returncode, 0)
        # An earlier inspection cannot authorize transfer of a changed scratch tree.
        left.write_bytes(b"updated!")
        self.assertNotEqual(self.call("recover", *run_args, "--fingerprint", before["fingerprint"],
                                      "--stopped").returncode, 0)
        after = json.loads(self.ok("inspect", *run_args))
        self.assertNotEqual(before["fingerprint"], after["fingerprint"])
        claim_args = ("recover", *run_args, "--fingerprint", after["fingerprint"], "--stopped")
        winner = json.loads(self.ok(*claim_args))
        self.assertNotEqual(winner["owner"], previous["owner"])
        self.assertEqual(left.read_bytes(), b"updated!")
        self.assertNotEqual(self.call("finish", *self.owner_args(previous)).returncode, 0)
        # This claim was reviewed before a different owner took over. Replaying it
        # must not invalidate the token just given to that owner.
        self.assertNotEqual(self.call(*claim_args).returncode, 0)
        self.ok("finish", "--run", previous["run"], "--owner", winner["owner"])

    def test_workspace_replacement_does_not_claim_previous_runs(self):
        previous = self.start()
        left = self.file_in_run(previous, "evidence")
        fingerprint = json.loads(self.ok("inspect", "--run", previous["run"]))["fingerprint"]
        old_workspace = self.base / "old project"
        self.workspace.rename(old_workspace)
        self.workspace.mkdir()
        current = self.start("Fresh directory with same name")
        self.assertNotIn(previous["run"], json.dumps(current["previous"]))
        self.assertNotEqual(self.call("recover", "--run", previous["run"], "--stopped",
                                      "--fingerprint", fingerprint).returncode, 0)
        self.assertEqual(left.read_bytes(), b"scratch")

    @unittest.skipUnless(shutil.which("git"), "Git is optional")
    def test_existing_git_inventory_is_read_only(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.workspace), *args], check=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
        git("init", "-q")
        historic = self.workspace / "tmp" / "user-work.md"
        historic.parent.mkdir()
        historic.write_bytes(b"keep tracked")
        ignored = self.workspace / "debug.log"
        ignored.write_bytes(b"keep unowned")
        (self.workspace / ".gitignore").write_bytes(b"debug.log\n")
        git("add", "tmp/user-work.md", ".gitignore")
        plain = self.workspace / "preview.png"
        plain.write_bytes(b"deliverable?")
        confidential = self.workspace / ".env.tmp"
        confidential.write_bytes(b"sentinel should never appear")
        before = git("status", "--porcelain=v1", "-z", "--untracked-files=all")
        report = json.loads(self.ok("audit"))
        candidates = {c["path"]: c.get("git") for c in report["candidates"]}
        self.assertIn("preview.png", candidates)
        self.assertEqual(candidates.get("debug.log"), "ignored")
        self.assertNotIn("tmp", candidates)
        self.assertNotIn(".env.tmp", candidates)
        self.assertNotIn("sentinel should never appear", json.dumps(report))
        self.assertGreaterEqual(report["tracked_candidates_omitted"], 1)
        self.assertEqual(git("status", "--porcelain=v1", "-z", "--untracked-files=all"), before)
        self.assertEqual(historic.read_bytes(), b"keep tracked")
        self.assertEqual(ignored.read_bytes(), b"keep unowned")
        self.assertFalse(self.state.exists())

    def test_invalid_run_ids_leave_files_intact(self):
        first = self.start()
        scratch = self.file_in_run(first, "pinned.tmp")
        outside = self.base / "precious"
        outside.write_bytes(b"private")
        for bad_id in ("..", "../precious", str(outside), "a" * 31, "g" * 32):
            with self.subTest(bad_id=bad_id):
                result = self.call("finish", "--run", bad_id, "--owner", first["owner"])
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(scratch.read_bytes(), b"scratch")
                self.assertEqual(outside.read_bytes(), b"private")

    def test_missing_workspace_rejected_without_creating_it(self):
        absent = self.base / "missing workspace"
        result = self.call("start", "--task", "bad workspace", workspace=absent)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(absent.exists())

    def test_link_to_external_tree_never_traversed(self):
        external = self.base / "external"
        external.mkdir()
        precious = external / "precious"
        precious.write_bytes(b"keep outside bytes")
        first = self.start()
        link = Path(first["scratch"]) / "link-to-external"
        try:
            link.symlink_to(external, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Directory symlinks unavailable: {exc}")
        # Refusing the entire run or unlinking just the link are both safe.
        self.call("finish", *self.owner_args(first))
        self.start()
        self.assertEqual(precious.read_bytes(), b"keep outside bytes")
        self.assertEqual(list(external.iterdir()), [precious])

    def test_audit_finds_scratch_names_without_git(self):
        for folder in ("tmp", "_tmp2", "template", "src/scratchpad", "docs"):
            (self.workspace / folder).mkdir(parents=True)
        for name in ("tmpclaude-1a2b-cwd", "notes.bak", "build.log", "temporary.md",
                     "report.md", "docs/debug-preview.png"):
            (self.workspace / name).write_bytes(b"x")
        report = json.loads(self.ok("audit"))
        found = {c["path"]: c["kind"] for c in report["candidates"]}
        self.assertEqual(found, {
            "tmp": "directory", "_tmp2": "directory", "src/scratchpad": "directory",
            "tmpclaude-1a2b-cwd": "file", "notes.bak": "file", "build.log": "file",
            "docs/debug-preview.png": "file"})
        self.assertFalse(report["truncated"])

    @unittest.skipUnless(shutil.which("git"), "Git is optional")
    def test_ignored_tool_caches_are_counted_not_listed(self):
        subprocess.run(["git", "-C", str(self.workspace), "init", "-q"], check=True)
        (self.workspace / ".gitignore").write_bytes(b"__pycache__/\n")
        (self.workspace / "__pycache__").mkdir()
        (self.workspace / ".pytest_cache").mkdir()
        report = json.loads(self.ok("audit"))
        found = {c["path"]: c["git"] for c in report["candidates"]}
        self.assertEqual(found, {".pytest_cache": "untracked"})
        self.assertEqual(report["ignored_caches_omitted"], 1)

    def test_scripts_rewritten_and_readonly_scratch_files_are_cleaned(self):
        run = self.start()
        # Windows reports these differently by path and by handle: execute bits
        # for script suffixes, and a change time later than the creation time.
        self.file_in_run(run, "probe.bat", b"@echo off\r\n")
        self.file_in_run(run, "bin/tool.exe", b"MZ")
        log = self.file_in_run(run, "out/run.log", b"first")
        time.sleep(0.05)
        log.write_bytes(b"second, written later")
        self.file_in_run(run, "out/locked.txt").chmod(stat.S_IREAD)
        self.assertEqual(json.loads(self.ok("inspect", "--run", run["run"]))["entries"], 6)
        result = json.loads(self.ok("finish", *self.owner_args(run)))
        self.assertEqual((result["state"], result["removed"]), ("cleaned", 7))
        self.assertFalse(Path(run["scratch"]).exists())

    @unittest.skipIf(os.name == "nt", "POSIX directory permissions")
    def test_readonly_scratch_directory_is_cleaned(self):
        run = self.start()
        folder = self.file_in_run(run, "cache/module/file.txt").parent
        folder.chmod(0o555)
        self.addCleanup(lambda: folder.exists() and folder.chmod(0o755))
        result = json.loads(self.ok("finish", *self.owner_args(run)))
        self.assertEqual(result["state"], "cleaned")
        self.assertFalse(Path(run["scratch"]).exists())

    def test_check_and_finish_report_what_appeared_during_the_run(self):
        (self.workspace / "src").mkdir()
        (self.workspace / "src" / "app.py").write_bytes(b"pass")
        (self.workspace / "old-notes").mkdir()
        run = self.start()
        self.assertEqual(json.loads(self.ok("check", "--run", run["run"]))["desk"]["new_entries"], [])
        (self.workspace / "probe-output").mkdir()
        (self.workspace / "probe-output" / "deep.txt").write_bytes(b"x")
        (self.workspace / "src" / "tmp_fix.py").write_bytes(b"x")
        (self.workspace / "result.md").write_bytes(b"deliverable")
        report = json.loads(self.ok("check", "--run", run["run"]))
        new = {e["path"]: e for e in report["desk"]["new_entries"]}
        self.assertEqual(set(new), {"probe-output", "src/tmp_fix.py", "result.md"})
        self.assertEqual(new["probe-output"]["kind"], "directory")
        self.assertIn("hint", new["src/tmp_fix.py"])
        self.assertNotIn("hint", new["result.md"])
        self.assertIn("src/tmp_fix.py", [c["path"] for c in report["audit"]["candidates"]])
        self.assertNotIn(run["owner"], json.dumps(report))
        shutil.rmtree(self.workspace / "probe-output")
        (self.workspace / "src" / "tmp_fix.py").unlink()
        done = json.loads(self.ok("finish", *self.owner_args(run)))
        self.assertEqual(done["state"], "cleaned")
        self.assertEqual([e["path"] for e in done["desk"]["new_entries"]], ["result.md"])

    def test_trash_quarantines_named_leftovers_and_keeps_them_restorable(self):
        junk = self.workspace / "old audit" / "evidence.json"
        junk.parent.mkdir()
        junk.write_bytes(b"prior agent")
        stray = self.workspace / "docs" / "debug-preview.png"
        stray.parent.mkdir()
        stray.write_bytes(b"png")
        keep = self.workspace / "docs" / "guide.md"
        keep.write_bytes(b"keep")
        run = self.start()
        # Relative to the workspace, absolute, and one already inside another.
        result = json.loads(self.ok("trash", "--reason", NAME + ": unowned leftovers",
                                    "--run", run["run"], "old audit", str(stray),
                                    "old audit/evidence.json"))
        self.assertEqual(result["state"], "trashed")
        self.assertEqual({m["path"] for m in result["moved"]}, {"old audit", "docs/debug-preview.png"})
        batch = Path(result["trash"])
        self.assertEqual(batch.parent, self.workspace / "_trash")
        self.assertEqual((batch / "files/old audit/evidence.json").read_bytes(), b"prior agent")
        self.assertEqual((batch / "files/docs/debug-preview.png").read_bytes(), b"png")
        self.assertFalse(junk.parent.exists() or stray.exists())
        self.assertEqual(keep.read_bytes(), b"keep")
        manifest = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
        self.assertEqual((manifest["reason"], manifest["run"]),
                         (NAME + ": unowned leftovers", run["run"]))
        self.assertEqual(manifest["items"], result["moved"])
        self.assertEqual((self.workspace / "_trash/.gitignore").read_text(encoding="utf-8"), "*\n")
        self.assertEqual(json.loads(self.ok("status"))["trash"]["batches"], 1)
        # The quarantine is neither a leftover to triage nor something the run left behind.
        report = json.loads(self.ok("check", "--run", run["run"]))
        self.assertEqual(report["desk"]["new_entries"], [])
        self.assertNotIn("_trash", json.dumps(report["audit"]["candidates"]))

    def test_trash_refuses_protected_paths_without_moving_anything(self):
        (self.workspace / ".git").mkdir()
        (self.workspace / ".git" / "config").write_bytes(b"[core]")
        loose = self.workspace / "tmp"
        loose.mkdir()
        outside = self.base / "precious"
        outside.write_bytes(b"private")
        for bad in (".git", ".git/config", "..", "tmp/../..", str(outside), "missing", "_trash", "."):
            with self.subTest(bad=bad):
                result = self.call("trash", "--reason", "test", "tmp", bad)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("Nothing was moved", json.loads(result.stdout)["error"])
                self.assertTrue(loose.is_dir())
        self.assertEqual(outside.read_bytes(), b"private")
        self.assertFalse((self.workspace / "_trash").exists())

    @unittest.skipUnless(shutil.which("git"), "Git is optional")
    def test_trash_refuses_tracked_content_and_stays_out_of_git(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.workspace), *args], check=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
        git("init", "-q")
        tracked = self.workspace / "tmp" / "user-work.md"
        tracked.parent.mkdir()
        tracked.write_bytes(b"keep tracked")
        git("add", "tmp/user-work.md")
        loose = self.workspace / "scratch" / "probe.txt"
        loose.parent.mkdir()
        loose.write_bytes(b"x")
        refused = self.call("trash", "--reason", "cleanup", "tmp", "scratch")
        self.assertEqual(refused.returncode, 2, refused.stdout)
        self.assertIn("tracked by Git", json.loads(refused.stdout)["error"])
        self.assertTrue(tracked.is_file() and loose.is_file())
        moved = json.loads(self.ok("trash", "--reason", "cleanup", "scratch"))
        self.assertEqual(moved["moved"], [{"path": "scratch", "kind": "directory"}])
        self.assertNotIn(b"_trash", git("status", "--porcelain=v1", "--untracked-files=all"))
        self.assertEqual(tracked.read_bytes(), b"keep tracked")

    @unittest.skipUnless(os.name == "nt", "Windows sharing and device names")
    def test_trash_reports_entries_in_use_and_moves_a_device_named_file(self):
        def literal(path):
            return "\\\\?\\" + str(path)
        device = self.workspace / "nul"
        with open(literal(device), "wb"):
            pass
        busy = self.workspace / "tmp" / "held.log"
        busy.parent.mkdir()
        self.assertIn("nul", [c["path"] for c in json.loads(self.ok("audit"))["candidates"]])
        with open(busy, "wb"):
            result = self.call("trash", "--reason", "Mistyped redirect and stale logs", "nul", "tmp")
        report = json.loads(result.stdout)
        moved = Path(report["trash"]) / "files" / "nul"
        # The standard cleanup cannot address this name.
        self.addCleanup(lambda: os.path.lexists(literal(moved)) and os.unlink(literal(moved)))
        self.assertEqual((result.returncode, report["state"]), (2, "partial"))
        self.assertEqual(report["moved"], [{"path": "nul", "kind": "file"}])
        self.assertEqual([item["path"] for item in report["failed"]], ["tmp"])
        self.assertTrue(busy.is_file())
        self.assertFalse(os.path.lexists(literal(device)))

    def test_trash_refuses_the_installed_skill_itself(self):
        home = self.workspace / ".agents" / "skills" / "oleksii-clean-desk"
        shutil.copytree(self.cli.parent, home / "scripts",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (home / "SKILL.md").write_bytes(b"skill")
        installed = home / "scripts" / self.cli.name
        for target in (".agents", ".agents/skills/oleksii-clean-desk",
                       ".agents/skills/oleksii-clean-desk/SKILL.md"):
            with self.subTest(target=target):
                result = subprocess.run(
                    [sys.executable, "-B", str(installed), "--workspace", str(self.workspace),
                     "trash", "--reason", "wrong target", target],
                    env=self.environment, capture_output=True, text=True, encoding="utf-8",
                    timeout=40)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("part of this skill", json.loads(result.stdout)["error"])
        self.assertEqual((home / "SKILL.md").read_bytes(), b"skill")


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Prove preservation and path boundaries of the explicit Caveman updater."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "update_caveman.py"
SPEC = importlib.util.spec_from_file_location("caveman_update", SCRIPT)
updater = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updater)


class CavemanUpdateTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="caveman-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "project"
        self.root.mkdir()
        self.old_commit = "a" * 40
        self.new_commit = "b" * 40
        self.bundle = {
            "skills/caveman/SKILL.md": b"---\nname: caveman\n---\nOriginal skill.\n",
            "LICENSE": b"Apache License\nVersion 2.0\n",
            "LICENSE-MIT": b"MIT License\n",
            "NOTICE": b"Copyright 2026 Julius Brussee\n",
            "LICENSING.md": b"Apache 2.0, with retained MIT notices.\n",
        }
        self.manifest = {
            "schema_version": 1, "repository": updater.REPOSITORY,
            "commit": self.old_commit, "reviewed_commit": self.old_commit,
            "review_status": "reviewed-skill-and-license",
            "files": {},
        }
        for source, destination in updater.FILES.items():
            target = self.root / destination
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(self.bundle[source])
            self.manifest["files"][source] = {
                "destination": destination, "sha256": updater.digest(self.bundle[source]),
            }
        (self.root / updater.MANIFEST).write_text(json.dumps(self.manifest), encoding="utf-8")
        self.before = self.contents()
        self.stages = []
        original_mkdtemp = tempfile.mkdtemp

        def stage(*args, **kwargs):
            kwargs["dir"] = self.temporary.name
            result = original_mkdtemp(*args, **kwargs)
            self.stages.append(Path(result))
            return result

        patcher = mock.patch.object(updater.tempfile, "mkdtemp", side_effect=stage)
        patcher.start()
        self.addCleanup(patcher.stop)

    def contents(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for path in self.root.rglob("*") if path.is_file()}

    def download(self, url):
        prefix = f"{updater.RAW}/{self.new_commit}/"
        self.assertTrue(url.startswith(prefix))
        return self.bundle[url.removeprefix(prefix)]

    def test_offline_check_is_read_only_and_never_downloads(self):
        download = mock.Mock(side_effect=AssertionError("network"))
        result = updater.check(self.root, offline=True, downloader=download)
        download.assert_not_called()
        self.assertEqual(result["status"], "intact")
        self.assertEqual(self.contents(), self.before)

    def test_network_failure_preserves_every_installed_file(self):
        with self.assertRaises(OSError):
            updater.update(self.root, self.new_commit,
                           downloader=mock.Mock(side_effect=OSError("network unavailable")))
        self.assertEqual(self.contents(), self.before)

    def test_partial_download_failure_removes_incomplete_external_stage(self):
        downloads = 0

        def fail_after_partial_download(url):
            nonlocal downloads
            downloads += 1
            if downloads == 3:
                self.assertTrue((self.stages[-1] / "download" / "LICENSE").is_file())
                raise OSError("injected partial download failure")
            return self.download(url)

        with self.assertRaisesRegex(OSError, "partial download failure"):
            updater.update(self.root, self.new_commit, downloader=fail_after_partial_download)
        self.assertEqual(len(self.stages), 1)
        self.assertFalse(self.stages[0].exists())
        self.assertEqual(self.contents(), self.before)

    def test_changed_license_is_rejected_even_with_force(self):
        self.bundle["LICENSE"] = b"Different license\n"
        with self.assertRaisesRegex(updater.UpdateError, "LICENSE changed"):
            updater.update(self.root, self.new_commit, force=True, downloader=self.download)
        self.assertEqual(self.contents(), self.before)
        self.assertFalse(self.stages[-1].exists())

    def test_wrong_native_skill_identity_is_rejected(self):
        self.bundle["skills/caveman/SKILL.md"] = b"---\nname: another-skill\n---\nUnexpected.\n"
        with self.assertRaisesRegex(updater.UpdateError, "identity/frontmatter"):
            updater.update(self.root, self.new_commit, downloader=self.download)
        self.assertEqual(self.contents(), self.before)

    def test_modified_skill_is_preserved_before_any_download(self):
        target = self.root / updater.FILES["skills/caveman/SKILL.md"]
        target.write_bytes(b"Local reviewed change.\n")
        before = self.contents()
        download = mock.Mock(side_effect=AssertionError("must not download"))
        with self.assertRaisesRegex(updater.UpdateError, "Local changes"):
            updater.update(self.root, self.new_commit, downloader=download)
        download.assert_not_called()
        self.assertEqual(self.contents(), before)

    def test_force_backs_up_local_changes_and_new_revision_is_unreviewed(self):
        target = self.root / updater.FILES["skills/caveman/SKILL.md"]
        target.write_bytes(b"Local change.\n")
        result = updater.update(self.root, self.new_commit, force=True, downloader=self.download)
        saved = Path(result["staging_and_backup"]) / "previous" / updater.FILES["skills/caveman/SKILL.md"]
        self.assertEqual(saved.read_bytes(), b"Local change.\n")
        manifest = updater.load_manifest(self.root)
        self.assertEqual(manifest["review_status"], "unreviewed")
        self.assertEqual(manifest["reviewed_commit"], self.old_commit)
        self.assertEqual(updater.check(self.root, offline=True)["status"], "intact")

    def test_new_revision_does_not_inherit_initial_verification_claims(self):
        self.manifest.update({
            "upstream_version": "4.1.0",
            "source_ref": "main, exact commit after the v4.1.0 release",
            "integrity": "Git object fsck passed; immutable raw GitHub bytes matched Git blobs.",
            "review_scope": "Native standard response skill, upstream license and attributions reviewed.",
            "evidence_local_date": "2026-11-15 Europe/Kyiv",
        })
        (self.root / updater.MANIFEST).write_text(json.dumps(self.manifest), encoding="utf-8")
        updater.update(self.root, self.new_commit, downloader=self.download)
        manifest = updater.load_manifest(self.root)
        self.assertEqual(manifest["commit"], self.new_commit)
        self.assertEqual(manifest["review_status"], "unreviewed")
        self.assertEqual(manifest["reviewed_commit"], self.old_commit)
        self.assertIsNone(manifest["upstream_version"])
        self.assertNotIn("v4.1.0", manifest["source_ref"])
        self.assertNotIn("fsck passed", manifest["integrity"])
        self.assertIn("No Git object fsck", manifest["integrity"])
        self.assertIn("has not been source-reviewed", manifest["review_scope"])
        self.assertNotIn("evidence_local_date", manifest)

    def test_partial_write_error_restores_previous_bundle(self):
        self.bundle["skills/caveman/SKILL.md"] += b"New line.\n"
        original_write = updater.atomic_write
        calls = 0

        def fail_once(path, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("injected disk failure")
            original_write(path, data)

        with mock.patch.object(updater, "atomic_write", side_effect=fail_once):
            with self.assertRaisesRegex(updater.UpdateError, "Previous files restored"):
                updater.update(self.root, self.new_commit, downloader=self.download)
        self.assertEqual(self.contents(), self.before)

    def test_rollback_continues_after_deleted_file_and_reports_backup(self):
        self.bundle["skills/caveman/SKILL.md"] += b"New line.\n"
        original_write = updater.atomic_write
        first = updater.FILES["skills/caveman/SKILL.md"]
        deleted = updater.FILES["LICENSE"]
        failed = self.root / updater.FILES["LICENSE-MIT"]

        def delete_then_fail(path, data):
            if path == failed:
                (self.root / deleted).unlink()
                raise OSError("injected third-write failure")
            original_write(path, data)

        with mock.patch.object(updater, "atomic_write", side_effect=delete_then_fail):
            with self.assertRaises(updater.UpdateError) as caught:
                updater.update(self.root, self.new_commit, downloader=self.download)
        self.assertEqual((self.root / first).read_bytes(), self.before[str(Path(first))])
        self.assertFalse((self.root / deleted).exists())
        self.assertIn("Rollback needs attention: " + deleted, str(caught.exception))
        self.assertIn("External staging/backup: " + str(self.stages[-1]), str(caught.exception))
        backup = self.stages[-1] / "previous" / deleted
        self.assertEqual(backup.read_bytes(), self.bundle["LICENSE"])

    def test_rollback_continues_after_path_validation_failure(self):
        paths = {name: self.root / name for name in ("a.txt", "b.txt", "c.txt")}
        original = {name: b"old" for name in paths}
        for path in paths.values():
            path.write_bytes(b"old")
        replacements = {name: ("new-" + name).encode() for name in paths}
        original_write = updater.atomic_write
        original_safe_path = updater.safe_path
        rollback = False

        def fail_third(path, data):
            nonlocal rollback
            if path == paths["c.txt"]:
                rollback = True
                raise OSError("injected third-write failure")
            original_write(path, data)

        def reject_second(root, relative):
            if rollback and relative == "b.txt":
                raise updater.UpdateError("injected inaccessible managed path")
            return original_safe_path(root, relative)

        with mock.patch.object(updater, "atomic_write", side_effect=fail_third):
            with mock.patch.object(updater, "safe_path", side_effect=reject_second):
                with self.assertRaisesRegex(updater.UpdateError, "Rollback needs attention: b.txt"):
                    updater.install(self.root, replacements, original)
        self.assertEqual(paths["a.txt"].read_bytes(), b"old")
        self.assertEqual(paths["b.txt"].read_bytes(), replacements["b.txt"])

    def test_traversal_absolute_and_windows_paths_are_rejected(self):
        for relative in ("../outside", "/outside", "C:/outside", "a\\b", "a/../b", "a//b"):
            with self.subTest(relative=relative), self.assertRaises(updater.UpdateError):
                updater.safe_path(self.root, relative)

    @unittest.skipUnless(os.name == "nt", "Windows junction test")
    def test_windows_junction_inside_root_is_rejected(self):
        actual = self.root / "actual"
        linked = self.root / "linked"
        actual.mkdir()
        marker = actual / "managed.txt"
        marker.write_bytes(b"Preserve junction target")
        command = ["cmd.exe", "/d", "/c", "mklink", "/J", str(linked), str(actual)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            self.skipTest("Cannot create a Windows junction: " + result.stderr.strip())
        try:
            self.assertFalse(linked.is_symlink())
            self.assertEqual(linked.resolve(), actual.resolve())
            with self.assertRaisesRegex(updater.UpdateError, "link"):
                updater.safe_path(self.root, "linked/managed.txt")
            with self.assertRaisesRegex(updater.UpdateError, "link"):
                updater.safe_path(self.root, "linked/new/managed.txt")
        finally:
            # The link itself is a checked direct child. Never recursively remove it.
            self.assertEqual(linked.absolute().parent, self.root.absolute())
            os.rmdir(linked)
        self.assertEqual(marker.read_bytes(), b"Preserve junction target")

    def test_manifest_cannot_redirect_a_managed_file(self):
        self.manifest["files"]["NOTICE"]["destination"] = "../outside.md"
        (self.root / updater.MANIFEST).write_text(json.dumps(self.manifest), encoding="utf-8")
        with self.assertRaisesRegex(updater.UpdateError, "Invalid provenance"):
            updater.update(self.root, self.new_commit, downloader=self.download)

    def test_concurrent_edit_survives_transaction_failure(self):
        first = updater.FILES["skills/caveman/SKILL.md"]
        second = updater.FILES["LICENSE"]
        replacement = {first: b"New skill", second: b"New license"}
        original = {first: (self.root / first).read_bytes(), second: (self.root / second).read_bytes()}
        (self.root / second).write_bytes(b"Concurrent license edit")
        with self.assertRaisesRegex(updater.UpdateError, "Concurrent edit"):
            updater.install(self.root, replacement, original)
        self.assertEqual((self.root / first).read_bytes(), original[first])
        self.assertEqual((self.root / second).read_bytes(), b"Concurrent license edit")


if __name__ == "__main__":
    unittest.main()

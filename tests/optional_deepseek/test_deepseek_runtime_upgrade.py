"""Upgrade only reviewed worker paths; preserve main model/auth and custom tools."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("worker_setup", ROOT / "scripts/setup_deepseek_worker.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class RuntimeUpgrade(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.path = self.home / "config.toml"
        self.runtimes = []
        for identity in ("a" * 16, "b" * 16):
            root = self.home / "tools/deepseek-worker" / identity
            root.mkdir(parents=True)
            launcher = root / "launch.py"
            launcher.write_bytes(b"# reviewed launcher\n")
            (root / "ready.json").write_text(json.dumps({"sha256": {
                "launch.py": hashlib.sha256(launcher.read_bytes()).hexdigest()}}))
            python = root / "venv/Scripts/python.exe"
            self._write_runtime(root, python)
            self.runtimes.append((python, launcher))

    def _write_runtime(self, root, python):
        lock = root / "requirements.lock"
        lock.write_bytes(b"locked\n")
        (root / "venv").mkdir(exist_ok=True)
        (root / "venv/pyvenv.cfg").write_bytes(b"base=fixture\n")
        python.parent.mkdir(parents=True)
        python.write_bytes(b"same interpreter\n")
        launcher = root / "launch.py"
        (root / "ready.json").write_text(json.dumps({"sha256": {
            "launch.py": hashlib.sha256(launcher.read_bytes()).hexdigest(),
            "requirements.lock": hashlib.sha256(lock.read_bytes()).hexdigest()}}))

    def block(self, index):
        python, launcher = self.runtimes[index]
        return setup.config_block(python, launcher, None)

    def previous_block(self, index):
        block = self.block(index)
        block = block.replace(f"tool_timeout_sec = {setup.TOOL_TIMEOUT_SEC}",
                              f"tool_timeout_sec = {setup.PREVIOUS_TOOL_TIMEOUT_SEC}")
        return block.replace(json.dumps(setup.ENV_VARS), json.dumps(setup.PREVIOUS_ENV_VARS))

    def test_upgrade_preserves_every_unrelated_setting_and_is_idempotent(self):
        before = ('model="lead-model"\n[model_providers.private]\nbase_url="https://private.example"\n'
                  '[mcp_servers.other]\ncommand="custom"\nenabled=false\n' + self.block(0))
        self.path.write_text(before)
        old = tomllib.loads(before)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        after = tomllib.loads(self.path.read_text())
        for field in ("command", "args"):
            old["mcp_servers"]["deepseekWorker"][field] = after["mcp_servers"]["deepseekWorker"][field]
        self.assertEqual(after, old)
        self.assertEqual(len(list(self.home.glob("*.bak"))), 1)
        data = self.path.read_bytes()
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        self.assertEqual(self.path.read_bytes(), data)
        self.assertEqual(len(list(self.home.glob("*.bak"))), 1)

    def test_custom_command_or_changed_launcher_is_preserved(self):
        for changed in (self.block(0).replace("launch.py", "custom.py"), self.block(0)):
            self.path.write_text(changed)
            self.runtimes[0][1].write_bytes(b"# changed\n")
            with self.assertRaises(ValueError):
                setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
            self.assertEqual(self.path.read_text(), changed)

    def test_paired_interpreter_moves_only_owned_pythonpath(self):
        old_python = self.runtimes[0][0]
        import_root = setup.site_packages(self.runtimes[1][0].parents[1])
        import_root.mkdir(parents=True, exist_ok=True)
        before = self.block(0)
        self.path.write_text(before)
        desired = setup.config_block(old_python, self.runtimes[1][1], None, import_root)
        setup.write_preserving(self.path, desired, append_server=True, upgrade_runtime=True)
        after = tomllib.loads(self.path.read_text())["mcp_servers"]["deepseekWorker"]
        expected = tomllib.loads(before)["mcp_servers"]["deepseekWorker"]
        expected["args"] = desired and tomllib.loads(desired)["mcp_servers"]["deepseekWorker"]["args"]
        expected["env"]["PYTHONPATH"] = str(import_root)
        self.assertEqual(after, expected)

    def test_paired_interpreter_wrong_import_root_rejected(self):
        old_python = self.runtimes[0][0]
        self.path.write_text(self.block(0))
        before = self.path.read_bytes()
        desired = setup.config_block(old_python, self.runtimes[1][1], None,
                                     self.runtimes[1][0].parents[1] / "lib/site-packages")
        with self.assertRaises(ValueError):
            setup.write_preserving(self.path, desired, append_server=True, upgrade_runtime=True)
        self.assertEqual(self.path.read_bytes(), before)

    def test_canonical_allowlist_migrates_but_custom_is_preserved(self):
        migrated = self.block(0).replace(json.dumps(setup.TOOLS), json.dumps(setup.PREVIOUS_TOOLS))
        self.path.write_text(migrated)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        self.assertEqual(tomllib.loads(self.path.read_text())["mcp_servers"]["deepseekWorker"]["enabled_tools"], setup.TOOLS)
        custom = self.block(0).replace(json.dumps(setup.TOOLS), json.dumps(["deepseek"]))
        self.path.write_text(custom)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        self.assertEqual(tomllib.loads(self.path.read_text())["mcp_servers"]["deepseekWorker"]["enabled_tools"], ["deepseek"])

    def test_no_upgrade_flag_preserves_differing_registration(self):
        self.path.write_text(self.block(0))
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            setup.write_preserving(self.path, self.block(1), append_server=True)
        self.assertEqual(self.path.read_bytes(), before)

    def test_managed_timeout_and_env_vars_upgrade_with_paths(self):
        before = 'model="lead-model"\n' + self.previous_block(0)
        self.assertNotIn(json.dumps(setup.ENV_VARS), before)
        self.path.write_text(before)
        old = tomllib.loads(before)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        after = tomllib.loads(self.path.read_text())
        worker = old["mcp_servers"]["deepseekWorker"]
        worker["command"] = after["mcp_servers"]["deepseekWorker"]["command"]
        worker["args"] = after["mcp_servers"]["deepseekWorker"]["args"]
        worker["tool_timeout_sec"] = 3600
        worker["env_vars"] = setup.ENV_VARS
        self.assertEqual(after, old)
        managed = after["mcp_servers"]["deepseekWorker"]
        self.assertEqual(managed["tool_timeout_sec"], 3600)
        self.assertEqual(managed["env_vars"], setup.ENV_VARS)
        self.assertIn("DEEPSEEK_WORKER_REASONING_EFFORT", managed["env_vars"])
        self.assertEqual(len(list(self.home.glob("*.bak"))), 1)

    def test_custom_timeout_and_env_vars_are_preserved(self):
        custom = self.block(0).replace(
            f"tool_timeout_sec = {setup.TOOL_TIMEOUT_SEC}", "tool_timeout_sec = 60").replace(
            json.dumps(setup.ENV_VARS), json.dumps(["DEEPSEEK_API_KEY", "CUSTOM_SETTING"]))
        self.path.write_text(custom)
        old = tomllib.loads(custom)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        after = tomllib.loads(self.path.read_text())
        worker = old["mcp_servers"]["deepseekWorker"]
        worker["command"] = after["mcp_servers"]["deepseekWorker"]["command"]
        worker["args"] = after["mcp_servers"]["deepseekWorker"]["args"]
        self.assertEqual(after, old)
        managed = after["mcp_servers"]["deepseekWorker"]
        self.assertEqual(managed["tool_timeout_sec"], 60)
        self.assertEqual(managed["env_vars"], ["DEEPSEEK_API_KEY", "CUSTOM_SETTING"])

    def test_managed_env_vars_upgrade_with_custom_timeout(self):
        before = self.block(0).replace(
            f"tool_timeout_sec = {setup.TOOL_TIMEOUT_SEC}", "tool_timeout_sec = 60").replace(
            json.dumps(setup.ENV_VARS), json.dumps(setup.PREVIOUS_ENV_VARS))
        self.path.write_text(before)
        old = tomllib.loads(before)
        setup.write_preserving(self.path, self.block(1), append_server=True, upgrade_runtime=True)
        after = tomllib.loads(self.path.read_text())
        worker = old["mcp_servers"]["deepseekWorker"]
        worker["command"] = after["mcp_servers"]["deepseekWorker"]["command"]
        worker["args"] = after["mcp_servers"]["deepseekWorker"]["args"]
        worker["env_vars"] = setup.ENV_VARS
        self.assertEqual(after, old)
        managed = after["mcp_servers"]["deepseekWorker"]
        self.assertEqual(managed["tool_timeout_sec"], 60)
        self.assertEqual(managed["env_vars"], setup.ENV_VARS)


if __name__ == "__main__":
    unittest.main()

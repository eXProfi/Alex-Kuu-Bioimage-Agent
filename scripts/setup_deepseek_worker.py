"""Inspect or explicitly prepare the optional project-local API worker.

Default invocation verifies the bundle only. Installation, inactive connection
fragment generation and a no-provider protocol probe are separate explicit flags.
This helper never reads or changes user/global host configuration.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:
    tomllib = None  # Core bundle inspection still supports Python 3.10.
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]


TOOLS = [
    "deepseek_workflow_plan", "deepseek_capacity_set", "deepseek_implement", "deepseek_fix", "deepseek_test_failure",
    "deepseek_review", "deepseek_session_get", "deepseek_session_forget", "deepseek", "advise",
]
PREVIOUS_TOOLS = [name for name in TOOLS if name != "deepseek_capacity_set"]
TOOL_TIMEOUT_SEC = 3600
PREVIOUS_TOOL_TIMEOUT_SEC = 180
ENV_VARS = [
    "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL", "DEEPSEEK_ADVISOR_MODEL",
    "DEEPSEEK_MAX_INFLIGHT", "DEEPSEEK_DATA_DIR", "DEEPSEEK_WORKER_REASONING_EFFORT",
]
PREVIOUS_ENV_VARS = [name for name in ENV_VARS if name != "DEEPSEEK_WORKER_REASONING_EFFORT"]


def checked_bundle(root: Path) -> tuple[Path, dict, str]:
    bundle = root / "tools/deepseek-worker"
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    if set(manifest["sha256"]) != {manifest["wheel"], "requirements.lock", "launch.py"}:
        raise ValueError("Bundle must pin the wheel, dependency lock and launcher")
    for name, expected in manifest["sha256"].items():
        if Path(name).name != name or "/" in name or "\\" in name:
            raise ValueError("Bundle entries must be plain filenames")
        if hashlib.sha256((bundle / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Worker bundle integrity mismatch: {name}")
    identity = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()[:16]
    return bundle, manifest, identity


def namespace(root: Path) -> str:
    return "project-" + hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()[:20]


def site_packages(venv: Path) -> Path:
    """Return the candidate venv's import root for the reused interpreter."""
    if os.name == "nt":
        return venv / "Lib" / "site-packages"
    candidates = sorted(str(p) for p in (venv / "lib").glob("python3*/site-packages"))
    if not candidates:
        raise ValueError("Candidate venv has no site-packages")
    return Path(candidates[-1])


def interpreter_root(executable: Path) -> Path | None:
    """Return the managed runtime root a venv interpreter belongs to."""
    if len(executable.parents) < 3:
        return None
    return executable.parents[2]


def candidate_root(argument: str) -> Path | None:
    """Return the managed runtime root a launch.py argument belongs to."""
    launcher = Path(argument)
    if not launcher.is_absolute() or launcher.name != "launch.py" or len(launcher.parents) < 2:
        return None
    return launcher.parent


def verified_root(expected_parent: Path, root: Path | None) -> Path:
    """Confirm a root is a managed versioned runtime with an intact launcher."""
    if root is None or root.parent.resolve() != expected_parent or not re.fullmatch(r"[0-9a-f]{16}", root.name):
        raise ValueError("Only a versioned reviewed worker runtime can be upgraded")
    manifest = json.loads((root / "ready.json").read_text(encoding="utf-8"))
    if hashlib.sha256((root / "launch.py").read_bytes()).hexdigest() != manifest["sha256"]["launch.py"]:
        raise ValueError("Reviewed runtime launcher changed; configuration was preserved")
    return root


def managed_root(path: Path, entry: dict) -> Path:
    """Resolve the candidate root of a managed command/args pair, checking interpreter reuse."""
    expected_parent = (path.parent / "tools/deepseek-worker").resolve()
    executable = entry.get("command", "")
    arguments = entry.get("args", [])
    if not isinstance(executable, str) or not isinstance(arguments, list) or len(arguments) != 1:
        raise ValueError("Only a versioned reviewed worker runtime can be upgraded")
    exe_root = interpreter_root(Path(executable))
    cand_root = candidate_root(arguments[0])
    interp = verified_root(expected_parent, exe_root)
    candidate = verified_root(expected_parent, cand_root)
    if interp == candidate:
        return candidate
    venv = interp / "venv"
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if Path(executable) != python:
        raise ValueError("Reused interpreter is not a managed reviewed worker runtime")
    old_manifest = json.loads((interp / "ready.json").read_text(encoding="utf-8"))
    new_manifest = json.loads((candidate / "ready.json").read_text(encoding="utf-8"))
    if old_manifest["sha256"]["requirements.lock"] != new_manifest["sha256"]["requirements.lock"]:
        raise ValueError("Reused runtime dependencies differ from the candidate")
    new_python = candidate / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
    if (not new_python.is_file() or not python.is_file()
            or hashlib.sha256(python.read_bytes()).digest() != hashlib.sha256(new_python.read_bytes()).digest()):
        raise ValueError("Reused interpreter binary differs from the candidate")
    if (venv / "pyvenv.cfg").read_bytes() != (candidate / "venv/pyvenv.cfg").read_bytes():
        raise ValueError("Reused interpreter base runtime differs from the candidate")
    if entry.get("env", {}).get("PYTHONPATH") != str(site_packages(candidate / "venv")):
        raise ValueError("Reused worker import root must be the candidate site-packages")
    return candidate


def config_block(python: Path, launcher: Path, project: Path | None, import_root: Path | None = None) -> str:
    env = {}
    if project is not None:
        env["DEEPSEEK_SESSION_NAMESPACE"] = namespace(project)
        env["DEEPSEEK_DATA_DIR"] = str(project.resolve() / ".agent/deepseek/data")
    if import_root is not None:
        env["PYTHONPATH"] = str(import_root)
    lines = [
        "# Managed by setup_deepseek_worker.py; no API key is stored here.",
        "[mcp_servers.deepseekWorker]",
        f"command = {json.dumps(str(python))}",
        f"args = {json.dumps([str(launcher)])}",
        f"env_vars = {json.dumps(ENV_VARS)}",
        f"enabled_tools = {json.dumps(TOOLS)}",
        "enabled = false", "startup_timeout_sec = 30", f"tool_timeout_sec = {TOOL_TIMEOUT_SEC}",
        "required = false", 'default_tools_approval_mode = "prompt"',
    ]
    if project is not None:
        lines.append(f"cwd = {json.dumps(str(project))}")
    lines += ["[mcp_servers.deepseekWorker.env]"]
    lines += [f"{key} = {json.dumps(value)}" for key, value in env.items()]
    return "\n".join(lines) + "\n"


def upgraded_worker_runtime(path: Path, existing: str, desired: dict) -> str:
    """Upgrade only a reviewed versioned runtime, preserving every other setting."""
    old = tomllib.loads(existing)
    current = old.get("mcp_servers", {}).get("deepseekWorker")
    target = desired.get("mcp_servers", {}).get("deepseekWorker")
    if not isinstance(current, dict) or not isinstance(target, dict):
        raise ValueError("Runtime upgrade requires an existing worker registration")
    current_root = managed_root(path, current)
    managed_root(path, target)
    target_env = target.get("env", {})
    if "PYTHONPATH" in target_env and current.get("env", {}).get("PYTHONPATH") not in (
        None, str(site_packages(current_root / "venv"))
    ):
        raise ValueError("Custom worker import root was preserved")
    old_tools = current.get("enabled_tools")
    fields = ["command", "args"]
    if isinstance(old_tools, list) and old_tools in (PREVIOUS_TOOLS, target.get("enabled_tools")):
        fields.append("enabled_tools")
    if (current.get("tool_timeout_sec") == PREVIOUS_TOOL_TIMEOUT_SEC
            and target.get("tool_timeout_sec") == TOOL_TIMEOUT_SEC):
        fields.append("tool_timeout_sec")
    if current.get("env_vars") == PREVIOUS_ENV_VARS and target.get("env_vars") == ENV_VARS:
        fields.append("env_vars")
    match = re.search(r"(?ms)^\[mcp_servers\.deepseekWorker\][ \t]*\r?\n(.*?)(?=^\[|\Z)", existing)
    if match is None:
        raise ValueError("Custom worker table formatting was preserved")
    body = match[1]
    for field in fields:
        replacement = field + " = " + json.dumps(target[field])
        body, count = re.subn(r"(?m)^" + field + r"\s*=.*$", lambda _: replacement, body)
        if count != 1:
            raise ValueError("Custom worker command formatting was preserved")
    result = existing[:match.start(1)] + body + existing[match.end(1):]
    if "PYTHONPATH" in target_env:
        want = str(target_env["PYTHONPATH"])
        env_match = re.search(r"(?ms)^\[mcp_servers\.deepseekWorker\.env\][ \t]*\r?\n(.*?)(?=^\[|\Z)", result)
        line = "PYTHONPATH = " + json.dumps(want) + "\n"
        if env_match is not None:
            env_body = env_match.group(1)
            env_body, count = re.subn(r"(?m)^PYTHONPATH\s*=.*$", lambda _: "PYTHONPATH = " + json.dumps(want), env_body)
            if count == 0:
                env_body = env_body.rstrip("\n") + "\n" + line
            elif count != 1:
                raise ValueError("Custom worker env formatting was preserved")
            result = result[:env_match.start(1)] + env_body + result[env_match.end(1):]
        elif target_env == {"PYTHONPATH": want}:
            result = result.rstrip("\n") + "\n\n[mcp_servers.deepseekWorker.env]\n" + line
        else:
            raise ValueError("Custom worker env formatting was preserved")
    expected = copy.deepcopy(old)
    worker = expected["mcp_servers"]["deepseekWorker"]
    for field in fields:
        worker[field] = target[field]
    if "PYTHONPATH" in target_env:
        worker.setdefault("env", {})["PYTHONPATH"] = target_env["PYTHONPATH"]
    if tomllib.loads(result) != expected:
        raise ValueError("Refusing unrelated settings change during worker upgrade")
    return result


def write_preserving(path: Path, content: str, *, append_server: bool = False, upgrade_runtime: bool = False) -> None:
    """Validate before atomic replacement; a changed existing entry stays intact."""
    before = path.read_bytes() if path.exists() else b""
    existing = before.decode("utf-8-sig")
    old = tomllib.loads(existing)
    desired = tomllib.loads(content)
    if upgrade_runtime and before:
        content = upgraded_worker_runtime(path, existing, desired)
        if content == existing:
            return
    elif append_server:
        current = old.get("mcp_servers", {}).get("deepseekWorker")
        if current is not None:
            if current == desired["mcp_servers"]["deepseekWorker"]:
                return
            raise ValueError("Existing deepseekWorker differs; inspect it before replacing its settings")
        content = existing.rstrip() + "\n\n" + content
        combined = tomllib.loads(content)
        combined["mcp_servers"].pop("deepseekWorker")
        if not old.get("mcp_servers") and not combined["mcp_servers"]:
            combined.pop("mcp_servers")
            old.pop("mcp_servers", None)
        if combined != old:
            raise ValueError("Refusing an unrelated Codex configuration change")
    elif before:
        if old == desired:
            return
        raise ValueError("Existing project development profile differs; preserve and review it")
    path.parent.mkdir(parents=True, exist_ok=True)
    if before:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        shutil.copy2(path, path.with_name(path.name + ".deepseek-" + stamp + ".bak"))
    # CRITICAL: do not rewrite unrelated settings or lose concurrent operator edits.
    # Parse the candidate and compare original bytes immediately before replacement.
    tomllib.loads(content)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content.encode("utf-8"))
    try:
        if (path.read_bytes() if path.exists() else b"") != before:
            raise ValueError("Codex config changed during setup; retry after reviewing current state")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


async def probe(config: Path, project: Path) -> dict:
    """Exercise only local protocol/planning with credentials explicitly disabled."""
    bundle, manifest, identity = checked_bundle(ROOT)
    runtime, expected_config = local_paths(project, identity)
    if config.is_symlink() or config.resolve() != expected_config.resolve():
        raise ValueError("Probe only admits the project's local connection fragment")
    python = runtime / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
    launcher = runtime / "launch.py"
    if (not python.is_file() or not (runtime / "ready.json").is_file()
            or launcher.read_bytes() != (bundle / "launch.py").read_bytes()
            or json.loads((runtime / "ready.json").read_text(encoding="utf-8")) != manifest):
        raise ValueError("Probe requires the exact installed reviewed runtime")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    entry = tomllib.loads(config.read_text(encoding="utf-8-sig"))["mcp_servers"]["deepseekWorker"]
    with tempfile.TemporaryDirectory(prefix="deepseek-offline-probe-", dir=config.parent) as directory:
        # CRITICAL: an explicitly empty key disables OS credential fallback too.
        # The probe calls local workflow metadata only, never provider generation.
        # CRITICAL: connection fragments are editable executable configuration.
        # Never execute their command/args/PYTHONPATH during a no-provider probe.
        # Use the reviewed runtime and isolated Python; preserve the file itself.
        allowed = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "TEMP", "TMP",
                   "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA",
                   "LANG", "LC_ALL", "DEEPSEEK_MODEL", "DEEPSEEK_ADVISOR_MODEL",
                   "DEEPSEEK_WORKER_REASONING_EFFORT", "DEEPSEEK_MAX_INFLIGHT"}
        env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
        env.update({"DEEPSEEK_API_KEY": "",
               "DEEPSEEK_DATA_DIR": directory,
               "DEEPSEEK_SESSION_DB": str(Path(directory) / "sessions.sqlite3"),
               "DEEPSEEK_SESSION_NAMESPACE": namespace(project),
               "PYTHONDONTWRITEBYTECODE": "1", "TMP": directory, "TEMP": directory})
        params = StdioServerParameters(command=str(python), args=["-I", "-B", str(launcher)],
                                       cwd=str(project), env=env)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            initialized = await session.initialize()
            listed = await session.list_tools()
            if not set(TOOLS) <= {tool.name for tool in listed.tools}:
                raise ValueError("Installed worker catalog differs from the reviewed bundle")
            reply = await session.call_tool("deepseek_workflow_plan", {})
            if reply.isError or not isinstance(reply.structuredContent, dict):
                raise ValueError("Local workflow metadata call failed")
            state = reply.structuredContent
            return {"version": initialized.serverInfo.version, "tools": len(listed.tools),
                    "model": state.get("worker_model"), "namespace": state.get("namespace"),
                    "provider_calls": 0, "configured_enabled": entry.get("enabled", False)}


def local_paths(project: Path, identity: str) -> tuple[Path, Path]:
    """Resolve the only writable setup area; reject aliases outside the project."""
    root = project.resolve()
    area = root / ".agent" / "deepseek"
    for candidate in (root / ".agent", area, area / "tools", area / "tools/deepseek-worker"):
        is_junction = getattr(candidate, "is_junction", None)
        if candidate.is_symlink() or (is_junction is not None and is_junction()):
            raise ValueError("Optional runtime path must not be a symlink or junction")
        if not candidate.resolve().is_relative_to(root):
            raise ValueError("Optional runtime path escapes project")
    runtime = area / "tools/deepseek-worker" / identity
    if runtime.is_symlink() or not runtime.resolve().is_relative_to(root):
        raise ValueError("Optional runtime path escapes project")
    config = area / "connection.toml"
    if config.is_symlink():
        raise ValueError("Optional connection fragment must not be a symlink")
    return runtime, config


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=ROOT)
    parser.add_argument("--install", action="store_true",
                        help="Explicitly install locked dependencies into .agent/deepseek only")
    parser.add_argument("--offline", action="store_true",
                        help="For --install, use only already cached/local dependency distributions")
    parser.add_argument("--emit-config", action="store_true",
                        help="Write an INACTIVE project-local connection.toml fragment; no host config changes")
    parser.add_argument("--upgrade-worker", action="store_true",
                        help="Update only reviewed paths in an existing local fragment; preserve custom settings")
    parser.add_argument("--check", action="store_true",
                        help="Require an existing exact local runtime; do not install")
    parser.add_argument("--probe", action="store_true",
                        help="Real initialize/list/local-planner call with no provider requests")
    parser.add_argument("--probe-config", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    project = args.project.resolve()
    if not project.is_dir():
        parser.error("--project must be an existing directory")
    if sys.version_info < (3, 12) and any((args.install, args.check, args.emit_config,
                                         args.probe, args.upgrade_worker, args.probe_config)):
        parser.error("The optional bundled worker requires Python 3.12+; core template tooling does not")
    bundle, manifest, identity = checked_bundle(ROOT)
    runtime, config = local_paths(project, identity)
    if args.probe_config:
        if args.probe_config.is_symlink() or args.probe_config.resolve() != config.resolve():
            raise ValueError("Internal probe only admits this project's local fragment")
        print(json.dumps(asyncio.run(probe(config, project))))
        return 0
    python = runtime / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
    launcher = runtime / "launch.py"
    ready = runtime / "ready.json"
    installed = ready.is_file()
    if installed:
        if (not python.is_file() or launcher.read_bytes() != (bundle / "launch.py").read_bytes()
                or json.loads(ready.read_text(encoding="utf-8")) != manifest):
            raise ValueError("Existing optional runtime differs; preserve it and inspect")
    elif args.install:
        uv = shutil.which("uv")
        if not uv:
            raise ValueError("Explicit installation requires an existing uv executable")
        runtime.mkdir(parents=True, exist_ok=True)
        subprocess.run([uv, "venv", "--python", sys.executable, str(runtime / "venv")], check=True)
        sync = [uv, "pip", "sync", "--python", str(python), "--require-hashes"]
        if args.offline:
            sync.append("--offline")
        subprocess.run(sync + [str(bundle / "requirements.lock")], check=True)
        subprocess.run([uv, "pip", "install", "--python", str(python), "--no-deps",
                        str(bundle / manifest["wheel"])], check=True)
        shutil.copy2(bundle / "launch.py", launcher)
        ready.write_text(json.dumps(manifest), encoding="utf-8")
        installed = True
    if (args.check or args.emit_config or args.probe or args.upgrade_worker) and not installed:
        raise ValueError("No local runtime; use an explicitly authorized --install first")
    if args.upgrade_worker and not args.emit_config:
        parser.error("--upgrade-worker requires --emit-config")
    if args.emit_config:
        write_preserving(config, config_block(python, launcher, project),
                         append_server=True, upgrade_runtime=args.upgrade_worker)
    if args.probe:
        if not config.is_file():
            raise ValueError("No local fragment; use --emit-config before --probe")
        # Run with installed dependencies, not the core template interpreter.
        subprocess.run([str(python), str(Path(__file__).resolve()), "--project", str(project),
                        "--probe-config", str(config)], check=True)
    print(json.dumps({"bundle_valid": True, "version": manifest["version"],
                      "runtime_installed": installed, "host_config_modified": False,
                      "connection_fragment": str(config) if config.is_file() else None,
                      "provider_calls": 0}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        # Config/provider inputs can contain secrets; never echo their values.
        print(f"Optional worker setup failed: {type(error).__name__}; existing settings preserved.", file=sys.stderr)
        raise SystemExit(1)

"""Product layer rules of scripts/check_architecture.py and the scripts/build_product.py plan."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import build_product as bp
from scripts import check_architecture as ca

PROJECT = Path(__file__).resolve().parents[1]


def write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ProductLayerTests(unittest.TestCase):
    def violations(self, module, source, display="src/x.py"):
        return ca.check_product_source(source, module, display)

    def test_domain_imports_nothing_from_package(self):
        self.assertEqual(self.violations("bioimage_agent.domain.types", "from .errors import BiaError\nimport numpy\n"), [])
        for src in ("from bioimage_agent import settings", "from .. import __version__", "import bioimage_agent.app"):
            with self.subTest(src=src):
                self.assertTrue(self.violations("bioimage_agent.domain.ports", src))

    def test_leaf_only_domain_settings_and_own_part(self):
        ok = "from ..domain.types import ImageMetadata\nfrom ..settings import Settings\nfrom .zarr_reader import open_group\nfrom bioimage_agent import __version__\n"
        self.assertEqual(self.violations("bioimage_agent.sources.idr", ok), [])
        for src in ("from ..render import TILE_SIZE", "from bioimage_agent.store import RunStore",
                    "from bioimage_agent import app", "import bioimage_agent.logging_setup"):
            with self.subTest(src=src):
                msgs = self.violations("bioimage_agent.sources.idr", src, "src/bioimage_agent/sources/idr.py")
                self.assertEqual(len(msgs), 1, msgs)
                self.assertTrue(msgs[0].startswith("src/bioimage_agent/sources/idr.py:1: leaf module"), msgs)
        self.assertTrue(self.violations("bioimage_agent.fixtures", "from .labels_io import write_labels"))

    def test_service_and_app_compose_inward_only(self):
        self.assertEqual(self.violations("bioimage_agent.pipeline", "from .store import RunStore\nfrom .engines import create_engines\nfrom .measure import measure\n"), [])
        self.assertTrue(self.violations("bioimage_agent.jobs", "from .app import App"))
        self.assertTrue(self.violations("bioimage_agent.store", "from .api import routes"))
        self.assertEqual(self.violations("bioimage_agent.app", "from .jobs import JobManager\nfrom .sources import resolve_source\n"), [])
        self.assertTrue(self.violations("bioimage_agent.app", "from .cli import main"))
        self.assertTrue(self.violations("bioimage_agent.app", "from .logging_setup import configure"))

    def test_interfaces_never_reach_implementations(self):
        ok = "from ..app import App\nfrom ..domain.errors import BiaError\nfrom ..mcp_server import build_server\nfrom ..logging_setup import setup\n"
        self.assertEqual(self.violations("bioimage_agent.api.routes", ok), [])
        self.assertEqual(self.violations("bioimage_agent.__main__", "from .cli import main"), [])
        for target in ("sources", "engines", "store", "pipeline", "jobs", "render", "events", "measure"):
            with self.subTest(target=target):
                msgs = self.violations("bioimage_agent.cli", f"from .{target} import x")
                self.assertEqual(len(msgs), 1, msgs)
                self.assertIn(f"imports bioimage_agent.{target}", msgs[0])

    def test_type_checking_and_literal_dynamic_imports_are_checked(self):
        src = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from ..store import RunStore\n"
        self.assertTrue(self.violations("bioimage_agent.api.routes", src))
        self.assertTrue(self.violations("bioimage_agent.cli", "import importlib\nimportlib.import_module('bioimage_agent.engines')\n"))
        self.assertTrue(self.violations("bioimage_agent.cli", "from importlib import import_module\nimport_module('.store', 'bioimage_agent')\n"))
        self.assertTrue(self.violations("bioimage_agent.cli", "__import__('bioimage_agent.sources')"))
        self.assertEqual(self.violations("bioimage_agent.environment", "import importlib.metadata\nimportlib.metadata.version('cellpose')\n"), [])

    def test_unclassified_unparsable_and_unresolvable(self):
        self.assertIn("has no layer", self.violations("bioimage_agent.utils", "")[0])
        self.assertIn("cannot parse", self.violations("bioimage_agent.cli", "def broken(:\n")[0])
        self.assertIn("unresolvable", self.violations("bioimage_agent.cli", "from .... import x")[0])

    def test_check_scans_tree_reports_file_line_and_skips_missing_package(self):
        with tempfile.TemporaryDirectory(prefix="arch check \u03bb ") as tmp:
            root = Path(tmp)
            self.assertEqual(ca.check_product(root), [])
            write(root, "src/bioimage_agent/__init__.py", '__version__ = "0"\n')
            write(root, "src/bioimage_agent/domain/__init__.py", "")
            write(root, "src/bioimage_agent/cli.py", "import os\n\nfrom .engines import create_engines\n")
            self.assertEqual(ca.check_product(root),
                             ["src/bioimage_agent/cli.py:3: interface module bioimage_agent.cli imports "
                              "bioimage_agent.engines (leaf layer); interface may import: app, domain, interface, root, settings"])
            write(root, "src/bioimage_agent/__init__.py", "from .app import App\n")
            self.assertEqual(len(ca.check_product(root)), 2)

    def test_reference_rules_still_hold_and_cli_exit_code(self):
        self.assertEqual(ca.check(), [])
        self.assertTrue(ca.check_source("import examples.text_app.host", "examples.text_app.modules.statistics"))
        result = subprocess.run([sys.executable, "-B", str(PROJECT / "scripts/check_architecture.py")],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class BuildProductTests(unittest.TestCase):
    def test_missing_files_exit_2_before_any_tool(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bp, "ROOT", Path(tmp)), \
                mock.patch.object(bp, "find_tool", side_effect=AssertionError("tool lookup must not run")):
            self.assertEqual(bp.main([]), bp.EXIT_PRECONDITION)

    def test_missing_tool_exit_code_and_install_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in bp.REQUIRED_FILES:
                write(root, name, "{}")
            with mock.patch.object(bp, "ROOT", root), mock.patch.dict(os.environ, {"PATH": ""}), \
                    mock.patch("sys.stderr", new_callable=lambda: __import__("io").StringIO()) as err:
                self.assertEqual(bp.main([]), bp.EXIT_TOOL_MISSING)
            self.assertIn("Required tool 'uv'", err.getvalue())
            self.assertIn("astral.sh/uv/install", err.getvalue())

    def test_node_version_parsing_and_minimum(self):
        self.assertEqual(bp.parse_node_version("v24.22.1\n"), (24, 22))
        self.assertIsNone(bp.parse_node_version("garbage"))
        fake = mock.Mock(returncode=0, stdout="v20.11.0\n")
        with mock.patch.object(bp.subprocess, "run", return_value=fake), self.assertRaises(bp.BuildError) as ctx:
            bp.check_node_version("node")
        self.assertEqual(ctx.exception.code, bp.EXIT_TOOL_MISSING)

    def test_steps_stop_at_first_failure_and_propagate_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "third"
            py = sys.executable
            steps = [bp.Step("ok", (py, "-c", "pass"), Path(tmp)),
                     bp.Step("fails", (py, "-c", "raise SystemExit(7)"), Path(tmp)),
                     bp.Step("never", (py, "-c", f"open({str(marker)!r}, 'w')"), Path(tmp))]
            self.assertEqual(bp.run_steps(steps, dict(os.environ)), 7)
            self.assertFalse(marker.exists())
            self.assertEqual(bp.run_steps(steps[:1], dict(os.environ)), 0)
        self.assertEqual(bp.exit_status(-9), 137)

    def test_plan_matches_contract(self):
        steps = bp.plan(PROJECT, "uv", "pnpm", "node")
        rendered = [" ".join(s.argv) for s in steps]
        self.assertEqual(rendered[0], "uv sync --frozen --extra tracking --extra napari --extra microscope")
        self.assertEqual(rendered[1], "pnpm install --frozen-lockfile")
        self.assertEqual(steps[1].cwd, PROJECT / "web")
        self.assertTrue(rendered[2].endswith("check-catalogs.mjs"))
        lint_paths = "src tests/product scripts/build_product.py scripts/export_schemas.py scripts/mcp_smoke.py"
        self.assertIn(f"ruff check {lint_paths}", rendered[3])
        self.assertIn(f"ruff format --check {lint_paths}", rendered[4])
        self.assertEqual(rendered[5], "pnpm --dir web lint")
        self.assertTrue(rendered[6].endswith("pytest tests/product"))
        self.assertEqual(rendered[7:], ["pnpm --dir web test", "pnpm --dir web build"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

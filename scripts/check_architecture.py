"""Enforce static import boundaries: the native reference and the product package.

Reference rule (``examples/text_app/modules``): a feature imports the standard
library, its own feature and the public contracts, never the host or a sibling.

Product rule (``src/bioimage_agent``, connection packet section 2, "Inward
dependency rule"): dependencies point inward.

=====================  ==================================================  ===========================
Layer                  Modules                                              May import (package parts)
=====================  ==================================================  ===========================
root                   ``bioimage_agent/__init__.py``                       nothing
domain                 ``domain``                                           nothing
settings               ``settings``                                         domain
leaf                   ``sources``, ``engines``, ``measure``, ``qc``,       domain, settings, root
                       ``labels_io``, ``render``, ``fixtures``,
                       ``evaluation``, ``groundtruth``, ``tracking``,
                       ``telemetry``, ``deploy``, ``github_ci``, ``stats``, ``active``,
                      ``classifier``, ``training_worker``
service                ``store``, ``jobs``, ``batches``, ``events``,        leaf, service, domain,
                       ``pipeline``, ``paging``, ``filters``,               settings, root
                       ``environment``, ``edits``, ``launcher``,
                       ``agent``, ``projects``, ``experiments``, ``report``,
                      ``registry``, ``training``, ``folder_watch``,
                      ``examples``
app                    ``app``                                              service, leaf, domain,
                                                                            settings, root
interface              ``api``, ``mcp_server``, ``cli``, ``__main__``,      app, interface, domain,
                       ``logging_setup``, ``napari_viewer``                 settings, root
=====================  ==================================================  ===========================

Every module may import its own part (for example ``sources.idr`` imports
``sources.zarr_reader``). Leaf modules never import each other; interfaces
therefore never reach ``sources``, ``engines``, ``store``, ``pipeline`` or
``jobs`` except through the ``App``. Interfaces may compose each other because
``cli serve`` mounts the API and the API mounts the MCP endpoint. A module that
is not in the table is reported, so a new top-level module needs an explicit
layer here. ``import``, ``from ... import`` (also under ``TYPE_CHECKING``) and
``importlib.import_module``/``__import__`` calls with a literal package name
are checked. Missing modules are skipped, so the check runs on partial trees.

This is a source convention for trusted code, not a sandbox.
"""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PRODUCT_PACKAGE = "bioimage_agent"
PRODUCT_SOURCE = Path("src") / PRODUCT_PACKAGE

LAYER_PARTS: dict[str, frozenset[str]] = {
    "root": frozenset({"__init__"}),
    "domain": frozenset({"domain"}),
    "settings": frozenset({"settings"}),
    "leaf": frozenset(
        {
            "sources",
            "engines",
            "measure",
            "qc",
            "labels_io",
            "render",
            "fixtures",
            "evaluation",
            "groundtruth",
            "tracking",
            "telemetry",
            "deploy",
            "github_ci",
            "stats",
            "active",
            "classifier",
            "training_worker",
            "quick_presets",
        }
    ),
    "service": frozenset(
        {
            "store",
            "jobs",
            "batches",
            "events",
            "pipeline",
            "paging",
            "filters",
            "environment",
            "edits",
            "launcher",
            "agent",
            "projects",
            "experiments",
            "report",
            "registry",
            "training",
            "folder_watch",
            "examples",
        }
    ),
    "app": frozenset({"app"}),
    "interface": frozenset({"api", "mcp_server", "cli", "__main__", "logging_setup", "napari_viewer"}),
}
PART_LAYER: dict[str, str] = {part: layer for layer, parts in LAYER_PARTS.items() for part in parts}

# Layers a module may import besides its own part. Leaf modules do not list
# "leaf": sibling leaves are independent of each other.
ALLOWED_LAYERS: dict[str, frozenset[str]] = {
    "root": frozenset(),
    "domain": frozenset(),
    "settings": frozenset({"domain"}),
    "leaf": frozenset({"domain", "settings", "root"}),
    "service": frozenset({"domain", "settings", "root", "leaf", "service"}),
    "app": frozenset({"domain", "settings", "root", "leaf", "service"}),
    "interface": frozenset({"domain", "settings", "root", "app", "interface"}),
}


def import_targets(node, package):
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    module = node.module or ""
    if node.level:
        module = importlib.util.resolve_name("." * node.level + module, package)
    return [module, *(f"{module}.{alias.name}" for alias in node.names)]


def check_source(source: str, name: str):
    """Feature may import stdlib/own feature/public contracts, never host/sibling.

    No dynamic import/exec/eval escape in features. This is a source convention
    for trusted code, not a sandbox. Native package visibility is preferred in
    languages where it can express the same rule.
    """
    package = name if name.endswith(".__init__") else name.rsplit(".", 1)[0]
    if package.endswith(".__init__"):
        package = package.removesuffix(".__init__")
    errors = []
    for node in ast.walk(ast.parse(source)):
        for target in import_targets(node, package):
            if target == "examples.text_app.contracts" or target.startswith("examples.text_app.contracts."):
                continue
            if target == name or target.startswith(name + "."):
                continue
            if target in ("examples", "examples.text_app", "examples.text_app.modules") or target.startswith(
                "examples.text_app."
            ):
                errors.append(f"{name}:{node.lineno}: forbidden feature import {target}")
            if target in ("importlib", "runpy") or target.startswith(("importlib.", "runpy.")):
                errors.append(f"{name}:{node.lineno}: dynamic import bypass")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("__import__", "exec", "eval")
        ):
            errors.append(f"{name}:{node.lineno}: dynamic code bypass")
    return errors


def check_reference(root: Path = ROOT):
    errors = []
    for path in sorted((root / "examples/text_app/modules").rglob("*.py")):
        name = ".".join(path.relative_to(root).with_suffix("").parts)
        errors.extend(check_source(path.read_text(encoding="utf-8"), name))
    return errors


def product_module_name(relative: Path) -> str:
    """Dotted module name of a file below ``src``: ``bioimage_agent/x/__init__.py`` -> ``bioimage_agent.x``."""
    parts = list(relative.with_suffix("").parts)
    if parts[-1] == "__init__" and len(parts) > 1:
        parts.pop()
    return ".".join(parts)


def product_part(module: str) -> str | None:
    """Top-level part of a product module (``__init__`` for the package root), or None outside it."""
    if module == PRODUCT_PACKAGE:
        return "__init__"
    if module.startswith(PRODUCT_PACKAGE + "."):
        return module.split(".", 2)[1]
    return None


def _literal_dynamic_import(node: ast.AST) -> tuple[str, str | None] | None:
    """``importlib.import_module("x", package)`` or ``__import__("x")`` with a literal name."""
    if not isinstance(node, ast.Call) or not node.args:
        return None
    func = node.func
    is_import_module = (isinstance(func, ast.Attribute) and func.attr == "import_module") or (
        isinstance(func, ast.Name) and func.id == "import_module"
    )
    is_dunder = isinstance(func, ast.Name) and func.id == "__import__"
    first = node.args[0]
    if not (is_import_module or is_dunder) or not isinstance(first, ast.Constant) or not isinstance(first.value, str):
        return None
    anchor = None
    if is_import_module and len(node.args) > 1:
        second = node.args[1]
        if isinstance(second, ast.Constant) and isinstance(second.value, str):
            anchor = second.value
    return first.value, anchor


def product_targets(node: ast.AST, package: str) -> list[str]:
    """Absolute module names one AST node imports (static imports and literal dynamic imports)."""
    if isinstance(node, ast.Import | ast.ImportFrom):
        try:
            return import_targets(node, package)
        except (ImportError, ValueError):
            return [f"<unresolvable relative import level {getattr(node, 'level', 0)}>"]
    dynamic = _literal_dynamic_import(node)
    if dynamic is None:
        return []
    name, anchor = dynamic
    if name.startswith("."):
        try:
            return [importlib.util.resolve_name(name, anchor or package)]
        except (ImportError, ValueError):
            return [f"<unresolvable dynamic import {name}>"]
    return [name]


def check_product_source(source: str, module: str, display: str) -> list[str]:
    """Layer violations of one product module; ``display`` prefixes each message (file path)."""
    part = product_part(module)
    layer = PART_LAYER.get(part or "")
    if layer is None:
        return [f"{display}:1: module {module} has no layer; classify '{part}' in scripts/check_architecture.py"]
    try:
        tree = ast.parse(source, filename=display)
    except SyntaxError as exc:
        return [f"{display}:{exc.lineno or 1}: cannot parse: {exc.msg}"]
    is_package = display.endswith("__init__.py")
    package = module if is_package else module.rpartition(".")[0]
    allowed = ALLOWED_LAYERS[layer]
    errors: list[str] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        for target in product_targets(node, package):
            if target.startswith("<"):
                errors.append(f"{display}:{node.lineno}: {target}")
                continue
            target_part = product_part(target)
            if target_part is None or target_part == part:
                continue
            # ``from bioimage_agent import __version__`` yields the candidate
            # ``bioimage_agent.__version__``: a name that is not a classified part is
            # an attribute of the package root. An unclassified module file is
            # reported where it is defined ("has no layer").
            target_layer = PART_LAYER.get(target_part, "root")
            key = (node.lineno, target_layer if target_layer == "root" else target_part)
            if key in seen:
                continue
            seen.add(key)
            if target_layer not in allowed:
                permitted = ", ".join(sorted(allowed)) or "nothing from the package"
                errors.append(
                    f"{display}:{node.lineno}: {layer} module {module} imports {target} "
                    f"({target_layer} layer); {layer} may import: {permitted}"
                )
    return errors


def check_product(root: Path = ROOT) -> list[str]:
    """Layer violations in ``src/bioimage_agent``; an absent package yields no findings."""
    base = root / PRODUCT_SOURCE
    if not base.is_dir():
        return []
    errors: list[str] = []
    for path in sorted(base.rglob("*.py")):
        relative = path.relative_to(root)
        module = product_module_name(path.relative_to(root / "src"))
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{relative.as_posix()}:1: cannot read: {exc}")
            continue
        errors.extend(check_product_source(source, module, relative.as_posix()))
    return errors


def check(root: Path = ROOT):
    """All boundary violations: the native reference and the product package."""
    return check_reference(root) + check_product(root)


if __name__ == "__main__":
    failures = check()
    print("\n".join(failures) if failures else "reference and product import boundaries: passed")
    raise SystemExit(bool(failures))

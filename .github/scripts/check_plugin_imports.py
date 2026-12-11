"""Undeclared-import guard: a plugin may only import the standard library, its own
package, or a module listed in .github/plugin-import-allowlist.txt.

Why this exists: two eval runs added `import regex` to plugins/nebula/_credentials.py
without declaring it anywhere. The module is not installed, so the whole nebula test
suite died at import time (16 modules, 0 tests collected) and the failure looked like
"tests are broken" instead of "an undeclared dependency was added". This guard names
the file, the module and the fix.

Runs as a test in both plugin suites (plugins/aero/tests/test_plugin_imports.py and
plugins/nebula/tests/test_repo_import_guard.py): CI picks plugin suites by changed
paths, so the copy in aero's suite only protects changes that touch aero, and the copy
in nebula's suite only protects changes that touch nebula. Also a CLI:
python .github/scripts/check_plugin_imports.py
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # repo root: <root>/.github/scripts/this.py
PLUGINS = ROOT / "plugins"
ALLOWLIST = ROOT / ".github" / "plugin-import-allowlist.txt"
# Directories that are dev/test harnesses, not shipped plugin code.
SKIP_DIRS = {"tests", "e2e", "__pycache__", "validation"}
# Calls that import a module by name at runtime: importlib.import_module("x"), __import__("x")
DYNAMIC_IMPORTERS = {"import_module", "__import__"}
# Modules whose importer names are re-exported, so `from importlib import import_module
# as load` still counts as a dynamic import when `load("x")` is called.
IMPORTER_SOURCES = {"importlib", "builtins"}
# Keyword names both callables accept for the module to import.
IMPORT_NAME_KEYWORDS = {"name", "module"}

REMEDY = (
    "Use the standard library, import from the plugin's own package, or declare the "
    "module in {allowlist} with a one-line reason. Do not add a dependency the repo "
    "does not install: the plugin would fail at import time for every user."
)


def allowed_modules(allowlist: Path = ALLOWLIST) -> dict[str, tuple[str, ...] | None]:
    """Parse the allowlist: module -> None (allowed anywhere) or its path prefixes.

    One module per line, `MODULE [PATH-PREFIX...] [# reason]`. A prefix limits the
    module to that directory and its descendants, so a dev-only harness dependency
    cannot be imported by shipped plugin code.
    """
    allowed: dict[str, tuple[str, ...] | None] = {}
    if not allowlist.exists():
        return allowed
    for raw in allowlist.read_text(encoding="utf-8").splitlines():
        fields = raw.split("#", 1)[0].split()
        if fields:
            allowed[fields[0]] = tuple(fields[1:]) or None
    return allowed


def local_module_names(plugin_dir: Path) -> set[str]:
    """Modules this plugin may import without declaring a dependency.

    Includes the plugin's own package name: the host loads a plugin as a package, so
    `import aero` inside aero is the plugin importing itself, not a dependency.
    """
    names = {plugin_dir.name}
    names |= {p.stem for p in plugin_dir.glob("*.py")}
    names |= {p.name for p in plugin_dir.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    return names


def _is_type_checking(test: ast.expr) -> bool:
    return (isinstance(test, ast.Name) and test.id == "TYPE_CHECKING") or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _nodes(tree: ast.AST):
    """Walk the tree, skipping `if TYPE_CHECKING:` bodies: those imports never run."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.If) and _is_type_checking(node.test):
            stack.extend(node.orelse)
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _importer_aliases(nodes) -> dict[str, str]:
    """Local names that stand in for a dynamic importer, e.g. `load` for import_module."""
    aliases: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.ImportFrom) and node.module in IMPORTER_SOURCES:
            for alias in node.names:
                if alias.name in DYNAMIC_IMPORTERS and alias.asname:
                    aliases[alias.asname] = alias.name
    return aliases


def _requested_module(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return call.args[0].value
    for keyword in call.keywords:
        if (
            keyword.arg in IMPORT_NAME_KEYWORDS
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, str)
        ):
            return keyword.value.value
    return None


def imported_modules(path: Path) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    nodes = list(_nodes(tree))
    aliases = _importer_aliases(nodes)
    found: list[tuple[str, int]] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            found.extend((alias.name.split(".")[0], node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            # Relative imports cannot cross a plugin boundary: plugins/ is not a package,
            # so `from ..nebula import x` raises ImportError instead of loading code.
            if node.level == 0 and node.module:
                found.append((node.module.split(".")[0], node.lineno))
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name in aliases:
                name = aliases[name]
            if name not in DYNAMIC_IMPORTERS:
                continue
            requested = _requested_module(node)
            # A relative name such as ".helpers" stays inside the plugin's own package.
            if requested and not requested.startswith("."):
                found.append((requested.split(".")[0], node.lineno))
    # Report in source order: the walk above is depth-first from a stack.
    found.sort(key=lambda item: item[1])
    return found


def _declared(module: str, rel_posix: str, allow: dict[str, tuple[str, ...] | None]) -> bool:
    if module not in allow:
        return False
    scopes = allow[module]
    if scopes is None:
        return True
    for scope in scopes:
        # Match on directory boundaries: `plugins/aero/live` covers that directory and
        # its descendants, not a sibling such as `plugins/aero/live-extra`.
        directory = scope if scope.endswith("/") else scope + "/"
        if rel_posix == directory.rstrip("/") or rel_posix.startswith(directory):
            return True
    return False


def violations(root: Path | None = None) -> list[str]:
    root = ROOT if root is None else root
    plugins = root / "plugins"
    allowlist = root / ".github" / "plugin-import-allowlist.txt"
    allow = allowed_modules(allowlist)
    stdlib = set(sys.stdlib_module_names)
    out: list[str] = []
    for path in sorted(plugins.rglob("*.py")):
        rel = path.relative_to(root)
        inside = path.relative_to(plugins)
        # Judge the path inside the repo, not the absolute checkout path: a checkout
        # that happens to sit under a directory named `tests` must still be scanned.
        if any(part in SKIP_DIRS for part in inside.parts):
            continue
        plugin_dir = plugins / inside.parts[0]
        local = local_module_names(plugin_dir)
        siblings = local - {plugin_dir.name}
        for module, line in imported_modules(path):
            if module in siblings:
                # The plugin is loaded as a package, so a bare sibling import only works
                # if the loader happens to put the plugin directory on sys.path. The
                # relative form always resolves.
                out.append(
                    f"{rel}:{line}: imports sibling module '{module}' by bare name. "
                    f"Write `from . import {module}` or `from .{module} import ...` so it "
                    f"resolves inside the {plugin_dir.name} package."
                )
                continue
            if module in stdlib or module in local or _declared(module, rel.as_posix(), allow):
                continue
            out.append(
                f"{rel}:{line}: imports '{module}', which is neither stdlib, nor part of "
                f"the {plugin_dir.name} package, nor in the import allowlist. "
                + REMEDY.format(allowlist=allowlist.relative_to(root))
            )
    return out


def test_no_undeclared_imports():
    found = violations()
    assert not found, "Undeclared plugin imports:\n" + "\n".join(found)


def main() -> int:
    found = violations()
    if not found:
        print("plugin imports: ok")
        return 0
    print("Undeclared plugin imports:")
    for line in found:
        print("  " + line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

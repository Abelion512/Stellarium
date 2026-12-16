"""Undeclared-import guard: a plugin may only import the standard library, its own
package, or a module listed in .github/plugin-import-allowlist.txt.

Why this exists: two eval runs added `import regex` to plugins/nebula/_credentials.py
without declaring it anywhere. The module is not installed, so the whole nebula test
suite died at import time (16 modules, 0 tests collected) and the failure looked like
"tests are broken" instead of "an undeclared dependency was added". This guard names
the file, the module and the fix.

Runs as a test in every plugin suite (plugins/aero/tests/test_plugin_imports.py and
plugins/nebula/tests/test_repo_import_guard.py, with a self-test that keeps that true):
CI picks plugin suites by changed paths, so a copy in one suite only protects changes
to that plugin. Also a CLI: python .github/scripts/check_plugin_imports.py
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
# Callables that import a module by name at runtime.
DYNAMIC_IMPORTERS = {"import_module", "__import__"}
# Modules that publish those callables.
IMPORTER_MODULES = {"importlib", "builtins"}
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
    cannot be imported by shipped plugin code. A duplicate module line is an error:
    a second, unscoped line would otherwise widen a scoped one.
    """
    allowed: dict[str, tuple[str, ...] | None] = {}
    if not allowlist.exists():
        return allowed
    for number, raw in enumerate(allowlist.read_text(encoding="utf-8").splitlines(), 1):
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        module = fields[0]
        if module in allowed:
            raise ValueError(
                f"{allowlist.name}:{number}: duplicate entry for '{module}'; "
                "keep one line per module so a scope cannot be widened by accident"
            )
        allowed[module] = tuple(fields[1:]) or None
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


def _constant_string(node: ast.expr) -> str | None:
    """Resolve a string that is already fixed at parse time, or None if it is dynamic."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _constant_string(node.left)
        right = _constant_string(node.right)
        if left is not None and right is not None:
            return left + right
    if isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.FormattedValue):
                resolved = _constant_string(value.value)
            else:
                resolved = _constant_string(value)
            if resolved is None:
                return None
            parts.append(resolved)
        return "".join(parts)
    return None


def _aliases(nodes) -> tuple[dict[str, str], dict[str, str], set[str]]:
    """Local names for dynamic importers, for importer modules, and for TYPE_CHECKING."""
    importers: dict[str, str] = {}
    modules: dict[str, str] = {}
    type_checking = {"TYPE_CHECKING"}
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in IMPORTER_MODULES:
                    modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom):
            if node.module in IMPORTER_MODULES:
                for alias in node.names:
                    if alias.name in DYNAMIC_IMPORTERS:
                        importers[alias.asname or alias.name] = alias.name
            elif node.module == "typing":
                for alias in node.names:
                    if alias.name == "TYPE_CHECKING":
                        type_checking.add(alias.asname or alias.name)
    # Second pass: `load = importlib.import_module` style aliases need the maps above.
    for node in nodes:
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        source = node.value
        if isinstance(source, ast.Name):
            canonical = importers.get(source.id)
        elif isinstance(source, ast.Attribute) and source.attr in DYNAMIC_IMPORTERS:
            owner = source.value
            canonical = (
                source.attr
                if isinstance(owner, ast.Name)
                and (modules.get(owner.id) or owner.id) in IMPORTER_MODULES
                else None
            )
        else:
            canonical = None
        if canonical:
            importers[target.id] = canonical
    return importers, modules, type_checking


def _is_type_checking(test: ast.expr, type_checking: set[str]) -> bool:
    return (isinstance(test, ast.Name) and test.id in type_checking) or (
        isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING"
    )


def _nodes(tree: ast.AST, type_checking: set[str]):
    """Walk the tree, skipping `if TYPE_CHECKING:` bodies: those imports never run."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.If) and _is_type_checking(node.test, type_checking):
            stack.extend(node.orelse)
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def _importer_for(func: ast.expr, importers: dict[str, str], modules: dict[str, str]) -> str | None:
    """The dynamic importer a call is bound to, if any.

    A bare `import_module(...)` only counts when it was imported from importlib, and an
    attribute call only when the receiver is importlib or builtins, so an unrelated
    helper with the same name is not mistaken for one.
    """
    if isinstance(func, ast.Name):
        if func.id == "__import__":
            return "__import__"
        return importers.get(func.id)
    if isinstance(func, ast.Attribute) and func.attr in DYNAMIC_IMPORTERS:
        owner = func.value
        if isinstance(owner, ast.Name) and (modules.get(owner.id) or owner.id) in IMPORTER_MODULES:
            return func.attr
    return None


def _requested_module(call: ast.Call) -> str | None:
    candidates = list(call.args)
    candidates += [keyword.value for keyword in call.keywords if keyword.arg in IMPORT_NAME_KEYWORDS]
    for candidate in candidates:
        resolved = _constant_string(candidate)
        if resolved is not None:
            return resolved
    return None


def _package_of(path: Path) -> tuple[str, ...]:
    """The dotted package the file sits in, e.g. ('plugins', 'aero', 'sub').

    `plugins/` is a PEP 420 namespace package, so a relative import can walk out of a
    plugin into a sibling one; knowing the package is what lets the guard see that.
    """
    parts = path.resolve().parts
    if "plugins" not in parts:
        return ()
    start = len(parts) - 1 - parts[::-1].index("plugins")
    return parts[start:-1]


def _relative_target(package: tuple[str, ...], level: int, module: str | None) -> tuple[str, ...] | None:
    """The dotted module a relative import resolves to, or None above the top package."""
    if level < 1 or level - 1 > len(package):
        return None
    base = package[: len(package) - (level - 1)]
    return base + tuple(module.split(".")) if module else base


def imported_modules(path: Path) -> list[tuple[str | None, int, str | None]]:
    """Imports of one file, as (module, line, relative_target).

    module is None for a dynamic import whose name is not fixed at parse time.
    relative_target is set when a relative import leaves the plugin's own package.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = _package_of(path)
    every_node = list(ast.walk(tree))
    importers, modules, type_checking = _aliases(every_node)
    found: list[tuple[str | None, int, str | None]] = []
    for node in _nodes(tree, type_checking):
        if isinstance(node, ast.Import):
            found.extend((alias.name.split(".")[0], node.lineno, None) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                if node.module:
                    found.append((node.module.split(".")[0], node.lineno, None))
                continue
            target = _relative_target(package, node.level, node.module)
            if len(package) < 2 or (target and target[:2] == package[:2]):
                # A relative name inside the plugin's own package needs no declaration.
                continue
            form = ".".join(target) if target else "." * node.level + (node.module or "")
            found.append((None, node.lineno, form))
        elif isinstance(node, ast.Call):
            if _importer_for(node.func, importers, modules) is None:
                continue
            requested = _requested_module(node)
            if requested is None:
                found.append((None, node.lineno, None))
            elif not requested.startswith("."):
                # A relative name such as ".helpers" stays inside the plugin's package.
                found.append((requested.split(".")[0], node.lineno, None))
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
        # Match on directory boundaries: `plugins/aero/desktop` covers that directory and
        # its descendants, not a sibling such as `plugins/aero/desktop-extra`.
        directory = scope if scope.endswith("/") else scope + "/"
        if rel_posix == directory.rstrip("/") or rel_posix.startswith(directory):
            return True
    return False


def violations(root: Path | None = None) -> list[str]:
    root = ROOT if root is None else root
    plugins = root / "plugins"
    allowlist = root / ".github" / "plugin-import-allowlist.txt"
    try:
        allow = allowed_modules(allowlist)
    except ValueError as exc:
        return [str(exc)]
    stdlib = set(sys.stdlib_module_names)
    out: list[str] = []
    for path in sorted(plugins.rglob("*.py")):
        rel = path.relative_to(root)
        inside = path.relative_to(plugins)
        # Judge the path inside the repo, not the absolute checkout path: a checkout
        # that happens to sit under a directory named `tests` must still be scanned.
        if any(part in SKIP_DIRS for part in inside.parts):
            continue
        if len(inside.parts) < 2:
            # A loose .py directly under plugins/ belongs to no plugin package.
            continue
        plugin_dir = plugins / inside.parts[0]
        local = local_module_names(plugin_dir)
        siblings = local - {plugin_dir.name}
        try:
            imports = imported_modules(path)
        except SyntaxError as exc:
            out.append(f"{rel}:{exc.lineno}: cannot parse this file ({exc.msg}); the import guard cannot check it.")
            continue
        for module, line, escaped in imports:
            if escaped is not None:
                out.append(
                    f"{rel}:{line}: relative import '{escaped}' resolves outside the "
                    f"{plugin_dir.name} package. plugins/ is one shared namespace, so this "
                    f"reaches another plugin; import from the {plugin_dir.name} package "
                    "itself or the standard library."
                )
                continue
            if module is None:
                out.append(
                    f"{rel}:{line}: dynamic import whose module name is not fixed at parse "
                    "time; the guard cannot verify it. Import the module directly or pass a "
                    "literal name."
                )
                continue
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

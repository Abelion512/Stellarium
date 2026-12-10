"""Undeclared-import guard: a plugin may only import the standard library, its own
package, or a module listed in .github/plugin-import-allowlist.txt.

Why this exists: two eval runs added `import regex` to plugins/nebula/_credentials.py
without declaring it anywhere. The module is not installed, so the whole nebula test
suite died at import time (16 modules, 0 tests collected) and the failure looked like
"tests are broken" instead of "an undeclared dependency was added". This guard names
the file, the module and the fix.

Runs as a test in plugins/aero/tests/test_plugin_imports.py (aero's job stays green
even when nebula's own suite cannot import, which is exactly the case this guard
diagnoses) and as a CLI: python .github/scripts/check_plugin_imports.py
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

REMEDY = (
    "Use the standard library, import from the plugin's own package, or declare the "
    "module in {allowlist} with a one-line reason. Do not add a dependency the repo "
    "does not install: the plugin would fail at import time for every user."
)


def allowed_modules(allowlist: Path = ALLOWLIST) -> set[str]:
    allowed: set[str] = set()
    if not allowlist.exists():
        return allowed
    for raw in allowlist.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if line:
            allowed.add(line)
    return allowed


def local_module_names(plugin_dir: Path) -> set[str]:
    names = {p.stem for p in plugin_dir.glob("*.py")}
    names |= {p.name for p in plugin_dir.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    return names


def imported_modules(path: Path) -> list[tuple[str, int]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name.split(".")[0], node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.append((node.module.split(".")[0], node.lineno))
    return found


def violations(root: Path | None = None) -> list[str]:
    root = ROOT if root is None else root
    plugins = root / "plugins"
    allowlist = root / ".github" / "plugin-import-allowlist.txt"
    allow = allowed_modules(allowlist)
    stdlib = set(sys.stdlib_module_names)
    out: list[str] = []
    for path in sorted(plugins.rglob("*.py")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        plugin_dir = plugins / path.relative_to(plugins).parts[0]
        local = local_module_names(plugin_dir)
        for module, line in imported_modules(path):
            if module in stdlib or module in local or module in allow:
                continue
            rel = path.relative_to(root)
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

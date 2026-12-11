#!/usr/bin/env python3
"""Unit tests for the data-driven plugin contract validator."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from plugin_contract import validate


def write_plugin(root: Path, pid: str = "alpha", *, tests: bool = True, e2e: bool = False,
                 skill_description: str = "Do alpha work.", manifest_name: str | None = None) -> Path:
    plugin = root / "plugins" / pid
    (plugin / "docs").mkdir(parents=True)
    (plugin / "skills" / f"{pid}-skill").mkdir(parents=True)
    (plugin / "tests").mkdir()
    (plugin / "plugin.yaml").write_text(
        f'name: {manifest_name or pid}\ndescription: "Synthetic plugin."\nversion: 0.1.0\n',
        encoding="utf-8",
    )
    (plugin / "README.md").write_text("# Synthetic\n", encoding="utf-8")
    (plugin / "AGENTS.md").write_text("# Synthetic plugin guide\n", encoding="utf-8")
    (plugin / "docs" / "USAGE.md").write_text("# Usage\n", encoding="utf-8")
    (plugin / "docs" / "VALIDATION.md").write_text("# Validation\n", encoding="utf-8")
    (plugin / "__init__.py").write_text(
        "def register(ctx):\n"
        "    ctx.register_skill(\n"
        f"        '{pid}-skill',\n"
        f"        __import__('pathlib').Path(__file__).parent / 'skills' / '{pid}-skill' / 'SKILL.md',\n"
        "    )\n",
        encoding="utf-8",
    )
    (plugin / "skills" / f"{pid}-skill" / "SKILL.md").write_text(
        f"---\nname: {pid}-skill\ndescription: {skill_description}\n---\n\n# Skill\n",
        encoding="utf-8",
    )
    if tests:
        (plugin / "tests" / "test_behavior.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    if e2e:
        (plugin / "e2e").mkdir()
        (plugin / "e2e" / "README.md").write_text("# E2E\n", encoding="utf-8")
        (plugin / "e2e" / "test_behavior.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
        (plugin / "e2e" / "host.json").write_text(
            json.dumps({"repository": "owner/hermes", "ref": "a" * 40}),
            encoding="utf-8",
        )
    return plugin


def write_catalog(root: Path, entries: list[dict]) -> None:
    (root / "hermes.json").write_text(json.dumps({"plugins": entries}), encoding="utf-8")


class PluginContractTests(unittest.TestCase):
    def test_valid_plugin_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root)
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_missing_tests_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root, tests=False)
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("tests/test_*.py" in error for error in errors), errors)

    def test_missing_plugin_guide_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "AGENTS.md").unlink()
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("missing plugin guide" in error for error in errors), errors)

    def test_missing_docs_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "docs" / "USAGE.md").unlink()
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("docs/USAGE.md" in error for error in errors), errors)

    def test_missing_skill_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "skills" / "alpha-skill" / "SKILL.md").unlink()
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("skills" in error for error in errors), errors)

    def test_invalid_skill_description_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root, skill_description="No closing period")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("skill description" in error for error in errors), errors)

    def test_missing_catalog_entry_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root)
            write_catalog(root, [])
            errors = validate(root)
            self.assertTrue(any("no catalog entry" in error for error in errors), errors)

    def test_catalog_path_traversal_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root)
            write_catalog(root, [{"id": "alpha", "path": "plugins/../alpha"}])
            errors = validate(root)
            self.assertTrue(any("invalid plugin path" in error for error in errors), errors)

    def test_duplicate_catalog_path_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root)
            write_catalog(root, [
                {"id": "alpha", "path": "plugins/alpha"},
                {"id": "alpha", "path": "plugins/alpha"},
            ])
            errors = validate(root)
            self.assertTrue(any("duplicate plugin path" in error for error in errors), errors)

    def test_catalog_id_must_match_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root)
            write_catalog(root, [{"path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("catalog id" in error for error in errors), errors)

    def test_manifest_name_must_match_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root, manifest_name="other")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("must match folder" in error for error in errors), errors)

    def test_e2e_requires_host_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root, e2e=True)
            (plugin / "e2e" / "host.json").unlink()
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("host.json" in error for error in errors), errors)

    def test_e2e_requires_full_commit_sha(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root, e2e=True)
            (plugin / "e2e" / "host.json").write_text(
                json.dumps({"repository": "owner/hermes", "ref": "main"}),
                encoding="utf-8",
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("full 40-character" in error for error in errors), errors)

    def test_no_plugins_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            errors = validate(Path(directory))
            self.assertTrue(any("no plugins found" in error for error in errors), errors)


class PluginContractExtensionTests(unittest.TestCase):
    def test_validation_or_verification_doc_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "docs" / "VALIDATION.md").unlink()
            (plugin / "docs" / "VERIFICATION.md").write_text("# Verification\n", encoding="utf-8")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_missing_validation_doc_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "docs" / "VALIDATION.md").unlink()
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("validation doc" in error for error in errors), errors)

    def test_unregistered_skill_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "skills" / "orphan").mkdir()
            (plugin / "skills" / "orphan" / "SKILL.md").write_text(
                "---\nname: orphan\ndescription: Do orphan work.\n---\n\n# Skill\n", encoding="utf-8"
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("not registered" in error for error in errors), errors)

    def test_banned_suffix_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root, pid="alpha-abelion")
            write_catalog(root, [{"id": "alpha-abelion", "path": "plugins/alpha-abelion"}])
            errors = validate(root)
            self.assertTrue(any("-abelion" in error for error in errors), errors)

    def test_model_tier_label_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            write_plugin(root, pid="alpha-opus")
            write_catalog(root, [{"id": "alpha-opus", "path": "plugins/alpha-opus"}])
            errors = validate(root)
            self.assertTrue(any("model-tier" in error for error in errors), errors)

    def test_unimported_python_dependency_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "plugin.yaml").write_text(
                'name: alpha\ndescription: "Synthetic plugin."\nversion: 0.1.0\n'
                "python_dependencies:\n  - requests\n",
                encoding="utf-8",
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("never imported" in error for error in errors), errors)

    def test_imported_python_dependency_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "plugin.yaml").write_text(
                'name: alpha\ndescription: "Synthetic plugin."\nversion: 0.1.0\n'
                "python_dependencies:\n  - requests\n",
                encoding="utf-8",
            )
            (plugin / "helper.py").write_text("import requests\n", encoding="utf-8")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_vendored_router_folder_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            vendored = plugin / "vendor" / "9router"
            vendored.mkdir(parents=True)
            (vendored / "router.py").write_text("# vendored\n", encoding="utf-8")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("9router" in error for error in errors), errors)

    def test_router_mention_in_text_is_allowed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "helper.py").write_text(
                "# 9router stays external; this guard asserts it is not vendored\n",
                encoding="utf-8",
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_skill_mentioned_but_not_registered_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "__init__.py").write_text(
                "# alpha-skill is mentioned here but not registered\n"
                'NOTE = "alpha-skill"\n'
                "\n"
                "def register(ctx):\n"
                "    ctx.register_skill('other-skill', __import__('pathlib').Path(__file__).parent / 'SKILL.md')\n",
                encoding="utf-8",
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("not registered" in error for error in errors), errors)

    def test_pyyaml_dependency_imported_as_yaml_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "plugin.yaml").write_text(
                'name: alpha\ndescription: "Synthetic plugin."\nversion: 0.1.0\n'
                "python_dependencies:\n  - PyYAML\n",
                encoding="utf-8",
            )
            (plugin / "helper.py").write_text("import yaml\n", encoding="utf-8")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_pillow_dependency_imported_as_pil_passes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "plugin.yaml").write_text(
                'name: alpha\ndescription: "Synthetic plugin."\nversion: 0.1.0\n'
                "python_dependencies:\n  - Pillow\n",
                encoding="utf-8",
            )
            (plugin / "helper.py").write_text("from PIL import Image\n", encoding="utf-8")
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            self.assertEqual(validate(root), [])

    def test_test_only_import_does_not_justify_runtime_dependency(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            plugin = write_plugin(root)
            (plugin / "plugin.yaml").write_text(
                'name: alpha\ndescription: "Synthetic plugin."\nversion: 0.1.0\n'
                "python_dependencies:\n  - requests\n",
                encoding="utf-8",
            )
            (plugin / "tests" / "test_behavior.py").write_text(
                "import requests\n\ndef test_ok():\n    assert requests\n", encoding="utf-8"
            )
            write_catalog(root, [{"id": "alpha", "path": "plugins/alpha"}])
            errors = validate(root)
            self.assertTrue(any("never imported" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()

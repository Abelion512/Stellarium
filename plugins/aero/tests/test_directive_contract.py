"""Contract tests for the preserved Aero ui directive source (not media directives).

Run from the repo root:
    python3 -m unittest discover -s plugins/aero/tests -v
"""

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "plugins" / "aero"
CONTRACT = PLUGIN / "docs" / "directive-contract.json"
SOURCE = PLUGIN / "desktop" / "src" / "aero-baseline.js"


class DirectiveContractTests(unittest.TestCase):
    def setUp(self):
        self.contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        self.source = SOURCE.read_text(encoding="utf-8")

    def test_contract_identity(self):
        self.assertEqual(self.contract["version"], 1)
        self.assertEqual(self.contract["directive"], "ui")
        self.assertEqual(self.contract["plugin_id"], "aero")
        self.assertEqual(self.contract["placement"], "alone-on-its-own-line")

    def test_validation_state_and_event_contract(self):
        self.assertEqual(self.contract["common_attrs"], ["version", "id"])
        self.assertEqual(self.contract["validation"]["version"], "1")
        self.assertTrue(self.contract["validation"]["reject_unknown_kind"])
        self.assertEqual(self.contract["state"]["persisted"], ["wizard.done"])
        self.assertTrue(self.contract["events"]["fail_closed"])
        for needle in ("storage?.get", "storage?.set", "streaming", "Kartu UI tidak didukung"):
            self.assertIn(needle, self.source)

    def test_twelve_kinds_declared_and_implemented(self):
        expected = {"wizard", "status", "trace", "compare", "form", "choice", "flow", "chart", "interview", "quiz", "table", "map"}
        hint = (
            "The twelve preserved kinds must not change silently. If you added a kind on "
            "purpose: add it to plugins/aero/docs/directive-contract.json (attrs + "
            "description) and extend `expected` here. If you did not, you changed the "
            "preserved ui directive by accident."
        )
        self.assertEqual(set(self.contract["kinds"]), expected, hint)
        for kind in expected:
            # Either quote style counts; test_directive_contract_drift.py owns the
            # precision (comments and strings do not count as implementations).
            self.assertRegex(self.source, rf"kind === ['\"]{kind}['\"]", hint)

    def test_untrusted_values_and_no_network(self):
        self.assertTrue(self.contract["values_are_untrusted"])
        self.assertFalse(self.contract["secrets_allowed"])
        self.assertFalse(self.contract["network_allowed"])
        note = self.contract["network_note"]
        self.assertIn("OpenStreetMap", note)
        self.assertIn("visualcard", note)
        self.assertNotIn("fetch(", self.source)
        self.assertNotIn("openExternal", self.source)

    def test_live_smoke_emits_exactly_one_balanced_directive(self):
        import importlib.util
        path = PLUGIN / 'live' / 'live_webapp_smoke.py'
        spec = importlib.util.spec_from_file_location('aero_live_smoke', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        directive = module.build_status_directive('Browser smoke')
        self.assertEqual(directive, '::ui{version="1" id="e2e-live" kind="status" title="Browser smoke" items="Load:ok|Register:ok"}')
        self.assertEqual(directive.count('{'), 1)
        self.assertEqual(directive.count('}'), 1)
        for bad in ('', 'x' * 81, 'a"b', 'a}b', 'a\nb'):
            with self.subTest(title=bad), self.assertRaises(ValueError):
                module.build_status_directive(bad)

    def test_skill_description_fits_prompt_budget(self):
        # Hermes clips skill descriptions to SKILL_PROMPT_DESC_LIMIT (60) in the
        # system prompt's <available_skills> index; the exact qualified load
        # name must lead so models call skill_view('aero:aero'), not bare 'aero'
        # (bare names miss the plugin registry and fail with "not found").
        import ast
        init_path = PLUGIN / "__init__.py"
        tree = ast.parse(init_path.read_text())
        descriptions = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in (
                "_SKILL_DESCRIPTION",
                "_LISTING_SKILL_DESCRIPTION",
            ):
                descriptions[node.targets[0].id] = ast.literal_eval(node.value)
        for variable, prefix in (
            ("_SKILL_DESCRIPTION", "skill_view('aero:aero')"),
            ("_LISTING_SKILL_DESCRIPTION", "skill_view('aero:aero-listing')"),
        ):
            desc = descriptions.get(variable)
            self.assertIsNotNone(desc, variable)
            self.assertLessEqual(len(desc), 60, variable)
            self.assertTrue(desc.startswith(prefix), desc)

    def test_skill_documents_blank_line_rule(self):
        # Host v0.23.2 only segments text-only paragraphs; its soft-break step
        # makes directives one newline apart share a paragraph that then renders
        # NONE of them. SKILL.md must teach blank-line separation, and the
        # 4800-character paragraph cap lives in DIRECTIVES.md.
        skill = (PLUGIN / "skills" / "aero" / "SKILL.md").read_text()
        self.assertIn("a blank line before and after", skill)
        directives = (PLUGIN / "docs" / "DIRECTIVES.md").read_text()
        self.assertIn("4800", directives)

    def test_limits_are_bounded(self):
        limits = self.contract["limits"]
        self.assertLessEqual(limits["title_chars"], 120)
        self.assertLessEqual(limits["rows"], 12)
        self.assertLessEqual(limits["prompt_chars"], 500)

    def test_register_tolerates_hosts_without_skill_support(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("aero_init", PLUGIN / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.register(object())  # must not raise
        calls = []

        class Ctx:
            def register_skill(self, name, path, description=None):
                calls.append((name, Path(path).name, description))

        module.register(Ctx())
        self.assertEqual(calls[0][:2], ("aero", "SKILL.md"))
        self.assertEqual(calls[1][:2], ("aero-listing", "SKILL.md"))

    def test_register_survives_a_failing_skill_registration(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("aero_init_fail", PLUGIN / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        class Ctx:
            def register_skill(self, name, path, description=None):
                raise RuntimeError("host refused skill")

        with self.assertLogs(module.__name__, level="ERROR"):
            module.register(Ctx())  # must not raise


if __name__ == "__main__":
    unittest.main()

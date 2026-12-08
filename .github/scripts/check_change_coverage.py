#!/usr/bin/env python3
"""PR check: behavior changes must ship code + tests + docs in the same diff.

Rule: a diff that changes a non-test source file (``*.py``, ``*.js``, ``*.ts``,
``*.mjs``) under ``plugins/<id>/`` must also change at least one file under
``plugins/<id>/tests/**`` or ``e2e/**``, and at least one of
``plugins/<id>/docs/USAGE.md``, ``docs/VALIDATION.md`` or
``docs/VERIFICATION.md``. Tests, fixtures, e2e, docs and skills are not
behavior sources. A PR labelled ``no-doc-needed`` overrides.

Inputs: ``PR_BASE_SHA`` (diff base; the check skips with exit 0 when unset) and
``PR_LABELS`` (comma-separated). Alternatively pass the changed-file list on
stdin and labels as ``--labels``.

Exit 0 on pass or skip, 1 on violations.
"""
from __future__ import annotations

import re
import sys

from _pr_diff import read_changed_files, read_labels, report

DOC_NAMES = ("docs/USAGE.md", "docs/VALIDATION.md", "docs/VERIFICATION.md")
CODE_RE = re.compile(r"^plugins/(?P<id>[^/]+)/.*\.(?:py|js|ts|mjs)$")
NON_BEHAVIOR_DIRS = ("/tests/", "/fixtures/", "/e2e/", "/docs/", "/skills/")


def violations(changed_files, labels):
    if "no-doc-needed" in labels:
        return []
    files = [f.strip("/") for f in changed_files if f.strip()]
    changed_plugins = set()
    for path in files:
        match = CODE_RE.match(path)
        if match and not any(d in path for d in NON_BEHAVIOR_DIRS):
            changed_plugins.add(match.group("id"))
    problems = []
    for plugin in sorted(changed_plugins):
        has_test = any(
            f.startswith(f"plugins/{plugin}/tests/") or f.startswith("e2e/")
            for f in files
        )
        has_doc = any(
            f in {f"plugins/{plugin}/{doc}" for doc in DOC_NAMES}
            for f in files
        )
        missing = []
        if not has_test:
            missing.append("tests under plugins/%s/tests/ or e2e/" % plugin)
        if not has_doc:
            missing.append("one of %s" % ", ".join(f"plugins/{plugin}/{d}" for d in DOC_NAMES))
        if missing:
            problems.append(
                "plugins/%s code changed without %s (override: PR label `no-doc-needed`)"
                % (plugin, " and ".join(missing))
            )
    return problems


def main(argv):
    labels = read_labels(argv)
    files = read_changed_files("check_change_coverage")
    if files is None:
        return 0
    return report("check_change_coverage", violations(files, labels), "ok")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

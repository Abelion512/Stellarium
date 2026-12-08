#!/usr/bin/env python3
"""PR check: behavior changes must ship code + tests + docs in the same diff.

Rule: a diff that changes a non-test ``*.py`` under ``plugins/<id>/`` must also
change at least one file under ``plugins/<id>/tests/**`` or ``e2e/**``, and at
least one of ``plugins/<id>/docs/USAGE.md``, ``docs/VALIDATION.md`` or
``docs/VERIFICATION.md``. A PR labelled ``no-doc-needed`` overrides.

Inputs: ``PR_BASE_SHA`` (diff base; the check skips with exit 0 when unset) and
``PR_LABELS`` (comma-separated). Alternatively pass the changed-file list on
stdin and labels as ``--labels``.

Exit 0 on pass or skip, 1 on violations.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

DOC_NAMES = ("docs/USAGE.md", "docs/VALIDATION.md", "docs/VERIFICATION.md")
CODE_RE = re.compile(r"^plugins/(?P<id>[^/]+)/.*\.py$")


def violations(changed_files, labels):
    if "no-doc-needed" in labels:
        return []
    files = [f.strip("/") for f in changed_files if f.strip()]
    changed_plugins = set()
    for path in files:
        match = CODE_RE.match(path)
        if match and "/tests/" not in path:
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


def _changed_files(base_sha):
    diff = subprocess.run(
        ["git", "diff", "--name-only", f"{base_sha}...HEAD"],
        check=True, capture_output=True, text=True,
    )
    return diff.stdout.splitlines()


def main(argv):
    labels = []
    if "--labels" in argv:
        labels = [l.strip() for l in argv[argv.index("--labels") + 1].split(",") if l.strip()]
    else:
        labels = [l.strip() for l in os.environ.get("PR_LABELS", "").split(",") if l.strip()]
    if not sys.stdin.isatty():
        files = [l.strip() for l in sys.stdin if l.strip()]
    else:
        base_sha = os.environ.get("PR_BASE_SHA", "")
        if not base_sha:
            print("check_change_coverage: no PR_BASE_SHA; skipping (not a PR context)")
            return 0
        files = _changed_files(base_sha)
    problems = violations(files, labels)
    if problems:
        for problem in problems:
            print(f"change coverage: {problem}")
        return 1
    print("change coverage: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

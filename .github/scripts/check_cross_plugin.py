#!/usr/bin/env python3
"""PR check: one pull request touches one plugin.

Rule: a diff touching ``plugins/<A>/**`` and ``plugins/<B>/**`` fails unless the
PR carries the label ``cross-plugin``. Root-level files, ``.github/`` and
``scripts/`` changes do not count as plugin edits.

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

PLUGIN_RE = re.compile(r"^plugins/(?P<id>[^/]+)/")


def violations(changed_files, labels):
    if "cross-plugin" in labels:
        return []
    touched = set()
    for path in changed_files:
        match = PLUGIN_RE.match(path.strip("/"))
        if match:
            touched.add(match.group("id"))
    if len(touched) <= 1:
        return []
    return [
        "PR touches multiple plugins (%s); split it or add the label `cross-plugin`"
        % ", ".join(sorted(touched))
    ]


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
            print("check_cross_plugin: no PR_BASE_SHA; skipping (not a PR context)")
            return 0
        files = _changed_files(base_sha)
    problems = violations(files, labels)
    if problems:
        for problem in problems:
            print(f"cross-plugin: {problem}")
        return 1
    print("cross-plugin: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

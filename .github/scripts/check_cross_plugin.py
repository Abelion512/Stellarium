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

import re
import sys

from _pr_diff import read_changed_files, read_labels, report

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


def main(argv):
    labels = read_labels(argv)
    files = read_changed_files("check_cross_plugin")
    if files is None:
        return 0
    return report("check_cross_plugin", violations(files, labels), "ok")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

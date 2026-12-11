#!/usr/bin/env python3
"""Shared input plumbing for the PR-diff policy checks.

Both policy scripts take the same inputs: a changed-file list (stdin, or
``git diff`` against ``PR_BASE_SHA``) and a label list (``--labels`` argument
or ``PR_LABELS`` env). This module keeps that logic in one place; each check
script owns only its ``violations`` rule.
"""
from __future__ import annotations

import os
import subprocess
import sys


def read_labels(argv: list[str]) -> list[str]:
    if "--labels" in argv:
        raw = argv[argv.index("--labels") + 1]
    else:
        raw = os.environ.get("PR_LABELS", "")
    return [label.strip() for label in raw.split(",") if label.strip()]


def read_changed_files(script_name: str) -> list[str] | None:
    """Return the changed-file list, or None when there is no PR context.

    ``PR_BASE_SHA`` wins when set; stdin is the fallback so local runs can
    pipe a file list. In CI stdin is never a tty, so order matters.
    """
    base_sha = os.environ.get("PR_BASE_SHA", "")
    if base_sha:
        diff = subprocess.run(
            ["git", "diff", "--name-only", f"{base_sha}...HEAD"],
            check=True, capture_output=True, text=True,
        )
        return diff.stdout.splitlines()
    if not sys.stdin.isatty():
        return [line.strip() for line in sys.stdin if line.strip()]
    print(f"{script_name}: no PR_BASE_SHA; skipping (not a PR context)")
    return None


def report(script_name: str, problems: list[str], ok_message: str) -> int:
    if problems:
        for problem in problems:
            print(f"{script_name}: {problem}")
        return 1
    print(f"{script_name}: {ok_message}")
    return 0

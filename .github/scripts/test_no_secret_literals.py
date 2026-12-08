#!/usr/bin/env python3
"""Fail on secret-shaped literals in test, skill and fixture files.

Repository rule: test data is synthetic and local-only; no real credentials
anywhere. gitleaks scans the whole diff in CI, but it does not pin the
synthetic-fixture convention in these folders. This test does: a secret-shaped
literal is allowed only when it is an obvious fake - the line carries the
repo's `gitleaks:allow` marker, or the material itself says `Synthetic`.

Run from the repo root: python -m pytest .github/scripts/test_no_secret_literals.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SCOPED_GLOBS = (
    "plugins/*/tests/**",
    "plugins/*/skills/**",
    "plugins/*/fixtures/**",
    ".plugins/**",
)

SECRET_PATTERNS = {
    "aws access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "github token": re.compile(r"(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}"),
    "openai-style key": re.compile(r"\bsk-[A-Za-z0-9]{20,}"),
    "slack token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "private key block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}

ALLOW_MARKER = "gitleaks:allow"
SYNTHETIC_HINT = "synthetic"


def _iter_files():
    for pattern in SCOPED_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file() and not path.name.startswith("test_no_secret_literals"):
                yield path


def test_no_secret_shaped_literals():
    findings = []
    for path in _iter_files():
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lowered = text.lower()
        for line_number, line in enumerate(text.splitlines(), start=1):
            for label, pattern in SECRET_PATTERNS.items():
                if not pattern.search(line):
                    continue
                if ALLOW_MARKER in line or SYNTHETIC_HINT in lowered:
                    continue
                findings.append(f"{path.relative_to(ROOT)}:{line_number}: {label}")
    assert not findings, "secret-shaped literals without a synthetic marker:\n" + "\n".join(findings)

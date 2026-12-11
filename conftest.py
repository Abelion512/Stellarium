"""Root pytest conventions for the Stellarium plugin monorepo.

Every skipped test must carry a reason that names the missing prerequisite
(example: ``@pytest.mark.skip(reason="needs PR base SHA")`` or
``pytest.skip("host runtime not installed")``). A bare skip hides a silently
empty suite; this hook turns it into a failure.
"""
from __future__ import annotations

import importlib

# Loaded only by pytest; importlib keeps pylint (which runs without test deps)
# from reporting import-error on a module it cannot see.
pytest = importlib.import_module("pytest")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):  # pragma: no cover - exercised in CI
    outcome = yield
    report = outcome.get_result()
    if call.when not in ("setup", "call") or not report.skipped:
        return
    reason = ""
    marker = item.get_closest_marker("skip") or item.get_closest_marker("skipif")
    if marker is not None:
        reason = str(marker.kwargs.get("reason", "") or "")
    if not reason:
        longrepr = getattr(report, "longrepr", None)
        if isinstance(longrepr, tuple) and len(longrepr) >= 3:
            reason = str(longrepr[2])
        elif longrepr is not None:
            reason = str(longrepr)
    if "Skipped:" in reason:
        reason = reason.split("Skipped:", 1)[1]
    if not reason.strip():
        raise pytest.UsageError(
            f"{item.nodeid} was skipped without a reason; "
            "name the prerequisite in the skip reason"
        )

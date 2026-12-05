"""The pytest plugin `ql.py run` loads: a non-strict xpass is written to the JUnit file as xfail,
which `ql.py results` reads as `Not run`. Without it the file shows a plain pass."""

from __future__ import annotations

from collections.abc import Generator

import pytest


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport() -> Generator[None, pytest.TestReport, pytest.TestReport]:
    report = yield
    if report.passed and hasattr(report, "wasxfail"):
        report.outcome = "skipped"
    return report

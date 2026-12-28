"""D-ORC-011 / T-ORC-017-E04: a --signal-root that does not exist is logged, not silent."""

import logging
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.owners.cpos import make_signal_story_search


def test_defect_a_missing_signal_database_is_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    root = tmp_path / "mistyped-root"
    search = make_signal_story_search(root)
    assert search is not None
    with caplog.at_level(logging.WARNING):
        assert search("Northbridge", date(2025, 6, 30), 5) == []
    warned = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    missing = str(Path("signal") / "signal.db")
    assert any(missing in message for message in warned), warned

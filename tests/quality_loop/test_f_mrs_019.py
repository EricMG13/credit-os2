"""D-MRS-009 / T-MRS-019-E03: a configured Signal root without a database is logged."""

import logging
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.owners.cpos import make_signal_story_search


def test_missing_database_is_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    search = make_signal_story_search(tmp_path)
    assert search is not None
    with caplog.at_level(logging.WARNING):
        assert search("Northbridge", date(2025, 6, 30), 5) == []
    warned = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("signal.db" in message for message in warned), warned

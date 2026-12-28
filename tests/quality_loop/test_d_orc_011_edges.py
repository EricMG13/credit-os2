"""D-ORC-011 / D-MRS-009 edge: an archive that is there but matches nothing logs no warning."""

import logging
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from deploy_workflow.owners.cpos import make_signal_story_search
from deploy_workflow.signal import store


def test_an_empty_signal_archive_is_not_warned_about(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with closing(store.open_db(tmp_path)):
        pass  # a real, empty store at <root>/signal/signal.db
    search = make_signal_story_search(tmp_path)
    assert search is not None
    with caplog.at_level(logging.WARNING):
        assert search("Northbridge", date(2025, 6, 30), 5) == []
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []

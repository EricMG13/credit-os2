"""SIGNAL-Q-003 / Q-004 fix round 1: a bad drop folder ends `ingest --loop`; a claim stamped just
after the caller's clock read still holds its story."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_signal_feeds import RSS

from deploy_workflow.signal import ai_tries, cli
from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import open_db, propose_source, set_source_state


def test_loop_with_a_missing_drop_folder_exits_2_without_sleeping(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        raise KeyboardInterrupt  # ends a loop that wrongly reaches its sleep

    monkeypatch.setattr(cli.time, "sleep", sleep)
    missing = str(tmp_path / "nope")
    code = cli.main(["--root", str(tmp_path), "ingest", "--loop", "--email-drop-dir", missing])
    assert code == 2
    assert slept == []
    assert "drop" in capsys.readouterr().err.lower()


def test_a_claim_stamped_a_second_after_the_callers_read_still_holds(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    run_due(db, datetime(2026, 12, 18, tzinfo=UTC), lambda *_a, **_k: Fetched(RSS, None, None))
    ids = [int(r["id"]) for r in db.execute("SELECT id FROM stories")]
    at = datetime(2026, 12, 18, 12, tzinfo=UTC)
    assert ai_tries.claim(db, ids, at + timedelta(seconds=1)) == ids
    assert ai_tries.claim(db, ids, at) == []

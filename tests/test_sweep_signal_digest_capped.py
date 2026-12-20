"""A scheduled digest pass while the AI pass is capped leaves the digest due (SIGNAL-Q-015)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
import signal_ai_fakes as fakes
from signal_ai_fakes import FakeModel, ok
from signal_app import Live
from test_signal_ai_digest import points
from test_signal_digest import NOW, make, source, story
from test_signal_settings import COOKIES, cookie, seed_story

from deploy_workflow.signal import ai_ledger, ai_run, api_settings, digests, store
from deploy_workflow.signal.service import Loop


def test_capped_digest_pass_keeps_period_and_stories(tmp_path: Path) -> None:
    db = store.open_db(tmp_path)
    ai_ledger.set_cap(db, Decimal("0.10"), NOW)  # below one call's hold: the pass is capped
    wire = source(db)
    s = story(db, wire, "Alpha", NOW - timedelta(hours=1))
    ident = make(db)
    before = digests.owned(db, "Mara L", ident)
    later = before.next_run_at + timedelta(minutes=1)
    model = FakeModel([ok(points(("L", "B.", [s])))])
    setup = fakes.setup(tmp_path / "s", model, clock=later)
    assert ai_run.status(db, later, setup).state == "capped"
    assert ai_run.digest_pass(db, later, setup) == []
    after = digests.owned(db, "Mara L", ident)
    assert after.period_from == before.period_from
    assert after.story_mark == before.story_mark
    assert after.next_run_at == before.next_run_at
    assert db.execute("SELECT COUNT(*) FROM digest_runs").fetchone()[0] == 0
    assert model.requests == []


def test_run_digest_respects_digest_purpose_when_only_stories_enabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_settings, "_now", lambda: NOW)
    db = store.open_db(tmp_path)
    ai_ledger.set_cap(db, Decimal(15), NOW)
    db.close()
    seed_story(tmp_path, "Story A")
    setup = fakes.setup(tmp_path / "s", FakeModel(), clock=NOW)
    ruling = tmp_path / "s" / "rulings" / fakes.RULING_NAME
    ruling.write_text(ruling.read_text(encoding="utf-8") + "purposes: stories\n", encoding="utf-8")
    loop = Loop(tmp_path, ai=setup)
    with Live(tmp_path, loop=loop, signed_in=True) as svc:
        COOKIES.clear()
        COOKIES["Mara L"] = svc.create_account_session("Mara L", "analyst")[1]
        body = {
            "name": "D1",
            "covers": ["All stories"],
            "schedule": "Daily, 07:00 UTC",
            "length": "Up to 3 points",
            "brief": "",
            "lookAhead": 3,
        }
        assert svc.call("POST", "/api/digests", body=body, cookie=cookie("Mara L"))[0] == 200
        status, _, reply = svc.call("POST", "/api/digests/1/run", cookie=cookie("Mara L"))
        assert status == 200
        assert reply["outcome"] == "skipped"

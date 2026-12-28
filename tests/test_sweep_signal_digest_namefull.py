"""Run-once-now says "tomorrow" when the owner's own daily digest calls are spent (SIGNAL-Q-016)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
import signal_ai_fakes as fakes
from signal_app import Live
from test_signal_settings import COOKIES, cookie, rows, seed_story

from deploy_workflow.signal import ai_ledger, ai_run, api_settings, store
from deploy_workflow.signal.service import Loop

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)  # mid-day: the quota day cannot roll over mid-test


def test_name_quota_spent_answers_the_tomorrow_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_settings, "_now", lambda: NOW)  # the endpoint clock
    db = store.open_db(tmp_path)
    now = NOW
    ai_ledger.set_cap(db, Decimal(15), now)
    ai_ledger.set_digests_per_name(db, 1, now)
    db.close()
    seed_story(tmp_path, "Story A")

    def answer(req: fakes.Request) -> object:
        text = req.messages[1].text
        if "BEGIN BRIEF" in text:
            ident = json.loads(text.splitlines()[5])["id"]
            return fakes.ok(
                json.dumps({"points": [{"lead": "L", "body": "B.", "stories": [ident]}]})
            )
        lines = text.splitlines()[2:-1]
        return fakes.ok(fakes.labels_reply([fakes.label(int(json.loads(x)["id"])) for x in lines]))

    setup = fakes.setup(tmp_path / "s", fakes.FakeModel(answer=answer), clock=NOW)
    loop = Loop(tmp_path, ai=setup)
    with Live(tmp_path, loop=loop, signed_in=True) as svc:
        COOKIES.clear()
        COOKIES["Mara L"] = svc.create_account_session("Mara L", "analyst")[1]
        for name in ("D1", "D2"):
            body = {
                "name": name,
                "covers": ["All stories"],
                "schedule": "Daily, 07:00 UTC",
                "length": "Up to 3 points",
                "brief": "",
                "lookAhead": 3,
            }
            assert svc.call("POST", "/api/digests", body=body, cookie=cookie("Mara L"))[0] == 200
        first = svc.call("POST", "/api/digests/1/run", cookie=cookie("Mara L"))[2]
        assert first["message"] == api_settings.QUEUED
        pass_db = store.open_db(tmp_path)  # the digest pass alone: no feed is fetched
        ai_run.digest_pass(pass_db, NOW, setup)
        pass_db.close()
        assert rows(tmp_path, "select count(*) from digest_runs where outcome='written'")[0][0] == 1
        status, _, second = svc.call("POST", "/api/digests/2/run", cookie=cookie("Mara L"))
        assert status == 200
        assert second["message"] == api_settings.QUEUED_TOMORROW

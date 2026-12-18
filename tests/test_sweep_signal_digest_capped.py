"""A scheduled digest pass while the AI pass is capped leaves the digest due (SIGNAL-Q-015)."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import signal_ai_fakes as fakes
from signal_ai_fakes import FakeModel, ok
from test_signal_ai_digest import points
from test_signal_digest import NOW, make, source, story

from deploy_workflow.signal import ai_ledger, ai_run, digests, store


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

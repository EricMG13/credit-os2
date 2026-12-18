"""Settling at exactly the reserved amount stays on; one cent over switches the pass off."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal.store import open_db

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
CONFIG = "copilot-luna-xhigh"
RULED = Decimal(100000)


def _settled_at(tmp_path: Path, actual: str) -> tuple[str, tuple[str, datetime] | None]:
    db = open_db(tmp_path)
    try:
        ai_ledger.set_cap(db, Decimal(15), NOW)
        call = ai_ledger.reserve(db, "stories", CONFIG, Decimal("0.10"), NOW, ruled_cap=RULED)
        ai_ledger.settle(db, call, Decimal(actual), "ok", NOW)
        row = db.execute("SELECT settled_usd FROM ai_usage WHERE id=?", (call,)).fetchone()
        return row["settled_usd"], ai_ledger.switched_off(db)
    finally:
        db.close()


def test_a_call_settled_at_exactly_its_reservation_leaves_the_pass_on(tmp_path: Path) -> None:
    settled, off = _settled_at(tmp_path, "0.10")
    assert settled == "0.10"
    assert off is None


def test_a_call_settled_one_cent_over_its_reservation_switches_the_pass_off(
    tmp_path: Path,
) -> None:
    settled, off = _settled_at(tmp_path, "0.11")
    assert settled == "0.11"
    assert off is not None and "cost more than it held" in off[0]

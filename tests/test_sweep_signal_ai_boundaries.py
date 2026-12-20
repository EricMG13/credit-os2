"""Boundary tests for the Signal AI ledger, gate and link folding (SYNTHETIC: no model, no network).

Oracles: ``ai_ledger`` module docstring ("a cost above the reservation ... switches the pass off";
"reserve refuses a call unless spent + held + reservation <= cap"; a reservation is a positive
Decimal), ``ai_gate._capped`` docstring ("at the cap: the smallest call's hold does not fit") and
``fold.link_key`` ("tracking parameters dropped").
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from signal_ai_fakes import CONFIG, environ, write_ruling

from deploy_workflow.signal import ai_gate, ai_ledger
from deploy_workflow.signal.fold import link_key
from deploy_workflow.signal.store import StoreError, open_db

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
RULED = Decimal(100000)


@pytest.fixture
def db(tmp_path):
    held = open_db(tmp_path)
    yield held
    held.close()


@pytest.mark.parametrize(("actual", "overrun"), [("0.10", False), ("0.1001", True), ("0.25", True)])
def test_a_cost_above_the_hold_switches_the_pass_off_at_any_margin(db, actual, overrun):
    ai_ledger.set_cap(db, Decimal(15), NOW)
    call = ai_ledger.reserve(db, "stories", CONFIG, Decimal("0.10"), NOW, ruled_cap=RULED)
    ai_ledger.settle(db, call, Decimal(actual), "ok", NOW)
    off = ai_ledger.switched_off(db)
    if overrun:
        assert off is not None and "cost more than it held" in off[0]
    else:
        assert off is None  # exactly the hold is not an overrun


def test_a_zero_reservation_is_refused(db):
    ai_ledger.set_cap(db, Decimal(15), NOW)
    with pytest.raises(StoreError, match="positive"):
        ai_ledger.reserve(db, "stories", CONFIG, Decimal(0), NOW, ruled_cap=RULED)


def test_spend_plus_the_smallest_hold_equal_to_the_cap_is_not_capped(tmp_path, db):
    rulings = tmp_path / "rulings"
    write_ruling(rulings)
    env = environ(tmp_path)
    ai_ledger.set_cap(db, Decimal("0.72"), NOW)
    call = ai_ledger.reserve(db, "stories", CONFIG, Decimal("0.40"), NOW, ruled_cap=RULED)
    ai_ledger.settle(db, call, Decimal("0.3615"), "ok", NOW)  # 0.3615 + 0.3585 == 0.72 exactly
    assert ai_gate.status(db, NOW, env, rulings).state == "on"


@pytest.mark.parametrize("name", ["gclid", "fbclid", "utm_source", "utm_medium", "UTM_Campaign"])
def test_tracking_parameters_are_dropped_from_the_link_key(name):
    assert link_key(f"https://example.org/n?id=7&{name}=x") == "example.org/n?id=7"


def test_a_parameter_that_only_starts_like_utm_is_kept():
    assert link_key("https://example.org/n?utmost=1") == "example.org/n?utmost=1"

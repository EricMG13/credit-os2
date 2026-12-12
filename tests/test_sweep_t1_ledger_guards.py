"""Pin ledger guards: run cap, plan digest, bases, negatives, exact reconcile, deadline."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tools.dev_ledger import (
    approve_run,
    connect,
    launch_run,
    reconcile_run,
    set_deadline,
    settle_run,
    start_run,
)


def ns(**values: Any) -> argparse.Namespace:
    return argparse.Namespace(**values)


def op(path: Path, fn: Callable[[Any], None]) -> None:
    with contextlib.redirect_stdout(io.StringIO()), connect(path) as db:
        fn(db)


def launch(path: Path, run: str, attempt: str, reserve: int, plan: str = "p") -> None:
    op(
        path,
        lambda db: launch_run(
            db,
            ns(
                run=run,
                id=attempt,
                expected_revision=1,
                reserve=reserve,
                spec="s",
                plan=plan,
                role="builder",
            ),
        ),
    )


@pytest.fixture
def ledger(tmp_path: Path) -> Path:
    path = tmp_path / "l.sqlite"
    for run, cap in (("big", 1000), ("small", 100)):
        op(
            path,
            lambda db, r=run, c=cap: start_run(db, ns(run=r, spec="s", plan="p", cap=c, workers=3)),
        )
    return path


def test_reserve_above_run_cap_is_refused(ledger: Path) -> None:
    """Spec #authority-time-and-recovery: headroom is reserved against the run cap (100)."""
    with pytest.raises(ValueError, match="run worker or budget limit reached"):
        launch(ledger, "small", "A", 500)


def test_wrong_plan_digest_is_refused(ledger: Path) -> None:
    """Spec #running-the-coordinator-locally: workers bound to the approved spec and plan."""
    with pytest.raises(ValueError, match="attempt must use the approved spec and plan"):
        launch(ledger, "big", "B", 1, plan="WRONG")


def test_negative_reserve_is_refused(ledger: Path) -> None:
    """A reservation is a non-negative amount (AGENTS.md: preserve exact amounts)."""
    with pytest.raises(ValueError, match="reservation must be non-negative"):
        launch(ledger, "big", "N", -5)


def test_negative_settlement_is_refused_and_leaves_attempt_active(ledger: Path) -> None:
    """Actual cost is non-negative; a rejected settle must not settle the attempt."""
    launch(ledger, "big", "S", 10)
    with pytest.raises(ValueError, match="actual cost must be non-negative"):
        op(ledger, lambda db: settle_run(db, ns(run="big", id="S", actual=-50)))
    op(ledger, lambda db: settle_run(db, ns(run="big", id="S", actual=7)))


def test_reconcile_must_equal_the_settled_overrun(ledger: Path) -> None:
    """Spec 'Reconcile actual usage once': only the exact settled overrun (50 > 10)."""
    launch(ledger, "big", "O", 10)
    op(ledger, lambda db: settle_run(db, ns(run="big", id="O", actual=50)))
    with pytest.raises(ValueError, match="exact settled overrun"):
        op(ledger, lambda db: reconcile_run(db, ns(run="big", id="O", actual=60, reason="why")))
    op(ledger, lambda db: reconcile_run(db, ns(run="big", id="O", actual=50, reason="why")))


def test_past_deadline_is_refused(ledger: Path) -> None:
    """A run deadline must lie in the future (1970-01-01T00:00:01Z is past)."""
    with pytest.raises(ValueError, match="deadline must be in the future"):
        op(ledger, lambda db: set_deadline(db, ns(run="big", expires=1)))


@pytest.mark.parametrize(
    ("base", "shown", "message"),
    [
        ("abc123", "abc123", "full Git object ID"),
        ("a" * 40, "b" * 40, "base differs from the revision presented"),
    ],
)
def test_approve_checks_full_object_id_and_shown_base(
    tmp_path: Path, base: str, shown: str, message: str
) -> None:
    """Spec 'Bind the approval to the tested integration tree': base is full and as shown."""
    doc = tmp_path / "doc.txt"
    doc.write_text("approved")
    sha = hashlib.sha256(doc.read_bytes()).hexdigest()
    args = ns(
        run="ap",
        spec=str(doc),
        plan=str(doc),
        shown_spec=sha,
        shown_plan=sha,
        base=base,
        shown_base=shown,
        dispatch_policy=None,
        shown_policy=None,
        cap=100,
        workers=1,
    )
    with pytest.raises(ValueError, match=message):
        op(tmp_path / "a.sqlite", lambda db: approve_run(db, args))

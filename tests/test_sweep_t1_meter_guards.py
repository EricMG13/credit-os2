"""T1-Q28: dev_meter guards pinned from the documented contracts (spec #metered-api-routes)."""

import argparse
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tools.dev_ledger import connect, start_run
from tools.dev_meter import (
    Price,
    ResponsesError,
    ResponsesRequest,
    cost_snapshot,
    reserve,
    responses_transport,
    settle_request,
)


def _ledger(tmp_path: Path, setup: Callable[[sqlite3.Connection], object] | None = None) -> Path:
    path = tmp_path / "l.sqlite"
    with connect(path) as db:
        start_run(db, argparse.Namespace(run="r", spec="s", plan="p", cap=100000, workers=2))
        db.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled) "
            "VALUES('r','a',1,'active',100,NULL)"
        )
        if setup:
            setup(db)
    return path


def _reserve(path: Path, request: str, cost: int) -> None:
    with connect(path) as db:
        reserve(db, "r", "a", request, max_cost=cost)


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        # reserve docstring: "re-check the run ... remain eligible"; a paused run is refused.
        (lambda db: db.execute("UPDATE runs SET state='paused' WHERE id='r'"), "paused or closed"),
        # spec #authority-time-and-recovery: an elapsed deadline stops new requests.
        (lambda db: db.execute("INSERT INTO deadlines VALUES('r',1)"), "deadline has elapsed"),
    ],
)
def test_reserve_refuses_ineligible_run(
    tmp_path: Path, setup: Callable[[sqlite3.Connection], object], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _reserve(_ledger(tmp_path, setup), "q0", 10)


def test_reserve_counts_outstanding_holds_against_reservation(tmp_path: Path) -> None:
    """Holds 60 + 60 on a reservation of 100: the second exceeds it (docstring sum rule)."""
    path = _ledger(tmp_path)
    _reserve(path, "q0", 60)
    with pytest.raises(ValueError, match="attempt ceiling reached"):
        _reserve(path, "q1", 60)


def test_reserve_counts_settled_spend_against_reservation(tmp_path: Path) -> None:
    """Settled 40 then a 70 hold on a reservation of 100: 40 + 70 > 100 is refused."""
    path = _ledger(tmp_path)
    _reserve(path, "q0", 40)
    with connect(path) as db:
        settle_request(db, "r", "a", "q0", 40)
    with pytest.raises(ValueError, match="attempt ceiling reached"):
        _reserve(path, "q1", 70)
    _reserve(path, "q2", 60)  # 40 + 60 == 100 is exactly the reservation: allowed


def test_cost_snapshot_rounds_up() -> None:
    """Docstring: one token at 1 per million rounds up to 1 each, so (2, 2), never 0."""
    assert cost_snapshot(Price(1, 1), 1, 1, max_input_tokens=1, max_output_tokens=1) == (2, 2)


@pytest.mark.parametrize(
    ("tokens_in", "tokens_out", "message"),
    [(65, 0, "input is outside"), (-1, 0, "input is outside"), (0, 9, "output is outside")],
)
def test_cost_snapshot_token_bounds_are_inclusive(
    tokens_in: int, tokens_out: int, message: str
) -> None:
    """Approved bound 64 in / 8 out: the bound itself passes, one above (or below 0) is refused."""
    cost_snapshot(Price(1, 1), 64, 8, max_input_tokens=64, max_output_tokens=8)
    with pytest.raises(ValueError, match=message):
        cost_snapshot(Price(1, 1), tokens_in, tokens_out, max_input_tokens=64, max_output_tokens=8)


def test_transport_refuses_output_above_policy_ceiling() -> None:
    """#metered-api-routes: the per-attempt bound; 200 output tokens exceed the policy's 100."""
    policy = {"model": "m", "effort": "high", "max_output_tokens": 100}

    def send(url: str, headers: Any, body: bytes) -> bytes:
        raise AssertionError("no upstream byte may be sent")

    request = ResponsesRequest("m", "high", 200, [{"a": 1}])
    with pytest.raises(ResponsesError, match="exceeds the approved ceiling"):
        responses_transport("https://x.example/v1", "k", request, transport=send, policy=policy)

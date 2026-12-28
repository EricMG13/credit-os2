"""Sweep backend lows: the Credit Snapshot download name follows ICS-6."""

from __future__ import annotations

from react_frontend.deliverables import snapshot_filename


def test_snapshot_filename_puts_issuer_first_per_ics6() -> None:
    assert (
        snapshot_filename("northbridge", "2026-03-31")
        == "northbridge-credit-snapshot-2026-03-31.html"
    )
    assert snapshot_filename("", "2026-03-31") == "credit-snapshot.html"

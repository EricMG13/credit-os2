"""AK-C3 (Python parts) of `docs/superpowers/specs/2026-12-14-rv-sheet-update.md` section 6: loan
names through the match reply and the issuer detail. Expected values are the spec's literals."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import v4_book
from test_live_builder import LOCAL, NOW, _publish
from test_market_match_http import _loans

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.rv_book import read_rv_book
from react_frontend.coverage_engine import live_builder as live
from react_frontend.coverage_engine.signal_projection import SignalProjectionPublisher
from react_frontend.market import Desk, Options


def _match(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str) -> list[dict[str, Any]]:
    book = read_rv_book(v4_book(tmp_path / "rv.xlsx"), read_at=NOW)
    body = _loans(monkeypatch, tmp_path, f"?name={name.replace(' ', '+')}", book=book)
    loans: list[dict[str, Any]] = body["loans"]  # type: ignore[assignment]
    return loans


@pytest.mark.parametrize(
    ("name", "bloomberg", "loan_type"),
    (
        ("Syn 1 Holdco LLC", "BL99001", "SYN1 TL B 1L USD"),  # Loan Type `-`: the name shows
        ("Syn 2 Holdco LLC", "BL99002", "SYN2 TL B 1L USD"),  # Loan Type `B1`: the name wins
        ("Syn 6 Holdco LLC", "BL99006", "B"),  # Loan Name `-`: the Loan Type shows
    ),
)
def test_ak_c3_the_match_reply_sends_the_loan_name_else_the_loan_type(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, bloomberg: str, loan_type: str
) -> None:
    (loan,) = _match(monkeypatch, tmp_path, name)
    assert loan["bloombergId"] == {"text": bloomberg, "kind": "text"}
    assert loan["loanType"] == {"text": loan_type, "kind": "text"}


@pytest.fixture(scope="module")
def tranches(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[int, dict[str, Any]]]:
    root = tmp_path_factory.mktemp("v4names")
    layout = Layout(root)
    _publish(layout)
    identities = {"identities": [{"library_key": "acme", "name": "Syn 1 Holdco LLC"}]}
    assert SignalProjectionPublisher(root).publish_candidate(3, identities)
    edits = {6: {"Borrower Name": "Syn 1 Holdco LLC"}}  # loan 6 joins loan 1's issuer
    with closing(Desk(root, lambda: NOW)) as desk:
        desk.configure(Options(str(v4_book(root / "rv.xlsx", edits=edits)), enabled=True))
        desk.refresh_due()
        desk.set_aliases([])
        svc, rows = live.make_coverage_service(
            live.LiveDeps(layout, desk, root, None, clock=lambda: NOW)
        )
        with closing(rows):
            found = svc.issuer(LOCAL, "acme")["data"]["tranches"]
            yield {leg["line"]: leg for leg in found}


def test_ak_c3_the_issuer_detail_holds_the_loan_name_and_null_when_the_sheet_has_a_dash(
    tranches: dict[int, dict[str, Any]],
) -> None:
    assert {6, 11} <= tranches.keys()
    assert tranches[6]["rv"]["Loan Name"] == "SYN1 TL B 1L USD"
    assert tranches[11]["rv"]["Loan Name"] is None
    assert tranches[11]["rv"]["Loan Type"] == "B"

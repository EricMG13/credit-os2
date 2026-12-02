"""Coverage reply fields beyond K6: the value token, the old-desk snapshot, one-issuer alias."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from rv_book_workbook import build_rv_book

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import RvValue
from deploy_workflow.rv_matching import Alias
from react_frontend import coverage_market as cm
from react_frontend.market import Options, RvDesk, Snapshot

READ_AT = "2026-12-01T12:00:00+00:00"
IDENTITIES = (MarketIssuer("id:northbridge", "Northbridge Synthetic Group"),)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (RvValue(Decimal(0)), {"text": "0", "kind": "number"}),
        (RvValue(Decimal("1E+3")), {"text": "1000", "kind": "number"}),
        (RvValue(Decimal("100.250")), {"text": "100.250", "kind": "number"}),
        (RvValue(Decimal("0.0000001")), {"text": "0.0000001", "kind": "number"}),
        (RvValue(date(2027, 11, 7)), {"text": "2027-11-07", "kind": "date"}),
        (RvValue("Cable"), {"text": "Cable", "kind": "text"}),
        (RvValue(""), {"text": "", "kind": "text"}),
        (RvValue(None), {"missing": True}),
        (RvValue(None, token="#N/A N/A"), {"missing": True, "token": "#N/A N/A"}),
    ],
)
def test_value_token(value: RvValue, expected: dict[str, object]) -> None:
    assert cm.value_token(value) == expected


def test_old_desk_snapshot_sends_the_new_keys_empty_and_keeps_the_old() -> None:
    reply = cm.market_reply(Snapshot(READ_AT, False, ()), {"leverage": (5.5, 7.0)}, IDENTITIES, {})
    assert (reply["tabs"], reply["sectorAverages"], reply["indexStatistics"]) == ([], [], [])
    assert reply["lastError"] is None
    assert reply["sectors"]["id:northbridge"]["reason"] == "no RV book read"
    assert (reply["readAt"], reply["stale"], reply["instruments"]) == (READ_AT, False, [])


def test_no_desk_gives_market_data_off() -> None:
    found = cm.issuer_sectors(None, IDENTITIES)
    assert found["id:northbridge"]["reason"] == "market data off"
    assert found["id:northbridge"]["l1"] == "Unclassified"


def test_a_lone_alias_issuer_takes_the_sector_of_its_borrower(tmp_path: Path) -> None:
    folder = tmp_path / "books"
    folder.mkdir()
    book = build_rv_book(folder / "book.xlsx")
    desk = RvDesk(tmp_path / "root", lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    snapshot = replace(
        desk.snapshot(),
        mapping={"telecoms": ("Communications", "Telecommunications")},
        aliases=(Alias("Northbridge Synthetic Group", "Kestrel Ridge Finco Inc"),),
    )
    found = cm.issuer_sectors(snapshot, IDENTITIES)["id:northbridge"]
    assert found == {
        "l1": "Communications",
        "l2": "Telecommunications",
        "l3": "Cable",
        "subGroup": "Broadband",
        "source": "tab mapping",
        "reason": None,
    }
    text = json.dumps(cm.market_reply(snapshot, {}, IDENTITIES, {}))
    assert str(book) not in text
    assert "unmatched" not in text.lower()

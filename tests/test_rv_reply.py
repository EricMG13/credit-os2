"""Coverage reply fields beyond K6: the value token, the old-desk snapshot, one-issuer alias."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from rv_book_workbook import Num, build_rv_book

from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.rv_book import RvValue
from deploy_workflow.rv_matching import Alias
from react_frontend import coverage_market as cm
from react_frontend.market import BoundFigis, Options, RvDesk, Snapshot, bound_figis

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
    # G-21: `Snapshot` has no `rows` argument any more (the flat file's rows are gone).
    reply = cm.market_reply(Snapshot(READ_AT, False), {"leverage": (5.5, 7.0)}, IDENTITIES, {})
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
        "tab": "telecoms",
    }
    text = json.dumps(cm.market_reply(snapshot, {}, IDENTITIES, {}))
    assert str(book) not in text
    assert "unmatched" not in text.lower()


UNRELATED = (MarketIssuer("id:unrelated", "Zzz Unrelated Ltd"),)
KESTREL_FIGIS = frozenset({"SYN01884PBNZ", "SYN01XC2X70H"})  # lines 17 and 18 of the telecoms tab


def _bound_snapshot(tmp_path: Path, figis: frozenset[str], inputs: tuple[str, ...]) -> Snapshot:
    folder = tmp_path / "books"
    folder.mkdir()
    book = build_rv_book(folder / "book.xlsx")
    desk = RvDesk(tmp_path / "root", lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return replace(
        desk.snapshot(),
        mapping={"telecoms": ("Communications", "Telecommunications")},
        bound={"id:unrelated": BoundFigis(figis, inputs)},
    )


def test_stored_figis_with_unchanged_inputs_match_by_figi(tmp_path: Path) -> None:
    snapshot = _bound_snapshot(tmp_path, KESTREL_FIGIS, ("zzz unrelated ltd",))
    found = cm.issuer_sectors(snapshot, UNRELATED)["id:unrelated"]
    assert (found["l1"], found["l2"], found["reason"]) == (
        "Communications",
        "Telecommunications",
        None,
    )


def test_stored_figis_of_an_issuer_whose_inputs_changed_do_not_match(tmp_path: Path) -> None:
    snapshot = _bound_snapshot(tmp_path, KESTREL_FIGIS, ("zzz formerly named ltd",))
    assert cm.issuer_sectors(snapshot, UNRELATED)["id:unrelated"]["l1"] == "Unclassified"


def test_a_stored_figi_the_book_does_not_hold_does_not_match(tmp_path: Path) -> None:
    snapshot = _bound_snapshot(tmp_path, frozenset({"SYN0NOTINTHEBOOK"}), ("zzz unrelated ltd",))
    assert cm.issuer_sectors(snapshot, UNRELATED)["id:unrelated"]["l1"] == "Unclassified"


def test_the_old_desk_snapshot_holds_no_stored_figis() -> None:
    snapshot = Snapshot(READ_AT, False)
    assert dict(snapshot.bound) == {}
    assert bound_figis(snapshot, IDENTITIES) == {}
    assert cm.issuer_sectors(snapshot, IDENTITIES)["id:northbridge"]["reason"] == "no RV book read"


@pytest.mark.parametrize(
    ("cell", "shown"), [(Num("12.5"), "12.5"), (date(2027, 11, 7), "2027-11-07")]
)
def test_a_number_or_date_typed_in_the_rating_cell_is_read_as_its_shown_text(
    tmp_path: Path, cell: object, shown: str
) -> None:
    # The book reader gives every Rating cell as text (`rv_book._value`), so a number or a date
    # typed onto Kestrel's telecoms lines 17 and 18 (data rows 15 and 16) is the text it shows,
    # and the public reader supplies that text as the index rating.
    folder = tmp_path / "books"
    folder.mkdir()
    edits = {"telecoms": {(15, "Ratings"): cell, (16, "Ratings"): cell}}
    book = build_rv_book(folder / "book.xlsx", edits=edits)
    desk = RvDesk(tmp_path / "root", lambda: datetime(2026, 12, 1, 12, tzinfo=UTC))
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    snapshot = desk.snapshot()
    assert snapshot.book is not None
    rows = snapshot.book.tab("telecoms").rows
    assert [rows[i].values["Rating"].value for i in (15, 16)] == [shown, shown]
    kestrel = (MarketIssuer("id:kestrel", "Kestrel Ridge Finco Inc"),)
    assert cm.issuer_index_ratings(snapshot, kestrel) == {"id:kestrel": {"indexRating": shown}}

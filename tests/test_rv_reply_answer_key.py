"""Answer key K6 for the Coverage reply's new fields (S4 Phase B plan `phase-b-plan.md` section
3.5 and section 5.2, as amended by section 8: P-2, P-9, P-13, and section 9: O-14).

Scope (P-2): only what holds before T5b, that is the new top-level keys `sectors`, `tabs`,
`sectorAverages`, `indexStatistics` and `coverage_market.issuer_sectors`, plus the existing keys
staying as they are. The instrument-key items (`tab`, `rv`, `figi`, and the feed of `dm`, `yield`,
`size`, ...) need instruments built from RV rows and are K6b, written at T5b.

Every expected value comes from the plan, `schema.json` or the fixture CSVs read here; none is read
from production output. The workbook is built at test time by `rv_book_workbook.build_rv_book`;
the desk is `react_frontend.market.RvDesk(root, clock)` with its clock fixed at 2026-12-01 12:00
UTC. The tab mapping and aliases are put on the `Snapshot` with `dataclasses.replace` (they are
plain fields), so no admin method is needed. Production modules are imported inside the tests. The
implementer does not edit this file.

Assumptions (also listed in the report):
- `issuer_sectors(snapshot, identities)`: `snapshot` is the desk's `Snapshot`, or `None` when
  market data is off (P-13: "with no desk"); `identities` a sequence of `MarketIssuer`.
- `tabs`, `sectorAverages`, `indexStatistics` are lists in workbook order; `indexStatistics`
  blocks carry no `sector` key; a tab with no mapping has `sector` null.
- A cell holding a dash (`-`) in a number column is a token (`{"missing": true, "token": "-"}`).
"""

from __future__ import annotations

import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from rv_book_workbook import FIXTURES, build_rv_book, csv_table

START = datetime(2026, 12, 1, 12, tzinfo=UTC)
START_TEXT = "2026-12-01T12:00:00+00:00"
SCHEMA = json.loads((FIXTURES / "schema.json").read_text(encoding="utf-8"))
ISSUER_TABS = ["entertainment", "it-services", "software", "telecoms"]  # sheets holding rows
AVERAGE_TABS = [f"{tab}-ratings-average" for tab in ISSUER_TABS]
NORTHBRIDGE = "Northbridge Synthetic Group"
KESTREL = "Kestrel Ridge Finco Inc"
TELECOMS = {"telecoms": ("Communications", "Telecommunications")}
BANDS = {"leverage": (5.5, 7.0), "cover": (2.5, 2.0)}
UNCLASSIFIED = {
    "l1": "Unclassified",
    "l2": None,
    "l3": None,
    "subGroup": None,
    "source": "none",
    "tab": None,
}
KESTREL_SECTOR = {
    "l1": "Communications",
    "l2": "Telecommunications",
    "l3": "Cable",
    "subGroup": "Broadband",
    "source": "tab mapping",
    "reason": None,
    "tab": "telecoms",  # the sheet title of Kestrel's matched rows (the book builder's sheet)
}


class Clock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


def _canonical(header: str) -> str:
    """The plan's canonical name of a workbook header: the unit and the space in a delta go."""
    return {"Size ($Mn)": "Size", "Bloomberg ID": "Bloomberg", "Ratings": "Rating"}.get(
        header, header.replace("Δ ", "Δ")
    )


def _desk(tmp_path: Path, clock: Clock, **build: Any) -> tuple[Any, Path]:
    """A desk that has read a built book once, at the clock's start."""
    from react_frontend.market import Options, RvDesk

    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    book = build_rv_book(folder / "book.xlsx", **build)
    desk = RvDesk(tmp_path / "root", clock)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return desk, book


def _snapshot(desk: Any, *, mapped: bool = True, alias: bool = True) -> Any:
    from deploy_workflow.rv_matching import Alias

    return replace(
        desk.snapshot(),
        mapping=dict(TELECOMS) if mapped else {},
        aliases=(Alias(NORTHBRIDGE, KESTREL),) if alias else (),
    )


def _identities() -> tuple[Any, ...]:
    from deploy_workflow.market_file import MarketIssuer

    return (MarketIssuer("id:northbridge", NORTHBRIDGE), MarketIssuer("id:kestrel", KESTREL))


def _reply(snapshot: Any, identities: Any = None) -> dict[str, Any]:
    from react_frontend.coverage_market import market_reply

    ratings = {
        "id:northbridge": [
            {"agency": "S&P", "scope": "issuer", "rating": "B+", "as_of": "2026-06-27"}
        ]
    }
    return market_reply(
        snapshot, BANDS, _identities() if identities is None else identities, ratings
    )


def _supplied(text: str, kind: str) -> dict[str, Any]:
    return {"text": text, "kind": kind}


def _by_tab(blocks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    assert len({block["tab"] for block in blocks}) == len(blocks)
    return {block["tab"]: block for block in blocks}


def _is_token(token: Any) -> bool:
    if token.get("missing") is True:
        return set(token) <= {"missing", "token"} and isinstance(token.get("token", ""), str)
    return set(token) == {"text", "kind"} and token["kind"] in ("text", "number", "date")


# --- 1 and 2. issuer_sectors ---------------------------------------------------------------------


def test_an_issuer_with_no_rv_book_row_is_unclassified(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    found = issuer_sectors(_snapshot(desk, alias=False), _identities())
    assert found["id:northbridge"] == {**UNCLASSIFIED, "reason": "no RV book row"}
    assert set(found) == {"id:northbridge", "id:kestrel"}


def test_the_alias_and_the_tab_mapping_give_the_issuer_its_sector(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    snapshot = _snapshot(desk)
    identities = (MarketIssuer("id:northbridge", NORTHBRIDGE),)  # alone: Kestrel is not given
    found = issuer_sectors(snapshot, identities)
    assert found["id:northbridge"] == KESTREL_SECTOR  # the alias makes it the Kestrel borrower
    assert issuer_sectors(snapshot, identities) == found  # a pure function of its inputs


def test_an_issuer_named_as_the_borrower_gets_the_sector_with_no_alias(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    found = issuer_sectors(_snapshot(desk, alias=False), (MarketIssuer("id:kestrel", KESTREL),))
    assert found["id:kestrel"] == KESTREL_SECTOR


def test_two_issuers_reaching_the_same_rows_each_match_two_issuers(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    found = issuer_sectors(_snapshot(desk), _identities())  # alias and name reach one borrower
    assert found == {
        "id:northbridge": {**UNCLASSIFIED, "reason": "matches two issuers"},
        "id:kestrel": {**UNCLASSIFIED, "reason": "matches two issuers"},
    }


def test_a_tab_without_a_mapping_leaves_the_issuer_unclassified_with_the_sub_sector(
    tmp_path: Path,
) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    identities = (MarketIssuer("id:kestrel", KESTREL),)
    found = issuer_sectors(_snapshot(desk, mapped=False), identities)["id:kestrel"]
    assert (found["l1"], found["l2"], found["source"]) == ("Unclassified", None, "none")
    assert (found["l3"], found["subGroup"]) == ("Cable", "Broadband")  # the rows' own words


def test_one_entry_per_identity_key(tmp_path: Path) -> None:
    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    identities = (
        MarketIssuer("id:kestrel", KESTREL),
        MarketIssuer("id:kestrel", "", cik="0000123456"),
    )
    found = issuer_sectors(_snapshot(desk), identities)
    assert list(found) == ["id:kestrel"]
    assert found["id:kestrel"] == KESTREL_SECTOR


def test_an_issuer_bound_by_stored_figis_gets_its_sector_after_its_name_changes(
    tmp_path: Path,
) -> None:
    import sqlite3

    from deploy_workflow.market_file import MarketIssuer
    from react_frontend.coverage_market import issuer_sectors

    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    desk.set_mapping([{"tab": "telecoms", "l1": "Communications", "l2": "Telecommunications"}])
    kestrel = (MarketIssuer("id:kestrel", KESTREL),)
    desk.admin_status(kestrel)  # binds Kestrel and stores its FIGIs
    renamed = build_rv_book(
        book.with_name("renamed.xlsx"),
        edits={
            "telecoms": {  # lines 17 and 18 keep their FIGIs and lose the name
                (15, "Borrower Name"): "Renamed Holdings Inc",
                (16, "Borrower Name"): "Renamed Holdings Inc",
            }
        },
    )
    renamed.replace(book)
    clock.advance(timedelta(minutes=60))
    desk.refresh_due()
    rows = desk.snapshot().book.tab("telecoms").rows
    assert rows[15].values["Borrower Name"].value == "Renamed Holdings Inc"

    def stored() -> tuple[Any, Any]:
        with sqlite3.connect(tmp_path / "root" / "_engine" / "market.sqlite") as conn:
            return (
                conn.execute("SELECT * FROM identifiers ORDER BY issuer, tab, line").fetchall(),
                conn.execute("SELECT * FROM name_inputs ORDER BY issuer").fetchall(),
            )

    stamp = "2026-12-01T12:00:00+00:00"
    before = stored()
    assert before == (
        [
            ("id:kestrel", "telecoms", 17, "SYN8256223", "SYN01884PBNZ", stamp),
            ("id:kestrel", "telecoms", 18, "SYN6321352", "SYN01XC2X70H", stamp),
        ],
        [("id:kestrel", '["kestrel ridge finco inc"]')],
    )
    found = issuer_sectors(desk.snapshot(), kestrel)["id:kestrel"]
    assert (found["l1"], found["l2"]) == ("Communications", "Telecommunications")
    assert (found["source"], found["reason"]) == ("tab mapping", None)
    assert stored() == before  # a read: nothing is written


def test_before_any_read_the_reason_is_no_rv_book_read(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors
    from react_frontend.market import Options, RvDesk

    book = build_rv_book(tmp_path / "never-read.xlsx")  # the path must exist to be configured
    desk = RvDesk(tmp_path / "root", Clock())
    desk.configure(Options(str(book), 60, True))  # enabled, never read
    snapshot = desk.snapshot()
    assert snapshot.read_at is None
    found = issuer_sectors(snapshot, _identities())
    for key in ("id:northbridge", "id:kestrel"):
        assert found[key] == {**UNCLASSIFIED, "reason": "no RV book read"}


def test_with_no_desk_every_issuer_is_unclassified_market_data_off() -> None:
    from react_frontend.coverage_market import issuer_sectors

    found = issuer_sectors(None, _identities())
    assert found == {key: {**UNCLASSIFIED, "reason": "market data off"} for key in found}
    assert set(found) == {"id:northbridge", "id:kestrel"}


# --- 3. The reply's new keys ---------------------------------------------------------------------


def test_the_reply_carries_the_sectors_and_keeps_its_existing_keys(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    snapshot = _snapshot(desk, alias=False)
    reply = _reply(snapshot)
    assert reply["sectors"] == issuer_sectors(snapshot, _identities())
    assert reply["sectors"]["id:northbridge"] == {**UNCLASSIFIED, "reason": "no RV book row"}
    assert {"readAt", "stale", "bands", "instruments", "issuers"} <= set(reply)
    assert {"sectors", "tabs", "sectorAverages", "indexStatistics"} <= set(reply)
    assert (reply["readAt"], reply["stale"]) == (START_TEXT, False)
    assert reply["bands"] == {"leverage": [5.5, 7.0], "cover": [2.5, 2.0]}
    assert isinstance(reply["instruments"], list)
    assert all(item["issuer"] != "id:northbridge" for item in reply["instruments"])
    assert set(reply["issuers"]) == {"id:northbridge", "id:kestrel"}
    rating = reply["issuers"]["id:northbridge"]
    assert (rating["composite"], rating["bucket"], rating["source"]) == (
        "B+",
        "B",
        "entered at run start",
    )


def test_tabs_lists_the_tabs_holding_rows_with_their_headers_as_written(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    tabs = _reply(_snapshot(desk))["tabs"]
    assert [tab["tab"] for tab in tabs] == ISSUER_TABS  # workbook order; no peer or average tab
    written = SCHEMA["layouts"]["issuers"]
    assert len(written) == 25
    for tab in tabs:
        assert set(tab) == {"tab", "readAt", "stale", "headers", "sector"}
        assert (tab["readAt"], tab["stale"]) == (START_TEXT, False)
        assert tab["headers"] == {_canonical(header): header for header in written}
        assert tab["sector"] == (
            {"l1": "Communications", "l2": "Telecommunications"}
            if tab["tab"] == "telecoms"
            else None
        )
    headers = tabs[0]["headers"]
    assert (headers["Size"], headers["Δ1D"], headers["Bloomberg"]) == (
        "Size ($Mn)",
        "Δ 1D",
        "Bloomberg ID",
    )


def test_a_header_change_marks_that_tab_stale_with_the_first_reads_time(tmp_path: Path) -> None:
    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    changed = build_rv_book(
        book.parent / "changed.xlsx", rename={"telecoms": {"Mid 3Y DM": "3Y DM"}}
    )
    shutil.copyfile(changed, book)
    clock.advance(timedelta(minutes=60))
    desk.refresh_due()
    reply = _reply(_snapshot(desk))
    assert reply["stale"] is False  # the file read fine; only a tab kept its rows
    by_tab = {tab["tab"]: tab for tab in reply["tabs"]}
    assert (by_tab["telecoms"]["stale"], by_tab["telecoms"]["readAt"]) == (True, START_TEXT)
    later = "2026-12-01T13:00:00+00:00"
    for name in ("entertainment", "it-services", "software"):
        assert (by_tab[name]["stale"], by_tab[name]["readAt"]) == (False, later)
    assert reply["readAt"] == later


def test_a_stale_file_marks_every_tab_stale(tmp_path: Path) -> None:
    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    book.write_bytes(b"these bytes are no workbook")
    clock.advance(timedelta(minutes=61))
    desk.refresh_due()
    reply = _reply(_snapshot(desk))
    assert reply["stale"] is True
    assert [tab["stale"] for tab in reply["tabs"]] == [True] * 4
    assert {tab["readAt"] for tab in reply["tabs"]} == {START_TEXT}


# --- 4. Index statistics and sector averages -----------------------------------------------------


def test_index_statistics_block_holds_four_rows_of_value_tokens(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    blocks = _reply(_snapshot(desk))["indexStatistics"]
    assert len(blocks) == 1
    block = blocks[0]
    assert set(block) == {"tab", "line", "columns", "headers", "missing", "rows"}
    assert (block["tab"], block["line"], block["missing"]) == ("index-statistics", 1, [])
    assert block["columns"] == [_canonical(name) for name in SCHEMA["index_columns"]]
    assert block["headers"] == {_canonical(name): name for name in SCHEMA["index_columns"]}
    assert block["headers"]["Market Value ($Bn)"] == "Market Value ($Bn)"  # as written, unit kept
    rows = block["rows"]
    assert [row["Index"]["text"].rpartition(": ")[2] for row in rows] == ["Ba", "Ba/B", "B", "Caa"]
    first = rows[0]
    assert first["Index"] == _supplied("Synthetic Leveraged Loan Index: Ba", "text")
    assert first["Index ID"] == _supplied("SYNIDX01", "text")
    assert first["Market Value ($Bn)"] == _supplied("342.7", "number")
    assert first["Avg Price"] == _supplied("99.17", "number")
    assert first["Δ1D"] == _supplied("-0.0625", "number")
    assert first["YTM"] == _supplied("5.9", "number")
    assert first["3Y DM"] == _supplied("240", "number")
    assert rows[1]["Δ1D"] == _supplied("0", "number")  # a supplied zero is zero
    assert rows[1]["Avg Price"] == _supplied("97.10", "number")  # exact, trailing zero kept
    for row in rows:
        assert set(row) == set(block["columns"])
        assert all(_is_token(token) for token in row.values())


def test_sector_averages_are_four_blocks_in_workbook_order(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    blocks = _reply(_snapshot(desk))["sectorAverages"]
    assert [block["tab"] for block in blocks] == AVERAGE_TABS
    columns = [_canonical(name) for name in SCHEMA["ratings_average_columns"]]
    for block in blocks:
        assert set(block) == {"tab", "line", "columns", "headers", "missing", "rows", "sector"}
        assert (block["line"], block["missing"], block["columns"]) == (1, [], columns)
        assert block["sector"] is None  # a tab of its own with no mapping
    software = _by_tab(blocks)["software-ratings-average"]
    assert software["headers"]["Size"] == "Size ($Mn)"
    assert software["headers"]["Δ1D"] == "Δ 1D"
    rows = software["rows"]
    assert [row["Rating"]["text"] for row in rows] == SCHEMA["ratings_average_buckets"]
    assert len(rows) == 9
    first = rows[0]
    assert first["Rating"] == _supplied("Ba2", "text")
    assert first["# Issuers"] == _supplied("4", "number")
    assert first["Size"] == _supplied("3090.25", "number")
    assert first["Maturity"] == _supplied("2030-08-05", "date")
    assert first["Mid 3Y DM"] == _supplied("178.5", "number")


def test_a_sector_average_block_carries_its_tabs_mapping(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock(), stack_block={"telecoms": ("telecoms-ratings-average", 1)})
    blocks = _reply(_snapshot(desk))["sectorAverages"]
    on_telecoms = [block for block in blocks if block["tab"] == "telecoms"]
    assert len(on_telecoms) == 1
    assert on_telecoms[0]["sector"] == {"l1": "Communications", "l2": "Telecommunications"}
    assert on_telecoms[0]["rows"][0]["Rating"] == _supplied("Ba2", "text")
    assert [block["sector"] for block in blocks if block["tab"] != "telecoms"] == [None] * 4


# --- 5. The value token: missing is never null, empty or zero ---------------------------------


def test_missing_cells_are_never_null_empty_or_zero(tmp_path: Path) -> None:
    desk, _ = _desk(
        tmp_path,
        Clock(),
        edits={
            "index-statistics": {
                (0, "Avg Price"): "#N/A N/A",
                (1, "YTM"): None,
                (0, "Δ 1D"): 0,
            },
            "software-ratings-average": {(0, "Bid"): "#N/A Field Not Applicable"},
        },
    )
    reply = _reply(_snapshot(desk))
    rows = reply["indexStatistics"][0]["rows"]
    assert rows[0]["Avg Price"] == {"missing": True, "token": "#N/A N/A"}
    assert rows[1]["YTM"] == {"missing": True}  # a blank cell has no token to show
    assert rows[0]["Δ1D"] == _supplied("0", "number")  # an edited zero stays a zero
    average = _by_tab(reply["sectorAverages"])["software-ratings-average"]["rows"]
    assert average[0]["Bid"] == {"missing": True, "token": "#N/A Field Not Applicable"}
    assert average[0]["Ask"] == _supplied("100.59", "number")  # the neighbour is untouched
    assert average[7]["Size"] == {"missing": True, "token": "-"}  # Caa3: no issuers, dashes
    assert average[7]["# Issuers"] == _supplied("0", "number")
    for block in (*reply["indexStatistics"], *reply["sectorAverages"]):
        for row in block["rows"]:
            for token in row.values():
                assert _is_token(token)
                assert ("text" in token) != token.get("missing", False)  # one form or the other


# --- 6. Nothing the reader must not see ---------------------------------------------------------


def test_the_reply_is_json_and_holds_no_path_unmatched_or_unit_of_its_own(tmp_path: Path) -> None:
    desk, book = _desk(tmp_path, Clock())
    for snapshot in (_snapshot(desk), _snapshot(desk, alias=False)):
        text = json.dumps(_reply(snapshot))
        assert str(book) not in text
        assert str(tmp_path) not in text
        assert book.name not in text
        assert "unmatched" not in text.lower()
    assert "Size ($Mn)" in csv_table("telecoms")[0]  # the unit lives in the header as written
    reply = _reply(_snapshot(desk))
    assert "unit" not in json.dumps([reply["tabs"], reply["indexStatistics"]]).lower()


# --- 7. The read-failure reason (C-D3-4; spec redo-redesign section 6.2) -------------------------
# A file that cannot be read keeps all last good data and records the error; the reply carries the
# path-free reason as `lastError` beside `readAt` and `stale`, so the pages can mark each value.


def _break_and_read(desk: Any, book: Path, clock: Clock) -> None:
    book.write_bytes(b"these bytes are no workbook")
    clock.advance(timedelta(minutes=61))
    desk.refresh_due()


def _last_good_values_stay(reply: dict[str, Any]) -> None:
    first = reply["indexStatistics"][0]["rows"][0]
    assert first["Avg Price"] == _supplied("99.17", "number")
    assert [tab["tab"] for tab in reply["tabs"]] == ISSUER_TABS
    assert [block["tab"] for block in reply["sectorAverages"]] == AVERAGE_TABS


def test_before_any_read_the_reply_has_no_last_error(tmp_path: Path) -> None:
    from react_frontend.market import Options, RvDesk

    book = build_rv_book(tmp_path / "never-read.xlsx")  # the path must exist to be configured
    desk = RvDesk(tmp_path / "root", Clock())
    desk.configure(Options(str(book), 60, True))  # enabled, but no read has run
    snapshot = desk.snapshot()
    assert snapshot.read_at is None
    reply = _reply(snapshot)
    assert reply["lastError"] is None
    assert reply["readAt"] is None


def test_after_a_good_read_the_reply_is_fresh_with_no_last_error(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    reply = _reply(_snapshot(desk))
    assert reply["lastError"] is None
    assert (reply["readAt"], reply["stale"]) == (START_TEXT, False)


def test_an_unreadable_file_keeps_the_last_good_data_and_gives_a_path_free_reason(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    _break_and_read(desk, book, clock)
    reply = _reply(_snapshot(desk))
    reason = reply["lastError"]
    assert isinstance(reason, str)
    assert reason.strip() != ""
    assert str(book) not in reason
    assert str(tmp_path) not in reason
    assert book.name not in reason
    assert book.parent.name not in reason
    assert reply["stale"] is True
    assert reply["readAt"] == START_TEXT  # the last good read's stamp
    assert [tab["stale"] for tab in reply["tabs"]] == [True] * 4
    assert {tab["readAt"] for tab in reply["tabs"]} == {START_TEXT}
    _last_good_values_stay(reply)  # visible, with the mark


def test_a_later_good_read_clears_the_reason_and_the_stale_mark(tmp_path: Path) -> None:
    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    _break_and_read(desk, book, clock)
    assert _reply(_snapshot(desk))["lastError"] is not None
    good = build_rv_book(book.parent / "good.xlsx")
    shutil.copyfile(good, book)
    clock.advance(timedelta(minutes=60))
    desk.refresh_due()
    reply = _reply(_snapshot(desk))
    assert reply["lastError"] is None
    assert reply["stale"] is False
    assert reply["readAt"] == "2026-12-01T14:01:00+00:00"
    _last_good_values_stay(reply)


def test_a_value_stale_by_age_alone_has_no_last_error(tmp_path: Path) -> None:
    clock = Clock()
    desk, _ = _desk(tmp_path, clock)
    clock.advance(timedelta(minutes=61))  # the interval passes; no read is attempted
    reply = _reply(_snapshot(desk))
    assert reply["lastError"] is None
    assert reply["stale"] is True
    assert reply["readAt"] == START_TEXT
    _last_good_values_stay(reply)


# --- 8. PC-Q4: S6's reply asks (instrument RV cells and tab; sector tab and source; contract) -----
# The instrument tests are marked `# T5b: needs instruments from RV rows`: red until T5b feeds
# instruments from the RV book. Expected values are plan section 5.2 items 3 and 9 and the fixtures.

BICS_L1 = "BICS_LEVEL_1_SECTOR_NAME"  # the two BICS headers as the book writes them
BICS_L2 = "BICS_LEVEL_2_INDUSTRY_GROUP_NAME"
KESTREL_ROWS = (15, 16)  # data-row indexes of telecoms lines 17 and 18


def _kestrel_instruments(reply: dict[str, Any]) -> dict[int, dict[str, Any]]:
    found = {item["line"]: item for item in reply["instruments"] if item["issuer"] == "id:kestrel"}
    assert set(found) == {17, 18}
    return found


def _with_figi_result(snapshot: Any, flags: tuple[str, ...]) -> Any:
    from deploy_workflow.openfigi_check import FigiResult

    result = FigiResult("SYN01884PBNZ", (KESTREL,), flags, "Other Name Inc", None, None, None)
    return replace(snapshot, checks={"SYN01884PBNZ": result})


# T5b: needs instruments from RV rows
def test_instruments_carry_their_tab_and_the_rv_cells_as_value_tokens(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    found = _kestrel_instruments(_reply(_snapshot(desk, alias=False)))
    written = SCHEMA["layouts"]["issuers"]
    for item in found.values():
        assert item["tab"] == "telecoms"
        assert {_canonical(header) for header in written} <= set(item["rv"])
        assert "Δ1M" in item["rv"]
        assert all(_is_token(token) for token in item["rv"].values())
    line17 = found[17]["rv"]
    assert line17["Bloomberg"] == _supplied("SYN8256223", "text")
    assert line17["FIGI"] == _supplied("SYN01884PBNZ", "text")
    assert line17["Size"] == _supplied("3925", "number")
    assert line17["Margin"] == _supplied("250", "number")
    assert line17["Maturity"] == _supplied("2027-11-07", "date")
    assert line17["Bid"] == _supplied("99.625", "number")
    assert line17["Ask"] == _supplied("100.375", "number")
    assert line17["Δ1D"] == _supplied("0.125", "number")
    assert line17["Δ1M"] == {"missing": True, "token": "#N/A N/A"}
    assert line17["Mid YTM"] == _supplied("6.5", "number")
    assert line17["Mid 3Y DM"] == _supplied("252", "number")
    line18 = found[18]["rv"]
    assert line18["Δ1D"] == {"text": "0", "kind": "number"}
    assert line18["Maturity"] == _supplied("2033-01-28", "date")
    assert line18["Mid 3Y DM"] == _supplied("270", "number")


# T5b: needs instruments from RV rows
def test_an_instruments_figi_is_its_stored_flags_or_null_when_not_checked(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    snapshot = _snapshot(desk, alias=False)
    flagged = _kestrel_instruments(_reply(_with_figi_result(snapshot, ("name differs",))))
    assert flagged[17]["figi"] == {"flags": ["name differs"], "failure": None}
    assert flagged[18]["figi"] is None  # another FIGI, no stored result
    assert _kestrel_instruments(_reply(snapshot))[17]["figi"] is None  # no result at all


# --- 9. The sector entry's `tab`, and its `source` word ------------------------------------------


def test_a_matched_issuers_sector_entry_names_the_tab_of_its_rows(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    snapshot = _snapshot(desk, alias=False)
    found = issuer_sectors(snapshot, _identities())
    assert found["id:kestrel"]["tab"] == "telecoms"
    assert found["id:northbridge"]["tab"] is None  # no rows
    assert _reply(snapshot)["sectors"] == found


def test_an_issuer_with_no_sector_mapping_still_names_its_tab(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    desk, _ = _desk(tmp_path, Clock())
    found = issuer_sectors(_snapshot(desk, mapped=False, alias=False), _identities())["id:kestrel"]
    assert (found["source"], found["tab"]) == ("none", "telecoms")  # rows found, no sector


def test_rows_on_two_tabs_with_one_sector_give_no_tab(tmp_path: Path) -> None:
    from react_frontend.coverage_market import issuer_sectors

    # Software lines 2 and 3 are re-named onto Kestrel; both tabs map to the same L1 and L2.
    edits = {"software": {(0, "Borrower Name"): KESTREL, (1, "Borrower Name"): KESTREL}}
    desk, _ = _desk(tmp_path, Clock(), edits=edits)
    snapshot = _snapshot(desk, alias=False)
    snapshot = replace(snapshot, mapping={**TELECOMS, "software": TELECOMS["telecoms"]})
    found = issuer_sectors(snapshot, _identities())["id:kestrel"]
    assert (found["l1"], found["l2"], found["source"]) == (
        "Communications",
        "Telecommunications",
        "tab mapping",
    )
    assert found["reason"] is None
    assert found["tab"] is None  # coordinator ruling: rows on two tabs, so no one tab
    assert _reply(snapshot)["sectors"]["id:kestrel"] == found


def test_rows_on_two_tabs_with_different_sectors_are_unclassified_with_no_tab(
    tmp_path: Path,
) -> None:
    from react_frontend.coverage_market import issuer_sectors

    edits = {"software": {(0, "Borrower Name"): KESTREL}}
    desk, _ = _desk(tmp_path, Clock(), edits=edits)
    snapshot = replace(
        _snapshot(desk, alias=False),
        mapping={**TELECOMS, "software": ("Technology", "Software & Tech Services")},
    )
    found = issuer_sectors(snapshot, _identities())["id:kestrel"]
    assert found == {
        "l1": "Unclassified",
        "l2": None,
        "l3": None,
        "subGroup": None,
        "source": "none",
        "reason": "sectors differ",
        "tab": None,
    }


def test_the_bics_columns_give_the_sector_with_source_bics_ahead_of_the_mapping(
    tmp_path: Path,
) -> None:
    from react_frontend.coverage_market import issuer_sectors

    # Kestrel's two rows carry BICS L1/L2 that differ from the telecoms mapping; the BICS pair wins.
    extra = {
        "telecoms": {
            BICS_L1: dict.fromkeys(KESTREL_ROWS, "Communications"),
            BICS_L2: dict.fromkeys(KESTREL_ROWS, "Media"),
        }
    }
    desk, _ = _desk(tmp_path, Clock(), extra_columns=extra)
    snapshot = _snapshot(desk, alias=False)
    found = issuer_sectors(snapshot, _identities())["id:kestrel"]
    assert (found["l1"], found["l2"], found["source"]) == ("Communications", "Media", "bics")
    assert (found["l3"], found["subGroup"], found["reason"]) == ("Cable", "Broadband", None)
    assert found["tab"] == "telecoms"
    unmapped = issuer_sectors(replace(snapshot, mapping={}), _identities())["id:kestrel"]
    assert (unmapped["l1"], unmapped["l2"], unmapped["source"]) == (
        "Communications",
        "Media",
        "bics",
    )  # no mapping needed when the rows carry the pair


# --- 10. Reply contract: one read, one stale mark (the file-level one) ---------------------------


def test_no_block_carries_its_own_stale_or_read_time(tmp_path: Path) -> None:
    desk, _ = _desk(tmp_path, Clock())
    reply = _reply(_snapshot(desk))
    blocks = [*reply["sectorAverages"], *reply["indexStatistics"]]
    assert blocks
    for block in blocks:
        assert "stale" not in block
        assert "readAt" not in block


def test_after_an_unreadable_read_the_blocks_are_the_last_good_reads_and_the_file_is_stale(
    tmp_path: Path,
) -> None:
    clock = Clock()
    desk, book = _desk(tmp_path, clock)
    good = _reply(_snapshot(desk))
    _break_and_read(desk, book, clock)
    after = _reply(_snapshot(desk))
    assert after["stale"] is True  # the one stale mark of the blocks
    assert after["lastError"] is not None
    assert after["sectorAverages"] == good["sectorAverages"]
    assert after["indexStatistics"] == good["indexStatistics"]
    assert after["sectorAverages"]
    for block in (*after["sectorAverages"], *after["indexStatistics"]):
        assert "stale" not in block
        assert "readAt" not in block

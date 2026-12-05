"""SEC filings at run start, the lookups (`run_start.public_sources`): whether filings can be
fetched here, the registrant, its filings by the as-of date and the default selection; ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rules 3 to 6. Helpers and fixtures:
tests/public_filings_fixtures.py. Every expected value is written by hand from the retained
Caesars filing list: its 10-K of 2026-02-17 is 0001590895-26-000011, its later 10-Qs 26-000016,
26-000028 and 26-000033, its later 8-Ks with item 2.02 26-000015, 26-000027 and 26-000032 (the one
of 2026-02-17, 26-000010, is filed the day of the 10-K, not after it).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, timedelta

import pytest
from public_filings_fixtures import (
    CIK,
    CONTACT,
    Q3_RESULTS,
    SUBMISSIONS_PATH,
    TEN_K,
    Box,
    Reply,
    Sec,
    get,
    ok,
    set_contact,
)

from deploy_workflow.run_start import public_sources, service
from deploy_workflow.signal import fetch as signal_fetch
from deploy_workflow.signal import filings

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]


def test_status_says_why_filings_cannot_be_fetched_without_a_desk_or_a_contact(box, offline):
    box_without = Box(box.scheduler, box.standing, None, box.sec, box.pace)
    assert get(box_without, "status").json() == {
        "available": False,
        "message": public_sources.NOT_HOSTED,
    }
    assert get(box_without, "search", q="CZR").json() == {"error": public_sources.NOT_HOSTED}
    set_contact(box.public.root, None)  # type: ignore[union-attr]
    assert get(box, "status").json() == {"available": False, "message": public_sources.NO_CONTACT}
    assert get(box, "search", q="CZR").json() == {"error": public_sources.NO_CONTACT}
    assert box.sec.requests == []
    set_contact(box.public.root, CONTACT)  # type: ignore[union-attr]
    assert get(box, "status").json() == {"available": True, "message": filings.WITH_CONTACT}
    assert box.sec.requests == []


def test_every_public_filings_route_is_for_a_preparer():
    assert service.requires_preparer("GET", "/api/public-filings/status")
    assert service.requires_preparer("GET", "/api/public-filings/search")
    assert service.requires_preparer("GET", "/api/public-filings/filings")
    assert service.requires_preparer("GET", "/api/public-filings/documents")
    assert service.requires_preparer("POST", "/api/submissions/" + "a" * 32 + "/public-filings")
    assert not service.requires_preparer("POST", "/api/public-filings/search")


def test_a_ticker_finds_its_registrant_first_then_names_that_hold_it(box, offline):
    got = get(box, "search", q="czr")
    assert got.status == 200
    assert got.json() == {
        "matches": [
            {"cik": CIK, "ticker": "CZR", "name": "Caesars Entertainment, Inc."},
            {"cik": "0000858339", "ticker": "CZRX", "name": "Example Czr Holdings"},
        ]
    }
    caesars = get(box, "search", q="caesars").json()["matches"]
    assert [match["ticker"] for match in caesars] == ["CZR", "ACME"]
    # The company list is kept: the second search asked the SEC nothing.
    assert box.sec.paths() == ["/files/company_tickers.json"]
    [(host, _, headers)] = box.sec.requests
    assert (host, headers["User-Agent"]) == ("www.sec.gov", CONTACT)


def test_a_registrant_number_is_answered_from_its_own_filing_list(box, offline):
    got = get(box, "search", q="1590895")
    assert got.json() == {
        "matches": [{"cik": CIK, "ticker": "CZR", "name": "Caesars Entertainment, Inc."}]
    }
    [(host, path, headers)] = box.sec.requests
    assert (host, path, headers["User-Agent"]) == ("data.sec.gov", SUBMISSIONS_PATH, CONTACT)


@pytest.mark.parametrize("query", ["", " ", "x" * 101])
def test_an_empty_or_long_search_is_refused_before_the_sec_is_asked(box, offline, query):
    assert get(box, "search", q=query).status == 400
    assert box.sec.requests == []


def test_the_default_selection_is_the_annual_report_and_the_later_quarters_and_releases(box):
    got = get(box, "filings", cik="1590895", as_of="2026-11-30").json()
    chosen = {row["accession"] for row in got["rows"] if row["preselected"]}
    assert chosen == {
        TEN_K,
        "0001590895-26-000016",
        "0001590895-26-000028",
        "0001590895-26-000033",
        "0001590895-26-000015",
        "0001590895-26-000027",
        Q3_RESULTS,
    }
    assert (got["cik"], got["name"], got["tickers"]) == (
        CIK,
        "Caesars Entertainment, Inc.",
        ["CZR"],
    )
    assert (got["later"], len(got["rows"]), got["more"]) == (0, 120, 134)
    first = got["rows"][0]
    assert first == {
        "accession": "0001590895-26-000033",
        "form": "10-Q",
        "filed": "2026-10-27",
        "period": "2026-09-30",
        "items": [],
        "document": "czr-20260930.htm",
        "description": "10-Q",
        "release": False,
        "agreements": True,
        "preselected": True,
    }
    by_number = {row["accession"]: row for row in got["rows"]}
    assert by_number[Q3_RESULTS]["release"] and by_number[Q3_RESULTS]["items"] == ["2.02", "9.01"]
    assert not by_number["0001590895-26-000010"]["preselected"]  # filed the day of the 10-K
    assert by_number["0001193125-26-242995"]["agreements"]  # 8-K with item 1.01
    assert not by_number["0001193125-26-398606"]["agreements"]  # 8-K with item 5.07 only


def test_an_as_of_date_before_a_filing_hides_it_and_moves_the_selection(box):
    got = get(box, "filings", cik="1590895", as_of="2026-02-16").json()
    accessions = {row["accession"] for row in got["rows"]}
    assert TEN_K not in accessions and "0001590895-26-000010" not in accessions
    assert got["later"] == 14
    chosen = {row["accession"] for row in got["rows"] if row["preselected"]}
    assert chosen == {
        "0001590895-25-000068",
        "0001590895-25-000110",
        "0001590895-25-000126",
        "0001590895-25-000130",
        "0001590895-25-000108",
        "0001590895-25-000125",
        "0001590895-25-000129",
    }
    mid_year = get(box, "filings", cik="1590895", as_of="2026-06-30").json()
    assert mid_year["later"] == 8
    assert {row["accession"] for row in mid_year["rows"] if row["preselected"]} == {
        TEN_K,
        "0001590895-26-000016",
        "0001590895-26-000015",
    }
    # One filing list for all three dates: it is kept.
    assert box.sec.paths() == [SUBMISSIONS_PATH]


@pytest.mark.parametrize(
    ("query", "refusal"),
    [
        ({"cik": "1590895"}, "the request needs exactly one as_of"),
        ({"cik": "1590895", "as_of": "30/11/2026"}, "Set the as-of date first"),
        ({"cik": "15908951234", "as_of": "2026-11-30"}, "a registrant number is 1 to 10 digits"),
        ({"cik": "../x", "as_of": "2026-11-30"}, "a registrant number is 1 to 10 digits"),
    ],
)
def test_a_bad_registrant_number_or_date_is_refused_before_the_sec_is_asked(
    box, offline, query, refusal
):
    got = get(box, "filings", **query)
    assert got.status == 400 and got.json()["error"].startswith(refusal)
    assert box.sec.requests == []


def test_the_declared_contact_goes_to_its_own_host_only():
    sec = Sec()
    sec.table[("www.sec.gov", "/a.htm")] = lambda: Reply(
        302, b"", {"Location": "https://data.sec.gov/a.htm"}
    )
    sec.table[("data.sec.gov", "/a.htm")] = ok(b"<p>a</p>", "text/html")
    got = signal_fetch.fetch_document(
        "https://www.sec.gov/a.htm",
        signal_fetch.Rules(what="document"),
        resolve=sec.resolve,
        wiring=signal_fetch.Wiring(sec, lambda: 1000.0),
        declared=signal_fetch.Declared("www.sec.gov", CONTACT),
    )
    assert got.body == b"<p>a</p>"
    agents = [(host, headers["User-Agent"]) for host, _, headers in sec.requests]
    assert agents == [("www.sec.gov", CONTACT), ("data.sec.gov", signal_fetch.USER_AGENT)]
    with pytest.raises(signal_fetch.FetchRefused, match="declared contact"):
        signal_fetch.fetch_document(
            "https://www.sec.gov/a.htm",
            signal_fetch.Rules(),
            resolve=sec.resolve,
            wiring=signal_fetch.Wiring(sec, lambda: 1000.0),
            declared=signal_fetch.Declared("www.sec.gov", "line\nbreak"),
        )


def test_a_registrant_with_several_tickers_is_one_match():
    rows = [
        ("0001652044", "GOOGL", "Alphabet Inc."),
        ("0001652044", "GOOG", "Alphabet Inc."),
        ("0000000002", "ALPH", "Alphabet Example"),
    ]
    # By name: each registrant once, its tickers (share classes) in the list's order.
    assert public_sources._matches(rows, "alphabet") == [
        {"cik": "0001652044", "ticker": "GOOGL, GOOG", "name": "Alphabet Inc."},
        {"cik": "0000000002", "ticker": "ALPH", "name": "Alphabet Example"},
    ]
    # An exact ticker comes first; the registrant is still listed once.
    assert public_sources._matches(rows, "goog") == [
        {"cik": "0001652044", "ticker": "GOOG", "name": "Alphabet Inc."}
    ]


def test_item_codes_are_read_whatever_their_spacing():
    row = {
        "accessionNumber": Q3_RESULTS,
        "form": "8-K",
        "filingDate": "2026-10-27",
        "reportDate": "2026-10-27",
        "items": "9.01, 2.02",
        "primaryDocument": "czr-20261027.htm",
        "primaryDocDescription": "8-K",
    }
    filing = public_sources._filing(row)
    assert filing is not None and filing.items == ("9.01", "2.02")
    assert public_sources._is_results(filing)


def test_the_latest_annual_report_anchors_the_selection_even_when_it_cannot_be_fetched():
    """Rule 6 (adversarial re-review N1): the latest annual report anchors the default selection.
    One whose document is not a plain file name is not ticked itself, but an older annual report
    and the quarters before the latest one are not ticked in its place; a quarter after it is."""
    latest = public_sources.Filing(TEN_K, "10-K", "2026-02-17", "2025-12-31", (), "", "10-K")
    quarter = public_sources.Filing(
        "0001590895-26-000016", "10-Q", "2026-04-28", "2026-03-31", (), "czr-20260331.htm", "10-Q"
    )
    stale = public_sources.Filing(
        "0001590895-25-000126", "10-Q", "2025-10-28", "2025-09-30", (), "czr-20250930.htm", "10-Q"
    )
    older = public_sources.Filing(
        "0001590895-25-000068", "10-K", "2025-02-25", "2024-12-31", (), "czr-20241231.htm", "10-K"
    )
    assert public_sources._preselected([quarter, latest, stale, older]) == {quarter.accession}
    assert public_sources._preselected([latest, stale, older]) == set()


def test_a_desk_takes_a_few_sec_requests_at_once_and_refuses_the_next(box):
    desk = box.public
    assert desk is not None
    held = [desk.slots.acquire(blocking=False) for _ in range(public_sources.SLOTS)]
    try:
        assert all(held)
        got = get(box, "search", q="CZR")
        assert got.json() == {"error": public_sources.BUSY}
        assert box.sec.requests == []
    finally:
        for _ in held:
            desk.slots.release()
    assert get(box, "search", q="CZR").status == 200


def test_a_store_signal_holds_locked_is_said_not_a_failure(box, monkeypatch):
    def locked(*args: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(filings, "claim_slot", locked)
    got = get(box, "search", q="CZR")
    assert (got.status, got.json()) == (400, {"error": public_sources.NO_STORE})


def test_the_cache_holds_a_bounded_number_of_bytes(box, monkeypatch):
    desk = box.public
    assert desk is not None
    monkeypatch.setattr(public_sources, "CACHE_BYTES", 10)
    desk.keep("a", b"12345")
    desk.keep("b", b"123456")
    assert desk.cached("a") is None and desk.cached("b") == b"123456"
    desk.keep("c", b"x" * 11)
    assert desk.cached("c") is None and desk.cached("b") == b"123456"


def test_a_kept_older_annual_report_takes_a_row_and_the_count_says_so(box, offline):
    # SYNTHETIC: one 20-F, then 120 reports on Form 6-K, each filed on a later day of 2026.
    first = date(2026, 3, 2)
    numbers = [f"0000000001-26-{n:06d}" for n in range(1, 122)]
    recent = {
        "accessionNumber": numbers,
        "form": ["20-F", *["6-K"] * 120],
        "filingDate": [(first + timedelta(days=n)).isoformat() for n in range(121)],
        "reportDate": [""] * 121,
        "items": [""] * 121,
        "primaryDocument": ["a.htm"] * 121,
        "primaryDocDescription": [""] * 121,
    }
    doc = {"name": "Synthetic plc", "tickers": [], "filings": {"recent": recent}}
    box.sec.table[("data.sec.gov", SUBMISSIONS_PATH)] = ok(
        json.dumps(doc).encode(), "application/json"
    )
    got = get(box, "filings", cik=CIK, as_of="2026-11-30").json()
    # Newest first: the newest 119 reports on Form 6-K, then the 20-F; the oldest 6-K is left out.
    assert [row["accession"] for row in got["rows"]] == [*numbers[:1:-1], numbers[0]]
    assert (got["more"], got["kept_older"]) == (1, 1)

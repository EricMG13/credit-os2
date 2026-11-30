"""SEC filings at run start, the lookups (`run_start.public_sources`): whether filings can be
fetched here, the registrant, its filings by the as-of date and the default selection; ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rules 3 to 6. Helpers and fixtures:
tests/public_filings_fixtures.py. Every expected value is written by hand from the retained
Caesars filing list: its 10-K of 2026-02-17 is 0001590895-26-000011, its later 10-Qs 26-000016,
26-000028 and 26-000033, its later 8-Ks with item 2.02 26-000015, 26-000027 and 26-000032 (the one
of 2026-02-17, 26-000010, is filed the day of the 10-K, not after it).
"""

from __future__ import annotations

import sqlite3

import pytest
from public_filings_fixtures import (
    CIK,
    CONTACT,
    SUBMISSIONS_PATH,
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

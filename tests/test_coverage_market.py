"""R15 market reply: answer keys are copied by hand from the brief, not derived from code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from deploy_workflow.market_file import MarketIssuer, read_market_file
from react_frontend import coverage_market as cm
from react_frontend.market import DEFAULT_BANDS, Snapshot

FIXTURE = Path(__file__).parent / "fixtures" / "coverage" / "m3-synthetic-market.csv"
READ_AT = "2026-12-01T12:00:00+00:00"
IDENTITIES = (
    MarketIssuer("northbridge", "Northbridge Synthetic Group"),
    MarketIssuer("amc-ent", "AMC ENTERTAINMENT HOLDINGS, INC."),
    MarketIssuer("aap", "ADVANCE AUTO PARTS INC", ticker="AAP"),
    MarketIssuer("amcx", "AMC Global Media Inc.", ticker="AMCX"),
    MarketIssuer("thor", "Thor Industries Inc", ticker="THO"),
    MarketIssuer("viasat", "VIASAT INC", ticker="VSAT"),
    MarketIssuer("transdigm-a", "TransDigm Group Incorporated"),
    MarketIssuer("transdigm-b", "TransDigm Group Incorporated"),
)
RUN_START = {
    "northbridge": [
        {
            "agency": "Moody's",
            "scope": "issuer",
            "rating": "B1",
            "outlook": "Negative",
            "as_of": "2025-02-28",
        }
    ]
}


@pytest.fixture(scope="module")
def reply() -> dict:
    snap = Snapshot(READ_AT, False, read_market_file(FIXTURE))
    return cm.market_reply(snap, dict(DEFAULT_BANDS), IDENTITIES, RUN_START)


def _by_name(reply: dict, text: str) -> dict:
    (found,) = [i for i in reply["instruments"] if text in i["instrument"]]
    return found


def test_seven_matched_instruments_and_none_unmatched(reply: dict) -> None:
    assert len(reply["instruments"]) == 7
    text = json.dumps(reply)
    assert "unmatched" not in text.casefold()
    assert "TransDigm" not in text and "M3UNLISTED" not in text
    assert {i["issuer"] for i in reply["instruments"]}.isdisjoint({"transdigm-a", "transdigm-b"})


@pytest.mark.parametrize("name", ["Northbridge", "AMC Entertainment", "Advance Auto loan"])
def test_three_instruments_are_three_to_five_years_bucket_b(reply: dict, name: str) -> None:
    item = _by_name(reply, name)
    assert item["tenor"] == "3 to 5 years"
    assert item["compositeBucket"] == "B"


def test_amc_global_composite_bb(reply: dict) -> None:
    item = _by_name(reply, "AMC Global")
    assert item["composite"] == "BB" and item["compositeBucket"] == "BB"
    assert [a["rating"] for a in item["ratings"]] == ["Ba2", "BB-", "BB"]
    assert item["ratings"][0]["date"] == "2026-11-30"


def test_thor_caa1_is_ccc_plus(reply: dict) -> None:
    assert _by_name(reply, "Thor")["composite"] == "CCC+"


def test_viasat_zero_is_text_and_empty_spread_missing(reply: dict) -> None:
    item = _by_name(reply, "Viasat")
    assert item["dm"] == {"text": "0", "unit": "bps"}
    assert item["spread"] == {"missing": True, "unit": "bps"}
    assert item["composite"] == "NR"


def test_eur_row_keeps_currency(reply: dict) -> None:
    assert _by_name(reply, "EUR")["currency"] == "EUR"


def test_yield_as_written_with_unit(reply: dict) -> None:
    item = _by_name(reply, "Northbridge")
    assert item["yield"] == {"text": "5.40%", "unit": "%"}
    assert item["dm"] == {"text": "140", "unit": "bps"}


def test_issuer_rating_market_northbridge_is_b(reply: dict) -> None:
    rating = reply["issuers"]["northbridge"]
    assert (rating["composite"], rating["bucket"], rating["source"]) == ("B", "B", "market")
    assert rating["instrument"] == "Synthetic Northbridge loan 2030"


def test_issuer_rating_run_start_fallback() -> None:
    snap = Snapshot(READ_AT, False, ())
    out = cm.market_reply(snap, {}, IDENTITIES, RUN_START)
    rating = out["issuers"]["northbridge"]
    assert (rating["composite"], rating["bucket"]) == ("B+", "B")
    assert rating["source"] == "entered at run start"
    assert rating["agencies"] == [{"agency": "Moody's", "rating": "B1", "date": "2025-02-28"}]
    assert out["issuers"]["viasat"]["composite"] == "NR"
    assert out["issuers"]["viasat"]["source"] is None


def test_most_senior_instrument_wins(reply: dict) -> None:
    # Thor has only a 2L; Viasat only unsecured with no rating: ViaSat has no rated instrument.
    assert reply["issuers"]["thor"]["composite"] == "CCC+"
    assert reply["issuers"]["viasat"]["composite"] == "NR"


def test_unmapped_symbol_is_left_out_with_reason() -> None:
    from deploy_workflow.market_file import MarketRow

    row = MarketRow(
        2,
        {
            "issuer": "Northbridge Synthetic Group",
            "instrument": "x",
            "moodys": "WR",
            "moodys_date": "",
            "sp": "B",
            "sp_date": "2026-01-01",
        },
    )
    out = cm.market_reply(Snapshot(READ_AT, False, (row,)), {}, IDENTITIES, {})
    item = out["instruments"][0]
    assert item["composite"] == "B"
    assert item["unmapped"] == [{"agency": "Moody's", "rating": "WR", "reason": "not on the scale"}]
    assert item["maturity"]["reason"] == "maturity not stated"
    assert item["tenor"] is None


def test_bands_sent_and_no_path_in_reply(reply: dict) -> None:
    assert reply["bands"]["leverage"] == [5.5, 7.0]
    assert reply["readAt"] == READ_AT and reply["stale"] is False
    text = json.dumps(reply)
    assert str(FIXTURE) not in text
    assert str(FIXTURE.parent) not in text
    assert "m3-synthetic" not in text


@pytest.mark.parametrize(
    ("maturity", "expected"),
    [
        ("2029-11-30", "under 3 years"),
        ("2029-12-01", "3 to 5 years"),
        ("2031-12-01", "3 to 5 years"),
        ("2031-12-02", "over 5 years"),
    ],
)
def test_tenor_boundaries(maturity: str, expected: str) -> None:
    assert cm.tenor(maturity, READ_AT) == (expected, None)


def test_tenor_boundary_past_the_last_representable_date() -> None:
    # Hand reasoning: read 9998-06-30 + 3 years is 10001-06-30, past 9999-12-31, so no date can
    # be on or after that boundary; the maturity 9999-12-31 is before it: "under 3 years".
    assert cm.tenor("9999-12-31", "9998-06-30") == ("under 3 years", None)
    # Read 9997-06-30: +3 years is 10000-06-30 (overflow) as well, so again under 3 years.
    assert cm.tenor("9999-12-31", "9997-06-30") == ("under 3 years", None)
    # Read 9995-06-30: +3 years is 9998-06-30 (fits), +5 years overflows; 9999-12-31 is after
    # the 3-year boundary and before the unreachable 5-year one: "3 to 5 years".
    assert cm.tenor("9999-12-31", "9995-06-30") == ("3 to 5 years", None)


@pytest.mark.parametrize("bad", ["soon", "2030-13-40", "2030/06/30"])
def test_tenor_unparseable(bad: str) -> None:
    assert cm.tenor(bad, READ_AT) == (None, "maturity not read")  # R15-25: written, unreadable


def test_tenor_empty_is_not_stated() -> None:
    assert cm.tenor("", READ_AT) == (None, "maturity not stated")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ([("Moody's", "Ba2"), ("S&P", "BB-"), ("Fitch", "BB")], "BB"),
        ([("Moody's", "B1"), ("S&P", "B")], "B"),
        ([("Moody's", "Caa1")], "CCC+"),
        ([], "NR"),
    ],
)
def test_composite_key(given: list[tuple[str, str]], expected: str) -> None:
    assert cm.composite(given) == expected


_SYMBOLS = st.sampled_from(["AAA", "AA", "A", "BBB", "BB+", "BB", "B+", "B", "B-", "CCC+", "CC"])


@given(st.lists(_SYMBOLS, min_size=1, max_size=3))
def test_composite_property(symbols: list[str]) -> None:
    agencies = ["S&P", "Fitch", "S&P"][: len(symbols)]
    out = cm.composite(list(zip(agencies, symbols, strict=True)))
    order = list(cm.COMBINED_SCALE["S&P"])
    ranks = sorted(order.index(s) for s in symbols)
    want = ranks[1] if len(ranks) == 3 else ranks[-1]
    assert order.index(out) == want


@example(read=__import__("datetime").date(9998, 6, 30), days=0)
@given(st.dates(min_value=__import__("datetime").date(2000, 1, 1)), st.integers(-4000, 4000))
def test_tenor_property(read, days: int) -> None:
    import datetime

    try:
        due = read + datetime.timedelta(days=days)
    except OverflowError:
        return
    bucket, _ = cm.tenor(due.isoformat(), read.isoformat())
    three, five = cm._add_years(read, 3), cm._add_years(read, 5)
    # None: the boundary is past 9999-12-31, so every representable date is before it.
    if three is None or due < three:
        want = "under 3 years"
    else:
        want = "3 to 5 years" if five is None or due <= five else "over 5 years"
    assert bucket == want


@pytest.mark.parametrize(
    ("symbol", "want"),
    [
        ("AA", "BBB and above"),
        ("BBB-", "BBB and above"),
        ("BB+", "BB"),
        ("B-", "B"),
        ("CCC+", "CCC and below"),
        ("SD", "CCC and below"),
        ("NR", "NR"),
    ],
)
def test_bucket_edges(symbol: str, want: str) -> None:
    assert cm.bucket(symbol) == want  # R15-23 hand keys


def _one(row: dict[str, str]) -> dict:
    from deploy_workflow.market_file import MarketRow

    base = {"issuer": "Northbridge Synthetic Group", "instrument": "x", "size": "100"}
    snap = Snapshot(READ_AT, False, (MarketRow(2, {**base, **row}),))
    return cm.market_reply(snap, {}, IDENTITIES, {})


@pytest.mark.parametrize(
    ("text", "tenor", "reason"),
    [
        ("30/06/2030", "3 to 5 years", None),
        ("06/30/2030", "3 to 5 years", None),
        ("05/03/2030", None, "maturity not read"),
        ("", None, "maturity not stated"),
        ("perpetual", None, "maturity not read"),
    ],
)
def test_written_maturity_formats(text: str, tenor: str | None, reason: str | None) -> None:
    item = _one({"maturity": text})["instruments"][0]  # read 2026-12-01
    assert item["tenor"] == tenor
    assert item["maturity"].get("reason") == reason


def test_seniority_words_rank_and_the_written_text_stays() -> None:
    from deploy_workflow.market_file import MarketRow

    def rated(line: int, words: str, size: str, rating: str) -> MarketRow:
        return MarketRow(
            line,
            {
                "issuer": "Northbridge Synthetic Group",
                "instrument": words,
                "seniority": words,
                "size": size,
                "sp": rating,
            },
        )

    rows = (
        rated(2, "Sr Unsecured", "800", "CCC+"),
        rated(3, "First Lien", "300", "B"),
    )
    out = cm.market_reply(Snapshot(READ_AT, False, rows), {}, IDENTITIES, {})
    assert out["issuers"]["northbridge"]["instrument"] == "First Lien"
    assert [i["seniority"] for i in out["instruments"]] == ["Sr Unsecured", "First Lien"]
    for words, rank in [
        ("1st lien", 0),
        ("2ND LIEN", 1),
        ("Senior Secured", 2),
        ("sr unsecured", 3),
    ]:
        assert cm.seniority_rank(words) == rank
    assert cm.seniority_rank("Subordinated") == cm.seniority_rank("") == 4


def test_watch_marker_is_read_off_the_symbol() -> None:
    agencies, unmapped, combined = cm._mapped(
        [("Moody's", "B1 *-", None), ("S&P", "B", None), ("Fitch", "B+", None)]
    )
    assert combined == "B+"  # R15-27 hand key
    assert agencies[0]["watch"] == "*-" and "watch" not in agencies[1]
    assert unmapped == []
    for written in ("(P)B2", "WR", "NR", "B1u"):
        _, left, got = cm._mapped([("Moody's", written, None)])
        assert got == "NR" and left[0]["reason"] == "not on the scale"
    assert cm._mapped([("S&P", "B *", None)])[1] == []
    assert cm._mapped([("S&P", "B *+", None)])[2] == "B"

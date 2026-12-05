"""R15 market reply: answer keys are copied by hand from the brief, not derived from code.

G-21 and G-22 (S4 cut-over, T5b): the instruments now come from RV book rows, so the flat-file
tests are re-keyed on a built RV workbook (`tests/rv_book_workbook.build_rv_book`) or removed
where the flat file's field is gone (currency, Fitch, rating dates, `5.40%`). The pure-function
tests (tenor, composite, bucket, `_mapped`) are untouched."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from rv_book_workbook import Num, build_rv_book

from deploy_workflow.market_file import MarketIssuer
from react_frontend import coverage_market as cm
from react_frontend.market import DEFAULT_BANDS, Desk, Options, Snapshot

READ_AT = "2026-12-01T12:00:00+00:00"
NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
KESTREL = "Kestrel Ridge Finco Inc"  # telecoms lines 17 and 18 of the built RV book
IDENTITIES = (
    MarketIssuer("northbridge", "Northbridge Synthetic Group"),
    MarketIssuer("kestrel", KESTREL),
    MarketIssuer("viasat", "VIASAT INC", ticker="VSAT"),
)
LINE_17, LINE_18 = 15, 16  # data-row indexes of telecoms lines 17 and 18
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


def _built(tmp_path: Path, **edits: dict[tuple[int, str], Any]) -> tuple[Snapshot, Path]:
    """G-21: the snapshot of a desk that read a built RV workbook (the flat fixture is gone)."""
    folder = tmp_path / "books"
    folder.mkdir(exist_ok=True)
    book = build_rv_book(folder / "book.xlsx", edits=edits or None)
    desk = Desk(tmp_path / "root", lambda: NOW)
    desk.configure(Options(str(book), 60, True))
    desk.refresh_due()
    return desk.snapshot(), book


def _kestrel(tmp_path: Path, **edits: dict[tuple[int, str], Any]) -> dict[str, Any]:
    snapshot, _ = _built(tmp_path, **edits)
    return cm.market_reply(snapshot, dict(DEFAULT_BANDS), IDENTITIES[1:2], {})


def _line(reply: dict[str, Any], line: int) -> dict[str, Any]:
    (found,) = [item for item in reply["instruments"] if item["line"] == line]
    return found


def test_legacy_peer_rows_do_not_match_coverage_issuers(tmp_path: Path) -> None:
    snapshot, _ = _built(tmp_path)
    reply = cm.market_reply(
        snapshot, DEFAULT_BANDS, (*IDENTITIES, MarketIssuer("m", "Marlow Ridge")), {}
    )
    assert "m" not in reply["matched"]
    assert {row["tab"] for row in reply["instruments"]} <= {tab["tab"] for tab in reply["tabs"]}


def test_legacy_peer_sector_averages_are_excluded_from_market_reply(tmp_path: Path) -> None:
    from openpyxl import Workbook

    from deploy_workflow import rv_book

    wb = Workbook()
    wb.remove(wb.active)
    sw = wb.create_sheet("software")
    sw.append(list(rv_book.ISSUER_HEADERS))
    sw.append(
        [
            "Acme",
            "Acme Corp",
            "",
            "",
            "",
            "",
            "SYN1",
            "BBG001",
            "TLB",
            "1L",
            "B2 / B",
            100,
            300,
            date(2030, 6, 15),
            99.5,
            100.0,
            *([0] * 7),
            7.0,
            400,
        ]
    )
    sw.append([])
    sw.append(list(rv_book.SECTOR_AVERAGE_COLUMNS))
    sw.append(["B2", 4, *([None] * 14)])

    peers = wb.create_sheet("chemicals")
    peers.append(["Group", "Company", "Bloomberg", "Ranking", "Rating", "Maturity", "Bid"])
    peers.append(["Specialty", "Marlow Ridge", "SYN2", "1L", "B2 / B", date(2030, 6, 15), 99.0])
    peers.append([])
    peers.append(list(rv_book.SECTOR_AVERAGE_COLUMNS))
    peers.append(["B2", 9, *([None] * 14)])

    book_path = tmp_path / "book.xlsx"
    wb.save(str(book_path))
    desk = Desk(tmp_path / "root", lambda: NOW)
    desk.configure(Options(str(book_path), 60, True))
    desk.refresh_due()
    reply = cm.market_reply(desk.snapshot(), DEFAULT_BANDS, IDENTITIES, {})
    assert {block["tab"] for block in reply["sectorAverages"]} == {"software"}


def test_only_the_matched_borrowers_rows_are_sent_and_none_is_called_unmatched(
    tmp_path: Path,
) -> None:
    # G-21, G-22: was seven matched flat rows of six issuers; the book's other 169 rows belong to
    # no app issuer here and are not sent.
    reply = _kestrel(tmp_path)
    assert [item["line"] for item in reply["instruments"]] == [17, 18]
    assert "unmatched" not in json.dumps(reply).casefold()
    assert {item["issuer"] for item in reply["instruments"]} == {"kestrel"}


@pytest.mark.parametrize(("row", "line"), [(LINE_17, 17), (LINE_18, 18)])
def test_a_maturity_three_to_five_years_out_with_a_b_rating_is_bucket_b(
    tmp_path: Path, row: int, line: int
) -> None:
    # G-21: was three flat rows by name; now an edited RV row (read 2026-12-01: 2030-06-30 is
    # between 2029-12-01 and 2031-12-01, and "B2 / B" is the same notch twice, composite B).
    reply = _kestrel(
        tmp_path, telecoms={(row, "Maturity"): date(2030, 6, 30), (row, "Ratings"): "B2 / B"}
    )
    item = _line(reply, line)
    assert item["tenor"] == "3 to 5 years"
    assert item["compositeBucket"] == "B"


def test_two_agencies_give_the_lower_notch_with_no_dates(tmp_path: Path) -> None:
    # G-21: the book has two agencies, no Fitch and no rating dates (was three, with dates).
    # Ba2 is the BB position and BB- is lower, so the composite is BB- and its bucket BB.
    item = _line(_kestrel(tmp_path, telecoms={(LINE_17, "Ratings"): "Ba2 / BB-"}), 17)
    assert item["composite"] == "BB-" and item["compositeBucket"] == "BB"
    assert item["ratings"] == [
        {"agency": "Moody's", "rating": "Ba2", "date": None},
        {"agency": "S&P", "rating": "BB-", "date": None},
    ]


def test_caa1_with_nr_is_ccc_plus(tmp_path: Path) -> None:
    item = _line(_kestrel(tmp_path, telecoms={(LINE_17, "Ratings"): "Caa1 / NR"}), 17)
    assert item["composite"] == "CCC+"
    assert item["unmapped"] == [{"agency": "S&P", "rating": "NR", "reason": "not on the scale"}]


def test_a_zero_is_text_and_spread_and_price_are_always_missing(tmp_path: Path) -> None:
    # G-21: the book has no Spread or Price cell the reply may use (B-O4), so both are missing.
    reply = _kestrel(tmp_path, telecoms={(LINE_17, "Mid 3Y DM"): 0, (LINE_17, "Ratings"): None})
    item = _line(reply, 17)
    assert item["dm"] == {"text": "0", "unit": "bps"}
    assert item["spread"] == {"missing": True, "unit": "bps"}
    assert item["price"] == {"missing": True}
    assert item["composite"] == "NR"


def test_the_book_has_no_currency(tmp_path: Path) -> None:
    # G-21: was a EUR row keeping its currency; the RV book carries none, so it is null always.
    # C-S4-T5b-3: null, never "".
    reply = _kestrel(tmp_path)
    assert [item["currency"] for item in reply["instruments"]] == [None, None]


def test_yield_and_dm_are_sent_exact_with_their_units(tmp_path: Path) -> None:
    # G-21: was "5.40%" as written; a book number is sent as its exact plain decimal.
    item = _line(_kestrel(tmp_path, telecoms={(LINE_17, "Mid YTM"): Num("5.40")}), 17)
    assert item["yield"] == {"text": "5.40", "unit": "%"}
    assert item["dm"] == {"text": "252", "unit": "bps"}


def test_issuer_rating_market_comes_from_the_senior_instrument(tmp_path: Path) -> None:
    rating = _kestrel(tmp_path)["issuers"]["kestrel"]
    assert (rating["composite"], rating["bucket"], rating["source"]) == ("BB-", "BB", "market")
    assert rating["instrument"] == "FLSO"  # both 1L; the larger size (4730) is line 18


def test_issuer_rating_run_start_fallback() -> None:
    snap = Snapshot(READ_AT, False)  # G-21: no `rows` argument any more
    out = cm.market_reply(snap, {}, IDENTITIES, RUN_START)
    rating = out["issuers"]["northbridge"]
    assert (rating["composite"], rating["bucket"]) == ("B+", "B")
    assert rating["source"] == "entered at run start"
    assert rating["agencies"] == [{"agency": "Moody's", "rating": "B1", "date": "2025-02-28"}]
    assert out["issuers"]["viasat"]["composite"] == "NR"
    assert out["issuers"]["viasat"]["source"] is None


def test_most_senior_instrument_wins(tmp_path: Path) -> None:
    # G-21: line 18 becomes a better-rated 2L; the 1L (line 17, instrument "B") is still senior.
    reply = _kestrel(
        tmp_path,
        telecoms={(LINE_18, "Ranking"): "2L Gtd Sr. Secd", (LINE_18, "Ratings"): "A2 / A"},
    )
    assert reply["issuers"]["kestrel"]["composite"] == "BB-"
    assert reply["issuers"]["kestrel"]["instrument"] == "B"


def test_a_hash_led_half_that_is_not_an_error_token_is_unmapped_not_dropped(tmp_path: Path) -> None:
    # P-9: only `rv_book.is_error` decides what an error token is; "#Foo" is not one, so Moody's
    # keeps it as written and it is "not on the scale", while S&P's "B" is mapped.
    reply = _kestrel(tmp_path, telecoms={(LINE_17, "Ratings"): "#Foo / B"})
    item = _line(reply, 17)
    assert item["composite"] == "B"
    assert item["unmapped"] == [
        {"agency": "Moody's", "rating": "#Foo", "reason": "not on the scale"}
    ]
    assert [a["agency"] for a in item["ratings"]] == ["Moody's", "S&P"]


def test_a_real_error_token_half_is_still_left_out(tmp_path: Path) -> None:
    reply = _kestrel(tmp_path, telecoms={(LINE_17, "Ratings"): "#N/A N/A / B"})
    item = _line(reply, 17)
    assert item.get("unmapped", []) == []
    assert [a["agency"] for a in item["ratings"]] == ["S&P"]


def test_rows_reached_by_two_app_issuers_sharing_a_name_send_no_instruments(
    tmp_path: Path,
) -> None:
    # G-22: two app issuers with the borrower's name reach the same rows; neither owns them, so
    # the reply sends no instrument for either (the reply-level half of the sharing rule).
    snapshot, _ = _built(tmp_path)
    twins = (MarketIssuer("kestrel-a", KESTREL), MarketIssuer("kestrel-b", KESTREL))
    reply = cm.market_reply(snapshot, dict(DEFAULT_BANDS), twins, {})
    assert reply["instruments"] == []
    assert reply["matched"] == []


def test_unmapped_symbol_is_left_out_with_reason(tmp_path: Path) -> None:
    # G-21: was a flat row; now an RV row with a withdrawn Moody's rating and no maturity.
    reply = _kestrel(
        tmp_path, telecoms={(LINE_17, "Ratings"): "WR / B", (LINE_17, "Maturity"): None}
    )
    item = _line(reply, 17)
    assert item["composite"] == "B"
    assert item["unmapped"] == [{"agency": "Moody's", "rating": "WR", "reason": "not on the scale"}]
    assert item["maturity"]["reason"] == "maturity not stated"
    assert item["tenor"] is None


def test_bands_sent_and_no_path_in_reply(tmp_path: Path) -> None:
    snapshot, book = _built(tmp_path)
    reply = cm.market_reply(snapshot, dict(DEFAULT_BANDS), IDENTITIES, RUN_START)
    assert reply["bands"]["leverage"] == [5.5, 7.0]
    assert reply["readAt"] == READ_AT and reply["stale"] is False
    text = json.dumps(reply)
    assert str(book) not in text
    assert str(book.parent) not in text
    assert "book.xlsx" not in text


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


@pytest.mark.parametrize(
    ("text", "tenor", "reason"),
    [
        ("30/06/2030", "3 to 5 years", None),
        ("06/30/2030", "3 to 5 years", None),
        ("05/03/2030", None, "maturity not read"),
        (None, None, "maturity not stated"),
        ("perpetual", None, "maturity not read"),
    ],
)
def test_written_maturity_formats(
    tmp_path: Path, text: str | None, tenor: str | None, reason: str | None
) -> None:
    # G-21: the text is a Maturity cell of a built workbook (None: a blank cell); read 2026-12-01.
    item = _line(_kestrel(tmp_path, telecoms={(LINE_17, "Maturity"): text}), 17)
    assert item["tenor"] == tenor
    assert item["maturity"].get("reason") == reason


def test_seniority_words_rank_and_the_written_text_stays(tmp_path: Path) -> None:
    # G-21: two RV rows of one borrower; the 1L is senior although the unsecured one is larger.
    reply = _kestrel(
        tmp_path,
        telecoms={
            (LINE_17, "Ranking"): "Sr Unsecured",
            (LINE_17, "Size ($Mn)"): 800,
            (LINE_17, "Loan Type"): "TL-U",
            (LINE_17, "Ratings"): "Caa1 / CCC+",
            (LINE_18, "Ranking"): "First Lien",
            (LINE_18, "Size ($Mn)"): 300,
            (LINE_18, "Loan Type"): "TL-1",
            (LINE_18, "Ratings"): "B2 / B",
        },
    )
    assert reply["issuers"]["kestrel"]["instrument"] == "TL-1"
    assert [i["seniority"] for i in reply["instruments"]] == ["Sr Unsecured", "First Lien"]
    for words, rank in [
        ("1st lien", 0),
        ("2ND LIEN", 1),
        ("Senior Secured", 2),
        ("sr unsecured", 3),
        ("1L Gtd Sr. Secd", 0),  # B-O2: the leading lien token decides the rank
        ("2L Gtd Sr. Secd", 1),
        ("1L SuperP Sr. Secd", 0),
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


class _Raw(Num):
    """A number cell written with exactly this lexeme, exponent included (`Num` takes none)."""

    @property
    def value(self) -> int | float:
        return 0


def test_a_lexeme_kept_as_text_is_not_sent_as_a_figure(tmp_path: Path) -> None:
    item = _line(_kestrel(tmp_path, telecoms={(LINE_17, "Mid 3Y DM"): _Raw("10e999")}), 17)
    assert item["dm"] == {"missing": True, "unit": "bps"}
    assert item["rv"]["Mid 3Y DM"] == {"text": "10e999", "kind": "text"}

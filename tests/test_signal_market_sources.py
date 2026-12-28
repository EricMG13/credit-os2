"""The market backdrop's ECB and Bank of England series: provider by id prefix, id rules before any
address, the addresses, the readers, the defaults, the attribution notices and the command line.

Bodies are the retained provider answers in ``tests/fixtures/market-sources/`` (README there);
nothing touches a network: every fetch goes to a fake. Expected values are the coordinator's
hand-computed answer key (brief S2a-1) and are written here as literals."""

from __future__ import annotations

import contextlib
import io
import re
import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.signal import cli_issuers, fetch, market, store
from deploy_workflow.signal.cli import main
from deploy_workflow.signal.fetch import Fetched, FetchRefused
from deploy_workflow.signal.market import Series
from deploy_workflow.signal.store import Conflict, StoreError, open_db

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "market-sources"
RULING = ROOT / "docs" / "rulings" / "2026-12-02-free-market-sources.md"
TODAY = date(2026, 12, 1)
NOW = datetime(2026, 12, 1, 7, 0, tzinfo=UTC)
ESTR = "ECB:EST/B.EU000A2X2A25.WT"
AAA = "ECB:YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y"
SONIA = "BOE:IUDSOIA"
ESTR_URL = (
    "https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT"
    "?format=csvdata&startPeriod=2025-10-27"
)
SONIA_URL = (
    "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp"
    "?csv.x=yes&Datefrom=27/Oct/2025&Dateto=now&SeriesCodes=IUDSOIA&CSVF=TN&UsingCodes=Y"
)
REFUSAL = "Not a series id: {id}. Use a FRED id (DGS10), ECB:<FLOW>/<KEY> or BOE:<CODE>."


def _body(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _series(ident: str, short: str = "S") -> Series:
    return Series(ident, "A title", short, "Percent", "A source")


class Fake:
    """A fetch function answering from a table, recording every address asked for."""

    def __init__(self, bodies: dict[str, bytes]) -> None:
        self.bodies, self.asked = bodies, []

    def __call__(self, url: str, etag: str | None, modified: str | None) -> Fetched:
        self.asked.append(url)
        return Fetched(self.bodies[url], None, None)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    held = open_db(tmp_path)
    yield held
    held.close()


def _numbers(row: market.Row) -> tuple[object, ...]:
    assert row.latest is not None
    return (
        (row.latest.day.isoformat(), row.latest.text),
        *((c.since.isoformat() if c.since else None, str(c.change)) for c in row.changes),
    )


# Answer key: the retained 45-day answers
KEY = [
    (ESTR, "backdrop-ecb-estr-2026-10-17_2026-12-01.csv", 32, ("2026-10-19", "2.441"),
     (("2026-12-01", "2.444"), ("2026-11-30", "-0.001"), ("2026-11-24", "0.000"),
      ("2026-10-30", "0.004"))),
    (AAA, "backdrop-ecb-yc-aaa10y-2026-10-17_2026-12-01.csv", 32, ("2026-10-19", "3.4690828084"),
     (("2026-12-01", "3.3454382362"), ("2026-11-30", "0.0364240016"),
      ("2026-11-24", "0.0333572795"), ("2026-10-30", "-0.0196087004"))),
    (SONIA, "backdrop-boe-sonia-2026-10-17_2026-12-01.csv", 31, ("2026-10-19", "3.7337"),
     (("2026-11-30", "3.9855"), ("2026-11-27", "-0.0004"), ("2026-11-23", "0.0008"),
      ("2026-10-30", "0.2507"))),
]  # fmt: skip
EARLIER = {  # the earlier observation's date and text, by series and label
    ESTR: (("2026-11-30", "2.445"), ("2026-11-24", "2.444"), ("2026-10-30", "2.44")),
    AAA: (("2026-11-30", "3.3090142346"), ("2026-11-24", "3.3120809567"),
          ("2026-10-30", "3.3650469366")),
    SONIA: (("2026-11-27", "3.9859"), ("2026-11-23", "3.9847"), ("2026-10-30", "3.7348")),
}  # fmt: skip


@pytest.mark.parametrize(("ident", "name", "count", "first", "table"), KEY)
def test_the_retained_answers_read_to_the_answer_key(ident, name, count, first, table):
    observed = market.parse_csv(_body(name), ident)
    assert len(observed) == count
    assert (observed[0].day.isoformat(), observed[0].text) == first
    row = market.row_of(_series(ident), _body(name), TODAY)
    assert row.problem is None and row.note is None
    assert _numbers(row)[0] == table[0]
    for held, (since, change), earlier in zip(
        row.changes[:3], table[1:], EARLIER[ident], strict=True
    ):
        assert (held.since.isoformat(), str(held.change)) == (since, change)
        assert since == earlier[0]
        kept = {one.day.isoformat(): one.text for one in observed}
        assert kept[since] == earlier[1]  # the publisher's text, as written
    assert all(isinstance(c.change, Decimal) for c in row.changes[:3])
    assert [(c.label, c.since, c.change) for c in row.changes[3:]] == [
        (lbl, None, None) for lbl in ("3M", "6M", "YTD", "1Y")
    ]


def test_the_publishers_text_is_kept():
    row = market.row_of(_series(ESTR), _body(KEY[0][1]), TODAY)
    assert row.latest is not None and row.latest.text == "2.444"
    observed = market.parse_csv(_body(KEY[0][1]), ESTR)
    assert "2.44" in [one.text for one in observed]


def test_an_empty_or_header_only_answer_is_a_row_with_no_observation_never_zero():
    for ident, name in ((ESTR, "ecb-estr-empty-2026-11-28_2026-11-29.csv"),
                        (SONIA, "boe-sonia-empty-2026-11-28_2026-11-29.csv")):  # fmt: skip
        assert market.parse_csv(_body(name), ident) == []
        row = market.row_of(_series(ident), _body(name), TODAY)
        assert row.latest is None and row.problem == "No observation in the data"


def test_an_empty_answer_does_not_stop_the_other_series(db):
    empty = _body("ecb-estr-empty-2026-11-28_2026-11-29.csv")
    sonia = _body(KEY[2][1])
    source = market.propose(
        db, "Ida Owner", series=(_series(ESTR, "€STR"), _series(SONIA, "SONIA"))
    )
    store.set_source_state(db, source, "approved")
    fake = Fake({ESTR_URL: empty, SONIA_URL: sonia})
    outcome = market.attempt(db, NOW, fake)
    assert outcome.story_id is not None and outcome.ok
    assert fake.asked == [ESTR_URL, SONIA_URL]
    rows = market.post_rows(db, outcome.story_id)
    assert [(r.series.id, r.latest is None) for r in rows] == [(ESTR, True), (SONIA, False)]


@pytest.mark.parametrize(
    ("ident", "body", "words"),
    [
        (ESTR, b"KEY,OBS_VALUE\nx,1.0\n", "TIME_PERIOD and OBS_VALUE"),
        (ESTR, b"TIME_PERIOD,OBS_VALUE\n2026-11-02,1.0\n2026-11-02,1.1\n", "not after the line"),
        (ESTR, b"TIME_PERIOD,OBS_VALUE\n2026-11-03,1.0\n2026-11-02,1.1\n", "not after the line"),
        (SONIA, b"DATE,OTHER\n01 Nov 2026,1.0\n", "DATE,IUDSOIA"),
        (SONIA, b"DATE,IUDSOIA\n02 Nov 2026,1.0\n01 Nov 2026,1.1\n", "not after the line"),
        (SONIA, b"DATE,IUDSOIA\n2026-11-02,1.0\n", "not a date"),
        (SONIA, b"DATE,IUDSOIA\n02 Nov 2026,abc\n", "not a number"),
    ],
)
def test_a_csv_that_cannot_be_read_says_why(ident, body, words):
    row = market.row_of(_series(ident), body, TODAY)
    assert row.latest is None and row.problem is not None and words in row.problem


def test_an_empty_cell_is_missing_never_zero():
    body = b"TIME_PERIOD,OBS_VALUE\n2026-11-02,1.5\n2026-11-03,\n"
    assert [one.text for one in market.parse_csv(body, ESTR)] == ["1.5"]
    body = b"DATE,IUDSOIA\n02 Nov 2026,1.5\n03 Nov 2026,\n"
    assert [one.text for one in market.parse_csv(body, SONIA)] == ["1.5"]


# Ids and addresses


@pytest.mark.parametrize("ident", ["DGS10", "BAMLH0A0HYM2", ESTR, AAA, SONIA])
def test_these_ids_are_accepted(ident):
    assert market.checked_id(ident) == ident
    assert market._check_series(_series(ident)).id == ident


@pytest.mark.parametrize(
    "given", ["ECB:../x", "ECB:EST/B..WT", "BOE:iudsoia%2F", "ECB:EST/B.EU000A2X2A25.WT?x=1",
              "XYZ:ABC", "ECB:", "BOE:A/B", "ECB:EST/.A", "ECB:EST/A."],
)  # fmt: skip
def test_these_ids_are_refused_before_any_address_or_request(db, given):
    with pytest.raises(StoreError) as caught:
        market.series_url(given, TODAY)
    assert str(caught.value) == REFUSAL.format(id=given)
    with pytest.raises(StoreError) as caught:
        market.add_series(db, _series(given), NOW)
    assert str(caught.value) == REFUSAL.format(id=given)
    with pytest.raises(StoreError, match="^Not a series id"):
        market.propose(db, "x", series=(_series(given),))
    assert market.series(db) == []


def test_a_bare_bad_id_keeps_the_fred_message():
    with pytest.raises(StoreError, match="a FRED series id is 1 to 40 letters"):
        market.checked_id("DGS 10")


def test_an_id_is_stripped_and_upper_cased_as_before():
    assert market.checked_id("  boe:iudsoia ") == SONIA
    assert market.checked_id("ecb:est/b.eu000a2x2a25.wt") == ESTR


def test_a_stored_id_that_fails_the_rules_is_that_rows_problem_and_nothing_is_fetched():
    fake = Fake({})
    row = market._fetch_one(_series("ECB:../x"), fake, TODAY)
    assert row.latest is None and row.problem == "Could not be read: " + REFUSAL.format(
        id="ECB:../x"
    )
    assert fake.asked == []


def test_the_addresses():
    assert market.series_url(ESTR, TODAY) == ESTR_URL
    assert market.series_url(SONIA, TODAY) == SONIA_URL
    assert market.series_url("DGS10", TODAY) == market.SERIES_URL.format(id="DGS10")
    assert (
        market.series_url("DGS10", TODAY)
        == "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"
    )


def test_a_post_asks_each_series_at_its_provider(db):
    series = (_series("DGS10", "UST 10y"), _series(ESTR, "€STR"), _series(SONIA, "SONIA"))
    source = market.propose(db, "Ida Owner", series=series)
    store.set_source_state(db, source, "approved")
    fred = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"
    fake = Fake({
        fred: b"observation_date,DGS10\n2026-11-30,4.05\n",
        ESTR_URL: _body(KEY[0][1]),
        SONIA_URL: _body(KEY[2][1]),
    })  # fmt: skip
    outcome = market.attempt(db, NOW, fake)
    assert outcome.story_id is not None
    assert fake.asked == [fred, ESTR_URL, SONIA_URL]


# Defaults


def test_the_defaults_after_the_fred_ones():
    held = market.DEFAULTS[8:]
    assert [(s.id, s.short, s.unit, s.source) for s in held] == [
        (ESTR, "€STR", "Percent", "European Central Bank (ECB Data Portal)"),
        (AAA, "EUR AAA 10y", "Percent", "European Central Bank (ECB Data Portal)"),
        (SONIA, "SONIA", "Percent", "Bank of England"),
        ("T10Y2Y", "UST 10y-2y", "Percent", "Federal Reserve Bank of St. Louis, via FRED"),
    ]
    assert [s.title for s in held] == [
        "Euro short-term rate (€STR)",
        "Euro area AAA government bond yield, 10-year spot rate",
        "Sterling Overnight Index Average (SONIA)",
        "10-Year Treasury Constant Maturity Minus 2-Year Treasury Constant Maturity",
    ]
    assert len(market.DEFAULTS) == 12


def test_a_new_source_stores_the_defaults_and_an_existing_store_is_not_changed(db):
    market.propose(db, "Ida Owner")
    held = market.series(db)
    assert [s.id for s in held][8:] == [ESTR, AAA, SONIA, "T10Y2Y"]
    with pytest.raises(Conflict):
        market.propose(db, "Ida Owner", series=(_series("DGS5"),))
    assert market.series(db) == held


def test_a_hand_stored_lower_case_id_is_read_matched_and_removable(db):
    body = _body(KEY[2][1])
    assert market.parse_csv(body, "boe:iudsoia")[-1].text == "3.9855"
    assert market.parse_csv(_body(KEY[0][1]), "ecb:est/b.eu000a2x2a25.wt")[-1].text == "2.444"
    row = market.Row(_series("boe:iudsoia"), None, (), "x")
    assert market.notices([row]) == [market.BOE_SONIA_NOTICE]
    assert market.notices([market.Row(_series("ecb:yc/x"), None, (), "x")]) == [
        market.ECB_BACKDROP_NOTICE
    ]
    db.execute(
        "INSERT INTO market_series(id, title, short, unit, source, position, added_at)"
        " VALUES('boe:iudsoia', 't', 's', 'Percent', 'x', 1, '2026-12-01T00:00:00+00:00')"
    )
    market.remove_series(db, "BOE:IUDSOIA")
    assert market.series(db) == []


def test_a_zero_byte_boe_body_has_no_observation():
    assert market.parse_csv(b"", SONIA) == []
    row = market.row_of(_series(SONIA), b"", TODAY)
    assert row.latest is None and row.problem == "No observation in the data"


# Notices


def _fenced(name: str) -> str:
    text = RULING.read_text(encoding="utf-8")
    section = text.split("## Attribution constants", 1)[1]
    found = re.search(rf"`{name}` \([A-Z]\):\n```text\n(.*?)\n```", section, re.DOTALL)
    assert found, name
    return found.group(1)


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("BOE_SONIA_NOTICE", market.BOE_SONIA_NOTICE),
        ("ECB_BACKDROP_NOTICE", market.ECB_BACKDROP_NOTICE),
        ("ICE_NOTICE", market.ICE_NOTICE),
    ],
)
def test_each_notice_is_the_rulings_text_exactly(name, value):
    assert value == _fenced(name)


def _rows(*pairs: tuple[Series, str]) -> list[market.Row]:
    return [market.row_of(one, _body(name), TODAY) for one, name in pairs]


def test_the_notices_follow_the_rows_present_each_once_in_order():
    ice = Series("BAMLH0A0HYM2", "t", "US HY", "Percent", "ICE Data Indices, LLC, via FRED")
    fred = Series("DGS10", "t", "UST", "Percent", "x, via FRED")
    estr = _rows((_series(ESTR), KEY[0][1]), (_series(AAA), KEY[1][1]))
    sonia = _rows((_series(SONIA), KEY[2][1]))
    ice_row = market.Row(ice, None, (), "x")
    fred_row = market.Row(fred, None, (), "x")
    assert market.notices([fred_row]) == []
    assert market.notices(estr) == [market.ECB_BACKDROP_NOTICE]
    assert market.notices([ice_row, *estr, *sonia]) == [
        market.BOE_SONIA_NOTICE, market.ECB_BACKDROP_NOTICE, market.ICE_NOTICE,
    ]  # fmt: skip
    assert market.notices([]) == []
    held = market.delivered(TODAY, [*sonia, fred_row], NOW)
    assert held["notices"] == [market.BOE_SONIA_NOTICE]


# Command line


def run(root: Path, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(["--root", str(root), *args])
        except SystemExit as exit_:
            code = int(exit_.code or 0)
    return code, out.getvalue(), err.getvalue()


def test_series_add_takes_a_prefixed_id_and_list_shows_it(tmp_path):
    assert cli_issuers.market is market
    code, out, _ = run(
        tmp_path, "market", "series", "add", "BOE:IUDSOIA", "--title", "SONIA",
        "--unit", "Percent", "--short", "SONIA", "--source", "Bank of England",
    )  # fmt: skip
    assert (code, out) == (0, "series BOE:IUDSOIA added; the market post reads 1 series\n")
    code, out, _ = run(tmp_path, "market", "series", "list")
    assert (code, out) == (0, "BOE:IUDSOIA  SONIA  Percent  SONIA  (Bank of England)\n")


def test_series_add_refuses_a_bad_prefixed_id_in_one_sentence(tmp_path):
    code, _, err = run(
        tmp_path, "market", "series", "add", "ECB:../x", "--title", "t", "--unit", "Percent"
    )
    assert code == 2 and REFUSAL.format(id="ECB:../x") in err


def test_series_add_help_names_the_three_forms(tmp_path):
    code, out, _ = run(tmp_path, "market", "series", "add", "--help")
    assert code == 0
    flat = " ".join(out.split())
    assert "DGS10" in flat and "ECB:<FLOW>/<KEY>" in flat and "BOE:<CODE>" in flat


def test_series_add_takes_the_publisher_from_the_provider(tmp_path):
    for ident, short, said in (
        ("BOE:IUDSOIA", "SONIA", "Bank of England"),
        (ESTR, "EST", "European Central Bank (ECB Data Portal)"),
        ("dgs5", "UST 5y", "FRED"),
    ):
        args = ("market", "series", "add", ident, "--title", "t", "--unit", "Percent")
        assert run(tmp_path, *args, "--short", short)[0] == 0
        listed = run(tmp_path, "market", "series", "list")[1]
        assert f"({said})\n" in listed
    explicit = run(
        tmp_path, "market", "series", "add", AAA, "--title", "t", "--unit", "Percent",
        "--short", "AAA", "--source", "Mine",
    )  # fmt: skip
    assert explicit[0] == 0 and "(Mine)\n" in run(tmp_path, "market", "series", "list")[1]


def test_series_add_help_names_source():
    flat = " ".join(run(Path("."), "market", "series", "add", "--help")[1].split())
    assert "--source" in flat and "publisher" in flat


def test_a_prefixed_id_without_short_is_refused_saying_short_is_needed(tmp_path):
    code, _, err = run(
        tmp_path, "market", "series", "add", AAA, "--title", "t", "--unit", "Percent"
    )
    assert code == 2 and "--short is needed for " + AAA in err
    assert run(tmp_path, "market", "series", "list")[1] == ""


@pytest.mark.parametrize(
    "stamp", ["01 Dec 26", "０１ Dec 2026", "01 Dec ２０２６", "1 Dec 2026", "01  Dec 2026"]
)
def test_a_boe_date_must_be_two_digits_a_month_and_four_digits(stamp):
    row = market.row_of(_series(SONIA), f"DATE,IUDSOIA\n{stamp},1.0\n".encode(), TODAY)
    assert row.latest is None and row.problem is not None and "not a date" in row.problem


def test_an_explicit_empty_source_is_refused(tmp_path):
    code, _, err = run(
        tmp_path, "market", "series", "add", SONIA, "--title", "t", "--unit", "Percent",
        "--short", "SONIA", "--source", "",
    )  # fmt: skip
    assert code == 2 and "a source must not be empty" in err


def test_an_ice_series_added_by_id_names_ice_and_owes_its_notice(tmp_path):
    args = ("market", "series", "add", "baml0a1hybb", "--title", "t", "--unit", "Percent")
    assert run(tmp_path, *args, "--short", "US BB")[0] == 0
    assert "(ICE Data Indices, LLC, via FRED)\n" in run(tmp_path, "market", "series", "list")[1]
    assert market.publisher("BAMLH0A1HYBB") == "ICE Data Indices, LLC, via FRED"
    assert market.publisher("DGS10") == "FRED"


def test_a_baml_row_owes_the_ice_notice_whatever_its_source_says():
    row = market.Row(Series("BAMLH0A1HYBB", "t", "US BB", "Percent", "FRED"), None, (), "x")
    assert market.notices([row]) == [market.ICE_NOTICE]
    assert market.notices([market.Row(_series("DGS10"), None, (), "x")]) == []


def test_a_hand_stored_lower_case_id_blocks_adding_the_same_series(db):
    db.execute(
        "INSERT INTO market_series(id, title, short, unit, source, position, added_at)"
        " VALUES('boe:iudsoia', 't', 's', 'Percent', 'x', 1, '2026-12-01T00:00:00+00:00')"
    )
    with pytest.raises(Conflict, match="already a series"):
        market.add_series(db, _series(SONIA), NOW)
    assert len(market.series(db)) == 1


# The User-Agent each host is asked with

FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"
BOE_HOST = "www.bankofengland.co.uk"


def _agents(monkeypatch: pytest.MonkeyPatch, *, boe_refuses_urllib: bool) -> list[tuple[str, str]]:
    """Fake the network call: record (address, User-Agent); the BoE refuses Python-urllib."""
    asked: list[tuple[str, str]] = []
    bodies = {
        FRED_URL: b"observation_date,DGS10\n2026-11-30,4.05\n",
        ESTR_URL: _body(KEY[0][1]),
        SONIA_URL: _body(KEY[2][1]),
        market.series_url(SONIA, date(2026, 12, 2)): _body(KEY[2][1]),
    }

    def fake_fetch(
        url: str,
        etag: str | None,
        modified: str | None,
        *,
        accept: str = fetch.ACCEPT,
        user_agent: str = fetch.USER_AGENT,
    ) -> Fetched:
        asked.append((url, user_agent))
        if BOE_HOST in url and (not boe_refuses_urllib or user_agent.startswith("Python-urllib")):
            raise FetchRefused("server answered HTTP 403")
        return Fetched(bodies[url], None, None)

    monkeypatch.setattr(fetch, "fetch", fake_fetch)
    return asked


def test_each_host_is_asked_with_its_user_agent(monkeypatch):
    asked = _agents(monkeypatch, boe_refuses_urllib=True)
    boe = market.series_url(SONIA, date(2026, 12, 2))
    assert BOE_HOST in boe
    for url in (boe, FRED_URL, ESTR_URL):
        market.fetch_series(url, None, None)
    assert asked == [
        (boe, fetch.USER_AGENT),
        (FRED_URL, market.USER_AGENT),
        (ESTR_URL, market.USER_AGENT),
    ]


def _post(db: sqlite3.Connection) -> dict[str, market.Row]:
    series = (_series("DGS10", "UST 10y"), _series(ESTR, "ESTR"), _series(SONIA, "SONIA"))
    store.set_source_state(db, market.propose(db, "Ida Owner", series=series), "approved")
    outcome = market.attempt(db, NOW, market.fetch_series)
    assert outcome.story_id is not None
    return {row.series.id: row for row in market.post_rows(db, outcome.story_id)}


def test_the_boe_row_reads_when_only_python_urllib_is_refused(db, monkeypatch):
    _agents(monkeypatch, boe_refuses_urllib=True)
    row = _post(db)[SONIA]
    assert row.problem is None
    assert row.latest is not None
    assert (row.latest.day.isoformat(), row.latest.text) == ("2026-11-30", "3.9855")


def test_a_boe_403_is_that_rows_problem_and_the_others_still_post(db, monkeypatch):
    asked = _agents(monkeypatch, boe_refuses_urllib=False)
    rows = _post(db)
    assert rows[SONIA].latest is None
    assert rows[SONIA].problem == "Could not be read: server answered HTTP 403"
    assert rows[ESTR].latest is not None and rows[ESTR].problem is None
    assert rows["DGS10"].latest is not None and rows["DGS10"].problem is None
    assert len(asked) == 3

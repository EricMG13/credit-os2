"""S1.4: DTD-safe RSS 1.0 & date fallback, EU/US regulators, and 400d market backdrop (EX-2)."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.signal import feeds, market, store
from deploy_workflow.signal.feeds import FeedError, parse, parse_feed
from deploy_workflow.signal.market import Change, Series
from deploy_workflow.signal.store import open_db

ROOT = Path(__file__).resolve().parent.parent
SOURCES_JSON = ROOT / "docs" / "signal" / "sources.json"
NOW = datetime(2026, 12, 1, 7, 0, tzinfo=UTC)
TODAY = date(2026, 12, 1)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    held = open_db(tmp_path)
    yield held
    held.close()


def _fred_400d_csv() -> bytes:
    # SYNTHETIC: latest 2026-12-01 (0.45). Checkpoints (by hand):
    # Previous <= 2026-11-30: 2026-11-30 (0.42) -> +0.03
    # 1W <= 2026-11-24: 2026-11-24 (0.40) -> +0.05
    # 1M <= 2026-11-01: 2026-10-30 (0.35) -> +0.10
    # 3M <= 2026-09-01: 2026-09-01 (0.30) -> +0.15
    # 6M <= 2026-06-01: 2026-06-01 (0.20) -> +0.25
    # YTD <= 2025-12-31: 2025-12-31 (0.10) -> +0.35
    # 1Y <= 2025-12-01: 2025-12-01 (-0.05) -> +0.50
    rows = [
        ("2025-10-27", "-0.10"),
        ("2025-12-01", "-0.05"),
        ("2025-12-31", "0.10"),
        ("2026-01-02", "0.12"),
        ("2026-06-01", "0.20"),
        ("2026-09-01", "0.30"),
        ("2026-10-30", "0.35"),
        ("2026-11-24", "0.40"),
        ("2026-11-30", "0.42"),
        ("2026-12-01", "0.45"),
    ]
    return ("observation_date,T10Y2Y\n" + "\n".join(f"{d},{v}" for d, v in rows) + "\n").encode()


def _ecb_400d_csv() -> bytes:
    # SYNTHETIC ECB CSV with holiday empty cell on 2025-12-31 (falls back to 2025-12-30).
    # Latest 2026-12-01 (2.500).
    # Previous <= 2026-11-30: 2026-11-30 (2.490) -> +0.010
    # 1W <= 2026-11-24: 2026-11-24 (2.480) -> +0.020
    # 1M <= 2026-11-01: 2026-10-30 (2.450) -> +0.050
    # 3M <= 2026-09-01: 2026-09-01 (2.400) -> +0.100
    # 6M <= 2026-06-01: 2026-05-29 (2.300) -> +0.200
    # YTD <= 2025-12-31: 2025-12-31 is empty -> falls back to 2025-12-30 (2.250) -> +0.250
    # 1Y <= 2025-12-01: 2025-12-01 (2.100) -> +0.400
    rows = [
        ("2025-12-01", "2.100"),
        ("2025-12-30", "2.250"),
        ("2025-12-31", ""),
        ("2026-05-29", "2.300"),
        ("2026-09-01", "2.400"),
        ("2026-10-30", "2.450"),
        ("2026-11-24", "2.480"),
        ("2026-11-30", "2.490"),
        ("2026-12-01", "2.500"),
    ]
    return ("TIME_PERIOD,OBS_VALUE\n" + "\n".join(f"{d},{v}" for d, v in rows) + "\n").encode()


def _boe_400d_csv() -> bytes:
    # SYNTHETIC BoE CSV: latest 30 Nov 2026 (3.9800).
    # Previous <= 29 Nov 2026: 27 Nov 2026 (3.9850) -> -0.0050
    # 1W <= 23 Nov 2026: 23 Nov 2026 (3.9900) -> -0.0100
    # 1M <= 30 Oct 2026: 30 Oct 2026 (4.0000) -> -0.0200
    # 3M <= 30 Aug 2026: 28 Aug 2026 (4.0500) -> -0.0700
    # 6M <= 30 May 2026: 29 May 2026 (4.2000) -> -0.2200
    # YTD <= 31 Dec 2025: 31 Dec 2025 (4.5000) -> -0.5200
    # 1Y <= 30 Nov 2025: 28 Nov 2025 (4.7500) -> -0.7700
    rows = [
        ("28 Nov 2025", "4.7500"),
        ("31 Dec 2025", "4.5000"),
        ("29 May 2026", "4.2000"),
        ("28 Aug 2026", "4.0500"),
        ("30 Oct 2026", "4.0000"),
        ("23 Nov 2026", "3.9900"),
        ("27 Nov 2026", "3.9850"),
        ("30 Nov 2026", "3.9800"),
    ]
    return ("DATE,IUDSOIA\n" + "\n".join(f"{d},{v}" for d, v in rows) + "\n").encode()


def test_ex2_400d_lookback_and_all_seven_exact_decimal_deltas():
    assert market.LOOKBACK.days == 400
    assert market.LABELS == ("Previous", "1W", "1M", "3M", "6M", "YTD", "1Y")
    assert "startPeriod=2025-10-27" in market.series_url("ECB:EST/B.EU000A2X2A25.WT", TODAY)
    assert "Datefrom=27/Oct/2025" in market.series_url("BOE:IUDSOIA", TODAY)

    fred_row = market.row_of(
        Series("T10Y2Y", "10y-2y", "UST 10y-2y", "Percent", "FRED"), _fred_400d_csv(), TODAY
    )
    assert [(c.label, c.since, c.change) for c in fred_row.changes] == [
        ("Previous", date(2026, 11, 30), Decimal("0.03")),
        ("1W", date(2026, 11, 24), Decimal("0.05")),
        ("1M", date(2026, 10, 30), Decimal("0.10")),
        ("3M", date(2026, 9, 1), Decimal("0.15")),
        ("6M", date(2026, 6, 1), Decimal("0.25")),
        ("YTD", date(2025, 12, 31), Decimal("0.35")),
        ("1Y", date(2025, 12, 1), Decimal("0.50")),
    ]

    ecb_row = market.row_of(
        Series("ECB:EST/B.EU000A2X2A25.WT", "ESTR", "€STR", "Percent", "ECB"),
        _ecb_400d_csv(),
        TODAY,
    )
    assert [(c.label, c.since, c.change) for c in ecb_row.changes] == [
        ("Previous", date(2026, 11, 30), Decimal("0.010")),
        ("1W", date(2026, 11, 24), Decimal("0.020")),
        ("1M", date(2026, 10, 30), Decimal("0.050")),
        ("3M", date(2026, 9, 1), Decimal("0.100")),
        ("6M", date(2026, 5, 29), Decimal("0.200")),
        ("YTD", date(2025, 12, 30), Decimal("0.250")),
        ("1Y", date(2025, 12, 1), Decimal("0.400")),
    ]

    boe_row = market.row_of(
        Series("BOE:IUDSOIA", "SONIA", "SONIA", "Percent", "BoE"), _boe_400d_csv(), TODAY
    )
    assert [(c.label, c.since, c.change) for c in boe_row.changes] == [
        ("Previous", date(2026, 11, 27), Decimal("-0.0050")),
        ("1W", date(2026, 11, 23), Decimal("-0.0100")),
        ("1M", date(2026, 10, 30), Decimal("-0.0200")),
        ("3M", date(2026, 8, 28), Decimal("-0.0700")),
        ("6M", date(2026, 5, 29), Decimal("-0.2200")),
        ("YTD", date(2025, 12, 31), Decimal("-0.5200")),
        ("1Y", date(2025, 11, 28), Decimal("-0.7700")),
    ]


def test_ex2_month_end_and_leap_year_clamps():
    assert market.month_before(date(2026, 3, 31)) == date(2026, 2, 28)
    s = Series("DGS10", "10y", "UST 10y", "Percent", "FRED")

    march_csv = (
        b"observation_date,DGS10\n"
        b"2025-12-31,4.00\n2026-01-02,4.05\n"
        b"2026-02-28,4.10\n2026-03-01,4.15\n2026-03-31,4.25\n"
    )
    march_row = market.row_of(s, march_csv, date(2026, 3, 31))
    by_label = {c.label: c for c in march_row.changes}
    assert by_label["1M"] == Change("1M", date(2026, 2, 28), Decimal("0.15"))
    assert by_label["3M"] == Change("3M", date(2025, 12, 31), Decimal("0.25"))
    assert by_label["YTD"] == Change("YTD", date(2025, 12, 31), Decimal("0.25"))

    leap_csv = (
        b"observation_date,DGS10\n"
        b"2023-02-28,3.90\n2023-03-01,3.95\n"
        b"2023-08-29,4.10\n2023-08-30,4.12\n2024-02-29,4.20\n"
    )
    leap_row = market.row_of(s, leap_csv, date(2024, 2, 29))
    leap_by_label = {c.label: c for c in leap_row.changes}
    assert leap_by_label["1Y"] == Change("1Y", date(2023, 2, 28), Decimal("0.30"))
    assert leap_by_label["6M"] == Change("6M", date(2023, 8, 29), Decimal("0.10"))


def test_ex2_holiday_fallback_vs_missing_baseline():
    s = Series("DGS10", "10y", "UST 10y", "Percent", "FRED")
    # Holiday "." on 2026-11-24 (1W) falls back to 2026-11-23; no observation <= 2025-12-31 or 1Y
    csv_bytes = (
        b"observation_date,DGS10\n"
        b"2026-06-01,4.00\n"
        b"2026-11-23,4.20\n"
        b"2026-11-24,.\n"
        b"2026-11-30,4.25\n"
        b"2026-12-01,4.30\n"
    )
    row = market.row_of(s, csv_bytes, TODAY)
    by_label = {c.label: c for c in row.changes}
    assert by_label["1W"] == Change("1W", date(2026, 11, 23), Decimal("0.10"))
    assert by_label["6M"] == Change("6M", date(2026, 6, 1), Decimal("0.30"))
    assert by_label["YTD"] == Change("YTD", None, None)
    assert by_label["1Y"] == Change("1Y", None, None)

    out = market.delivered(TODAY, [row], NOW)["rows"][0]["changes"]
    delivered_by_label = {c["label"]: c for c in out}
    assert delivered_by_label["1W"] == {"label": "1W", "since": "23 Nov", "value": "+10 bp"}
    assert delivered_by_label["YTD"] == {"label": "YTD", "since": None, "value": None}
    assert delivered_by_label["1Y"] == {"label": "1Y", "since": None, "value": None}


def test_defaults_notices_summary_limit_and_legacy_3col_compat(db):
    by_id = {s.id: s for s in market.DEFAULTS}
    assert "T10Y2Y" in by_id
    assert by_id["T10Y2Y"].source == "Federal Reserve Bank of St. Louis, via FRED"
    assert by_id["T10Y2Y"].short == "UST 10y-2y"
    assert "BAMLC0A0CM" not in by_id
    assert feeds.SUMMARY_LIMIT == 300
    assert market.ICE_NOTICE.startswith("Copyright, 2023, ICE Data Indices.")
    assert market.ECB_BACKDROP_NOTICE.startswith("Source: European Central Bank")
    assert market.BOE_SONIA_NOTICE.startswith("SONIA and/or SONIA Compounded Index data")

    src = store.insert_source(db, "Market", store.MARKET, market.SOURCE_URL, "Ida Owner")
    legacy_rows = [
        {
            "id": "DGS10",
            "title": "10y",
            "short": "UST 10y",
            "unit": "Percent",
            "source": "FRB via FRED",
            "value": "4.30",
            "date": "2026-11-23",
            "changes": [
                {"label": "Previous", "since": "2026-11-20", "change": "-0.03"},
                {"label": "Week", "since": "2026-11-16", "change": "-0.05"},
                {"label": "Month", "since": None, "change": None},
            ],
            "problem": None,
            "note": None,
        }
    ]
    with db:
        db.execute(
            "INSERT INTO stories(id, source_id, title, link, link_key, title_key, published_at,"
            " fetched_at, summary) VALUES(1, ?, 'Market backdrop: 24 November 2026',"
            " 'https://fred.stlouisfed.org/', 'market:2026-11-24', '',"
            " '2026-11-24T07:00:00+00:00', '2026-11-24T07:00:00+00:00', 'summary')",
            (src,),
        )
        db.execute(
            "INSERT INTO market_posts(story_id, as_of, rows) VALUES(1, '2026-11-23', ?)",
            (json.dumps(legacy_rows),),
        )
    loaded = market.post_rows(db, 1)
    assert market.tables(db, [1])[1][1] == loaded
    assert [(c.label, c.change) for c in loaded[0].changes] == [
        ("Previous", Decimal("-0.03")),
        ("Week", Decimal("-0.05")),
        ("Month", None),
    ]
    delivered = market.delivered(date(2026, 11, 23), loaded, NOW)
    assert delivered["rows"][0]["changes"] == [
        {"label": "Previous", "since": "20 Nov", "value": "-3 bp"},
        {"label": "Week", "since": "16 Nov", "value": "-5 bp"},
        {"label": "Month", "since": None, "value": None},
    ]


def test_rss1_bis_dtd_safety_and_description_date_fallbacks():
    bis_rss1 = b"""<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel rdf:about="https://www.bis.org/">
    <title>BIS Working Papers</title>
    <link>https://www.bis.org/</link>
  </channel>
  <image rdf:about="https://www.bis.org/logo.png"><url>https://www.bis.org/logo.png</url></image>
  <item rdf:about="https://www.bis.org/publ/work1.htm">
    <title>Bank credit &amp; spreads</title>
    <link>https://www.bis.org/publ/work1.htm</link>
    <description>Paper on corporate leverage.</description>
    <dc:date>2026-11-12T10:15:00Z</dc:date>
  </item>
  <item rdf:about="https://www.bis.org/publ/work2.htm">
    <title>Fallback about link</title>
    <description>18 November 2026 summary text.</description>
  </item>
</rdf:RDF>"""
    parsed = parse(bis_rss1)
    assert parsed.image == "https://www.bis.org/logo.png"
    assert len(parsed.entries) == 2
    assert parsed.entries[0].published == datetime(2026, 11, 12, 10, 15, tzinfo=UTC)
    assert parsed.entries[1].link == "https://www.bis.org/publ/work2.htm"
    assert parsed.entries[1].published == datetime(2026, 11, 18, 0, 0, tzinfo=UTC)

    dtd_rss1 = (
        b'<?xml version="1.0"?><!DOCTYPE rdf:RDF [<!ENTITY x "y">]>'
        b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>'
    )
    with pytest.raises(FeedError, match="DTD or entities"):
        parse_feed(dtd_rss1)
    with pytest.raises(FeedError, match="DTD or entities"):
        parse_feed(dtd_rss1.decode().encode("utf-16"))

    rss2_fallbacks = (
        b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Regulators</title>
<item><title>ESMA</title><link>https://www.esma.europa.eu/1</link>
<description>&lt;p&gt;18 November 2026 - Guidelines published.&lt;/p&gt;</description></item>
<item><title>BNetzA</title><link>http://www.bundesnetzagentur.de/1</link>
<description>18.11.2026 - Pressemitteilung zur Netzagentur.</description></item>
<item><title>DC</title><link>https://example.org/dc</link>
<dc:date xmlns:dc="http://purl.org/dc/elements/1.1/">2026-11-19T08:00:00Z</dc:date>
<description>Text</description></item>
<item><title>FCA</title><link>https://www.fca.org.uk/1</link>
<pubDate>Thursday, November 12, 2026 - 10:05</pubDate></item>
<item><title>Slash</title><link>https://example.org/slash</link>
<description>Published 05/06/2026 in brief.</description></item>
<item><title>Deep</title><link>https://example.org/deep</link>
<description>"""
        + (b"word " * 60)
        + b"""2020-01-01 citation.</description></item>
</channel></rss>"""
    )
    got = parse_feed(rss2_fallbacks)
    assert [e.published for e in got] == [
        datetime(2026, 11, 18, 0, 0, tzinfo=UTC),
        datetime(2026, 11, 18, 0, 0, tzinfo=UTC),
        datetime(2026, 11, 19, 8, 0, tzinfo=UTC),
        datetime(2026, 11, 12, 10, 5, tzinfo=UTC),
        None,
        None,
    ]


def test_sources_json_has_all_unverified_eu_us_regulators_and_unique_urls():
    doc = json.loads(SOURCES_JSON.read_text(encoding="utf-8"))
    sources = doc["sources"]
    urls = [s["url"] for s in sources if s["url"] is not None]
    assert len(urls) == len(set(urls)), "duplicate URLs in sources.json"

    candidates = [s for s in sources if s["tier"] == "candidate_unverified"]
    required_tags = {
        "FTC", "OCC", "FDIC", "SEC Litigation Releases", "FINRA",
        "CFPB", "CFTC", "FCC", "USTR", "OFAC",
        "EU DG Competition", "AGCM", "EIOPA", "SRB", "ESRB",
        "BaFin", "AMF", "UK TPR", "Ofwat", "Ofgem", "ACER", "EDPB", "UK ORR",
    }  # fmt: skip
    found_tags: set[str] = set()
    for entry in candidates:
        assert entry["tier"] == "candidate_unverified"
        assert entry["url"].startswith("https://")
        assert entry["http_status"] is None
        assert entry["items"] is None
        assert entry["newest_item"] is None
        assert entry["over_2mb"] is None
        assert entry["has_dtd"] is None
        assert "live sources check" in entry["note"].lower()
        haystack = f"{entry['name']} {entry['publisher']}"
        for tag in required_tags:
            if tag in haystack:
                found_tags.add(tag)
        if "AMF" in haystack:
            assert "validated candidate" in entry["note"].lower()
    assert found_tags == required_tags

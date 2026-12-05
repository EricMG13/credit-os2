"""D-RUN-004 / T-RUN-019-E08: the preselected annual report stays among the listed SEC rows."""

import json
from datetime import date, timedelta

from public_filings_fixtures import CIK, SUBMISSIONS_PATH, Box, get, ok

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]

ANNUAL = "0000000001-26-000001"


def _filing_list() -> bytes:
    # SYNTHETIC, in the columns of tests/fixtures/sec-edgar/czr-submissions.json: one 20-F, then
    # 120 reports on Form 6-K, each filed on a later day.
    first = date(2026, 3, 2)
    days = [first, *(first + timedelta(days=n) for n in range(1, 121))]
    recent = {
        "accessionNumber": [ANNUAL, *(f"0000000001-26-{n:06d}" for n in range(2, 122))],
        "form": ["20-F", *["6-K"] * 120],
        "filingDate": [day.isoformat() for day in days],
        "reportDate": ["2025-12-31", *[""] * 120],
        "items": [""] * 121,
        "primaryDocument": ["annual.htm", *["six.htm"] * 120],
        "primaryDocDescription": ["20-F", *["6-K"] * 120],
    }
    doc = {"name": "Synthetic Foreign plc", "tickers": ["SYN"], "filings": {"recent": recent}}
    return json.dumps(doc).encode()


def test_annual_survives_truncation(box: Box, offline: None) -> None:
    box.sec.table[("data.sec.gov", SUBMISSIONS_PATH)] = ok(_filing_list(), "application/json")
    got = get(box, "filings", cik=CIK, as_of="2026-11-30").json()
    listed = {row["accession"]: row["preselected"] for row in got["rows"]}
    seen = (len(listed), got["more"], sum(listed.values()), listed.get(ANNUAL))
    assert listed.get(ANNUAL) is True, seen

import json
from pathlib import Path

import pytest
from public_filings_fixtures import NOW, Pace, Sec, ok, set_contact

from deploy_workflow.run_start.public_sources import Desk, Wiring
from deploy_workflow.run_start.submissions import Refused

_CONTACT = "Example P research@example.com"
_SUBMISSIONS = "/submissions/CIK0000000101.json"


@pytest.fixture
def recorded_filing_list() -> bytes:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    recent = {
        "accessionNumber": [
            "0000000101-26-000001",
            "0000000101-26-000005",
            "0000000101-26-000003",
            "0000000101-26-000007",
            "0000000101-26-000004",
            "0000000101-26-000006",
            "0000000101-26-000002",
        ],
        "form": ["10-K", "8-K", "10-Q", "10-Q/A", "8-K", "6-K", "20-F"],
        "filingDate": [
            "2026-03-01",
            "2026-12-10",
            "2026-11-01",
            "2026-12-12",
            "2026-12-11",
            "2026-12-13",
            "2026-04-01",
        ],
        "items": ["", "2.02,9.01", "", "", "5.02", "2.02", ""],
    }
    return json.dumps({"name": "Example P", "filings": {"recent": recent}}).encode()


@pytest.fixture
def recorded_unreadable_filing_list() -> bytes:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    return b'{"name":"Example P","filings":{"recent":{}}}'


def _desk(root: Path, body: bytes) -> tuple[Desk, Sec]:
    set_contact(root, _CONTACT)
    sec = Sec(table={("data.sec.gov", _SUBMISSIONS): ok(body, "application/json")})
    wiring = Wiring(sec, sec.resolve, lambda: 1000.0, Pace(), lambda: NOW)
    return Desk(root, wiring), sec


def test_results_filings_are_8k_202_annual_and_quarterly(
    tmp_path: Path, recorded_filing_list: bytes
) -> None:
    from deploy_workflow.run_start.public_sources import Filing, is_results_filing, results_filings

    desk, sec = _desk(tmp_path, recorded_filing_list)

    assert results_filings(desk, "101") == (
        Filing("0000000101-26-000005", "8-K", "2026-12-10", "", ("2.02", "9.01"), "", ""),
        Filing("0000000101-26-000003", "10-Q", "2026-11-01", "", (), "", ""),
        Filing("0000000101-26-000002", "20-F", "2026-04-01", "", (), "", ""),
        Filing("0000000101-26-000001", "10-K", "2026-03-01", "", (), "", ""),
    )
    assert sec.paths() == [_SUBMISSIONS]
    results = Filing("0000000101-26-000005", "8-K", "2026-12-10", "", ("2.02",), "", "")
    other = Filing("0000000101-26-000004", "8-K", "2026-12-11", "", ("5.02",), "", "")
    assert is_results_filing(results) is True
    assert is_results_filing(other) is False


def test_refused_listing_is_refused(tmp_path: Path, recorded_unreadable_filing_list: bytes) -> None:
    from deploy_workflow.run_start.public_sources import results_filings

    desk, sec = _desk(tmp_path, recorded_unreadable_filing_list)

    with pytest.raises(Refused, match="^The SEC filing list could not be read"):
        results_filings(desk, "101")
    assert sec.paths() == [_SUBMISSIONS]

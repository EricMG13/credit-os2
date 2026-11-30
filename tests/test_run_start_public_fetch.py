"""SEC filings at run start, a filing's documents (`run_start.public_sources`): its earnings
release and its debt exhibits, none after the as-of date, and an index page read in linear time;
ruling docs/rulings/2026-11-30-public-filings-at-run-start.md, rules 5 to 7. Helpers and fixtures:
tests/public_filings_fixtures.py; expected values are written by hand.
"""

from __future__ import annotations

from public_filings_fixtures import (
    Q3_RESULTS,
    RELEASE,
    SUBMISSIONS_PATH,
    TEN_K,
    get,
)

from deploy_workflow.run_start import public_sources

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]


def test_an_earnings_8k_lists_its_cover_and_its_release_not_graphics_or_the_whole_submission(box):
    got = get(box, "documents", cik="1590895", accession=Q3_RESULTS, as_of="2026-11-30").json()
    assert got == {
        "accession": Q3_RESULTS,
        "form": "8-K",
        "filed": "2026-10-27",
        "documents": [
            {
                "document": "czr-20261027.htm",
                "type": "8-K",
                "description": "8-K",
                "size": 23595,
                "release": False,
                "debt": False,
            },
            {
                "document": RELEASE,
                "type": "EX-99.1",
                "description": "EX-99.1",
                "size": 218054,
                "release": True,
                "debt": False,
            },
        ],
    }


def test_an_annual_reports_ex4_and_ex10_exhibits_are_marked_as_debt_documents(box):
    got = get(box, "documents", cik="1590895", accession=TEN_K, as_of="2026-11-30").json()
    assert [(row["document"], row["type"], row["debt"]) for row in got["documents"]] == [
        ("czr-20251231.htm", "10-K", False),
        ("czr-20251231xex41.htm", "EX-4.1", True),
        ("czr-20251231xex101.htm", "EX-10.1", True),
        ("czr-20251231xex211.htm", "EX-21.1", False),
    ]


def test_the_documents_of_a_filing_after_the_as_of_date_are_not_listed(box):
    got = get(box, "documents", cik="1590895", accession=Q3_RESULTS, as_of="2026-10-26")
    assert got.status == 400
    assert got.json()["error"] == "That filing was filed on 2026-10-27, after the as-of date."
    assert box.sec.paths() == [SUBMISSIONS_PATH]


def test_an_index_page_built_to_be_slow_is_read_in_linear_time():
    """A hostile or broken index page of many unclosed rows: reading it must not take time that
    grows with the square of its size (a reviewer's probe took 3.4 s at 64 KB with regexes)."""
    import time

    page = '<table summary="Document Format Files">' + "<tr>" * 32768 + "</table>"
    started = time.perf_counter()
    assert public_sources._index_rows(page) == []
    assert time.perf_counter() - started < 3.0

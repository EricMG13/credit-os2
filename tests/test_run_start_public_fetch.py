"""SEC filings at run start, fetched into a submission (`run_start.public_sources`): a filing's
documents, one document stored as an upload with its origin, every refusal, and the summary that
refuses a filing filed after the as-of date; ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rules 1, 3, 5, 8 and 9. Helpers and
fixtures: tests/public_filings_fixtures.py; expected values are written by hand.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest
from public_filings_fixtures import (
    ARCHIVE,
    CONTACT,
    HERE,
    Q3_INDEX,
    Q3_RESULTS,
    RELEASE,
    RELEASE_BODY,
    RELEASE_PATH,
    SUBMISSIONS_PATH,
    TEN_K,
    Reply,
    answers_as_of,
    call,
    fetch_doc,
    get,
    new_submission,
    ok,
    set_contact,
)

from deploy_workflow import public_origin
from deploy_workflow.run_start import public_sources, submissions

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


def test_a_release_is_fetched_into_the_submission_with_its_origin(box):
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.status == 200
    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    url = f"https://www.sec.gov{RELEASE_PATH}"
    origin = {
        "sha256": hashlib.sha256(RELEASE_BODY).hexdigest(),
        "provider": "SEC EDGAR",
        "url": url,
        "accession": Q3_RESULTS,
        "form": "8-K",
        "filed": "2026-10-27",
        "documentType": "EX-99.1",
        "fetchedAt": "2026-11-30T09:15:00Z",
    }
    assert got.json() == {"name": name, "origin": origin}
    files = submissions.files_folder(box.layout, sid)
    assert (files / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}").read_bytes() == RELEASE_BODY
    assert public_sources.listed(box.layout, sid) == [{"name": name, **origin}]
    assert box.sec.paths() == [SUBMISSIONS_PATH, Q3_INDEX, RELEASE_PATH]
    assert all(headers["User-Agent"] == CONTACT for _, _, headers in box.sec.requests)
    assert len(box.pace.waits) == 3  # every SEC request took Signal's slot
    reading = call(box, "GET", f"/api/submissions/{sid}/reading").json()
    assert [doc["source"] for doc in reading["documents"]] == [f"{name}.jsonl"]


def test_a_fetched_files_name_is_a_bare_file_name_the_evidence_page_can_open(box):
    """Evidence opens and cites a supplied file only under a bare file name (no folder:
    ``credit_os_chips.is_file_name``); a fetched file must be one."""
    from deploy_workflow.credit_os_chips import is_file_name

    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    assert is_file_name(name) and is_file_name(f"{name}.jsonl")
    assert list(submissions.listing(submissions.files_folder(box.layout, sid))) == [name]


def test_the_annual_report_and_a_debt_exhibit_keep_their_own_names(box):
    sid = new_submission(box)
    annual = fetch_doc(box, sid, TEN_K, "czr-20251231.htm", "2026-11-30").json()
    exhibit = fetch_doc(box, sid, TEN_K, "czr-20251231xex41.htm", "2026-11-30").json()
    assert annual["name"] == "SEC 10-K 2026-02-17 czr-20251231.htm"
    assert exhibit["name"] == "SEC 10-K 2026-02-17 EX-4.1 czr-20251231xex41.htm"
    assert exhibit["origin"]["documentType"] == "EX-4.1"
    listed = public_sources.listed(box.layout, sid)
    assert [row["name"] for row in listed] == [exhibit["name"], annual["name"]]  # by name


def test_a_filing_after_the_as_of_date_is_not_fetched(box):
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-10-01")
    assert got.status == 400
    assert got.json()["error"] == "That filing was filed on 2026-10-27, after the as-of date."
    assert box.sec.paths() == [SUBMISSIONS_PATH]
    assert submissions.listing(submissions.files_folder(box.layout, sid)) == {}


def test_a_document_the_filings_index_does_not_list_is_not_fetched(box):
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, "czrlogo.gif", "2026-11-30")
    assert got.status == 400
    assert got.json()["error"] == "That document is not listed in the filing's index."
    assert RELEASE_PATH not in box.sec.paths()


@pytest.mark.parametrize(
    "body",
    [
        {"cik": "1590895", "accession": Q3_RESULTS, "document": RELEASE},
        {"cik": "1590895", "accession": Q3_RESULTS, "document": "../x.htm", "as_of": "2026-11-30"},
        {"cik": "1590895", "accession": Q3_RESULTS, "document": "a..b.htm", "as_of": "2026-11-30"},
        {"cik": "1590895", "accession": "26-000032", "document": RELEASE, "as_of": "2026-11-30"},
        {
            "cik": "1590895",
            "accession": Q3_RESULTS,
            "document": RELEASE,
            "as_of": "2026-11-30",
            "url": "https://example.com/x.htm",
        },
    ],
)
def test_a_request_that_is_not_exactly_a_filing_and_a_document_is_refused(box, offline, body):
    sid = new_submission(box)
    path = f"/api/submissions/{sid}/public-filings"
    assert call(box, "POST", path, json.dumps(body).encode()).status == 400
    assert box.sec.requests == []


def test_a_redirect_to_another_host_is_refused_before_that_host_is_looked_up(box):
    box.sec.table[("www.sec.gov", RELEASE_PATH)] = lambda: Reply(
        302, b"", {"Location": "https://files.example.net/release.htm"}
    )
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.status == 400
    assert "a redirect to another host" in got.json()["error"]
    assert "files.example.net" not in box.sec.looked_up
    assert submissions.listing(submissions.files_folder(box.layout, sid)) == {}


def test_a_document_sent_as_another_type_is_refused_and_nothing_is_stored(box):
    box.sec.table[("www.sec.gov", RELEASE_PATH)] = ok(RELEASE_BODY, "application/octet-stream")
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.json() == {
        "error": "The SEC sent 'application/octet-stream' for the filing document."
    }
    assert submissions.listing(submissions.files_folder(box.layout, sid)) == {}
    assert public_sources.listed(box.layout, sid) == []


def test_an_sec_error_is_said_and_nothing_is_stored(box):
    box.sec.table[("www.sec.gov", RELEASE_PATH)] = lambda: Reply(403)
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.json() == {
        "error": "The filing document could not be fetched: server answered HTTP 403."
    }
    assert submissions.listing(submissions.files_folder(box.layout, sid)) == {}


def test_without_a_contact_nothing_is_fetched(box):
    set_contact(box.public.root, None)  # type: ignore[union-attr]
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.json() == {"error": public_sources.NO_CONTACT}
    assert box.sec.requests == []


def test_a_sealed_submission_takes_no_fetch_and_the_sec_is_not_asked(box):
    sid = new_submission(box)
    submissions.seal(box.layout, sid)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.json() == {"error": "this submission has been submitted"}
    assert box.sec.requests == []


def test_an_unknown_submission_is_not_found_and_the_sec_is_not_asked(box):
    got = fetch_doc(box, "f" * 32, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.status == 404
    assert box.sec.requests == []


def test_a_removed_or_replaced_file_loses_its_origin(box):
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    quoted = urllib.parse.quote(name, safe="")
    replaced = call(box, "POST", f"/api/submissions/{sid}/files?name={quoted}", b"<p>other</p>")
    assert replaced.status == 200
    assert public_sources.listed(box.layout, sid) == []
    fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert len(public_sources.listed(box.layout, sid)) == 1
    assert call(box, "DELETE", f"/api/submissions/{sid}/files?name={quoted}").status == 200
    assert public_sources.listed(box.layout, sid) == []


@pytest.mark.parametrize(
    "change",
    [
        {"sha256": "A" * 64},
        {"accession": "26-000001"},
        {"provider": "Elsewhere"},
        {"url": "https://example.com/Archives/x.htm"},
        {"name": "../escape.htm"},
        {"fetched_at": "yesterday"},
    ],
)
def test_a_record_that_is_not_well_formed_is_not_read(change):
    good = public_origin.Origin(
        name="SEC/x.htm",
        sha256=hashlib.sha256(b"x").hexdigest(),
        provider="SEC EDGAR",
        url="https://www.sec.gov/Archives/edgar/data/1/000000000100000001/x.htm",
        cik="0000000001",
        accession="0000000001-00-000001",
        form="8-K",
        filed="2026-01-02",
        document="x.htm",
        document_type="EX-99.1",
        fetched_at="2026-11-30T09:15:00Z",
    ).as_json() | {"kind": "sec"}
    assert len(public_origin.loads(public_origin.dumps([public_origin.parse(good)]))) == 1  # type: ignore[list-item]
    assert public_origin.parse({**good, **change}) is None


def test_fetching_a_filing_changes_the_digest_the_analyst_approves(box):
    """Acceptance example 3: the summary's digest covers the fetched file like an upload."""
    answers = submissions.validated(
        {
            "context": {
                "run": {"as_of": "2026-11-30", "pathway": "credit_snapshot", "case_kind": "public"},
                "identity": {"issuer_name": "Caesars Entertainment", "issuer_id": "caesars"},
            },
            "modules": [],
            "max_turns": 32,
            "level": "basic",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Eric G",
        }
    )
    sid = new_submission(box)
    files = submissions.files_folder(box.layout, sid)
    before = submissions.folder_digest(files, answers)
    fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    after = submissions.folder_digest(files, answers)
    assert before != after
    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    assert submissions.document_names(files) == [name]


@pytest.mark.parametrize(
    ("fixture", "stored"),
    [
        ("03-edgar-exhibit-credit-agreement-unmarked.txt", "SEC 10-K 2026-02-17 EX-10.1 x101.htm"),
        ("24-conformed-copy-credit-agreement.txt", "SEC 8-K 2024-05-09 EX-10.1 d827488dex101.htm"),
        ("04-amendment-no-3-alone.txt", "SEC 10-K 2026-02-17 EX-10.1 czr-20251231xex101.htm"),
        ("10-earnings-release.txt", "SEC 8-K 2026-10-27 EX-99.1 ex991.htm"),
    ],
)
def test_the_stored_name_of_a_fetched_exhibit_does_not_change_what_the_reader_guesses(
    fixture, stored
):
    """The prefix `SEC <form> <filed> <type>` names the filing (a 10-K, an 8-K): the launcher's
    document guess for the exhibit's pages is the same as under its own name. SYNTHETIC pages."""
    from deploy_workflow.run_expectations import guess_kind

    path = HERE / "fixtures" / "run-expectations" / "synthetic" / fixture
    pages = path.read_text("utf-8").split("=== PAGE ===")[:3]
    own, fetched = guess_kind(fixture, pages), guess_kind(stored, pages)
    assert (fetched.kind, fetched.executed) == (own.kind, own.executed)


def test_an_index_page_built_to_be_slow_is_read_in_linear_time():
    """A hostile or broken index page of many unclosed rows: reading it must not take time that
    grows with the square of its size (a reviewer's probe took 3.4 s at 64 KB with regexes)."""
    import time

    page = '<table summary="Document Format Files">' + "<tr>" * 32768 + "</table>"
    started = time.perf_counter()
    assert public_sources._index_rows(page) == []
    assert time.perf_counter() - started < 3.0


def test_a_document_answered_from_another_address_on_the_sec_host_is_refused(box):
    box.sec.table[("www.sec.gov", RELEASE_PATH)] = lambda: Reply(
        302, b"", {"Location": f"https://www.sec.gov{ARCHIVE}/000159089526000032/other.htm"}
    )
    box.sec.table[("www.sec.gov", f"{ARCHIVE}/000159089526000032/other.htm")] = ok(
        b"<p>other</p>", "text/html"
    )
    sid = new_submission(box)
    got = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    assert got.json() == {"error": "The filing document came from another address."}
    assert submissions.listing(submissions.files_folder(box.layout, sid)) == {}


def test_a_filing_filed_after_the_runs_as_of_date_refuses_the_summary(served):
    """Adversarial review M1 / rule 5: fetched under 2026-11-30, the release of 2026-10-27 is in
    the draft when the analyst moves the as-of date to 2026-10-01; the summary is refused, so no
    digest is issued and nothing can be submitted."""
    sid = served.fetched()
    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    got = served.call("POST", f"/api/submissions/{sid}/summary", answers_as_of("2026-10-01")).json()
    assert got == {
        "error": (
            f"Filed after the as-of date 2026-10-01: {name} (filed 2026-10-27). Remove it, or "
            "set a later as-of date."
        )
    }
    assert served.call(
        "POST", f"/api/submissions/{sid}/summary", answers_as_of("2026-10-27")
    ).json()["digest"]

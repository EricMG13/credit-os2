"""SEC filings at run start, the origins kept for the run: at Submit, on carry and resume, and on
the Evidence page (`public_origin`, `credit_os.evidence`); ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rule 8. Helpers and fixtures:
tests/public_filings_fixtures.py; expected values are written by hand.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import io
import json
import shutil
import threading
import urllib.parse
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

import pytest
from public_filings_fixtures import (
    CIK,
    Q3_RESULTS,
    RELEASE,
    RELEASE_BODY,
    RELEASE_PATH,
    answers_as_of,
    fetch_doc,
    new_submission,
    txt_origin,
)

from deploy_workflow import public_origin
from deploy_workflow.credit_os.evidence import fetched_origins
from deploy_workflow.run_start import public_sources, submissions

pytest_plugins = ["inbox_fixtures", "public_filings_fixtures"]


def test_submit_keeps_the_origins_for_the_run_and_evidence_reads_them_from_the_drop(box):
    layout = box.layout
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    sealed = submissions.seal(layout, sid)
    with public_sources.kept_for_run(layout, "run-1", sealed, "2026-12-01"):
        pass
    kept = public_origin.run_file(layout.engine, "run-1")
    assert [origin.name for origin in public_origin.loads(kept.read_bytes())] == [name]
    # The launcher pins the HTML filing as its text pages: `<name>.jsonl`, the text's hash.
    pinned = {f"{name}.jsonl": {"sha256": "a" * 64}}
    assert fetched_origins(layout.engine, "run-1", pinned) == {}  # no drop folder yet
    (layout.drops / "run-1").parent.mkdir(parents=True, exist_ok=True)
    sealed.rename(layout.drops / "run-1")
    shown = fetched_origins(layout.engine, "run-1", pinned)
    assert set(shown) == {f"{name}.jsonl"}
    assert shown[f"{name}.jsonl"]["accession"] == Q3_RESULTS
    assert shown[f"{name}.jsonl"]["sha256"] == hashlib.sha256(RELEASE_BODY).hexdigest()
    (layout.drops / "run-1" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}").write_bytes(b"x")
    assert fetched_origins(layout.engine, "run-1", pinned) == {}


def test_a_failed_record_save_removes_the_runs_origins_again(box):
    layout = box.layout
    sid = new_submission(box)
    fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30")
    sealed = submissions.seal(layout, sid)
    with (
        pytest.raises(RuntimeError),
        public_sources.kept_for_run(layout, "run-2", sealed, "2026-12-01"),
    ):
        raise RuntimeError("the record could not be saved")
    assert not public_origin.run_file(layout.engine, "run-2").exists()


def test_a_submission_with_no_fetched_file_keeps_nothing_for_its_run(box):
    sid = new_submission(box)
    sealed = submissions.seal(box.layout, sid)
    with public_sources.kept_for_run(box.layout, "run-3", sealed, "2026-12-01"):
        pass
    assert not (box.layout.engine / public_origin.FOLDER).exists()


def test_a_carry_keeps_the_earlier_runs_origins_and_a_resume_copies_them(box):
    layout = box.layout
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    sealed = submissions.seal(layout, sid)
    with public_sources.kept_for_run(layout, "run-4", sealed, "2026-12-01"):
        pass
    sealed.rename(layout.drops / "run-4")
    later = new_submission(box)
    carried = submissions.carry(layout, later, layout.drops / "run-4", [])
    assert name in carried["carried"]
    public_sources.carried(layout, later, "run-4")
    assert [row["name"] for row in public_sources.listed(layout, later)] == [name]
    public_origin.copy_run(layout.engine, "run-4", "run-5")
    pinned = {f"{name}.jsonl": {"sha256": "a" * 64}}
    assert fetched_origins(layout.engine, "run-5", pinned) == {}  # its own drop is not there yet
    (layout.drops / "run-5").mkdir()
    (layout.drops / "run-5" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}").write_bytes(RELEASE_BODY)
    assert set(fetched_origins(layout.engine, "run-5", pinned)) == {f"{name}.jsonl"}


def test_the_librarys_evidence_row_carries_the_origin_only_while_the_drop_holds_the_bytes(
    tmp_path,
):
    """Through the library store (``credit_os.store.workspace_store``): a run whose supplied HTML
    filing is pinned as ``<name>.jsonl``, its drop file and its kept origin record."""
    from library_fixtures import make_run

    from deploy_workflow.credit_os import store as library

    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    make_run(tmp_path, "run-a", supplied=(f"{name}.jsonl",), cp0_extra=f"- {name}.jsonl\n")
    drop = tmp_path / "drops" / "run-a" / f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    drop.parent.mkdir(parents=True)
    drop.write_bytes(RELEASE_BODY)
    origin = public_origin.Origin(
        name=name,
        sha256=hashlib.sha256(RELEASE_BODY).hexdigest(),
        provider="SEC EDGAR",
        url=f"https://www.sec.gov{RELEASE_PATH}",
        cik=CIK,
        accession=Q3_RESULTS,
        form="8-K",
        filed="2026-10-27",
        document=RELEASE,
        document_type="EX-99.1",
        fetched_at="2026-11-30T09:15:00Z",
    )
    kept = public_origin.run_file(tmp_path, "run-a")
    kept.parent.mkdir()
    kept.write_bytes(public_origin.dumps([origin]))
    row = {"id": "run-a", "name": "run-a", "sector": "", "period": "", "artifacts": []}

    def evidence() -> dict[str, Any]:
        result = library.workspace_store(tmp_path, {"real": [row], "issues": []})
        assert result["issues"] == []
        [source] = result["runs"]["run-a"]["evidence"]["sources"]
        return dict(source)

    assert evidence()["origin"] == {
        "sha256": hashlib.sha256(RELEASE_BODY).hexdigest(),
        "provider": "SEC EDGAR",
        "url": f"https://www.sec.gov{RELEASE_PATH}",
        "accession": Q3_RESULTS,
        "form": "8-K",
        "filed": "2026-10-27",
        "documentType": "EX-99.1",
        "fetchedAt": "2026-11-30T09:15:00Z",
    }
    drop.write_bytes(b"changed after the fetch")
    assert evidence()["origin"] is None


def test_a_file_named_after_a_fetched_text_file_gets_no_origin(tmp_path):
    """A security reviewer's probe: a fetched .txt is pinned under its own name; an uploaded
    `<that name>.jsonl` (a source the launcher reads too) must not take its origin, and the
    fetched file shows its origin only while pinned with the fetched hash."""
    body = b"Caesars third quarter results.\n"
    name = "SEC 8-K 2026-10-27 EX-99.1 ex991.txt"
    drop = tmp_path / "drops" / "r1"
    drop.mkdir(parents=True)
    (drop / name).write_bytes(body)
    (drop / f"{name}.jsonl").write_text('{"page": 1, "text": "Forged."}\n')
    kept = public_origin.run_file(tmp_path, "r1")
    kept.parent.mkdir()
    kept.write_bytes(public_origin.dumps([txt_origin(name, body)]))
    forged = {"sha256": hashlib.sha256(b"forged").hexdigest()}
    pinned = {name: {"sha256": hashlib.sha256(body).hexdigest()}, f"{name}.jsonl": forged}
    assert set(fetched_origins(tmp_path, "r1", pinned)) == {name}
    assert fetched_origins(tmp_path, "r1", {name: forged}) == {}


def test_only_html_is_pinned_under_its_text_pages_name():
    from deploy_workflow.owners.cpos_launch import CONVERTED_SUFFIXES

    assert public_origin.CONVERTED_SUFFIXES <= CONVERTED_SUFFIXES
    assert public_origin.pinned_name(txt_origin("a.txt", b"x")) == "a.txt"
    html = replace(txt_origin("a.htm", b"x"), url=f"https://www.sec.gov{RELEASE_PATH}")
    assert public_origin.pinned_name(html) == "a.htm.jsonl"


def test_submit_keeps_the_fetched_files_origin_for_the_run_and_a_carry_keeps_it_again(served):
    """Adversarial review M2: the summary names the fetched file, Submit keeps its origin for the
    run beside the drop that holds its bytes, and carrying that run keeps it for a new draft."""
    sid = served.fetched()
    name = f"SEC 8-K 2026-10-27 EX-99.1 {RELEASE}"
    answers = answers_as_of("2026-11-09")
    summary = served.call("POST", f"/api/submissions/{sid}/summary", answers).json()
    assert summary["error"] == "" and summary["digest"], summary
    assert [row["name"] for row in summary["public_sources"]] == [name]
    body = {"answers": answers, "digest": summary["digest"]}
    submitted = served.call("POST", f"/api/submissions/{sid}/submit", body)
    assert submitted.status == 200, submitted.body
    run_id = submitted.json()["run"]
    engine = served.root / "_engine"
    kept = public_origin.loads(public_origin.run_file(engine, run_id).read_bytes())
    assert [(o.name, o.accession, o.filed) for o in kept] == [(name, Q3_RESULTS, "2026-10-27")]
    assert (engine / "drops" / run_id / name).read_bytes() == RELEASE_BODY
    assert [o.name for o in public_origin.read_run(engine, run_id)] == [name]
    later = served.call("POST", "/api/submissions").json()["id"]
    carried = served.call("POST", f"/api/submissions/{later}/carry", {"run": run_id})
    assert carried.status == 200 and name in carried.json()["carried"], carried.body
    layout = served.watcher.layout
    assert [row["name"] for row in public_sources.listed(layout, later)] == [name]


# --- written records (`public-sources/2`, kind "written"): the market-sources fixtures ---------

MARKET = Path(__file__).parent / "fixtures" / "market-sources"
RATES = "Reference rates 2026-12-01.md"
RATES_SHA = "2de87bc1a8048592ba894344fb5d453cd7105cf1d88a6001b852ddc83690dc1d"
NYFED = "https://markets.newyorkfed.org/api/rates/secured/sofr/search.csv?startDate=2026-11-17&endDate=2026-12-01"
ECB = "https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT?format=csvdata&startPeriod=2026-11-17&endPeriod=2026-12-01"
BOE = "https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=17/Nov/2026&Dateto=01/Dec/2026&SeriesCodes=IUDSOIA&CSVF=TN&UsingCodes=Y"
ANSWER_FILES = {
    NYFED: "nyfed-sofr-2026-11-17_2026-12-01.csv",
    ECB: "ecb-estr-2026-11-17_2026-12-01.csv",
    BOE: "boe-sonia-2026-11-17_2026-12-01.csv",
}
ANSWER_SHAS = {
    NYFED: "042a0bbfa73921067c5f0776e0b73c040feb464f8d3af0fa515960ab696f7a15",
    ECB: "1329ab2805782454b6378db929df4356f3ceca227baa406b5d013e030273967b",
    BOE: "db159ce2589bad3cccc800f5d7befe2987e9c769a3f5cfc4d78be857b6be8ee4",
}
ANSWER_KEY = {
    "schema": "public-sources/2",
    "files": [
        {
            "kind": "written",
            "name": RATES,
            "sha256": RATES_SHA,
            "provider": "Reference rates",
            "as_of": "2026-12-01",
            "title": "Reference rates for a run as of 2026-12-01",
            "fetched_at": "2026-12-02T04:00:00Z",
            "answers": [
                {"url": url, "sha256": ANSWER_SHAS[url], "fetched_at": "2026-12-02T04:00:00Z"}
                for url in (NYFED, ECB, BOE)
            ],
        }
    ],
}
WRITTEN_ROW = ANSWER_KEY["files"][0]
OTHER_AS_OF = (
    "Written for another as-of date: Reference rates 2026-12-01.md (as of 2026-12-01). "
    "Remove it and add it again for 2026-11-20."
)


def _fixture_answers() -> dict[str, bytes]:
    return {ANSWER_SHAS[url]: (MARKET / name).read_bytes() for url, name in ANSWER_FILES.items()}


def _written(**change: Any) -> public_origin.Written:
    row = {**WRITTEN_ROW, **change}
    record = public_origin.parse(row)
    assert isinstance(record, public_origin.Written)
    return record


def _folder_with_rates(root: Path, *, answers: bool = True, name: str = RATES) -> Path:
    """A submission folder: ``files/<name>`` (the fixture), its record file and kept answers."""
    files = root / "files"
    files.mkdir(parents=True)
    (files / name).write_bytes((MARKET / RATES).read_bytes())
    record = public_origin.dumps([_written(name=name)])
    (root / public_origin.SUBMISSION_FILE).write_bytes(record)
    if answers:
        kept = public_origin.submission_answers(files)
        kept.mkdir()
        for sha, body in _fixture_answers().items():
            (kept / sha).write_bytes(body)
    return files


def test_the_fixtures_are_the_answer_keys_bytes_and_the_record_round_trips_exactly():
    assert hashlib.sha256((MARKET / RATES).read_bytes()).hexdigest() == RATES_SHA
    assert {s: hashlib.sha256(b).hexdigest() for s, b in _fixture_answers().items()} == {
        s: s for s in ANSWER_SHAS.values()
    }
    record = _written()
    raw = public_origin.dumps([record])
    assert json.loads(raw) == ANSWER_KEY
    assert public_origin.loads(raw) == [record]
    assert public_origin.dumps(public_origin.loads(raw)) == raw


def test_a_sec_record_in_a_v2_file_carries_kind_and_a_v1_file_reads_as_sec():
    origin = txt_origin("SEC x.txt", b"x")
    v2 = json.loads(public_origin.dumps([origin]))
    assert v2["files"] == [{**origin.as_json(), "kind": "sec"}]
    assert public_origin.loads(public_origin.dumps([origin])) == [origin]
    v1 = json.dumps({"schema": "public-sources/1", "files": [origin.as_json()]}).encode()
    assert public_origin.loads(v1) == [origin]
    with_kind = {"schema": "public-sources/1", "files": [{**origin.as_json(), "kind": "sec"}]}
    assert public_origin.loads(json.dumps(with_kind).encode()) == []
    assert public_origin.loads(json.dumps({**v2, "schema": "public-sources/3"}).encode()) == []
    no_kind = {"schema": "public-sources/2", "files": [origin.as_json()]}
    assert public_origin.loads(json.dumps(no_kind).encode()) == []


def _urls(*urls: str) -> dict[str, Any]:
    return {
        "answers": [
            {"url": url, "sha256": "a" * 64, "fetched_at": "2026-12-02T04:00:00Z"} for url in urls
        ]
    }


GLEIF_URL = "https://api.gleif.org/api/v1/lei-records?filter[isin]=US14913QWH81"
BAD_ROWS = [
    _urls("https://example.com/x.csv"),
    _urls("http://markets.newyorkfed.org/x.csv"),
    _urls("https://markets.newyorkfed.org.evil.com/x"),
    _urls("https://x@markets.newyorkfed.org/x"),
    _urls("https://markets.newyorkfed.org:443/x"),
    _urls("https://MARKETS.newyorkfed.org/x"),
    _urls("https://markets.newyorkfed.org./x"),
    _urls("https://markets.newyorkfed.org\\@evil.com/x"),
    _urls("https://markets.newyorkfed.org/x\ny"),
    _urls("https://markets.newyorkfed.org/x\ty"),
    _urls("https://markets.newyorkfed.org/x y"),
    _urls("https://markets.newyorkfed.org/x#frag"),
    _urls("https://markets.newyorkfed.org/" + "a" * 2048),
    _urls("https://markets.newyorkfed.org/é"),
    _urls("https://mаrkets.newyorkfed.org/x"),  # Cyrillic a
    _urls(NYFED, "https://example.com/x.csv"),  # one bad answer takes the record
    {"provider": "GLEIF"},  # GLEIF record with the rates hosts
    {**_urls(GLEIF_URL, NYFED), "provider": "GLEIF"},  # mixed providers' hosts
    {**_urls(GLEIF_URL)},  # GLEIF host under the Reference rates provider
    {"provider": "Elsewhere"},
    {"answers": []},
    {"answers": [WRITTEN_ROW["answers"][0]] * 31},
    {"answers": "none"},
    {"answers": [{**WRITTEN_ROW["answers"][0], "extra": "x"}]},
    {"answers": [{"url": NYFED, "sha256": ANSWER_SHAS[NYFED]}]},
    {"answers": [{**WRITTEN_ROW["answers"][0], "sha256": "z" * 64}]},
    {"answers": [{**WRITTEN_ROW["answers"][0], "sha256": "A" * 64}]},
    {"answers": [{**WRITTEN_ROW["answers"][0], "fetched_at": "yesterday"}]},
    {"answers": [{**WRITTEN_ROW["answers"][0], "url": 5}]},
    {"as_of": "2026-13-01"},
    {"as_of": "20261201"},
    {"as_of": "2026-W48-1"},
    {"as_of": 20261201},
    {"title": ""},
    {"title": " padded"},
    {"title": "two\nlines"},
    {"title": "t" * 201},
    {"sha256": "nope"},
    {"name": "../up.md"},
    {"fetched_at": "2026-12-02"},
    {"kind": "other"},
    {"extra": "x"},
    {"accession": "0001590895-26-00001"},  # a sec row (as today): the written rows are kept
]


@pytest.mark.parametrize("change", BAD_ROWS, ids=range(len(BAD_ROWS)))
def test_a_record_that_is_not_well_formed_is_left_out_and_the_rest_still_read(change):
    sec = txt_origin("SEC y.txt", b"y")
    sec_row = {**sec.as_json(), "kind": "sec"}
    bad = {**(sec_row if "accession" in change else WRITTEN_ROW), **change}
    assert public_origin.parse(bad) is None
    document = {"schema": "public-sources/2", "files": [bad, WRITTEN_ROW, sec_row]}
    assert public_origin.loads(json.dumps(document).encode()) == [_written(), sec]


def test_missing_keys_and_good_edge_values():
    row = dict(WRITTEN_ROW)
    del row["title"]
    assert public_origin.parse(row) is None
    assert _written(title="t" * 200, answers=_urls(GLEIF_URL)["answers"], provider="GLEIF")
    assert _written(answers=[WRITTEN_ROW["answers"][0]] * 30)
    zero = hashlib.sha256(b"").hexdigest()
    assert _written(answers=[{**WRITTEN_ROW["answers"][0], "sha256": zero}] * 2)


def test_every_record_of_a_name_that_appears_twice_in_a_file_is_left_out():
    sec = txt_origin(RATES, b"x")
    other = txt_origin("SEC z.txt", b"z")
    both = {"schema": "public-sources/2", "files": [WRITTEN_ROW, {**sec.as_json(), "kind": "sec"}]}
    assert public_origin.loads(json.dumps(both).encode()) == []
    both["files"].append({**other.as_json(), "kind": "sec"})
    assert public_origin.loads(json.dumps(both).encode()) == [other]


@pytest.mark.parametrize("run_id", ["run-1.json", "a.json"])
def test_a_run_id_ending_json_has_no_record_file_or_answers_folder(tmp_path, run_id):
    for path in (public_origin.run_file, public_origin.answers_folder):
        with pytest.raises(ValueError, match="not a run id"):
            path(tmp_path, run_id)
    assert (
        public_origin.answers_folder(tmp_path, "run-1")
        == tmp_path / "public_sources" / "run-1" / "answers"
    )


def _refused(check, *args):
    with pytest.raises(submissions.Refused) as refused:
        check(*args)
    return str(refused.value)


def test_the_written_file_refusals_have_the_exact_texts(tmp_path):
    other_as_of, no_answers = (
        submissions.refuse_written_for_other_as_of,
        submissions.refuse_written_answers_missing,
    )
    files = _folder_with_rates(tmp_path, answers=False)  # the as-of check ignores the answers
    assert _refused(other_as_of, files, "2026-11-20") == OTHER_AS_OF
    other_as_of(files, "2026-12-01")
    kept = f"Kept answers missing: {RATES}"
    assert _refused(no_answers, files) == f"{kept}. Remove it and add it again."
    later = _written(name="Reference rates 2026-12-05.md", as_of="2026-12-05")
    (files / later.name).write_bytes((MARKET / RATES).read_bytes())
    (tmp_path / public_origin.SUBMISSION_FILE).write_bytes(public_origin.dumps([_written(), later]))
    assert _refused(other_as_of, files, "2026-11-20") == (
        "Written for another as-of date: Reference rates 2026-12-01.md (as of 2026-12-01); "
        "Reference rates 2026-12-05.md (as of 2026-12-05). "
        "Remove them and add them again for 2026-11-20."
    )
    assert _refused(no_answers, files) == (f"{kept}; {later.name}. Remove them and add them again.")
    ok = _folder_with_rates(tmp_path / "ok")
    no_answers(ok)
    assert public_origin.submission_answers(ok) == tmp_path / "ok" / "public_sources_answers"
    assert [w.name for w in public_origin.submission_records(ok)] == [RATES]


def _rates_draft(box):
    sid = new_submission(box)
    body = (MARKET / RATES).read_bytes()
    submissions.add_file(box.layout, sid, RATES, io.BytesIO(body), len(body))
    return sid


def _rates_submission(box):
    """The fixture rate file with its record and answers, through the start page's writer."""
    sid = _rates_draft(box)
    public_sources.record(box.layout, sid, _written(), _fixture_answers())
    return sid


def _earlier_run(box, run_id="run-e"):
    """A submitted run whose kept records are the rate file's and its answers."""
    sealed = submissions.seal(box.layout, _rates_submission(box))
    with public_sources.kept_for_run(box.layout, run_id, sealed, "2026-12-01"):
        pass
    sealed.rename(box.layout.drops / run_id)


def test_submit_keeps_each_answers_bytes_beside_the_run_and_a_resume_copies_them_exactly(box):
    layout = box.layout
    sealed = submissions.seal(layout, _rates_submission(box))
    assert not any(p.name in ANSWER_SHAS.values() for p in sealed.rglob("*"))
    with (
        pytest.raises(RuntimeError),
        public_sources.kept_for_run(layout, "run-f", sealed, "2026-12-01"),
    ):
        raise RuntimeError("the record could not be saved")  # a failed Submit removes both
    assert not (layout.engine / "public_sources" / "run-f").exists()
    assert not public_origin.run_file(layout.engine, "run-f").exists()
    with public_sources.kept_for_run(layout, "run-w", sealed, "2026-12-01"):
        pass
    kept = public_origin.answers_folder(layout.engine, "run-w")
    assert kept == layout.engine / "public_sources" / "run-w" / "answers"
    assert {p.name: p.read_bytes() for p in kept.iterdir()} == _fixture_answers()
    assert not [p for p in (layout.engine / "drops").rglob("*") if p.name in ANSWER_SHAS.values()]
    sealed.rename(layout.drops / "run-w")
    public_origin.copy_run(layout.engine, "run-w", "run-x")
    copied = public_origin.answers_folder(layout.engine, "run-x")
    assert {p.name: p.read_bytes() for p in copied.iterdir()} == _fixture_answers()
    run_w = public_origin.run_file(layout.engine, "run-w")
    assert public_origin.run_file(layout.engine, "run-x").read_bytes() == run_w.read_bytes()
    (layout.drops / "run-x").mkdir()
    (layout.drops / "run-x" / RATES).write_bytes((MARKET / RATES).read_bytes())
    assert public_origin.read_run(layout.engine, "run-x") == [_written()]
    (copied / ANSWER_SHAS[ECB]).write_bytes(b"x")
    assert public_origin.read_run(layout.engine, "run-x") == []


@pytest.mark.parametrize("damage", ["changed", "link"])
def test_answers_that_are_changed_or_linked_are_not_held_and_the_keeping_refuses(box, damage):
    sealed = submissions.seal(box.layout, _rates_submission(box))
    answer = public_origin.submission_answers(sealed) / ANSWER_SHAS[NYFED]
    answer.unlink()
    if damage == "changed":
        answer.write_bytes(b"changed")
    else:
        answer.symlink_to(MARKET / ANSWER_FILES[NYFED])  # the right bytes, through a link
    assert public_origin.submission_records(sealed) == []
    with (
        pytest.raises(submissions.Refused, match="Kept answers missing"),
        public_sources.kept_for_run(box.layout, "run-m", sealed, "2026-12-01"),
    ):
        pass
    assert not (box.layout.engine / "public_sources").exists()


@pytest.mark.parametrize("case", ["wrong hash", "malformed", "no answers", "extra answer"])
def test_the_writer_refuses_a_record_its_answers_do_not_back_and_takes_the_file_with_it(box, case):
    sid, record, answers = _rates_draft(box), _written(), _fixture_answers()
    if case == "wrong hash":
        answers[ANSWER_SHAS[NYFED]] = b"other"
    elif case == "malformed":
        record = replace(record, provider="GLEIF")  # the rates hosts under GLEIF
    elif case == "no answers":
        answers = {}
    else:
        answers[hashlib.sha256(b"x").hexdigest()] = b"x"
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(box.layout, sid, record, answers)
    files = submissions.files_folder(box.layout, sid)
    assert not (files / RATES).exists()
    assert public_origin.read_file(files.parent / public_sources.MANIFEST) == []


def test_the_writer_still_records_when_the_submission_is_sealed_after_the_file_was_added(box):
    sid = new_submission(box)
    stored = submissions.add_file(box.layout, sid, "SEC x.txt", io.BytesIO(b"x"), 1)
    sealed = submissions.seal(box.layout, sid)
    public_sources.record(box.layout, sid, txt_origin(stored, b"x"))
    assert public_origin.read_file(sealed.parent / public_sources.MANIFEST) == [
        txt_origin(stored, b"x")
    ]


def _manifest_write_fails(monkeypatch):
    real = public_origin.write_atomic

    def failing(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", failing)


def test_a_failed_record_on_a_sealed_submission_takes_the_file_and_its_answers_with_it(
    box, monkeypatch
):
    """/code-review G2: sealed after the file was added, the manifest write fails."""
    sid = _rates_draft(box)
    sealed = submissions.seal(box.layout, sid)
    _manifest_write_fails(monkeypatch)
    with pytest.raises(submissions.Refused) as refused:
        public_sources.record(box.layout, sid, _written(), _fixture_answers())
    assert str(refused.value) == "The file was fetched but its origin could not be kept; try again."
    assert not (sealed / RATES).exists()
    assert not list(public_origin.submission_answers(sealed).iterdir())


def test_a_failed_record_keeps_an_answer_another_held_record_lists(box, monkeypatch):
    sid = _rates_submission(box)  # the held record lists all three answers
    other = _written(name="Other rates.md")
    submissions.add_file(box.layout, sid, "Other rates.md", io.BytesIO(b"o"), 1)
    _manifest_write_fails(monkeypatch)
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(box.layout, sid, other, _fixture_answers())
    kept = public_origin.submission_answers(submissions.files_folder(box.layout, sid))
    assert {p.name for p in kept.iterdir()} == set(ANSWER_SHAS.values())


def test_a_record_whose_name_is_not_text_is_refused_not_a_type_error(box):
    sid = _rates_draft(box)
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(box.layout, sid, replace(_written(), name=b"x"), _fixture_answers())


@pytest.mark.parametrize(
    "damage",
    ["missing", "changed", "link", "record link", "answers link", "run folder link", "target link"],
)
def test_a_copy_is_refused_when_an_earlier_answer_or_record_is_missing_changed_or_linked(
    tmp_path, damage
):
    earlier = public_origin.answers_folder(tmp_path, "run-1")
    earlier.mkdir(parents=True)
    for sha, body in _fixture_answers().items():
        (earlier / sha).write_bytes(body)
    run = public_origin.run_file(tmp_path, "run-1")
    run.write_bytes(public_origin.dumps([_written()]))
    victim, real = earlier / ANSWER_SHAS[ECB], tmp_path / "real"
    (tmp_path / "away").mkdir()
    if damage in ("missing", "changed", "link"):
        victim.unlink()
    if damage == "changed":
        victim.write_bytes(b"changed")
    if damage == "link":
        victim.symlink_to(MARKET / ANSWER_FILES[ECB])
    if damage == "record link":
        run.rename(real)
        run.symlink_to(real)
    if damage == "answers link":
        earlier.rename(real)
        earlier.symlink_to(real)
    if damage == "run folder link":
        earlier.parent.rename(real)
        earlier.parent.symlink_to(real)
    if damage == "target link":
        (tmp_path / "public_sources" / "run-2").symlink_to(tmp_path / "away")
    with pytest.raises(OSError, match="missing or changed|link"):
        public_origin.copy_run(tmp_path, "run-1", "run-2")
    assert not public_origin.run_file(tmp_path, "run-2").exists()
    assert list((tmp_path / "away").iterdir()) == []  # nothing written through a link


@pytest.mark.parametrize("where", ["record", "carried", "kept_for_run"])
def test_a_linked_folder_is_never_written_through(box, tmp_path, caplog, where):
    layout, away = box.layout, tmp_path / "away"
    away.mkdir()
    sid = _rates_draft(box) if where == "record" else new_submission(box)
    if where != "record":
        _earlier_run(box)
    answers = submissions.files_folder(layout, sid).parent / public_origin.SUBMISSION_ANSWERS
    if where == "record":
        answers.symlink_to(away)
        with pytest.raises(submissions.Refused):
            public_sources.record(layout, sid, _written(), _fixture_answers())
    if where == "carried":
        answers.symlink_to(away)
        submissions.carry(layout, sid, layout.drops / "run-e", [])
        public_sources.carried(layout, sid, "run-e")
        assert public_origin.read_file(answers.parent / public_sources.MANIFEST) == [_written()]
        with pytest.raises(submissions.Refused, match="Kept answers missing"):
            submissions.refuse_written_answers_missing(submissions.files_folder(layout, sid))
        assert "is a link" in caplog.text
    if where == "kept_for_run":
        (layout.engine / "public_sources" / "run-k").symlink_to(away)
        sealed = submissions.seal(layout, _rates_submission(box))
        with (
            pytest.raises(OSError, match="link"),
            public_sources.kept_for_run(layout, "run-k", sealed, "2026-12-01"),
        ):
            pass
    assert list(away.iterdir()) == []


def test_a_carry_brings_the_answers_and_leaves_out_a_record_whose_answer_is_lost(
    box, caplog, monkeypatch
):
    layout = box.layout
    _earlier_run(box)
    later, third = new_submission(box), new_submission(box)
    for sid in (later, third):
        submissions.carry(layout, sid, layout.drops / "run-e", [])
    public_sources.carried(layout, later, "run-e")
    files = submissions.files_folder(layout, later)
    assert [w.name for w in public_origin.submission_records(files)] == [RATES]
    assert {p.name: p.read_bytes() for p in public_origin.submission_answers(files).iterdir()} == (
        _fixture_answers()
    )
    assert public_sources.listed(layout, later) == []  # the SEC list is SEC records only
    monkeypatch.setattr(public_origin, "read_verified", lambda path, sha: None)  # lost since read
    public_sources.carried(layout, third, "run-e")
    files = submissions.files_folder(layout, third)
    assert public_origin.read_file(files.parent / public_sources.MANIFEST) == [_written()]
    with pytest.raises(submissions.Refused, match="Kept answers missing"):
        submissions.refuse_written_answers_missing(files)
    assert "missing or changed" in caplog.text


def test_a_v1_file_that_gains_nothing_from_a_carry_is_not_rewritten(box):
    layout, body = box.layout, b"sec body\n"
    origin = txt_origin("SEC x.txt", body)
    (layout.drops / "run-e").mkdir(parents=True)
    (layout.drops / "run-e" / "SEC x.txt").write_bytes(body)
    kept = public_origin.run_file(layout.engine, "run-e")
    kept.parent.mkdir(parents=True)
    kept.write_bytes(public_origin.dumps([origin]))
    sid = new_submission(box)
    submissions.add_file(layout, sid, "SEC x.txt", io.BytesIO(body), len(body))
    manifest = submissions.files_folder(layout, sid).parent / public_sources.MANIFEST
    v1 = json.dumps({"schema": "public-sources/1", "files": [origin.as_json()]}).encode()
    manifest.write_bytes(v1)
    public_sources.carried(layout, sid, "run-e")
    assert manifest.read_bytes() == v1


def test_a_failed_cleanup_is_logged_and_the_original_failure_is_raised(box, caplog):
    sealed = submissions.seal(box.layout, _rates_submission(box))
    with (
        mock.patch("shutil.rmtree", side_effect=OSError("busy")),
        pytest.raises(RuntimeError, match="body"),
        public_sources.kept_for_run(box.layout, "run-b", sealed, "2026-12-01"),
    ):
        raise RuntimeError("body")
    assert "busy" in caplog.text


def _served_draft(served, *, record):
    sid = served.call("POST", "/api/submissions").json()["id"]
    body = (MARKET / RATES).read_bytes()
    submissions.add_file(served.watcher.layout, sid, RATES, io.BytesIO(body), len(body))
    if record:
        public_sources.record(served.watcher.layout, sid, _written(), _fixture_answers())
    return sid


def _approved(served, sid, as_of):
    """The summary's reply for the draft, as the body Submit takes (its digest and the answers)."""
    answers = answers_as_of(as_of)
    summary = served.call("POST", f"/api/submissions/{sid}/summary", answers).json()
    return {"answers": answers, "digest": summary.get("digest"), "error": summary["error"]}


@pytest.mark.parametrize(
    ("as_of", "damage", "expected"),
    [
        ("2026-11-20", False, OTHER_AS_OF),
        ("2026-12-01", True, f"Kept answers missing: {RATES}. Remove it and add it again."),
    ],
)
def test_the_summary_refuses_a_written_file_for_another_date_or_without_its_answers(
    served, as_of, damage, expected
):
    sid = _served_draft(served, record=True)
    if damage:
        kept = public_origin.submission_answers(
            submissions.files_folder(served.watcher.layout, sid)
        )
        shutil.rmtree(kept)
    assert _approved(served, sid, as_of) == {
        "answers": answers_as_of(as_of),
        "digest": None,
        "error": expected,
    }


def test_submit_refuses_a_written_file_carried_in_for_another_date_after_the_summary(served):
    """Adversarial review M1: the draft is as of 2026-11-20; a carry after its summary adds the
    rates record for 2026-12-01; Submit with that summary's digest is refused and keeps nothing."""
    first = _served_draft(served, record=True)
    sent = _approved(served, first, "2026-12-01")
    run_a = served.call("POST", f"/api/submissions/{first}/submit", sent).json()["run"]
    draft = _served_draft(served, record=False)
    sent = _approved(served, draft, "2026-11-20")
    assert sent["error"] == "" and sent["digest"], sent
    assert served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a}).status == 200
    kept = served.root / "_engine" / "public_sources"
    before = {p.name for p in kept.iterdir()}
    refused = served.call("POST", f"/api/submissions/{draft}/submit", sent)
    assert refused.status == 400 and OTHER_AS_OF in refused.body.decode(), refused.body
    assert {p.name for p in kept.iterdir()} == before


def test_submit_refuses_a_carry_that_lands_between_its_recheck_and_the_keeping(served, monkeypatch):
    """Review R1: the carry's record lands after Submit's first check and before the run's
    records are kept; the keeping itself refuses it (answer key 4's text) and keeps nothing."""
    layout = served.watcher.layout
    first = _served_draft(served, record=True)
    sent = _approved(served, first, "2026-12-01")
    run_a = served.call("POST", f"/api/submissions/{first}/submit", sent).json()["run"]
    draft = _served_draft(served, record=False)
    sent = _approved(served, draft, "2026-11-20")
    assert sent["error"] == "" and sent["digest"], sent
    submissions.carry(layout, draft, layout.drops / run_a, [])
    real = public_sources.kept_for_run

    def late(lay, run_id, sealed, as_of):
        public_sources.carried(lay, draft, run_a)  # the carry request's second half, now
        return real(lay, run_id, sealed, as_of)

    monkeypatch.setattr(public_sources, "kept_for_run", late)
    kept = served.root / "_engine" / "public_sources"
    before = {p.name for p in kept.iterdir()}
    refused = served.call("POST", f"/api/submissions/{draft}/submit", sent)
    assert refused.status == 400 and json.loads(refused.body)["error"] == OTHER_AS_OF, refused.body
    assert {p.name for p in kept.iterdir()} == before


def test_a_run_folder_that_is_a_link_gives_no_written_record(tmp_path):
    real = tmp_path / "elsewhere"
    (real / "answers").mkdir(parents=True)
    for sha, body in _fixture_answers().items():
        (real / "answers" / sha).write_bytes(body)
    (tmp_path / "public_sources").mkdir()
    (tmp_path / "public_sources" / "run-1").symlink_to(real)
    public_origin.run_file(tmp_path, "run-1").write_bytes(public_origin.dumps([_written()]))
    (tmp_path / "drops" / "run-1").mkdir(parents=True)
    (tmp_path / "drops" / "run-1" / RATES).write_bytes((MARKET / RATES).read_bytes())
    assert public_origin.read_run(tmp_path, "run-1") == []


def test_a_written_file_has_its_origin_on_evidence_only_while_its_bytes_are_held(tmp_path):
    drop = tmp_path / "drops" / "run-w"
    drop.mkdir(parents=True)
    (drop / RATES).write_bytes((MARKET / RATES).read_bytes())
    public_origin.run_file(tmp_path, "run-w").parent.mkdir(parents=True)
    public_origin.run_file(tmp_path, "run-w").write_bytes(public_origin.dumps([_written()]))
    kept = public_origin.answers_folder(tmp_path, "run-w")
    kept.mkdir(parents=True)
    for sha, body in _fixture_answers().items():
        (kept / sha).write_bytes(body)
    pinned = {RATES: {"sha256": RATES_SHA}}
    assert fetched_origins(tmp_path, "run-w", pinned) == {
        RATES: {
            "kind": "written",
            "sha256": RATES_SHA,
            "provider": "Reference rates",
            "asOf": "2026-12-01",
            "title": "Reference rates for a run as of 2026-12-01",
            "fetchedAt": "2026-12-02T04:00:00Z",
            "answers": [
                {"url": u, "sha256": ANSWER_SHAS[u], "fetchedAt": "2026-12-02T04:00:00Z"}
                for u in (NYFED, ECB, BOE)
            ],
        }
    }
    assert fetched_origins(tmp_path, "run-w", {}) == {}  # not pinned: no origin
    (drop / RATES).write_bytes(b"changed")
    assert fetched_origins(tmp_path, "run-w", pinned) == {}


def _plan(old_id: str) -> Any:
    return SimpleNamespace(source_record=SimpleNamespace(id=old_id), reference_portfolio_files=())


@pytest.mark.parametrize("old_id, new_id", [("run-e", "run-n.json"), ("run-o.json", "run-n")])
def test_a_resume_whose_run_id_the_records_cannot_name_is_refused_before_anything_is_staged(
    box, old_id, new_id
):
    with pytest.raises(submissions.Refused, match="unknown run"):
        submissions.stage_resume_files(box.layout, _plan(old_id), new_id)
    assert not list(box.layout.drops.glob("*")) and not list(box.layout.runs.glob("*"))


@pytest.mark.parametrize("where", ["resume", "kept_for_run"])
def test_the_records_folder_itself_being_a_link_is_refused_and_nothing_is_written_through(
    box, tmp_path, where
):
    away = tmp_path / "away"
    away.mkdir()
    (box.layout.engine / public_origin.FOLDER).symlink_to(away)
    if where == "resume":
        with pytest.raises(submissions.Refused, match="symbolic link"):
            submissions.stage_resume_files(box.layout, _plan("run-e"), "run-n")
    else:
        sealed = submissions.seal(box.layout, _rates_submission(box))
        with (
            pytest.raises(OSError, match="link"),
            public_sources.kept_for_run(box.layout, "run-k", sealed, "2026-12-01"),
        ):
            pass
    assert list(away.iterdir()) == []


def test_a_record_with_a_field_of_the_wrong_type_takes_the_file_with_it(box):
    sid = _rates_draft(box)
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(
            box.layout, sid, replace(_written(), title=b"bytes"), _fixture_answers()
        )
    assert not (submissions.files_folder(box.layout, sid) / RATES).exists()


@pytest.mark.parametrize("taken", ["folder", "file"])
def test_a_resume_never_touches_records_already_kept_under_its_new_id(box, taken):
    kept = box.layout.engine / public_origin.FOLDER
    (kept / "run-n").mkdir(parents=True)
    (kept / "run-n" / "x").write_bytes(b"mine")
    if taken == "file":
        (kept / "run-n.json").write_bytes(b"mine")
    with pytest.raises(submissions.Refused, match="already exists"):
        submissions.stage_resume_files(box.layout, _plan("run-e"), "run-n")
    assert (kept / "run-n" / "x").read_bytes() == b"mine"
    assert taken != "file" or (kept / "run-n.json").read_bytes() == b"mine"


@pytest.mark.parametrize("taken", ["folder", "file"])
def test_keeping_for_a_run_that_already_has_records_refuses_and_removes_nothing(box, taken):
    layout = box.layout
    sealed = submissions.seal(layout, _rates_submission(box))
    kept = layout.engine / public_origin.FOLDER
    kept.mkdir(parents=True)
    mine = kept / "run-k" if taken == "folder" else kept / "run-k.json"
    if taken == "folder":
        mine.mkdir()
        mine = mine / "x"
    mine.write_bytes(b"mine")
    with (
        pytest.raises(OSError, match="already has kept records"),
        public_sources.kept_for_run(layout, "run-k", sealed, "2026-12-01"),
    ):
        pass
    assert mine.read_bytes() == b"mine"


# --- S3 round 3: a carry refuses a written file whose record cannot come, before any copy --------
STUCK = (
    f"Cannot be carried with its origin: {RATES}. "
    "Leave it out of the carry, or add it again from its source."
)
UNREADABLE = "The earlier run's origin records cannot be read, so its files cannot be carried."


def _run_a(served, *, sec=False):
    layout = served.watcher.layout
    first = _served_draft(served, record=True)
    if sec:
        body = b"sec filing body\n"
        submissions.add_file(layout, first, "SEC x.txt", io.BytesIO(body), len(body))
        public_sources.record(layout, first, txt_origin("SEC x.txt", body))
    sent = _approved(served, first, "2026-12-01")
    sent.pop("error")
    return served.call("POST", f"/api/submissions/{first}/submit", sent).json()["run"]


def _bare_draft(served):
    draft = _served_draft(served, record=False)
    submissions.remove_file(served.watcher.layout, draft, RATES)
    return draft


def _held(layout, sid):
    files = submissions.files_folder(layout, sid)
    return sorted(p.relative_to(files).as_posix() for p in files.rglob("*") if p.is_file())


def test_f2_a_carry_is_refused_before_copying_a_written_file_whose_record_cannot_come(served):
    layout = served.watcher.layout
    run_a = _run_a(served)
    (public_origin.answers_folder(layout.engine, run_a) / ANSWER_SHAS[ECB]).unlink()
    draft = _bare_draft(served)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    assert (reply.status, json.loads(reply.body)["error"]) == (400, STUCK)
    assert _held(layout, draft) == []
    left = served.call(
        "POST", f"/api/submissions/{draft}/carry", {"run": run_a, "leave_out": [RATES]}
    )
    assert (left.status, left.json()) == (200, {"carried": [], "kept": []})
    assert _held(layout, draft) == []


@pytest.mark.parametrize("cause", ["unreadable", "link"])
def test_p9_a_carry_is_refused_when_the_earlier_runs_records_cannot_be_read(
    served, monkeypatch, tmp_path, cause
):
    layout = served.watcher.layout
    run_a = _run_a(served)
    record = public_origin.run_file(layout.engine, run_a)
    if cause == "link":
        record.rename(tmp_path / "real.json")
        record.symlink_to(tmp_path / "real.json")
    else:
        original = Path.read_bytes
        monkeypatch.setattr(
            Path,
            "read_bytes",
            lambda self: (
                (_ for _ in ()).throw(OSError("eio")) if self == record else original(self)
            ),
        )
    draft = _bare_draft(served)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    assert (reply.status, json.loads(reply.body)["error"]) == (400, UNREADABLE)
    assert _held(layout, draft) == []


def test_p10_a_failed_carry_and_its_retry_never_leave_the_rates_file_in_the_draft(
    served, monkeypatch
):
    layout = served.watcher.layout
    run_a = _run_a(served, sec=True)
    (public_origin.answers_folder(layout.engine, run_a) / ANSWER_SHAS[ECB]).unlink()
    draft = _bare_draft(served)
    real = public_origin.write_atomic

    def failing(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", failing)
    one = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    monkeypatch.setattr(public_origin, "write_atomic", real)
    assert RATES not in _held(layout, draft), one.body
    two = served.call(
        "POST", f"/api/submissions/{draft}/carry", {"run": run_a, "leave_out": [RATES]}
    )
    assert (two.status, two.json()) == (200, {"carried": ["SEC x.txt"], "kept": []})
    assert _held(layout, draft) == ["SEC x.txt"]


def test_p3_a_seal_during_the_carry_still_leaves_the_rates_file_with_its_record(
    served, monkeypatch
):
    """The answer is lost after the carry's check and a stale Submit seals before the records are
    carried: the record still comes, so the draft (as of 2026-11-20) is refused."""
    layout = served.watcher.layout
    run_a = _run_a(served)
    draft = _bare_draft(served)
    notes = b"# Issuer notes\n\nRevenue grew.\n"
    submissions.add_file(layout, draft, "Issuer notes.md", io.BytesIO(notes), len(notes))
    stale = _approved(served, draft, "2026-11-20")
    stale.pop("error")
    sealed, go_on, outcome = threading.Event(), threading.Event(), {}
    real_record_for, real_carried = served.watcher._record_for, public_sources.carried

    def slow_record_for(*args, **kwargs):
        sealed.set()
        go_on.wait(10)
        return real_record_for(*args, **kwargs)

    def submit():
        outcome["submit"] = served.call("POST", f"/api/submissions/{draft}/submit", stale)

    thread = threading.Thread(target=submit)

    def late_carried(*args, **kwargs):
        (public_origin.answers_folder(layout.engine, run_a) / ANSWER_SHAS[ECB]).unlink()
        thread.start()
        sealed.wait(10)
        try:
            return real_carried(*args, **kwargs)
        finally:
            go_on.set()

    monkeypatch.setattr(served.watcher, "_record_for", slow_record_for)
    monkeypatch.setattr(public_sources, "carried", late_carried)
    served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    thread.join(10)
    monkeypatch.setattr(served.watcher, "_record_for", real_record_for)
    assert outcome["submit"].status == 400  # the stale digest; the draft is unsealed again
    files = submissions.files_folder(layout, draft)
    assert files.name == "files"
    assert [r.name for r in public_origin.read_file(files.parent / public_sources.MANIFEST)] == [
        RATES
    ]
    assert _approved(served, draft, "2026-11-20")["error"] == OTHER_AS_OF


def test_f3_a_seal_during_a_failed_record_still_removes_the_file_from_where_it_now_is(
    box, monkeypatch
):
    """The record fails after a seal moved the files: the file is removed where it now is."""
    sid = _rates_draft(box)

    def seals_then_fails(*args, **kwargs):
        submissions.seal(box.layout, sid)
        raise ValueError("fails after the seal")

    monkeypatch.setattr(public_sources, "_checked", seals_then_fails)
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(box.layout, sid, _written(), _fixture_answers())
    assert not (submissions.files_folder(box.layout, sid) / RATES).exists()


def test_f4_a_failed_record_does_not_remove_a_different_file_stored_under_the_name(box):
    sid = _rates_draft(box)
    path = submissions.files_folder(box.layout, sid) / RATES
    path.write_bytes(b"someone else's file")
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(
            box.layout, sid, replace(_written(), title=b"bytes"), _fixture_answers()
        )
    assert path.read_bytes() == b"someone else's file"


def test_a_carry_from_a_run_id_the_records_cannot_name_is_refused_not_a_server_error(served):
    draft = _bare_draft(served)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": "run-o.json"})
    assert (reply.status, reply.json()) == (404, {"error": "unknown run"})


# --- S3-1 root-cause fix: a carry writes the run's origin records before it copies any file ---

COPY_FAILED = "The earlier run's origin records could not be copied; try again."
CARRY_RUNNING = "Another carry onto this draft is still running; try again when it has finished."


def _recorded_names(layout, sid):
    files = submissions.files_folder(layout, sid)
    return {r.name for r in public_origin.read_file(files.parent / public_sources.MANIFEST)}


def _run_without_record(served, run_id):
    engine = served.root / "_engine"
    drop = engine / "drops" / run_id
    held = {r.name for r in public_origin.read_run(engine, run_id, answers=False)}
    return [n for n in (RATES,) if (drop / n).is_file() and n not in held]


def _summary_then_submit(served, sid, as_of):
    got = _approved(served, sid, as_of)
    if not got["digest"]:
        return got["error"], None
    sent = served.call(
        "POST",
        f"/api/submissions/{sid}/submit",
        {"answers": got["answers"], "digest": got["digest"]},
    )
    return got["error"], sent.json().get("run") if sent.status == 200 else None


def test_m1_r1_a_carry_whose_records_cannot_be_written_copies_nothing(served, monkeypatch):
    layout = served.watcher.layout
    run_a = _run_a(served)
    draft = _bare_draft(served)
    real = public_origin.write_atomic

    def failing(path, data):
        if path.name == public_sources.MANIFEST:
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", failing)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    monkeypatch.setattr(public_origin, "write_atomic", real)
    assert (reply.status, reply.json()["error"]) == (400, COPY_FAILED)
    assert _held(layout, draft) == []


def test_m1_r3b_a_seal_before_carried_finds_the_rate_files_record(served, monkeypatch):
    run_a = _run_a(served)
    draft = _bare_draft(served)
    real_carried, seen = public_sources.carried, {}

    def late_carried(layout, sid, run_id):
        seen["outcome"] = _summary_then_submit(served, sid, "2026-11-20")
        return real_carried(layout, sid, run_id)

    monkeypatch.setattr(public_sources, "carried", late_carried)
    served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    error, run_b = seen["outcome"]
    assert error == OTHER_AS_OF
    assert run_b is None or _run_without_record(served, run_b) == []


def test_m1_r9_a_seal_between_two_copies_leaves_each_copy_with_its_record(served, monkeypatch):
    layout = served.watcher.layout
    run_a = _run_a(served, sec=True)
    draft = _bare_draft(served)
    real_add, seen = submissions.add_file, {}

    def add_then_submit(lay, sid, name, body, length):
        stored = real_add(lay, sid, name, body, length)
        if name == RATES and "outcome" not in seen:
            seen["outcome"] = _summary_then_submit(served, sid, "2026-11-20")
        return stored

    monkeypatch.setattr(submissions, "add_file", add_then_submit)
    served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    error, run_b = seen["outcome"]
    assert error == OTHER_AS_OF
    assert run_b is None or _run_without_record(served, run_b) == []
    # Without Submit: a seal after the first copy keeps the copy's record beside the sealed folder.
    draft2 = _bare_draft(served)
    seen.clear()

    def add_then_seal(lay, sid, name, body, length):
        stored = real_add(lay, sid, name, body, length)
        if name == RATES and "sealed" not in seen:
            seen["sealed"] = submissions.seal(lay, sid)
        return stored

    monkeypatch.setattr(submissions, "add_file", add_then_seal)
    served.call("POST", f"/api/submissions/{draft2}/carry", {"run": run_a})
    assert RATES in _recorded_names(layout, draft2)
    with pytest.raises(submissions.Refused) as refused:
        submissions.refuse_written_for_other_as_of(seen["sealed"], "2026-11-20")
    assert OTHER_AS_OF in str(refused.value)


def test_i2_a_carry_keeps_the_drafts_complete_record_of_a_kept_file(served):
    layout = served.watcher.layout
    run_a = _run_a(served)
    other = {
        "url": BOE,
        "sha256": hashlib.sha256(b"other answer").hexdigest(),
        "fetched_at": "2026-12-02T04:00:00Z",
    }
    mine = _written()
    theirs = _written(answers=[*(a.__dict__ for a in mine.answers[:2]), other])
    assert theirs != mine and theirs.sha256 == mine.sha256
    public_origin.run_file(layout.engine, run_a).write_bytes(public_origin.dumps([theirs]))
    draft = _served_draft(served, record=True)
    assert _approved(served, draft, "2026-12-01")["error"] == ""
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    assert reply.status == 200 and reply.json()["kept"] == [RATES], reply.body
    files = submissions.files_folder(layout, draft)
    manifest = public_origin.read_file(files.parent / public_sources.MANIFEST)
    assert manifest == [mine]
    assert _approved(served, draft, "2026-12-01")["error"] == ""


@pytest.mark.parametrize("damage", ["malformed row", "name twice"])
def test_i3_a_carry_from_a_run_whose_records_lose_a_row_is_refused(served, damage):
    layout = served.watcher.layout
    run_a = _run_a(served)
    path = public_origin.run_file(layout.engine, run_a)
    document = json.loads(path.read_bytes())
    row = document["files"][0]
    document["files"] = [{**row, "title": ""}] if damage == "malformed row" else [row, row]
    path.write_text(json.dumps(document))
    draft = _bare_draft(served)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    assert (reply.status, reply.json().get("error")) == (400, UNREADABLE)
    assert RATES not in _held(layout, draft)


@pytest.mark.parametrize("bad", ["nope", "A" * 64, ""])
def test_i4_a_record_with_a_malformed_hash_takes_its_file_with_it(box, bad):
    sid = _rates_draft(box)
    with pytest.raises(submissions.Refused, match="origin could not be kept"):
        public_sources.record(box.layout, sid, replace(_written(), sha256=bad), _fixture_answers())
    assert not (submissions.files_folder(box.layout, sid) / RATES).exists()


def _run_with_other_rates(served):
    """A run holding RATES with other bytes and its own complete written record (2026-12-01)."""
    layout = served.watcher.layout
    sid = served.call("POST", "/api/submissions").json()["id"]
    body = (MARKET / RATES).read_bytes() + b"\n<!-- revised -->\n"
    submissions.add_file(layout, sid, RATES, io.BytesIO(body), len(body))
    public_sources.record(
        layout, sid, _written(sha256=hashlib.sha256(body).hexdigest()), _fixture_answers()
    )
    sent = _approved(served, sid, "2026-12-01")
    assert sent.pop("error") == "", sent
    return served.call("POST", f"/api/submissions/{sid}/submit", sent).json()["run"]


def test_c1_two_carries_on_one_draft_never_interleave(served, monkeypatch):
    """Carry A holds the draft's carry from its records to its ``carried``; carry B (another run,
    same name, other bytes) waits, so A's pre-written record is never replaced before A copies."""
    run_a, run_b = _run_a(served), _run_with_other_rates(served)
    draft = _bare_draft(served)
    real_records, real_carried = public_sources.carry_records, public_sources.carried
    b_recorded, release_b, seen = threading.Event(), threading.Event(), {}

    def carry_b():
        seen["b"] = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_b})

    thread = threading.Thread(target=carry_b, daemon=True)

    def records(lay, sid, run_id, names, stuck):
        real_records(lay, sid, run_id, names, stuck)
        if run_id == run_b:
            b_recorded.set()
            release_b.wait(20)
        else:
            thread.start()
            b_recorded.wait(1)  # B gets its chance to write its record; capped, no loop

    def carried(lay, sid, run_id):
        if run_id == run_a and "outcome" not in seen:
            seen["state"] = public_origin.file_held(
                public_origin.read_file(
                    submissions.files_folder(lay, sid).parent / public_sources.MANIFEST
                ),
                submissions.files_folder(lay, sid),
            )
            seen["outcome"] = _summary_then_submit(served, sid, "2026-11-20")
        return real_carried(lay, sid, run_id)

    monkeypatch.setattr(public_sources, "carry_records", records)
    monkeypatch.setattr(public_sources, "carried", carried)
    served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    release_b.set()
    thread.join(30)
    error, run_new = seen["outcome"]
    assert [r.name for r in seen["state"]] == [RATES]  # the copy is held with its record
    assert error == OTHER_AS_OF
    assert run_new is None or _run_without_record(served, run_new) == []


def test_c1_a_carry_that_copies_a_file_whose_record_another_carry_keeps_removes_it(served):
    """Carry A holds the draft (its record written, not yet copied); carry B onto the same draft
    is refused before it copies anything, so no copy stays without a matching record."""
    layout = served.watcher.layout
    run_a, run_b = _run_a(served), _run_with_other_rates(served)
    draft = _bare_draft(served)
    with public_sources.carrying(draft):
        public_sources.carry_records(layout, draft, run_a, [RATES], [])
        reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_b})
    assert (reply.status, reply.json()["error"]) == (400, CARRY_RUNNING)
    assert RATES not in _held(layout, draft)
    assert _recorded_names(layout, draft) == {RATES}  # A's record, for A's copy to come


# --- S3-1 C1 root fix: one carry per draft at a time ---


def _observe(layout, sid):
    """(RATES present in the draft, RATES held under a record for its bytes)."""
    files = submissions.files_folder(layout, sid)
    manifest = public_origin.read_file(files.parent / public_sources.MANIFEST)
    held = RATES in {r.name for r in public_origin.file_held(manifest, files)}
    return RATES in _held(layout, sid), held


C1_ORDERS = [
    "a_copies_first",
    "a_first_carried_write_fails",
    "b_copies_first",
    "b_first_remove_fails",
]


class _TwoCarries:
    """Carry A (run A) and carry B (run B, same rate file name, other bytes) onto one draft, ordered
    by events (each wait capped at 20 s): who copies first, and which step fails."""

    def __init__(self, served, monkeypatch, order):
        self.served, self.mp, self.order = served, monkeypatch, order
        self.run_a, self.run_b = _run_a(served), _run_with_other_rates(served)
        self.draft = _bare_draft(served)
        self.layout = served.watcher.layout
        self.real = SimpleNamespace(
            records=public_sources.carry_records,
            carried=public_sources.carried,
            carry=submissions.carry,
            remove=submissions.remove_file,
        )
        self.b_step, self.release_b, self.b_done = (threading.Event() for _ in range(3))
        self.got: dict[str, Any] = {}
        self.seen: list[tuple[Any, ...]] = []
        self.thread = threading.Thread(target=self.carry_b, daemon=True)

    def window(self, label):
        present, held = _observe(self.layout, self.draft)
        error, run_new = _summary_then_submit(self.served, self.draft, "2026-11-20")
        lost = _run_without_record(self.served, run_new) if run_new else None
        self.seen.append((label, present, held, error, run_new, lost))

    def carry_b(self):
        failing = self.order == "b_first_remove_fails"
        if failing:
            self.mp.setattr(submissions, "remove_file", self.failing_remove)
        try:
            self.got["b"] = self.post(self.run_b)
        finally:
            if failing:
                self.mp.setattr(submissions, "remove_file", self.real.remove)
            self.b_step.set()
            self.b_done.set()

    @staticmethod
    def failing_remove(lay, sid, name):
        raise OSError("busy")

    def post(self, run):
        return self.served.call("POST", f"/api/submissions/{self.draft}/carry", {"run": run})

    def records(self, lay, sid, run_id, names, stuck):
        self.real.records(lay, sid, run_id, names, stuck)
        a_first = self.order.startswith("a_")
        if run_id == self.run_b and a_first:
            self.b_step.set()
            self.release_b.wait(20)  # B copies only after A's whole carry
        elif run_id == self.run_a:
            self.thread.start()
            assert (self.b_step if a_first else self.b_done).wait(20)

    def carry(self, lay, sid, source, *rest):
        result = self.real.carry(lay, sid, source, *rest)
        if self.run_b in str(source) and self.order.startswith("b_"):
            self.window("after B's copies")
        return result

    def carried(self, lay, sid, run_id):
        if run_id != self.run_a:
            return self.real.carried(lay, sid, run_id)
        if self.order == "a_copies_first" and not self.seen:
            self.window("after A's copies")
        if self.order != "a_first_carried_write_fails":
            return self.real.carried(lay, sid, run_id)
        real_write = public_origin.write_atomic

        def write(path, data):
            if path.name == public_sources.MANIFEST:
                raise OSError("disk full")
            real_write(path, data)

        self.mp.setattr(public_origin, "write_atomic", write)
        try:
            return self.real.carried(lay, sid, run_id)
        finally:
            self.mp.setattr(public_origin, "write_atomic", real_write)

    def run(self):
        self.mp.setattr(public_sources, "carry_records", self.records)
        self.mp.setattr(public_sources, "carried", self.carried)
        self.mp.setattr(submissions, "carry", self.carry)
        self.got["a"] = self.post(self.run_a)
        self.release_b.set()
        self.thread.join(30)
        sealed = any(s[4] for s in self.seen)  # a run was made in the window: the draft is gone
        end = None if sealed else _observe(self.layout, self.draft)
        if not sealed:
            self.window("after both")
        return end


@pytest.mark.parametrize("order", C1_ORDERS)
def test_c1_two_carries_on_one_name_leave_the_file_under_its_record(served, monkeypatch, order):
    """Two overlapping carries (runs A and B, same name, other bytes, each with a complete record)
    in every order: a present rate file always has a matching record, the 2026-11-20 summary is
    refused, no run holds the file without its record, and a 200 naming it keeps it in the draft."""
    carries = _TwoCarries(served, monkeypatch, order)
    end = carries.run()
    detail = (order, carries.got["a"].body[:160], carries.got["b"].body[:160], end, carries.seen)
    for _label, present, held, error, run_new, lost in carries.seen:
        assert not present or held, detail
        assert run_new is None or lost == [], detail
        assert error == OTHER_AS_OF, detail
    for reply in carries.got.values():
        if reply.status == 200 and end is not None:
            body = reply.json()
            if RATES in body["carried"] or RATES in body["kept"]:
                assert end[0], detail  # the file the carry reported is in the draft


def test_c1_a_carry_never_removes_an_upload_that_replaced_its_copy(served, monkeypatch):
    """An analyst upload that replaces the carried rate file after its copy keeps its bytes."""
    run_a = _run_a(served)
    draft = _bare_draft(served)
    layout = served.watcher.layout
    real_add = submissions.add_file
    mine = b"# my own rates note\n"
    seen = {}

    def add(lay, sid, name, body, length):
        stored = real_add(lay, sid, name, body, length)
        if isinstance(body, submissions._Carried) and stored == RATES and "up" not in seen:
            seen["up"] = real_add(lay, sid, RATES, io.BytesIO(mine), len(mine))
        return stored

    monkeypatch.setattr(submissions, "add_file", add)
    got = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    path = submissions.files_folder(layout, draft) / RATES
    assert seen.get("up") == RATES, (got.status, got.body[:200])
    assert path.is_file() and path.read_bytes() == mine, (got.status, got.body[:200])


@pytest.mark.parametrize("where", ["copy", "carried"])
def test_c1_a_failed_carry_does_not_block_the_next(served, monkeypatch, where):
    """A carry that fails part-way leaves nothing that blocks the next carry onto the draft."""
    run_a, run_b = _run_a(served), _run_with_other_rates(served)
    draft = _bare_draft(served)
    layout = served.watcher.layout

    def boom(*args, **kwargs):
        raise OSError("boom")

    target = {"copy": (submissions, "add_file"), "carried": (public_sources, "carried")}[where]
    with monkeypatch.context() as m:
        m.setattr(*target, boom)
        with contextlib.suppress(OSError, http.client.HTTPException):
            # the OSError escapes the handler: a 500 or a dropped connection
            served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    for name in submissions.listing(submissions.files_folder(layout, draft)):
        submissions.remove_file(layout, draft, name)
    got = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_b})
    assert got.status == 200, got.body
    assert _observe(layout, draft) == (True, True)


# --- #329 code review: a fetch's record never replaces a carried file's; one strict read ---


def test_a_fetch_record_landing_after_a_whole_carry_leaves_the_carried_files_record(served):
    layout = served.watcher.layout
    run_a = _run_a(served)
    run_sha = next(
        r.sha256
        for r in public_origin.read_file(public_origin.run_file(layout.engine, run_a))
        if r.name == RATES
    )
    draft = _bare_draft(served)
    other = b"fetched other bytes\n"
    submissions.add_file(layout, draft, RATES, io.BytesIO(other), len(other))  # fetch step 1
    query = urllib.parse.urlencode({"name": RATES})
    assert served.call("DELETE", f"/api/submissions/{draft}/files?{query}").status == 200
    assert served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a}).status == 200
    with pytest.raises(public_sources.Refused):  # fetch step 2: the file is no longer its bytes
        public_sources.record(layout, draft, txt_origin(RATES, other))
    path = submissions.files_folder(layout, draft) / RATES
    assert hashlib.sha256(path.read_bytes()).hexdigest() == run_sha  # the carry's file stays
    assert _approved(served, draft, "2026-11-20")["error"] == OTHER_AS_OF


def test_a_fetch_record_is_refused_while_a_carry_onto_the_draft_runs(served):
    layout = served.watcher.layout
    draft = _bare_draft(served)
    body = b"fetched other bytes\n"
    submissions.add_file(layout, draft, RATES, io.BytesIO(body), len(body))
    with public_sources.carrying(draft), pytest.raises(public_sources.Refused):
        public_sources.record(layout, draft, txt_origin(RATES, body))
    assert _held(layout, draft) == []  # its own file is taken; nothing else was there


def test_c2_a_record_file_that_loses_a_row_after_the_strict_read_is_not_read_again(
    served, monkeypatch
):
    run_a = _run_a(served)
    draft = _bare_draft(served)
    real = public_sources.uncarried

    def then_damaged(layout_, run_id, drop):
        stuck = real(layout_, run_id, drop)
        path = public_origin.run_file(layout_.engine, run_id)
        doc = json.loads(path.read_bytes())
        doc["files"].append(dict(doc["files"][0]))  # the same name twice: loads drops both
        path.write_text(json.dumps(doc))
        return stuck

    monkeypatch.setattr(public_sources, "uncarried", then_damaged)
    reply = served.call("POST", f"/api/submissions/{draft}/carry", {"run": run_a})
    summary = _approved(served, draft, "2026-11-20")
    assert reply.status == 400 or summary["error"] == OTHER_AS_OF, (reply.body, summary)

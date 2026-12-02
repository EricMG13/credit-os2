"""SEC filings at run start, the origins kept for the run: at Submit, on carry and resume, and on
the Evidence page (`public_origin`, `credit_os.evidence`); ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rule 8. Helpers and fixtures:
tests/public_filings_fixtures.py; expected values are written by hand.
"""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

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
    with public_sources.kept_for_run(layout, "run-1", sealed):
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
    with pytest.raises(RuntimeError), public_sources.kept_for_run(layout, "run-2", sealed):
        raise RuntimeError("the record could not be saved")
    assert not public_origin.run_file(layout.engine, "run-2").exists()


def test_a_submission_with_no_fetched_file_keeps_nothing_for_its_run(box):
    sid = new_submission(box)
    sealed = submissions.seal(box.layout, sid)
    with public_sources.kept_for_run(box.layout, "run-3", sealed):
        pass
    assert not (box.layout.engine / public_origin.FOLDER).exists()


def test_a_carry_keeps_the_earlier_runs_origins_and_a_resume_copies_them(box):
    layout = box.layout
    sid = new_submission(box)
    name = fetch_doc(box, sid, Q3_RESULTS, RELEASE, "2026-11-30").json()["name"]
    sealed = submissions.seal(layout, sid)
    with public_sources.kept_for_run(layout, "run-4", sealed):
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
]


@pytest.mark.parametrize("change", BAD_ROWS, ids=range(len(BAD_ROWS)))
def test_a_written_record_that_is_not_well_formed_is_left_out_and_the_rest_still_read(change):
    sec = txt_origin("SEC y.txt", b"y")
    bad = {**WRITTEN_ROW, **change}
    assert public_origin.parse(bad) is None
    document = {
        "schema": "public-sources/2",
        "files": [bad, WRITTEN_ROW, {**sec.as_json(), "kind": "sec"}],
    }
    assert public_origin.loads(json.dumps(document).encode()) == [_written(), sec]


def test_missing_keys_and_good_edge_values_and_a_bad_sec_row():
    row = dict(WRITTEN_ROW)
    del row["title"]
    assert public_origin.parse(row) is None
    assert _written(title="t" * 200, answers=_urls(GLEIF_URL)["answers"], provider="GLEIF")
    assert _written(answers=[WRITTEN_ROW["answers"][0]] * 30)
    zero = hashlib.sha256(b"").hexdigest()
    assert _written(answers=[{**WRITTEN_ROW["answers"][0], "sha256": zero}] * 2)
    sec = {**txt_origin("SEC y.txt", b"y").as_json(), "kind": "sec"}
    bad = {**sec, "accession": "0001590895-26-00001"}
    assert public_origin.parse(bad) is None


def test_answers_stay_beside_the_submissions_files(tmp_path):
    files = _folder_with_rates(tmp_path)
    assert public_origin.submission_answers(files) == tmp_path / "public_sources_answers"
    assert [w.name for w in public_origin.submission_records(files)] == [RATES]
    next(public_origin.submission_answers(files).iterdir()).write_bytes(b"changed")
    assert public_origin.submission_records(files) == []
    assert [w.name for w in public_origin.submission_records(files, answers=False)] == [RATES]


def test_a_written_file_for_another_as_of_date_is_refused_with_the_exact_text(tmp_path):
    files = _folder_with_rates(tmp_path / "a", answers=False)  # answers do not matter here
    with pytest.raises(submissions.Refused) as one:
        submissions.refuse_written_for_other_as_of(files, "2026-11-20")
    assert str(one.value) == OTHER_AS_OF
    submissions.refuse_written_for_other_as_of(files, "2026-12-01")
    later = _written(name="Reference rates 2026-12-05.md", as_of="2026-12-05")
    (files / later.name).write_bytes((MARKET / RATES).read_bytes())
    held = [_written(), later.__class__(**{**later.__dict__, "sha256": RATES_SHA})]
    (files.parent / public_origin.SUBMISSION_FILE).write_bytes(public_origin.dumps(held))
    with pytest.raises(submissions.Refused) as two:
        submissions.refuse_written_for_other_as_of(files, "2026-11-20")
    assert str(two.value) == (
        "Written for another as-of date: Reference rates 2026-12-01.md (as of 2026-12-01); "
        "Reference rates 2026-12-05.md (as of 2026-12-05). "
        "Remove them and add them again for 2026-11-20."
    )


def test_kept_answers_missing_is_refused_with_the_exact_text(tmp_path):
    files = _folder_with_rates(tmp_path, answers=False)
    with pytest.raises(submissions.Refused) as one:
        submissions.refuse_written_answers_missing(files)
    assert str(one.value) == f"Kept answers missing: {RATES}. Remove it and add it again."
    other = _written(name="Other rates.md")
    (files / other.name).write_bytes((MARKET / RATES).read_bytes())
    raw = public_origin.dumps([_written(), _written(name=other.name)])
    (tmp_path / public_origin.SUBMISSION_FILE).write_bytes(raw)
    with pytest.raises(submissions.Refused) as two:
        submissions.refuse_written_answers_missing(files)
    assert str(two.value) == (
        f"Kept answers missing: Other rates.md; {RATES}. Remove them and add them again."
    )
    _folder_with_rates(tmp_path / "ok")
    submissions.refuse_written_answers_missing(tmp_path / "ok" / "files")


def _rates_submission(box):
    """A submission holding the fixture rate file with its record and answers, through the
    start page's writer; the answer bytes are the fixtures'."""
    sid = new_submission(box)
    body = (MARKET / RATES).read_bytes()
    submissions.add_file(box.layout, sid, RATES, io.BytesIO(body), len(body))
    public_sources.record(box.layout, sid, _written(), _fixture_answers())
    return sid


def test_submit_keeps_each_answers_bytes_beside_the_run_and_a_resume_copies_them_exactly(box):
    layout = box.layout
    sid = _rates_submission(box)
    sealed = submissions.seal(layout, sid)
    assert not any(p.name in ANSWER_SHAS.values() for p in sealed.rglob("*"))
    with public_sources.kept_for_run(layout, "run-w", sealed):
        pass
    kept = public_origin.answers_folder(layout.engine, "run-w")
    assert kept == layout.engine / "public_sources" / "run-w" / "answers"
    assert {p.name: p.read_bytes() for p in kept.iterdir()} == _fixture_answers()
    assert not (layout.engine / "drops").exists() or not any(
        (layout.engine / "drops").rglob(next(iter(ANSWER_SHAS.values())))
    )
    sealed.rename(layout.drops / "run-w")
    public_origin.copy_run(layout.engine, "run-w", "run-x")
    copied = public_origin.answers_folder(layout.engine, "run-x")
    assert {p.name: p.read_bytes() for p in copied.iterdir()} == _fixture_answers()
    assert public_origin.run_file(layout.engine, "run-x").read_bytes() == (
        public_origin.run_file(layout.engine, "run-w").read_bytes()
    )
    (layout.drops / "run-x").mkdir()
    (layout.drops / "run-x" / RATES).write_bytes((MARKET / RATES).read_bytes())
    assert public_origin.read_run(layout.engine, "run-x") == [_written()]
    (copied / ANSWER_SHAS[ECB]).write_bytes(b"x")
    assert public_origin.read_run(layout.engine, "run-x") == []


def test_a_failed_submit_removes_the_answers_too(box):
    sealed = submissions.seal(box.layout, _rates_submission(box))
    with pytest.raises(RuntimeError), public_sources.kept_for_run(box.layout, "run-f", sealed):
        raise RuntimeError("the record could not be saved")
    assert not (box.layout.engine / "public_sources" / "run-f").exists()
    assert not public_origin.run_file(box.layout.engine, "run-f").exists()


def test_answers_that_do_not_match_their_hash_are_not_kept_for_the_run(box, caplog):
    sid = _rates_submission(box)
    answers = public_origin.submission_answers(submissions.files_folder(box.layout, sid))
    (answers / ANSWER_SHAS[BOE]).write_bytes(b"changed")
    sealed = submissions.seal(box.layout, sid)
    with public_sources.kept_for_run(box.layout, "run-m", sealed):
        pass
    assert not (box.layout.engine / "public_sources").exists()
    assert "answers missing" in caplog.text


def test_a_symlinked_answer_is_not_held_or_kept(tmp_path, box):
    files = _folder_with_rates(tmp_path)
    link = public_origin.submission_answers(files) / ANSWER_SHAS[NYFED]
    link.unlink()
    link.symlink_to(MARKET / ANSWER_FILES[NYFED])  # the right bytes, through a link
    assert public_origin.submission_records(files) == []
    sealed = submissions.seal(box.layout, _rates_submission(box))
    kept = public_origin.submission_answers(sealed) / ANSWER_SHAS[NYFED]
    kept.unlink()
    kept.symlink_to(MARKET / ANSWER_FILES[NYFED])
    with public_sources.kept_for_run(box.layout, "run-l", sealed):
        pass
    assert not (box.layout.engine / "public_sources").exists()


def test_the_writer_refuses_an_answer_kept_under_a_hash_that_is_not_its_own(box):
    sid = new_submission(box)
    with pytest.raises(ValueError, match="SHA-256"):
        public_sources.record(box.layout, sid, _written(), {ANSWER_SHAS[NYFED]: b"other"})


@pytest.mark.parametrize("damage", ["missing", "changed", "link"])
def test_a_copy_is_refused_when_an_earlier_answer_is_missing_changed_or_linked(tmp_path, damage):
    earlier = public_origin.answers_folder(tmp_path, "run-1")
    earlier.mkdir(parents=True)
    for sha, body in _fixture_answers().items():
        (earlier / sha).write_bytes(body)
    run = public_origin.run_file(tmp_path, "run-1")
    run.write_bytes(public_origin.dumps([_written()]))
    victim = earlier / ANSWER_SHAS[ECB]
    victim.unlink()
    if damage == "changed":
        victim.write_bytes(b"changed")
    if damage == "link":
        victim.symlink_to(MARKET / ANSWER_FILES[ECB])
    with pytest.raises(OSError, match="missing or changed"):
        public_origin.copy_run(tmp_path, "run-1", "run-2")
    assert not public_origin.run_file(tmp_path, "run-2").exists()
    linked = tmp_path / "public_sources" / "run-3.json"
    linked.symlink_to(run)
    with pytest.raises(OSError, match="link"):
        public_origin.copy_run(tmp_path, "run-3", "run-4")


def test_a_carry_brings_the_answers_and_a_v1_file_that_gains_nothing_is_not_rewritten(box):
    layout = box.layout
    sealed = submissions.seal(layout, _rates_submission(box))
    with public_sources.kept_for_run(layout, "run-c", sealed):
        pass
    sealed.rename(layout.drops / "run-c")
    later = new_submission(box)
    submissions.carry(layout, later, layout.drops / "run-c", [])
    public_sources.carried(layout, later, "run-c")
    files = submissions.files_folder(layout, later)
    assert [w.name for w in public_origin.submission_records(files)] == [RATES]
    assert {p.name: p.read_bytes() for p in public_origin.submission_answers(files).iterdir()} == (
        _fixture_answers()
    )
    assert public_sources.listed(layout, later) == []  # the SEC list is SEC records only
    v1 = json.dumps({"schema": "public-sources/1", "files": []}).encode()
    third = new_submission(box)
    manifest = submissions.files_folder(layout, third).parent / public_sources.MANIFEST
    manifest.write_bytes(v1)
    public_sources.carried(layout, third, "run-c")
    assert manifest.read_bytes() == v1

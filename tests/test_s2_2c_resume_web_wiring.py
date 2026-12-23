"""Offline regressions for independently staged web artifacts and Signal authority."""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from threading import Barrier

import pytest
from inbox_fixtures import layout, pump, settings, status
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
from test_cpdr_open_fetch_pdf import _build_synthetic_pdf
from test_cpdr_two_pass import CopilotFakeAdapter, _handoff_doc
from test_cpdr_websearch import TAVILY_KEY, FakePostNet, _runtime
from test_cpos_news_pack_isolation import VE, _seed_matrix
from test_handoff_cpnews_web_budget import _tavily_hits
from test_handoff_loop import GOOD, Adapter, check, task, turn
from test_weblookup import UA_ENV, UA_VALUE, FakeNet, ok

from deploy_vii.pdf_text import pypdf_reader_context
from deploy_workflow.handoff_contract import (
    AdmittedSignalItem,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model import handoff
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.owners import cpos
from deploy_workflow.research import pdf_extract, weblookup
from deploy_workflow.research.contracts import ResearchError
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]

COUNTER = "search_counts.json"
INDEX = "index.jsonl"
ASSET_ERROR = "web lookup artifacts are missing or invalid"
SEC_URL = "https://www.sec.gov/Archives/edgar/data/1/filing.pdf"


def test_web_counter_only(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    raw = b'{"CP-DR": 15}\n'
    (web / "search_counts.json").write_bytes(raw)
    assert submissions._verify_live_web_folder(tmp_path, require_search_counts=True) == (
        ("search_counts.json", hashlib.sha256(raw).hexdigest()),
    )
    shutil.rmtree(web)
    assert submissions._verify_live_web_folder(tmp_path) == ()
    assert submissions._verify_live_web_folder(tmp_path, require_search_counts=True) is None


@pytest.mark.parametrize("before_turn", [False, True])
def test_task_authority_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before_turn: bool
) -> None:
    root = tmp_path / "workspace"
    ids, store_id = _seed_matrix(root)
    source_id = ids["v1"]
    admitted = AdmittedSignalSet(
        store_id,
        (AdmittedSignalItem(source_id, VE, "vendor-email://spglobal.com", True, 1, 1),),
    )
    reply = turn(ToolCall("write", "write_handoff", {"markdown": GOOD.decode()}))
    adapter = Adapter(replace(reply, raw=b"Provider reply must not be retained"))
    sent = adapter.complete

    def revoke() -> None:
        with closing(sqlite3.connect(root / "signal" / "signal.db")) as db, db:
            db.execute("UPDATE sources SET ai_permitted=0, ai_epoch=2 WHERE id=?", (source_id,))

    def revoke_then_reply(request, **identity):
        revoke()
        return sent(request, **identity)

    monkeypatch.setattr(adapter, "complete", revoke_then_reply)
    live = tmp_path / "live"
    executor = handoff.HandoffExecutor(
        live,
        adapter=adapter,
        cap_usd=Decimal(10),
        check=check,
        signal_authority_verifier=cpos.make_signal_authority_verifier(root),
    )
    if before_turn:
        revoke()
    with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
        executor(replace(task(), admitted_signal=admitted))
    assert not list((live / "raw").rglob("*.json"))
    assert not list(live.rglob("1.draft.md"))
    if before_turn:
        assert not adapter.requests
        assert not list(live.rglob("0.request.json"))
        assert not list(live.rglob("0.response.json"))
        return
    assert len(adapter.requests) == 1
    [receipt] = live.rglob("0.response.json")
    response = json.loads(receipt.read_bytes())
    assert response["kind"] == "revoked_after_dispatch"
    assert set(response) == {"kind", "error_class", "reservation_id"}


def test_parallel_tasks_keep_separate_authority(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    root = tmp_path / "workspace"
    ids, store_id = _seed_matrix(root)
    vendor = AdmittedSignalItem(ids["v1"], VE, "vendor-email://spglobal.com", True, 1, 1)
    news = AdmittedSignalItem(ids["n1"], "news", "https://ft.com/rss", False, 1, 1)
    filing = AdmittedSignalItem(ids["f1"], "filing", "https://sec.gov/1", False, 1, 1)
    reply = turn(ToolCall("write", "write_handoff", {"markdown": GOOD.decode()}))
    adapter = Adapter(reply, reply)
    sent = adapter.complete
    dispatch = Barrier(2, timeout=10)
    committed = Barrier(2, timeout=10)

    def reply_after_commit(request, **identity):
        dispatch.wait()
        if json.loads(request.messages[1].text)["module_id"] == "CP-2":
            with closing(sqlite3.connect(root / "signal" / "signal.db")) as db, db:
                db.execute("UPDATE sources SET ai_epoch=2 WHERE id=?", (vendor.source_id,))
        committed.wait()
        return sent(request, **identity)

    monkeypatch.setattr(adapter, "complete", reply_after_commit)
    executor = handoff.HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(20),
        check=check,
        max_output_tokens=256,
        signal_authority_verifier=cpos.make_signal_authority_verifier(root),
        admitted_signal={"CP-2": AdmittedSignalSet(store_id, (filing,))},
    )
    cp2 = replace(task(), admitted_signal=AdmittedSignalSet(store_id, (vendor,)))
    cp3 = replace(task(), module_id="CP-3", admitted_signal=AdmittedSignalSet(store_id, (news,)))
    with ThreadPoolExecutor(max_workers=2) as workers:
        revoked = workers.submit(executor, cp2)
        unaffected = workers.submit(executor, cp3)
        assert unaffected.result(timeout=15) == GOOD
        with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
            revoked.result(timeout=15)


def test_stale_executor_cannot_reset_deleted_counter(tmp_path: Path) -> None:
    def executor() -> handoff.HandoffExecutor:
        return handoff.HandoffExecutor(
            tmp_path,
            adapter=CopilotFakeAdapter(),
            cap_usd=Decimal(10),
            check=check,
            web_lookup="on",
            host_web_search=True,
        )

    first, stale = executor(), executor()
    researching = replace(task(), module_id="CP-DR")
    first._enter()
    try:
        first._init_module_tools(researching, tmp_path)
    finally:
        first._leave()
    assert json.loads((tmp_path / "loop.json").read_bytes())["web_search_accounting"] == (
        "search_counts/1"
    )
    (tmp_path / "web/search_counts.json").unlink()
    stale._enter()
    try:
        with pytest.raises(ResearchError, match="search_counts.json is missing"):
            stale._init_module_tools(researching, tmp_path)
    finally:
        stale._leave()
    assert not (tmp_path / "web/search_counts.json").exists()


def test_marker_sync_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    executor = handoff.HandoffExecutor(
        tmp_path, adapter=Adapter(), cap_usd=Decimal(10), check=check
    )
    real_sync = handoff.fsync_directory
    attempts: list[Path] = []

    def sync(path: Path) -> None:
        attempts.append(path)
        assert not executor._search_counts_initialized
        if len(attempts) == 1:
            raise OSError("interrupted directory sync")
        real_sync(path)

    monkeypatch.setattr(handoff, "fsync_directory", sync)
    with pytest.raises(OSError, match="interrupted directory sync"):
        executor._mark_web_search_accounting()
    assert not executor._search_counts_initialized
    executor._mark_web_search_accounting()
    assert attempts == [tmp_path, tmp_path]
    assert executor._search_counts_initialized


def test_raw_pack_filename_retains_unicode_and_supports_wrapping() -> None:
    raw = '"Run-local email (first\u2028report.eml)"\r\nRun-local email\n(\nsecond.eml)'
    prose: list[str] = []
    files: list[str] = []
    handoff._protect_raw_news_pack_text(raw, prose, files)
    assert "Run-local email (first\u2028report.eml)" in prose
    assert files == ["first\u2028report.eml", "second.eml"]


@pytest.fixture
def stopped_public_run(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
):
    from test_run_fault_resume import _upload_and_submit, _write_test_launcher

    case_kind = "synthetic" if getattr(request, "param", 0) == "synthetic" else "public"
    searches = getattr(request, "param", 0) if case_kind == "public" else 0
    # it makes a stopped run as one made one module at a time
    monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", "1")
    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"fail_on": "CP-DR", "billed_usd": "0", "searches_before_failure": searches}),
    )
    launcher = _write_test_launcher(root)
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", case_kind=case_kind
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    lay = layout(root)
    [old] = runs.load_all(lay)
    live = lay.runs / old.id / "live"
    return lay, old.id, live, searches


def _search_tools(live: Path) -> handoff.ModuleTools:
    network = FakePostNet(handler=lambda _host, _path: _tavily_hits(("Public filing", SEC_URL)))
    researching = replace(task(), module_id="CP-DR")
    runtime = _runtime(network, env={SEARCH_API_KEY_ENV: TAVILY_KEY})
    budget = weblookup.RunWebBudget(live / "web")
    scope = weblookup.RunScope(live, researching.run.as_of, "CP-DR")
    return handoff.ModuleTools(
        researching,
        live,
        check,
        lookup=weblookup.WebLookup(scope, runtime, budget=budget),
        lookup_dir=live,
        search_client=WebSearchClient(runtime, researching.run.as_of, max_searches=16),
        run_budget=budget,
    )


@pytest.mark.parametrize("stopped_public_run", [5, 15], indirect=True)
def test_registered_resume_binds_unaccepted_searches(stopped_public_run) -> None:
    lay, old_id, live, count = stopped_public_run
    web = live / "web"
    loop = live / "loop.json"
    assert json.loads(loop.read_bytes())["web_search_accounting"] == "search_counts/1"
    assert weblookup.read_search_counts(web) == {"CP-DR": count, "CP-NEWS": 0}, (
        (live / "calls.jsonl").read_text().splitlines()[-1]
    )
    plan = submissions.inspect_resume(lay, old_id)
    raw = f'{{"CP-DR": {count}, "CP-NEWS": 0}}\n'.encode()
    assert "CP-0" in {h.module_id for h in plan.accepted}
    assert plan.remaining[0] == "CP-DR"
    assert plan.live_web_files == ((COUNTER, hashlib.sha256(raw).hexdigest()),)
    _, staged, _ = submissions.stage_resume_files(lay, plan, f"resumed-{count}")
    assert (staged / "live/web" / COUNTER).read_bytes() == raw
    assert not (staged / "live/web" / INDEX).exists()
    network = FakePostNet(handler=lambda _host, _path: _tavily_hits(("Public filing", SEC_URL)))
    executor = handoff.HandoffExecutor(
        staged / "live",
        adapter=CopilotFakeAdapter(),
        cap_usd=plan.cap,
        check=check,
        web_lookup="on",
        host_web_search=True,
        lookup_runtime=_runtime(network, env={SEARCH_API_KEY_ENV: TAVILY_KEY}),
        planned_modules=plan.ordered,
    )
    workflow = cpos.HandoffPlan.model_validate_json((live.parent / "workflow.json").read_bytes())
    researching = replace(task(), run=workflow.run, module_id=plan.remaining[0])
    with executor.shared_budget():
        resumed_tools = executor._init_module_tools(researching, staged / "live")
        query = {"query": "TransDigm issuer filing"}
        for _ in range(16 - count):
            assert resumed_tools.call("web_search", query).startswith("<<<SEARCH ")
        assert resumed_tools.call("web_search", query) == (
            "ERROR: the run's search budget of 16 web searches is spent"
        )
    assert len(network.post_requests) == 16 - count
    assert weblookup.read_search_counts(staged / "live/web") == {"CP-DR": 16, "CP-NEWS": 0}

    (web / COUNTER).write_text('{"CP-DR": 16, "CP-NEWS": 0}\n')
    changed = submissions.inspect_resume(lay, old_id)
    assert changed.accepted == plan.accepted and changed.digest != plan.digest
    with pytest.raises(submissions.Refused, match="changed while staging"):
        submissions.stage_resume_files(lay, plan, "changed-after-preview")
    shutil.rmtree(web)
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)
    metadata = json.loads(loop.read_bytes())
    for invalid in (None, "search_counts/2", True, 1, []):
        loop.write_text(json.dumps({**metadata, "web_search_accounting": invalid}))
        with pytest.raises(submissions.Refused, match="accounting version"):
            submissions.inspect_resume(lay, old_id)
    metadata.pop("web_search_accounting")
    loop.write_text(json.dumps(metadata))
    assert submissions.inspect_resume(lay, old_id).live_web_files == ()


def test_marked_resume_requires_planned_counter(stopped_public_run) -> None:
    lay, old_id, live, _ = stopped_public_run
    for counts in ({}, {"CP-NEWS": 5}):
        (live / "web" / COUNTER).write_text(json.dumps(counts))
        with pytest.raises(submissions.Refused, match=ASSET_ERROR):
            submissions.inspect_resume(lay, old_id)


@pytest.mark.parametrize("stopped_public_run", ["synthetic"], indirect=True)
def test_marked_lookup_off_resume_requires_planned_counter(stopped_public_run) -> None:
    lay, old_id, live, _ = stopped_public_run
    loop = live / "loop.json"
    metadata = json.loads(loop.read_bytes())
    loop.write_text(json.dumps({**metadata, "web_search_accounting": "search_counts/1"}))
    web = live / "web"
    web.mkdir(exist_ok=True)
    counter = web / COUNTER
    counter.write_text('{"CP-DR": 0, "CP-NEWS": 0}')
    plan = submissions.inspect_resume(lay, old_id)
    assert not plan.web_lookup
    assert "CP-DR" in plan.ordered
    counter.write_text('{"CP-NEWS": 0}')
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)


@pytest.mark.parametrize("stopped_public_run", ["synthetic"], indirect=True)
def test_lookup_off_resume_binds_existing_web_files(stopped_public_run) -> None:
    lay, old_id, live, _ = stopped_public_run
    metadata = json.loads((live / "loop.json").read_bytes())
    assert metadata.get("web_lookup", False) is False
    assert "web_search_accounting" not in metadata
    web = live / "web"
    web.mkdir(exist_ok=True)
    raw = b'{"CP-DR": 4}'
    (web / COUNTER).write_bytes(raw)
    plan = submissions.inspect_resume(lay, old_id)
    assert plan.live_web_files == ((COUNTER, hashlib.sha256(raw).hexdigest()),)
    (web / COUNTER).write_bytes(b'{"CP-DR": 5}')
    assert submissions.inspect_resume(lay, old_id).digest != plan.digest
    (web / COUNTER).write_bytes(b"invalid")
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)


def _write_pdf(web: Path, body: bytes, sidecar: bytes, *, legacy: bool = False) -> str:
    sha = hashlib.sha256(body).hexdigest()
    row = {
        "source_id": f"web-{sha[:12]}",
        "url": SEC_URL,
        "final_url": SEC_URL,
        "fetched_at": "2024-09-30T00:00:00Z",
        "sha256": sha,
        "bytes": len(body),
        "content_type": "application/pdf",
        "page_date": "2024-09-29",
        "page_date_source": "header",
        "cutoff": "2024-09-30",
        "status": "usable",
        "tool": "fetch_page",
        "module": "CP-DR",
    }
    if not legacy:
        row["pdf_text_sha256"] = hashlib.sha256(sidecar).hexdigest()
    (web / f"{sha}.pdf").write_bytes(body)
    (web / f"{sha}.pdf.txt").write_bytes(sidecar)
    (web / INDEX).write_text(json.dumps(row) + "\n", encoding="utf-8")
    return sha


def test_registered_resume_stages_sec_pdf_and_counter(stopped_public_run) -> None:
    lay, old_id, live, _ = stopped_public_run
    web = live / "web"
    body = _build_synthetic_pdf(["Leverage ended at 2.1x."])
    text = b"Leverage ended at 2.1x."
    network = FakeNet(handler=lambda _host, _path: ok(body, "application/pdf"))
    lookup = weblookup.WebLookup(
        weblookup.RunScope(live, task().run.as_of, "CP-DR", frozenset({"www.sec.gov"})),
        _runtime(network, env={UA_ENV: UA_VALUE}),
    )
    row = lookup.fetch_page(SEC_URL)
    assert isinstance(row, weblookup.Retained), row
    sha = hashlib.sha256(body).hexdigest()
    assert row.sha256 == sha and row.pdf_text_sha256 == hashlib.sha256(text).hexdigest()
    plan = submissions.inspect_resume(lay, old_id)
    _, staged, _ = submissions.stage_resume_files(lay, plan, "resumed-sec")
    copied = staged / "live/web"
    assert {p.name for p in copied.iterdir()} == {COUNTER, INDEX, f"{sha}.pdf", f"{sha}.pdf.txt"}
    assert (copied / f"{sha}.pdf").read_bytes() == body
    assert (copied / f"{sha}.pdf.txt").read_bytes() == text
    assert weblookup.read_search_counts(copied) == {"CP-DR": 0, "CP-NEWS": 0}
    assert weblookup.known_pages(staged / "live", module="CP-DR")[f"web-{sha[:12]}"][1] == (
        text.decode()
    )
    assert not weblookup.known_pages(staged / "live", module="CP-NEWS")
    assert plan.remaining[0] == "CP-DR"
    tools = _search_tools(staged / "live")
    for _ in range(16):
        assert tools.web_search("TransDigm issuer filing").startswith("<<<SEARCH ")
    assert tools.web_search("TransDigm issuer filing") == (
        "ERROR: the run's search budget of 16 web searches is spent"
    )
    assert weblookup.read_search_counts(copied) == {"CP-DR": 16, "CP-NEWS": 0}

    (web / f"{sha}.pdf.txt").write_bytes(b"Leverage ended at 9.1x.")
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)
    (web / f"{sha}.pdf.txt").unlink()
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)
    (web / f"{sha}.pdf.txt").write_bytes(text)
    (web / COUNTER).unlink()
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)


def _legacy_pdf_with_zero_width() -> bytes:
    original = _build_synthetic_pdf(["Leverage 2.~1x <<< " + "X" * 100])
    with pypdf_reader_context():
        writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))
    font = writer.pages[0]["/Resources"]["/Font"]["/F1"].get_object()
    mapping = DecodedStreamObject()
    mapping.set_data(b"1 beginbfchar\n<7E> <200B>\nendbfchar\n")
    font[NameObject("/ToUnicode")] = writer._add_object(mapping)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_legacy_pdf_reproduces_transformed_sidecar(
    stopped_public_run, monkeypatch: pytest.MonkeyPatch
) -> None:
    lay, old_id, live, _ = stopped_public_run
    web = live / "web"
    (web / COUNTER).unlink()
    loop = live / "loop.json"
    metadata = json.loads(loop.read_bytes())
    metadata.pop("web_search_accounting")
    loop.write_text(json.dumps(metadata))
    body = _legacy_pdf_with_zero_width()
    extract = pdf_extract.extract_pdf_text
    outcome = extract(body, max_chars=20)
    assert isinstance(outcome, pdf_extract.PdfExtractResult)
    assert outcome.truncated and outcome.text == "Leverage 2.\u200b1x <<< X"
    # Exercise the actual extractor with a smaller output bound.
    monkeypatch.setattr(pdf_extract, "extract_pdf_text", lambda raw: extract(raw, max_chars=20))
    sidecar = (
        b"Leverage 2.1x << < X\n[the text was cut here; the first 2000000 characters are kept]"
    )
    sha = _write_pdf(web, body, sidecar, legacy=True)
    plan = submissions.inspect_resume(lay, old_id)
    assert dict(plan.live_web_files) == {
        f"{sha}.pdf": sha,
        f"{sha}.pdf.txt": hashlib.sha256(sidecar).hexdigest(),
        INDEX: hashlib.sha256((web / INDEX).read_bytes()).hexdigest(),
    }
    _, staged, _ = submissions.stage_resume_files(lay, plan, "resumed-legacy")
    assert (staged / "live/web" / f"{sha}.pdf.txt").read_bytes() == sidecar
    assert submissions._verify_live_web_folder(live, require_search_counts=True) is None
    (web / f"{sha}.pdf.txt").write_bytes(sidecar.replace(b"2.1x", b"9.1x"))
    with pytest.raises(submissions.Refused, match=ASSET_ERROR):
        submissions.inspect_resume(lay, old_id)


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        '{"CP-DR":-1}',
        '{"CP-DR":true}',
        '{"CP-DR":1.0}',
        '{"CP-1":0}',
        '{"CP-DR":1,"CP-DR":0}',
    ],
)
def test_counter_validation_even_without_marker(tmp_path: Path, raw: str) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / COUNTER).write_text(raw)
    assert submissions._verify_live_web_folder(tmp_path) is None


@pytest.mark.parametrize("extra", [f"{'b' * 64}.pdf.txt", "extra.txt", "directory"])
def test_index_cannot_authorize_unrelated_entries(tmp_path: Path, extra: str) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / COUNTER).write_text('{"CP-DR":0}')
    _write_pdf(web, _build_synthetic_pdf(["Leverage 2.1x"]), b"Leverage 2.1x")
    path = web / extra
    if extra == "directory":
        path.mkdir()
    else:
        path.write_bytes(b"orphan")
    assert submissions._verify_live_web_folder(tmp_path) is None


@pytest.mark.parametrize("leaf", ["directory", COUNTER, "orphan.txt"])
def test_web_links_refused(tmp_path: Path, leaf: str) -> None:
    web = tmp_path / "web"
    target = tmp_path / "outside"
    if leaf == "directory":
        target.mkdir()
        web.symlink_to(target, target_is_directory=True)
    else:
        web.mkdir()
        (web / leaf).symlink_to(target)
    with pytest.raises(submissions.Refused, match="symbolic link"):
        submissions._read_web_dir_hashes(web)
    with pytest.raises(submissions.Refused, match="symbolic link"):
        submissions._verify_live_web_folder(tmp_path)


@pytest.mark.parametrize("leaf", [COUNTER, INDEX, ".pdf", ".pdf.txt"])
def test_web_validation_uses_hashed_bytes(tmp_path: Path, monkeypatch, leaf: str) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / COUNTER).write_text('{"CP-DR": 15}')
    body = _build_synthetic_pdf(["Leverage 2.1x"])
    sha = _write_pdf(web, body, b"Leverage 2.1x", legacy=True)
    target = web / (sha + leaf if leaf.startswith(".") else leaf)
    expected = tuple(
        sorted((p.name, hashlib.sha256(p.read_bytes()).hexdigest()) for p in web.iterdir())
    )
    read = submissions._read_regular_bytes

    def read_then_change(path: Path) -> bytes:
        raw = read(path)
        if path == target:
            path.write_bytes(b"invalid\n")
        return raw

    monkeypatch.setattr(submissions, "_read_regular_bytes", read_then_change)
    assert submissions._verify_live_web_folder(tmp_path, require_search_counts=True) == expected


def test_web_body_size_must_match_index(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    _write_pdf(web, _build_synthetic_pdf(["Leverage 2.1x"]), b"Leverage 2.1x")
    index = web / INDEX
    row = json.loads(index.read_bytes())
    row["bytes"] = 1
    index.write_text(json.dumps(row) + "\n")
    assert submissions._verify_live_web_folder(tmp_path) is None


def test_counter_with_unindexed_body_refused(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / COUNTER).write_text('{"CP-DR": 5}')
    body = b"Unindexed evidence"
    (web / f"{hashlib.sha256(body).hexdigest()}.txt").write_bytes(body)
    assert submissions._verify_live_web_folder(tmp_path) is None


@pytest.mark.parametrize("module", ["CP-DR", "cp-dr"])
def test_cross_module_citation_refused(tmp_path: Path, module: str) -> None:
    web = tmp_path / "web"
    web.mkdir()
    sha = _write_pdf(web, _build_synthetic_pdf(["Leverage 2.1x"]), b"Leverage 2.1x")
    index = web / INDEX
    row = json.loads(index.read_bytes())
    index.write_text(json.dumps({**row, "module": module}) + "\n")
    sid = f"web-{sha[:12]}"
    response = _handoff_doc(
        source_rows=f"| {sid} | {SEC_URL} | SEC | 2024-09-29 | Issuer filing |",
        findings="Issuer filing reviewed.",
        gaps="None.",
    ).encode()
    executor = handoff.HandoffExecutor(
        tmp_path, adapter=CopilotFakeAdapter(), cap_usd=Decimal(10), check=check, web_lookup="on"
    )
    assert executor.web_issues(replace(task(), module_id="CP-DR"), response) == ()
    assert submissions._verify_module_web_citations(
        tmp_path, "CP-DR", response, hosted_search=False
    )
    assert not submissions._verify_module_web_citations(
        tmp_path, "CP-NEWS", response, hosted_search=False
    )

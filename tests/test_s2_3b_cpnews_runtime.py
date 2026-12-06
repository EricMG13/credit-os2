"""Offline proofs across the registered CP-NEWS launcher and model boundaries."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Event
from typing import Any

import pytest
from inbox_fixtures import layout as inbox_layout
from inbox_fixtures import settings
from test_cp_news_registration import (
    GOLDEN_CP_NEWS_HANDOFF,
    NEWS_PACK_VIEW_BYTES,
    WEB_PAGE_BODY,
    WEB_PAGE_URL,
)
from test_cpdr_websearch import BRAVE_KEY, _runtime
from test_cpos_launch import AS_OF as SYNTHETIC_AS_OF
from test_cpos_launch import ISSUER as SYNTHETIC_ISSUER
from test_cpos_launch import answer
from test_cpos_launch import launch as launcher_args
from test_cpos_news_pack_isolation import _ctx_json
from test_handoff_cpnews_web_budget import _brave_hits, _LockedClock
from test_handoff_loop import turn
from test_run_start_news_pack import AS_OF, ENT, P_IN, PORTAL, VE, _eml, _seed
from test_run_start_submissions import answers_for, upload_issuer
from test_weblookup import UA_ENV, UA_VALUE, FakeNet, ok

from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model import handoff
from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.turn import ModelSpec, ToolCall, TurnRequest
from deploy_workflow.owners import cpos, cpos_launch_host
from deploy_workflow.owners import cpos_launch as launch
from deploy_workflow.research import weblookup
from deploy_workflow.run_events import stop_fields
from deploy_workflow.run_start import news_pack, submissions
from tests.model.test_copilot_adapter import Await, Invoke, Rig, said, usage

pytest_plugins = ["inbox_fixtures"]


@pytest.mark.parametrize("modules", [("CP-0", "CP-NEWS"), ("CP-DR", "CP-NEWS")])
@pytest.mark.parametrize(
    "case",
    [
        (kind, effort, price)
        for kind in ("public", "private", "synthetic")
        for effort, price in (("fast", "0.51"), ("high", "0.67"))
    ],
)
def test_custom_news_summary(
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    modules: tuple[str, ...],
    case: tuple[str, str, str],
) -> None:
    kind, effort, price = case
    layout = inbox_layout(root)
    _seed(root, [])
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, modules=list(modules), effort=effort, level="advanced")
    answers["context"]["run"].update(case_kind=kind, pathway="custom")
    monkeypatch.setenv("CREDIT_OS_SEARCH_API_KEY", "offline-search-token")
    monkeypatch.setenv("CREDIT_OS_SEARCH_PROVIDER", "brave")
    result = submissions.summary(layout, sid, answers)
    assert result["error"] == ""
    [news] = [row for row in result["estimate"]["rows"] if row["module"] == "CP-NEWS"]
    assert news["usd"] == price
    assert result["web_search"] is False
    assert result["web_lookup"] is (kind != "synthetic")
    assert ("host_search" in result) is (kind != "synthetic")
    assert ("copilot_search" in result) is (kind != "synthetic")
    label = "CP-DR and CP-NEWS" if "CP-DR" in modules else "CP-NEWS"
    assert label in result["lookup"][0]
    if kind != "synthetic":
        assert result["host_search"]["case_kind"] == kind
        assert result["host_search"]["provider_status"] == "configured"
        assert result["host_search"]["signal_archive"] is ("CP-DR" in modules)
    assert "offline-search-token" not in json.dumps(result)


CONFIG = "copilot-sol-medium"
MODULES = ("CP-0", "CP-NEWS")
SEARCH_KEY = "CREDIT_OS_SEARCH_API_KEY"
SEARCH_PROVIDER = "CREDIT_OS_SEARCH_PROVIDER"
SEC_COMPANIES = b'{"0":{"cik_str":320193,"ticker":"NBH","title":"Northbridge"}}'
SEC_CALL = ToolCall("sec", "sec_company_search", {"query": "Northbridge"})
NEWS_READ = ToolCall(
    "read", "read_pages", {"source_id": "news_pack_view.json", "first": 1, "last": 1}
)
CREDITSIGHTS_URL = "https://www.creditsights.com/articles/42?docid=42"
VENDOR_HEADLINE = "Northbridge lender talks resume"
VENDOR_SUMMARY = "The lender group is reviewing a refinancing timetable."
WITHHELD = "WITHHELD_S_AND_P_EXCERPT"
RAW_EMAIL = "RAW_PRIVATE_EMAIL_TOKEN"
REVOKED_REPLY = "UNPUBLISHED_VENDOR_REPLY_TOKEN"


def _offline_client(*_: object) -> Any:
    pytest.fail("this test must stop at the model adapter transport boundary")


class _ScriptedAdapter(CopilotAdapter):
    """Replace only the model exchange. CP-OS retains, checks and settles normally."""

    def __init__(self, exchange: Callable[[TurnRequest, int], AdapterReply]) -> None:
        super().__init__(
            ModelSpec(CONFIG, "copilot", "gpt-6.1-sol", "medium"),
            submissions.STANDING_RULING,
            client_factory=_offline_client,
            environ={},
        )
        self.exchange = exchange

    def complete(
        self, request: TurnRequest, *, invocation_digest: str, call_index: int, reservation_id: str
    ) -> AdapterReply:
        return replace(self.exchange(request, call_index), billed_usd=Decimal(0))


def _write(markdown: str) -> AdapterReply:
    return turn(ToolCall("write", "write_handoff", {"markdown": markdown}))


def _context(request: TurnRequest) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(request.messages[1].text)
    return payload


def _upstream(prepared: launch.Prepared, request: TurnRequest) -> AdapterReply:
    context = _context(request)
    markdown = answer(context, list(prepared.layout.routes))
    markdown = markdown.replace(SYNTHETIC_AS_OF, context["run"]["as_of"])
    return _write(markdown.replace(SYNTHETIC_ISSUER, context["run"]["issuer_name"]))


def _prepare(root: Path, modules: tuple[str, ...], pack: bytes | None = None) -> launch.Prepared:
    source = root / "issuer"
    source.mkdir()
    (source / "annual.txt").write_text("Northbridge Holdings Ltd annual filing.")
    if pack is not None:
        (source / "_news_pack.json").write_bytes(pack)
    context = json.loads(_ctx_json())
    context["run"]["pathway"] = "custom"
    path = root / "context.json"
    path.write_text(json.dumps(context))
    return launch.prepare(
        path, source, root / "run", config=CONFIG, cap=None, modules=modules, signal_root=root
    )


def _execute(
    prepared: launch.Prepared,
    adapter: CopilotAdapter,
    runtime: weblookup.Runtime,
    *,
    width: int = 1,
    host_search: bool = True,
) -> Path:
    check = launch.checker(prepared.layout)
    verifier = cpos.make_signal_authority_verifier(prepared.directory.parent)
    executor = handoff.HandoffExecutor(
        prepared.directory / "live",
        adapter=adapter,
        cap_usd=prepared.plan.provider_cap_usd,
        check=check,
        max_turns=3 if width == 2 else 24,
        events=prepared.directory,
        web_lookup="on",
        host_web_search=host_search,
        lookup_runtime=runtime,
        planned_modules=prepared.ordered,
        signal_authority_verifier=verifier,
    )
    try:
        delivered = cpos.run_handoffs(
            prepared.manifest,
            prepared.directory,
            execute=executor,
            check=check,
            width=width,
            events=prepared.directory,
        )
        assert executor.budget.spent == 0
        return delivered
    finally:
        adapter.close()


def _news_answer(request: TurnRequest) -> AdapterReply:
    """Evidence-limited answer for runs where no dated catalyst is established."""
    context = _context(request)
    pins = [f"- {name} {digest}" for name, digest in context["sources"].items()]
    pins += [f"- {name} {item['sha256']}" for name, item in context["handoffs"].items()]
    gap = "Not supplied: no dated catalyst established"
    return _write(
        f"## Request\n{context['run']['issuer_name']} as of {context['run']['as_of']}.\n\n"
        "## Sources\n" + "\n".join(pins) + "\n\n"
        "## Findings\n\n### Bottom line\n"
        "Lead: Catalyst timing remains uncertain.\n"
        "The available evidence gives no dated catalyst.\n\n"
        "### Key findings\n"
        "Lead: No verified catalyst date.\nNo dated event was established.\n\n"
        "### Contrary evidence and what would change the view\n"
        "Lead: A published timetable would change the view.\n"
        "A confirmed timetable could establish a catalyst date.\n\n"
        "### Limitations\n"
        "Lead: The evidence is limited.\nThe available sources give no timetable.\n\n"
        "### Events: Issuer news catalysts\n"
        "| Event date | Date precision | Published | Event | Status | Source | Credit relevance |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
        "| " + " | ".join([gap] * 7) + " |\n\n"
        "## Calculations\nNone.\n\n## Gaps\nNone.\n\n## Next module\nOptional input to CP-2.\n"
    )


def _assert_accepted(prepared: launch.Prepared) -> None:
    live = prepared.directory / "live"
    [review] = [
        manifest.with_name("1.review.json")
        for manifest in live.glob("modules/*/invocation.json")
        if json.loads(json.loads(manifest.read_bytes())["messages"][1]["text"])["module_id"]
        == "CP-NEWS"
    ]
    assert json.loads(review.read_bytes())["issues"] == []
    assert not list(live.rglob("depth_pushback.*"))
    [response] = (prepared.directory / "requests/CP-NEWS").glob("*/1.response.md")
    assert response.read_bytes() == review.with_name("1.draft.md").read_bytes()


def _web_search(call_id: str) -> ToolCall:
    return ToolCall(call_id, "web_search", {"query": "Northbridge ratings"})


def test_registered_news_accepts_golden_handoff(tmp_path: Path) -> None:
    prepared = _prepare(tmp_path, MODULES)
    checked = launch.checker(prepared.layout)
    plan = prepared.plan
    instruction = plan.instructions["CP-NEWS"]
    task = cpos.HandoffTask(
        plan.run,
        "CP-NEWS",
        (prepared.directory / instruction.path).read_bytes(),
        {"news_pack_view.json": NEWS_PACK_VIEW_BYTES},
        {},
        1,
        (),
    )

    body = f"Published: 2026-10-09\n\n{WEB_PAGE_BODY}".encode()
    network = FakeNet(
        pages={
            ("www.gov.uk", "/cma-cases/northbridge-logistics-disposal"): ok(body, "text/plain"),
        }
    )
    runtime = _runtime(network)
    live = prepared.directory / "live"
    scope = weblookup.RunScope(live, AS_OF, "CP-NEWS", frozenset({"www.gov.uk"}))
    retained = weblookup.WebLookup(scope, runtime).fetch_page(WEB_PAGE_URL)
    assert isinstance(retained, weblookup.Retained)
    markdown = GOLDEN_CP_NEWS_HANDOFF.replace(
        "web-4b753bc16daf", f"web-{hashlib.sha256(body).hexdigest()[:12]}"
    ).replace("1 of 12 searches used", "0 of 12 searches used")
    adapter = _ScriptedAdapter(lambda _request, _index: _write(markdown))
    executor = handoff.HandoffExecutor(
        prepared.directory / "live",
        adapter=adapter,
        cap_usd=plan.provider_cap_usd,
        check=checked,
        web_lookup="on",
        host_web_search=True,
        lookup_runtime=runtime,
        planned_modules=prepared.ordered,
    )
    try:
        assert executor(task) == markdown.encode()
        assert executor.budget.spent == 0
    finally:
        adapter.close()
    [tool_log] = live.glob("modules/*/0.tools.json")
    assert json.loads(tool_log.read_bytes())[0]["text"] == "ACCEPTED"
    assert not list(prepared.directory.rglob("depth_pushback.*"))
    host_text = cpos_launch_host.for_host(task.instructions)
    assert cpos_launch_host.HOST_READING.encode() in host_text
    assert cpos_launch_host.LIVE_READING.encode() not in host_text


@pytest.mark.parametrize("sec_only", [False, True])
def test_run_start_resumes_registered_news_search_accounting(
    root: Path,
    tmp_path: Path,
    sec_only: bool,
) -> None:
    layout = inbox_layout(root)
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, modules=list(MODULES), effort="fast", level="advanced")
    answers["context"]["run"].update(pathway="custom", case_kind="public")
    summary = submissions.summary(layout, sid, answers)
    assert summary["error"] == ""
    record = Scheduler(settings(root)).submit(sid, answers, summary["digest"])
    drop = layout.drops / record.id
    original = launch.prepare(
        drop / "context.json",
        drop,
        layout.runs / record.id,
        config=record.config,
        cap=record.cap,
        modules=record.modules,
        workspace=layout.engine,
    )

    def transport(host: str, _: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.search.brave.com":
            return _brave_hits(("Clearance", WEB_PAGE_URL))
        assert host == "www.sec.gov"
        return ok(SEC_COMPANIES, "application/json")

    env = {UA_ENV: UA_VALUE, SEARCH_KEY: BRAVE_KEY}
    old_net = FakeNet(handler=transport)

    def interrupted(request: TurnRequest, index: int) -> AdapterReply:
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(original, request)
        if index == 0:
            return turn(SEC_CALL) if sec_only else turn(*(_web_search(str(i)) for i in range(11)))
        return replace(turn(), kind="not_sent", turn=None, error_class="OfflineInterruption")

    with pytest.raises((RuntimeError, ValueError), match="not_sent|OfflineInterruption"):
        _execute(original, _ScriptedAdapter(interrupted), _runtime(old_net, env=env))
    runs.save(layout, replace(record, status="failed"))
    old_web = original.directory / "live/web"
    assert weblookup.read_search_counts(old_web) == {"CP-NEWS": 0 if sec_only else 11}
    assert len(old_net.requests) == (1 if sec_only else 11)
    plan = submissions.inspect_resume(layout, record.id)
    assert tuple(row.module_id for row in plan.accepted) == tuple(
        module for module in original.ordered if module != "CP-NEWS"
    )
    assert plan.remaining == ("CP-NEWS",)
    assert {name for name, _ in plan.live_web_files} == {p.name for p in old_web.iterdir()}
    resumed_drop, staged, _ = submissions.stage_resume_files(layout, plan, "resumed-news")
    resumed = launch.prepare(
        resumed_drop / "context.json",
        resumed_drop,
        staged,
        config=plan.config,
        cap=plan.cap,
        modules=record.modules,
        workspace=layout.engine,
    )
    assert (staged / "live/web/search_counts.json").read_bytes() == (
        old_web / "search_counts.json"
    ).read_bytes()
    new_net = FakeNet(handler=transport)

    def finish(request: TurnRequest, index: int) -> AdapterReply:
        assert _context(request)["module_id"] == "CP-NEWS"
        if sec_only:
            assert index == 0
            return _news_answer(request)
        if index == 0:
            return turn(_web_search("twelfth"), _web_search("thirteenth"))
        assert index == 1
        transcript = handoff._request_bytes(request)
        assert b"<<<SEARCH " in transcript
        assert b"ERROR: the run's search budget of 12 web searches is spent" in transcript
        return _news_answer(request)

    assert _execute(resumed, _ScriptedAdapter(finish), _runtime(new_net, env=env)).is_file()
    assert len(new_net.requests) == (0 if sec_only else 1)
    assert weblookup.read_search_counts(staged / "live/web") == {"CP-NEWS": 0 if sec_only else 12}
    _assert_accepted(resumed)


@pytest.mark.parametrize("modules", [MODULES, ("CP-DR", "CP-NEWS")])
@pytest.mark.parametrize(
    "case",
    [
        ("public", "default", "offline-key", "brave", "host Search API (brave)"),
        ("private", "default", "", "brave", "CREDIT_OS_SEARCH_API_KEY not set"),
        ("private", "default", "offline-key", "invalid-provider", "is unsupported"),
        ("public", "off", "offline-key", "brave", "--web-lookup off"),
        ("synthetic", "default", "offline-key", "brave", "synthetic case"),
    ],
)
def test_copilot_launcher_names_lookup_modules(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    modules: tuple[str, ...],
    case: tuple[str, str, str, str, str],
) -> None:
    kind, flag, key, provider, expected = case
    monkeypatch.setenv(SEARCH_KEY, key)
    monkeypatch.setenv(SEARCH_PROVIDER, provider)
    argv = launcher_args(
        tmp_path,
        "--config",
        CONFIG,
        "--cap",
        "9",
        "--modules",
        *modules,
        "--web-lookup",
        flag,
        pathway="custom",
    )
    context = tmp_path / "context.json"
    raw = json.loads(context.read_bytes())
    raw["run"]["case_kind"] = kind
    context.write_text(json.dumps(raw))
    assert launch.main(argv) == 0
    output = capsys.readouterr().out
    [web] = [line for line in output.splitlines() if line.startswith("Web:")]
    [lookup] = [line for line in output.splitlines() if line.startswith("Lookup:")]
    label = "CP-DR and CP-NEWS" if "CP-DR" in modules else "CP-NEWS"
    assert label in web and label in lookup
    assert expected in web
    assert "offline-key" not in output and "invalid-provider" not in output
    if kind == "synthetic" or flag == "off":
        assert "off" in web and "off" in lookup
    elif key and provider == "brave":
        assert "SEC EDGAR" in web and "allowlisted public pages" in lookup
    else:
        assert ("local Signal archive" in web) is ("CP-DR" in modules)


def _pack(root: Path, *, vendor: bool, private_email: bool = False) -> tuple[bytes, int]:
    rows = (
        [
            (
                f"cs|{VE}|vendor-email://creditsights.com|approved|1|1|{P_IN}|"
                f"{VENDOR_HEADLINE}|{VENDOR_SUMMARY}|{CREDITSIGHTS_URL}"
            ),
            (
                f"sp|{VE}|vendor-email://spglobal.com|approved|1|0|{P_IN}|"
                f"Northbridge ratings note|{WITHHELD}|{PORTAL}"
            ),
        ]
        if vendor
        else [
            (
                f"news|news|https://ft.com/rss|approved|1|1|{P_IN}|Northbridge open-feed update|"
                "The company reported ongoing talks.|"
            ),
            (
                f"filing|filing|https://sec.gov/northbridge|approved|0|0|{P_IN}|"
                "Northbridge filing metadata|Unlicensed filing excerpt|"
            ),
        ]
    )
    ids, _ = _seed(root, rows)
    preview = news_pack.preview_news_pack(root, ENT, AS_OF)
    attachments = []
    if private_email:
        raw = b"Received: by private.mail.invalid\r\nMessage-ID: <private@client.local>\r\n" + _eml(
            body="Independent review in progress. " * 13 + RAW_EMAIL
        )
        (root / "private.eml").write_bytes(raw)
        attachments.append(news_pack.parse_run_local_email(raw, filename="private.eml"))
    return (
        news_pack.build_sealed_news_pack(preview, run_local_attachments=attachments),
        ids["cs" if vendor else "news"],
    )


def _revoke(root: Path, source_id: int) -> None:
    with closing(sqlite3.connect(root / "signal/signal.db")) as db, db:
        db.execute(
            "UPDATE sources SET ai_permitted=0, ai_epoch=ai_epoch+1 WHERE id=?", (source_id,)
        )


def _assert_revoked_tree(directory: Path) -> None:
    sealed = (directory / "inputs/news_pack_sealed.json").read_bytes()
    authority_inputs = {
        Path("inputs/news_pack_sealed.json"),
        Path("inputs") / hashlib.sha256(sealed).hexdigest(),
    }
    for file in directory.rglob("*"):
        if not file.is_file():
            continue
        relative = file.relative_to(directory)
        raw = file.read_bytes()
        assert REVOKED_REPLY.encode() not in raw, relative
        assert WITHHELD.encode() not in raw, relative
        assert file.name != "news_pack_view.json", relative
        if relative in authority_inputs:
            assert raw == sealed
            continue  # The ruling retains immutable sealed inputs.
        assert VENDOR_HEADLINE.encode() not in raw, relative
        assert VENDOR_SUMMARY.encode() not in raw, relative
        assert CREDITSIGHTS_URL.encode() not in raw, relative
    assert not list((directory / "requests/CP-NEWS").rglob("*.response.md"))
    assert not list(directory.rglob("delivery.json"))


def test_registered_news_mid_call_revocation_purges_unpublished_tree(tmp_path: Path) -> None:
    sealed, source = _pack(tmp_path, vendor=True)
    prepared = _prepare(tmp_path, MODULES, sealed)

    def exchange(request: TurnRequest, index: int) -> AdapterReply:
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(prepared, request)
        if index == 0:
            return replace(turn(NEWS_READ), raw=REVOKED_REPLY.encode())
        assert index == 1
        assert VENDOR_SUMMARY.encode() in handoff._request_bytes(request)
        _revoke(tmp_path, source)
        return replace(_write(REVOKED_REPLY), raw=REVOKED_REPLY.encode())

    with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked") as revoked:
        _execute(prepared, _ScriptedAdapter(exchange), _runtime(FakeNet()))
    assert stop_fields(revoked.value) == {"reason": "signal_authority_revoked"}
    assert stop_fields(SignalAuthorityRevoked("/private/path secret")) == stop_fields(revoked.value)
    _assert_revoked_tree(prepared.directory)
    live = prepared.directory / "live"
    [receipt] = [
        path
        for path in live.glob("modules/*/*.response.json")
        if json.loads(path.read_bytes()).get("kind") == "revoked_after_dispatch"
    ]
    assert list(receipt.parent.iterdir()) == [receipt]
    assert json.loads(receipt.read_bytes())["kind"] == "revoked_after_dispatch"
    assert list((prepared.directory / "requests/CP-0").glob("*/1.response.md"))


@pytest.mark.parametrize("revoke", [False, True])
def test_registered_news_open_feed_two_turns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    revoke: bool,
) -> None:
    sealed, source = _pack(tmp_path, vendor=False)
    prepared = _prepare(tmp_path, MODULES, sealed)
    turns: list[int] = []
    real_read = handoff.ModuleTools.read_pages

    def read(tools: handoff.ModuleTools, source_id: str, first: int, last: int) -> str:
        result = real_read(tools, source_id, first, last)
        assert tools.task.module_id == "CP-NEWS"
        if revoke:
            _revoke(tmp_path, source)
        return result

    monkeypatch.setattr(handoff.ModuleTools, "read_pages", read)

    def exchange(request: TurnRequest, index: int) -> AdapterReply:
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(prepared, request)
        turns.append(index)
        if index == 0:
            return turn(NEWS_READ)
        wire = handoff._request_bytes(request)
        assert b"Northbridge open-feed update" in wire
        assert b"Northbridge filing metadata" in wire
        assert b"Unlicensed filing excerpt" not in wire
        return _news_answer(request)

    if revoke:
        with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
            _execute(prepared, _ScriptedAdapter(exchange), _runtime(FakeNet()))
        assert turns == [0]
        _assert_revoked_tree(prepared.directory)
    else:
        assert _execute(prepared, _ScriptedAdapter(exchange), _runtime(FakeNet())).is_file()
        assert turns == [0, 1]
        _assert_accepted(prepared)


def test_registered_parallel_news_and_research_share_sec_pacing_and_retention(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prepared = _prepare(tmp_path, ("CP-DR", "CP-NEWS"))
    # Admission reserves both three-turn modules at the full context hold. Use a test-only
    # cap and attempt bound while preserving the registered module plan.
    plan = prepared.plan.model_copy(update={"provider_cap_usd": Decimal(50), "max_attempts": 1})
    prepared.manifest.write_text(plan.model_dump_json())
    prepared = replace(prepared, plan=plan)
    together = Barrier(2, timeout=10)
    clock = _LockedClock()
    first_sec = Event()

    sec_response = json.loads(SEC_COMPANIES)
    sec_response["filings"] = {
        "recent": {
            "form": ["10-K"],
            "filingDate": ["2026-05-01"],
            "accessionNumber": ["0000320193-26-000001"],
        }
    }
    bodies = {"CP-DR": SEC_COMPANIES, "CP-NEWS": json.dumps(sec_response).encode()}
    source_ids = {
        module: f"web-{hashlib.sha256(raw).hexdigest()[:12]}" for module, raw in bodies.items()
    }

    def transport(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        assert (host, path) in {
            ("www.sec.gov", "/files/company_tickers.json"),
            ("data.sec.gov", "/submissions/CIK0000320193.json"),
        }
        clock.record_sec()
        first_sec.set()
        return ok(bodies["CP-DR" if host == "www.sec.gov" else "CP-NEWS"], "application/json")

    def pace_sleep(seconds: float) -> None:
        assert first_sec.wait(timeout=10)
        clock.sleep(seconds)

    network = FakeNet(handler=transport)
    runtime = replace(
        _runtime(network, env={UA_ENV: UA_VALUE}),
        clock=clock.clock,
        sleep=pace_sleep,
    )
    budgets: dict[str, weblookup.RunWebBudget] = {}
    reserve = weblookup.RunWebBudget.reserve

    def record_reservation(budget: weblookup.RunWebBudget, module: str, url: str) -> object:
        budgets[module] = budget
        return reserve(budget, module, url)

    monkeypatch.setattr(weblookup.RunWebBudget, "reserve", record_reservation)

    def exchange(request: TurnRequest, index: int) -> AdapterReply:
        module = _context(request)["module_id"]
        if module not in bodies:
            return _upstream(prepared, request)
        if index == 0:
            together.wait()
            if module == "CP-DR":
                return turn(SEC_CALL)
            return turn(ToolCall("sec", "sec_filing_list", {"cik": "0000320193"}))
        result = request.messages[-1].text
        assert "ERROR:" not in result
        if index == 1:
            assert source_ids[module] in result
            return turn(ToolCall("list", "list_sources", {}))
        assert source_ids[module] in result
        assert all(value not in result for key, value in source_ids.items() if key != module)
        return _news_answer(request) if module == "CP-NEWS" else _upstream(prepared, request)

    assert _execute(
        prepared, _ScriptedAdapter(exchange), runtime, width=2, host_search=False
    ).is_file()
    assert len(clock.sec_starts) == len(network.requests) == 2
    assert budgets["CP-DR"] is budgets["CP-NEWS"]
    assert clock.sec_starts[1] - clock.sec_starts[0] >= 0.2
    web = prepared.directory / "live/web"
    rows = [json.loads(row) for row in (web / "index.jsonl").read_bytes().splitlines()]
    assert len(rows) == 2
    assert {row["module"] for row in rows} == {"CP-DR", "CP-NEWS"}
    assert len({row["url"] for row in rows}) == 2
    assert {row["module"]: row["source_id"] for row in rows} == source_ids
    assert len(list(web.glob("*.json"))) == 2
    _assert_accepted(prepared)


def test_registered_news_outbound_serialized_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sealed, _ = _pack(tmp_path, vendor=True, private_email=True)
    assert CREDITSIGHTS_URL.encode() in sealed
    assert RAW_EMAIL.encode() in sealed
    prepared = _prepare(tmp_path, MODULES, sealed)
    rig = Rig(tmp_path, monkeypatch)
    adapter = rig.make([])
    payloads: list[bytes] = []
    complete = adapter.complete

    def capture(request: TurnRequest, **identity: Any) -> AdapterReply:
        payloads.append(handoff._request_bytes(request))
        if _context(request)["module_id"] != "CP-NEWS":
            return replace(_upstream(prepared, request), billed_usd=Decimal(0))
        if identity["call_index"] == 0:
            final = _news_answer(request).turn
            assert final is not None
            write = final.tool_calls[0]
            no_charge = usage(
                finishReason="tool_calls", numToolCalls=1, copilotUsage={"totalNanoAiu": 0}
            )
            rig.client.script = [
                said(""),
                no_charge,
                Invoke(NEWS_READ.call_id, NEWS_READ.name, NEWS_READ.arguments),
                Await(),
                said(""),
                no_charge,
                Invoke(write.call_id, write.name, write.arguments),
                Await(),
            ]
        return complete(request, **identity)

    monkeypatch.setattr(adapter, "complete", capture)
    assert _execute(prepared, adapter, _runtime(FakeNet())).is_file()
    session = rig.session
    sdk_payload = json.dumps([session.options["system_message"], session.sent, session.results])
    wire = b"\n".join([*payloads, sdk_payload.encode()])
    assert VENDOR_SUMMARY in session.results[NEWS_READ.call_id]
    for admitted in (
        VENDOR_HEADLINE,
        VENDOR_SUMMARY,
        "news_pack_view.json",
        "Northbridge ratings note",
    ):
        assert admitted.encode() in wire
    for blocked in (
        CREDITSIGHTS_URL,
        PORTAL,
        "news_pack_sealed.json",
        "_news_pack.json",
        WITHHELD,
        RAW_EMAIL,
        "Received:",
        "Message-ID:",
    ):
        assert blocked.encode() not in wire
    _assert_accepted(prepared)

"""Offline proofs across the registered CP-NEWS launcher and model boundaries."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from threading import Barrier, Event
from typing import Any

import pytest
import test_cp_news_registration as golden
import test_cpos_launch as launch_fixture
from inbox_fixtures import layout as inbox_layout
from inbox_fixtures import settings
from test_cpdr_websearch import TAVILY_KEY, FakePostNet, _runtime
from test_cpos_news_pack_isolation import _ctx_json
from test_cpos_signal_authority_runtime import _ok, _upd
from test_cpos_signal_provenance_purge import _snapshot
from test_handoff_cpnews_web_budget import _LockedClock, _tavily_hits
from test_handoff_loop import turn
from test_run_start_news_pack import AS_OF, ENT, P_IN, PORTAL, VE, _eml, _seed
from test_run_start_submissions import answers_for, upload_issuer
from test_watchlists_authz import AT, OWNER, PAYLOAD
from test_weblookup import UA_ENV, UA_VALUE, FakeNet, ok

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model import handoff
from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.budget import Budget, read_reservation_snapshot
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.turn import ModelSpec, ToolCall, TurnRequest
from deploy_workflow.owners import cpos, cpos_launch_host
from deploy_workflow.owners import cpos_launch as launch
from deploy_workflow.research import weblookup
from deploy_workflow.run_events import EVENTS, read_events, stop_fields
from deploy_workflow.run_start import news_pack, submissions
from proof.launcher import _layer1_declined_block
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
def test_custom_news_summary(root, tmp_path, monkeypatch, modules, case):
    kind, effort, price = case
    layout = inbox_layout(root)
    _seed(root, [])
    sid, _ = upload_issuer(layout, tmp_path)
    answers = answers_for(tmp_path, modules=list(modules), effort=effort, level="advanced")
    answers["context"]["run"].update(case_kind=kind, pathway="custom")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("CREDIT_OS_TAVILY_SEARCH_DEPTH", raising=False)
    monkeypatch.setenv("CREDIT_OS_SEARCH_API_KEY", "offline-search-token")
    monkeypatch.setenv("CREDIT_OS_SEARCH_PROVIDER", "tavily")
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
REVOKED_REPLY = "The lenders postponed the bilateral review until spring"


class _Recorded(CopilotAdapter):
    def __init__(self, exchange: Callable[[TurnRequest, int], AdapterReply]) -> None:
        super().__init__(
            ModelSpec(CONFIG, "copilot", "gpt-6.1-sol", "medium"),
            submissions.STANDING_RULING,
            environ={},
        )
        self.exchange = exchange

    def complete(
        self, request: TurnRequest, *, invocation_digest: str, call_index: int, reservation_id: str
    ) -> AdapterReply:
        reply = self.exchange(request, call_index)
        return replace(reply, billed_usd=Decimal(0)) if reply.billed_usd is None else reply


def _write(markdown: str) -> AdapterReply:
    return turn(ToolCall("write", "write_handoff", {"markdown": markdown}))


def _context(request: TurnRequest) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads(request.messages[1].text)
    return payload


def _upstream(prepared: launch.Prepared, request: TurnRequest) -> AdapterReply:
    context = _context(request)
    markdown = launch_fixture.answer(context, list(prepared.layout.routes))
    if context["module_id"] == "CP-1":
        decline = _layer1_declined_block()
        markdown = markdown.replace("\n## Calculations", f"\n{decline}\n## Calculations", 1)
    markdown = markdown.replace(launch_fixture.AS_OF, context["run"]["as_of"])
    return _write(markdown.replace(launch_fixture.ISSUER, context["run"]["issuer_name"]))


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
    host_search: bool = True,
    signal_root: Path | None = None,
    **loop: Any,
) -> Path:
    check = launch.checker(prepared.layout)
    verifier = cpos.make_signal_authority_verifier(signal_root or prepared.directory.parent)
    executor = handoff.HandoffExecutor(
        prepared.directory / "live",
        adapter=adapter,
        cap_usd=prepared.plan.provider_cap_usd,
        check=check,
        max_turns=3 if loop.get("width") == 2 else 24,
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
            events=prepared.directory,
            **loop,
        )
        assert executor.budget.spent == 0
        return delivered
    finally:
        adapter.close()


def _news_answer(
    request: TurnRequest, finding: str = "No dated event was established."
) -> AdapterReply:
    """Evidence-limited answer for runs where no dated catalyst is established."""
    context = _context(request)
    pins = [f"- {name} {digest}" for name, digest in context["sources"].items()]
    pins += [f"- {name} {item['sha256']}" for name, item in context["handoffs"].items()]
    return _write(
        f"## Request\n{context['run']['issuer_name']} as of {context['run']['as_of']}.\n\n"
        "## Sources\n" + "\n".join(pins) + "\n\n"
        "## Findings\n\n### Bottom line\n"
        "Lead: Catalyst timing remains uncertain.\n"
        "The available evidence gives no dated catalyst.\n"
        f"{'Basis: Financial foundation (CP-1).\n' if 'CP-1' in context['handoffs'] else ''}\n"
        "### Key findings\n"
        f"Lead: No verified catalyst date.\n{finding}\n\n"
        "### Contrary evidence and what would change the view\n"
        "Lead: A published timetable would change the view.\n"
        "A confirmed timetable could establish a catalyst date.\n\n"
        "### Limitations\n"
        "Lead: The evidence is limited.\nThe available sources give no timetable.\n\n"
        "### Credit event timeline\n"
        "| Date | Pillar | Event | Direction | Corroboration | Source |\n"
        "|---|---|---|---|---|---|\n"
        "| Not supplied | Not supplied | No dated event established | Neutral "
        "| No verified timetable | Not supplied |\n\n"
        f"{golden.ZERO_EVENTS}\n"
        "### Source coverage and gaps\n"
        "| Lane | Status | Admitted items | Notes |\n|---|---|---|---|\n"
        "| Approved news pack | Scope limit | No verified date | Sources are listed above. |\n"
        "| Public web search | Scope limit | No verified date | No timetable confirmed. |\n\n"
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


def _plan(layout: Layout, drop: Path, run: Path, config: str, **selection) -> launch.Prepared:
    return launch.prepare(
        drop / "context.json",
        drop,
        run,
        config=config,
        workspace=layout.engine,
        **selection,
        signal_root=layout.root,
    )


def _submitted(root, tmp, modules, *, with_pack=False):
    layout = inbox_layout(root)
    sid, _ = upload_issuer(layout, tmp)
    answers = answers_for(tmp, modules=list(modules), effort="fast", level="advanced")
    if with_pack:
        answers["context"] = json.loads(_ctx_json())
        submissions.save_submission_news_pack(
            layout,
            sid,
            {
                "issuer": ENT.canonical_name,
                "issuer_id": ENT.issuer_id,
                "aliases": list(ENT.aliases),
                "as_of": AS_OF.isoformat(),
            },
        )
    answers["context"]["run"].update(pathway="custom", case_kind="public")
    summary = submissions.summary(layout, sid, answers)
    assert summary["error"] == ""
    record = Scheduler(settings(root)).submit(sid, answers, summary["digest"])
    return (
        layout,
        record,
        _plan(
            layout,
            layout.drops / record.id,
            layout.runs / record.id,
            record.config,
            cap=record.cap,
            modules=record.modules,
        ),
    )


def _resume(layout, record, original):
    runs.save(layout, replace(record, status="failed"))
    plan = submissions.inspect_resume(layout, record.id)
    old_web = original.directory / "live/web"
    assert {name for name, _ in plan.live_web_files} == {p.name for p in old_web.iterdir()}
    drop, staged, _ = submissions.stage_resume_files(layout, plan, "resumed-news")
    counts = "live/web/search_counts.json"
    assert (staged / counts).read_bytes() == (original.directory / counts).read_bytes()
    return plan, _plan(layout, drop, staged, plan.config, cap=plan.cap, modules=record.modules)


@pytest.mark.parametrize("sec_only", [False, True])
def test_run_start_resumes_registered_news_search_accounting(root, tmp_path, sec_only):
    layout, record, original = _submitted(root, tmp_path, MODULES)

    def transport(host: str, _: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.tavily.com":
            return _tavily_hits(("Clearance", golden.WEB_PAGE_URL), published="2026-10-09")
        assert host == "www.sec.gov"
        return ok(SEC_COMPANIES, "application/json")

    env = {UA_ENV: UA_VALUE, SEARCH_KEY: TAVILY_KEY}
    old_net = FakePostNet(handler=transport)

    def interrupted(request: TurnRequest, index: int) -> AdapterReply:
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(original, request)
        if index == 0:
            return turn(SEC_CALL) if sec_only else turn(*(_web_search(str(i)) for i in range(11)))
        return replace(turn(), kind="not_sent", turn=None, error_class="OfflineInterruption")

    with pytest.raises((RuntimeError, ValueError), match="not_sent|OfflineInterruption"):
        _execute(original, _Recorded(interrupted), _runtime(old_net, env=env))
    old_web = original.directory / "live/web"
    assert weblookup.read_search_counts(old_web) == {"CP-NEWS": 0 if sec_only else 11}
    assert len(old_net.requests) == int(sec_only)
    assert len(old_net.post_requests) == (0 if sec_only else 11)
    assert len(weblookup.retained_rows(original.directory / "live", module="CP-NEWS")) == int(
        sec_only
    )
    plan, resumed = _resume(layout, record, original)
    assert tuple(row.module_id for row in plan.accepted) == tuple(
        module for module in original.ordered if module != "CP-NEWS"
    )
    assert plan.remaining == ("CP-NEWS",)
    new_net = FakePostNet(handler=transport)

    def finish(request: TurnRequest, index: int) -> AdapterReply:
        assert _context(request)["module_id"] == "CP-NEWS"
        if index == 0:
            return turn(*(_web_search(str(i)) for i in range(13 if sec_only else 2)))
        assert index == 1
        transcript = handoff._request_bytes(request)
        assert b"<<<SEARCH " in transcript
        assert b"ERROR: the run's search budget of 12 web searches is spent" in transcript
        return _news_answer(request)

    assert _execute(resumed, _Recorded(finish), _runtime(new_net, env=env)).is_file()
    assert len(new_net.post_requests) == (12 if sec_only else 1)
    assert weblookup.read_search_counts(resumed.directory / "live/web") == {"CP-NEWS": 12}
    _assert_accepted(resumed)


@pytest.mark.parametrize("modules", [MODULES, ("CP-DR", "CP-NEWS")])
@pytest.mark.parametrize(
    "case",
    [
        ("public", "default", "offline-key", "tavily", "host Search API (tavily)", False),
        ("private", "default", "", "tavily", "TAVILY_API_KEY or CREDIT_OS_SEARCH_API_KEY", False),
        ("private", "default", "", "tavily", "TAVILY_API_KEY or CREDIT_OS_SEARCH_API_KEY", True),
        ("private", "default", "offline-key", "invalid-provider", "is unsupported", False),
        ("private", "default", "offline-key", "invalid-provider", "is unsupported", True),
        ("public", "off", "offline-key", "tavily", "--web-lookup off", False),
        ("synthetic", "default", "offline-key", "tavily", "synthetic case", False),
    ],
)
def test_copilot_launcher_names_lookup_modules(tmp_path, monkeypatch, capsys, modules, case):
    kind, flag, key, provider, expected, signal_root = case
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("CREDIT_OS_TAVILY_SEARCH_DEPTH", raising=False)
    monkeypatch.setenv(SEARCH_KEY, key)
    monkeypatch.setenv(SEARCH_PROVIDER, provider)
    argv = launch_fixture.launch(
        tmp_path,
        *("--config", CONFIG, "--cap", "9", "--modules", *modules, "--web-lookup", flag),
        pathway="custom",
    )
    context = tmp_path / "context.json"
    raw = json.loads(context.read_bytes())
    raw["run"]["case_kind"] = kind
    context.write_text(json.dumps(raw))
    if signal_root:
        argv.extend(("--signal-root", str(tmp_path)))
    assert launch.main(argv) == 0
    instructions = (tmp_path / "out/instructions/CP-NEWS.md").read_bytes()
    host_text = cpos_launch_host.for_host(instructions)
    assert cpos_launch_host.HOST_READING.encode() in host_text
    assert cpos_launch_host.LIVE_READING.encode() not in host_text
    output = capsys.readouterr().out
    [web] = [line for line in output.splitlines() if line.startswith("Web:")]
    [lookup] = [line for line in output.splitlines() if line.startswith("Lookup:")]
    label = "CP-DR and CP-NEWS" if "CP-DR" in modules else "CP-NEWS"
    assert label in web and label in lookup
    assert expected in web
    assert "offline-key" not in output and "invalid-provider" not in output
    if kind == "synthetic" or flag == "off":
        assert "off" in web and "off" in lookup
    elif key and provider == "tavily":
        assert "SEC EDGAR" in web and "allowlisted public pages" in lookup
    else:
        assert ("local Signal archive" in web) is (signal_root and "CP-DR" in modules)


FILING = "Northbridge filing metadata"
FILING_PROSE = "Unlicensed filing excerpt"
OPEN_TITLE = "Northbridge open-feed update"
DENIED_OPEN = "Northbridge denied open-feed update"
DENIED_VENDOR = "Northbridge denied vendor note"
MARKET = "Northbridge ICE BofA FRED 987.654"
LONG_SUMMARY = (VENDOR_SUMMARY + " Refinancing discussions continue." * 15)[:500]
VENDOR_ROWS = [
    (
        f"cs|{VE}|vendor-email://creditsights.com|approved|1|1|{P_IN}|"
        f"{VENDOR_HEADLINE}|{LONG_SUMMARY}|{CREDITSIGHTS_URL}"
    ),
    (
        f"sp|{VE}|vendor-email://spglobal.com|approved|1|0|{P_IN}|"
        f"Northbridge ratings note|{WITHHELD}|{PORTAL}"
    ),
]
FILING_ROW = (
    f"filing|filing|https://sec.gov/northbridge|approved|0|0|{P_IN}|{FILING}|{FILING_PROSE}|"
)
OPEN_ROW = f"news|news|https://ft.com/rss|approved|1|1|{P_IN}|{OPEN_TITLE}|Ongoing talks.|"


def _pack(root: Path, rows: list[str], *, private_email: bool = False) -> dict[str, int]:
    ids, _ = _seed(root, rows)
    attachments = []
    if private_email:
        raw = b"Received: by private.mail.invalid\r\nMessage-ID: <private@client.local>\r\n" + _eml(
            body="Independent review in progress. " * 13 + RAW_EMAIL
        )
        attachments.append(news_pack.parse_run_local_email(raw, filename="private.eml"))
    (root / "_news_pack.json").write_bytes(
        news_pack.build_sealed_news_pack(
            news_pack.preview_news_pack(root, ENT, AS_OF), run_local_attachments=attachments
        )
    )
    return ids


def _revoke(root: Path, source: int) -> None:
    _upd(
        root / "signal/signal.db",
        "UPDATE sources SET ai_permitted=0, ai_epoch=ai_epoch+1 WHERE id=?",
        source,
    )


def _assert_revoked_tree(directory: Path, sealed: bytes) -> None:
    immutable = directory / "inputs/news_pack_sealed.json"
    assert immutable.read_bytes() == sealed
    assert not list((directory / "deliveries").glob("*"))
    assert not list((directory / "pending-deliveries").glob("*"))
    for file in (path for path in directory.rglob("*") if path.is_file()):
        raw = file.read_bytes()
        assert all(token.encode() not in raw for token in (REVOKED_REPLY, WITHHELD)), file
        assert file.name != "news_pack_view.json", file
        if file in (immutable, directory / "inputs" / cpos._sha(sealed)):
            assert raw == sealed
        else:
            assert all(
                token.encode() not in raw
                for token in (VENDOR_HEADLINE, VENDOR_SUMMARY, CREDITSIGHTS_URL)
            ), file
    assert not list((directory / "requests/CP-NEWS").rglob("*.response.md"))
    assert not list(directory.rglob("delivery.json"))


def _assert_revocation_receipt(prepared):
    live = prepared.directory / "live"
    [receipt] = [
        p
        for p in live.glob("modules/*/*.response.json")
        if json.loads(p.read_bytes())["kind"] == "revoked_after_dispatch"
    ]
    assert list(receipt.parent.iterdir()) == [receipt]
    ledger = Budget(prepared.plan.provider_cap_usd, live)
    [settled] = [r for r in read_reservation_snapshot(live) if r.settled_usd == Decimal("0.05")]
    assert json.loads(receipt.read_bytes()) == {
        "kind": "revoked_after_dispatch",
        "error_class": "signal_authority_revoked",
        "reservation_id": settled.call_id,
    }
    assert settled.call_id in ledger.settled_calls and ledger.spent == Decimal("0.05")
    assert not ledger.unsettled


class _ReviewPause(Exception):
    pass


def _accepted(directory: Path, module: str) -> Path:
    [response] = (directory / "requests" / module).glob("*/1.response.md")
    return response


def test_news_revocation_after_rendering_prevents_publication(tmp_path, monkeypatch):
    source = _pack(tmp_path, VENDOR_ROWS)["cs"]
    original = _prepare(tmp_path, MODULES, (tmp_path / "_news_pack.json").read_bytes())
    directory = original.directory
    sealed = (directory / "inputs/news_pack_sealed.json").read_bytes()

    def exchange(request, index):
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(original, request)
        if index == 0:
            return turn(NEWS_READ)
        assert VENDOR_SUMMARY.encode() in handoff._request_bytes(request)
        answer = _news_answer(request, REVOKED_REPLY + ".")
        assert answer.turn is not None
        return _ok(*answer.turn.tool_calls, raw=REVOKED_REPLY.encode())

    def pause(task, raw):
        if task.module_id == "CP-NEWS":
            assert REVOKED_REPLY.encode() in raw
            raise _ReviewPause

    runtime = _runtime(FakeNet())
    with pytest.raises(_ReviewPause):
        _execute(original, _Recorded(exchange), runtime, on_handoff=pause)
    previous = _accepted(directory, "CP-NEWS")
    response = previous.read_bytes()
    assert any(
        REVOKED_REPLY.encode() in f.read_bytes() for f in (directory / "live/raw").glob("*.json")
    )
    request = json.loads(previous.with_name("1.request.json").read_bytes())
    clean_dir = directory / "requests/CP-0"
    clean = _snapshot(clean_dir)

    # Stage the accepted handoff as a retained input beside the replay manifest.
    replay = tmp_path / "replay"
    replay.mkdir()
    for name in ("inputs", "instructions"):
        shutil.copytree(directory / name, replay / name)

    def pin(path):
        raw = path.read_bytes()
        (replay / path.name).write_bytes(raw)
        return cpos.HandoffInput(path=path.name, sha256=cpos._sha(raw))

    kept = cpos.RetainedHandoff(
        **pin(previous).model_dump(),
        source_hashes={name: spec.sha256 for name, spec in original.plan.sources.items()},
        upstream=request["handoffs"],
        origin_request=pin(previous.with_name("1.request.json")),
        review=pin(previous.with_name("1.review.json")),
        signal_authority=pin(previous.with_name("1.signal_authority.json")),
    )
    resumed = _updated_plan(
        replace(original, manifest=replay / "workflow.json"), retained_handoffs={"CP-NEWS": kept}
    )
    verify = cpos.verify_delivery

    def revoke_at_publish(manifest, staging):
        receipt = verify(manifest, staging)
        assert staging.parent == directory / "pending-deliveries"
        assert receipt.is_file()
        assert any(
            REVOKED_REPLY.encode() in f.read_bytes() for f in staging.rglob("*") if f.is_file()
        )
        assert previous.read_bytes() == response
        assert (directory / "inputs" / kept.sha256).read_bytes() == response
        _revoke(tmp_path, source)
        return receipt

    monkeypatch.setattr(cpos, "verify_delivery", revoke_at_publish)
    adapter = _Recorded(lambda *_: pytest.fail("retained or accepted module dispatched"))
    monkeypatch.setattr(cpos, "live_adapter_for", lambda *_: adapter)
    with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
        cpos.run_live_handoffs(
            resumed.manifest,
            directory,
            ruling=submissions.STANDING_RULING,
            check=launch.checker(resumed.layout),
            config=CONFIG,
            environ={},
            signal_root=tmp_path,
            approved_cap_usd=original.plan.provider_cap_usd,
        )
    _assert_publication_stop(directory)
    _assert_revoked_tree(directory, sealed)
    assert clean and _snapshot(clean_dir) == clean
    ledger = Budget(original.plan.provider_cap_usd, directory / "live")
    assert ledger.spent == Decimal("0.05") and not ledger.unsettled


def _assert_publication_stop(directory: Path) -> None:
    [receipt] = [event for event in read_events(directory / EVENTS) if event["event"] == "stopped"]
    datetime.strptime(receipt["at"], "%Y-%m-%dT%H:%M:%S%z")
    assert receipt == {
        "at": receipt["at"],
        "event": "stopped",
        "reason": "signal_authority_revoked",
        "module": None,
    }


def _updated_plan(prepared, **updates):
    plan = prepared.plan.model_copy(update=updates)
    prepared.manifest.write_text(plan.model_dump_json())
    return replace(prepared, plan=plan)


@pytest.mark.parametrize("parallel", [False, True])
def test_news_reply_revocation_preserves_clean_handoffs(root, tmp_path, monkeypatch, parallel):
    source, _ = _seed(root, VENDOR_ROWS)
    modules = ("CP-DR", "CP-NEWS") if parallel else MODULES
    layout, record, original = _submitted(root, tmp_path, modules, with_pack=True)
    if parallel:
        original = _updated_plan(original, provider_cap_usd=Decimal(50))
    directory = original.directory
    sealed = (directory / "inputs/news_pack_sealed.json").read_bytes()
    research_accepted, together = Event(), Barrier(2, timeout=10)
    clean_research: list[bytes] = []
    runtime = _runtime(FakeNet())

    def observe(task, raw):
        if task.module_id == "CP-DR":
            clean_research.append(raw)
            research_accepted.set()

    def exchange(request, index):
        module = _context(request)["module_id"]
        if parallel and module in {"CP-NEWS", "CP-DR"} and index == 0:
            together.wait()
        if module != "CP-NEWS":
            return _upstream(original, request)
        if index == 0:
            return replace(turn(NEWS_READ), raw=REVOKED_REPLY.encode())
        assert index == 1 and VENDOR_SUMMARY.encode() in handoff._request_bytes(request)
        if parallel:
            assert research_accepted.wait(timeout=10)
        _revoke(root, source["cs"])
        return _ok(
            ToolCall("write", "write_handoff", {"markdown": REVOKED_REPLY}),
            raw=REVOKED_REPLY.encode(),
        )

    cause = cpos._ModuleLoop._cause

    def primary(loop):
        error = cause(loop)
        _, future = loop.flights["CP-NEWS"]
        assert loop._failure("CP-NEWS", future) is error
        return error

    monkeypatch.setattr(cpos._ModuleLoop, "_cause", primary)
    width = 2 if parallel else 1
    with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked") as failure:
        _execute(
            original,
            _Recorded(exchange),
            runtime,
            width=width,
            signal_root=root,
            on_handoff=observe,
        )
    assert launch_fixture.launched_widths(directory) == [width]
    assert stop_fields(failure.value) == {
        "reason": "signal_authority_revoked",
        "module": "CP-NEWS",
    }
    assert stop_fields(SignalAuthorityRevoked("/private/path secret")) == {
        "reason": "signal_authority_revoked",
    }
    _assert_revoked_tree(directory, sealed)
    _assert_revocation_receipt(original)
    assert _accepted(directory, "CP-0").is_file()
    if parallel:
        assert clean_research == [_accepted(directory, "CP-DR").read_bytes()]
        _resume_without_research(layout, record, original, runtime)


def _resume_without_research(layout, record, original, runtime):
    research = _accepted(original.directory, "CP-DR").read_bytes()
    plan, resumed = _resume(layout, record, original)
    assert plan.remaining == ("CP-NEWS",)

    def finish(request, index):
        assert _context(request)["module_id"] == "CP-NEWS"
        if index == 0:
            return turn(NEWS_READ)
        assert VENDOR_SUMMARY.encode() not in handoff._request_bytes(request)
        return _news_answer(request)

    assert _execute(resumed, _Recorded(finish), runtime, signal_root=layout.root).is_file()
    assert _accepted(resumed.directory, "CP-DR").read_bytes() == research
    _assert_accepted(resumed)


@pytest.mark.parametrize(("include_open", "revoke"), [(False, False), (True, False), (True, True)])
def test_registered_news_open_feed_two_turns(tmp_path, monkeypatch, include_open, revoke):
    sources = _pack(tmp_path, [FILING_ROW, *([OPEN_ROW] if include_open else [])])
    sealed = (tmp_path / "_news_pack.json").read_bytes()
    prepared = _prepare(tmp_path, MODULES, sealed)
    turns: list[int] = []
    real_read = handoff.ModuleTools.read_pages

    def read(tools: handoff.ModuleTools, source_id: str, first: int, last: int) -> str:
        result = real_read(tools, source_id, first, last)
        assert tools.task.module_id == "CP-NEWS"
        if revoke:
            _revoke(tmp_path, sources["news"])
        return result

    monkeypatch.setattr(handoff.ModuleTools, "read_pages", read)

    def exchange(request: TurnRequest, index: int) -> AdapterReply:
        if _context(request)["module_id"] != "CP-NEWS":
            return _upstream(prepared, request)
        turns.append(index)
        if index == 0:
            return turn(NEWS_READ)
        wire = handoff._request_bytes(request)
        assert (OPEN_TITLE.encode() in wire) is include_open
        assert FILING.encode() in wire
        assert FILING_PROSE.encode() not in wire
        return _news_answer(request)

    if revoke:
        with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
            _execute(prepared, _Recorded(exchange), _runtime(FakeNet()))
        assert turns == [0]
        _assert_revoked_tree(prepared.directory, sealed)
    else:
        assert _execute(prepared, _Recorded(exchange), _runtime(FakeNet())).is_file()
        assert turns == [0, 1]
        _assert_accepted(prepared)


def test_registered_parallel_news_and_research_share_sec_pacing_and_retention(
    tmp_path, monkeypatch
):
    prepared = _prepare(tmp_path, ("CP-DR", "CP-NEWS"))
    prepared = _updated_plan(prepared, provider_cap_usd=Decimal(50), max_attempts=1)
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

    assert _execute(prepared, _Recorded(exchange), runtime, width=2, host_search=False).is_file()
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


_DISPLAY_URL_FIELDS = ("display_only_url", "displayOnlyUrl")


def _assert_no_display_url_fields(value: object) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            _assert_no_display_url_fields(key)
            _assert_no_display_url_fields(child)
    elif isinstance(value, list):
        for child in value:
            _assert_no_display_url_fields(child)
    elif isinstance(value, str):
        for field in _DISPLAY_URL_FIELDS:
            assert field not in value


def test_registered_news_outbound_serialized_payload(tmp_path, monkeypatch):
    private_name = "Northbridge Private Watchlist"
    accounts = tmp_path / "accounts"
    accounts.mkdir(mode=0o700)
    watchlist = WatchlistStore(accounts).create(OWNER, {**PAYLOAD, "name": private_name}, now=AT)
    assert watchlist["shared"] is False
    _pack(
        tmp_path,
        [
            *VENDOR_ROWS,
            FILING_ROW,
            (
                f"vd|{VE}|vendor-email://moodys.com|approved|0|1|{P_IN}|"
                f"{DENIED_VENDOR}|Unlicensed vendor excerpt|{PORTAL}"
            ),
            (
                f"nd|news|https://ft.com/rss|approved|0|1|{P_IN}|"
                f"{DENIED_OPEN}|Unlicensed open-feed excerpt|"
            ),
            f"mk|market|https://fred.stlouisfed.org/|approved|0|1|{P_IN}|{MARKET}|{MARKET}|",
        ],
        private_email=True,
    )
    sealed = (tmp_path / "_news_pack.json").read_bytes()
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
    tools = [
        {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
        for tool in session.options["tools"]
    ]
    assert NEWS_READ.name in {tool["name"] for tool in tools}
    sdk_data = [session.options["system_message"], session.sent, session.results, tools]
    sdk_payload = json.dumps(sdk_data)
    wire = b"\n".join([*payloads, sdk_payload.encode()])
    result = session.results[NEWS_READ.call_id]
    items = json.loads(result[result.index("{") : result.rindex("}") + 1])["items"]
    by_title = {item["title"]: item for item in items}
    assert by_title[FILING]["summary"] == ""
    excerpt = by_title[VENDOR_HEADLINE]["summary"]
    assert len(LONG_SUMMARY) == 500 and 0 < len(excerpt) <= 300
    assert excerpt.startswith(VENDOR_SUMMARY)
    _assert_no_display_url_fields(sdk_data)
    _assert_no_display_url_fields(items)
    for admitted in (
        VENDOR_HEADLINE,
        VENDOR_SUMMARY,
        "news_pack_view.json",
        "Northbridge ratings note",
    ):
        assert admitted.encode() in wire
    for blocked in (
        *_DISPLAY_URL_FIELDS,
        CREDITSIGHTS_URL,
        PORTAL,
        DENIED_VENDOR,
        DENIED_OPEN,
        "Unlicensed vendor excerpt",
        "Unlicensed open-feed excerpt",
        "987.654",
        FILING_PROSE,
        private_name,
        "news_pack_sealed.json",
        "_news_pack.json",
        WITHHELD,
        RAW_EMAIL,
        "Received:",
        "Message-ID:",
    ):
        assert blocked.encode() not in wire
    _assert_accepted(prepared)

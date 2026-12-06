"""Tests for Task 1b.1: Copilot host-search wiring, Signal injection & 2-pass depth gate."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_cpdr_websearch import BRAVE_KEY, TAVILY_KEY, _runtime
from test_handoff_loop import Adapter, task, turn
from test_weblookup import CUTOFF, UA_ENV, UA_VALUE, FakeNet, ok

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.runs import Record, command
from deploy_workflow.model.budget import Budget
from deploy_workflow.model.handoff import (
    HOST_SEARCH_NAMES,
    HOST_WEB_SEARCH_RULES,
    LOOKUP_NAMES,
    READS_FULL,
    HandoffExecutor,
    host_web_search_offered,
    web_lookup_offered,
)
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import host_web_search_run, make_signal_story_search
from deploy_workflow.owners.cpos_launch import (
    CPDR_TWO_PASS_BLOCK,
    METHOD_MARK,
    _web_line,
    checker,
    prepare,
)
from deploy_workflow.research.contracts import ResearchError
from deploy_workflow.research.plan import (
    DEPTH_STATE_FILENAME,
    PLAN_FILENAME,
    DepthTracker,
    ResearchPlan,
    _token_present,
    _visible_handoff_lines,
    load_research_plan,
    save_research_plan,
    validate_research_plan,
)
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, SEARCH_PROVIDER_ENV
from deploy_workflow.run_events import EVENTS, read_events
from deploy_workflow.signal import store as signal_store
from deploy_workflow.signal.feeds import Entry

NEWS_URL = "https://news.example.com/article"


class CopilotFakeAdapter(Adapter):
    """Fake Copilot adapter with configurable config_id and optional prompt_admits."""

    ruling = Path("synthetic")

    def __init__(
        self,
        *replies: Any,
        config_id: str = "copilot-sol-medium",
        admits: int | None = None,
    ) -> None:
        super().__init__(*replies)
        self.config_id = config_id
        self._admits = admits

    def prompt_admits(self, _digest: str) -> int | None:
        return self._admits


def _cturn(*calls: ToolCall) -> Any:
    return replace(turn(*calls), billed_usd=Decimal("0.01"))


def _plan_payload(
    *,
    num_questions: int = 4,
    include_bear: bool = True,
    peer_targets: list[str] | None = None,
    is_peer_discovery: bool = False,
) -> dict[str, Any]:
    questions: list[dict[str, Any]] = []
    for idx in range(1, num_questions + 1):
        is_bear = include_bear and idx == num_questions
        questions.append(
            {
                "id": f"Q{idx}",
                "question": (
                    f"What downside covenant breach threatens Northbridge Holdings on item {idx}?"
                    if is_bear
                    else f"What external filings exist for Northbridge Holdings topic {idx}?"
                ),
                "focus": "bear_case" if is_bear else "credit_risk",
                "is_bear_case": is_bear,
                "is_peer_discovery": is_peer_discovery and idx == 1,
                "search_terms": [
                    "Northbridge covenant breach" if is_bear else f"Northbridge topic {idx}"
                ],
            }
        )
    payload: dict[str, Any] = {
        "issuer_scope": "Northbridge Holdings",
        "bear_case_hypothesis": "Margin compression could trigger senior leverage covenant breach.",
        "questions": questions,
    }
    if peer_targets is not None:
        payload["peer_targets"] = peer_targets
    return payload


def _cpdr_base_task(
    *,
    case_kind: str = "public",
    sources: dict[str, bytes] | None = None,
    instructions: bytes = b"Verify external evidence and preserve gaps.",
):
    base = task()
    return replace(
        base,
        run=base.run.model_copy(
            update={
                "issuer_id": "NBH",
                "issuer_name": "Northbridge Holdings",
                "as_of": CUTOFF,
                "case_kind": case_kind,
                "requested_modules": ("CP-0", "CP-1", "CP-DR", "CP-1C"),
            }
        ),
        module_id="CP-DR",
        instructions=instructions,
        sources=sources or {"lender-pack.txt": b"Northbridge Holdings EBITDA 425 million."},
        handoffs={},
    )


def _article_html(quote: str) -> tuple[int, dict[str, str], bytes]:
    body = (
        "<html><head>"
        "<meta property='article:published_time' content='2025-05-10'>"
        "</head><body>"
        f"<p>{quote}</p>"
        "</body></html>"
    ).encode()
    return ok(body, "text/html")


def _brave_hits(*urls: tuple[str, str]) -> tuple[int, dict[str, str], bytes]:
    results = [
        {
            "title": title,
            "url": url,
            "description": f"Snippet for {title}",
            "page_age": "2025-05-10",
        }
        for title, url in urls
    ]
    return ok(json.dumps({"web": {"results": results}}).encode("utf-8"), "application/json")


def _handoff_doc(
    *,
    source_rows: str,
    findings: str,
    gaps: str = "None.",
) -> str:
    return (
        "## Request\nNorthbridge Holdings\n"
        "## Sources\n"
        "| Source | URL | Publisher | Stated date | Source type |\n"
        "|---|---|---|---|---|\n"
        f"{source_rows}\n"
        f"## Findings\n{findings}\n"
        "## Calculations\nNone\n"
        f"## Gaps\n{gaps}\n"
        "## Next module\nCP-1C\n"
    )


def _context_file(tmp_path: Path, *, case_kind: str = "public") -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    data = json.loads((root / "cases" / "cpdr-context-cutoff" / "context.json").read_text())
    data["run"].update(
        pathway="credit_snapshot", as_of="2025-06-30", case_kind=case_kind, cutoff=""
    )
    data["identity"].update(issuer_name="Northbridge Holdings", issuer_id="nbh")
    data["valuation"].update(peer_source="cp_dr_public", peers=[])
    path = tmp_path / "context.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _issuer_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "issuer"
    folder.mkdir(exist_ok=True)
    (folder / "memo.txt").write_text("Northbridge Holdings EBITDA 425.", encoding="utf-8")
    return folder


# 1. ResearchPlan validation & persistence ------------------------------------------------------


def test_research_plan_validation_and_roundtrip(tmp_path: Path) -> None:
    valid_4 = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(valid_4, ResearchPlan)
    assert len(valid_4.questions) == 4

    valid_6 = validate_research_plan(_plan_payload(num_questions=6))
    assert isinstance(valid_6, ResearchPlan)
    assert len(valid_6.questions) == 6

    too_few = validate_research_plan(_plan_payload(num_questions=3))
    assert isinstance(too_few, str)
    too_many = validate_research_plan(_plan_payload(num_questions=7))
    assert isinstance(too_many, str)

    dup = _plan_payload(num_questions=4)
    dup["questions"][1]["id"] = "q1"
    dup_err = validate_research_plan(dup)
    assert isinstance(dup_err, str) and "duplicate question id" in dup_err

    no_bear = validate_research_plan(_plan_payload(num_questions=4, include_bear=False))
    assert isinstance(no_bear, str) and "is_bear_case" in no_bear

    peers_missing = validate_research_plan(_plan_payload(num_questions=4), require_peers=True)
    assert isinstance(peers_missing, str) and "peer" in peers_missing.lower()
    peers_via_targets = validate_research_plan(
        _plan_payload(num_questions=4, peer_targets=["PeerCo"]), require_peers=True
    )
    assert isinstance(peers_via_targets, ResearchPlan)
    peers_via_q = validate_research_plan(
        _plan_payload(num_questions=4, is_peer_discovery=True), require_peers=True
    )
    assert isinstance(peers_via_q, ResearchPlan)

    extra = _plan_payload(num_questions=4)
    extra["unexpected"] = 123
    assert isinstance(validate_research_plan(extra), str)

    missing_path = tmp_path / "missing" / PLAN_FILENAME
    assert load_research_plan(missing_path) is None

    saved_path = tmp_path / "attempt" / PLAN_FILENAME
    save_research_plan(saved_path, valid_4)
    assert load_research_plan(saved_path) == valid_4
    assert not saved_path.with_name(f".{PLAN_FILENAME}.tmp").exists()

    corrupt_path = tmp_path / "corrupt.json"
    corrupt_path.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ResearchError):
        load_research_plan(corrupt_path)


# 2. Dedicated depth pushback slot outside MAX_WRITES = 3 ---------------------------------------


def test_shallow_completion_triggers_free_depth_pushback_preserving_max_writes(
    tmp_path: Path,
) -> None:
    quote = "Northbridge Holdings signed an aftermarket service extension."
    net = FakeNet(
        handler=lambda host, _path: (
            _brave_hits(("Article", NEWS_URL))
            if host == "api.search.brave.com"
            else _article_html(quote)
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})

    # Inspect the retained web source id deterministically from content hash:
    import hashlib

    body_bytes = _article_html(quote)[2]
    web_id = f"web-{hashlib.sha256(body_bytes).hexdigest()[:12]}"

    shallow_md = _handoff_doc(
        source_rows=f"| {web_id} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f'[Q1] "{quote}"\nBasis: {web_id}, page 1.',
    )
    complete_md = _handoff_doc(
        source_rows=f"| {web_id} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f'[Q1] [Q2] "{quote}"\nBasis: {web_id}, page 1.',
        gaps="Q3, Q4: searched external sources; no adverse filings found.",
    )

    # Check rejects drafts unless marker "##ACCEPTED_MARKER##" is included, simulating 2 normal
    # checker rejections BEFORE write #3 succeeds -> proving all 3 MAX_WRITES remain intact!
    def strict_check(_task: Any, raw: bytes) -> tuple[str, ...]:
        text = raw.decode("utf-8")
        if "##ACCEPTED_MARKER##" not in text:
            return ("Missing required analytical marker.",)
        return ()

    adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings aftermarket"}),
            ToolCall("f1", "fetch_page", {"url": NEWS_URL}),
        ),
        _cturn(ToolCall("r1", "read_pages", {"source_id": web_id, "first": 1, "last": 1})),
        # Attempt 0: shallow (missing bear-case search + Q2/Q3/Q4) -> DEPTH_PUSHBACK (0 writes)
        _cturn(ToolCall("w0", "write_handoff", {"markdown": shallow_md})),
        # Now run bear-case search, then burn 2 normal checker rejections, then pass on 3rd write!
        _cturn(ToolCall("s2", "web_search", {"query": "Northbridge Holdings covenant breach"})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": complete_md})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": complete_md + "\n<!-- retry 2 -->"})),
        _cturn(
            ToolCall(
                "w3",
                "write_handoff",
                {"markdown": complete_md + "\n<!-- ##ACCEPTED_MARKER## -->"},
            )
        ),
        config_id="copilot-opus-high",
    )

    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=strict_check,
        events=tmp_path / "events",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    accepted = executor(_cpdr_base_task()).decode("utf-8")
    assert "##ACCEPTED_MARKER##" in accepted

    # Verify the depth pushback message named missing bear-case + Q2, Q3, Q4 with 3 writes left.
    pushback_msg = next(
        m.text for m in adapter.requests[4].messages if m.text.startswith("DEPTH_PUSHBACK")
    )
    assert "3 writes left" in pushback_msg
    assert "Q2, Q3, Q4" in pushback_msg
    assert "bear-case" in pushback_msg

    # Verify the 2 subsequent rejections had 2 writes left, then 1 write left, then ACCEPTED.
    rej1 = [m.text for m in adapter.requests[6].messages if m.text.startswith("REJECTED")][-1]
    rej2 = [m.text for m in adapter.requests[7].messages if m.text.startswith("REJECTED")][-1]
    assert "REJECTED (2 writes left)" in rej1
    assert "REJECTED (1 writes left)" in rej2

    attempt_dir = next((tmp_path / "live" / "modules").iterdir())
    assert (attempt_dir / "depth_pushback.draft.md").is_file()
    assert (attempt_dir / "depth_pushback.review.json").is_file()
    assert (attempt_dir / "3.draft.md").is_file()
    assert any(ev["event"] == "depth_pushback" for ev in read_events(tmp_path / "events" / EVENTS))


# 3. Fetch-before-cite preservation (hosted_search=False) & USD 0.00 OpenAI hold ---------------


def test_copilot_host_search_enforces_fetch_before_cite_and_zero_search_fee(
    tmp_path: Path,
) -> None:
    import hashlib

    quote = "Northbridge Holdings renewed its primary facility."
    body_bytes = _article_html(quote)[2]
    web_id = f"web-{hashlib.sha256(body_bytes).hexdigest()[:12]}"

    net = FakeNet(
        handler=lambda host, _path: (
            _brave_hits(("Article", NEWS_URL))
            if host == "api.search.brave.com"
            else _article_html(quote)
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})

    # Cites NEWS_URL without having called fetch_page -> must fail _unfetched ("not fetched")!
    unfetched_md = _handoff_doc(
        source_rows=f"| News | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings="No fetched evidence yet.",
        gaps="Q1, Q2, Q3, Q4: searched external sources; pending fetch.",
    )
    fetched_md = _handoff_doc(
        source_rows=f"| {web_id} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f'[Q1] [Q2] "{quote}"\nBasis: {web_id}, page 1.',
        gaps="Q3, Q4: searched external sources; no adverse filings found.",
    )

    adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings covenant breach"}),
        ),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": unfetched_md})),
        _cturn(ToolCall("f1", "fetch_page", {"url": NEWS_URL})),
        _cturn(ToolCall("r1", "read_pages", {"source_id": web_id, "first": 1, "last": 1})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": fetched_md})),
    )

    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=tmp_path / "events",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    out = executor(_cpdr_base_task()).decode("utf-8")
    assert web_id in out

    # Verify w1 was rejected by _unfetched (hosted_search=False is preserved on Copilot!)
    rej = next(m.text for m in adapter.requests[3].messages if m.text.startswith("REJECTED"))
    assert "not fetched in this run" in rej

    # Verify USD 0.00 OpenAI web_search_usd charged in calls.jsonl / Budget and prepare hold
    calls = [
        json.loads(line)
        for line in (tmp_path / "live" / "calls.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert calls
    assert all(Decimal(c.get("web_search_usd", "0")) == Decimal(0) for c in calls)
    assert Budget(Decimal(10), tmp_path / "live").spent == sum(
        Decimal(c["settled_usd"]) for c in calls
    )

    ctx = _context_file(tmp_path, case_kind="public")
    issuer = _issuer_folder(tmp_path)
    p_no_search = prepare(ctx, issuer, tmp_path / "prep1", config="copilot-sol-medium", cap="20")
    p_with_flag = prepare(
        ctx, issuer, tmp_path / "prep2", config="copilot-sol-medium", cap="20", web_search=False
    )
    assert p_no_search.hold == p_with_flag.hold


# 4. Private & public happy paths, synthetic off, --web-lookup off, invalid config guards -------


def test_private_case_two_pass_happy_path_and_leak_guard(tmp_path: Path) -> None:
    import hashlib

    assert web_lookup_offered("default", "CP-DR", "private") is True
    assert web_lookup_offered("default", "CP-DR", "synthetic") is False
    assert host_web_search_offered(True, "CP-DR", "private") is True
    assert host_web_search_offered(True, "CP-DR", "synthetic") is False

    quote = "Northbridge Holdings posted steady private aftermarket volumes."
    body_bytes = _article_html(quote)[2]
    web_id = f"web-{hashlib.sha256(body_bytes).hexdigest()[:12]}"

    net = FakeNet(
        handler=lambda host, _path: (
            _brave_hits(("Private Lead", NEWS_URL))
            if host == "api.search.brave.com"
            else _article_html(quote)
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})

    accepted_md = _handoff_doc(
        source_rows=f"| {web_id} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f'[Q1] [Q2] "{quote}"\nBasis: {web_id}, page 1.',
        gaps="Q3, Q4: searched external sources; no adverse filings found.",
    )
    adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        # Leak attempt with private uploaded figure 425 -> must be blocked before network!
        _cturn(ToolCall("leak", "web_search", {"query": "Northbridge Holdings EBITDA 425"})),
        # Safe public-name + bear-case search succeeds for private issuer!
        _cturn(ToolCall("s1", "web_search", {"query": "Northbridge Holdings covenant breach"})),
        _cturn(ToolCall("f1", "fetch_page", {"url": NEWS_URL})),
        _cturn(ToolCall("r1", "read_pages", {"source_id": web_id, "first": 1, "last": 1})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": accepted_md})),
    )

    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=tmp_path / "events",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    out = executor(_cpdr_base_task(case_kind="private")).decode("utf-8")
    assert web_id in out
    leak_reply = next(
        m.text for m in adapter.requests[2].messages if "QUERY_BLOCKED_LEAK" in m.text
    )
    assert "source_figure" in leak_reply


def test_web_lookup_off_and_executor_provider_guards(tmp_path: Path) -> None:
    valid_md = _handoff_doc(source_rows="", findings="ok")
    adapter = CopilotFakeAdapter(_cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})))
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="off",
        host_web_search=True,
    )
    executor(_cpdr_base_task(case_kind="public"))
    req = adapter.requests[0]
    tool_names = {t.name for t in req.tools}
    assert tool_names.isdisjoint(HOST_SEARCH_NAMES)
    assert tool_names.isdisjoint(LOOKUP_NAMES)
    assert HOST_WEB_SEARCH_RULES not in req.messages[0].text

    with pytest.raises(ValueError, match="cannot both be enabled"):
        HandoffExecutor(
            tmp_path / "bad1",
            adapter=Adapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_search=True,
            host_web_search=True,
        )
    with pytest.raises(ValueError, match="Copilot only"):
        HandoffExecutor(
            tmp_path / "bad2",
            adapter=Adapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            host_web_search=True,
        )


# 5. Deterministic resume reconstruction & corrupt fail-closed ----------------------------------


def test_depth_tracker_resume_reconstruction_and_corrupt_fail_closed(tmp_path: Path) -> None:
    folder = tmp_path / "attempt"
    folder.mkdir()
    tracker = DepthTracker.load(folder)
    assert tracker.plan is None
    assert tracker.depth_pushback_used is False

    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)
    tracker.set_plan(plan)
    tracker.record_search("Northbridge Holdings revenue")
    tracker.record_search("Northbridge Holdings covenant breach")
    tracker.record_read("web-1234567890ab")
    tracker.mark_pushback_used()

    reloaded = DepthTracker.load(folder)
    assert reloaded.plan == plan
    assert reloaded.search_queries == [
        "Northbridge Holdings revenue",
        "Northbridge Holdings covenant breach",
    ]
    assert reloaded.bear_case_searched is True
    assert reloaded.read_source_ids == {"web-1234567890ab"}
    assert reloaded.depth_pushback_used is True

    # Corrupt depth_state.json -> fails closed without crash or bypass!
    (folder / DEPTH_STATE_FILENAME).write_text("{corrupt json", encoding="utf-8")
    corrupt_state = DepthTracker.load(folder)
    assert corrupt_state.depth_pushback_used is False
    assert corrupt_state.search_queries == []
    assert corrupt_state.bear_case_searched is False
    assert corrupt_state.read_source_ids == set()
    assert corrupt_state.check_handoff("## Findings\nNothing\n## Gaps\nNone")

    # Corrupt research_plan.json -> fails closed with plan=None!
    (folder / PLAN_FILENAME).write_text("{bad plan", encoding="utf-8")
    corrupt_plan = DepthTracker.load(folder)
    assert corrupt_plan.plan is None
    assert corrupt_plan.depth_pushback_used is False


# 6. read_cap enforcement on search tools -------------------------------------------------------


def test_read_cap_caps_search_tools_without_hitting_network_once_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    net = FakeNet(handler=lambda _h, _p: _brave_hits(("Hit", NEWS_URL)))
    sig_calls: list[str] = []

    def fake_sig(q: str, _c: date, _l: int) -> list[dict[str, Any]]:
        sig_calls.append(q)
        return [
            {
                "title": "Story",
                "source": "FT",
                "published_at": "2025-05-01",
                "summary": "S" * 300,
                "link": NEWS_URL,
            }
        ]

    rt = _runtime(
        net,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY},
        signal_search=fake_sig,
    )

    # First turn: 3 search calls in one turn. Patch _read_cap to allow request + 1st small hit
    # (or 0 bytes past request) so READS_FULL triggers and subsequent calls never hit network!
    valid_md = _handoff_doc(source_rows="", findings="ok")
    adapter = CopilotFakeAdapter(
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings"}),
            ToolCall("s2", "sec_efts_search", {"query": "Northbridge Holdings"}),
            ToolCall("s3", "signal_search", {"query": "Northbridge Holdings"}),
        ),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": valid_md})),
    )

    monkeypatch.setattr(HandoffExecutor, "_read_cap", lambda _self, _digest: 100)
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    executor(_cpdr_base_task())
    assert net.requests == []
    assert sig_calls == []
    tool_msgs = [m.text for m in adapter.requests[1].messages if m.role == "tool"]
    assert tool_msgs == [READS_FULL, READS_FULL, READS_FULL]

    # Also test partial mid-turn saturation: 1st call executes and exceeds cap -> latches READS_FULL
    # so 2nd & 3rd calls in the same turn never hit network/callback!
    net2 = FakeNet(handler=lambda _h, _p: _brave_hits(("Hit", NEWS_URL)))
    sig_calls2: list[str] = []

    def fake_sig2(q: str, _c: date, _l: int) -> list[dict[str, Any]]:
        sig_calls2.append(q)
        return []

    rt2 = _runtime(
        net2,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY},
        signal_search=fake_sig2,
    )
    adapter2 = CopilotFakeAdapter(
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings"}),
            ToolCall("s2", "sec_efts_search", {"query": "Northbridge Holdings"}),
            ToolCall("s3", "signal_search", {"query": "Northbridge Holdings"}),
        ),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": valid_md})),
    )

    # Measure exact request size dynamically via _read_cap on first turn
    real_turn = HandoffExecutor._turn

    def cap_matching_turn(self: HandoffExecutor, *args: Any) -> Any:
        from dataclasses import asdict

        from deploy_workflow.model.turn import dump_json

        req_bytes = len(dump_json(asdict(args[4])))
        monkeypatch.setattr(self, "_read_cap", lambda _d: req_bytes + 50)
        return real_turn(self, *args)

    monkeypatch.undo()
    monkeypatch.setattr(HandoffExecutor, "_turn", cap_matching_turn)

    executor2 = HandoffExecutor(
        tmp_path / "live2",
        adapter=adapter2,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt2,
    )
    executor2(_cpdr_base_task())
    assert len(net2.requests) == 1  # only the 1st call hit the network
    assert sig_calls2 == []  # 3rd call never ran after 1st exceeded read_cap
    tool_msgs2 = [m.text for m in adapter2.requests[1].messages if m.role == "tool"]
    assert tool_msgs2 == [READS_FULL, READS_FULL, READS_FULL]


# 7. Concurrent WAL read-only signal_search & inbox/runs wiring -------------------------------


def test_signal_story_search_wal_concurrent_cutoff_fts_and_inbox_runs(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    layout = Layout(root)
    record = Record("r1", "credit_snapshot", "nbh", "queued", "2025-06-30T00:00:00Z")

    # Before signal.db exists, runs.command must NOT pass --signal-root.
    argv_no_db = command(layout, record, Path("c.json"), launcher=["py"], ruling=Path("r.md"))
    assert "--signal-root" not in argv_no_db

    db = signal_store.open_db(root)
    try:
        src_id = signal_store.propose_source(
            db, "Financial Times", "news", "https://ft.com/rss", "alice"
        )
        signal_store.set_source_state(db, src_id, "approved")
        with db:
            db.execute("INSERT INTO users(name, role) VALUES(?, ?)", ("secret-user-1", "admin"))
            db.execute(
                "INSERT INTO topics(name, keywords, kinds, created_by, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                ("secret-topic", "northbridge", "news", "secret-user-1", "2025-05-01T00:00:00Z"),
            )
        signal_store.add_story(
            db,
            src_id,
            Entry(
                title="Northbridge Holdings debt covenant update",
                link="https://ft.com/nb-1",
                published=datetime(2025, 5, 10, 12, 0, tzinfo=UTC),
                summary="Leverage tightened ahead of Q2.",
            ),
            datetime(2025, 5, 10, 12, 5, tzinfo=UTC),
        )
        signal_store.add_story(
            db,
            src_id,
            Entry(
                title="O'Reilly Media (A*B) NOT C credit note",
                link="https://ft.com/oreilly",
                published=datetime(2025, 5, 11, 12, 0, tzinfo=UTC),
                summary="Special FTS5 punctuation test.",
            ),
            datetime(2025, 5, 11, 12, 5, tzinfo=UTC),
        )
        signal_store.add_story(
            db,
            src_id,
            Entry(
                title="Northbridge Holdings post-cutoff event",
                link="https://ft.com/nb-future",
                published=datetime(2025, 7, 15, 12, 0, tzinfo=UTC),
                summary="Must be excluded by cutoff.",
            ),
            datetime(2025, 7, 15, 12, 5, tzinfo=UTC),
        )

        # Once signal.db exists, runs.command passes --signal-root <layout.root>.
        argv_with_db = command(layout, record, Path("c.json"), launcher=["py"], ruling=Path("r.md"))
        idx = argv_with_db.index("--signal-root")
        assert argv_with_db[idx + 1] == str(layout.root)

        cb = make_signal_story_search(root)
        assert cb is not None

        # Concurrent 1 writer thread (25 bounded writes, macOS-safe) + reader probes.
        errors: list[BaseException] = []

        def writer() -> None:
            wconn = signal_store.open_db(root)
            try:
                for i in range(25):
                    signal_store.add_story(
                        wconn,
                        src_id,
                        Entry(
                            title=f"Northbridge concurrent story {i}",
                            link=f"https://ft.com/concurrent/{i}",
                            published=datetime(2025, 5, 12, 12, i % 60, tzinfo=UTC),
                            summary="Concurrent WAL write.",
                        ),
                        datetime(2025, 5, 12, 13, 0, tzinfo=UTC),
                    )
            except sqlite3.Error as exc:
                errors.append(exc)
            finally:
                wconn.close()

        thread = threading.Thread(target=writer)
        thread.start()
        for _ in range(15):
            rows = cb("Northbridge", CUTOFF, 10)
            assert all(type(r) is dict for r in rows)
            assert all(not isinstance(r, sqlite3.Row) for r in rows)
            assert all(str(r["published_at"])[:10] <= CUTOFF.isoformat() for r in rows)
            assert all("secret-user-1" not in json.dumps(r) for r in rows)
            assert all("secret-topic" not in json.dumps(r) for r in rows)
        thread.join(timeout=10)
        assert errors == []

        # FTS5 special characters must not raise OperationalError.
        fts_special = cb("O'Reilly: (A*B) NOT C", CUTOFF, 5)
        assert len(fts_special) == 1
        assert fts_special[0]["link"] == "https://ft.com/oreilly"

        # Missing DB fails open with empty list.
        missing_cb = make_signal_story_search(tmp_path / "absent")
        assert missing_cb is not None and missing_cb("Northbridge", CUTOFF, 5) == []
    finally:
        db.close()


# 8. Launcher _web_line & pre-METHOD_MARK prompt injection ------------------------------------


def test_launcher_web_line_and_pre_method_mark_prompt_injection(tmp_path: Path) -> None:
    assert host_web_search_run("copilot-sol-medium") is True
    assert host_web_search_run("copilot-opus-high") is True
    assert host_web_search_run("sol-medium") is False

    issuer = _issuer_folder(tmp_path)
    pub_ctx = _context_file(tmp_path / "pub", case_kind="public")
    priv_ctx = _context_file(tmp_path / "priv", case_kind="private")
    syn_ctx = _context_file(tmp_path / "syn", case_kind="synthetic")

    prep_pub = prepare(
        pub_ctx,
        issuer,
        tmp_path / "out_pub",
        config="copilot-sol-medium",
        cap="20",
        modules=("CP-DR",),
    )
    prep_priv = prepare(
        priv_ctx,
        issuer,
        tmp_path / "out_priv",
        config="copilot-sol-medium",
        cap="20",
        modules=("CP-DR",),
    )
    prep_syn = prepare(
        syn_ctx,
        issuer,
        tmp_path / "out_syn",
        config="copilot-sol-medium",
        cap="20",
        modules=("CP-DR",),
    )
    prep_oai = prepare(pub_ctx, issuer, tmp_path / "out_oai", config="sol-medium", cap="20")

    # _web_line with Brave, Tavily, unset key, and synthetic case; key never echoed!
    brave_line = _web_line(prep_pub, "copilot-sol-medium", None, {SEARCH_API_KEY_ENV: BRAVE_KEY})
    assert brave_line == (
        "Web:      CP-DR searches via host Search API (brave), SEC EDGAR, and public HTTPS fetch",
    )
    assert BRAVE_KEY not in brave_line[0]

    tavily_line = _web_line(
        prep_pub,
        "copilot-sol-medium",
        None,
        {SEARCH_API_KEY_ENV: TAVILY_KEY, SEARCH_PROVIDER_ENV: "tavily"},
    )
    assert tavily_line == (
        "Web:      CP-DR searches via host Search API (tavily), SEC EDGAR, and public HTTPS fetch",
    )
    assert TAVILY_KEY not in tavily_line[0]

    unset_line = _web_line(prep_pub, "copilot-sol-medium", None, {})
    assert unset_line == (
        (
            "Web:      CP-DR uses SEC EDGAR, local Signal archive, and public HTTPS fetch "
            "(CREDIT_OS_SEARCH_API_KEY not set)"
        ),
    )
    assert _web_line(prep_syn, "copilot-sol-medium", None, {SEARCH_API_KEY_ENV: BRAVE_KEY}) == (
        "Web:      off: synthetic case",
    )

    # CPDR_TWO_PASS_BLOCK sits strictly before METHOD_MARK on Copilot public & private CP-DR.
    for out_dir, prep in ((tmp_path / "out_pub", prep_pub), (tmp_path / "out_priv", prep_priv)):
        text = (out_dir / prep.plan.instructions["CP-DR"].path).read_text(encoding="utf-8")
        head, _, method = text.partition(METHOD_MARK)
        assert CPDR_TWO_PASS_BLOCK in head
        assert CPDR_TWO_PASS_BLOCK not in method

    for out_dir, prep in ((tmp_path / "out_syn", prep_syn), (tmp_path / "out_oai", prep_oai)):
        text = (out_dir / prep.plan.instructions["CP-DR"].path).read_text(encoding="utf-8")
        assert CPDR_TWO_PASS_BLOCK not in text
    assert len(CPDR_TWO_PASS_BLOCK) <= 750
    assert cpos_launch.CPDR_TWO_PASS_BLOCK == CPDR_TWO_PASS_BLOCK


def test_module_tools_depth_tracker_locks_plan_and_records_unconfigured_and_signal(
    tmp_path: Path,
) -> None:
    import hashlib

    from deploy_workflow.model.handoff import ModuleTools
    from deploy_workflow.research.weblookup import RunScope, WebLookup
    from deploy_workflow.research.websearch import WebSearchClient

    quote = "Northbridge Holdings liquidity covenant."
    body_bytes = _article_html(quote)[2]
    web_id = f"web-{hashlib.sha256(body_bytes).hexdigest()[:12]}"

    net = FakeNet(handler=lambda _h, _p: _article_html(quote))
    rt = _runtime(
        net,
        env={UA_ENV: UA_VALUE},  # intentionally omit SEARCH_API_KEY_ENV -> search_api_unconfigured
        signal_search=lambda _q, _c, _l: [
            {
                "title": "Northbridge covenant breach",
                "source": "FT",
                "published_at": "2025-05-01",
                "summary": "Facility pressure.",
                "link": NEWS_URL,
            }
        ],
    )
    lookup = WebLookup(RunScope(tmp_path / "run", CUTOFF, "CP-DR"), rt)
    client = WebSearchClient(rt, CUTOFF)
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt, require_peers=True)
    tools = ModuleTools(
        _cpdr_base_task(case_kind="private"),
        attempt,
        lambda _t, _r: (),
        tmp_path / "events",
        lookup=lookup,
        lookup_dir=tmp_path / "run",
        search_client=client,
        depth_tracker=tracker,
    )

    # require_peers=True rejects plan without peer_targets or is_peer_discovery=True.
    bad_plan = tools.call("write_research_plan", _plan_payload(num_questions=4))
    assert bad_plan.startswith("ERROR:")

    # Valid plan writes & locks research_plan.json; second call is refused.
    ok_plan = tools.call(
        "write_research_plan", _plan_payload(num_questions=4, peer_targets=["PeerCo"])
    )
    assert "locked" in ok_plan
    locked_plan = tools.call(
        "write_research_plan", _plan_payload(num_questions=4, peer_targets=["PeerCo"])
    )
    assert "already written and locked" in locked_plan

    # Blocked leak query MUST NOT be recorded.
    blocked = tools.call("web_search", {"query": "Northbridge Holdings EBITDA 425"})
    assert blocked.startswith("ERROR: QUERY_BLOCKED_LEAK:")
    assert tracker.search_queries == []

    # search_api_unconfigured query IS recorded in DepthTracker.
    unconf = tools.call("web_search", {"query": "Northbridge Holdings overview"})
    assert "search_api_unconfigured" in unconf
    assert tracker.search_queries == ["Northbridge Holdings overview"]

    # signal_search records query & bear_case_searched, and search_source records read_source_ids.
    sig = tools.call("signal_search", {"query": "Northbridge covenant breach"})
    assert sig.startswith("<<<SIGNAL_SEARCH ")
    assert tracker.bear_case_searched is True
    fetched = tools.call("fetch_page", {"url": NEWS_URL})
    assert fetched.startswith(f"<<<WEB id={web_id}")
    hits = tools.call("search_source", {"source_id": web_id, "query": "liquidity"})
    assert "liquidity" in hits
    assert web_id in tracker.read_source_ids


# 9. Fix Round 1 causal regression & invariant tests ---------------------------------------------


def test_require_peers_uses_pre_method_mark_header_only(tmp_path: Path) -> None:
    issuer = _issuer_folder(tmp_path)
    valid_md = _handoff_doc(source_rows="", findings="ok", gaps="Q1, Q2, Q3, Q4: searched.")
    rt = _runtime(
        FakeNet(),
        env={UA_ENV: UA_VALUE},
        signal_search=lambda _q, _c, _l: [],
    )

    # credit_screening + peer_source="none": no CP-1C -> plan without peers works
    scr_ctx = _context_file(tmp_path / "scr", case_kind="public")
    scr_data = json.loads(scr_ctx.read_text(encoding="utf-8"))
    scr_data["run"]["pathway"] = "credit_screening"
    scr_data["valuation"]["peer_source"] = "none"
    scr_ctx.write_text(json.dumps(scr_data), encoding="utf-8")
    prep_scr = prepare(scr_ctx, issuer, tmp_path / "out_scr", config="copilot-sol-medium", cap="20")
    assert "CP-1C" not in prep_scr.ordered
    scr_instr = (tmp_path / "out_scr" / prep_scr.plan.instructions["CP-DR"].path).read_bytes()
    assert b"TDR.6" in scr_instr  # present in SKILL.md after METHOD_MARK
    assert b"TDR.6" not in scr_instr.partition(METHOD_MARK.encode())[0]

    scr_adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(ToolCall("s1", "signal_search", {"query": "Northbridge covenant breach"})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
    )
    scr_ex = HandoffExecutor(
        tmp_path / "live_scr",
        adapter=scr_adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    scr_task = replace(_cpdr_base_task(instructions=scr_instr), run=prep_scr.plan.run)
    assert scr_ex(scr_task) == valid_md.encode("utf-8")
    assert "locked" in scr_adapter.requests[1].messages[-1].text

    # credit_snapshot + peer_source="cp_dr_public" + CP-1C: PEER_PACK_BLOCK before METHOD_MARK ->
    # plan without peers is rejected, plan with peer_targets succeeds.
    snap_ctx = _context_file(tmp_path / "snap", case_kind="public")
    prep_snap = prepare(
        snap_ctx, issuer, tmp_path / "out_snap", config="copilot-sol-medium", cap="20"
    )
    assert "CP-1C" in prep_snap.ordered
    snap_instr = (tmp_path / "out_snap" / prep_snap.plan.instructions["CP-DR"].path).read_bytes()
    assert b"TDR.6" in snap_instr.partition(METHOD_MARK.encode())[0]

    snap_adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p_bad", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall(
                "p_ok",
                "write_research_plan",
                _plan_payload(num_questions=4, peer_targets=["PeerCo"]),
            )
        ),
        _cturn(ToolCall("s1", "signal_search", {"query": "Northbridge covenant breach"})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
    )
    snap_ex = HandoffExecutor(
        tmp_path / "live_snap",
        adapter=snap_adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    snap_task = replace(_cpdr_base_task(instructions=snap_instr), run=prep_snap.plan.run)
    assert snap_ex(snap_task) == valid_md.encode("utf-8")
    assert "peer pack requires" in snap_adapter.requests[1].messages[-1].text
    assert "locked" in snap_adapter.requests[2].messages[-1].text


def test_depth_tracker_blocks_unread_id_and_sources_table_stuffing(tmp_path: Path) -> None:
    import hashlib

    url_read = "https://news.example.com/read-page"
    url_unread = "https://news.example.com/unread-page"
    body_read = _article_html("Northbridge read source content.")[2]
    body_unread = _article_html("Northbridge unread source content.")[2]
    id_read = f"web-{hashlib.sha256(body_read).hexdigest()[:12]}"
    id_unread = f"web-{hashlib.sha256(body_unread).hexdigest()[:12]}"

    def answer(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.search.brave.com":
            return _brave_hits(("Read", url_read), ("Unread", url_unread))
        if path == "/read-page":
            return _article_html("Northbridge read source content.")
        return _article_html("Northbridge unread source content.")

    rt = _runtime(FakeNet(handler=answer), env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})

    # Mode A: read ID only in ## Request/## Sources while ## Findings cites unread ID -> pushback!
    unread_findings_md = (
        f"## Request\nNorthbridge Holdings ({id_read})\n"
        "## Sources\n"
        "| Source | URL | Publisher | Stated date | Source type |\n"
        "|---|---|---|---|---|\n"
        f"| {id_read} | {url_read} | News | 2025-05-10 | Financial press |\n"
        f"| {id_unread} | {url_unread} | News | 2025-05-10 | Financial press |\n"
        "## Findings\n"
        f"[Q1] [Q2] [Q3] [Q4] Paraphrased claim cited solely to {id_unread}.\n"
        f"Basis: {id_unread}, page 1.\n"
        "## Calculations\nNone\n"
        "## Gaps\nNone.\n"
        "## Next module\nCP-1C\n"
    )
    # Mode B: Q1..Q4 stuffed into ## Sources table while ## Findings lacks coverage -> pushback!
    sources_stuffed_md = _handoff_doc(
        source_rows=f"| {id_read} | {url_read} | News Q1 Q2 Q3 Q4 | 2025-05-10 | Financial press |",
        findings="No planned questions answered here.",
        gaps="None.",
    )
    valid_md = _handoff_doc(
        source_rows=f"| {id_read} | {url_read} | News | 2025-05-10 | Financial press |",
        findings=f'[Q1] [Q2] "Northbridge read source content."\nBasis: {id_read}, page 1.',
        gaps="Q3, Q4: searched external sources; none found.",
    )

    for label, bad_md in (
        ("unread_findings", unread_findings_md),
        ("sources_stuffed", sources_stuffed_md),
    ):
        adapter = CopilotFakeAdapter(
            _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
            _cturn(
                ToolCall("s1", "web_search", {"query": "Northbridge covenant breach"}),
                ToolCall("f1", "fetch_page", {"url": url_read}),
                ToolCall("f2", "fetch_page", {"url": url_unread}),
            ),
            _cturn(ToolCall("r1", "read_pages", {"source_id": id_read, "first": 1, "last": 1})),
            _cturn(ToolCall("w_bad", "write_handoff", {"markdown": bad_md})),
            _cturn(ToolCall("w_ok", "write_handoff", {"markdown": valid_md})),
        )
        ex = HandoffExecutor(
            tmp_path / f"live_{label}",
            adapter=adapter,
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_lookup="on",
            host_web_search=True,
            lookup_cutoff=CUTOFF,
            lookup_runtime=rt,
        )
        ex(_cpdr_base_task())
        pushback_msgs = [
            m.text
            for req in adapter.requests
            for m in req.messages
            if m.text.startswith("DEPTH_PUSHBACK")
        ]
        assert len(pushback_msgs) == 1, label
        assert "Missing read evidence" in pushback_msgs[0]

    # schema_version validation & require_peers preservation of depth_pushback_used
    attempt = tmp_path / "state_checks"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt, require_peers=False)
    plan_no_peers = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan_no_peers, ResearchPlan)
    tracker.set_plan(plan_no_peers)
    tracker.mark_pushback_used()

    reloaded_peers = DepthTracker.load(attempt, require_peers=True)
    assert reloaded_peers.plan is None
    assert reloaded_peers.depth_pushback_used is True

    state_doc = json.loads((attempt / DEPTH_STATE_FILENAME).read_text(encoding="utf-8"))
    state_doc["schema_version"] = "cpdr-depth/99"
    (attempt / DEPTH_STATE_FILENAME).write_text(json.dumps(state_doc), encoding="utf-8")
    wrong_ver = DepthTracker.load(attempt, require_peers=False)
    assert wrong_ver.depth_pushback_used is False
    assert wrong_ver.search_queries == []


def test_refused_sec_and_web_searches_do_not_pollute_depth_tracker(tmp_path: Path) -> None:
    from deploy_workflow.model.handoff import ModuleTools
    from deploy_workflow.research.weblookup import RunScope, WebLookup
    from deploy_workflow.research.websearch import WebSearchClient

    # Refused SEC & web_search calls must not record queries or bear_case_searched.
    net = FakeNet(handler=lambda _h, _p: _brave_hits(("Hit", NEWS_URL)))
    rt_no_ua = _runtime(net, env={SEARCH_API_KEY_ENV: BRAVE_KEY, SEARCH_PROVIDER_ENV: "unknown_x"})
    lookup = WebLookup(RunScope(tmp_path / "run_refused", CUTOFF, "CP-DR"), rt_no_ua)
    attempt = tmp_path / "attempt_refused"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt)
    tools = ModuleTools(
        _cpdr_base_task(),
        attempt,
        lambda _t, _r: (),
        tmp_path / "events_refused",
        lookup=lookup,
        lookup_dir=tmp_path / "run_refused",
        search_client=WebSearchClient(rt_no_ua, CUTOFF),
        depth_tracker=tracker,
    )
    efts_bad = tools.call(
        "sec_efts_search", {"query": "Northbridge bankruptcy", "forms": ["BAD;FORM"]}
    )
    assert efts_bad.startswith("ERROR:")
    assert tools.call("sec_company_search", {"query": "Northbridge restructuring"}).startswith(
        "ERROR:"
    )
    assert tools.call("web_search", {"query": "Northbridge covenant breach"}).startswith("ERROR:")
    assert net.requests == []
    assert tracker.search_queries == []
    assert tracker.bear_case_searched is False


def test_read_cap_overflow_rolls_back_depth_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    # read_pages and web_search overflowing read_cap (READS_FULL) roll back depth_state.json.
    quote = "Northbridge Holdings signed an aftermarket service extension."
    body_bytes = _article_html(quote)[2]
    web_id = f"web-{hashlib.sha256(body_bytes).hexdigest()[:12]}"
    net_cap = FakeNet(
        handler=lambda host, _path: (
            _brave_hits(("Article", NEWS_URL))
            if host == "api.search.brave.com"
            else _article_html(quote)
        )
    )
    rt_cap = _runtime(net_cap, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})
    valid_md = _handoff_doc(
        source_rows="",
        findings="No external reads fit.",
        gaps="Q1, Q2, Q3, Q4: searched.",
    )

    # Case 1: read_pages overflows read_cap
    adapter_read = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge covenant breach"}),
            ToolCall("f1", "fetch_page", {"url": NEWS_URL}),
        ),
        _cturn(ToolCall("r1", "read_pages", {"source_id": web_id, "first": 1, "last": 1})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": valid_md})),
    )
    real_turn = HandoffExecutor._turn

    def cap_on_turn_2(self: HandoffExecutor, *args: Any) -> Any:
        from dataclasses import asdict

        from deploy_workflow.model.turn import dump_json

        if args[3] == 2:
            req_bytes = len(dump_json(asdict(args[4])))
            monkeypatch.setattr(self, "_read_cap", lambda _d: req_bytes + 10)
        return real_turn(self, *args)

    monkeypatch.setattr(HandoffExecutor, "_turn", cap_on_turn_2)
    ex_read = HandoffExecutor(
        tmp_path / "live_cap_read",
        adapter=adapter_read,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt_cap,
    )
    ex_read(_cpdr_base_task())
    read_reply = [m.text for m in adapter_read.requests[3].messages if m.role == "tool"][-1]
    assert read_reply == READS_FULL
    dir_read = next((tmp_path / "live_cap_read" / "modules").iterdir())
    state_read = json.loads((dir_read / DEPTH_STATE_FILENAME).read_text(encoding="utf-8"))
    assert web_id not in state_read["read_source_ids"]

    # Case 2: web_search overflows read_cap
    monkeypatch.undo()
    adapter_ws = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(ToolCall("s1", "web_search", {"query": "Northbridge covenant breach"})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": valid_md})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": valid_md})),
    )

    def cap_on_turn_1(self: HandoffExecutor, *args: Any) -> Any:
        from dataclasses import asdict

        from deploy_workflow.model.turn import dump_json

        if args[3] == 1:
            req_bytes = len(dump_json(asdict(args[4])))
            monkeypatch.setattr(self, "_read_cap", lambda _d: req_bytes + 50)
        return real_turn(self, *args)

    monkeypatch.setattr(HandoffExecutor, "_turn", cap_on_turn_1)
    ex_ws = HandoffExecutor(
        tmp_path / "live_cap_ws",
        adapter=adapter_ws,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt_cap,
    )
    ex_ws(_cpdr_base_task())
    ws_reply = [m.text for m in adapter_ws.requests[2].messages if m.role == "tool"][-1]
    assert ws_reply == READS_FULL
    dir_ws = next((tmp_path / "live_cap_ws" / "modules").iterdir())
    state_ws = json.loads((dir_ws / DEPTH_STATE_FILENAME).read_text(encoding="utf-8"))
    assert state_ws["search_queries"] == []
    assert state_ws["bear_case_searched"] is False


def test_explicit_repair_attempt_skips_depth_tracker_and_pushback_mentions_write_handoff(
    tmp_path: Path,
) -> None:
    draft_v1 = _handoff_doc(
        source_rows="",
        findings="Initial findings.\nTODO_FIX_THIS",
        gaps="Q1, Q2, Q3, Q4: searched.",
    )

    def check_fn(_t: Any, raw: bytes) -> tuple[str, ...]:
        return ("Remove TODO_FIX_THIS.",) if b"TODO_FIX_THIS" in raw else ()

    # Attempt 1 shallow write triggers DEPTH_PUSHBACK with explicit write_handoff guidance.
    adapter1 = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(ToolCall("w0", "write_handoff", {"markdown": draft_v1})),
        _cturn(
            ToolCall("w1", "write_handoff", {"markdown": draft_v1.replace("TODO_FIX_THIS", "ok")})
        ),
    )
    ex1 = HandoffExecutor(
        tmp_path / "live_msg",
        adapter=adapter1,
        cap_usd=Decimal(10),
        check=check_fn,
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
    )
    ex1(_cpdr_base_task())
    pushback_msg = adapter1.requests[2].messages[-1].text
    assert pushback_msg.startswith("DEPTH_PUSHBACK")
    assert pushback_msg.endswith(
        "After gathering evidence, resubmit the full handoff with write_handoff."
    )

    # Attempt 2 explicit repair (task.draft is not None): edit_handoff works without pushback.
    adapter2 = CopilotFakeAdapter(
        _cturn(
            ToolCall(
                "e1",
                "edit_handoff",
                {"edits": [{"old": "TODO_FIX_THIS", "new": "Verified."}]},
            )
        )
    )
    ex2 = HandoffExecutor(
        tmp_path / "live_repair",
        adapter=adapter2,
        cap_usd=Decimal(10),
        check=check_fn,
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
    )
    repair_task = replace(
        _cpdr_base_task(),
        attempt=2,
        feedback=("Remove TODO_FIX_THIS.",),
        draft=draft_v1.encode("utf-8"),
    )
    out = ex2(repair_task).decode("utf-8")
    assert "Verified." in out
    assert "write_research_plan" not in {t.name for t in adapter2.requests[0].tools}
    attempt_dir = next((tmp_path / "live_repair" / "modules").iterdir())
    assert not (attempt_dir / "depth_pushback.draft.md").exists()
    assert not (attempt_dir / DEPTH_STATE_FILENAME).exists()


def test_signal_story_search_utc_offsets_and_busy_no_double_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow.owners import cpos
    from deploy_workflow.research.weblookup import Refused, RunScope, Runtime, WebLookup

    cutoff = date(2025, 6, 30)
    db = signal_store.open_db(tmp_path)
    insert_sql = (
        "INSERT INTO stories(id, source_id, title, link, link_key, title_key, "
        "published_at, fetched_at, summary) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    try:
        src_id = signal_store.propose_source(
            db, "Wire", "news", "https://wire.example/rss", "alice"
        )
        signal_store.set_source_state(db, src_id, "approved")
        with db:
            db.execute(
                insert_sql,
                (
                    1,
                    src_id,
                    "Northbridge pre-cutoff UTC",
                    "https://wire.example/pre",
                    "https://wire.example/pre",
                    "northbridge pre",
                    "2025-06-30T12:00:00+00:00",
                    "2025-06-30T12:05:00+00:00",
                    "Valid pre-cutoff story.",
                ),
            )
            db.execute(
                insert_sql,
                (
                    2,
                    src_id,
                    "Northbridge post-cutoff -05:00",
                    "https://wire.example/post",
                    "https://wire.example/post",
                    "northbridge post",
                    "2025-06-30T23:30:00-05:00",
                    "2025-07-01T04:35:00+00:00",
                    "Post-cutoff in UTC (2025-07-01T04:30Z).",
                ),
            )
            db.execute(
                insert_sql,
                (
                    3,
                    src_id,
                    "Northbridge on-cutoff +05:00",
                    "https://wire.example/pre-plus",
                    "https://wire.example/pre-plus",
                    "northbridge pre plus",
                    "2025-07-01T01:00:00+05:00",
                    "2025-06-30T20:05:00+00:00",
                    "Pre-cutoff in UTC (2025-06-30T20:00Z).",
                ),
            )
    finally:
        db.close()

    cb = make_signal_story_search(tmp_path)
    assert cb is not None
    direct_links = [r["link"] for r in cb("Northbridge", cutoff, 10)]
    assert "https://wire.example/post" not in direct_links
    assert "https://wire.example/pre-plus" in direct_links
    assert "https://wire.example/pre" in direct_links

    lookup = WebLookup(
        RunScope(tmp_path / "run", cutoff, "CP-DR"),
        Runtime(resolver=FakeNet().resolver, connect=FakeNet().connect, signal_search=cb),
    )
    res = lookup.signal_search("Northbridge", limit=1)
    assert not isinstance(res, Refused)
    assert res.urls == ("https://wire.example/pre-plus",)

    # Busy OperationalError on FTS must NOT fall back to _query_signal_like (avoid double wait).
    like_calls: list[int] = []
    monkeypatch.setattr(
        cpos,
        "_query_signal_fts",
        lambda *_a, **_k: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")),
    )
    monkeypatch.setattr(cpos, "_query_signal_like", lambda *_a, **_k: like_calls.append(1) or [])
    assert cb("Northbridge", cutoff, 5) == []
    assert like_calls == []


def test_remaining_cpdr_invariants_loop_crash_resume_and_web_line(tmp_path: Path) -> None:
    from deploy_workflow.workflow import WorkflowError

    # (a) loop.json host_web_search mismatch raises identity_mismatch on resume.
    live_dir = tmp_path / "live_mismatch"
    HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
    )
    with pytest.raises(WorkflowError, match="identity_mismatch"):
        HandoffExecutor(
            live_dir,
            adapter=CopilotFakeAdapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_lookup="on",
            host_web_search=False,
        )

    # (b) Partial crash between save_research_plan and _save_state fails closed on reload.
    crash_dir = tmp_path / "crash_attempt"
    crash_dir.mkdir()
    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)
    save_research_plan(crash_dir / PLAN_FILENAME, plan)
    reloaded = DepthTracker.load(crash_dir)
    assert reloaded.plan == plan
    assert reloaded.search_queries == []
    assert reloaded.bear_case_searched is False
    assert reloaded.depth_pushback_used is False
    assert reloaded.check_handoff("## Findings\n[Q1]\n## Gaps\nNone")

    # (c) executor.web_issues enforces hosted_search=False (_unfetched) on resume.
    ex = HandoffExecutor(
        tmp_path / "live_resume_check",
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
    )
    unfetched_md = _handoff_doc(
        source_rows=f"| News | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings="No fetched evidence yet.",
        gaps="Q1, Q2, Q3, Q4: pending.",
    )
    issues = ex.web_issues(_cpdr_base_task(), unfetched_md.encode("utf-8"))
    assert any("not fetched in this run" in issue for issue in issues)

    # (d) _copilot_web_line with unsupported provider & --web-lookup off, prepare(..., off),
    # and new _BEAR_WORD_KEYWORDS.
    issuer = _issuer_folder(tmp_path)
    pub_ctx = _context_file(tmp_path / "pub", case_kind="public")
    prep_pub = prepare(
        pub_ctx,
        issuer,
        tmp_path / "out_pub",
        config="copilot-sol-medium",
        cap="20",
        modules=("CP-DR",),
    )
    unsupported_env = {SEARCH_API_KEY_ENV: BRAVE_KEY, SEARCH_PROVIDER_ENV: "secret_bad_provider"}
    bad_prov_line = _web_line(prep_pub, "copilot-sol-medium", None, unsupported_env)
    assert bad_prov_line == (
        (
            "Web:      CP-DR uses SEC EDGAR, local Signal archive, and public HTTPS fetch "
            "(CREDIT_OS_SEARCH_PROVIDER is unsupported)"
        ),
    )
    assert "secret_bad_provider" not in bad_prov_line[0]
    assert BRAVE_KEY not in bad_prov_line[0]

    off_line = _web_line(
        prep_pub, "copilot-sol-medium", None, {SEARCH_API_KEY_ENV: BRAVE_KEY}, web_lookup="off"
    )
    assert off_line == ("Web:      off: web lookup is off (--web-lookup off)",)

    prep_off = prepare(
        pub_ctx,
        issuer,
        tmp_path / "out_off",
        config="copilot-sol-medium",
        cap="20",
        modules=("CP-DR",),
        web_lookup="off",
    )
    instr_off = (tmp_path / "out_off" / prep_off.plan.instructions["CP-DR"].path).read_text(
        encoding="utf-8"
    )
    assert CPDR_TWO_PASS_BLOCK not in instr_off

    for kw in ("bankrupt", "insolvent", "defaulted", "downgraded", "breached", "forbearance"):
        kw_dir = tmp_path / f"kw_{kw}"
        kw_dir.mkdir()
        t_kw = DepthTracker.load(kw_dir)
        t_kw.record_search(f"Northbridge Holdings {kw}")
        assert t_kw.bear_case_searched is True, kw


def test_copilot_started_web_lookup_off_default_relaunch_and_contradictory_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ctx = _context_file(tmp_path / "ctx", case_kind="public")
    issuer = _issuer_folder(tmp_path)
    out = tmp_path / "out"
    prep = prepare(ctx, issuer, out, config="copilot-sol-medium", cap="20", web_lookup="off")
    cpdr_instr_path = out / prep.plan.instructions["CP-DR"].path
    assert CPDR_TWO_PASS_BLOCK not in cpdr_instr_path.read_text(encoding="utf-8")

    # Simulate a started live folder whose loop.json recorded web_lookup: false.
    HandoffExecutor(
        out / "live",
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="off",
        host_web_search=False,
    )
    loop_doc = json.loads((out / "live" / "loop.json").read_text(encoding="utf-8"))
    assert "web_lookup" not in loop_doc

    capsys.readouterr()
    rc = cpos_launch.main(
        [
            "--context",
            str(ctx),
            "--sources",
            str(issuer),
            "--config",
            "copilot-sol-medium",
            "--cap",
            "20",
            "--out",
            str(out),
        ]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert (
        "Lookup:   off for CP-DR and CP-NEWS (as recorded when this run folder was started)"
        in captured.out
    )
    assert "Web:      off: web lookup is off" in captured.out
    assert CPDR_TWO_PASS_BLOCK not in cpdr_instr_path.read_text(encoding="utf-8")

    rc_on = cpos_launch.main(
        [
            "--context",
            str(ctx),
            "--sources",
            str(issuer),
            "--config",
            "copilot-sol-medium",
            "--cap",
            "20",
            "--out",
            str(out),
            "--web-lookup",
            "on",
        ]
    )
    captured_on = capsys.readouterr()
    assert rc_on == 2
    assert "web lookup was off when this run folder was started" in captured_on.err


def _stuffed_evidence_handoff(
    id_read: str,
    id_unread: str,
    extra_section: str,
    *,
    memo_row: str = "",
) -> str:
    url_read = "https://news.example.com/read-page"
    url_unread = "https://news.example.com/unread-page"
    return (
        "## Request\n"
        "Northbridge Holdings credit screening as of 2025-06-30.\n"
        "## Sources\n"
        "| Source | Document | Document date | sha256 | Use |\n"
        "|---|---|---|---|---|\n"
        f"{memo_row}"
        f"| {id_read} | {url_read} | News | 2025-05-10 | Financial press |\n"
        f"| {id_unread} | {url_unread} | News | 2025-05-10 | Financial press |\n"
        "## Findings\n"
        "### Bottom line\n"
        "**We view Northbridge Holdings as stable based on external press.**\n"
        f"Basis: {id_unread}, page 1.\n"
        "### Key findings\n"
        "- **External commentary aligns with stable operations.** Limited adverse filings.\n"
        f"Basis: {id_unread}, page 1.\n"
        "### Contrary evidence and what would change the view\n"
        "**Upgrade triggers** include deleveraging. **Downgrade triggers** include breach.\n"
        f"Basis: {id_unread}, page 1.\n"
        "### Limitations\n"
        "- No limitation changes the conclusions of external research.\n"
        "### TDR.2 - Evidence\n"
        "| question_id | claim | claim_type | source_locator | source_date | "
        "source_type | independence_family | entity_period_unit_perimeter |\n"
        "|---|---|---|---|---|---|---|---|\n"
        f"| Not supplied: unmapped | External press stable | Qualitative | {id_unread} | "
        "2025-05-10 | Financial press | Press | Northbridge |\n"
        "### TDR.4 - Candidate peers\n"
        "| Peer ID | Name | Note |\n|---|---|---|\n"
        "| Not supplied: not requested | Not supplied: not requested | "
        "Not supplied: not requested |\n"
        "### TDR.5 - Alignment\n"
        "| Peer ID | Dimension | Note |\n|---|---|---|\n"
        "| Not supplied: not requested | Not supplied: not requested | "
        "Not supplied: not requested |\n"
        "### TDR.6 - Figures\n"
        "| Row | Amount | Quote |\n|---|---|---|\n"
        "| Not supplied: not requested | Not supplied: not requested | "
        "Not supplied: not requested |\n"
        "### Events: Research catalysts\n"
        "| Event date | Date precision | Published | Event | Status | Source | "
        "Credit relevance |\n"
        "|---|---|---|---|---|---|---|\n"
        f"| 2025-05-10 | day | 2025-05-10 | Press update | Historical — verified | "
        f"{id_unread}, page 1 | Low |\n"
        "### Confidence inputs\n"
        "| Input | Value |\n|---|---|\n"
        "| Directly Sourced | 1 |\n| Calculated | 0 |\n| Assumption-Based | 0 |\n"
        "| Analyst Inference | 0 |\n| Weak Lineage | 0 |\n| Untraced | 0 |\n"
        "| Conflicting | 0 |\n| Insufficient Information | 0 |\n"
        "| Fields present | 4 |\n| Fields total | 4 |\n| Source gate | pass |\n"
        "| CRITICAL | 0 |\n| MATERIAL | 0 |\n| MINOR | 0 |\n"
        f"{extra_section}"
        "## Gaps\n"
        "None.\n"
        "## Next module\n"
        "The orchestrator selects the next module.\n"
    )


def test_depth_tracker_preserves_state_on_corrupt_plan_and_direct_evidence_allowlist(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "corrupt_plan_state"
    folder.mkdir()
    tracker = DepthTracker.load(folder)
    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)
    tracker.set_plan(plan)
    tracker.record_search("Northbridge Holdings covenant breach")
    tracker.record_read("web-1234567890ab")
    tracker.mark_pushback_used()
    (folder / PLAN_FILENAME).write_text("{corrupt plan", encoding="utf-8")

    reloaded = DepthTracker.load(folder)
    assert reloaded.plan is None
    assert reloaded.depth_pushback_used is True
    assert reloaded.read_source_ids == {"web-1234567890ab"}

    body_read = _article_html("Northbridge read source content.")[2]
    body_unread = _article_html("Northbridge unread source content.")[2]
    id_read = f"web-{hashlib.sha256(body_read).hexdigest()[:12]}"
    id_unread = f"web-{hashlib.sha256(body_unread).hexdigest()[:12]}"

    direct_dir = tmp_path / "direct"
    direct_dir.mkdir()
    dt = DepthTracker.load(direct_dir)
    dt.set_plan(plan)
    dt.record_search("Northbridge Holdings covenant breach")
    dt.record_read(id_read)

    calc_md = _stuffed_evidence_handoff(
        id_read,
        id_unread,
        f"## Calculations\n| Question | Note | Source |\n|---|---|---|\n"
        f"| Q1 Q2 Q3 Q4 | Covered | {id_read} |\n",
    )
    appendix_md = _stuffed_evidence_handoff(
        id_read,
        id_unread,
        f"## Appendix\n| Question | Note | Source |\n|---|---|---|\n"
        f"| Q1 Q2 Q3 Q4 | Covered | {id_read} |\n",
    )
    assert dt.check_handoff(calc_md)
    assert dt.check_handoff(appendix_md)


def test_depth_tracker_calculations_bypass_rejected_with_real_checker(tmp_path: Path) -> None:
    url_read = "https://news.example.com/read-page"
    url_unread = "https://news.example.com/unread-page"
    body_read = _article_html("Northbridge read source content.")[2]
    body_unread = _article_html("Northbridge unread source content.")[2]
    id_read = f"web-{hashlib.sha256(body_read).hexdigest()[:12]}"
    id_unread = f"web-{hashlib.sha256(body_unread).hexdigest()[:12]}"

    def answer(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.search.brave.com":
            return _brave_hits(("Read", url_read), ("Unread", url_unread))
        if path == "/read-page":
            return _article_html("Northbridge read source content.")
        return _article_html("Northbridge unread source content.")

    issuer = tmp_path / "issuer_m2"
    issuer.mkdir()
    memo = b"Northbridge Holdings EBITDA 425."
    (issuer / "memo.txt").write_bytes(memo)
    memo_sha = hashlib.sha256(memo).hexdigest()
    ctx_path = tmp_path / "ctx_m2.json"
    ctx_data = json.loads(
        (Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json").read_text()
    )
    ctx_data["run"].update(
        pathway="credit_screening", case_kind="public", as_of="2025-06-30", cutoff=""
    )
    ctx_data["identity"].update(issuer_name="Northbridge Holdings", issuer_id="nbh")
    ctx_data["valuation"].update(peer_source="none", peers=[])
    ctx_path.write_text(json.dumps(ctx_data), encoding="utf-8")
    prep = prepare(ctx_path, issuer, tmp_path / "prep_m2", config="copilot-sol-medium", cap="20")
    cpdr_instr = (tmp_path / "prep_m2" / prep.plan.instructions["CP-DR"].path).read_bytes()
    calc_with_memo = _stuffed_evidence_handoff(
        id_read,
        id_unread,
        f"## Calculations\n| Question | Note | Source |\n|---|---|---|\n"
        f"| Q1 Q2 Q3 Q4 | Covered | {id_read} |\n",
        memo_row=f"| memo.txt | Issuer memo | 2025-06-30 | {memo_sha} | Issuer context |\n",
    )
    cpdr_task = replace(
        _cpdr_base_task(),
        run=prep.plan.run,
        instructions=cpdr_instr,
        sources={"memo.txt": memo, "context.json": ctx_path.read_bytes()},
        handoffs={},
    )
    rt = _runtime(FakeNet(handler=answer), env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})
    adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings covenant breach"}),
            ToolCall("f1", "fetch_page", {"url": url_read}),
            ToolCall("f2", "fetch_page", {"url": url_unread}),
        ),
        _cturn(ToolCall("r1", "read_pages", {"source_id": id_read, "first": 1, "last": 1})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": calc_with_memo})),
        config_id="copilot-sol-medium",
    )
    ex = HandoffExecutor(
        tmp_path / "live_m2",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=checker(prep.layout),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    with pytest.raises(RuntimeError):
        ex(cpdr_task)
    pushbacks = [
        m.text
        for req in adapter.requests
        for m in req.messages
        if m.text.startswith("DEPTH_PUSHBACK")
    ]
    assert pushbacks


def test_signal_story_search_like_fallback_without_fts_utc_offsets_and_ordering(
    tmp_path: Path,
) -> None:
    cutoff = date(2025, 6, 30)
    signal_dir = tmp_path / "signal"
    signal_dir.mkdir()
    db_path = signal_dir / "signal.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE sources (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL
            );
            CREATE TABLE stories (
                id INTEGER PRIMARY KEY,
                source_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                link TEXT NOT NULL,
                published_at TEXT NOT NULL,
                summary TEXT NOT NULL
            );
            """
        )
        conn.execute("INSERT INTO sources(id, name) VALUES (1, 'Wire')")
        conn.executemany(
            "INSERT INTO stories(id, source_id, title, link, published_at, summary) "
            "VALUES (?, 1, ?, ?, ?, ?)",
            [
                (
                    1,
                    "Northbridge earlier UTC",
                    "https://wire.example/earlier",
                    "2025-06-30T12:00:00+00:00",
                    "Valid earlier pre-cutoff story.",
                ),
                (
                    2,
                    "Northbridge post-cutoff -05:00",
                    "https://wire.example/post",
                    "2025-06-30T23:30:00-05:00",
                    "2025-07-01T04:30:00Z post-cutoff.",
                ),
                (
                    3,
                    "Northbridge later +05:00",
                    "https://wire.example/later",
                    "2025-07-01T01:00:00+05:00",
                    "2025-06-30T20:00:00Z on-cutoff.",
                ),
                (
                    4,
                    "Northbridge latest UTC",
                    "https://wire.example/latest-utc",
                    "2025-06-30T22:00:00+00:00",
                    "2025-06-30T22:00:00Z latest pre-cutoff.",
                ),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    cb = make_signal_story_search(tmp_path)
    assert cb is not None
    rows = cb("Northbridge", cutoff, 10)
    assert [r["link"] for r in rows] == [
        "https://wire.example/latest-utc",
        "https://wire.example/later",
        "https://wire.example/earlier",
    ]
    top = cb("Northbridge", cutoff, 1)
    assert [r["link"] for r in top] == ["https://wire.example/latest-utc"]


def _run_real_checker_bypass_probe(tmp_path: Path, extra_section: str, *, slug: str) -> list[str]:
    url_read = "https://news.example.com/read-page"
    url_unread = "https://news.example.com/unread-page"
    body_read = _article_html("Northbridge read source content.")[2]
    body_unread = _article_html("Northbridge unread source content.")[2]
    id_read = f"web-{hashlib.sha256(body_read).hexdigest()[:12]}"
    id_unread = f"web-{hashlib.sha256(body_unread).hexdigest()[:12]}"

    def answer(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.search.brave.com":
            return _brave_hits(("Read", url_read), ("Unread", url_unread))
        if path == "/read-page":
            return _article_html("Northbridge read source content.")
        return _article_html("Northbridge unread source content.")

    issuer = tmp_path / f"issuer_{slug}"
    issuer.mkdir()
    memo = b"Northbridge Holdings EBITDA 425."
    (issuer / "memo.txt").write_bytes(memo)
    memo_sha = hashlib.sha256(memo).hexdigest()
    ctx_path = tmp_path / f"ctx_{slug}.json"
    ctx_data = json.loads(
        (Path(__file__).resolve().parents[1] / "cases/cpdr-context-cutoff/context.json").read_text()
    )
    ctx_data["run"].update(
        pathway="credit_screening", case_kind="public", as_of="2025-06-30", cutoff=""
    )
    ctx_data["identity"].update(issuer_name="Northbridge Holdings", issuer_id="nbh")
    ctx_data["valuation"].update(peer_source="none", peers=[])
    ctx_path.write_text(json.dumps(ctx_data), encoding="utf-8")
    prep = prepare(
        ctx_path, issuer, tmp_path / f"prep_{slug}", config="copilot-sol-medium", cap="20"
    )
    cpdr_instr = (tmp_path / f"prep_{slug}" / prep.plan.instructions["CP-DR"].path).read_bytes()
    bypass_md = _stuffed_evidence_handoff(
        id_read,
        id_unread,
        extra_section.replace("<ID_READ>", id_read),
        memo_row=f"| memo.txt | Issuer memo | 2025-06-30 | {memo_sha} | Issuer context |\n",
    )
    cpdr_task = replace(
        _cpdr_base_task(),
        run=prep.plan.run,
        instructions=cpdr_instr,
        sources={"memo.txt": memo, "context.json": ctx_path.read_bytes()},
        handoffs={},
    )
    rt = _runtime(FakeNet(handler=answer), env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})
    adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(num_questions=4))),
        _cturn(
            ToolCall("s1", "web_search", {"query": "Northbridge Holdings covenant breach"}),
            ToolCall("f1", "fetch_page", {"url": url_read}),
            ToolCall("f2", "fetch_page", {"url": url_unread}),
        ),
        _cturn(ToolCall("r1", "read_pages", {"source_id": id_read, "first": 1, "last": 1})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": bypass_md})),
        config_id="copilot-sol-medium",
    )
    ex = HandoffExecutor(
        tmp_path / f"live_{slug}",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=checker(prep.layout),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    with pytest.raises(RuntimeError):
        ex(cpdr_task)
    return [
        m.text
        for req in adapter.requests
        for m in req.messages
        if m.text.startswith("DEPTH_PUSHBACK")
    ]


def test_depth_tracker_h1_boundary_and_comment_fence_bypasses(tmp_path: Path) -> None:
    # M2-R2 H1 bypass through HandoffExecutor + real cpos_launch.checker(prep.layout)
    h1_pushbacks = _run_real_checker_bypass_probe(
        tmp_path,
        "# Appendix\n| Question | Note | Source |\n|---|---|---|\n"
        "| Q1 Q2 Q3 Q4 | Covered | <ID_READ> |\n",
        slug="m2r2",
    )
    assert h1_pushbacks

    # M2-R3 HTML comment bypass through HandoffExecutor + real cpos_launch.checker(prep.layout)
    comment_pushbacks = _run_real_checker_bypass_probe(
        tmp_path,
        "<!-- Q1 Q2 Q3 Q4 <ID_READ> -->\n",
        slug="m2r3",
    )
    assert comment_pushbacks

    # Direct DepthTracker.check_handoff edge-case checks
    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)
    dt_dir = tmp_path / "dt_edge"
    dt_dir.mkdir()
    dt = DepthTracker.load(dt_dir)
    dt.set_plan(plan)
    dt.record_search("Northbridge Holdings covenant breach")
    id_read = "web-abcdef012345"
    dt.record_read(id_read)

    # M2-R2: H1 / indented / tab / closing-hash / fake-H2 close active ## Findings
    for heading in (
        "# Appendix",
        " # Appendix",
        "#\tAppendix",
        "# Appendix #",
        "  ## Fake",
    ):
        md = _handoff_doc(
            source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
            findings=f"Initial text.\n{heading}\n| Q1 Q2 Q3 Q4 | Covered | {id_read} |",
        )
        assert dt.check_handoff(md), heading

    # M2-R2: H1 inside ## Gaps closes ## Gaps
    gaps_h1_md = _handoff_doc(
        source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings="No findings yet.",
        gaps="None.\n# Appendix\nQ1 Q2 Q3 Q4",
    )
    assert dt.check_handoff(gaps_h1_md)

    # M2-R2: Headingless document starting with # Appendix
    headingless_h1 = f"# Appendix\n| Q1 Q2 Q3 Q4 | {id_read} |"
    assert dt.check_handoff(headingless_h1)

    # M2-R3: Multi-line and unclosed HTML comments inside ## Findings and ## Gaps
    for hidden in (
        f"<!--\nQ1 Q2 Q3 Q4 {id_read}\n-->",
        f"<!-- Q1 Q2 Q3 Q4 {id_read}",
    ):
        assert dt.check_handoff(
            _handoff_doc(
                source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
                findings=hidden,
            )
        )
        assert dt.check_handoff(
            _handoff_doc(
                source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
                findings="None.",
                gaps=hidden,
            )
        )

    # M2-R3: Fenced blocks (``` / ~~~ / indented ```) inside ## Findings and ## Gaps
    for fence_open, fence_close in (("```", "```"), ("~~~", "~~~"), ("   ```", "   ```")):
        fenced_body = f"{fence_open}\n| Q1 Q2 Q3 Q4 | {id_read} |\n{fence_close}"
        assert dt.check_handoff(
            _handoff_doc(
                source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
                findings=fenced_body,
            )
        )
        assert dt.check_handoff(
            _handoff_doc(
                source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
                findings="None.",
                gaps=fenced_body,
            )
        )

    # M2-R3: Fake # Appendix inside comment or fence does NOT close ## Findings prematurely
    for decoy in ("<!--\n# Appendix\n-->", "```\n# Appendix\n```"):
        valid_after_decoy = _handoff_doc(
            source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
            findings=f"{decoy}\n[Q1] [Q2] [Q3] [Q4] Evidence.\nBasis: {id_read}, page 1.",
        )
        assert dt.check_handoff(valid_after_decoy) == []

    # M2-R3: Unclosed fence in ## Findings ignores fenced Q1..Q4 and resets at ## Gaps
    unclosed_fence_gaps_ok = _handoff_doc(
        source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f"```\n[Q1] [Q2] [Q3] [Q4] {id_read}",
        gaps="Q1, Q2, Q3, Q4: searched external sources; none found.",
    )
    assert dt.check_handoff(unclosed_fence_gaps_ok) == []

    unclosed_fence_partial_gaps = _handoff_doc(
        source_rows=f"| {id_read} | {NEWS_URL} | News | 2025-05-10 | Financial press |",
        findings=f"```\n[Q1] [Q2] [Q3] [Q4] {id_read}",
        gaps="Q3, Q4: searched external sources; none found.",
    )
    assert dt.check_handoff(unclosed_fence_partial_gaps)


def test_bear_query_token_boundaries_and_whitespace_ignored(tmp_path: Path) -> None:
    payload = {
        "issuer_scope": "Northbridge Holdings",
        "bear_case_hypothesis": "Supplier concentration could erode margins.",
        "questions": [
            {
                "id": "Q1",
                "question": (
                    "What external filings exist for Northbridge Holdings regarding patents?"
                ),
                "focus": "credit_risk",
                "is_bear_case": False,
                "search_terms": ["Northbridge external filings"],
            },
            {
                "id": "Q2",
                "question": "What liquidity buffer does Northbridge Holdings hold?",
                "focus": "liquidity",
                "is_bear_case": False,
                "search_terms": ["Northbridge liquidity buffer"],
            },
            {
                "id": "Q3",
                "question": "What regulatory approvals cover Northbridge Holdings?",
                "focus": "regulatory",
                "is_bear_case": False,
                "search_terms": ["Northbridge regulatory approvals"],
            },
            {
                "id": "Q4",
                "question": (
                    "Does Northbridge Holdings face supplier concentration or customer dependency?"
                ),
                "focus": "bear_case",
                "is_bear_case": True,
                "search_terms": ["Northbridge supplier concentration"],
            },
        ],
    }
    plan = validate_research_plan(payload)
    assert isinstance(plan, ResearchPlan)

    attempt = tmp_path / "bear_boundaries"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt)
    tracker.set_plan(plan)

    state_file = attempt / DEPTH_STATE_FILENAME
    before_bytes = state_file.read_bytes()
    tracker.record_search("   ")
    tracker.record_read("   ")
    assert tracker.search_queries == []
    assert tracker.read_source_ids == set()
    assert state_file.read_bytes() == before_bytes

    # Scope-only query, single-token bear match, and 2-token non-bear match stay False.
    tracker.record_search("Northbridge Holdings")
    assert tracker.bear_case_searched is False
    tracker.record_search("Northbridge Holdings supplier")
    assert tracker.bear_case_searched is False
    tracker.record_search("Northbridge Holdings external filings")
    assert tracker.bear_case_searched is False

    # Two non-scope content tokens from the bear question mark bear_case_searched=True.
    tracker.record_search("Northbridge Holdings supplier concentration")
    assert tracker.bear_case_searched is True


def test_a_query_no_provider_ran_is_kept_but_never_counts_after_a_reload(tmp_path: Path) -> None:
    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt)
    tracker.record_search("Northbridge Holdings covenant breach", executed=False)
    tracker.set_plan(plan)
    gaps = _handoff_doc(source_rows="", findings="ok", gaps="Q1, Q2, Q3, Q4: searched, none found.")
    reloaded = DepthTracker.load(attempt)
    for held in (tracker, reloaded):
        assert held.search_queries == ["Northbridge Holdings covenant breach"]
        assert held.bear_case_searched is False
        missing, bear, uncovered = held.check_handoff(gaps)
        assert "Run Pass 2 external searches" in missing and "bear-case" in bear
        assert "Q1, Q2, Q3, Q4" in uncovered
    # The same words sent to a source that does run them count.
    reloaded.record_search("Northbridge Holdings covenant breach")
    assert DepthTracker.load(attempt).check_handoff(gaps) == []


def test_a_depth_state_written_before_the_lists_were_kept_apart_still_loads(
    tmp_path: Path,
) -> None:
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt)
    tracker.record_search("Northbridge Holdings covenant breach")
    state_file = attempt / DEPTH_STATE_FILENAME
    doc = json.loads(state_file.read_text(encoding="utf-8"))
    del doc["executed_queries"]
    state_file.write_text(json.dumps(doc), encoding="utf-8")
    assert DepthTracker.load(attempt).executed_queries == tracker.search_queries


def test_step_visible_line_table_token_and_check_handoff_boundaries(tmp_path: Path) -> None:
    plan = validate_research_plan(_plan_payload(num_questions=4))
    assert isinstance(plan, ResearchPlan)

    # 1. plan=None -> missing-plan issue; plan set with no search/read -> missing-searches issue.
    empty_dir = tmp_path / "empty_tracker"
    empty_dir.mkdir()
    no_plan = DepthTracker.load(empty_dir)
    plan_issues = no_plan.check_handoff("| Q1 Q2 Q3 Q4 | web-abc123 |")
    assert len(plan_issues) == 1 and "research plan missing" in plan_issues[0]

    no_search_dir = tmp_path / "no_search"
    no_search_dir.mkdir()
    no_search = DepthTracker.load(no_search_dir)
    no_search.set_plan(plan)
    no_search_issues = no_search.check_handoff("## Findings\n[Q1]\n## Gaps\nNone")
    assert any("Run Pass 2 external searches" in msg for msg in no_search_issues)

    # 2. Searches present but has_read_id=False: Findings Q1 uncovered; Gaps Q1..Q4 covered.
    search_only_dir = tmp_path / "search_only"
    search_only_dir.mkdir()
    search_only = DepthTracker.load(search_only_dir)
    search_only.set_plan(plan)
    search_only.record_search("Northbridge Holdings covenant breach")
    findings_without_read = _handoff_doc(
        source_rows="",
        findings="[Q1] [Q2] [Q3] [Q4] Unread claim.",
        gaps="Q2, Q3, Q4: searched external sources; none found.",
    )
    unread_issues = search_only.check_handoff(findings_without_read)
    assert len(unread_issues) == 1 and "Q1" in unread_issues[0] and "Q2" not in unread_issues[0]

    # 3. Headingless table vs plain prose vs headingless # Heading + table.
    dt_dir = tmp_path / "table_and_comments"
    dt_dir.mkdir()
    dt = DepthTracker.load(dt_dir)
    dt.set_plan(plan)
    dt.record_search("Northbridge Holdings covenant breach")
    dt.record_read("web-abc123")

    assert dt.check_handoff("| Q1 Q2 Q3 Q4 | web-abc123 |") == []
    assert dt.check_handoff("Q1 Q2 Q3 Q4 web-abc123")
    assert dt.check_handoff("# Heading\n| Q1 Q2 Q3 Q4 | web-abc123 |")

    # 4. Comment-to-fence and multi-line comment transitions on one line.
    comment_then_fence = "<!-- c --> ```\nQ1 Q2 Q3 Q4 web-abc123\n```"
    assert _visible_handoff_lines(comment_then_fence) == ["", "", ""]
    assert dt.check_handoff(comment_then_fence)

    multiline_comment = (
        "visible_text <!-- open\na --> b <!-- still open\nQ1 Q2 Q3 Q4 web-abc123\n-->"
    )
    assert _visible_handoff_lines(multiline_comment) == [
        "visible_text ",
        "",
        "",
        "",
    ]
    assert dt.check_handoff(multiline_comment)

    # 5. _token_present rejects partial-token substring matches.
    assert _token_present("Q1", "Q10") is False
    assert _token_present("web-abc123", "my_web-abc123") is False
    partial_md = _handoff_doc(
        source_rows="| my_web-abc123 | https://news.example.com | News | 2025-05-10 | Press |",
        findings="[Q10] [Q2] [Q3] [Q4] Claim.\nBasis: my_web-abc123, page 1.",
    )
    assert dt.check_handoff(partial_md)


def test_prepared_private_run_allows_context_and_html_urls_while_blocking_private_stems(
    tmp_path: Path,
) -> None:
    from deploy_workflow.model.handoff import ModuleTools
    from deploy_workflow.owners.cpos import HandoffTask
    from deploy_workflow.research.weblookup import RunScope, WebLookup

    ctx = _context_file(tmp_path, case_kind="private")
    issuer_dir = tmp_path / "issuer"
    issuer_dir.mkdir()
    (issuer_dir / "10k.txt").write_text(
        "Northbridge Holdings FY2025 revenue 500M.\n", encoding="utf-8"
    )
    (issuer_dir / "release.html").write_text(
        "<html><body><p>Northbridge Q4 liquidity release 250M EBITDA 425.</p></body></html>",
        encoding="utf-8",
    )
    (issuer_dir / "exhibit.htm").write_text(
        "<html><body><p>Northbridge exhibit summary 125M.</p></body></html>",
        encoding="utf-8",
    )
    (issuer_dir / "lender-pack.html").write_text(
        "<html><body><p>Private lender presentation.</p></body></html>",
        encoding="utf-8",
    )

    prep = prepare(ctx, issuer_dir, tmp_path / "out", config="copilot-sol-medium", cap="40")
    sources = {
        sid: (prep.directory / spec.path).read_bytes() for sid, spec in prep.plan.sources.items()
    }
    cpdr_instr = (prep.directory / prep.plan.instructions["CP-DR"].path).read_bytes()
    prepared_task = HandoffTask(
        module_id="CP-DR",
        run=prep.plan.run,
        sources=sources,
        handoffs={},
        instructions=cpdr_instr,
        attempt=1,
        feedback=(),
        accepted={},
    )
    run_dir = tmp_path / "live_run"
    lookup_dir = run_dir / "web"
    lookup_dir.mkdir(parents=True)
    lookup = WebLookup(RunScope(run_dir=run_dir, cutoff=prep.plan.run.as_of, module="CP-DR"))
    tools = ModuleTools(
        task=prepared_task,
        directory=run_dir,
        check=checker(prep.layout),
        lookup=lookup,
        lookup_dir=lookup_dir,
        depth_tracker=DepthTracker(lookup_dir),
    )

    # Benign queries/URLs must NOT be blocked by CONTEXT_SOURCE_ID or converted HTML/HTM extensions.
    for tool_name, clean in (
        ("web_search", "Northbridge Synthetic Group industry context"),
        ("fetch_page", "https://ir.example.com/press/q4-update.html"),
        ("fetch_page", "https://www.sec.gov/Archives/edgar/data/123456/form10k.htm"),
    ):
        assert tools._block_outgoing(tool_name, clean) is None, (tool_name, clean)

    # Private converted HTML filename stems and private figures inside release.html stay blocked.
    for tool_name, payload in (
        ("web_search", "Northbridge lender-pack covenants"),
        ("fetch_page", "https://ir.example.com/lender-pack.html"),
    ):
        blocked = tools._block_outgoing(tool_name, payload)
        assert blocked is not None and "category: source_filename" in blocked, (tool_name, payload)

    for fig_query in ("Northbridge liquidity 250", "Northbridge EBITDA 425"):
        blocked_fig = tools._block_outgoing("web_search", fig_query)
        assert blocked_fig is not None and "category: source_figure" in blocked_fig, fig_query


def test_cpdr_two_pass_block_clarifies_prose_check_4_and_5_rules() -> None:
    assert len(CPDR_TWO_PASS_BLOCK) <= 750
    assert "without brackets" in CPDR_TWO_PASS_BLOCK
    assert "Basis:" in CPDR_TWO_PASS_BLOCK
    assert "register tables" in CPDR_TWO_PASS_BLOCK
    assert "prose" in CPDR_TWO_PASS_BLOCK

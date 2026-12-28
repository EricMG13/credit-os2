"""C6 contracts for evidence tools, outbound policy, claims, and IQ startup."""

import os
from collections.abc import Mapping
from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from decimal import Decimal
from inspect import Parameter, signature
from pathlib import Path
from typing import get_args

import pytest

import react_frontend
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    claims,
    claims_policy,
    install,
    notes_schema,
    outbound,
    step_holds_schema,
    store,
)
from deploy_workflow.iq.chat_store import CHAT, ChatStore
from deploy_workflow.iq.runner import Tool, ToolContext
from react_frontend import admission
from react_frontend.iq_evidence_tools import (
    EVIDENCE_TOOL_NAMES,
    EvidenceToolDeps,
    EvidenceToolRegistry,
    EvidenceToolSpec,
)
from tests.iq_claims_case import J1, OTHER, PIN, ROWS, C

_NOW = datetime(2026, 12, 22, tzinfo=UTC)


def _unexpected_dispatch(_args: Mapping[str, object], _context: ToolContext) -> chat.Labelled:
    raise AssertionError("Registration must not dispatch a tool")


def test_registry_keeps_only_registered_evidence_tools(tmp_path: Path) -> None:
    assert EVIDENCE_TOOL_NAMES == ("compare_figures", "get_facts", "list_runs", "search_passages")
    layout = Layout(tmp_path)
    deps = EvidenceToolDeps(layout, admission.open_library_ro, admission.admitted_filter)
    assert deps.layout is layout and deps.shared_catalog_dir is deps.host_private_dir is None
    schema = {"type": "object"}
    spec = EvidenceToolSpec("list_runs", "List admitted runs", schema)
    assert spec.requires_cos and spec.inbound
    tool = Tool(
        spec.name, spec.description, dict(spec.parameters), spec.inbound, _unexpected_dispatch
    )
    entries = [tool]
    registry = EvidenceToolRegistry(entries)
    entries.clear()
    assert registry.tools() == (tool,)
    assert registry.names() == ("list_runs",)
    assert registry.get("list_runs") is tool
    assert registry.get("get_facts") is None
    with pytest.raises(FrozenInstanceError):
        registry._tools = ()


def test_registry_rejects_invalid_registrations() -> None:
    tool = Tool("list_runs", "List admitted runs", {}, True, _unexpected_dispatch)
    with pytest.raises(ValueError, match="Duplicate evidence tool: list_runs"):
        EvidenceToolRegistry((tool, tool))
    with pytest.raises(ValueError, match="Unknown evidence tool: find_issuer"):
        EvidenceToolRegistry((replace(tool, name="find_issuer"),))
    empty = EvidenceToolRegistry()
    assert empty.tools() == empty.names() == ()
    assert empty.get("list_runs") is None


@pytest.fixture
def opened_iq(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[ChatStore, Path]:
    accounts = tmp_path / "private"
    accounts.mkdir(mode=0o700)
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    live = accounts / store.FILE
    assert not live.exists()
    deps, chats = react_frontend._open_iq(accounts, Layout(tmp_path / "shared"), None)
    assert isinstance(deps, react_frontend.iq_routes.Deps)
    assert chats is not None
    return chats, live


def test_iq_startup_installs_both_families(opened_iq: tuple[ChatStore, Path]) -> None:
    chats, live = opened_iq
    with chats.read() as db:
        for family in (CHAT, step_holds_schema.FAMILY, notes_schema.FAMILY):
            assert install.installed(db, live, family)
        assert db.execute("SELECT name FROM sqlite_schema WHERE type = 'view'").fetchall() == []
        triggers = db.execute(
            "SELECT name FROM sqlite_schema WHERE type = 'trigger' "
            "AND tbl_name IN ('sessions', 'holds', 'ideas', 'files')"
        )
        assert triggers.fetchall() == []


def test_outbound_check_accepts_a_keyword_only_policy_denial() -> None:
    guard = outbound.Guard()
    legacy = outbound.Policy(guard, None)
    assert legacy.deny_reason is None
    assert signature(outbound.Policy).parameters["deny_reason"].kind == Parameter.KEYWORD_ONLY
    query = outbound.Query("web_search", "web_search", "Merger update", None, None)
    outbound.check("public", query, guard)
    outbound.check("public", query, legacy)
    with pytest.raises(ValueError, match="deny_reason"):
        replace(legacy, deny_reason="")
    with pytest.raises(outbound.OutboundRefused, match="^mnpi_web_lock$"):
        outbound.check("public", query, replace(legacy, deny_reason="mnpi_web_lock"))


def test_policy_denial_keeps_outbound_arguments_out_of_notices(
    opened_iq: tuple[ChatStore, Path],
) -> None:
    chats, live = opened_iq
    with chats.write() as db:
        session = chat.new_session(db, 1, "gpt-5.4", context_bytes=0, now=_NOW)
    policy = outbound.Policy(outbound.Guard(), None, deny_reason="mnpi_web_lock")
    turn = outbound.Turn(session.id, None, "test-policy-denial")
    web = outbound.Call(
        "web_search", {"query": "Private acquisition memo"}, frozenset({"web_search"})
    )
    sec = outbound.sec_query(
        {"cik": "320193", "accession": "0000320193-25-000010", "document": "example-10k.htm"}
    )
    with install.connect(live) as db:
        detail = outbound.hook_decision_detail(db, turn, web, now=_NOW, policy=policy)
        assert detail == ("deny", "mnpi_web_lock")
        assert outbound.hook_decision(db, turn, web, now=_NOW, policy=policy) == "deny"
        with pytest.raises(outbound.OutboundRefused, match="^mnpi_web_lock$"):
            outbound.authorise(db, turn, sec, now=_NOW, policy=policy)
        assert db.execute("SELECT COUNT(*) FROM outbound_log").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM outbound_notice").fetchone()[0] == 0
        assert not db.in_transaction


def test_legacy_hook_and_local_tools_keep_their_decisions(
    opened_iq: tuple[ChatStore, Path],
) -> None:
    chats, live = opened_iq
    with chats.write() as db:
        session = chat.new_session(db, 1, "gpt-5.4", context_bytes=0, now=_NOW)
    legacy = outbound.Policy(outbound.Guard(), None)
    registered = frozenset({"web_search", "find_issuer"})
    web = outbound.Call("web_search", {"query": "Merger update"}, registered)
    local = outbound.Call("find_issuer", {"query": "Example P"}, registered)
    turn = outbound.Turn(session.id, None, "test-policy-allow")
    with install.connect(live) as db:
        assert outbound.hook_decision_detail(db, turn, web, now=_NOW, policy=legacy) == (
            "allow",
            None,
        )
        locked = replace(legacy, deny_reason="cos_only_mode")
        assert outbound.hook_decision(db, turn, local, now=_NOW, policy=locked) == "allow"


def test_claim_dto_defaults_preserve_v1_digest() -> None:
    sourced = C["c1"]
    derived = claims.Derived("d", "difference", ("c1", "c3"), "Example P", "debt", (), "USD", "2")
    operand = claims.Operand("Example P", "debt", ("FY2025",), "USD", Decimal("4.2"))
    for dto in (ROWS["r1"], sourced, derived, operand):
        assert dto.currency is dto.period_kind is dto.run_folder is dto.display_text is None
    assert operand.role == "value"
    output = claims.Output("Example P", "debt", ("FY2025",), "USD")
    sheet = claims.Sheet(PIN, ("Leverage",), (sourced,), J1)
    assert output.issuers == sheet.pinned_runs == ()
    inventory = (claims.Evaluated(sourced, "sourced", None),)
    assert claims.content_digest(sheet, inventory) == (
        "7201bfa9b1650c942f36d479550d5eff447b40da36da3e5564b915bdce2ac9c2"
    )
    assert replace(output, issuers=("Example P", "Example Q")).issuers == ("Example P", "Example Q")
    assert replace(sheet, pinned_runs=(PIN, OTHER)).pinned_runs == (PIN, OTHER)
    numerator = replace(operand, role="numerator", display_text="4.2x")
    assert (numerator.role, numerator.value, numerator.display_text) == (
        "numerator",
        Decimal("4.2"),
        "4.2x",
    )


def test_claim_v2_policy_is_unapproved_and_has_a_draft_digest() -> None:
    assert get_args(claims.PeriodKind) == ("FY", "LTM", "Q", "YTD", "MRQ")
    assert get_args(claims.OperandRole) == (
        "value",
        "numerator",
        "denominator",
        "minuend",
        "subtrahend",
    )
    assert get_args(claims.PillKind) == ("Cited", "Derived", "Analyst")
    assert claims_policy.SHIPPED.approved is False
    assert claims_policy.SHIPPED.quantity_words == claims_policy.DRAFT_QUANTITY_WORDS
    draft = claims_policy.SHIPPED_V2
    assert isinstance(draft, claims_policy.PolicyV2)
    assert draft.version == claims.CLAIM_DIGEST_VERSION_V2 == "2"
    assert set(draft.operations) == {"ratio", "difference"} and draft.approved is False
    assert draft.allow_prose_figures is True
    assert draft.unchecked_prose_label == "Analyst prose — unchecked"
    assert draft.policy_digest == "e173ff4a21c596d4d5d66eac8d9e3483cba69b7193d3f8e946ce0f3a6d134b48"

"""Offline regressions for S2's first review round."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.model.copilot import TOKEN_LIMITS
from deploy_workflow.model.handoff import HandoffExecutor
from tests.model.test_copilot_adapter import (
    DIGEST,
    LUNA,
    RULING_TEXT,
    Idle,
    Rig,
    call,
    request,
    said,
    sized,
    usage,
)
from tests.test_handoff_loop import check
from tests.test_qa_s2_search_limits import _fallback_pages, _search


def test_first_request_without_seat_limits_reserves_output_before_creating_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, monkeypatch)
    rig.ruling.write_text(
        RULING_TEXT.replace("copilot-sol-medium", LUNA.config_id), encoding="utf-8"
    )
    rig.client.models = [{"id": LUNA.model, "supportedReasoningEfforts": ["xhigh"]}]
    adapter = rig.make([], spec=LUNA)
    try:
        input_budget = min(TOKEN_LIMITS.values()) - request().max_output_tokens
        asked = replace(sized(input_budget + 20), effort="xhigh")
        reply = call(adapter, asked)
        assert (reply.kind, reply.error_class) == ("not_sent", "ContextTooLong")
        assert reply.message is not None and "lowest known" in reply.message
        assert rig.client.sessions == []
    finally:
        adapter.close()


def test_read_cap_follows_the_guard_for_a_session_without_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = Rig(tmp_path, monkeypatch)
    rig.ruling.write_text(
        RULING_TEXT.replace("copilot-sol-medium", LUNA.config_id), encoding="utf-8"
    )
    rig.client.models = [{"id": LUNA.model, "supportedReasoningEfforts": ["xhigh"]}]
    script = [said("ANSWER"), usage(model=LUNA.model, copilotUsage={"totalNanoAiu": 1}), Idle()]
    adapter = rig.make(script, spec=LUNA)
    try:
        executor = HandoffExecutor(tmp_path, adapter=adapter, cap_usd=Decimal(1), check=check)
        asked = replace(request(), effort="xhigh", max_output_tokens=131_072)
        assert adapter.prompt_admits(DIGEST) is None
        assert call(adapter, asked).kind == "ok"
        admits = min(TOKEN_LIMITS.values()) - asked.max_output_tokens
        # Luna's estimate is 3.85 bytes per token. Reads get half the available input budget.
        assert (adapter.prompt_admits(DIGEST), executor._read_cap(DIGEST)) == (
            admits,
            admits * 385 // 200,
        )
    finally:
        adapter.close()


def test_fraction_does_not_enable_the_all_words_fallback(tmp_path: Path) -> None:
    assert _search(tmp_path, "EBITDA ½", "EBITDA is reported at a fraction of ½.") == "no hits"


@pytest.mark.parametrize(
    ("query", "page"),
    [("CAFÉ Straße", "Cafe\u0301 notes STRASSE."), ("CAFE\u0301 Straße", "Café notes STRASSE.")],
)
def test_fallback_normalizes_page_and_query(tmp_path: Path, query: str, page: str) -> None:
    assert _fallback_pages(_search(tmp_path, query, page)) == [1]


def test_fallback_keeps_combining_marks_with_their_word(tmp_path: Path) -> None:
    assert _fallback_pages(_search(tmp_path, "हिन्दी भाषा", "हिन्दी और भाषा")) == [1]
    assert _search(tmp_path, "हिन्दी भाषा", "हिन्दीभाषी और हिन्दीभाषा") == "no hits"

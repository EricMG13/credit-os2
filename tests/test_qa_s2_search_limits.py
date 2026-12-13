"""Frozen offline answer key for S2 search and Copilot prompt limits."""

import inspect
import json
import re
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from deploy_workflow.model import copilot
from deploy_workflow.model.copilot import TOKEN_LIMITS, prompt_tokens_estimate
from deploy_workflow.model.copilot_adapter import _guard_context, _Refuse, _State
from deploy_workflow.model.handoff import TOOLS, ModuleTools
from deploy_workflow.model.turn import Message, TurnRequest, dump_json
from tests.model.test_copilot_adapter import FakeClient
from tests.test_handoff_loop import check, task

PASSAGE = "Performance: cumulative total\nreturn of the Aerospace & Defense Select Index."
QUERY = "cumulative total return Aerospace Index"
FALLBACK_HEADER = "no phrase match; pages with all words:"


def _search(tmp_path: Path, query: str, *pages: str) -> str:
    source = "filing.jsonl"
    raw = "\n".join(json.dumps({"page": n, "text": page}) for n, page in enumerate(pages, 1))
    source_task = replace(task(), sources={source: raw.encode("utf-8")})
    return ModuleTools(source_task, tmp_path, check).search_source(source, query)


def _fallback_pages(result: str) -> list[int]:
    header, *lines = result.splitlines()
    assert header == FALLBACK_HEADER
    pages = []
    for line in lines:
        locator = re.search(r"\bpage\s+(\d+)\b", line, re.IGNORECASE)
        assert locator is not None, line
        pages.append(int(locator[1]))
    return pages


def test_ak_06_all_words_fallback_is_page_local_and_capped(tmp_path: Path) -> None:
    assert _fallback_pages(_search(tmp_path, QUERY, PASSAGE)) == [1]
    partial = "Cumulative total return of the Aerospace & Defense Select benchmark."
    assert _fallback_pages(_search(tmp_path, QUERY, partial, PASSAGE)) == [2]
    qualifying_pages = (PASSAGE.upper(),) * 25
    assert _fallback_pages(_search(tmp_path, QUERY, *qualifying_pages)) == list(range(1, 21))


def test_ak_07_phrase_hit_keeps_its_format(tmp_path: Path) -> None:
    result = _search(tmp_path, "Aerospace & Defense Select Index", PASSAGE)
    assert result == (
        "page 1: …Performance: cumulative total return of the Aerospace & Defense Select Index.…"
    )


def test_ak_08_missing_words_return_no_hits(tmp_path: Path) -> None:
    for query in ("zebra", "zebra crossing", "Aerospace zebra"):
        assert _search(tmp_path, query, PASSAGE) == "no hits", query


def test_ak_09_tool_description_explains_search_and_fallback() -> None:
    description = next(tool.description for tool in TOOLS if tool.name == "search_source")
    description = description.lower().replace("all-words", "all words")
    for wording in ("literal", "phrase", "case-insensitive", "excerpt", "page order", "all words"):
        assert wording in description, description
    assert re.search(r"\b(?:twenty|20)\b", description), description


def test_ak_10_token_limits_name_retained_evidence() -> None:
    assert "gpt-6.2-sol" not in TOKEN_LIMITS
    assert TOKEN_LIMITS["gpt-6.1-sol"] == 272_000

    block = re.search(
        r"(?:^#[^\n]*\n)+(?=^TOKEN_LIMITS\b)", inspect.getsource(copilot), re.MULTILINE
    )
    assert block is not None, "TOKEN_LIMITS needs a retained-evidence comment"
    comment = block[0]
    assert "tokenLimit" in comment
    assert re.search(r"\b[\w-]+\.json\b", comment), "comment must name a retained raw body"
    for model in TOKEN_LIMITS:
        assert model in comment, f"no retained-evidence comment names {model}"


def _request_bytes(request: TurnRequest) -> int:
    return len(dump_json(asdict(request)).encode("utf-8"))


def test_ak_56_context_limit_reserves_output_for_listed_and_unlisted_models() -> None:
    listed = "gpt-6.1-sol"
    listed_limit = TOKEN_LIMITS[listed]
    client = FakeClient([])
    small = TurnRequest((Message("user", "filing"),), (), 1_000, "medium")
    empty = replace(small, messages=(Message("user", ""),))

    for model, context_window, limit in (
        (listed, listed_limit, listed_limit),
        ("gpt-9-unlisted", None, min(TOKEN_LIMITS.values())),
    ):
        state = _State(client, context_window_tokens=context_window)
        _guard_context(small, replace(state), model)

        # The estimate is ceil(bytes / 3.85). For a 272,000-token context and a 1,000-token
        # reserve, floor(271,000 * 3.85) = 1,043,350 bytes, including the serialized wrapper.
        max_prompt = limit - small.max_output_tokens
        boundary_bytes = max_prompt * 385 // 100
        padding = "x" * (boundary_bytes - _request_bytes(empty))
        boundary = replace(empty, messages=(Message("user", padding),))
        oversized = replace(empty, messages=(Message("user", padding + "x"),))
        assert prompt_tokens_estimate(_request_bytes(boundary), model) == max_prompt
        assert prompt_tokens_estimate(_request_bytes(oversized), model) == max_prompt + 1
        _guard_context(boundary, replace(state), model)

        with pytest.raises(_Refuse) as refused:
            _guard_context(oversized, state, model)
        assert refused.value.error_class == "ContextTooLong"
    assert client.started == 0
    assert not client.sessions

"""The model's JSON schema is generated once per class, and no caller edits the shared copy.

The expected values in the output pins were captured from the code before the cache was added
(hashes of the canonical outputs, taken on FinancialReview with two defaults to fill).
"""

from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

import pytest
from pydantic import BaseModel
from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.live import schema

MODEL = fc.FinancialReview


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _clear() -> None:
    helper = getattr(schema, "_model_schema", None)
    getattr(helper, "cache_clear", lambda: None)()


@pytest.fixture(autouse=True)
def _cold_cache() -> Any:
    _clear()
    yield
    _clear()


def _payload() -> str:
    pack = make_pack()
    raw = financials(pack)["financial"]
    raw["pack_sha256"] = pack.content_hash()
    return json.dumps(raw)


def _needs_defaults() -> str:
    raw = json.loads(_payload())
    raw["limitations"] = None
    raw["books"][0]["statement_lines"] = None
    return json.dumps(raw)


def test_one_schema_generation_for_a_whole_submission(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = MODEL.model_json_schema.__func__  # type: ignore[attr-defined]

    def counting(cls: type[BaseModel], *args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append(1)
        return real(cls, *args, **kwargs)  # type: ignore[no-any-return]

    monkeypatch.setattr(MODEL, "model_json_schema", classmethod(counting))
    payload = _payload()
    schema.strict_copy(MODEL)
    for _ in range(2):
        text, _paths = schema.normalise(MODEL, payload)
        document = schema.json_object(text)
        assert document is not None
        schema.marked_fields(MODEL, document)
    assert len(calls) == 1


def test_outputs_match_the_capture_taken_before_the_cache() -> None:
    text, paths = schema.normalise(MODEL, _needs_defaults())
    assert paths == ("books.0.statement_lines", "limitations")
    assert _sha(text) == "657964dc3b13872b1264134d8d79cbfacc8b419c5fd344a9e89257876d3f33c8"
    document = schema.json_object(text)
    assert document is not None
    marked = schema.marked_fields(MODEL, document)
    assert len(marked) == 203
    triples = json.dumps([[m.path, m.name, m.kind] for m in marked])
    assert _sha(triples) == "d3d343d14e0b075e9c9c75085db0e63cbee740c11d64d29cc7e9695b2fdda2ef"
    strict = json.dumps(schema.strict_copy(MODEL), sort_keys=True)
    assert _sha(strict) == "1d2c733c0fe586e98f2e998fadc1deefd751ca2262a72bda69ae148e4ef7152d"
    relaxed = json.dumps(schema.strict_schema(MODEL), sort_keys=True)
    assert _sha(relaxed) == "fedda47b402ebf68ffd6db0bd8ed5cc0b53ac5fa4e1f52f1251e9be3736725c1"


def test_no_caller_changes_the_shared_schema() -> None:
    schema.strict_copy(MODEL)  # warms the cache once the fix exists
    fetch = getattr(schema, "_model_schema", lambda model: model.model_json_schema())
    shared = fetch(MODEL)
    text, paths = schema.normalise(MODEL, _needs_defaults())
    assert paths
    document = schema.json_object(text)
    assert document is not None
    for marked in schema.marked_fields(MODEL, document):
        marked.holder["__edited__"] = True
        marked.holder.pop(marked.name, None)
    strict = schema.strict_copy(MODEL)
    strict["$defs"].clear()
    strict["properties"].clear()
    relaxed = schema.strict_schema(MODEL)
    relaxed.clear()
    schema.bisect_variant("all", schema.strict_copy(MODEL))
    assert fetch(MODEL) is shared
    assert shared == MODEL.model_json_schema()
    assert shared == copy.deepcopy(shared)

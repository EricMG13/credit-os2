"""The model's JSON schema is generated once per class, and no caller edits the shared copy.

The expected values in the output pins were captured from the code before the cache was added
(hashes of the canonical outputs, taken on FinancialReview with two defaults to fill).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest
from pydantic import BaseModel
from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.live import schema
from deploy_vii.narrative import NarrativeReview
from deploy_workflow.research.review import ResearchSubmission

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


def _financial_document() -> dict[str, Any]:
    return json.loads(_needs_defaults())


def _narrative_document() -> dict[str, Any]:
    # A discriminated union (`kind`) inside a finding; `coverage` is a null that stands for a
    # defaulted list.
    return {"coverage": None, "findings": [{"evidence": [{"kind": "prose"}, {"kind": "issuer"}]}]}


def _research_document() -> dict[str, Any]:
    # `contrary` is a discriminated union; `searched` is a null that stands for a defaulted list.
    return {
        "run_id": "r1",
        "answers": [{"searched": None, "contrary": [{"kind": "cited"}, {"kind": "none_found"}]}],
    }


# model, document factory, the path of a null that stands for a defaulted list or dict, and
# whether the model has a discriminated union the walk must resolve.
CASES = [
    pytest.param(fc.FinancialReview, _financial_document, ("limitations",), False, id="financial"),
    pytest.param(NarrativeReview, _narrative_document, ("coverage",), True, id="narrative"),
    pytest.param(
        ResearchSubmission,
        _research_document,
        ("answers", 0, "searched"),
        True,
        id="research",
    ),
]


def _at(document: Any, path: tuple[str | int, ...]) -> Any:
    for step in path:
        document = document[step]
    return document


@pytest.mark.parametrize(("model", "make", "filled", "union"), CASES)
def test_no_caller_changes_the_shared_schema(
    monkeypatch: pytest.MonkeyPatch,
    model: type[BaseModel],
    make: Any,
    filled: tuple[str | int, ...],
    union: bool,
) -> None:
    chosen: list[Any] = []
    real_branch = schema._Walker.branch

    def counting(self: Any, node: dict[str, Any], value: object) -> Any:
        out = real_branch(self, node, value)
        if "discriminator" in node:
            chosen.append(out)
        return out

    monkeypatch.setattr(schema._Walker, "branch", counting)
    schema.strict_copy(model)  # warms the cache
    shared = schema._model_schema(model)

    # fill resolves the null to a copy of the default; mutating that copy must not reach the schema
    document = make()
    walker = schema._Walker(shared)
    walker.fill(shared, document, "")
    assert walker.paths
    value = _at(document, filled)
    assert value == []
    value.append("edited")
    # normalise on the same shape of payload, then every other reader of the cache
    text, paths = schema.normalise(model, json.dumps(make()))
    assert paths
    parsed = schema.json_object(text)
    assert parsed is not None
    for marked in schema.marked_fields(model, parsed):
        marked.holder["__edited__"] = True
        marked.holder.pop(marked.name, None)
    strict = schema.strict_copy(model)
    strict["$defs"].clear()
    strict["properties"].clear()
    relaxed = schema.strict_schema(model)
    relaxed.clear()
    schema.bisect_variant("all", schema.strict_copy(model))

    if union:  # the walk chose a branch (not "undetermined") for a discriminated union
        assert any(branch is not None for branch in chosen)
    assert schema._model_schema(model) is shared
    assert shared == model.model_json_schema()

"""V2-O10: `marked_fields` walks only containers. The digest is an unfixed-code literal."""

import hashlib
import json
import sys

from pydantic import BaseModel, Field
from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.contracts import PREFILLED_MARKER
from deploy_vii.live import schema

DIGEST = "45a800d04d5aada6199ebf9d421f82e1429e145e52035f9354bc64ec79f2cb08"


def _mark(kind: str) -> object:
    return Field(default="", json_schema_extra={PREFILLED_MARKER: kind})


class Leaf(BaseModel):
    hash_a: str = _mark("leaf-kind")  # type: ignore[assignment]


class Root(BaseModel):
    root_hash: str = _mark("root-kind")  # type: ignore[assignment]
    child: Leaf | None = None
    leaves: list[Leaf] = []
    grid: list[list[Leaf]] = []
    either: Leaf | int | None = None
    count: int = 0


def _visits(model: type[BaseModel], document: dict) -> int:
    schema.marked_fields(model, document)  # warm the schema cache
    calls = [0]

    def profiler(frame, event, arg):  # type: ignore[no-untyped-def]
        if event == "call" and frame.f_code.co_name == "visit":
            calls[0] += frame.f_code.co_filename == schema.__file__

    sys.setprofile(profiler)
    try:
        schema.marked_fields(model, document)
    finally:
        sys.setprofile(None)
    return calls[0]


def test_scalars_where_containers_are_expected_find_only_the_root_field() -> None:
    scalars = {"child": "text", "leaves": 7, "grid": True, "either": "s"}
    for doc in (scalars, {"leaves": ["a", 1, None], "grid": ["a", [1, "b"]]}, {"child": None}):
        assert [m.path for m in schema.marked_fields(Root, doc)] == ["root_hash"]
    assert _visits(Root, {"either": 4, "leaves": [1, "a"], "child": "t"}) == 2  # root, list


def test_real_containers_are_walked_with_exact_holders() -> None:
    child, first, deep = {"x": 1}, {"x": 2}, {"x": 3}
    found = schema.marked_fields(Root, {"child": child, "leaves": [first], "grid": [[deep], []]})
    assert [(m.path, m.name, m.kind) for m in found[1:]] == [
        (f"{p}.hash_a", "hash_a", "leaf-kind") for p in ("child", "leaves.0", "grid.0.0")
    ]
    assert all(m.holder is h for m, h in zip(found[1:], (child, first, deep), strict=True))


def test_financial_review_result_and_work_are_bounded() -> None:
    raw = financials(pack := make_pack())["financial"] | {"pack_sha256": pack.content_hash()}
    document = schema.json_object(json.dumps(raw)) or {}
    found = schema.marked_fields(fc.FinancialReview, document)
    assert len(found) == 678
    triples = json.dumps([(m.path, m.name, m.kind) for m in found])
    assert hashlib.sha256(triples.encode()).hexdigest() == DIGEST
    assert _visits(fc.FinancialReview, document) <= 3000

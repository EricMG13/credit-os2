"""V2-O10: `marked_fields` walks only containers; a scalar holds no marked field.

Expected outputs are written by hand from the models below. The FinancialReview digest was
computed once on the code before the fix (an unfixed-code literal, not a production recomputation).
"""

import hashlib
import json
import sys
from typing import Annotated, Literal

from pydantic import BaseModel, Field
from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.contracts import PREFILLED_MARKER
from deploy_vii.live import schema

WORK_LIMIT = 3000
FINANCIAL_MARKED = 678
FINANCIAL_DIGEST = "45a800d04d5aada6199ebf9d421f82e1429e145e52035f9354bc64ec79f2cb08"


def _mark(kind: str) -> object:
    return Field(default="", json_schema_extra={PREFILLED_MARKER: kind})


class Leaf(BaseModel):
    hash_a: str = _mark("leaf-kind")  # type: ignore[assignment]
    label: str = ""


class Alpha(BaseModel):
    kind: Literal["alpha"] = "alpha"
    hash_b: str = _mark("alpha-kind")  # type: ignore[assignment]


class Beta(BaseModel):
    kind: Literal["beta"] = "beta"
    note: str = ""


class Plain(BaseModel):
    hash_c: str = _mark("plain-kind")  # type: ignore[assignment]


class Root(BaseModel):
    root_hash: str = _mark("root-kind")  # type: ignore[assignment]
    child: Leaf | None = None
    leaves: list[Leaf] = []
    grid: list[list[Leaf]] = []
    tagged: Annotated[Alpha | Beta, Field(discriminator="kind")] = Alpha()
    direct: Leaf = Leaf()
    either: Plain | int | None = None
    maybe_list: list[Leaf] | None = None
    count: int = 0


def _rows(document: dict) -> list[tuple[str, str, str, tuple[str, ...]]]:
    return [
        (m.path, m.name, m.kind, tuple(name for name, _ in m.within))
        for m in schema.marked_fields(Root, document)
    ]


def test_top_level_marked_field_is_found_even_when_absent() -> None:
    document: dict = {}
    found = schema.marked_fields(Root, document)
    assert [(m.path, m.name, m.kind, m.within) for m in found] == [
        ("root_hash", "root_hash", "root-kind", ())
    ]
    assert found[0].holder is document


def test_nested_object_and_holder_identity() -> None:
    child = {"label": "x"}
    document = {"child": child}
    found = schema.marked_fields(Root, document)
    assert [(m.path, m.name, m.kind) for m in found] == [
        ("root_hash", "root_hash", "root-kind"),
        ("child.hash_a", "hash_a", "leaf-kind"),
    ]
    assert found[0].holder is document
    assert found[1].holder is child
    # an optional (anyOf) child is reached through its resolved branch: no `$defs` name recorded
    assert found[1].within == ()
    direct = {"label": "d"}
    found = schema.marked_fields(Root, {"direct": direct})
    assert [(m.path, m.within[0][0]) for m in found[1:]] == [("direct.hash_a", "Leaf")]
    assert found[1].within[0][1] is direct and found[1].holder is direct


def test_list_items_and_nested_lists() -> None:
    first, second = {"label": "a"}, {"label": "b"}
    deep = {"label": "c"}
    document = {"leaves": [first, second], "grid": [[deep], []]}
    found = schema.marked_fields(Root, document)
    assert [(m.path, m.name, m.kind) for m in found] == [
        ("root_hash", "root_hash", "root-kind"),
        ("leaves.0.hash_a", "hash_a", "leaf-kind"),
        ("leaves.1.hash_a", "hash_a", "leaf-kind"),
        ("grid.0.0.hash_a", "hash_a", "leaf-kind"),
    ]
    assert [m.holder for m in found[1:]] == [first, second, deep]
    assert found[1].holder is first and found[2].holder is second and found[3].holder is deep
    assert [[n for n, _ in m.within] for m in found[1:]] == [["Leaf"], ["Leaf"], ["Leaf"]]


def test_discriminated_and_plain_any_of_branches() -> None:
    tagged = {"kind": "alpha"}
    document = {"tagged": tagged, "either": (plain := {})}
    found = schema.marked_fields(Root, document)
    assert [(m.path, m.name, m.kind) for m in found] == [
        ("root_hash", "root_hash", "root-kind"),
        ("tagged.hash_b", "hash_b", "alpha-kind"),
        ("either.hash_c", "hash_c", "plain-kind"),
    ]
    assert found[1].holder is tagged and found[2].holder is plain
    # a chosen union branch is already resolved, so it records no `$defs` name
    assert found[1].within == () and found[2].within == ()
    # the other discriminator arm holds no marked field
    assert _rows({"tagged": {"kind": "beta"}}) == [("root_hash", "root_hash", "root-kind", ())]


def test_scalars_where_containers_are_expected_find_nothing() -> None:
    only_root = [("root_hash", "root_hash", "root-kind", ())]
    assert _rows({"child": "text", "leaves": 7, "grid": True, "tagged": 3.5, "either": "s"}) == (
        only_root
    )
    assert _rows({"leaves": ["a", 1, None, False], "grid": ["a", [1, "b"]], "count": 5}) == (
        only_root
    )
    assert _rows({"child": None, "maybe_list": None, "tagged": None, "either": 4}) == only_root


def test_optional_list_set_to_null_and_to_items() -> None:
    assert _rows({"maybe_list": None}) == [("root_hash", "root_hash", "root-kind", ())]
    item = {}
    found = schema.marked_fields(Root, {"maybe_list": [item]})
    assert [m.path for m in found] == ["root_hash", "maybe_list.0.hash_a"]
    assert found[1].holder is item


def test_marked_property_absent_from_its_holder_is_still_reported() -> None:
    holder: dict = {"label": "no hash here"}
    found = schema.marked_fields(Root, {"child": holder})
    assert "hash_a" not in holder
    assert found[1].path == "child.hash_a" and found[1].holder is holder


def _financial_document() -> dict:
    pack = make_pack()
    raw = financials(pack)["financial"]
    raw["pack_sha256"] = pack.content_hash()
    document = schema.json_object(json.dumps(raw))
    assert document is not None
    return document


def test_financial_review_result_is_unchanged() -> None:
    found = schema.marked_fields(fc.FinancialReview, _financial_document())
    triples = [(m.path, m.name, m.kind) for m in found]
    assert len(found) == FINANCIAL_MARKED
    assert hashlib.sha256(json.dumps(triples).encode()).hexdigest() == FINANCIAL_DIGEST


def test_marked_fields_does_not_visit_scalar_leaves() -> None:
    document = _financial_document()
    schema.marked_fields(fc.FinancialReview, document)  # warm the schema cache
    calls = [0]
    code_file = schema.__file__

    def profiler(frame, event, arg):  # type: ignore[no-untyped-def]
        if (
            event == "call"
            and frame.f_code.co_name == "visit"
            and frame.f_code.co_filename == code_file
        ):
            calls[0] += 1

    sys.setprofile(profiler)
    try:
        schema.marked_fields(fc.FinancialReview, document)
    finally:
        sys.setprofile(None)
    assert calls[0] <= WORK_LIMIT, calls[0]

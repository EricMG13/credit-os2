"""`_Walker.fill` does not descend into scalar leaves, and every null default is still resolved.

Expected values below are written by hand from the models, not captured from production output.
"""

from __future__ import annotations

import json
from typing import Any, Literal

import pytest
from pydantic import BaseModel, Field
from test_financial_workflow import financials, make_pack

from deploy_vii import financial_contracts as fc
from deploy_vii.live import schema


class Sub(BaseModel):
    s: int
    tail: str = "S"


class Inner(BaseModel):
    v: int
    deep: str = "D"
    sub: Sub


class Item(BaseModel):
    n: int
    note: str = "N"


class Cat(BaseModel):
    kind: Literal["cat"]
    lives: int = 9


class Dog(BaseModel):
    kind: Literal["dog"]
    bark: str = "woof"


class Opt(BaseModel):
    o: int
    opt: str = "O"


class A(BaseModel):
    a: int
    a_opt: str = "A"


class B(BaseModel):
    b: int
    b_opt: str = "B"


class Root(BaseModel):
    top: str = "T"
    inner: Inner
    items: list[Item]
    pet: Cat | Dog = Field(discriminator="kind")
    either: Opt | list[int]
    both: A | B
    nums: list[int]
    name: str


def _run(payload: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    return schema.normalise(Root, json.dumps(payload))


def _base() -> dict[str, Any]:
    return {
        "top": "x",
        "inner": {"v": 1, "deep": "y", "sub": {"s": 2, "tail": "z"}},
        "items": [{"n": 1, "note": "a"}, {"n": 2, "note": "b"}],
        "pet": {"kind": "cat", "lives": 3},
        "either": {"o": 4, "opt": "p"},
        "both": {"a": 5, "a_opt": "q"},
        "nums": [1, 2],
        "name": "m",
    }


def test_nulls_at_every_depth_resolve_in_order() -> None:
    payload = _base()
    payload["top"] = None
    payload["inner"]["deep"] = None
    payload["inner"]["sub"]["tail"] = None
    payload["items"][0]["note"] = None
    payload["items"][1]["note"] = None
    payload["pet"]["lives"] = None
    payload["either"]["opt"] = None
    text, paths = _run(payload)
    assert paths == (
        "top",
        "inner.deep",
        "inner.sub.tail",
        "items.0.note",
        "items.1.note",
        "pet.lives",
        "either.opt",
    )
    assert text == (
        '{"top":"T","inner":{"v":1,"deep":"D","sub":{"s":2,"tail":"S"}},'
        '"items":[{"n":1,"note":"N"},{"n":2,"note":"N"}],'
        '"pet":{"kind":"cat","lives":9},"either":{"o":4,"opt":"O"},'
        '"both":{"a":5,"a_opt":"q"},"nums":[1,2],"name":"m"}'
    )


def test_second_discriminated_branch_resolves() -> None:
    payload = _base()
    payload["pet"] = {"kind": "dog", "bark": None}
    text, paths = _run(payload)
    assert paths == ("pet.bark",)
    assert '"pet":{"kind":"dog","bark":"woof"}' in text


def test_undetermined_plain_union_is_left_alone() -> None:
    payload = _base()
    payload["both"]["a_opt"] = None
    assert _run(payload) == (json.dumps(payload), ())


def test_nothing_to_resolve_is_unchanged() -> None:
    text = json.dumps(_base())
    assert schema.normalise(Root, text) == (text, ())


def test_wrong_typed_values_are_left_for_validation() -> None:
    payload = _base()
    payload["inner"] = "not an object"
    payload["name"] = {"deep": None}
    payload["items"] = [3, "x", {"n": 1, "note": None}]
    payload["nums"] = [None, [None]]
    text, paths = _run(payload)
    assert paths == ("items.2.note",)
    assert (
        text == '{"top":"x","inner":"not an object","items":[3,"x",{"n":1,"note":"N"}],'
        '"pet":{"kind":"cat","lives":3},"either":{"o":4,"opt":"p"},'
        '"both":{"a":5,"a_opt":"q"},"nums":[null,[null]],"name":{"deep":null}}'
    )


def _financial_payload(nulls: bool) -> str:
    pack = make_pack()
    raw = financials(pack)["financial"]
    raw["pack_sha256"] = pack.content_hash()
    if nulls:
        raw["limitations"] = None
        raw["books"][0]["statement_lines"] = None
    return json.dumps(raw)


def test_financial_review_paths() -> None:
    _text, paths = schema.normalise(fc.FinancialReview, _financial_payload(True))
    assert paths == ("books.0.statement_lines", "limitations")


def test_fill_calls_stay_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _financial_payload(False)
    schema.normalise(fc.FinancialReview, payload)
    calls = [0]
    original = schema._Walker.fill

    def counted(self: Any, node: object, value: object, path: str) -> None:
        calls[0] += 1
        original(self, node, value, path)

    monkeypatch.setattr(schema._Walker, "fill", counted)
    schema.normalise(fc.FinancialReview, payload)
    assert calls[0] <= 3000, calls[0]


class Grid(BaseModel):
    grid: list[list[Item]]


class MaybeList(BaseModel):
    maybe: list[Item] | None = None


def test_list_of_lists_items_are_filled() -> None:
    payload = '{"grid":[[{"n":1,"note":null}]]}'
    text, paths = schema.normalise(Grid, payload)
    assert paths == ("grid.0.0.note",)
    assert json.loads(text) == {"grid": [[{"n": 1, "note": "N"}]]}


def test_optional_list_value_is_filled() -> None:
    payload = '{"maybe":[{"n":2,"note":null}]}'
    text, paths = schema.normalise(MaybeList, payload)
    assert paths == ("maybe.0.note",)
    assert json.loads(text) == {"maybe": [{"n": 2, "note": "N"}]}

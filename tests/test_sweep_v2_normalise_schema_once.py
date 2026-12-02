"""`normalise` builds the model's JSON schema once per call."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import BaseModel

from deploy_vii.live import schema
from deploy_vii.live.schema import normalise


class _Doc(BaseModel):
    name: str
    note: str = "none"


@pytest.fixture(autouse=True)
def _cold_cache() -> Iterator[None]:
    schema._model_schema.cache_clear()
    yield
    schema._model_schema.cache_clear()


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    counter: list[int] = []
    real = _Doc.model_json_schema.__func__  # type: ignore[attr-defined]

    def counting(cls: type[BaseModel], *args: Any, **kwargs: Any) -> dict[str, Any]:
        counter.append(1)
        return real(cls, *args, **kwargs)  # type: ignore[no-any-return]

    monkeypatch.setattr(_Doc, "model_json_schema", classmethod(counting))
    return counter


def test_schema_built_once_when_a_null_is_resolved(calls: list[int]) -> None:
    normalise(_Doc, '{"name":"a","note":null}')
    assert len(calls) == 1


def test_schema_built_once_when_nothing_needs_resolving(calls: list[int]) -> None:
    normalise(_Doc, '{"name":"a","note":"x"}')
    assert len(calls) == 1


def test_null_is_resolved_to_the_default_with_its_path() -> None:
    assert normalise(_Doc, '{"name":"a","note":null}') == ('{"name":"a","note":"none"}', ("note",))


def test_nothing_to_resolve_returns_the_payload_unchanged() -> None:
    payload = '{"name": "a", "note": "x"}'
    assert normalise(_Doc, payload) == (payload, ())


def test_non_object_payload_is_returned_unchanged() -> None:
    assert normalise(_Doc, "[1]") == ("[1]", ())

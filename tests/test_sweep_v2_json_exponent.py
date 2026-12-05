"""An exponent outside Decimal's range fails closed (answer key F22: unsafe input returns None)."""

from decimal import Decimal

import pytest
from pydantic import BaseModel

from deploy_vii.live.schema import json_object, normalise


class _Model(BaseModel):
    n: int = 0


@pytest.mark.parametrize(
    "text",
    [
        '{"a":1e999999999999999999999}',
        '{"a":-1e999999999999999999999}',
        '{"a":1e-999999999999999999999}',
    ],
)
def test_out_of_range_exponent_is_refused_not_raised(text: str) -> None:
    assert json_object(text) is None
    assert normalise(_Model, text) == (text, ())


def test_ordinary_decimal_still_parses_exactly() -> None:
    assert json_object('{"a":1.10}') == {"a": Decimal("1.10")}

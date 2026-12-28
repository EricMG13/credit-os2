"""exact_json encodes strings directly: same bytes as json.dumps, far fewer json.dumps calls."""

import hashlib
import json
from decimal import Decimal

import pytest
from test_financial_workflow import financials, make_pack

from deploy_vii.live import schema


def _fixture_document() -> dict[str, object]:
    pack = make_pack()
    raw = financials(pack)["financial"]
    raw["pack_sha256"] = pack.content_hash()
    document = schema.json_object(json.dumps(raw))
    assert document is not None
    return document


def test_exact_json_calls_json_dumps_only_for_non_strings(monkeypatch: pytest.MonkeyPatch) -> None:
    document = _fixture_document()
    calls = [0]
    real = json.dumps

    def counted(*args: object, **kwargs: object) -> str:
        calls[0] += 1
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(schema.json, "dumps", counted)
    schema.exact_json(document)
    assert calls[0] <= 1000


def test_exact_json_fixture_bytes_unchanged() -> None:
    # Digest computed once on the pre-fix code.
    text = schema.exact_json(_fixture_document())
    assert (
        hashlib.sha256(text.encode()).hexdigest()
        == "c82b29e2dc9bed64e87bc2f8cd8b28628d37b83ec072efaceaadc3066217eeb6"
    )


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ({"a": 'x"y\\z/'}, '{"a":"x\\"y\\\\z/"}'),
        ({"a": "\x00\x1f\x7f\n\t"}, '{"a":"\\u0000\\u001f\x7f\\n\\t"}'),
        ({"é": 1}, '{"\\u00e9":1}'),
        ({"a": "é"}, '{"a":"é"}'),
        ({"a": " "}, '{"a":" "}'),
        ({"a": "\U0001f600"}, '{"a":"\U0001f600"}'),
        ([True, False, None, 0, -5], "[true,false,null,0,-5]"),
        (Decimal("1.50"), "1.50"),
        (Decimal("1E+3"), "1E+3"),
        (Decimal("-0.000"), "-0.000"),
        ({"a": [], "b": {}}, '{"a":[],"b":{}}'),
        ({1: "a"}, '{1:"a"}'),
        (
            ["s\n", {"k": [Decimal("2.0"), None, True]}, "é", 7],
            '["s\\n",{"k":[2.0,null,true]},"é",7]',
        ),
    ],
)
def test_exact_json_hand_written_texts(value: object, expected: str) -> None:
    assert schema.exact_json(value) == expected


def test_json_encoder_c_functions_are_the_public_names() -> None:
    encoder = json.encoder
    if encoder.c_encode_basestring is None:
        pytest.skip("no C json encoder")
    assert encoder.encode_basestring is encoder.c_encode_basestring
    assert encoder.encode_basestring_ascii is encoder.c_encode_basestring_ascii

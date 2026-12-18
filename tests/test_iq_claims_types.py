from dataclasses import dataclass

import pytest

from deploy_workflow.iq import claims
from deploy_workflow.iq.claims import (
    Accepted,
    Evaluated,
    Policy,
    Sheet,
    _as_operand,
    binding_digest,
    content_digest,
    evaluate,
)
from tests.iq_claims_case import Resolver


@dataclass(frozen=True)
class NotAClaim:
    """A deliberately invalid input (not a Sourced, Derived or Accepted claim), not a stub."""

    id: str


POLICY = Policy({}, (), True)
BINDING = {
    "content": "c" * 64,
    "signer_id": 7,
    "kind": "tear_sheet",
    "label": "private",
    "audience": (9, 12),
    "destinations": ("signed-sheets",),
}
MISMATCH = "^Audience does not match the sheet label$"


def test_evaluate_refuses_an_unsupported_claim_type_with_type_error():
    sheet = Sheet(None, (), (NotAClaim("x1"),), "")
    with pytest.raises(TypeError, match="^Unsupported claim type$"):
        evaluate(sheet, POLICY, 7, Resolver())


def test_content_digest_refuses_an_unsupported_claim_type_with_type_error():
    bogus = NotAClaim("x1")
    sheet = Sheet(None, (), (bogus,), "")
    inventory = (Evaluated(bogus, "sourced", None),)
    with pytest.raises(TypeError, match="^Unsupported claim type$"):
        content_digest(sheet, inventory)


def test_as_operand_refuses_an_unchecked_claim_with_type_error():
    # Defensive branch: the public path returns operand_not_checked first, so the
    # private helper is called directly.
    with pytest.raises(TypeError, match="^An unchecked claim cannot be an operand$"):
        _as_operand(Accepted("a1", "Sponsor support is firm", 7))


@pytest.mark.parametrize(
    "audience",
    ({9, 12}, frozenset({9}), {9: "x"}, iter((9,)), 9),
    ids=("set", "frozenset", "dict", "iterator", "int"),
)
def test_binding_digest_refuses_a_non_sequence_audience(audience):
    with pytest.raises(ValueError, match=MISMATCH):
        binding_digest(**(BINDING | {"audience": audience}))


def test_binding_digest_accepts_a_list_audience_like_a_tuple():
    assert binding_digest(**(BINDING | {"audience": [9, 12]})) == binding_digest(**BINDING)


@pytest.mark.parametrize(
    ("label", "audience"),
    (
        ("public", (9,)),
        ("public", ()),
        ("private", "public"),
        ("private", ()),
        ("Public", "public"),
        ("private", b"\x09\x0c"),
        ("private", bytearray(b"\x09")),
    ),
)
def test_binding_digest_label_mismatch_message(label, audience):
    with pytest.raises(ValueError, match=MISMATCH):
        binding_digest(**(BINDING | {"label": label, "audience": audience}))


@pytest.mark.parametrize("audience", ((0,), (True,), ("9",)))
def test_binding_digest_bad_account_id_message(audience):
    with pytest.raises(ValueError, match="^Audience account ids must be positive integers$"):
        binding_digest(**(BINDING | {"audience": audience}))


class TextSubclass(str):
    """A str subclass: the bare-text check is an isinstance test."""


@pytest.mark.parametrize("destinations", ("signed-sheets", TextSubclass("signed-sheets")))
def test_binding_digest_bare_text_destinations_is_a_type_error_and_a_value_error(destinations):
    with pytest.raises(
        claims.DestinationsTypeError, match="^Destinations cannot be a single string$"
    ) as raised:
        binding_digest(**(BINDING | {"destinations": destinations}))
    assert type(raised.value) is claims.DestinationsTypeError
    assert isinstance(raised.value, TypeError)
    assert isinstance(raised.value, ValueError)

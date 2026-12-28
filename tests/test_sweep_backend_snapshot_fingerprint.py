"""BACKEND-Q-019: properties of the Credit Snapshot cache fingerprint (react_frontend.deliverables).

A collision would serve a stale report; an order-dependent digest would miss the cache at random.
"""

from __future__ import annotations

import dataclasses
import hashlib
from typing import Any

from react_frontend import deliverables


def fingerprint(value: object) -> str:
    hasher = hashlib.sha256()
    deliverables._feed_digest(hasher, value)
    return hasher.hexdigest()


def test_text_split_differently_across_items_has_a_different_fingerprint() -> None:
    assert fingerprint(("ab", "c")) != fingerprint(("a", "bc"))


def test_text_that_imitates_the_next_item_header_cannot_collide_with_two_items() -> None:
    # Without a length prefix both streams read STR_a STR_b STR_c.
    assert fingerprint(("a", "bSTR_c")) != fingerprint(("aSTR_b", "c"))


def test_one_set_has_one_digest_whatever_its_insertion_order() -> None:
    forward, backward = set(), set()
    for number in (1, 9, 17):  # colliding slots: iteration follows insertion order
        forward.add(number)
    for number in (17, 9, 1):
        backward.add(number)
    assert list(forward) != list(backward)  # the premise: the two sets iterate differently
    assert fingerprint(forward) == fingerprint(backward)
    assert fingerprint(frozenset(forward)) == fingerprint(frozenset(backward))
    assert fingerprint(forward) != fingerprint({1, 9, 18})


def _record(names: tuple[str, str], values: tuple[Any, Any]) -> Any:
    cls = dataclasses.make_dataclass("Row", list(names), namespace={"__module__": "sweep_fp"})
    return cls(*values)


def test_dataclass_values_swapped_between_fields_differ() -> None:
    assert fingerprint(_record(("a", "b"), (1, 2))) != fingerprint(_record(("a", "b"), (2, 1)))


def test_dataclass_with_the_same_values_under_other_field_names_differs() -> None:
    assert fingerprint(_record(("a", "b"), (1, 2))) != fingerprint(_record(("x", "y"), (1, 2)))

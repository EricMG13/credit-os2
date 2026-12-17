"""Detect changes to published public inputs cited by a signed sheet."""

from collections.abc import Mapping, Sequence
from typing import NamedTuple, Protocol

KINDS = ("replaced", "withdrawn")


class Cited(NamedTuple):
    input_id: int
    state: str
    label: str
    rev: int


class Current(Protocol):
    @property
    def id(self) -> int: ...

    @property
    def state(self) -> str: ...

    @property
    def rev(self) -> int: ...

    @property
    def label(self) -> str: ...


class Change(NamedTuple):
    input_id: int
    kind: str
    was_rev: int
    rev: int


def changes(cited: Sequence[Cited], current: Mapping[int, Current]) -> tuple[Change, ...]:
    """Return changes in citation order after validating the signed citations."""
    eligible: dict[int, Cited] = {}
    for citation in cited:
        if citation.state != "published" or citation.label != "public":
            continue
        previous = eligible.setdefault(citation.input_id, citation)
        if previous != citation:
            raise ValueError("Conflicting signed citations")

    result: list[Change] = []
    for input_id, citation in eligible.items():
        row = current.get(input_id)
        if row is None:
            raise LookupError("Cited input is missing")
        if row.id != input_id:
            raise ValueError("Current input identity does not match")
        if row.label != "public":
            raise ValueError("Current input label is invalid")

        state, rev = row.state, row.rev
        if state == "published" and rev == citation.rev:
            continue
        if state not in KINDS or rev <= citation.rev:
            raise ValueError("Current input state or revision is invalid")
        result.append(Change(input_id, state, citation.rev, rev))
    return tuple(result)

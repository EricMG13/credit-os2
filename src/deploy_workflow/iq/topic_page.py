"""Project public topic inputs and fold Recommendations until a view is written."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple, Protocol

from . import topic_keys

PAGE_KINDS = ("sector", "industry")

_DIRECTIONS: dict[str, Literal["OW", "MW", "UW"]] = {
    "Strong OW": "OW",
    "Modest OW": "OW",
    "MW": "MW",
    "Modest UW": "UW",
    "Strong UW": "UW",
}


class Input(Protocol):
    @property
    def id(self) -> int: ...

    @property
    def kind(self) -> str: ...

    @property
    def author_id(self) -> int: ...

    @property
    def text(self) -> str | None: ...

    @property
    def grade(self) -> str | None: ...

    @property
    def label(self) -> str: ...

    @property
    def state(self) -> str: ...

    @property
    def committed_at(self) -> str: ...

    @property
    def withdrawn_by(self) -> int | None: ...

    @property
    def withdrawn_at(self) -> str | None: ...

    @property
    def withdrawn_reason(self) -> str | None: ...


@dataclass(frozen=True)
class Call:
    input_id: int
    author_id: int
    grade: str
    committed_at: str
    text: str
    leader: bool
    stance: Literal["agrees", "differs"] | None
    mine: bool


class Withdrawal(NamedTuple):
    by: int
    at: str
    reason: str | None


@dataclass(frozen=True)
class Entry:
    input_id: int
    kind: str
    author_id: int
    committed_at: str
    text: str | None
    withdrawn: Withdrawal | None


@dataclass(frozen=True)
class Folded:
    calls: tuple[Call, ...]
    hidden: int
    withdrawn: tuple[Entry, ...]


@dataclass(frozen=True)
class Page:
    kind: str
    calls: tuple[Call, ...]
    hidden: int
    timeline: tuple[Entry, ...]


def direction(grade: str) -> Literal["OW", "MW", "UW"]:
    result = _DIRECTIONS.get(grade)
    if result is None:
        raise ValueError("unknown analyst grade")
    return result


def _recency(row: Input) -> tuple[str, int]:
    return row.committed_at, row.id


def _entry(row: Input) -> Entry:
    if row.state == "withdrawn":
        by, at = row.withdrawn_by, row.withdrawn_at
        if by is None or at is None:
            raise ValueError("withdrawn input lacks withdrawal metadata")
        return Entry(
            row.id,
            row.kind,
            row.author_id,
            row.committed_at,
            None,
            Withdrawal(by, at, row.withdrawn_reason),
        )
    return Entry(row.id, row.kind, row.author_id, row.committed_at, row.text, None)


def _cards(rows: Sequence[Input], viewer_id: int) -> tuple[Call, ...]:
    cards: list[Call] = []
    leader_direction: Literal["OW", "MW", "UW"] | None = None
    for row in rows:
        grade, text = row.grade, row.text
        if grade is None or text is None:
            raise ValueError("published Recommendation lacks grade or text")
        current_direction = direction(grade)
        stance: Literal["agrees", "differs"] | None = None
        if leader_direction is None:
            leader_direction = current_direction
        else:
            stance = "agrees" if current_direction == leader_direction else "differs"
        cards.append(
            Call(
                row.id,
                row.author_id,
                grade,
                row.committed_at,
                text,
                stance is None,
                stance,
                row.author_id == viewer_id,
            )
        )
    return tuple(cards)


def fold_calls(rows: Sequence[Input], *, viewer_id: int, own_view_written: bool) -> Folded:
    view_written = own_view_written is True
    recommendations = tuple(row for row in rows if row.kind == "recommendation")
    if not view_written and any(row.author_id == viewer_id for row in recommendations):
        raise ValueError("viewer has a Recommendation without a written view")

    public = tuple(
        row for row in recommendations if row.label == "public" and row.state != "replaced"
    )
    published = (row for row in public if row.state == "published")
    if not view_written:
        return Folded((), sum(1 for _ in published), ())

    calls = _cards(sorted(published, key=_recency, reverse=True), viewer_id)
    withdrawn = sorted(
        (row for row in public if row.state == "withdrawn"), key=_recency, reverse=True
    )
    return Folded(calls, 0, tuple(map(_entry, withdrawn)))


def build(kind: str, rows: Sequence[Input], *, viewer_id: int, own_view_written: bool) -> Page:
    if (kind == "market" or kind.startswith("market:")) and not topic_keys.MARKET_TOPICS_ENABLED:
        raise topic_keys.TopicRefused("market_topics_disabled")
    if kind not in PAGE_KINDS:
        raise topic_keys.TopicRefused("not_a_topic_page")

    for row in rows:
        if row.kind == "reviewed":
            raise ValueError(str(row.id))

    folded = fold_calls(rows, viewer_id=viewer_id, own_view_written=own_view_written)
    timeline = [
        _entry(row)
        for row in rows
        if row.kind in ("note", "research")
        and row.label == "public"
        and row.state in ("published", "withdrawn")
    ]
    timeline.extend(folded.withdrawn)
    timeline.sort(key=lambda entry: (entry.committed_at, entry.input_id), reverse=True)
    return Page(kind, folded.calls, folded.hidden, tuple(timeline))

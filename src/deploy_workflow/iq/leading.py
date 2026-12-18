"""Select the leading public Recommendation on one topic."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from deploy_workflow.iq.direction import GRADE_DIRECTIONS, Direction


class RecommendationRow(Protocol):
    @property
    def id(self) -> int: ...

    @property
    def topic_id(self) -> int: ...

    @property
    def kind(self) -> str: ...

    @property
    def author_id(self) -> int: ...

    @property
    def grade(self) -> str | None: ...

    @property
    def state(self) -> str: ...

    @property
    def label(self) -> str: ...

    @property
    def committed_at(self) -> str: ...


@dataclass(frozen=True)
class Follower:
    row: RecommendationRow
    agrees: bool


@dataclass(frozen=True)
class Leading:
    leader: RecommendationRow
    others: tuple[Follower, ...]


def _instant(row: RecommendationRow) -> datetime:
    try:
        instant = datetime.fromisoformat(row.committed_at)
    except ValueError:
        raise ValueError(f"Recommendation row {row.id} has an unreadable committed_at") from None
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError(f"Recommendation row {row.id} has an unreadable committed_at")
    return instant


def _direction(row: RecommendationRow) -> Direction:
    grade = row.grade
    if grade is None or grade not in GRADE_DIRECTIONS:
        raise ValueError(f"Recommendation row {row.id} has an unknown grade")
    return GRADE_DIRECTIONS[grade]


def leading(rows: Iterable[RecommendationRow]) -> Leading | None:
    """Return the latest eligible recommendation and ordered comparisons from one topic."""
    candidates = [
        row
        for row in rows
        if row.kind == "recommendation" and row.state == "published" and row.label == "public"
    ]
    if not candidates:
        return None

    topics = {row.topic_id for row in candidates}
    if len(topics) != 1:
        row_ids = ", ".join(str(row.id) for row in candidates)
        raise ValueError(f"Recommendation rows span topics: {row_ids}")

    ordered = sorted(candidates, key=lambda row: (_instant(row), row.id), reverse=True)
    leader = ordered[0]
    leader_direction = _direction(leader)
    followers = tuple(Follower(row, _direction(row) == leader_direction) for row in ordered[1:])
    return Leading(leader, followers)

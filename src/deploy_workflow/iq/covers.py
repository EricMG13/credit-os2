"""Pure rules for naming a cover: who may set one, for whom, and for which issuers (S5-D8).

The rules decide only whether a request is allowed and which issuer keys it covers. Writing
the cover, and every read a cover makes, is `cover_store`'s.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from deploy_workflow.iq import values

_PROFILES = ("reader", "analyst", "admin")
COVER_ROLES = ("analyst", "admin")


@dataclass(frozen=True)
class Person:
    id: int
    profile_type: str
    disabled: bool


@dataclass(frozen=True)
class NewCover:
    owner_id: int
    cover_id: int
    topic_ids: tuple[int, ...]
    starts: datetime
    ends: datetime
    reason: str | None


@dataclass(frozen=True)
class Cover:
    id: int
    owner_id: int
    cover_id: int
    topic_ids: tuple[int, ...]
    issuer_keys: frozenset[str]
    starts: datetime
    ends: datetime
    set_by: int
    reason: str | None
    state: Literal["active", "ended"]
    rev: int
    ended_at: datetime | None


class CoverRefused(ValueError):
    """A request the rules refuse. It carries its code and no other text."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def _account_id(value: object, field: str) -> int:
    number = values.revision(value, field)
    if not 0 < number <= 2**63 - 1:
        raise values.InvalidValue(field)
    return number


def valid_person(person: object) -> Person:
    """Return the person, or refuse it as an unknown account."""
    if not isinstance(person, Person):
        raise values.InvalidValue("people")
    _account_id(person.id, "people")
    if type(person.profile_type) is not str or person.profile_type not in _PROFILES:
        raise values.InvalidValue("people")
    if not isinstance(person.disabled, bool):
        raise values.InvalidValue("people")
    return person


def can_cover(person: Person) -> bool:
    """Whether the account may act as a cover now: enabled, and an analyst or admin (D1420)."""
    valid_person(person)
    return not person.disabled and person.profile_type in COVER_ROLES


def valid_request(new: NewCover) -> tuple[datetime, datetime]:
    if not isinstance(new, NewCover):
        raise values.InvalidValue("cover")
    _account_id(new.owner_id, "owner_id")
    _account_id(new.cover_id, "cover_id")
    if not isinstance(new.topic_ids, tuple):
        raise values.InvalidValue("topic_ids")
    for topic in new.topic_ids:
        if values.revision(topic, "topic_ids") < 1:
            raise values.InvalidValue("topic_ids")
    if new.reason is not None and not isinstance(new.reason, str):
        raise values.InvalidValue("reason")
    return values.aware_utc(new.starts, "starts"), values.aware_utc(new.ends, "ends")


def _refuse_people(new: NewCover, actor: Person, owner: Person, cover: Person) -> None:
    if actor.disabled or actor.profile_type == "reader":
        raise CoverRefused("not_owner_or_admin")
    if actor.id != owner.id and actor.profile_type != "admin":
        raise CoverRefused("not_owner_or_admin")
    if owner.profile_type == "reader" or owner.disabled:
        raise CoverRefused("owner_role")
    if new.cover_id == new.owner_id:
        raise CoverRefused("self_cover")
    if cover.profile_type == "reader":
        raise CoverRefused("cover_role")
    if cover.disabled:
        raise CoverRefused("cover_disabled")


def _refuse_topics(
    new: NewCover, issuer_topics: Mapping[int, str], owner_topics: frozenset[int]
) -> frozenset[str]:
    if not new.topic_ids:
        raise CoverRefused("no_topics")
    if any(topic not in issuer_topics for topic in new.topic_ids):
        raise CoverRefused("not_issuer_topic")
    if any(topic not in owner_topics for topic in new.topic_ids):
        raise CoverRefused("not_own_topic")
    return frozenset(issuer_topics[topic] for topic in new.topic_ids)


def _refuse_window(
    new: NewCover, actor: Person, starts: datetime, ends: datetime, now: datetime
) -> None:
    if ends <= starts:
        raise CoverRefused("bad_window")
    if actor.profile_type != "admin" or actor.id == new.owner_id:
        return
    if starts > now:
        raise CoverRefused("admin_future_start")
    if new.reason is None or not new.reason.strip():
        raise CoverRefused("reason_required")


def check_cover(  # noqa: PLR0913 - plan Task 7 signature (seven arguments)
    new: NewCover,
    *,
    actor: Person,
    owner: Person,
    cover: Person,
    issuer_topics: Mapping[int, str],
    owner_topics: frozenset[int],
    now: datetime,
) -> frozenset[str]:
    """Return the issuer keys the cover would see, or raise the first refusal that applies.

    The checks run in the order of the plan's refusal table. A malformed argument is an
    `InvalidValue` and comes before any refusal.
    """
    starts, ends = valid_request(new)
    now = values.aware_utc(now, "now")
    for person in (actor, owner, cover):
        valid_person(person)
    if owner.id != new.owner_id or cover.id != new.cover_id:
        raise values.InvalidValue("people")
    if not isinstance(owner_topics, frozenset) or not isinstance(issuer_topics, Mapping):
        raise values.InvalidValue("topics")
    if any(not isinstance(key, str) or not key for key in issuer_topics.values()):
        raise values.InvalidValue("issuer_topics")
    _refuse_people(new, actor, owner, cover)
    keys = _refuse_topics(new, issuer_topics, owner_topics)
    _refuse_window(new, actor, starts, ends, now)
    return keys


def is_active(cover: Cover, now: datetime) -> bool:
    """A5: the cover is active and `now` lies in its half-open window."""
    now = values.aware_utc(now, "now")
    return cover.state == "active" and cover.starts <= now < cover.ends

"""Task 7 acceptance cases for the pure cover rules (C3 and the refusal order)."""

from datetime import UTC, datetime

import pytest

NOW = datetime(2026, 12, 16, 9, tzinfo=UTC)
ISSUERS = {10: "id:p", 11: "id:q", 12: "id:r"}
OWN_TOPICS = frozenset({10, 11, 30})


def at(day, hour=0, minute=0, second=0):
    return datetime(2026, 12, day, hour, minute, second, tzinfo=UTC)


@pytest.fixture
def covers():
    from deploy_workflow.iq import covers

    return covers


def person(covers, ident, kind="analyst", disabled=False):
    return covers.Person(ident, kind, disabled)


def request(covers, **given):
    """Build `check_cover`'s arguments: an owner's own request unless a field is overridden."""
    new = covers.NewCover(
        owner_id=1,
        cover_id=given.get("cover_id", 2),
        topic_ids=given.get("topic_ids", (10,)),
        starts=given.get("starts", at(17)),
        ends=given.get("ends", at(20)),
        reason=given.get("reason"),
    )
    return new, {
        "actor": given.get("actor", person(covers, 1)),
        "owner": given.get("owner", person(covers, 1)),
        "cover": given.get("cover", person(covers, 2)),
        "issuer_topics": given.get("issuer_topics", ISSUERS),
        "owner_topics": given.get("owner_topics", OWN_TOPICS),
        "now": given.get("now", NOW),
    }


def refusal(covers, **given):
    new, people = request(covers, **given)
    with pytest.raises(covers.CoverRefused) as refused:
        covers.check_cover(new, **people)
    return refused.value


def test_c3_refusals(covers):
    admin = person(covers, 4, "admin")
    cases = {
        "not_owner_or_admin": {"actor": person(covers, 5)},
        "owner_role": {"actor": admin, "owner": person(covers, 1, "reader"), "reason": "away"},
        "self_cover": {"cover_id": 1, "cover": person(covers, 1)},
        "cover_role": {"cover": person(covers, 2, "reader")},
        "cover_disabled": {"cover": person(covers, 2, disabled=True)},
        "no_topics": {"topic_ids": ()},
        "not_issuer_topic": {"topic_ids": (30,)},
        "not_own_topic": {"topic_ids": (12,)},
        "bad_window": {"starts": at(20), "ends": at(20)},
        "admin_future_start": {"actor": admin, "reason": "away"},
        "reason_required": {"actor": admin, "starts": at(15)},
    }
    assert len(cases) == 11
    for code, given in cases.items():
        error = refusal(covers, **given)
        assert error.code == code
        assert str(error) == code
        assert error.__context__ is None


def test_refusal_order(covers):
    case = {
        "actor": person(covers, 5, "reader", True),
        "owner": person(covers, 1, "reader", True),
        "cover_id": 1,
        "cover": person(covers, 1, "reader", True),
        "topic_ids": (),
        "starts": at(20),
        "ends": at(19),
        "reason": None,
        "owner_topics": frozenset({10}),
    }
    steps = (
        ("not_owner_or_admin", {"actor": person(covers, 4, "admin")}),
        ("owner_role", {"owner": person(covers, 1)}),
        ("self_cover", {"cover_id": 2, "cover": person(covers, 2, "reader", True)}),
        ("cover_role", {"cover": person(covers, 2, "analyst", True)}),
        ("cover_disabled", {"cover": person(covers, 2)}),
        ("no_topics", {"topic_ids": (30,)}),
        ("not_issuer_topic", {"topic_ids": (12,)}),
        ("not_own_topic", {"topic_ids": (10,)}),
        ("bad_window", {"ends": at(22)}),
        ("admin_future_start", {"starts": at(15)}),
        ("reason_required", {"reason": "away"}),
    )
    for code, fix in steps:
        assert refusal(covers, **case).code == code
        case.update(fix)
    new, people = request(covers, **case)
    assert covers.check_cover(new, **people) == frozenset({"id:p"})


def test_reader_owner_is_refused(covers):
    admin = person(covers, 4, "admin")
    reader = person(covers, 1, "reader")
    assert refusal(covers, actor=admin, owner=reader, reason="away").code == "owner_role"
    assert refusal(covers, actor=reader, owner=reader).code == "not_owner_or_admin"
    disabled = person(covers, 1, disabled=True)
    assert refusal(covers, actor=admin, owner=disabled, reason="away").code == "owner_role"


def test_disabled_actor_is_refused(covers):
    assert refusal(covers, actor=person(covers, 1, disabled=True)).code == "not_owner_or_admin"
    disabled_admin = person(covers, 4, "admin", True)
    given = {"actor": disabled_admin, "starts": at(15), "reason": "away"}
    assert refusal(covers, **given).code == "not_owner_or_admin"
    assert refusal(covers, actor=person(covers, 3)).code == "not_owner_or_admin"


def test_admin_set_cover_needs_a_past_start_and_a_reason(covers):
    admin = person(covers, 4, "admin")
    assert refusal(covers, actor=admin, reason="away").code == "admin_future_start"
    assert refusal(covers, actor=admin, starts=at(15)).code == "reason_required"
    assert refusal(covers, actor=admin, starts=at(15), reason=None).code == "reason_required"
    new, people = request(covers, actor=admin, starts=NOW, reason="away")
    assert covers.check_cover(new, **people) == frozenset({"id:p"})
    new, people = request(covers, topic_ids=(11, 10, 11))
    assert new.starts > NOW and new.reason is None
    assert covers.check_cover(new, **people) == frozenset({"id:p", "id:q"})


def test_check_cover_refuses_malformed_arguments_with_invalid_value(covers):
    from deploy_workflow.iq.values import InvalidValue

    for given in (
        {"starts": datetime(2026, 12, 17)},
        {"now": datetime(2026, 12, 16, 9)},
        {"topic_ids": [10]},
        {"topic_ids": (True,)},
        {"reason": 5},
    ):
        new, people = request(covers, **given)
        with pytest.raises(InvalidValue):
            covers.check_cover(new, **people)
    new, people = request(covers, cover=person(covers, 9))
    with pytest.raises(InvalidValue) as unknown:
        covers.check_cover(new, **people)
    assert unknown.value.field == "people"


def test_is_active_is_half_open_and_needs_state_active(covers):
    cover = covers.Cover(
        1, 1, 2, (10,), frozenset({"id:p"}), at(14), at(21), 1, None, "active", 1, None
    )
    assert not covers.is_active(cover, at(13, 23, 59, 59))
    assert covers.is_active(cover, at(14))
    assert covers.is_active(cover, at(20, 23, 59, 59))
    assert not covers.is_active(cover, at(21))
    ended = covers.Cover(
        1, 1, 2, (10,), frozenset({"id:p"}), at(14), at(21), 1, None, "ended", 2, at(18)
    )
    assert not covers.is_active(ended, at(16))
    from deploy_workflow.iq.values import InvalidValue

    with pytest.raises(InvalidValue):
        covers.is_active(cover, datetime(2026, 12, 16))


def test_issuer_topic_values_are_validated_before_any_refusal(covers):
    from deploy_workflow.iq.values import InvalidValue

    reader = person(covers, 1, "reader")
    for bad in ({10: 5}, {10: ""}):
        new, people = request(covers, actor=reader, issuer_topics=bad)
        with pytest.raises(InvalidValue) as malformed:
            covers.check_cover(new, **people)
        assert malformed.value.field == "issuer_topics"


def test_can_cover_is_enabled_and_not_a_reader(covers):
    from deploy_workflow.iq.values import InvalidValue

    assert covers.COVER_ROLES == ("analyst", "admin")
    assert covers.can_cover(person(covers, 2, "analyst")) is True
    assert covers.can_cover(person(covers, 2, "admin")) is True
    assert covers.can_cover(person(covers, 2, "reader")) is False
    assert covers.can_cover(person(covers, 2, "analyst", disabled=True)) is False
    assert covers.can_cover(person(covers, 2, "admin", disabled=True)) is False
    for malformed in (
        object(),
        None,
        person(covers, 2, "owner"),
        covers.Person(True, "analyst", False),
    ):
        with pytest.raises(InvalidValue) as refused:
            covers.can_cover(malformed)
        assert refused.value.field == "people"

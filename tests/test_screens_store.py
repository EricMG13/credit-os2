"""R17a: the saved-screen store and its validation (brief item 1). Expected values by hand."""

from __future__ import annotations

import copy
import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts import screens
from deploy_workflow.accounts.screens import Forbidden, Missing, ScreenError, Store

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
GOOD: dict[str, Any] = {
    "name": "BB tech",
    "shared": False,
    "view": "grid",
    "periodGroup": "FY/2024-Q3",
    "columns": ["cp-1/coverage-data/net-leverage"],
    "sort": {"field": "cp-1/coverage-data/net-leverage", "dir": "asc"},
    "filters": {
        "rating": {"basis": "composite", "values": ["BB", "NR"]},
        "sector": ["Technology"],
        "tenor": ["3 to 5 years"],
        "ranges": {"dm": {"min": "300", "max": None}},
        "trend": {"field": "cp-1/coverage-data/net-leverage", "span": "YoY", "word": "worse"},
        "pathway": [],
        "state": [],
        "news7d": False,
    },
    "notify": {
        "membership": True,
        "levels": [{"field": "cp-1/coverage-data/interest-cover", "op": "below", "level": "2.00"}],
        "news": False,
    },
}


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path)


def _create(store: Store, account: int, *, admin: bool = False, **more: Any) -> dict[str, Any]:
    return store.create(account, admin=admin, record={**copy.deepcopy(GOOD), **more}, now=NOW)


def test_a_screen_round_trips_with_the_record_shape(store: Store) -> None:
    made = _create(store, 1)
    assert set(made) == {
        "id", "name", "owner", "shared", "deskDefault", "view", "periodGroup",
        "columns", "sort", "filters", "notify",
    }  # fmt: skip
    assert (made["owner"], made["shared"], made["deskDefault"]) == (1, False, False)
    assert made["filters"]["ranges"] == {"dm": {"min": "300", "max": None}}
    assert store.listing(1) == [made]


def test_the_file_is_private_to_the_owner(store: Store, tmp_path: Path) -> None:
    _create(store, 1)
    assert stat.S_IMODE((tmp_path / "screens.db").stat().st_mode) == 0o600


@pytest.mark.parametrize(
    "bad",
    [
        {"extra": 1},
        {"view": "pie"},
        {"name": ""},
        {"name": "x" * 81},
        {"columns": "a"},
        {"shared": "yes"},
        {"sort": {"field": "a", "dir": "up"}},
        {"filters": {"nope": 1}},
        {"filters": {"ranges": {"dm": {"min": "1e3", "max": None}}}},
        {"filters": {"ranges": {"dm": {"min": 3, "max": None}}}},
        {"filters": {"ranges": {"dm": {"min": "5", "max": "4"}}}},
        {"filters": {"ranges": {"dm": {"min": "1"}}}},
        {"filters": {"ranges": {"dm": {"min": "1", "max": None, "units": "US$m"}}}},
        {"filters": {"ranges": {"dm": {"min": "1", "max": None, "unit": 5}}}},
        {"filters": {"ranges": {"dm": {"min": "1", "max": None, "unit": ""}}}},
        {"filters": {"ranges": {"dm": {"min": "1", "max": None, "unit": "US$m"}}}},
        {"filters": {"ranges": {"spread": {"min": "1", "max": None, "unit": "bps"}}}},
        {"filters": {"ranges": {"yield": {"min": "1", "max": None, "unit": "%"}}}},
        {"filters": {"tenor": ["soon"]}},
        {"filters": {"rating": {"basis": "dbrs", "values": []}}},
        {"filters": {"trend": {"field": "a", "span": "MoM", "word": "better"}}},
        {"notify": {"levels": [{"field": "a", "op": "near", "level": "1"}]}},
        {"notify": {"levels": [{"field": "a", "op": "above", "level": "1.0.0"}]}},
        {"notify": {"membership": 1}},
    ],
)
def test_unknown_keys_and_malformed_values_are_refused_not_dropped(store: Store, bad: dict) -> None:
    with pytest.raises(ScreenError):
        _create(store, 1, **bad)
    assert store.listing(1) == []


def test_unknown_key_nested_in_a_level_is_refused(store: Store) -> None:
    levels = [{"field": "a", "op": "above", "level": "1", "extra": 1}]
    with pytest.raises(ScreenError):
        _create(store, 1, notify={"levels": levels})


def test_personal_screens_are_invisible_to_other_accounts(store: Store) -> None:
    mine = _create(store, 1)
    assert store.listing(2) == []
    with pytest.raises(Missing):
        store.update(2, admin=False, screen_id=mine["id"], record=GOOD, now=NOW)
    with pytest.raises(Missing):
        store.delete(2, mine["id"])
    assert store.listing(1) == [mine]


def test_a_shared_screen_is_listed_to_others_but_read_only(store: Store) -> None:
    shared = _create(store, 1, shared=True)
    assert [s["id"] for s in store.listing(2)] == [shared["id"]]
    with pytest.raises(Forbidden):
        store.update(2, admin=False, screen_id=shared["id"], record={**GOOD, "name": "x"}, now=NOW)
    with pytest.raises(Forbidden):
        store.delete(2, shared["id"])
    assert store.listing(1)[0]["name"] == "BB tech"


def test_only_an_admin_sets_a_desk_default_and_only_on_a_shared_screen(store: Store) -> None:
    with pytest.raises(Forbidden):
        _create(store, 1, shared=True, deskDefault=True)
    with pytest.raises(ScreenError):
        _create(store, 9, admin=True, shared=False, deskDefault=True)
    shared = _create(store, 1, shared=True)
    with pytest.raises(Forbidden):  # the owner, not an admin
        store.update(
            1,
            admin=False,
            screen_id=shared["id"],
            record={**GOOD, "shared": True, "deskDefault": True},
            now=NOW,
        )
    # An admin who is not the owner may mark it, changing nothing else.
    marked = store.update(
        9,
        admin=True,
        screen_id=shared["id"],
        record={**GOOD, "shared": True, "deskDefault": True},
        now=NOW,
    )
    assert marked["deskDefault"] is True and marked["owner"] == 1
    with pytest.raises(Forbidden):
        store.update(
            9,
            admin=True,
            screen_id=shared["id"],
            record={**GOOD, "name": "renamed", "shared": True, "deskDefault": True},
            now=NOW,
        )
    # Unsharing clears the mark.
    back = store.update(
        1, admin=False, screen_id=shared["id"], record={**GOOD, "shared": False}, now=NOW
    )
    assert (back["shared"], back["deskDefault"]) == (False, False)


def test_an_account_keeps_at_most_fifty_screens(store: Store) -> None:
    for _ in range(screens.MAX_SCREENS):
        _create(store, 1)
    with pytest.raises(ScreenError):
        _create(store, 1)
    _create(store, 2)


def test_delete_removes_the_screen(store: Store) -> None:
    mine = _create(store, 1)
    store.delete(1, mine["id"])
    assert store.listing(1) == []
    with pytest.raises(Missing):
        store.delete(1, mine["id"])


def test_notifications_are_per_account_and_mark_read_only_touches_the_callers(store: Store) -> None:
    one = _create(store, 1, notify={"membership": True})
    two = _create(store, 2, notify={"membership": True})
    note = {"kind": "entered", "issuer": "k", "issuerName": "K Corp", "message": "m"}
    for item in (one, two):
        found = next(e for e in store.to_evaluate() if e["screen"]["id"] == item["id"])
        assert store.record_evaluation(item["id"], found["revision"], {"members": []}, [note], NOW)
    mine = store.notifications(1)
    assert [n["screenName"] for n in mine] == ["BB tech"] and len(mine) == 1 and not mine[0]["read"]
    theirs = store.notifications(2)
    assert store.mark_read(1, [theirs[0]["id"]]) == 0  # another account's id changes nothing
    assert store.notifications(2)[0]["read"] is False
    assert store.mark_read(1, None) == 1
    assert store.notifications(1)[0]["read"] is True


def test_an_edit_voids_the_baseline_and_a_stale_evaluation_stores_nothing(store: Store) -> None:
    made = _create(store, 1, notify={"membership": True})
    found = store.to_evaluate()[0]
    store.update(
        1,
        admin=False,
        screen_id=made["id"],
        record={**GOOD, "notify": {"membership": True}, "name": "b"},
        now=NOW,
    )
    note = {"kind": "left", "issuer": "k", "issuerName": "K", "message": "m"}
    assert (
        store.record_evaluation(made["id"], found["revision"], {"members": ["k"]}, [note], NOW)
        is False
    )
    assert store.notifications(1) == []
    assert store.to_evaluate()[0]["baseline"] is None


def test_screens_without_a_notification_switch_are_not_evaluated(store: Store) -> None:
    _create(store, 1, notify={})
    assert store.to_evaluate() == []


def test_two_evaluators_of_one_baseline_store_its_change_once(tmp_path: Path) -> None:
    """L2: two processes share one screens.db and both read the same baseline; the second to record
    the move finds the stored baseline is not the one it evaluated against and stores nothing."""
    one, two = Store(tmp_path), Store(tmp_path)
    made = _create(one, 1, notify={"membership": True})
    first = one.to_evaluate()[0]
    assert one.record_evaluation(made["id"], first["revision"], {"members": ["a"]}, [], NOW)
    read_one, read_two = one.to_evaluate()[0], two.to_evaluate()[0]
    assert read_one["baseline"] == read_two["baseline"] == {"members": ["a"]}
    note = {"kind": "left", "issuer": "a", "issuerName": "Alpha", "message": "Alpha left"}
    rev = read_one["revision"]
    assert one.record_evaluation(made["id"], rev, {"members": []}, [note], NOW) is True
    assert two.record_evaluation(made["id"], rev, {"members": []}, [note], NOW) is False
    assert [n["message"] for n in one.notifications(1)] == ["Alpha left"]
    # The next read sees the new baseline, and recording against it works again.
    again = two.to_evaluate()[0]
    assert again["baseline"] == {"members": []}
    assert two.record_evaluation(made["id"], rev, {"members": ["a"]}, [], NOW) is True


def test_a_range_may_carry_a_unit_and_is_returned_with_it(store: Store) -> None:
    """R17-27: `{min, max, unit}`; a range without one comes back without the key."""
    ranges = {
        "cp-1/coverage-data/revenue": {"min": "500", "max": None, "unit": "US$m"},
        "dm": {"min": "300", "max": None},
    }
    made = _create(store, 1, filters={**GOOD["filters"], "ranges": ranges})
    assert made["filters"]["ranges"] == ranges
    assert store.listing(1)[0]["filters"]["ranges"] == ranges

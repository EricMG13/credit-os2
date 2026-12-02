"""S6-C9s own tests: one per rule of phase-c-plan section 3.9 that the answer key
(`test_screens_sector_levels_answer_key.py`) does not pin directly. Expected values are written by
hand."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.accounts.screens import MarketMarks
from react_frontend import screens

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
COMMS = "Communications"
FILTERS: dict[str, Any] = {
    "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
    "pathway": [], "state": [], "news7d": False, "sectorL1": [], "sectorL2": [],
}  # fmt: skip


def _entry(l1: str, l2: str | None) -> dict[str, Any]:
    return {"l1": l1, "l2": l2, "l3": None, "subGroup": None, "source": "x", "reason": None}


def _reply(sectors: dict[str, Any], matched: list[str], keys: str = "abc") -> dict[str, Any]:
    return {
        "issuers": [
            {"key": k, "name": k.upper(), "sector": "Industrials", "runs": [{}]} for k in keys
        ],
        "fields": [], "facts": [], "periodGroups": {"groups": [], "opens": None},
        "market": {
            "readAt": "2026-12-01T08:00:00+00:00", "instruments": [], "issuers": {},
            "sectors": sectors, "matched": matched,
        },
    }  # fmt: skip


def _screen(**filters: Any) -> dict[str, Any]:
    return {
        "id": "s", "name": "S", "periodGroup": None, "filters": {**FILTERS, **filters},
        "notify": {"membership": True, "levels": [], "news": False},
    }  # fmt: skip


def _base(*members: str, left_pending: list[str] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "at": "2026-12-01T07:00:00+00:00", "group": None, "members": sorted(members),
        "names": {k: k.upper() for k in members}, "values": {}, "stories": {}, "feed": "rv-book",
    }  # fmt: skip
    if left_pending is not None:
        out["left_pending"] = left_pending
    return out


def test_validator_names_both_keys_and_defaults_them_rule_validator() -> None:
    body = {
        "name": "S", "view": "grid", "columns": ["a"], "sort": None, "shared": False,
        "filters": {"sectorL2": ["Media"]}, "notify": {"membership": False},
    }  # fmt: skip
    got = store_mod.validate(body)["filters"]
    assert (got["sectorL1"], got["sectorL2"]) == ([], ["Media"])


def test_rule_1_a_record_without_either_key_filters_nothing() -> None:
    old = {k: v for k, v in FILTERS.items() if not k.startswith("sectorL")}
    screen = {**_screen(), "filters": old}
    assert screens.members(screen, _reply({}, []), None) == {"a", "b", "c"}


def test_rule_2_3_4_levels_fold_case_and_both_must_hold_null_l2_is_in_no_list() -> None:
    sectors = {
        "a": _entry(COMMS, "Media"), "b": _entry(COMMS, None), "c": _entry("Energy", "Media"),
    }  # fmt: skip
    reply = _reply(sectors, ["a", "b", "c"])
    assert screens.members(_screen(sectorL1=["communications"]), reply, None) == {"a", "b"}
    assert screens.members(_screen(sectorL2=["MEDIA"]), reply, None) == {"a", "c"}
    both = _screen(sectorL1=[COMMS], sectorL2=["media"])
    assert screens.members(both, reply, None) == {"a"}


def test_rule_4_the_run_sector_filter_is_independent_of_the_levels() -> None:
    reply = _reply({"a": _entry(COMMS, "Media")}, ["a"], "ab")
    reply["issuers"][0]["sector"] = "Telecoms"
    screen = _screen(sector=["Industrials"], sectorL1=[COMMS])
    assert screens.members(screen, reply, None) == set()  # a: run sector fails; b: no entry


def test_rule_5_no_read_keeps_no_one_and_unmatched_entries_still_count() -> None:
    reply = _reply({"a": _entry(COMMS, "Media")}, [])  # a is not matched
    assert screens.members(_screen(sectorL1=[COMMS]), reply, None) == {"a"}
    reply["market"]["readAt"] = None
    assert screens.members(_screen(sectorL1=[COMMS]), reply, None) == set()


def test_rule_6_either_list_makes_the_screen_need_the_market() -> None:
    assert screens._needs_market(_screen(sectorL1=["x"])["filters"])
    assert screens._needs_market(_screen(sectorL2=["x"])["filters"])
    assert not screens._needs_market(_screen()["filters"])


def test_rule_8_known_is_the_intersection_over_the_inputs_applied() -> None:
    reply = _reply({"a": _entry(COMMS, "Media"), "b": _entry(COMMS, "Media")}, ["b", "c"])
    names = {k: k.upper() for k in "abc"}
    only = screens._known_now(names, _screen(sectorL1=[COMMS])["filters"], reply)
    assert only == {"a", "b"}  # entry, matched or not
    both = screens._known_now(
        names, _screen(sectorL1=[COMMS], tenor=["3 to 5 years"])["filters"], reply
    )
    assert both == {"b"}  # also matched
    plain = screens._known_now(names, _screen(tenor=["3 to 5 years"])["filters"], reply)
    assert plain == {"b", "c"}  # today's rule, no sector list


def test_rule_8_a_held_member_with_an_entry_is_rechecked_against_its_levels() -> None:
    # d has an entry in Energy, is not matched: its tenor is unknown, its level is known and fails.
    reply = _reply({"d": _entry("Energy", None), "e": _entry(COMMS, None)}, [], "de")
    screen = _screen(sectorL1=[COMMS], tenor=["3 to 5 years"])
    marks = MarketMarks(pending=frozenset(), matched=frozenset())
    got = screens.evaluate(screen, reply, None, _base("d", "e"), NOW, marks)
    assert got is not None
    assert got[0]["members"] == ["e"]  # d left on its known level; e keeps


def test_rule_8_a_held_member_without_an_entry_is_not_rechecked_on_levels() -> None:
    reply = _reply({}, [], "d")
    screen = _screen(sectorL1=[COMMS], tenor=["3 to 5 years"])
    marks = MarketMarks(pending=frozenset(), matched=frozenset())
    got = screens.evaluate(screen, reply, None, _base("d"), NOW, marks)
    assert got is not None and got[0]["members"] == ["d"] and got[1] == []


def test_rule_9_a_sector_only_screen_takes_no_silent_read_and_records_no_left_pending() -> None:
    reply = _reply({"a": _entry(COMMS, None)}, ["a"], "a")
    marks = MarketMarks(pending=frozenset({"a"}), matched=frozenset())
    got = screens.evaluate(_screen(sectorL1=[COMMS]), reply, None, _base(), NOW, marks)
    assert got is not None
    state, notes = got
    assert [n["message"] for n in notes] == ["A entered S"]  # not silent
    assert "left_pending" not in state


def test_rule_9_a_sector_list_with_a_tenor_keeps_the_silent_first_read() -> None:
    reply = _reply({"a": _entry(COMMS, None)}, ["a"], "a")
    reply["market"]["instruments"] = [{"issuer": "a", "tenor": "3 to 5 years"}]
    marks = MarketMarks(pending=frozenset({"a"}), matched=frozenset())
    screen = _screen(sectorL1=[COMMS], tenor=["3 to 5 years"])
    got = screens.evaluate(screen, reply, None, _base(), NOW, marks)
    assert got is not None and got[1] == [] and got[0]["left_pending"] == []


def test_item_9_a_spread_range_makes_no_issuer_known_so_members_are_kept() -> None:
    reply = _reply({"a": _entry(COMMS, None)}, ["a"], "a")
    filters = _screen(ranges={"spread": {"min": "1", "max": None}})["filters"]
    assert screens._known_now({"a": "A"}, filters, reply) == set()

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts import screens, screens_v2

NOW = datetime(2026, 12, 5, tzinfo=UTC)
LEGACY: dict[str, Any] = {"name": "Saved", "view": "grid", "columns": []}
LEAF = {"op": "eq", "field": "rating.rank", "value": 2**53 - 1}
FLAG = {"op": "eq", "field": "completeness.signal_7d", "value": True}
DEPTH_4 = {"op": "not", "child": {"op": "not", "child": {"op": "not", "child": LEAF}}}


@pytest.mark.parametrize(
    "node",
    [
        {"op": "and", "children": [LEAF] * 33},
        {"op": "not", "child": DEPTH_4},
        *(LEAF | {"value": value} for value in (2**53, -(2**53), True, 1.0)),
        FLAG | {"value": 1},
        LEAF | {"includeMissing": 0},
        {"op": "between", "field": "rv.mid_3y_dm", "min": True, "max": None},
        pytest.param(None, id="private-desk-default"),
    ],
)
def test_v2_validation(node: dict[str, Any] | None) -> None:
    payload = screens_v2.migrate_v1_to_v2(screens.validate(LEGACY))
    for valid in (
        FLAG | {"includeMissing": False},
        DEPTH_4,
        {"op": "and", "children": [LEAF] * 32},
    ):
        assert screens_v2.validate_v2(payload | {"filter": valid})["filter"] == valid
    invalid = {"deskDefault": True} if node is None else {"filter": node}
    with pytest.raises(screens.ScreenError):
        screens_v2.validate_v2(payload | invalid)


def test_legacy_round_trip() -> None:
    columns = ["fact:cp-1/coverage-data/net-leverage", "dm", "mkt:dm", "mkt:spread", "fact:a", "a"]
    rating = {"basis": "sp", "values": []}
    original = screens.validate(LEGACY | {"columns": columns, "filters": {"rating": rating}})
    migrated = screens_v2.migrate_v1_to_v2(original)
    assert migrated["filter"]["children"] == [{"field": "rating.sp", "op": "in", "values": []}]
    assert screens_v2.project_v1(screens_v2.validate_v2(migrated)) == original


def test_shared_v2_admin_and_explicit_baseline_cas(tmp_path: Path) -> None:
    owner, other = screens.Store(tmp_path), screens.Store(tmp_path)
    body = screens.validate(LEGACY | {"shared": True, "notify": {"membership": True}})
    key = owner.create(1, admin=False, record=body, now=NOW)["id"]
    edit = partial(owner.update, screen_id=key, now=NOW, schema=2, expected_revision=1)
    visible = other.get(2, key, schema=2)
    assert "notify" not in visible
    with pytest.raises(screens.Forbidden):
        edit(2, admin=True, record=visible | {"notify": body["notify"]})
    marked = edit(2, admin=True, record=visible | {"deskDefault": True})
    assert marked["deskDefault"] is True and marked["revision"] == 2  # a desk change is a revision
    assert not owner.record_evaluation(key, True, {}, [], NOW)
    assert owner.record_evaluation(key, 2, {"members": ["a"]}, [], NOW, expected_baseline=None)
    for _ in range(2):
        assert not other.record_evaluation(key, 2, {}, [], NOW, expected_baseline=None)
    assert owner.to_evaluate()[0]["baseline"] == {"members": ["a"]}
    with pytest.raises(screens.RevisionConflict):  # the read before the desk change is stale
        edit(1, admin=False, record=owner.get(1, key, schema=2) | {"name": "Changed"})
    edit(
        1, admin=False, record=owner.get(1, key, schema=2) | {"name": "Changed"},
        expected_revision=2,
    )  # fmt: skip
    evaluated, _ = owner.evaluation_inputs()
    expected = body | {"id": key, "owner": 1, "name": "Changed", "deskDefault": True}
    assert evaluated == [{"screen": expected, "revision": 3, "baseline": None}]


def test_legacy_projection_budget(tmp_path: Path) -> None:
    store = screens.Store(tmp_path)
    ranges = {f"field-{i}": {"min": "4", "max": None} for i in range(30)}
    filters = {"ranges": ranges, "state": ["Delivered"], "sector": ["Telecom"], "pathway": ["Full"]}
    legacy = store.create(1, admin=False, record=LEGACY | {"filters": filters}, now=NOW)
    key = legacy["id"]
    limit = "legacy screen exceeds the 32-predicate v2 limit"
    with pytest.raises(screens.ScreenError, match=limit):
        store.get(1, key, schema=2)
    assert store.listing(1) == [legacy] and store.listing_v1_with_omitted(1) == ([legacy], 0)
    assert store.get(1, key) == legacy
    renamed = legacy | {"name": "Renamed"}
    assert store.update(1, admin=False, screen_id=key, record=renamed, now=NOW) == renamed
    fits = LEGACY | {"filters": filters | {"state": []}}
    boundary = store.create(1, admin=False, record=fits, now=NOW)
    assert store.listing_v2(1) == [store.get(1, boundary["id"], schema=2)]


def test_typed_equality_for_stored_integer_flag(tmp_path: Path) -> None:
    store = screens.Store(tmp_path)
    body = screens_v2.migrate_v1_to_v2(screens.validate(LEGACY | {"shared": True}))
    body["filter"] = FLAG
    made = store.create(1, admin=False, record=body, now=NOW, schema=2)
    with sqlite3.connect(tmp_path / screens.FILE) as db:
        db.execute("UPDATE screens SET record = json_set(record, '$.filter.value', 1)")
    edit = partial(store.update, screen_id=made["id"], now=NOW, schema=2, expected_revision=1)
    with pytest.raises(screens.Forbidden):
        edit(2, admin=True, record=store.get(2, made["id"], schema=2) | {"filter": body["filter"]})
    assert edit(1, admin=False, record=made)["filter"]["value"] is True


@pytest.mark.parametrize("schema", [None, True])
def test_invalid_schema_at_entry(tmp_path: Path, schema: Any) -> None:
    store = screens.Store(tmp_path)
    args = {"admin": False, "record": LEGACY, "now": NOW, "schema": schema}
    for call in (
        partial(store.get, 1, "missing", schema=schema),
        partial(store.create, 1, **args),
        partial(store.update, 1, screen_id="missing", **args),
    ):
        with pytest.raises(screens.ScreenError, match="schema must be 1 or 2"):
            call()


def test_evaluator_skips_v2_only_screen_once_and_still_evaluates_v1(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A v2-only record has no v1 `filters`; the evaluator leaves it alone (no failure, baseline
    untouched, one log line per screen id) while the v1 screens beside it are evaluated."""
    from react_frontend import screens as evaluator

    store = screens.Store(tmp_path)
    v1 = store.create(
        1,
        admin=False,
        now=NOW,
        record=screens.validate(LEGACY | {"notify": {"membership": True}}),
    )
    v2 = store.create(
        1,
        admin=False,
        now=NOW,
        schema=2,
        record={
            "schemaVersion": 2,
            "name": "Credit risk",
            "shared": False,
            "deskDefault": False,
            "lens": "credit_risk",
            "subView": "trends",
            "scope": {"kind": "all"},
            "recommendationReference": {"kind": "none"},
            "period": {"mode": "group", "groupId": "FY/2024-Q4"},
            "columns": [],
            "sort": [],
            "filter": {"field": "run.state", "op": "in", "values": ["Delivered"]},
            "instrumentMatchMode": "same_tranche",
            "notify": {"membership": False, "levels": [], "news": True},
        },
    )
    assert store.record_evaluation(v2["id"], 1, {"members": ["a"]}, [], NOW)
    reply = {"issuers": [], "fields": [], "facts": [], "periodGroups": {"groups": [], "opens": ""}}
    streaks: dict[str, Any] = {}
    skips: dict[str, str] = {}
    caplog.set_level("INFO", logger=evaluator.__name__)
    for _ in range(2):
        _, failed = evaluator._evaluate_pass(store, reply, {}, NOW, False, streaks, skips)
        assert not failed
    ours = [r for r in caplog.records if v2["id"] in r.getMessage()]
    assert len(ours) == 1 and ours[0].levelname in ("INFO", "WARNING")
    assert "v2" in ours[0].getMessage()
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    by_id = {i["screen"]["id"]: i for i in store.to_evaluate()}
    assert by_id[v2["id"]]["baseline"] == {"members": ["a"]}
    assert by_id[v1["id"]]["baseline"] is not None  # the v1 screen was evaluated


# --- T2: period ids ------------------------------------------------------------------------------


def _group(group_id: object) -> dict[str, Any]:
    payload = screens_v2.migrate_v1_to_v2(screens.validate(LEGACY))
    return payload | {"period": {"mode": "group", "groupId": group_id}}


@pytest.mark.parametrize(
    ("sent", "stored"),
    [
        ("FQ:2026-Q3", "Q/2026-Q3"),
        ("Q/2026-Q3", "Q/2026-Q3"),
        ("FY:2024-Q4", "FY/2024-Q4"),
        ("LTM/2025-Q1", "LTM/2025-Q1"),
        ("9M:2025-Q3", "9M/2025-Q3"),
    ],
)
def test_validate_v2_stores_a_group_period_as_the_stored_id(sent: str, stored: str) -> None:
    assert screens_v2.validate_v2(_group(sent))["period"] == {"mode": "group", "groupId": stored}


@pytest.mark.parametrize("bad", ["FY2025", "Q:2026-Q3", "FQ/2026-Q3", "YTD/2026-Q3", "", 7])
def test_validate_v2_refuses_a_group_period_in_neither_grammar(bad: object) -> None:
    with pytest.raises(screens.ScreenError):
        screens_v2.validate_v2(_group(bad))


def test_a_stored_v1_free_text_period_group_is_still_listed_as_written() -> None:
    v1 = screens.validate(LEGACY | {"periodGroup": "FY2025"})
    v2 = screens_v2.migrate_v1_to_v2(v1)
    assert v2["period"] == {"mode": "group", "groupId": "FY2025"}
    stored = v2 | {"id": "s1", "owner": 1, "revision": 1}
    assert screens_v2.project_v1(stored)["periodGroup"] == "FY2025"
    assert (
        screens_v2.project_v2(v1 | {"id": "s1", "owner": 1, "revision": 1})["period"]
        == v2["period"]
    )


@pytest.mark.parametrize("version", [1, 2])
def test_an_existing_free_text_period_survives_saving_a_new_name(
    tmp_path: Path, version: int
) -> None:
    store = screens.Store(tmp_path)
    if version == 1:
        made = store.create(1, admin=False, record=LEGACY | {"periodGroup": "FY2025"}, now=NOW)
    else:
        made = store.create(1, admin=False, record=_group("FY/2025-Q4"), now=NOW, schema=2)
        with closing(sqlite3.connect(tmp_path / screens.FILE)) as db, db:
            (saved,) = db.execute(
                "SELECT record FROM screens WHERE id = ?", (made["id"],)
            ).fetchone()
            record = json.loads(saved)
            record["period"]["groupId"] = "FY2025"  # A record stored before group-id validation.
            db.execute(
                "UPDATE screens SET record = ? WHERE id = ?", (json.dumps(record), made["id"])
            )

    existing = store.get(1, made["id"], schema=2)
    edit = partial(
        store.update,
        1,
        admin=False,
        screen_id=made["id"],
        now=NOW,
        schema=2,
        expected_revision=existing["revision"],
    )
    with pytest.raises(screens.ScreenError, match="a group period id must be like"):
        edit(record=existing | {"period": {"mode": "group", "groupId": "FY2026"}})
    edited = edit(record=existing | {"name": "Renamed"})
    assert edited["name"] == "Renamed" and edited["revision"] == existing["revision"] + 1
    assert edited["period"] == {"mode": "group", "groupId": "FY2025"}


def test_v2_put_reports_a_non_numeric_coverage_level_field(tmp_path: Path) -> None:
    from test_screens_v2_put_answer_key import OWNER, _put

    from deploy_workflow import http_base

    store = screens.Store(tmp_path)
    made = store.create(OWNER.id, admin=False, record=LEGACY, now=NOW)
    existing = store.get(OWNER.id, made["id"], schema=2)
    body = existing | {"notify": {"levels": [{"field": "rv.oas", "op": "above", "level": "300"}]}}
    with pytest.raises(http_base.Reply) as refused:
        _put(store, OWNER, made["id"], body)
    assert (refused.value.status, refused.value.body) == (
        400,
        {"error": "invalid_screen", "message": "a level takes a numeric Coverage data field id"},
    )
    assert store.get(OWNER.id, made["id"], schema=2) == existing


def test_project_v1_refuses_a_v2_field_outside_the_five_by_name_not_by_accident() -> None:
    v2 = screens_v2.migrate_v1_to_v2(screens.validate(LEGACY | {"columns": ["dm"]}))
    assert screens_v2.project_v1(v2)["columns"] == ["dm"]
    assert not screens_v2.is_v1_representable(v2 | {"columns": ["issuer.name"]})

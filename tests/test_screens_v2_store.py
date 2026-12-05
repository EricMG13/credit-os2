from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts import screens, screens_v2

NOW = datetime(2026, 12, 5, tzinfo=UTC)
LEGACY: dict[str, Any] = {"name": "Saved", "view": "grid", "columns": []}
LEAF = {"op": "eq", "field": "rating.rank", "value": 2**53 - 1}
DEPTH_4 = {"op": "not", "child": {"op": "not", "child": {"op": "not", "child": LEAF}}}


@pytest.mark.parametrize(
    "node",
    [
        {"op": "and", "children": [LEAF] * 33},
        {"op": "not", "child": DEPTH_4},
        LEAF | {"value": 2**53},
        LEAF | {"value": -(2**53)},
        LEAF | {"value": True},
        LEAF | {"value": 1.0},
        LEAF | {"includeMissing": 0},
        {"op": "between", "field": "rv.mid_3y_dm", "min": True, "max": None},
    ],
)
def test_filter_validation(node: dict[str, Any]) -> None:
    payload = screens_v2.migrate_v1_to_v2(screens.validate(LEGACY))
    flag = {"op": "eq", "field": "completeness.signal_7d", "value": True, "includeMissing": False}
    for valid in (flag, DEPTH_4, {"op": "and", "children": [LEAF] * 32}):
        assert screens_v2.validate_v2(payload | {"filter": valid})["filter"] == valid
    with pytest.raises(screens.ScreenError):
        screens_v2.validate_v2(payload | {"filter": node})


def test_column_spellings_round_trip() -> None:
    columns = ["fact:cp-1/coverage-data/net-leverage", "dm", "mkt:dm", "mkt:spread", "fact:a", "a"]
    original = screens.validate(LEGACY | {"columns": columns})
    assert screens_v2.project_v1(screens_v2.migrate_v1_to_v2(original)) == original


def test_shared_v2_admin_and_explicit_baseline_cas(tmp_path: Path) -> None:
    owner, other = screens.Store(tmp_path), screens.Store(tmp_path)
    body = screens.validate(LEGACY | {"shared": True, "notify": {"membership": True}})
    made = owner.create(1, admin=False, record=screens_v2.migrate_v1_to_v2(body), now=NOW, schema=2)
    key = made["id"]
    (visible,) = other.listing_v2(2)
    assert "notify" not in visible
    with pytest.raises(screens.Forbidden):
        other.update(
            2,
            admin=True,
            screen_id=key,
            record=visible | {"name": "Changed"},
            now=NOW,
            schema=2,
            expected_revision=1,
        )
    assert owner.record_evaluation(key, 1, {"members": ["a"]}, [], NOW, expected_baseline=None)
    for _ in range(2):
        assert not other.record_evaluation(key, 1, {}, [], NOW, expected_baseline=None)
    assert owner.to_evaluate()[0]["baseline"] == {"members": ["a"]}
    changed = owner.update(
        1, admin=False, screen_id=key, record=body | {"name": "Changed"}, now=NOW
    )
    assert changed["name"] == "Changed" and owner.get(1, key, schema=2)["revision"] == 2
    assert owner.to_evaluate()[0]["baseline"] is None

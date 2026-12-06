"""Independent frozen answer key for PR 3A-1: Versioned Saved Screens v1/v2 Store & CAS."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts import screens as sc
from deploy_workflow.accounts import screens_v2 as v2

_NOW = datetime(2026, 12, 5, 14, 0, tzinfo=UTC)

_SPEC_V1: dict[str, Any] = {
    "name": "HY Watch",
    "shared": False,
    "deskDefault": False,
    "view": "trend",
    "periodGroup": "FY/2024-Q4",
    "columns": ["fact:cp-1/coverage-data/net-leverage", "mkt:dm"],
    "sort": {"field": "fact:cp-1/coverage-data/net-leverage", "dir": "desc"},
    "filters": {
        "rating": {"basis": "composite", "values": ["B"]},
        "sector": ["Communications"],
        "sectorL1": [],
        "sectorL2": [],
        "tenor": [],
        "ranges": {"cp-1/coverage-data/net-leverage": {"min": "4", "max": None}},
        "trend": None,
        "pathway": [],
        "state": ["Delivered"],
        "news7d": False,
    },
    "notify": {
        "membership": True,
        "levels": [{"field": "cp-1/coverage-data/net-leverage", "op": "above", "level": "5.0"}],
        "news": False,
    },
}

_SPEC_V2: dict[str, Any] = {
    "schemaVersion": 2,
    "name": "HY Watch",
    "shared": False,
    "deskDefault": False,
    "lens": "charts_compare",
    "subView": "trends",
    "scope": {"kind": "all"},
    "recommendationReference": {"kind": "none"},
    "period": {"mode": "group", "groupId": "FY/2024-Q4"},
    "columns": ["cp1.ratio.net_lev", "rv.mid_3y_dm"],
    "sort": [
        {"field": "cp1.ratio.net_lev", "dir": "desc"},
        {"field": "issuer.key", "dir": "asc"},
    ],
    "filter": {
        "op": "and",
        "children": [
            {"field": "run.state", "op": "in", "values": ["Delivered"]},
            {"field": "run.sector", "op": "in", "values": ["Communications"]},
            {"field": "rating.bucket", "op": "in", "values": ["B"]},
            {
                "field": "cp1.ratio.net_lev",
                "op": "between",
                "min": "4",
                "max": None,
                "includeMissing": False,
            },
        ],
    },
    "instrumentMatchMode": "same_tranche",
    "notify": {
        "membership": True,
        "levels": [{"field": "cp1.ratio.net_lev", "op": "above", "level": "5.0"}],
        "news": False,
    },
}


def test_spec44_literal_v1_to_v2_migration_and_legacy_spread_isolation() -> None:
    migrated = v2.migrate_v1_to_v2(_SPEC_V1)
    assert migrated == _SPEC_V2
    assert v2.is_v1_representable(migrated) is True
    assert v2.project_v1(migrated) == _SPEC_V1

    legacy_spread = {
        **_SPEC_V1,
        "columns": ["mkt:spread", "fact:cp-1/coverage-data/net-leverage"],
        "filters": {**_SPEC_V1["filters"], "ranges": {"spread": {"min": "100", "max": None}}},
    }
    migrated_spread = v2.migrate_v1_to_v2(legacy_spread)
    assert "rv.oas" not in str(migrated_spread) and "rv.z_spread" not in str(migrated_spread)
    assert v2.is_v1_representable(migrated_spread) is True
    assert v2.project_v1(migrated_spread)["filters"]["ranges"] == {
        "spread": {"min": "100", "max": None}
    }


def test_v2_only_omission_409_protection_cas_and_notify_redaction(tmp_path: Path) -> None:
    store = sc.Store(tmp_path)
    made_v1 = store.create(1, admin=False, record=_SPEC_V1, now=_NOW)
    assert "revision" not in made_v1

    v2_only_payload = {
        **_SPEC_V2,
        "name": "Fund CLO Screen",
        "shared": True,
        "scope": {
            "kind": "portfolio",
            "portfolioScope": "run",
            "key": "fund-1",
            "runFolder": "run-1",
        },
        "recommendationReference": {"kind": "standing", "key": "CLO"},
    }
    made_v2 = store.create(1, admin=False, record=v2_only_payload, now=_NOW, schema=2)
    assert made_v2["schemaVersion"] == 2 and made_v2["revision"] == 1
    assert store.record_evaluation(
        made_v2["id"], 1, {"members": ["iss-a"], "values": {}, "units": {}}, [], _NOW
    )

    v1_rows, omitted = store.listing_v1_with_omitted(1)
    assert [r["id"] for r in v1_rows] == [made_v1["id"]] and omitted == 1
    assert {r["id"] for r in store.listing_v2(1)} == {made_v1["id"], made_v2["id"]}

    with pytest.raises(sc.V2SchemaRequired):
        store.update(1, admin=False, screen_id=made_v2["id"], record=_SPEC_V1, now=_NOW, schema=1)

    preserved = store.get(1, made_v2["id"], schema=2)
    assert preserved["scope"] == v2_only_payload["scope"]
    assert preserved["recommendationReference"] == v2_only_payload["recommendationReference"]
    assert preserved["revision"] == 1
    assert any(
        item["screen"]["id"] == made_v2["id"] and item["baseline"] for item in store.to_evaluate()
    )

    upd_v1 = store.update(
        1, admin=False, screen_id=made_v1["id"], record={**_SPEC_V1, "name": "HY Renamed"}, now=_NOW
    )
    assert upd_v1["name"] == "HY Renamed"
    assert store.get(1, made_v1["id"], schema=2)["revision"] == 2

    upd_v2 = store.update(
        1,
        admin=False,
        screen_id=made_v2["id"],
        record={**v2_only_payload, "name": "Fund CLO v2"},
        now=_NOW,
        schema=2,
        expected_revision=1,
    )
    assert upd_v2["revision"] == 2 and upd_v2["name"] == "Fund CLO v2"
    with pytest.raises(sc.RevisionConflict):
        store.update(
            1,
            admin=False,
            screen_id=made_v2["id"],
            record={**v2_only_payload, "name": "Stale"},
            now=_NOW,
            schema=2,
            expected_revision=1,
        )

    other_view = store.get(2, made_v2["id"], schema=2)
    assert "notify" not in other_view and other_view["name"] == "Fund CLO v2"
    adm_view = store.update(
        9,
        admin=True,
        screen_id=made_v2["id"],
        record={**other_view, "deskDefault": True},
        now=_NOW,
        schema=2,
        expected_revision=2,
    )
    # A desk-default change is a new revision (security review Low 1; owner amendment, 2026-12-06).
    assert adm_view["deskDefault"] is True and adm_view["revision"] == 3
    assert store.get(1, made_v2["id"], schema=2)["notify"] == _SPEC_V2["notify"]


def test_concurrent_two_store_cas_prevents_duplicate_notifications(tmp_path: Path) -> None:
    s1, s2 = sc.Store(tmp_path), sc.Store(tmp_path)
    made = s1.create(1, admin=False, record=_SPEC_V2, now=_NOW, schema=2)
    items1 = s1.to_evaluate()
    items2 = s2.to_evaluate()
    assert len(items1) == 1 and len(items2) == 1
    note = {"kind": "member", "issuer": "iss-a", "issuerName": "Alpha", "message": "Entered"}
    first = s1.record_evaluation(made["id"], 1, {"members": ["iss-a"]}, [note], _NOW)
    second = s2.record_evaluation(made["id"], 1, {"members": ["iss-a"]}, [note], _NOW)
    assert first is True and second is False
    assert len(s1.notifications(1)) == 1

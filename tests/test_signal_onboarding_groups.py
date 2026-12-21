"""Signal sign-up choices and membership from a signed-in reader's API."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from signal_app import Live

from deploy_workflow.signal import groups, store
from deploy_workflow.signal.identity import User

MANAGER = User("Desk Analyst", "writer")


def test_reader_self_service_respects_visibility_and_capacity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "signal"
    with closing(store.open_db(root)) as db:
        groups.create_group(db, MANAGER, "Open desk", "everyone")
        groups.create_group(db, MANAGER, "Private desk", "invited")
    with Live(root, signed_in=True) as live:
        _, token = live.create_account_session("Desk Reader", "reader")

        def post(group_id: int, verb: str) -> tuple[int, object]:
            status, _, body = live.call(
                "POST", f"/api/groups/{group_id}/{verb}", cookie=f"credit_os_session={token}"
            )
            return status, body

        monkeypatch.setattr(groups, "MAX_MEMBERS", 1)
        assert post(1, "join")[0] == 409
        monkeypatch.setattr(groups, "MAX_MEMBERS", 2)
        for _ in range(2):
            assert post(1, "join") == (200, {"group": "1", "joined": True})
        for _ in range(2):
            assert post(1, "leave") == (200, {"group": "1", "joined": False})
        for verb in ("join", "leave"):
            assert post(2, verb) == (404, {"error": "no group with id 2"})


def test_schema_defaults_and_visibility_change(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        assert store.get_meta(db, "schema_version") == "15"
        group_id = groups.create_group(db, MANAGER, "Desk", "everyone")
        fields = "SELECT onboarding_mode, description FROM groups"
        assert tuple(db.execute(fields).fetchone()) == ("none", "")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE groups SET onboarding_mode='unknown'")
        groups.set_onboarding(db, MANAGER, group_id, "auto_join", "Cre\u0301dit")
        groups.set_visibility(db, MANAGER, group_id, "invited")
        assert tuple(db.execute(fields).fetchone()) == ("none", "Crédit")
        with pytest.raises(groups.GroupError, match="visible to everyone"):
            groups.set_onboarding(db, MANAGER, group_id, "selectable")


def test_seed_and_invite_enrollment(tmp_path: Path) -> None:
    with closing(store.open_db(tmp_path)) as db:
        assert groups.seed_starter_groups(db, MANAGER) == [1, 2, 3, 4, 5]
        groups.rename_group(db, MANAGER, 1, "GENERAL DESK")
        assert groups.seed_starter_groups(db, MANAGER) == []
        groups.rename_group(db, MANAGER, 1, "GENERAL DEſK")
        assert groups.seed_starter_groups(db, MANAGER) == []
        granted = groups.create_group(db, MANAGER, "Granted", "invited")
        private = groups.create_group(db, MANAGER, "Private", "invited")
        ordinary = groups.create_group(db, MANAGER, "Other open group", "everyone")
        choices = groups.onboarding_groups(db, granted_group_ids=(granted, 999, granted))
        assert [row["id"] for row in choices] == ["1", "6", "2", "3", "4", "5"]
        assert choices[1] == {
            "id": "6",
            "name": "Granted",
            "description": "",
            "onboarding_mode": "none",
            "granted": True,
            "member_count": 1,
            "topics": [],
        }
        for _ in range(2):
            enrolled = groups.enroll_new_member(
                db, "New Reader", [2, private, ordinary, 999], [granted]
            )
            assert enrolled == [1, 2, 6, 8]
        assert groups.members(db, private) == ["Desk Analyst"]

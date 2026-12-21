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


def test_enrollment_skips_a_full_group(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(groups, "MAX_MEMBERS", 2)
    with closing(store.open_db(tmp_path)) as db:
        full = groups.create_group(db, MANAGER, "Full", "everyone", onboarding_mode="auto_join")
        groups.add_member(db, MANAGER, full, "Existing Reader")
        available = groups.create_group(db, MANAGER, "Available", "everyone")

        assert groups.enroll_new_member(db, "New Reader", [available]) == [available]
        assert groups.members(db, full) == ["Desk Analyst", "Existing Reader"]
        assert groups.members(db, available) == ["Desk Analyst", "New Reader"]


def test_v15_triggers_reject_private_onboarding_and_upgrade_v14(tmp_path: Path) -> None:
    folder = tmp_path / "signal"
    folder.mkdir()
    with closing(sqlite3.connect(folder / "signal.db")) as db:
        db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executescript("".join(store.MIGRATIONS[:14]))
        db.execute("INSERT INTO meta VALUES('schema_version', '14')")
        db.execute("INSERT INTO meta VALUES('schema_hash', ?)", (store.scripts_hash(14),))
        db.executemany(
            "INSERT INTO groups(name, visibility, created_by, created_at) VALUES(?, ?, ?, ?)",
            [
                ("Open v14", "everyone", MANAGER.name, "2026-12-21T00:00:00+00:00"),
                ("Private v14", "invited", MANAGER.name, "2026-12-21T00:00:00+00:00"),
            ],
        )
        db.commit()

    with closing(store.open_db(tmp_path)) as db:
        assert store.get_meta(db, "schema_version") == "15"
        assert store.get_meta(db, "schema_hash") == store.scripts_hash(15)
        rows = db.execute("SELECT name, onboarding_mode, description FROM groups ORDER BY id")
        assert [tuple(row) for row in rows] == [
            ("Open v14", "none", ""),
            ("Private v14", "none", ""),
        ]
        with pytest.raises(sqlite3.IntegrityError, match="visible to everyone"):
            db.execute(
                "INSERT INTO groups(name, visibility, created_by, created_at, onboarding_mode)"
                " VALUES('Invalid', 'invited', ?, '2026-12-21T00:00:00+00:00', 'selectable')",
                (MANAGER.name,),
            )
        db.rollback()
        with pytest.raises(sqlite3.IntegrityError, match="visible to everyone"):
            db.execute("UPDATE groups SET onboarding_mode='selectable' WHERE name='Private v14'")
        db.rollback()
        groups.set_onboarding(db, MANAGER, 1, "auto_join")
        with pytest.raises(sqlite3.IntegrityError, match="visible to everyone"):
            db.execute("UPDATE groups SET visibility='invited' WHERE name='Open v14'")
        db.rollback()


def test_seed_starter_groups_refuses_batch_over_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(groups, "MAX_GROUPS", 5)
    with closing(store.open_db(tmp_path)) as db:
        with store._write_transaction(db):
            groups.create_group(db, MANAGER, "Custom", "everyone")
            with pytest.raises(groups.Conflict, match="at most 5 groups"):
                groups.seed_starter_groups(db, MANAGER)
        assert [row["name"] for row in db.execute("SELECT name FROM groups")] == ["Custom"]


def test_set_onboarding_prechecks_and_bool_id_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_lock(_db: sqlite3.Connection) -> None:
        raise AssertionError("must not acquire write lock")

    with closing(store.open_db(tmp_path)) as db:
        groups.create_group(db, MANAGER, "Open", "everyone")
        groups.create_group(db, MANAGER, "Private", "invited")
        assert groups.onboarding_groups(db, granted_group_ids=(True,)) == []
        assert groups.enroll_new_member(db, "Bool Reader", [True], [True]) == []

        monkeypatch.setattr(groups, "_write_transaction", unexpected_lock)
        reader = User("Desk Reader", "reader")
        for group_id in (1, 2, 99):
            with pytest.raises(groups.Forbidden, match="only a writer"):
                groups.set_onboarding(db, reader, group_id, "selectable")
        with pytest.raises(groups.GroupError, match="onboarding mode"):
            groups.set_onboarding(db, MANAGER, 1, "bad")
        with pytest.raises(groups.GroupError, match="description must be text"):
            groups.set_onboarding(db, MANAGER, 1, "selectable", 123)

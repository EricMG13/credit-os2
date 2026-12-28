"""E-SG-04 (SG-058): the creator is the first member of a group they create; nobody else gains it.

Expected values are written by hand. Users: Mara L (writer), Olu A (owner), Ines K (writer),
Tobias O (reader).
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from deploy_workflow.signal import groups
from deploy_workflow.signal.groups import Conflict
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import open_db

MARA = User("Mara L", "writer")
OLU = User("Olu A", "owner")
INES = User("Ines K", "writer")
TOBIAS = User("Tobias O", "reader")


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    database = open_db(tmp_path)
    database.executemany(  # registered accounts: a leak to any of them would show as membership
        "INSERT INTO users(name, role) VALUES(?, ?)",
        [(user.name, user.role) for user in (MARA, OLU, INES, TOBIAS)],
    )
    database.commit()
    yield database
    database.close()


def test_the_creator_of_a_members_only_group_is_its_first_member_and_sees_it(db):
    made = groups.create_group(db, MARA, "Shipping desk", "invited")
    assert groups.members(db, made) == ["Mara L"]
    assert groups.can_see(db, "Mara L", made)
    assert groups.visible_group_ids(db, "Mara L") == [made]
    assert groups.member_group_ids(db, "Mara L") == [made]


def test_nobody_else_gains_membership_or_visibility(db):
    made = groups.create_group(db, MARA, "Shipping desk", "invited")
    for other in (INES, OLU, TOBIAS):
        assert not groups.can_see(db, other.name, made)
        assert groups.visible_group_ids(db, other.name) == []
        assert groups.member_group_ids(db, other.name) == []
    assert db.execute("SELECT COUNT(*) FROM group_members").fetchone()[0] == 1


def test_an_owner_creating_a_group_is_its_member_and_a_second_group_adds_only_its_own_creator(db):
    first = groups.create_group(db, OLU, "Owner desk", "invited")
    second = groups.create_group(db, MARA, "Mara desk", "everyone")
    assert groups.members(db, first) == ["Olu A"]
    assert groups.members(db, second) == ["Mara L"]
    assert groups.member_group_ids(db, "Olu A") == [first]


def test_a_refused_group_leaves_no_member(db):
    groups.create_group(db, MARA, "Desk", "invited")
    with pytest.raises(Conflict):
        groups.create_group(db, INES, "Desk", "invited")
    assert db.execute("SELECT user_name FROM group_members").fetchall()[0][0] == "Mara L"
    assert db.execute("SELECT COUNT(*) FROM group_members").fetchone()[0] == 1


def test_if_adding_the_member_fails_no_group_is_created(db):
    db.execute(
        "CREATE TRIGGER no_members BEFORE INSERT ON group_members"
        " BEGIN SELECT RAISE(ABORT, 'member refused'); END"
    )
    with pytest.raises(sqlite3.IntegrityError, match="member refused"):
        groups.create_group(db, MARA, "Desk", "invited")
    assert db.execute("SELECT COUNT(*) FROM groups").fetchone()[0] == 0

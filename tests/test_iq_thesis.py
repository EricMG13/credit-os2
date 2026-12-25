"""Task 4 acceptance examples for the caller-owned thesis store."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace

import pytest

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import thesis

NOW = datetime(2026, 12, 16, 10, tzinfo=UTC)
CREATED_AT = "2026-12-16T10:00:00+00:00"
TITLE = "Example P refinancing"
TEXT = "Management expects refinancing to proceed"
ISSUER = "id:xp"


@contextmanager
def write(db):
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


@pytest.fixture
def path(tmp_path):
    return tmp_path / "iq.db"


@pytest.fixture
def db(path):
    connection = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    with closing(connection) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        with write(conn):
            thesis.create_tables(conn)
        yield conn


def create(db, **values):
    fields = {"owner_id": 7, "title": TITLE, "topic_ids": (3, 5), "now": NOW}
    with write(db):
        return thesis.create_idea(db, **(fields | values))


@pytest.fixture
def draft(db):
    return create(db)


def writes(db, idea_id, *, rev, actor_id=7, now=NOW):
    options = {"rev": rev, "actor_id": actor_id, "now": now}
    return {
        "version": partial(
            thesis.add_version, db, idea_id, text=TEXT, issuers=(ISSUER,), **options
        ),
        "title": partial(thesis.set_title, db, idea_id, title="Example P outlook", **options),
        "topics": partial(thesis.set_topics, db, idea_id, topic_ids=(8, 5), **options),
        "publish": partial(thesis.publish, db, idea_id, **options),
        "archive": partial(thesis.archive, db, idea_id, **options),
    }


def rows(db):
    return (
        db.execute("SELECT * FROM ideas ORDER BY id").fetchall(),
        db.execute("SELECT * FROM thesis_versions ORDER BY id").fetchall(),
    )


def test_create_gives_rev_1_and_draft(db, draft):
    expected = thesis.Idea(1, 7, TITLE, (3, 5), "draft", 1, CREATED_AT, CREATED_AT)
    assert draft == thesis.idea(db, 1) == expected
    assert thesis.versions(db, 1) == ()


def test_add_version_numbers_from_one(db, draft):
    with write(db):
        second, first_version = writes(db, draft.id, rev=1)["version"]()
        third, second_version = writes(db, draft.id, rev=2)["version"](text="Revised outlook")
    assert second.rev == 2
    assert third.rev == 3
    assert thesis.idea(db, draft.id) == third
    assert first_version == thesis.ThesisVersion(1, 1, 1, TEXT, (ISSUER,), CREATED_AT)
    assert second_version == thesis.ThesisVersion(2, 1, 2, "Revised outlook", (ISSUER,), CREATED_AT)
    assert thesis.versions(db, draft.id) == (first_version, second_version)


def test_version_numbers_are_per_idea(db, draft):
    another = create(db)
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
        writes(db, draft.id, rev=2)["version"]()
        _, version = writes(db, another.id, rev=1)["version"]()
    assert (version.id, version.idea_id, version.n) == (3, 2, 1)


def test_stale_rev_on_every_write(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
    before = rows(db)
    for change in writes(db, draft.id, rev=1).values():
        with pytest.raises(thesis.RevisionConflict) as exc, write(db):
            change()
        assert vars(exc.value) == {"idea_id": 1, "rev": 2, "state": "draft"}
        assert rows(db) == before


def test_conflict_and_invalid_value_hold_no_text(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
    current = writes(db, draft.id, rev=2)
    invalid_cases = (
        (
            "owner_id",
            partial(thesis.create_idea, db, owner_id=TITLE, title=TITLE, topic_ids=(3,), now=NOW),
        ),
        ("topic_ids", partial(current["topics"], topic_ids=(ISSUER,))),
        ("title", partial(current["title"], title=TITLE * 201)),
        ("text", partial(current["version"], text=TEXT * 20_001)),
        ("issuers", partial(current["version"], issuers=(ISSUER, ISSUER))),
        ("rev", writes(db, draft.id, rev=TEXT)["version"]),
    )
    with pytest.raises(thesis.RevisionConflict) as conflict, write(db):
        writes(db, draft.id, rev=1)["version"]()
    errors = [conflict.value]
    for field, change in invalid_cases:
        with pytest.raises(thesis.InvalidValue) as exc, write(db):
            change()
        assert field in str(exc.value)
        errors.append(exc.value)
    for error in errors:
        for representation in (str(error), repr(error), repr(error.args), repr(vars(error))):
            for secret in [w for w in f"{TITLE} {TEXT}".split() if len(w) >= 4] + [ISSUER]:
                assert secret not in representation


def test_non_owner_is_forbidden_and_writes_nothing(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
    before = rows(db)
    for rev in (2, 1, "1"):
        for change in writes(db, draft.id, rev=rev, actor_id=8).values():
            with pytest.raises(thesis.Forbidden), write(db):
                change()
            assert rows(db) == before
    with pytest.raises(thesis.Forbidden), write(db):
        writes(db, draft.id, rev=2, actor_id=7.0)["title"]()
    assert rows(db) == before


@pytest.mark.parametrize("idea_id", (99, 2**63, "1"))
def test_unknown_idea_is_a_lookup_error(db, draft, idea_id):
    before = rows(db)
    for read in (thesis.idea, thesis.versions):
        with pytest.raises(LookupError):
            read(db, idea_id)
    for rev in (1, 99, "1"):
        for change in writes(db, idea_id, rev=rev, actor_id=8).values():
            with pytest.raises(LookupError), write(db):
                change()
            assert rows(db) == before


@pytest.mark.parametrize("operation", ("version", "publish"))
def test_adaptable_idea_id_is_refused(db, draft, operation):
    other = create(db, owner_id=8)
    if operation == "publish":
        with write(db):
            writes(db, other.id, rev=1, actor_id=8)["version"]()
    ids = iter((draft.id, other.id, other.id))
    idea_id = SimpleNamespace(__conform__=lambda protocol: next(ids))
    before = rows(db)
    with pytest.raises(LookupError), write(db):
        writes(db, idea_id, rev=1)[operation]()
    assert rows(db) == before
    if operation == "version":
        assert thesis.versions(db, other.id) == ()


def test_checks_run_in_one_order(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["archive"]()
    with pytest.raises(thesis.RevisionConflict) as exc, write(db):
        writes(db, draft.id, rev=1)["title"]()
    assert vars(exc.value) == {"idea_id": 1, "rev": 2, "state": "archived"}
    long_title = "a" * 201
    with pytest.raises(thesis.InvalidTransition), write(db):
        writes(db, draft.id, rev=2)["title"](title=long_title)
    another = create(db)
    with pytest.raises(thesis.InvalidValue), write(db):
        writes(db, another.id, rev=1)["title"](title=long_title)
    with pytest.raises(thesis.InvalidValue), write(db):
        writes(db, another.id, rev="1")["title"]()


def test_publish_needs_a_version(db, draft):
    with pytest.raises(thesis.NoVersion), write(db):
        writes(db, draft.id, rev=1)["publish"]()
    assert thesis.idea(db, draft.id) == draft


def test_publish_then_archive(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
        published = writes(db, draft.id, rev=2)["publish"]()
        archived = writes(db, draft.id, rev=3)["archive"]()
    assert (published.state, published.rev) == ("published", 3)
    assert (archived.state, archived.rev) == ("archived", 4)
    assert thesis.idea(db, draft.id) == archived


def test_archive_from_draft(db, draft):
    with write(db):
        archived = writes(db, draft.id, rev=1)["archive"]()
    assert (archived.state, archived.rev) == ("archived", 2)
    assert thesis.idea(db, draft.id) == archived


def test_invalid_transitions(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
        writes(db, draft.id, rev=2)["publish"]()
    before = rows(db)
    with pytest.raises(thesis.InvalidTransition), write(db):
        writes(db, draft.id, rev=3)["publish"]()
    assert rows(db) == before
    with write(db):
        writes(db, draft.id, rev=3)["archive"]()
    before = rows(db)
    for change in writes(db, draft.id, rev=4).values():
        with pytest.raises(thesis.InvalidTransition), write(db):
            change()
        assert rows(db) == before


def test_a_published_idea_refuses_a_version_and_still_takes_a_title_and_topics(db, draft):
    with write(db):
        writes(db, draft.id, rev=1)["version"]()
        writes(db, draft.id, rev=2)["publish"]()
    before = rows(db)
    with pytest.raises(thesis.InvalidTransition), write(db):
        writes(db, draft.id, rev=3)["version"]()
    assert rows(db) == before
    with write(db):
        renamed = writes(db, draft.id, rev=3)["title"]()
        retargeted = writes(db, draft.id, rev=4)["topics"]()
    assert (renamed.state, renamed.rev, renamed.title) == ("published", 4, "Example P outlook")
    assert (retargeted.state, retargeted.rev, retargeted.topic_ids) == ("published", 5, (8, 5))
    assert thesis.idea(db, draft.id) == retargeted


def test_set_topics_replaces_the_list(db, draft):
    assert draft.topic_ids == (3, 5)
    assert len(rows(db)[0]) == 1
    for rev, given, expected in ((1, [8, 5], (8, 5)), (2, [3], (3,))):
        with write(db):
            result = writes(db, draft.id, rev=rev)["topics"](topic_ids=given)
        assert result == thesis.idea(db, draft.id)
        assert result.topic_ids == expected
        assert result.rev == rev + 1
        assert len(rows(db)[0]) == 1


def test_title_limits(db, draft):
    before = rows(db)
    for title in ("", "   ", "a" * 201, "a\nb", "a\0b", "a\u200bb"):
        with pytest.raises(thesis.InvalidValue, match="title"), write(db):
            writes(db, draft.id, rev=1)["title"](title=title)
        assert rows(db) == before
    for rev, title in enumerate(("a", "a" * 200, " a "), start=1):
        with write(db):
            writes(db, draft.id, rev=rev)["title"](title=title)
        assert thesis.idea(db, draft.id).title == title


def test_text_limits(db, draft):
    before = rows(db)
    invalid = ("", " ", " \n ", "a" * 20_001, "a\tb", "a\0b", "a\u202eb", "a\ud800b")
    for text in invalid:
        with pytest.raises(thesis.InvalidValue, match="text"), write(db):
            writes(db, draft.id, rev=1)["version"](text=text)
        assert rows(db) == before
    valid = ("a", "a" * 20_000, "a\nb", " a ")
    for rev, text in enumerate(valid, start=1):
        with write(db):
            writes(db, draft.id, rev=rev)["version"](text=text)
    assert tuple(version.text for version in thesis.versions(db, draft.id)) == valid


def test_issuer_limits(db, draft):
    keys = [f"id:xp{i}" for i in range(51)]
    invalid = ([], keys, [ISSUER, ISSUER], [""], ["  "], [7], ["a" * 201], ["a\nb"], ["a\u200bb"])
    before = rows(db)
    for issuers in invalid:
        with pytest.raises(thesis.InvalidValue, match="issuers"), write(db):
            writes(db, draft.id, rev=1)["version"](issuers=issuers)
        assert rows(db) == before
    valid = ([ISSUER], keys[49::-1], ["a" * 200])
    for rev, issuers in enumerate(valid, start=1):
        with write(db):
            writes(db, draft.id, rev=rev)["version"](issuers=issuers)
    assert [list(version.issuers) for version in thesis.versions(db, draft.id)] == list(valid)


@pytest.mark.parametrize("invalid_owners", ((0, True, "7"), (2**63,)), ids=("type", "range"))
def test_topic_limits(db, draft, invalid_owners):
    before = rows(db)
    invalid = ([], list(range(1, 52)), [3, 3], [0], [-1], [True], ["3"])
    for topic_ids in invalid:
        with pytest.raises(thesis.InvalidValue, match="topic_ids"), write(db):
            writes(db, draft.id, rev=1)["topics"](topic_ids=topic_ids)
        assert rows(db) == before
    for owner_id in invalid_owners:
        with pytest.raises(thesis.InvalidValue, match="owner_id"):
            create(db, owner_id=owner_id)
        assert rows(db) == before
    for rev, topic_ids in enumerate(([3], list(range(50, 0, -1))), start=1):
        with write(db):
            writes(db, draft.id, rev=rev)["topics"](topic_ids=topic_ids)
        assert thesis.idea(db, draft.id).topic_ids == tuple(topic_ids)


def test_rev_must_be_an_int(db, draft):
    before = rows(db)
    for rev in ("1", 1.0, True):
        for change in writes(db, draft.id, rev=rev).values():
            with pytest.raises(thesis.InvalidValue, match="rev"), write(db):
                change()
            assert rows(db) == before


def test_write_outside_a_transaction_is_a_value_error(db, draft):
    open_idea = partial(thesis.create_idea, db, owner_id=7, title=TITLE, topic_ids=(3,), now=NOW)
    before = rows(db)
    assert db.in_transaction is False
    for change in (open_idea, *writes(db, draft.id, rev=1).values()):
        with pytest.raises(ValueError) as exc:
            change()
        assert type(exc.value) is ValueError
        assert rows(db) == before


def test_naive_time_is_refused(db, draft):
    before = rows(db)
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(StoreError):
        create(db, now=naive)
    assert rows(db) == before
    with write(db):
        with pytest.raises(StoreError):
            writes(db, draft.id, rev=1, now=naive)["version"]()
        assert rows(db) == before
    assert rows(db) == before


def test_every_write_sets_updated_at_and_keeps_created_at(db, draft):
    assert draft.created_at == draft.updated_at == CREATED_AT
    operations = ("title", "topics", "version", "publish", "archive")
    for hour, operation in enumerate(operations, start=11):
        expected = f"2026-12-16T{hour}:00:00+00:00"
        with write(db):
            writes(db, draft.id, rev=hour - 10, now=NOW.replace(hour=hour))[operation]()
        current = thesis.idea(db, draft.id)
        assert (current.created_at, current.updated_at) == (CREATED_AT, expected)
    assert thesis.versions(db, draft.id)[0].created_at == "2026-12-16T13:00:00+00:00"

    another = create(db)
    later = NOW.replace(hour=16)
    current_writes = writes(db, another.id, rev=1, now=later)
    attempts = (
        (thesis.RevisionConflict, writes(db, another.id, rev=0, now=later)["title"]),
        (thesis.Forbidden, writes(db, another.id, rev=1, actor_id=8, now=later)["title"]),
        (thesis.InvalidValue, partial(current_writes["title"], title="a" * 201)),
        (thesis.NoVersion, current_writes["publish"]),
    )
    for error, change in attempts:
        with pytest.raises(error), write(db):
            change()
        current = thesis.idea(db, another.id)
        assert (current.created_at, current.updated_at) == (CREATED_AT, CREATED_AT)


def test_a_failed_version_insert_is_rolled_back_by_the_caller(db, draft):
    db.execute(
        "CREATE TRIGGER refuse_version BEFORE INSERT ON thesis_versions "
        "BEGIN SELECT RAISE(ABORT, 'test insert refused'); END"
    )
    before = rows(db)
    db.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(sqlite3.DatabaseError, match="test insert refused"):
            writes(db, draft.id, rev=1, now=NOW.replace(hour=11))["version"]()
        assert db.in_transaction is True
        assert thesis.idea(db, draft.id).rev == 2
        assert rows(db)[1] == []
    finally:
        db.rollback()
    assert rows(db) == before
    current = thesis.idea(db, draft.id)
    assert (current.rev, current.updated_at) == (1, CREATED_AT)


def test_two_writers_one_wins(db, path, draft):
    rounds = 20
    barrier = Barrier(2, timeout=30)

    def compete(conn):
        outcomes = []
        for rev in range(1, rounds + 1):
            barrier.wait()
            try:
                with write(conn):
                    _, version = writes(conn, draft.id, rev=rev)["version"]()
            except thesis.RevisionConflict as conflict:
                outcomes.append(conflict)
            else:
                outcomes.append(version)
        return outcomes

    assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    peer = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
    with closing(peer), ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(compete, db)
        second = pool.submit(compete, peer)
        outcomes = zip(first.result(), second.result(), strict=True)
        for n, pair in enumerate(outcomes, start=1):
            won = [outcome for outcome in pair if isinstance(outcome, thesis.ThesisVersion)]
            lost = [outcome for outcome in pair if isinstance(outcome, thesis.RevisionConflict)]
            assert len(won) == len(lost) == 1
            assert (won[0].id, won[0].n) == (n, n)
            assert vars(lost[0]) == {"idea_id": 1, "rev": n + 1, "state": "draft"}
    assert thesis.idea(db, draft.id).rev == 1 + rounds
    assert [version.n for version in thesis.versions(db, draft.id)] == list(range(1, rounds + 1))


def test_nothing_is_deleted_and_versions_never_change(db):
    assert rows(db) == ([], [])
    draft = create(db)
    idea_rows, saved = rows(db)
    assert (len(idea_rows), len(saved)) == (1, 0)
    operations = ("version", "version", "version", "title", "topics", "publish", "archive")
    for rev, operation in enumerate(operations, start=1):
        with write(db):
            writes(db, draft.id, rev=rev)[operation]()
        idea_rows, current = rows(db)
        assert len(idea_rows) == 1
        assert len(current) == min(rev, 3)
        assert current[: len(saved)] == saved
        saved = current


def test_schema(db, draft):
    version_id = db.execute("PRAGMA table_info(thesis_versions)").fetchone()
    assert version_id[:3] == (0, "id", "INTEGER")
    assert version_id[5] == 1
    unique = [row[1] for row in db.execute("PRAGMA index_list(thesis_versions)") if row[2]]
    assert ("idea_id", "n") in {
        tuple(row[2] for row in db.execute("SELECT * FROM pragma_index_info(?)", (index,)))
        for index in unique
    }
    _check_columns(
        db,
        "ideas",
        {
            "owner_id": 7,
            "title": TITLE,
            "topic_ids": "[3,5]",
            "state": "draft",
            "rev": 1,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
        },
        {"state": "unknown", "rev": 0},
    )
    _check_columns(
        db,
        "thesis_versions",
        {
            "idea_id": draft.id,
            "n": 1,
            "text": TEXT,
            "issuers": '["id:xp"]',
            "created_at": CREATED_AT,
        },
        {"n": 0},
    )
    topic_cols = db.execute("PRAGMA table_info(thesis_version_topics)").fetchall()
    assert [(c[1], c[2], c[3], c[5]) for c in topic_cols] == [
        ("version_id", "INTEGER", 0, 1),
        ("topic_ids", "TEXT", 1, 0),
    ]
    topic_fks = db.execute("PRAGMA foreign_key_list(thesis_version_topics)").fetchall()
    assert [(fk[2], fk[3], fk[4]) for fk in topic_fks] == [("thesis_versions", "version_id", "id")]
    ddl = db.execute("SELECT sql FROM sqlite_master WHERE type = 'table'").fetchall()
    assert len(ddl) == 3
    assert all("AUTOINCREMENT" not in sql.upper() for (sql,) in ddl)


def _check_columns(db, table, valid, invalid):
    info = db.execute("SELECT * FROM pragma_table_info(?)", (table,))
    columns = {name: (declared, required) for _, name, declared, required, _, _ in info}
    for name, value in valid.items():
        assert columns[name] == ("INTEGER" if isinstance(value, int) else "TEXT", 1)
    fields = ", ".join(valid)
    placeholders = ", ".join("?" for _ in valid)
    sql = f"INSERT INTO {table} ({fields}) VALUES ({placeholders})"
    for name, value in (*dict.fromkeys(valid).items(), *invalid.items()):
        with pytest.raises(sqlite3.IntegrityError), write(db):
            db.execute(sql, tuple((valid | {name: value}).values()))


def test_sql_holds_no_delete_and_no_update_of_versions():
    source = Path(thesis.__file__).read_text(encoding="utf-8").upper()
    for forbidden in (
        "DELETE",
        "UPDATE THESIS_VERSIONS",
        "REPLACE INTO",
        "DROP ",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
    ):
        assert forbidden not in source

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

EXPECTED_TABLES = (
    "monitors",
    "monitor_state",
    "observations",
    "alerts",
    "receipts",
    "covers",
    "cover_access",
)
SET_AT = "2026-12-14T08:00:00+00:00"
LATER = "2026-12-14T09:00:00+00:00"
DUE = "2026-12-15T18:00:00+00:00"

# The first row is the target for refused writes. The second supplies
# valid foreign keys and an occupied rowid.
SEED = {
    "monitors": """
        INSERT INTO monitors (
            id, owner_id, sheet_id, idea_id, version_n, issuer_key, claim_id,
            feed_id, instrument, measure, unit, currency, op, threshold, set_at, state, rev
        ) VALUES
            (1, 10, 20, 30, 1, 'id:p', 's1', 'recorded_feed', 'p', 'spread',
             'bp', 'USD', 'above', '5.30', ?, 'active', 1),
            (2, 10, 21, 31, 1, 'id:q', 's2', 'recorded_feed', 'q', 'spread',
             'bp', NULL, 'below', '4.0', ?, 'active', 1)
    """,
    "monitor_state": """
        INSERT INTO monitor_state (monitor_id, rev, next_data_from, next_expected_at)
        VALUES (1, 0, '2026-12-15', ?), (2, 0, NULL, NULL)
    """,
    "observations": """
        INSERT INTO observations (id, monitor_id, as_of, value, recorded_at)
        VALUES (1, 1, '2026-12-14', '5.30', ?), (2, 2, '2026-12-14', '4.0', ?)
    """,
    "alerts": """
        INSERT INTO alerts (id, monitor_id, kind, observation_as_of, value, breached,
                            freshness, stale, raised_at)
        VALUES (1, 1, 'breach_at_set', '2026-12-14', '5.30', 1, 'on_time', 0, ?),
               (2, 2, 'crossed', '2026-12-14', '3.0', 1, 'on_publication', 0, ?)
    """,
    "covers": """
        INSERT INTO covers (
            id, owner_id, cover_id, topic_ids, issuer_keys, starts, ends, set_by, set_at,
            state, rev, reason
        ) VALUES
            (1, 10, 11, '[1]', '["id:p"]', ?, ?, 10, ?, 'active', 1, NULL),
            (2, 10, 13, '[2]', '["id:q"]', ?, ?, 12, ?, 'active', 1, 'Owner away')
    """,
    "receipts": """
        INSERT INTO receipts (id, alert_id, recipient_id, role, cover_ref, state, rev, created_at)
        VALUES (1, 1, 10, 'owner', NULL, 'new', 1, ?), (2, 1, 11, 'cover', 1, 'new', 1, ?)
    """,
    "cover_access": """
        INSERT INTO cover_access (id, cover_ref, actor_id, action, subject, at)
        VALUES (1, 1, 11, 'list_alerts', 'alerts', ?), (2, 2, 13, 'view_thesis', 'thesis:21', ?)
    """,
}
END = "state = 'ended', ended_by = 10, ended_at = ?, rev = 2"
SEEN = "state = 'seen', seen_at = ?, rev = 2"
INSERT_OWNER_RECEIPT = """
    INSERT INTO receipts (alert_id, recipient_id, role, state, rev, created_at)
    VALUES (2, 10, 'owner', 'new', 1, ?)
"""
KEY_COLLISIONS = (
    (f"UPDATE OR REPLACE monitors SET {END}, id = 2 WHERE id = 1", (LATER,)),
    (f"UPDATE OR REPLACE covers SET {END}, id = 2 WHERE id = 1", (LATER,)),
    ("UPDATE OR REPLACE monitor_state SET rev = 1, monitor_id = 2 WHERE monitor_id = 1", ()),
    (f"UPDATE OR REPLACE receipts SET {SEEN}, id = 2 WHERE id = 1", (LATER,)),
    (f"UPDATE OR REPLACE receipts SET {SEEN}, alert_id = 2 WHERE id = 1", (LATER,)),
)


@pytest.fixture(params=[0, 1], ids=["recursive-off", "recursive-on"])
def recorded_db(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[sqlite3.Connection]:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    from deploy_workflow.iq.alerts_schema import create_tables

    path = tmp_path / "alerts.db"
    with closing(sqlite3.connect(path)) as setup:
        setup.execute("PRAGMA foreign_keys = ON")
        create_tables(setup)
        setup.execute(SEED["monitors"], (SET_AT, SET_AT))
        setup.execute(SEED["monitor_state"], (DUE,))
        setup.execute(SEED["observations"], (SET_AT, SET_AT))
        setup.execute(SEED["alerts"], (SET_AT, SET_AT))
        setup.execute(SEED["covers"], (SET_AT, DUE, SET_AT, SET_AT, DUE, SET_AT))
        setup.execute(SEED["receipts"], (SET_AT, SET_AT))
        setup.execute(SEED["cover_access"], (SET_AT, SET_AT))
        setup.commit()

    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute(f"PRAGMA recursive_triggers = {request.param}")
        assert db.execute("PRAGMA recursive_triggers").fetchone() == (request.param,)
        yield db


def _rows(db: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()


def _snapshot(db: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    return {table: _rows(db, table) for table in EXPECTED_TABLES}


def _refused(db: sqlite3.Connection, sql: str, params: tuple[object, ...] = ()) -> None:
    before = _snapshot(db)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(sql, params)
    assert _snapshot(db) == before


def test_create_tables_makes_exactly_the_seven(recorded_db: sqlite3.Connection) -> None:
    from deploy_workflow.iq.alerts_schema import TABLES, create_tables

    tables_sql = "SELECT name FROM sqlite_schema WHERE type = 'table' AND name != 'sqlite_sequence'"
    expected = {(table,) for table in EXPECTED_TABLES}
    assert TABLES == EXPECTED_TABLES
    assert set(recorded_db.execute(tables_sql)) == expected

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("BEGIN IMMEDIATE")
        create_tables(db)
        assert db.in_transaction
        assert set(db.execute(tables_sql)) == expected
        db.rollback()
        assert db.execute(tables_sql).fetchall() == []


def test_s2_delete_is_refused_on_every_table(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    # Keep foreign keys from masking a missing delete trigger on a parent table.
    db.execute("PRAGMA foreign_keys = OFF")
    for table in EXPECTED_TABLES:
        _refused(db, f"DELETE FROM {table} WHERE rowid = 1")


def test_s3_insert_or_replace_is_refused(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    db.execute("PRAGMA foreign_keys = OFF")
    for verb in ("INSERT OR REPLACE INTO", "REPLACE INTO"):
        for table in EXPECTED_TABLES:
            key, *columns = [column[1] for column in db.execute(f"PRAGMA table_info({table})")]
            fields = ", ".join(columns)
            for alias in (key, "rowid"):
                _refused(
                    db,
                    f"""
                    {verb} {table} ({alias}, {fields})
                    SELECT 1, {fields} FROM {table} WHERE rowid = 1
                    """,
                )
        _refused(
            db,
            f"""
            {verb} receipts (id, alert_id, recipient_id, role, state, rev, created_at)
            VALUES (3, 1, 10, 'owner', 'new', 1, ?)
            """,
            (LATER,),
        )


def test_s3_replace_into_receipts_by_id_with_an_unused_pair_is_refused(
    recorded_db: sqlite3.Connection,
) -> None:
    for verb in ("INSERT OR REPLACE INTO", "REPLACE INTO"):
        _refused(
            recorded_db,
            f"""
            {verb} receipts (id, alert_id, recipient_id, role, state, rev, created_at)
            VALUES (1, 2, 10, 'owner', 'new', 1, ?)
            """,
            (LATER,),
        )


def test_s3_fresh_insert_still_passes(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    before = _snapshot(db)
    for table in SEED:
        key, *columns = [column[1] for column in db.execute(f"PRAGMA table_info({table})")]
        fields = ", ".join(columns)
        copies = ", ".join("2" if column == "alert_id" else column for column in columns)
        db.execute(
            f"INSERT INTO {table} ({key}, {fields}) SELECT 3, {copies} FROM {table} WHERE rowid = 1"
        )
        original = before[table][0]
        new_fields = (2, *original[2:]) if table == "receipts" else original[1:]
        assert _rows(db, table) == [*before[table], (3, *new_fields)]

    inserted = db.execute(
        """
        INSERT INTO observations (monitor_id, as_of, value, recorded_at)
        VALUES (1, '2026-12-15', '6.00', ?)
        RETURNING id, value, typeof(value)
        """,
        (LATER,),
    ).fetchone()
    assert inserted == (4, "6.00", "text")


def test_negative_id_is_refused_and_auto_ids_still_work(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    insert = """
        INSERT INTO observations (monitor_id, as_of, value, recorded_at)
        VALUES (1, ?, '6.00', ?)
        RETURNING id
    """
    assert db.execute(insert, ("2026-12-15", LATER)).fetchone() == (3,)
    _refused(
        db,
        "INSERT INTO observations VALUES (-1, 1, '2026-12-16', '6.00', ?)",
        (LATER,),
    )
    assert db.execute(insert, ("2026-12-16", LATER)).fetchone() == (4,)


@pytest.mark.parametrize(
    ("cover_id", "rev"), [(11, "invalid revision"), (b"12", 1)], ids=["text-rev", "blob-cover"]
)
def test_numeric_checks_refuse_text_rev_and_blob_cover_id(
    recorded_db: sqlite3.Connection, cover_id: int | bytes, rev: int | str
) -> None:
    _refused(
        recorded_db,
        """
        INSERT INTO covers (
            owner_id, cover_id, topic_ids, issuer_keys, starts, ends, set_by, set_at,
            state, rev
        )
        SELECT owner_id, ?, topic_ids, issuer_keys, starts, ends, set_by, set_at, state, ?
        FROM covers WHERE id = 1
        """,
        (cover_id, rev),
    )


def test_s4_immutable_columns(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    for change in ("threshold = '6.0'", "owner_id = 12", "issuer_key = 'id:q'"):
        _refused(db, f"UPDATE monitors SET {END}, {change} WHERE id = 1", (LATER,))
    _refused(db, f"UPDATE covers SET {END}, owner_id = 12, set_by = 12 WHERE id = 2", (LATER,))
    for change in ("issuer_keys = '[1]'", f"ends = '{LATER}'"):
        _refused(db, f"UPDATE covers SET {END}, {change} WHERE id = 1", (LATER,))
    for table in ("alerts", "observations"):
        _refused(db, f"UPDATE {table} SET value = '6.0' WHERE id = 1")
    _refused(db, f"UPDATE receipts SET {SEEN}, recipient_id = 12 WHERE id = 1", (LATER,))
    _refused(db, "UPDATE cover_access SET subject = 'alert:2' WHERE id = 1")


@pytest.mark.parametrize(
    ("table", "rowid", "column", "value"),
    [
        ("monitors", 1, "sheet_id", 21),
        ("monitors", 1, "idea_id", 31),
        ("monitors", 1, "version_n", 2),
        ("monitors", 1, "claim_id", "s2"),
        ("monitors", 1, "feed_id", "other_feed"),
        ("monitors", 1, "instrument", "q"),
        ("monitors", 1, "measure", "yield"),
        ("monitors", 1, "unit", "percent"),
        ("monitors", 1, "currency", None),
        ("monitors", 1, "op", "below"),
        ("monitors", 1, "set_at", LATER),
        ("covers", 1, "cover_id", 12),
        ("covers", 1, "topic_ids", "[2]"),
        ("covers", 1, "starts", LATER),
        ("covers", 2, "set_by", 10),
        ("covers", 1, "set_at", LATER),
        ("covers", 1, "reason", "Owner away"),
        ("receipts", 1, "role", "cover"),
        ("receipts", 2, "cover_ref", 2),
        ("receipts", 1, "created_at", LATER),
    ],
)
def test_transition_refuses_each_other_immutable_column(
    recorded_db: sqlite3.Connection, table: str, rowid: int, column: str, value: object
) -> None:
    db = recorded_db
    if column == "role":
        # Isolate the trigger from the CHECK that couples role to cover_ref.
        db.execute("PRAGMA ignore_check_constraints = ON")
    transition = SEEN if table == "receipts" else END
    sql = f"UPDATE {table} SET {transition}, {column} = ? WHERE id = ?"
    _refused(db, sql, (LATER, value, rowid))


def test_s4_allowed_transitions_only(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    for table in ("monitors", "covers"):
        _refused(db, f"UPDATE {table} SET rev = 2 WHERE id = 1")
        stale = END.replace("rev = 2", "rev = 3")
        _refused(db, f"UPDATE {table} SET {stale} WHERE id = 1", (LATER,))
        db.execute(f"UPDATE {table} SET {END} WHERE id = 1", (LATER,))
        query = f"SELECT state, ended_by, ended_at, rev FROM {table} WHERE id = 1"
        changed = db.execute(query).fetchone()
        assert changed == ("ended", 10, LATER, 2)
        _refused(
            db,
            f"""
            UPDATE {table} SET state = 'ended', ended_by = 12, ended_at = ?, rev = 3 WHERE id = 1
            """,
            (DUE,),
        )
        _refused(
            db,
            f"""
            UPDATE {table} SET state = 'active', ended_by = NULL, ended_at = NULL, rev = 3
            WHERE id = 1
            """,
        )

    _refused(db, "UPDATE monitor_state SET rev = 2 WHERE monitor_id = 1")
    _refused(db, "UPDATE receipts SET rev = 2 WHERE id = 1")
    stale_seen = SEEN.replace("rev = 2", "rev = 3")
    _refused(db, f"UPDATE receipts SET {stale_seen} WHERE id = 1", (LATER,))
    _refused(
        db,
        f"UPDATE receipts SET {SEEN}, decision = 'watch', decided_at = ? WHERE id = 2",
        (LATER, LATER),
    )
    db.execute(f"UPDATE receipts SET {SEEN} WHERE id = 2", (LATER,))
    assert _receipt_state(db, 2) == ("seen", LATER, None, None, 2)
    _refused(db, "UPDATE receipts SET state = 'new', seen_at = NULL, rev = 3 WHERE id = 2")
    _refused(db, "UPDATE receipts SET seen_at = ?, rev = 3 WHERE id = 2", (DUE,))

    db.execute(
        f"UPDATE receipts SET {SEEN}, decision = 'watch', decided_at = ? WHERE id = 1",
        (LATER, LATER),
    )
    assert _receipt_state(db, 1) == ("seen", LATER, "watch", LATER, 2)
    _refused(db, "UPDATE receipts SET decision = 'revise', rev = 3 WHERE id = 1")
    _refused(db, "UPDATE receipts SET decision = NULL, decided_at = NULL, rev = 3 WHERE id = 1")
    _refused(db, "UPDATE receipts SET decided_at = ?, rev = 3 WHERE id = 1", (DUE,))

    db.execute(INSERT_OWNER_RECEIPT, (SET_AT,))
    db.execute(f"UPDATE receipts SET {SEEN} WHERE id = 3", (LATER,))
    _refused(
        db,
        """
        UPDATE receipts SET seen_at = ?, decision = 'no_change', decided_at = ?, rev = 3
        WHERE id = 3
        """,
        (DUE, DUE),
    )
    db.execute(
        "UPDATE receipts SET decision = 'no_change', decided_at = ?, rev = 3 WHERE id = 3",
        (DUE,),
    )
    assert _receipt_state(db, 3) == ("seen", LATER, "no_change", DUE, 3)


def _receipt_state(db: sqlite3.Connection, rowid: int) -> tuple[object, ...] | None:
    return db.execute(
        "SELECT state, seen_at, decision, decided_at, rev FROM receipts WHERE id = ?", (rowid,)
    ).fetchone()


def test_state_row_deadline_columns_update(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    next_due = "2026-12-16T18:00:00+00:00"
    db.execute(
        """
        UPDATE monitor_state
        SET next_data_from = '2026-12-16', next_expected_at = ?, open_gap = ?, rev = 1
        WHERE monitor_id = 1
        """,
        (next_due, next_due),
    )
    expected = (1, 1, None, None, None, None, None, None, "2026-12-16", next_due, next_due)
    assert _rows(db, "monitor_state")[0] == expected


def test_null_and_consistency_checks(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    for change, params in (
        ("last_data_date = '2026-12-14', last_value = '5.30'", ()),
        ("open_gap = ?", (LATER,)),
        ("next_data_from = NULL, next_expected_at = NULL, open_gap = ?", (DUE,)),
    ):
        _refused(db, f"UPDATE monitor_state SET {change}, rev = 1 WHERE monitor_id = 1", params)
    _refused(db, "UPDATE receipts SET state = 'seen', rev = 2 WHERE id = 1")
    _refused(db, f"UPDATE receipts SET {SEEN}, decision = 'watch' WHERE id = 1", (LATER,))
    _refused(db, "UPDATE covers SET state = 'ended', ended_at = ?, rev = 2 WHERE id = 1", (LATER,))
    null_owner = SEED["monitors"].replace("(1, 10,", "(3, NULL,").replace("(2, 10,", "(4, 10,")
    _refused(db, null_owner, (SET_AT, SET_AT))
    for kind in ("no_data", "correction"):
        _refused(
            db,
            """
            INSERT INTO alerts (monitor_id, kind, freshness, stale, raised_at)
            VALUES (1, ?, 'overdue', 1, ?)
            """,
            (kind, LATER),
        )


def test_one_no_data_per_gap_in_the_schema(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    indexes = db.execute("PRAGMA index_list('alerts')").fetchall()
    partial_unique = [name for _, name, unique, _, partial in indexes if unique and partial]
    assert len(partial_unique) == 1
    columns = db.execute("SELECT name FROM pragma_index_info(?)", partial_unique).fetchall()
    assert columns == [("monitor_id",), ("gap_expected_at",)]

    insert = """
        INSERT INTO alerts (monitor_id, kind, gap_expected_at, freshness, stale, raised_at)
        VALUES (?, 'no_data', ?, 'overdue', 1, ?)
    """
    new_due = "2026-12-16T18:00:00+00:00"
    raised = "2026-12-16T18:00:01+00:00"
    db.execute(insert, (1, DUE, raised))
    for verb in ("INSERT INTO", "INSERT OR REPLACE INTO", "REPLACE INTO"):
        _refused(db, insert.replace("INSERT INTO", verb), (1, DUE, raised))
    db.execute(insert, (2, DUE, raised))
    db.execute(insert, (1, new_due, raised))
    gaps = db.execute(
        "SELECT monitor_id, gap_expected_at FROM alerts WHERE kind = 'no_data' ORDER BY id"
    ).fetchall()
    assert gaps == [(1, DUE), (2, DUE), (1, new_due)]


def test_update_or_replace_cannot_collide(recorded_db: sqlite3.Connection) -> None:
    db = recorded_db
    db.execute("PRAGMA foreign_keys = OFF")
    for table in EXPECTED_TABLES:
        _refused(db, f"UPDATE OR REPLACE {table} SET rowid = 2 WHERE rowid = 1")
    _refused(
        db,
        f"UPDATE OR REPLACE receipts SET {SEEN}, recipient_id = 10 WHERE id = 2",
        (LATER,),
    )
    db.execute(INSERT_OWNER_RECEIPT, (SET_AT,))
    for sql, params in KEY_COLLISIONS:
        _refused(db, sql, params)


# The slice 5 modules, in the File map of docs/superpowers/plans/2026-12-14-iq-slice-5.md;
# its Global constraints bar the six statements from these modules only.
SLICE_5_MODULES = (
    "src/deploy_workflow/iq/values.py",
    "src/deploy_workflow/iq/feeds.py",
    "src/deploy_workflow/iq/monitors.py",
    "src/deploy_workflow/iq/offers.py",
    "src/deploy_workflow/iq/alerts_schema.py",
    "src/deploy_workflow/iq/alerts.py",
    "src/deploy_workflow/iq/covers.py",
    "src/deploy_workflow/iq/cover_store.py",
    "src/deploy_workflow/iq/morning.py",
    "react_frontend/iq_feeds.py",
)
# PR 5-7 is not yet merged: these two may be absent until it lands.
HELD_MODULES = frozenset(
    {"src/deploy_workflow/iq/covers.py", "src/deploy_workflow/iq/cover_store.py"}
)


@pytest.mark.usefixtures("recorded_db")
def test_modules_hold_no_delete_replace_or_drop() -> None:
    root = Path(__file__).resolve().parents[1]
    listed = [root / name for name in SLICE_5_MODULES]
    modules = [path for path in listed if path.is_file()]
    assert modules
    missing = {path.relative_to(root).as_posix() for path in listed if not path.is_file()}
    assert missing <= HELD_MODULES, missing - HELD_MODULES
    prohibited = re.compile(
        r"""
        \b(?:DELETE\s+FROM|INSERT\s+OR\s+REPLACE|REPLACE\s+INTO|
        UPDATE\s+OR\s+REPLACE|DROP\s+TABLE|DROP\s+TRIGGER)\b
        """,
        re.IGNORECASE | re.VERBOSE,
    )
    for module in modules:
        assert prohibited.search(module.read_text(encoding="utf-8")) is None, module

"""Frozen cases VS-7, VS-10, VS-11, VS-12 and VS-15 for the IQ skill verification table."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pytest

SKILL = "leveraged-loans/loan-terms"
OTHER = "leveraged-loans/amendment-check"
SD, MD, KS, OS = "a1" * 32, "b2" * 32, "c3" * 32, "d4" * 32
LATER = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
AT = "2026-12-18T09:30:00+00:00"
LATER_AT = "2026-12-18T11:00:00+00:00"
RAT = "2026-12-18T09:29:59+00:00"
REASON = "The independent key was reproduced."
WAIT = 10

ROW = {
    "skill": SKILL,
    "n": 1,
    "skill_digest": SD,
    "method_digest": MD,
    "skill_author": 11,
    "key_sha256": KS,
    "key_author": 12,
    "reproduced_skill_digest": SD,
    "reproduced_method_digest": MD,
    "reproduced_key_sha256": KS,
    "output_sha256": OS,
    "passed": 1,
    "reproduced_at": RAT,
    "approved_by": 7,
    "approved_at": AT,
    "reason": REASON,
    "withdrawn_by": None,
    "withdrawn_at": None,
    "withdrawn_reason": None,
}
E = "e5" * 32
ALT = {
    "skill": "leveraged-loans/sponsor-profile",
    "n": 9,
    "skill_digest": E,
    "method_digest": E,
    "skill_author": 13,
    "key_sha256": E,
    "key_author": 14,
    "reproduced_skill_digest": E,
    "reproduced_method_digest": E,
    "reproduced_key_sha256": E,
    "output_sha256": E,
    "passed": 0,
    "reproduced_at": "2026-12-18T08:00:00+00:00",
    "approved_by": 8,
    "approved_at": LATER_AT,
    "reason": "Other.",
    "withdrawn_by": 8,
    "withdrawn_at": LATER_AT,
    "withdrawn_reason": "Other.",
}
WITHDRAWAL = ("withdrawn_by", "withdrawn_at", "withdrawn_reason")
COLS = (
    "skill_digest, method_digest, skill_author, key_sha256, key_author, reproduced_skill_digest,"
    " reproduced_method_digest, reproduced_key_sha256, output_sha256, passed, reproduced_at,"
    " approved_by, approved_at, reason"
)
VALS = (
    ":skill_digest, :method_digest, :skill_author, :key_sha256, :key_author,"
    " :reproduced_skill_digest, :reproduced_method_digest, :reproduced_key_sha256,"
    " :output_sha256, :passed, :reproduced_at, :approved_by, :approved_at, :reason"
)
SET_WITHDRAWN = (
    "SET withdrawn_by = 7, withdrawn_at = '2026-12-18T11:00:00+00:00', withdrawn_reason = 'Gone.'"
)


def _made(sv, tmp_path: Path, name: str = "iq.db") -> Path:
    path = tmp_path / name
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        sv.create_tables(db)
    return path


@contextmanager
def _db(path: Path, timeout: float = WAIT) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path, isolation_level=None, timeout=timeout)) as db:
        yield db


def _rows(db: sqlite3.Connection) -> list[tuple]:
    return db.execute("SELECT * FROM skill_verifications ORDER BY skill, n").fetchall()


def _put(db: sqlite3.Connection, **over) -> None:
    row = ROW | over
    db.execute(
        f"INSERT INTO skill_verifications ({', '.join(row)})"
        f" VALUES ({', '.join(':' + k for k in row)})",
        row,
    )


def _seed(db: sqlite3.Connection) -> None:
    """(SKILL, 1) withdrawn; (SKILL, 2) live with methods; (OTHER, 1) live with no method."""
    _put(db)
    _put(db, n=2)
    _put(db, skill=OTHER, method_digest=None, reproduced_method_digest=None)
    db.execute(f"UPDATE skill_verifications {SET_WITHDRAWN} WHERE skill = ? AND n = 1", (SKILL,))


def _refused(db, statement, params=(), error=sqlite3.IntegrityError, match=None) -> None:
    before = _rows(db)
    with pytest.raises(error, match=match):
        db.execute(statement, params)
    assert _rows(db) == before


def test_vs7_no_row_is_deleted_or_rewritten(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _seed(db)
        for skill, n in ((SKILL, 1), (SKILL, 2), (OTHER, 1)):
            _refused(db, "DELETE FROM skill_verifications WHERE skill = ? AND n = ?", (skill, n))
        for column, value in ALT.items():
            statement = f"UPDATE skill_verifications SET {column} = ? WHERE skill = ? AND n = 1"
            _refused(db, statement, (value, SKILL))
        _refused(
            db, f"UPDATE skill_verifications {SET_WITHDRAWN} WHERE skill = ? AND n = 1", (SKILL,)
        )
        unset = "SET withdrawn_by = NULL, withdrawn_at = NULL, withdrawn_reason = NULL"
        _refused(db, f"UPDATE skill_verifications {unset} WHERE skill = ? AND n = 1", (SKILL,))
        # A live row is refused any update that is not the one withdrawal, even a no-op.
        for noop in ("SET reason = reason", unset):
            statement = f"UPDATE skill_verifications {noop} WHERE skill = ? AND n = 2"
            _refused(db, statement, (SKILL,), match="update refused")
        for column in set(ALT) - set(WITHDRAWAL):
            statement = f"UPDATE skill_verifications SET {column} = ? WHERE skill = ? AND n = 2"
            _refused(db, statement, (ALT[column], SKILL))
            # The same change with a whole withdrawal: only the guard's per-column terms refuse it.
            combined = (
                f"UPDATE skill_verifications {SET_WITHDRAWN}, {column} = ?"
                " WHERE skill = ? AND n = 2"
            )
            _refused(db, combined, (ALT[column], SKILL), match="update refused")
        for columns in [
            WITHDRAWAL[:1],
            WITHDRAWAL[1:2],
            WITHDRAWAL[2:],
            WITHDRAWAL[:2],
            WITHDRAWAL[1:],
            WITHDRAWAL[::2],
        ]:
            sets = ", ".join(f"{column} = ?" for column in columns)
            statement = f"UPDATE skill_verifications SET {sets} WHERE skill = ? AND n = 2"
            _refused(db, statement, (*(ALT[c] for c in columns), SKILL))
        everything = (
            f"UPDATE skill_verifications {SET_WITHDRAWN}, reason = 'Edited.'"
            " WHERE skill = ? AND n = 2"
        )
        _refused(db, everything, (SKILL,))


def test_vs7_a_method_digest_cannot_be_set_or_nulled(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _seed(db)
        cases = [
            ("method_digest", "NULL", SKILL, 2),
            ("reproduced_method_digest", "NULL", SKILL, 2),
            ("method_digest", f"'{E}'", OTHER, 1),
            ("reproduced_method_digest", f"'{E}'", OTHER, 1),
        ]
        for column, value, skill, n in cases:
            where = "WHERE skill = ? AND n = ?"
            _refused(db, f"UPDATE skill_verifications SET {column} = {value} {where}", (skill, n))
            combined = f"UPDATE skill_verifications {SET_WITHDRAWN}, {column} = {value} {where}"
            _refused(db, combined, (skill, n))


def test_vs7_an_insert_cannot_replace_a_row_or_skip_a_number(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _seed(db)
        before = _rows(db)
        for over in (
            {"n": 2},
            {"n": 4},
            {"n": 3, "withdrawn_by": 7, "withdrawn_at": LATER_AT, "withdrawn_reason": "x"},
            {"n": 3, "withdrawn_by": 7},
            {"skill": OTHER, "n": 3},
            {"skill": "leveraged-loans/sponsor-profile", "n": 2},
        ):
            with pytest.raises(sqlite3.IntegrityError):
                _put(db, **over)
        replace = f"INSERT OR REPLACE INTO skill_verifications (skill, n, {COLS})"
        _refused(db, f"{replace} VALUES (:skill, 2, {VALS})", ROW, match="insert refused")
        assert _rows(db) == before
        _put(db, n=3)
        assert len(_rows(db)) == len(before) + 1


def test_vs7_no_conflict_clause_removes_or_rekeys_a_row(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    row_id = sqlite3.OperationalError
    withdraw = (
        "withdrawn_by = 7, withdrawn_at = '2026-12-18T11:00:00+00:00', withdrawn_reason = 'x'"
    )
    insert = f"INSERT INTO skill_verifications (skill, n, {COLS}) VALUES (:skill, 2, {VALS})"
    upd = "UPDATE OR REPLACE skill_verifications SET"
    at2 = "WHERE skill = :skill AND n = 2"
    other = "skill = 'leveraged-loans/amendment-check'"
    cases = [
        (
            (
                f"INSERT OR REPLACE INTO skill_verifications (rowid, skill, n, {COLS})"
                f" VALUES (1, :skill, 3, {VALS})"
            ),
            row_id,
        ),
        (
            f"{upd} rowid = 1, {withdraw} {at2}",
            row_id,
        ),
        (
            f"{upd} _rowid_ = 1, {withdraw} {at2}",
            row_id,
        ),
        (
            f"{upd} oid = 1, {withdraw} {at2}",
            row_id,
        ),
        (f"{upd} n = 1 {at2}", None),
        (
            f"{upd} n = 1, {withdraw} {at2}",
            None,
        ),
        (
            f"{upd} {other}, n = 1 {at2}",
            None,
        ),
        (
            f"{upd} {other}, n = 1, {withdraw} {at2}",
            None,
        ),
        (f"REPLACE INTO skill_verifications (skill, n, {COLS}) VALUES (:skill, 2, {VALS})", None),
        (f"{insert} ON CONFLICT (skill, n) DO UPDATE SET reason = 'x'", None),
        (f"{insert} ON CONFLICT (skill, n) DO UPDATE SET {withdraw}", None),
        (f"{insert} ON CONFLICT (skill, n) DO NOTHING", None),
        (
            (
                f"INSERT OR REPLACE INTO skill_verifications (skill, n, {COLS})"
                f" VALUES (:skill, 3, {VALS.replace(':skill_author', 'NULL')})"
            ),
            None,
        ),
    ]
    with _db(_made(sv, tmp_path)) as db:
        _seed(db)
        for statement, error in cases:
            _refused(db, statement, ROW, error or sqlite3.IntegrityError)
    accepted = (
        f"UPDATE OR REPLACE skill_verifications SET {withdraw} WHERE skill = :skill AND n = 2"
    )
    with _db(_made(sv, tmp_path, "fresh.db")) as db:
        _seed(db)
        db.execute(accepted, ROW)
        assert [row[16] for row in _rows(db)] == [None, 7, 7]


def test_vs7_the_one_accepted_update_is_a_whole_withdrawal_of_a_live_row(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _seed(db)
        before = _rows(db)
        db.execute(
            f"UPDATE skill_verifications {SET_WITHDRAWN} WHERE skill = ? AND n = 2", (SKILL,)
        )
        after = _rows(db)
        assert after[:2] == before[:2]
        assert after[2][:16] == before[2][:16]
        assert after[2][16:] == (7, LATER_AT, "Gone.")


def test_vs7_a_refused_multi_row_update_changes_no_row(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _put(db)
        _put(db, n=2)
        _put(db, n=3)
        db.execute(f"UPDATE skill_verifications {SET_WITHDRAWN} WHERE n = 2")
        _refused(db, f"UPDATE skill_verifications {SET_WITHDRAWN}")
        assert [row[18] for row in _rows(db)] == [None, "Gone.", None]


def test_vs10_author_and_actor_columns_are_required_account_ids(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for column in ("skill_author", "key_author", "approved_by"):
            for value in (None, 0, -1, 1.5, "eleven"):
                with pytest.raises(sqlite3.IntegrityError, match="^(CHECK|NOT NULL) constraint"):
                    _put(db, **{column: value})
        assert _rows(db) == []


def test_vs10_a_nul_inside_a_skill_or_digest_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for column in ("skill", *DIGESTS):
            good = ROW[column]
            assert isinstance(good, str)
            for value in (good + "\x00junk", good + "\x00", good + "\x00X Y"):
                with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                    _put(db, **{column: value})
        assert _rows(db) == []
        _put(db)


DIGESTS = (
    "skill_digest", "method_digest", "key_sha256", "reproduced_skill_digest",
    "reproduced_method_digest", "reproduced_key_sha256", "output_sha256",
)  # fmt: skip


def test_vs10_each_digest_column_is_64_lowercase_hex(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for column in DIGESTS:
            for value in ("a" * 63, "A" * 64):
                with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                    _put(db, **{column: value})
        for column in set(DIGESTS) - {"method_digest", "reproduced_method_digest"}:
            with pytest.raises(sqlite3.IntegrityError, match="^NOT NULL constraint failed"):
                _put(db, **{column: None})
        assert _rows(db) == []


def test_vs10_passed_is_zero_or_one(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for value in (2, -1, "yes"):
            with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                _put(db, passed=value)
        assert _rows(db) == []


def test_vs10_a_blank_reason_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for value in ("", "   ", " \t\n"):
            with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                _put(db, reason=value)
        assert _rows(db) == []


def test_vs10_a_withdrawal_by_account_zero_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _put(db)
        bad = (
            "SET withdrawn_by = 0, withdrawn_at = '2026-12-18T11:00:00+00:00',"
            " withdrawn_reason = 'x'"
        )
        _refused(db, f"UPDATE skill_verifications {bad}", match="^CHECK constraint failed")
        assert db.execute(
            "SELECT withdrawn_by, withdrawn_at, withdrawn_reason FROM skill_verifications"
        ).fetchall() == [(None, None, None)]


def test_vs10_skill_and_the_three_times_are_text(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for skill in (
            SKILL.encode(), "leveraged-loans", "a/b/c", "Leveraged-loans/loan-terms",
            "leveraged-loans/", "/loan-terms", "-a/b", "a/-b", "a//b", "a b/c",
        ):  # fmt: skip
            with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                _put(db, skill=skill)
        for column in ("reproduced_at", "approved_at"):
            with pytest.raises(sqlite3.IntegrityError, match="^CHECK constraint failed"):
                _put(db, **{column: b"2026-12-18T09:30:00+00:00"})
        assert _rows(db) == []
        _put(db)
        blob = "SET withdrawn_by = 7, withdrawn_at = x'3230323662', withdrawn_reason = 'x'"
        _refused(db, f"UPDATE skill_verifications {blob}", match="^CHECK constraint failed")


def _objects(db: sqlite3.Connection) -> list[tuple]:
    return db.execute(
        "SELECT name FROM sqlite_master WHERE name LIKE 'skill_verifications%' "
        "OR tbl_name = 'skill_verifications'"
    ).fetchall()


def test_vs11_create_tables_is_the_callers_transaction_and_slice_0_still_opens_the_file(
    tmp_path: Path,
) -> None:
    import deploy_workflow.iq.skill_verifications
    import deploy_workflow.iq.store

    sv = deploy_workflow.iq.skill_verifications
    store = deploy_workflow.iq.store
    tmp_path.chmod(0o700)
    first = store.Store(tmp_path)
    new = store.NewInput(
        "note", 1, "Spoke to management", "P1", "2025-06-30", "p1", "public", "public"
    )
    first.add("id:xp", new, now=LATER)
    with _db(tmp_path / store.FILE) as db:
        meta = db.execute("SELECT key, value FROM meta ORDER BY key").fetchall()
        db.execute("BEGIN")
        sv.create_tables(db)
        db.execute("ROLLBACK")
        assert _objects(db) == []
        db.execute("BEGIN")
        sv.create_tables(db)
        db.execute("COMMIT")
        kinds = db.execute(
            "SELECT type FROM sqlite_master WHERE name = 'skill_verifications'"
        ).fetchall()
        assert kinds == [("table",)]
        assert db.execute("SELECT key, value FROM meta ORDER BY key").fetchall() == meta
    (row,) = store.Store(tmp_path).snapshot(frozenset()).inputs
    assert row.text == "Spoke to management"


def test_vs12_the_ddl_meets_the_installers_family_rules() -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    assert isinstance(sv.DDL, tuple) and sv.DDL
    starts = ("CREATE TABLE ", "CREATE INDEX ", "CREATE UNIQUE INDEX ", "CREATE TRIGGER ")
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        for statement in sv.DDL:
            assert isinstance(statement, str) and statement.lstrip().startswith(starts)
            db.execute(statement)
        master = db.execute("SELECT type, name, tbl_name FROM sqlite_master").fetchall()
        assert "view" not in {kind for kind, _, _ in master}
        tables = [
            name for kind, name, _ in master if kind == "table" and not name.startswith("sqlite_")
        ]
        assert tables == ["skill_verifications"]
        assert {tbl for kind, _, tbl in master if kind in ("index", "trigger")} == {
            "skill_verifications"
        }
        theirs = {
            "meta",
            "topics",
            "topic_moves",
            "inputs",
            "run_marks",
            "inputs_by_topic",
            "one_review",
            "one_run_mark",
        }
        for _, name, _ in master:
            assert name == name.lower() and name not in theirs
            assert not name.startswith(
                tuple(
                    f"sqlite_autoindex_{t}_"
                    for t in ("meta", "topics", "topic_moves", "inputs", "run_marks")
                )
            )
        with pytest.raises(sqlite3.OperationalError):
            db.execute("SELECT rowid FROM skill_verifications")
        listed = db.execute(
            "SELECT \"unique\", origin FROM pragma_index_list('skill_verifications')"
        ).fetchall()
        assert [row for row in listed if row[0] == 1] == [(1, "pk")]
        defaults = db.execute(
            "SELECT dflt_value FROM pragma_table_info('skill_verifications')"
        ).fetchall()
        assert {row[0] for row in defaults} == {None}


def test_vs12_create_tables_runs_the_ddl_and_nothing_else() -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    master = "SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY name"
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        sv.create_tables(db)
        db.set_trace_callback(None)
        made = db.execute(master).fetchall()
    assert seen == list(sv.DDL)
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        for statement in sv.DDL:
            db.execute(statement)
        assert db.execute(master).fetchall() == made


def test_vs15_the_table_refuses_a_row_whose_approver_is_an_author(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    insert = f"INSERT INTO skill_verifications (skill, n, {COLS}) VALUES (:skill, 1, {VALS})"
    with _db(_made(sv, tmp_path)) as db:
        for approver in (11, 12):
            with pytest.raises(sqlite3.IntegrityError) as refused:
                db.execute(insert, ROW | {"approved_by": approver})
            assert str(refused.value).startswith("CHECK constraint failed")
            assert _rows(db) == []
        db.execute(insert, ROW | {"approved_by": 7})
        # Part 1 has no `records`; the stored row is read by SQL. Part 2 reads it back through it.
        assert db.execute(
            "SELECT skill, n, approved_by, skill_author, key_author FROM skill_verifications"
        ).fetchall() == [(SKILL, 1, 7, 11, 12)]

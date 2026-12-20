"""Acceptance tests for IQ theme_claims and theme_drawn persistence (Task 3-6b)."""

from __future__ import annotations

import ast
import inspect
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast
from unittest import mock

import pytest

from deploy_workflow.iq import claims, theme_claims, theme_evidence, theme_sheet
from deploy_workflow.iq.store import FILE, Store

PIN_P = claims.PinnedRun("run-p", "a" * 64)
END = date(2025, 12, 31)
QUARTER = theme_sheet.Quarter(2025, 4)
CRITERIA = (
    theme_sheet.Criterion("net leverage", "x", "FY", "lower_first"),
    theme_sheet.Criterion("interest cover", "x", "FY", "higher_first"),
)
ORDER = ("id:p", "id:q")
SOURCED = theme_evidence.ThemeClaim(
    claims.Sourced("c-z", PIN_P, "p-lev", "Example P", "net leverage", "FY2025", "x", "5.1"),
    "id:p",
    None,
    "FY",
    END,
)
DERIVED = theme_evidence.ThemeClaim(
    claims.Derived(
        "c-a", "diff", ("c-z", "c-x"), "Example P", "net leverage", ("FY2025", "FY2024"), "x", "0.4"
    ),
    "id:p",
    None,
    None,
    None,
)
ACCEPTED = theme_evidence.ThemeClaim(
    claims.Accepted("c-m", "Covenant headroom stated", 7), "id:q", "interest cover", None, None
)
ACCEPTED_ANON = theme_evidence.ThemeClaim(
    claims.Accepted("c-b", "Unassigned accepted claim", None), "id:q", "net leverage", None, None
)
SAMPLE_ROWS = (SOURCED, DERIVED, ACCEPTED, ACCEPTED_ANON)


@pytest.fixture
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    return tmp_path / FILE


@contextmanager
def _write(path: Path, *, row_factory: Any = None) -> Iterator[sqlite3.Connection]:
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = row_factory
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield db


def _ro_query(path: Path, sql: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        return db.execute(sql, params).fetchall()


def _claims_snapshot(path: Path) -> list[tuple[object, ...]]:
    return _ro_query(
        path,
        "SELECT version_id, position, claim_id, kind, body, issuer_key, metric,"
        " period_kind, period_end FROM theme_claims ORDER BY version_id, position",
    )


def test_r48_save_and_read_round_trip_in_position_order(db_path: Path) -> None:
    with _write(db_path) as db:
        theme_claims.save(db, 1, SAMPLE_ROWS)
        theme_claims.save(db, 2, (ACCEPTED,))

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read(ro, 99) == ()
        got = theme_claims.read(ro, 1)
        assert got == SAMPLE_ROWS
        assert [type(item.claim) for item in got] == [
            claims.Sourced,
            claims.Derived,
            claims.Accepted,
            claims.Accepted,
        ]
        assert got[0].period_end == END and type(got[0].period_end) is date
        assert theme_claims.read(ro, 2) == (ACCEPTED,)
        ro.row_factory = sqlite3.Row
        assert theme_claims.read(ro, 1) == SAMPLE_ROWS


def test_r48_save_requires_transaction_and_rejects_second_save(db_path: Path) -> None:
    with closing(sqlite3.connect(db_path)) as db:
        assert not db.in_transaction
        with pytest.raises(ValueError):
            theme_claims.save(db, 1, SAMPLE_ROWS)
    assert _claims_snapshot(db_path) == []

    with _write(db_path, row_factory=sqlite3.Row) as db:
        theme_claims.save(db, 1, SAMPLE_ROWS)
    before = _claims_snapshot(db_path)

    with closing(sqlite3.connect(db_path)) as db:
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises((ValueError, sqlite3.IntegrityError)):
            theme_claims.save(db, 1, (ACCEPTED,))
        db.commit()
    assert _claims_snapshot(db_path) == before


_EvilInt = type("_EvilInt", (int,), {})
_BadStr = type("_BadStr", (str,), {})


def test_r48_save_rejects_invalid_inputs_without_partial_writes(db_path: Path) -> None:
    tc = theme_evidence.ThemeClaim
    bad_dt = tc(SOURCED.claim, "id:p", None, "FY", cast(Any, datetime(2025, 12, 31, tzinfo=UTC)))
    bad_cases = (
        (0, SAMPLE_ROWS),
        (_EvilInt(1), SAMPLE_ROWS),
        (1, (SOURCED, tc(claims.Accepted("c-z", "Dup", 7), "id:q", "net leverage", None, None))),
        (1, (SOURCED, bad_dt)),
        (1, (SOURCED, tc(SOURCED.claim, "id:p", None, "half_year", None))),
        (1, (SOURCED, tc(cast(Any, object()), "id:p", None, None, None))),
        (1, (tc(claims.Accepted("c-s", "\ud800", None), "id:q", "m", None, None),)),
        (1, (tc(claims.Accepted("c-e", "ok", _EvilInt(7)), "id:q", "m", None, None),)),
        (1, (tc(ACCEPTED.claim, "id:q", None, None, None),)),
        (1, (tc(ACCEPTED.claim, "id:q", "", None, None),)),
        (1, (tc(ACCEPTED.claim, "id:q", "m", "FY", None),)),
        (1, (tc(SOURCED.claim, "id:p", "net leverage", "FY", END),)),
        (1, (tc(DERIVED.claim, "id:p", None, "FY", None),)),
    )
    for version_id, bad_rows in bad_cases:
        with _write(db_path) as db, pytest.raises(ValueError):
            theme_claims.save(db, version_id, bad_rows)
    assert _claims_snapshot(db_path) == []


def test_r49_corrupt_claim_row_raises_version_id_only(db_path: Path) -> None:
    acc = "UPDATE theme_claims SET kind='accepted', body="
    corrupt_sql = (
        ("UPDATE theme_claims SET kind = 'bogus'", 0),
        ("UPDATE theme_claims SET kind = 'sourced', body = '{not-json'", 0),
        ("UPDATE theme_claims SET kind = 'sourced', body = '[]'", 0),
        ("UPDATE theme_claims SET kind = 'sourced', body = '{\"address\":\"x\"}'", 0),
        (f"{acc}'{{\"statement\":\"secret text\",\"accepted_by\":true}}'", 2),
        ("UPDATE theme_claims SET kind = 'sourced', period_kind = 'H1'", 0),
        ("UPDATE theme_claims SET kind = 'sourced', period_end = '20251231'", 0),
        (
            "UPDATE theme_claims SET kind = 'derived',"
            " body = '{\"statement\":\"s\",\"accepted_by\":1}'",
            1,
        ),
        ("UPDATE theme_claims SET body = CAST(X'534543524554FF' AS TEXT)", 0),
        ("UPDATE theme_claims SET issuer_key = CAST(X'534543524554FF' AS TEXT)", 0),
        ("UPDATE theme_claims SET position = CAST(X'534543524554FF' AS TEXT)", 0),
        (f"{acc}'{{\"statement\":\"\\ud800\",\"accepted_by\":null}}'", 2),
        (f"{acc}'{{\"statement\":\"s\",\"statement\":\"x\",\"accepted_by\":null}}'", 2),
        *((f"{acc}'{{\"statement\":\"s\",\"accepted_by\":{c}}}'", 2) for c in ("NaN", "Infinity")),
        *((f"UPDATE theme_claims SET position = {p}", i) for p, i in ((-1, 0), (9, 1), (4, 0))),
        ("UPDATE theme_claims SET metric = NULL", 2),
        ("UPDATE theme_claims SET metric = ''", 2),
        ("UPDATE theme_claims SET period_kind = 'FY'", 2),
        ("UPDATE theme_claims SET metric = 'net leverage'", 0),
        ("UPDATE theme_claims SET period_kind = 'FY'", 1),
    )
    for sql, position in corrupt_sql:
        with _write(db_path) as db:
            db.execute("DELETE FROM theme_claims")
            theme_claims.save(db, 42, SAMPLE_ROWS)
        with closing(sqlite3.connect(db_path)) as db, db:
            if "position = CAST" not in sql:
                db.execute("PRAGMA ignore_check_constraints = ON")
            db.execute(f"{sql} WHERE version_id = 42 AND position = ?", (position,))
        with (
            closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro,
            pytest.raises(ValueError) as caught,
        ):
            theme_claims.read(ro, 42)
        assert str(caught.value) == "42"
        assert caught.value.__cause__ is None


def test_r49_no_function_updates_or_deletes_theme_claims(db_path: Path) -> None:
    public_funcs = {
        name
        for name, obj in inspect.getmembers(theme_claims, inspect.isfunction)
        if not name.startswith("_") and obj.__module__ == theme_claims.__name__
    }
    assert public_funcs == {"save", "read", "record_drawn", "read_drawn"}

    tree = ast.parse(Path(inspect.getfile(theme_claims)).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            upper = node.value.upper()
            assert not ("THEME_CLAIMS" in upper and ("UPDATE" in upper or "DELETE" in upper))

    executed: list[str] = []
    with _write(db_path) as db:
        db.set_trace_callback(executed.append)
        theme_claims.save(db, 1, SAMPLE_ROWS)
        theme_claims.read(db, 1)
        theme_claims.record_drawn(db, 1, "digest-1", CRITERIA, QUARTER, ORDER, ("c-z", "c-a"))
        theme_claims.record_drawn(db, 1, "digest-2", CRITERIA, QUARTER, ORDER, ("c-m",))
        theme_claims.read_drawn(db, 1)
        db.set_trace_callback(None)
    for sql in executed:
        upper = sql.upper()
        assert not ("THEME_CLAIMS" in upper and ("UPDATE" in upper or "DELETE" in upper))


def test_r56_record_and_read_drawn_round_trip_and_replace(db_path: Path) -> None:
    with _write(db_path) as db:
        theme_claims.save(db, 1, SAMPLE_ROWS)
    claims_before = _claims_snapshot(db_path)

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read_drawn(ro, 1) is None

    with _write(db_path) as db:
        theme_claims.record_drawn(db, 1, "d1", CRITERIA, QUARTER, ORDER, ("c-z", "c-a", "c-m"))
    first = theme_claims.DrawnRecord("d1", CRITERIA, QUARTER, ORDER, ("c-a", "c-m", "c-z"))
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read_drawn(ro, 1) == first

    criteria_two = (CRITERIA[0],)
    with _write(db_path) as db:
        theme_claims.record_drawn(db, 1, "d2", criteria_two, QUARTER, ("id:q",), ("c-m",))
    second = theme_claims.DrawnRecord("d2", criteria_two, QUARTER, ("id:q",), ("c-m",))
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        ro.row_factory = sqlite3.Row
        assert theme_claims.read_drawn(ro, 1) == second
    assert _ro_query(db_path, "SELECT COUNT(*) FROM theme_drawn WHERE version_id = 1") == [(1,)]
    assert _claims_snapshot(db_path) == claims_before


def test_r56_record_drawn_requires_transaction_and_preserves_on_rollback(db_path: Path) -> None:
    with _write(db_path) as db:
        theme_claims.save(db, 1, SAMPLE_ROWS)
        theme_claims.record_drawn(db, 1, "d2", (CRITERIA[0],), QUARTER, ("id:q",), ("c-m",))
    claims_before = _claims_snapshot(db_path)
    expected = theme_claims.DrawnRecord("d2", (CRITERIA[0],), QUARTER, ("id:q",), ("c-m",))

    with closing(sqlite3.connect(db_path)) as db:
        assert not db.in_transaction
        with pytest.raises(ValueError):
            theme_claims.record_drawn(db, 1, "d1", CRITERIA, QUARTER, ORDER, ("c-z",))

    class Faulty(sqlite3.Connection):
        def execute(self, statement: str, *args: Any) -> sqlite3.Cursor:
            if "theme_drawn" in statement and "INSERT" in statement.upper():
                raise sqlite3.OperationalError("injected")
            return super().execute(statement, *args)

    with (
        pytest.raises(sqlite3.OperationalError),
        closing(sqlite3.connect(db_path, factory=Faulty)) as db,
        db,
    ):
        db.execute("BEGIN IMMEDIATE")
        theme_claims.record_drawn(db, 1, "d3", CRITERIA, QUARTER, ORDER, ("c-a",))

    with _write(db_path) as db:
        for vid, d, pk, dr, ord_, ids in (
            (_EvilInt(1), "d", "FY", "lower_first", ORDER, ("c-a",)),
            (1, "\ud800", "FY", "lower_first", ORDER, ("c-a",)),
            (1, "d", _BadStr("FY"), "lower_first", ORDER, ("c-a",)),
            (1, "d", "FY", _BadStr("lower_first"), ORDER, ("c-a",)),
            (1, "d", "FY", "lower_first", ("id:p", "id:p"), ("c-a",)),
            (1, "d", "FY", "lower_first", ORDER, ("c-a", "c-a")),
        ):
            crit = (theme_sheet.Criterion("m", "x", pk, cast(Any, dr)),)
            with pytest.raises(ValueError):
                theme_claims.record_drawn(db, vid, d, crit, QUARTER, ord_, ids)

    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro:
        assert theme_claims.read_drawn(ro, 1) == expected
    assert _claims_snapshot(db_path) == claims_before


def test_r56_corrupt_drawn_row_raises_version_id_only(db_path: Path) -> None:
    base = {
        "criteria": [["net leverage", "x", "FY", "lower_first"]],
        "quarter": [2025, 4],
        "order": ["id:p"],
        "claim_ids": ["c-a"],
    }
    corrupt_rows = (
        ("", json.dumps(base)),
        ("d1", "{bad-json"),
        ("d1", "[]"),
        ("d1", "{}"),
        ("d1", json.dumps({**base, "criteria": [["net leverage", "x", "H1", "lower_first"]]})),
        ("d1", json.dumps({**base, "criteria": [["net leverage", "x", "FY", "sideways"]]})),
        ("d1", json.dumps({**base, "quarter": [2025, 5]})),
        ("d1", json.dumps({**base, "quarter": [True, 4]})),
        ("d1", json.dumps({**base, "order": [123]})),
        ("d1", json.dumps({**base, "claim_ids": ["c-z", "c-a"]})),
        ("d1", json.dumps({**base, "order": ["id:p", "id:p"]})),
        ("d1", json.dumps({**base, "claim_ids": ["c-a", "c-a"]})),
        ("d1", json.dumps({**base, "claim_ids": ["x"]}).replace('"x"', '"\\ud800"')),
    )
    for draft, body in corrupt_rows:
        with _write(db_path) as db:
            db.execute(
                "INSERT OR REPLACE INTO theme_drawn (version_id, draft, body) VALUES (7, ?, ?)",
                (draft, body),
            )
        with (
            closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro,
            pytest.raises(ValueError) as caught,
        ):
            theme_claims.read_drawn(ro, 7)
        assert str(caught.value) == "7"
        assert caught.value.__cause__ is None


def test_r48_r49_savepoint_dup_id_and_recursion_error(db_path: Path) -> None:
    with _write(db_path) as db:
        db.execute(
            "CREATE TRIGGER mid_abort BEFORE INSERT ON theme_claims WHEN NEW.position = 1"
            " BEGIN SELECT RAISE(ABORT, 'mid'); END"
        )
        with pytest.raises(sqlite3.IntegrityError):
            theme_claims.save(db, 1, SAMPLE_ROWS)
        with pytest.raises(sqlite3.OperationalError, match="no such savepoint"):
            db.execute("RELEASE SAVEPOINT iq_theme_claims_save")
        db.execute(
            "INSERT OR REPLACE INTO theme_drawn (version_id, draft, body)"
            " VALUES (7, 'd1', CAST(X'534543524554FF' AS TEXT))"
        )
    assert _claims_snapshot(db_path) == []
    with (
        closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)) as ro,
        pytest.raises(ValueError) as c0,
    ):
        theme_claims.read_drawn(ro, 7)
    assert str(c0.value) == "7" and c0.value.__cause__ is None

    with closing(sqlite3.connect(":memory:")) as mem:
        mem.execute(
            "CREATE TABLE theme_claims (version_id INT, position INT, claim_id TEXT, kind TEXT,"
            " body TEXT, issuer_key TEXT, metric TEXT, period_kind TEXT, period_end TEXT)"
        )
        mem.execute("BEGIN IMMEDIATE")
        theme_claims.save(mem, 42, (ACCEPTED,))
        with (
            mock.patch.object(theme_claims.json, "loads", side_effect=RecursionError),
            pytest.raises(ValueError) as c1,
        ):
            theme_claims.read(mem, 42)
        mem.execute(
            "INSERT INTO theme_claims SELECT version_id, 1, claim_id, kind, body,"
            " issuer_key, metric, period_kind, period_end FROM theme_claims"
        )
        with pytest.raises(ValueError) as c2:
            theme_claims.read(mem, 42)
        assert str(c1.value) == "42" and c1.value.__cause__ is None
        assert str(c2.value) == "42" and c2.value.__cause__ is None

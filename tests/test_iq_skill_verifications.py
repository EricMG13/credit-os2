"""Frozen cases VS-1 to VS-12, VS-14, VS-15 and D1527 for the IQ skill verification store."""

import enum
import logging
import sqlite3
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier, Event

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq.method_skills import (
    EvidenceRefused,
    Pair,
    Reproduction,
    Verification,
    Withdrawal,
    decide,
)

SKILL = "leveraged-loans/loan-terms"
OTHER = "leveraged-loans/amendment-check"
SD, MD, KS, OS = "a1" * 32, "b2" * 32, "c3" * 32, "d4" * 32
LATER = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
AT = "2026-12-18T09:30:00+00:00"
LATER_AT = "2026-12-18T11:00:00+00:00"
RAT = "2026-12-18T09:29:59+00:00"
REASON = "The independent key was reproduced."
NOW = datetime(2026, 12, 18, 10, 30, tzinfo=timezone(timedelta(hours=1)))
MARKER = "marker-word-for-reasons"
WAIT = 10
ROUNDS = 100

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


def _account(account_id: int = 7, profile: str = "admin", *, disabled: bool = False) -> Account:
    return Account(
        account_id, f"example-{account_id}", "Example P", "p@example.test", None, None,
        profile, NOW, disabled,
    )  # fmt: skip


ADMIN = _account()


def _approval(sv, **over):
    pair = Pair(SD, MD)
    base = {
        "skill": SKILL,
        "pair": pair,
        "skill_author": 11,
        "key_sha256": KS,
        "key_author": 12,
        "reproduction": Reproduction(pair, KS, OS, True, RAT),
        "reason": REASON,
    }
    return sv.Approval(**(base | over))


def _expected(skill: str = SKILL, n: int = 1, by: int = 7, at: str = AT) -> Verification:
    pair = Pair(SD, MD)
    reproduction = Reproduction(pair, KS, OS, True, RAT)
    return Verification(skill, n, pair, 11, KS, 12, reproduction, by, at, REASON)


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


def _held(path: Path, first: Callable, second: Callable):
    """Run `first` held inside its transaction, probe the lock, then run `second`."""
    began, held, release = Event(), Event(), Event()

    def hold(statement: str) -> None:
        if began.is_set():
            if not held.is_set():
                held.set()
                release.wait(WAIT)
        elif statement == "BEGIN IMMEDIATE":
            began.set()

    def run_first():
        with _db(path) as db:
            db.set_trace_callback(hold)
            return first(db)

    def run_second():
        with _db(path) as db:
            return second(db)

    with ThreadPoolExecutor(2) as pool:
        one = pool.submit(run_first)
        deadline = time.monotonic() + WAIT
        while not held.wait(0.05):
            if one.done():
                one.result()  # the held call ended early: surface its error
            assert time.monotonic() < deadline
        with _db(path, timeout=0) as probe, pytest.raises(sqlite3.OperationalError) as locked:
            probe.execute("BEGIN IMMEDIATE")
        assert "database is locked" in str(locked.value)
        two = pool.submit(run_second)
        assert wait([two], timeout=0.3).not_done == {two}
        release.set()
        return one.result(WAIT), two.result(WAIT)


def _free(path: Path, first: Callable, second: Callable) -> list:
    barrier = Barrier(2)

    def run(call: Callable):
        with _db(path) as db:
            barrier.wait(WAIT)
            try:
                return call(db)
            except (ValueError, LookupError) as exc:
                return exc

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(run, first), pool.submit(run, second)]
        return [future.result(WAIT) for future in futures]


def test_vs1_valid_approvals_are_numbered_from_one_per_skill(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        first = sv.record(db, ADMIN, _approval(sv), now=NOW)
        second = sv.record(db, ADMIN, _approval(sv), now=NOW)
        other = sv.record(db, ADMIN, _approval(sv, skill=OTHER), now=NOW)
        assert (first, second) == (_expected(), _expected(n=2))
        assert other == _expected(OTHER)
        assert sv.records(db) == (_expected(OTHER), _expected(), _expected(n=2))
        assert sv.records(db, SKILL) == (_expected(), _expected(n=2))


FAULTS = [
    ({"key_sha256": "C3" * 32}, "key"),
    ({"key_author": 0}, "key"),
    ({"skill_author": True}, "author"),
    ({"skill_author": 11, "key_author": 11}, "self_authored"),
    ({"reproduction": ("output_sha256", "")}, "output"),
    ({"reproduction": ("pair", Pair(E, MD))}, "version"),
    ({"reproduction": ("key_sha256", E)}, "version"),
    ({"reproduction": ("passed", False)}, "not_reproduced"),
    ({"reproduction": ("at", AT)}, "order"),
    ({"reproduction": ("at", "2026-12-18T09:30:01+00:00")}, "order"),
]


def test_vs2_each_evidence_refusal_stores_nothing(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for fault, code in FAULTS:
            over = dict(fault)
            if "reproduction" in over:
                field, value = over["reproduction"]
                over["reproduction"] = replace(_approval(sv).reproduction, **{field: value})
            with pytest.raises(EvidenceRefused) as refused:
                sv.record(db, ADMIN, _approval(sv, **over), now=NOW)
            assert refused.value.code == code
            assert _rows(db) == []
        assert sv.record(db, ADMIN, _approval(sv), now=NOW).n == 1


def _not_admins() -> list:
    return [
        _account(11, "analyst"),
        _account(11, "reader"),
        _account(7, disabled=True),
        _account(0),
        None,
    ]


def test_vs3_a_write_by_anyone_but_an_enabled_admin_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        sv.record(db, ADMIN, _approval(sv), now=NOW)
        for actor in _not_admins():
            with pytest.raises(sv.Forbidden):
                sv.record(db, actor, _approval(sv), now=NOW)
            with pytest.raises(sv.Forbidden):
                sv.withdraw(db, actor, sv.WithdrawalRequest(SKILL, 1, REASON), now=NOW)
        assert sv.records(db) == (_expected(),)


def test_vs3_the_admin_check_comes_first(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        analyst = _account(11, "analyst")
        both_11 = _approval(sv, skill_author=11, key_author=11)
        with pytest.raises(sv.Forbidden):
            sv.record(db, analyst, both_11, now=NOW)
        with pytest.raises(sv.Forbidden):
            sv.withdraw(db, analyst, sv.WithdrawalRequest(SKILL, 9, REASON), now=NOW)
        assert seen == []
        db.set_trace_callback(None)
        assert sv.records(db) == (_expected(),)


def _live(sv, db) -> None:
    sv.record(db, ADMIN, _approval(sv), now=NOW)


def test_vs4_a_withdrawal_keeps_the_row_and_unverifies_the_skill(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        assert decide(Pair(SD, MD), sv.records(db)) == "verified"
        done = sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, "Withdrawn."), now=LATER)
        expected = replace(_expected(), withdrawn=Withdrawal(7, LATER_AT, "Withdrawn."))
        assert done == expected
        assert sv.records(db) == (expected,)
        assert decide(Pair(SD, MD), sv.records(db)) == "not_verified"


def test_vs4_a_second_withdrawal_is_refused_and_keeps_the_first(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, "First."), now=LATER)
        with pytest.raises(sv.AlreadyWithdrawn) as refused:
            second = sv.WithdrawalRequest(SKILL, 1, "Second.")
            sv.withdraw(db, _account(8), second, now=LATER + timedelta(hours=1))
        assert (refused.value.skill, refused.value.n) == (SKILL, 1)
        assert sv.records(db)[0].withdrawn == Withdrawal(7, LATER_AT, "First.")


def test_vs4_a_withdrawal_needs_a_reason_and_a_record(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        _live(sv, db)
        for blank in ("", "   ", " \t\n\r"):
            with pytest.raises(sv.Refused) as refused:
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 2, blank), now=LATER)
            assert refused.value.code == "reason"
        for skill, n in ((SKILL, 9), (OTHER, 1), (SKILL, 0), (SKILL, True)):
            with pytest.raises(sv.Missing):
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(skill, n, REASON), now=LATER)
        assert sv.records(db) == (_expected(), _expected(n=2))


def test_d1527_record_refuses_a_reason_with_a_nul_before_the_table(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for bad in ("\x00ok", "ok\x00"):
            with pytest.raises(sv.Refused) as refused:
                sv.record(db, ADMIN, _approval(sv, reason=bad), now=NOW)
            assert refused.value.code == "reason"
        assert _rows(db) == []


def test_d1527_withdraw_refuses_a_reason_with_a_nul_before_the_table(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        for bad in ("\x00ok", "ok\x00"):
            with pytest.raises(sv.Refused) as refused:
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, bad), now=LATER)
            assert refused.value.code == "reason"
        assert sv.records(db) == (_expected(),)
        assert [row[16:] for row in _rows(db)] == [(None, None, None)]


def test_d1527_record_blank_is_the_tables_trim_set_and_no_wider(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for blank in ("", " \t\n\r"):
            with pytest.raises(sv.Refused):
                sv.record(db, ADMIN, _approval(sv, reason=blank), now=NOW)
        # Form feed and no-break space are not in the table's trim set, so they are text.
        for text in ("\x0c", "\u00a0"):
            stored = sv.record(db, ADMIN, _approval(sv, reason=text), now=NOW)
            assert stored.reason == text


def test_d1527_withdraw_blank_is_the_tables_trim_set_and_no_wider(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for text in ("\x0c", "\u00a0"):
            stored = sv.record(db, ADMIN, _approval(sv, reason=text), now=NOW)
            done = sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, stored.n, text), now=LATER)
            assert done.withdrawn == Withdrawal(7, LATER_AT, text)


def test_vs5_the_latest_withdrawn_is_not_verified_and_the_next_approval_is_number_three(
    tmp_path: Path,
) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        _live(sv, db)
        sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 2, REASON), now=LATER)
        assert decide(Pair(SD, MD), sv.records(db)) == "not_verified"
        assert _live(sv, db) is None
        assert [record.n for record in sv.records(db)] == [1, 2, 3]
        assert decide(Pair(SD, MD), sv.records(db)) == "verified"


def test_vs6_two_approvals_at_once_get_numbers_one_and_two(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    for index in range(ROUNDS):
        path = _made(sv, tmp_path, f"{index}.db")
        calls = [
            lambda db, who=who: sv.record(db, _account(who), _approval(sv), now=NOW).n
            for who in (7, 8)
        ]
        assert sorted(_free(path, *calls)) == [1, 2]
        with _db(path) as db:
            assert [record.n for record in sv.records(db)] == [1, 2]


def test_vs6_a_second_approval_waits_for_the_first_and_takes_the_next_number(
    tmp_path: Path,
) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    path = _made(sv, tmp_path)
    first, second = _held(
        path,
        lambda db: sv.record(db, ADMIN, _approval(sv), now=NOW).n,
        lambda db: sv.record(db, _account(8), _approval(sv), now=NOW).n,
    )
    assert (first, second) == (1, 2)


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
        assert db.execute(
            "SELECT skill, n, approved_by, skill_author, key_author FROM skill_verifications"
        ).fetchall() == [(SKILL, 1, 7, 11, 12)]
        assert sv.records(db) == (_expected(),)


def _withdraw_one(sv, skill: str, n: int):
    return lambda db: sv.withdraw(db, ADMIN, sv.WithdrawalRequest(skill, n, REASON), now=LATER)


def test_vs8_a_withdrawal_and_an_approval_end_the_same_in_either_order(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications

    def approve(db):
        return sv.record(db, _account(8), _approval(sv), now=NOW)

    def check(path: Path) -> None:
        with _db(path) as db:
            first, second = sv.records(db)
            assert first.withdrawn is not None
            assert (second.n, second.withdrawn) == (2, None)
            assert decide(Pair(SD, MD), (first, second)) == "verified"

    runs = [
        (_held, _withdraw_one(sv, SKILL, 1), approve),
        (_held, approve, _withdraw_one(sv, SKILL, 1)),
        (_free, _withdraw_one(sv, SKILL, 1), approve),
    ]
    for index, (run, one, two) in enumerate(runs):
        path = _made(sv, tmp_path, f"{index}.db")
        with _db(path) as db:
            _live(sv, db)
        run(path, one, two)
        check(path)


def test_vs8_two_withdrawals_at_once_keep_the_first(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    for index in range(20):
        path = _made(sv, tmp_path, f"{index}.db")
        with _db(path) as db:
            _live(sv, db)
        calls = [
            lambda db, who=who: sv.withdraw(
                db, _account(who), sv.WithdrawalRequest(SKILL, 1, f"Reason {who}."), now=LATER
            )
            for who in (7, 8)
        ]
        results = _free(path, *calls)
        won = [r for r in results if isinstance(r, Verification)]
        lost = [r for r in results if isinstance(r, sv.AlreadyWithdrawn)]
        assert (len(won), len(lost)) == (1, 1)
        with _db(path) as db:
            kept = sv.records(db)[0].withdrawn
        assert kept == won[0].withdrawn
        assert kept.reason == f"Reason {kept.by}."


def test_vs9_stored_records_give_the_ll1_states_through_resolve(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    import deploy_workflow.iq.method_skills
    import deploy_workflow.iq.plugins

    ms = deploy_workflow.iq.method_skills
    plugins = deploy_workflow.iq.plugins
    skills, texts = tmp_path / "skills", tmp_path / "texts"
    texts.mkdir()
    skill_file = skills / SKILL / "a.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_bytes(b"alpha\n")
    sources = plugins.Sources(tmp_path / "repo", skills, texts, {})
    plugin = plugins.Plugin(
        "leveraged-loans", "Leveraged Loans", (plugins.MethodSkill("loan-terms"),)
    )

    def approve(db) -> None:
        pair = Pair(ms.skill_digest(skills, SKILL), None)
        proof = Reproduction(pair, KS, OS, True, RAT)
        sv.record(db, ADMIN, _approval(sv, pair=pair, reproduction=proof), now=NOW)

    def item(db):
        (found,) = plugins.resolve(plugin, sv.records(db), sources).skills
        return found.withheld, found.status, found.label

    with _db(_made(sv, tmp_path)) as db:
        assert item(db) == (None, "not_verified", "unverified")
        approve(db)
        assert item(db) == (None, "verified", "verified")
        skill_file.write_bytes(b"alphb\n")
        assert item(db) == (None, "changed_since_verified", "unverified")
        approve(db)
        assert item(db) == (None, "verified", "verified")
        sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 2, REASON), now=LATER)
        assert item(db) == (None, "not_verified", "unverified")


def test_vs14_an_approver_who_is_an_author_is_refused_before_any_statement(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications

    class Seven(enum.IntEnum):
        ADMIN = 7

    cases = [
        {"skill_author": 7, "key_author": 12},
        {"skill_author": 11, "key_author": 7},
        {"skill_author": 7, "key_author": 7},
        {"skill_author": Seven.ADMIN, "key_author": 12},
        {"skill_author": 11, "key_author": Seven.ADMIN},
    ]
    with _db(_made(sv, tmp_path)) as db:
        for over in cases:
            seen: list[str] = []
            db.set_trace_callback(seen.append)
            with pytest.raises(sv.Refused) as refused:
                sv.record(db, ADMIN, _approval(sv, **over), now=NOW)
            assert (refused.value.code, str(refused.value)) == (
                "approver_is_author",
                "approver_is_author",
            )
            assert not isinstance(refused.value, EvidenceRefused)
            assert seen == []
            db.set_trace_callback(None)
            assert _rows(db) == []


def test_vs14_the_admin_check_comes_before_the_approver_check(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        with pytest.raises(sv.Forbidden):
            sv.record(db, _account(11, "analyst"), _approval(sv), now=NOW)
        assert seen == []
        db.set_trace_callback(None)
        assert _rows(db) == []


def test_vs14_an_approver_who_is_neither_author_is_stored(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications

    class Seven(enum.IntEnum):
        ADMIN = 7

    refused = [
        (ADMIN, {"skill_author": 7}),
        (ADMIN, {"key_author": 7}),
        (ADMIN, {"skill_author": 7, "key_author": 7}),
        (_account(11, "analyst"), {}),
        (ADMIN, {"skill_author": Seven.ADMIN}),
        (ADMIN, {"key_author": Seven.ADMIN}),
    ]
    with _db(_made(sv, tmp_path)) as db:
        for actor, over in refused:
            with pytest.raises((sv.Refused, sv.Forbidden)):
                sv.record(db, actor, _approval(sv, **over), now=NOW)
        assert _rows(db) == []
        stored = sv.record(db, ADMIN, _approval(sv), now=NOW)
        assert (stored.n, stored.by, stored.skill_author, stored.key_author) == (1, 7, 11, 12)
        assert sv.records(db) == (stored,)


MALFORMED = [
    ({"skill": None}, "skill"),
    ({"skill": 7}, "skill"),
    ({"skill": "leveraged-loans"}, "skill"),
    ({"skill": "a/b/c"}, "skill"),
    ({"skill": "Leveraged-loans/loan-terms"}, "skill"),
    ({"pair": Pair("a" * 63, MD)}, "pair"),
    ({"pair": Pair(SD, "B2" * 32)}, "pair"),
    ({"skill_author": 2**63}, "account"),
    ({"key_author": 2**63}, "account"),
    ({"reason": ""}, "reason"),
    ({"reason": "   "}, "reason"),
    ({"reason": None}, "reason"),
    ({"reason": "\ud800"}, "reason"),
]


def test_a_malformed_approval_is_refused_before_any_row(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    good = _approval(sv)
    typed = [
        None, "approval", object(), replace(good, pair=None), replace(good, reproduction=None),
        replace(good, reproduction={"passed": True}),
        replace(good, reproduction=replace(good.reproduction, pair=None)),
    ]  # fmt: skip
    with _db(_made(sv, tmp_path)) as db:
        for over, code in MALFORMED:
            with pytest.raises(sv.Refused) as refused:
                sv.record(db, ADMIN, _approval(sv, **over), now=NOW)
            assert refused.value.code == code
        for value in typed:
            with pytest.raises(TypeError):
                sv.record(db, ADMIN, value, now=NOW)
        with pytest.raises(TypeError):
            sv.withdraw(db, ADMIN, None, now=NOW)
        assert _rows(db) == []
        none_method = Pair(SD, None)
        proof = Reproduction(none_method, KS, OS, True, RAT)
        stored = sv.record(db, ADMIN, _approval(sv, pair=none_method, reproduction=proof), now=NOW)
        assert stored.pair.method is None


def test_an_open_transaction_or_a_time_with_no_zone_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    naive = datetime(2026, 12, 18, 10, 30)
    with _db(_made(sv, tmp_path)) as db:
        with pytest.raises(ValueError):
            sv.record(db, ADMIN, _approval(sv), now=naive)
        db.execute("BEGIN")
        with pytest.raises(ValueError):
            sv.record(db, ADMIN, _approval(sv), now=NOW)
        db.execute("ROLLBACK")
        _live(sv, db)
        request = sv.WithdrawalRequest(SKILL, 1, REASON)
        with pytest.raises(ValueError):
            sv.withdraw(db, ADMIN, request, now=naive)
        db.execute("BEGIN")
        with pytest.raises(ValueError):
            sv.withdraw(db, ADMIN, request, now=NOW)
        db.execute("ROLLBACK")
        assert sv.records(db) == (_expected(),)


def test_no_refusal_carries_a_reason_or_a_digest(tmp_path: Path, caplog) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    caplog.set_level(logging.DEBUG)
    secret = f"Reason {MARKER}."
    errors: list[BaseException] = []
    with _db(_made(sv, tmp_path)) as db:
        sv.record(db, ADMIN, _approval(sv), now=NOW)
        sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, secret), now=LATER)
        calls = [
            lambda: sv.record(db, ADMIN, _approval(sv, key_author=11, reason=secret), now=NOW),
            lambda: sv.record(db, ADMIN, _approval(sv, skill_author=7, reason=secret), now=NOW),
            lambda: sv.record(db, _account(11, "analyst"), _approval(sv, reason=secret), now=NOW),
            lambda: sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, secret), now=LATER),
            lambda: sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 9, secret), now=LATER),
            lambda: sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, " "), now=LATER),
            lambda: sv.record(db, ADMIN, _approval(sv, reason=" "), now=NOW),
        ]
        for call in calls:
            with pytest.raises((ValueError, LookupError, PermissionError)) as refused:
                call()
            errors.append(refused.value)
    assert len(errors) == len(calls)
    for error in errors:
        text = f"{error!s} {error!r} {error.args!r}"
        assert not any(word in text for word in (MARKER, SD, MD, KS, OS))
    assert not any(word in caplog.text for word in (MARKER, SD, MD, KS, OS))


@settings(max_examples=60, deadline=None, derandomize=True)
@example(
    [("approve", 0, 0)] * 5
    + [("withdraw", 0, 5), ("withdraw", 0, 3), ("withdraw", 0, 3), ("withdraw", 0, 5)]
    + [("withdraw", 0, 6), ("approve", 0, 0), ("withdraw", 0, 4), ("withdraw", 0, 6)]
)
@example(
    [("approve", 0, 0), ("approve", 1, 0)] * 3
    + [("withdraw", 1, 3), ("withdraw", 0, 3), ("withdraw", 1, 3), ("refuse", 1, 0)]
    + [("approve", 1, 0), ("withdraw", 0, 4), ("withdraw", 1, 4)]
)
@given(
    st.lists(
        st.one_of(
            st.tuples(st.just("approve"), st.integers(0, 1), st.just(0)),
            st.tuples(st.just("refuse"), st.integers(0, 1), st.just(0)),
            st.tuples(st.just("withdraw"), st.integers(0, 1), st.integers(0, 6)),
        ),
        max_size=14,
    )
)
def test_numbers_count_from_one_without_gap_or_repeat(steps) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    skills = (SKILL, OTHER)
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        sv.create_tables(db)
        counts: list[int] = [0, 0]
        withdrawn: set[tuple[str, int]] = set()
        for action, which, n in steps:
            skill = skills[which]
            if action == "approve":
                sv.record(db, ADMIN, _approval(sv, skill=skill), now=NOW)
                counts[which] += 1
            elif action == "refuse":
                with pytest.raises(EvidenceRefused) as refused:
                    sv.record(db, ADMIN, _approval(sv, skill=skill, key_author=11), now=NOW)
                assert refused.value.code == "self_authored"
            else:
                request = sv.WithdrawalRequest(skill, n, REASON)
                if n == 0 or n > counts[which]:
                    with pytest.raises(sv.Missing):
                        sv.withdraw(db, ADMIN, request, now=LATER)
                elif (skill, n) in withdrawn:
                    with pytest.raises(sv.AlreadyWithdrawn):
                        sv.withdraw(db, ADMIN, request, now=LATER)
                else:
                    sv.withdraw(db, ADMIN, request, now=LATER)
                    withdrawn.add((skill, n))
            assert len(_rows(db)) == sum(counts)
            for index, name in enumerate(skills):
                stored = sv.records(db, name)
                assert [v.n for v in stored] == list(range(1, counts[index] + 1))
                for v in stored:
                    assert ((v.skill, v.n) in withdrawn) is (v.withdrawn is not None)
                latest_live = counts[index] > 0 and (name, counts[index]) not in withdrawn
                state = decide(Pair(SD, MD), stored)
                assert state == ("verified" if latest_live else "not_verified")


# Fix round 1: the lock span, refusal order, crafted values, ranges, reprs.


def _locked_to_the_write(path: Path, call: Callable) -> None:
    """Run `call`; from its first BEGIN IMMEDIATE to its INSERT or UPDATE the lock is held."""
    seen: list[tuple[str, bool]] = []
    state = {"began": False, "done": False}

    def trace(statement: str) -> None:
        if state["done"]:
            return
        if not state["began"]:
            state["began"] = statement == "BEGIN IMMEDIATE"
            return
        with _db(path, timeout=0) as probe:
            try:
                probe.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as exc:
                held = "database is locked" in str(exc)
            else:
                probe.execute("ROLLBACK")
                held = False
        seen.append((statement.split()[0], held))
        state["done"] = statement.startswith(("INSERT", "UPDATE"))

    with _db(path) as db:
        db.set_trace_callback(trace)
        call(db)
    assert seen
    assert seen[-1][0] in ("INSERT", "UPDATE")
    assert [word for word, held in seen if not held] == []


def test_record_reads_the_number_and_inserts_under_one_lock(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    path = _made(sv, tmp_path)
    _locked_to_the_write(path, lambda db: sv.record(db, ADMIN, _approval(sv), now=NOW))
    _locked_to_the_write(path, lambda db: sv.record(db, ADMIN, _approval(sv), now=NOW))
    with _db(path) as db:
        assert sv.records(db) == (_expected(), _expected(n=2))


def test_withdraw_reads_the_row_and_updates_it_under_one_lock(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    path = _made(sv, tmp_path)
    with _db(path) as db:
        _live(sv, db)
    request = sv.WithdrawalRequest(SKILL, 1, "Withdrawn.")
    _locked_to_the_write(path, lambda db: sv.withdraw(db, ADMIN, request, now=LATER))
    with _db(path) as db:
        withdrawal = Withdrawal(7, LATER_AT, "Withdrawn.")
        assert sv.records(db) == (replace(_expected(), withdrawn=withdrawal),)


def test_record_refuses_in_the_ruled_order_when_two_things_are_wrong(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    two_faults = [
        ({"skill": "Bad", "reason": " "}, "skill"),
        ({"pair": Pair("a" * 63, MD), "skill_author": 2**63}, "pair"),
        ({"skill_author": 2**63, "reason": " "}, "account"),
        ({"skill_author": 7, "reason": " "}, "reason"),
        ({"key_author": 7, "reason": None}, "reason"),
    ]
    with _db(_made(sv, tmp_path)) as db:
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        with pytest.raises(sv.Forbidden):
            sv.record(db, _account(11, "analyst"), None, now=NOW)
        for over, code in two_faults:
            with pytest.raises(sv.Refused) as refused:
                sv.record(db, ADMIN, _approval(sv, **over), now=NOW)
            assert refused.value.code == code
        assert seen == []
        db.set_trace_callback(None)
        assert _rows(db) == []


def test_withdraw_refuses_in_the_ruled_order_when_two_things_are_wrong(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, REASON), now=LATER)
        before = _rows(db)
        with pytest.raises(sv.Forbidden):
            sv.withdraw(db, _account(11, "analyst"), None, now=LATER)
        for n in (9, 1):  # no such record; already withdrawn
            with pytest.raises(sv.Refused) as refused:
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, n, " "), now=LATER)
            assert refused.value.code == "reason"
        assert _rows(db) == before


def test_records_of_a_skill_that_cannot_be_an_id_is_empty(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        for skill in ("\ud800", "Bad/Id", "a/b/c", "no-slash", ""):
            assert sv.records(db, skill) == ()
        assert sv.records(db, SKILL) == (_expected(),)


def test_withdraw_of_a_skill_that_cannot_be_an_id_is_missing_before_any_statement(
    tmp_path: Path,
) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        seen: list[str] = []
        db.set_trace_callback(seen.append)
        for skill in ("\ud800", "Bad/Id", "a/b/c", ""):
            with pytest.raises(sv.Missing):
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(skill, 1, REASON), now=LATER)
        assert seen == []
        db.set_trace_callback(None)
        assert sv.records(db) == (_expected(),)


class _Liar(int):
    def __eq__(self, other: object) -> bool:
        return False

    __hash__ = int.__hash__


class _Strips(str):
    def strip(self, chars: str | None = None) -> str:
        return "x"


class _Hides(str):
    def __contains__(self, item: object) -> bool:
        return False


def _drifting(first: int, then: int) -> Account:
    """An Admin whose `id` reads `first` once and `then` on every later read."""
    reads = iter([first])

    class Drifting(Account):
        def __getattribute__(self, name: str):
            value = super().__getattribute__(name)
            return next(reads, then) if name == "id" else value

    return Drifting(7, "example-7", "Example P", "p@example.test", None, None, "admin", NOW, False)


def test_record_refuses_crafted_values_under_their_code(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    crafted = [
        (ADMIN, {"skill_author": _Liar(7)}, "approver_is_author"),
        (ADMIN, {"key_author": _Liar(7)}, "approver_is_author"),
        (ADMIN, {"reason": _Strips("   ")}, "reason"),
        (ADMIN, {"reason": _Hides("a\x00b")}, "reason"),
        (_drifting(11, 7), {}, "approver_is_author"),
    ]
    with _db(_made(sv, tmp_path)) as db:
        for actor, over, code in crafted:
            with pytest.raises(sv.Refused) as refused:
                sv.record(db, actor, _approval(sv, **over), now=NOW)
            assert refused.value.code == code
        assert _rows(db) == []
        stored = sv.record(db, _drifting(7, 11), _approval(sv), now=NOW)
        assert stored == _expected()
        assert [row[13] for row in _rows(db)] == [7]


def test_withdraw_refuses_a_crafted_reason_and_reads_the_admin_once(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        for reason in (_Strips("   "), _Hides("a\x00b")):
            with pytest.raises(sv.Refused) as refused:
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, reason), now=LATER)
            assert refused.value.code == "reason"
        assert sv.records(db) == (_expected(),)
        request = sv.WithdrawalRequest(SKILL, 1, REASON)
        done = sv.withdraw(db, _drifting(7, 11), request, now=LATER)
        assert done.withdrawn == Withdrawal(7, LATER_AT, REASON)
        assert [row[16] for row in _rows(db)] == [7]


def test_record_refuses_an_author_id_outside_sqlites_range_as_account(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for value in (2**63, 2**64, -(2**63) - 1, -(2**64)):
            for field in ("skill_author", "key_author"):
                with pytest.raises(sv.Refused) as refused:
                    sv.record(db, ADMIN, _approval(sv, **{field: value}), now=NOW)
                assert refused.value.code == "account"
        with pytest.raises(EvidenceRefused):  # in range, so the evidence decides
            sv.record(db, ADMIN, _approval(sv, skill_author=-(2**63)), now=NOW)
        assert _rows(db) == []


EXTREME = [
    datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1))),
    datetime(9999, 12, 31, 23, 30, tzinfo=timezone(timedelta(hours=-1))),
]


def test_record_at_an_extreme_time_is_a_value_error(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        for now in EXTREME:
            with pytest.raises(ValueError):
                sv.record(db, ADMIN, _approval(sv), now=now)
        assert _rows(db) == []


def test_withdraw_at_an_extreme_time_is_a_value_error(tmp_path: Path) -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    with _db(_made(sv, tmp_path)) as db:
        _live(sv, db)
        for now in EXTREME:
            with pytest.raises(ValueError):
                sv.withdraw(db, ADMIN, sv.WithdrawalRequest(SKILL, 1, REASON), now=now)
        assert sv.records(db) == (_expected(),)


def test_an_approval_repr_holds_no_reason_and_no_digest() -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    text = repr(_approval(sv, reason=f"Reason {MARKER}."))
    assert not any(word in text for word in (MARKER, SD, MD, KS, OS))


def test_a_withdrawal_request_repr_holds_no_reason() -> None:
    import deploy_workflow.iq.skill_verifications

    sv = deploy_workflow.iq.skill_verifications
    text = repr(sv.WithdrawalRequest(SKILL, 1, f"Reason {MARKER}."))
    assert MARKER not in text

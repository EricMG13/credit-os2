"""Regression tests for PR-IQ4b domain evidence hardening."""

from __future__ import annotations

import decimal
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import (
    alerts,
    alerts_schema,
    claims,
    cover_store,
    covers,
    method_skills,
    skill_verifications,
    theme_evidence,
    theme_sheet,
)
from deploy_workflow.iq.values import InvalidValue

SD = "a1" * 32
MD = "b2" * 32
KS = "c3" * 32
OS = "d4" * 32
E = "e5" * 32
SKILL = "leveraged-loans/loan-terms"
RAT = "2026-12-18T09:29:59+00:00"
NOW = datetime(2026, 12, 18, 10, 30, tzinfo=UTC)
LATER = datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
END = date(2025, 12, 31)


class _LiarInt(int):
    def __eq__(self, other: object) -> bool:
        return False

    def __ne__(self, other: object) -> bool:
        return True

    __hash__ = int.__hash__


class _LiarStr(str):
    def __eq__(self, other: object) -> bool:
        return True

    def __ne__(self, other: object) -> bool:
        return False

    __hash__ = str.__hash__


def _admin(account_id: int = 7) -> Account:
    return Account(
        account_id,
        f"example-{account_id}",
        "Example P",
        "p@example.test",
        None,
        None,
        "admin",
        NOW,
        False,
    )


def _sourced(claim_id: str = "c1", issuer: str = "Example P") -> claims.Sourced:
    pin = claims.PinnedRun("run-p", "a" * 64)
    return claims.Sourced(claim_id, pin, "p-lev", issuer, "net leverage", "FY2025", "x", "5.1")


def _theme_names() -> tuple[theme_sheet.Name, theme_sheet.Name]:
    return theme_sheet.Name("id:p", "Example P"), theme_sheet.Name("id:q", "Example Q")


def _approval(**over: object) -> skill_verifications.Approval:
    pair = method_skills.Pair(SD, MD)
    base: dict[str, object] = {
        "skill": SKILL,
        "pair": pair,
        "skill_author": 11,
        "key_sha256": KS,
        "key_author": 12,
        "reproduction": method_skills.Reproduction(pair, KS, OS, True, RAT),
        "reason": "Independent key reproduced.",
    }
    return skill_verifications.Approval(**(base | over))


# --- B14-F4, B14-F5, B14-F6: theme_evidence ---


@pytest.mark.parametrize("bad_metric", ["   ", "\t\n", 123, _LiarStr("net leverage")])
def test_b14_f4_accepted_claim_rejects_blank_and_non_str_metrics(bad_metric: object) -> None:
    row = theme_evidence.ThemeClaim(
        claims.Accepted("k1", "stated", 7),
        "id:p",
        bad_metric,
        None,
        None,
    )
    with pytest.raises(theme_evidence.ClaimSetRefused) as caught:
        theme_evidence.validate([row], _theme_names())
    assert caught.value.code == "claim_field_invalid"


def test_b14_f5_invalid_claims_and_non_str_ids_report_field_invalid_before_uniqueness() -> None:
    names = _theme_names()
    no_ids = [
        theme_evidence.ThemeClaim(SimpleNamespace(), "id:p", None, "FY", END),
        theme_evidence.ThemeClaim(SimpleNamespace(), "id:p", None, "FY", END),
    ]
    with pytest.raises(theme_evidence.ClaimSetRefused) as caught:
        theme_evidence.validate(no_ids, names)
    assert caught.value.code == "claim_field_invalid"
    assert caught.value.keys == ("",)

    mixed_ids = [
        theme_evidence.ThemeClaim(replace(_sourced("123"), id=123), "id:p", None, "FY", END),
        theme_evidence.ThemeClaim(_sourced("123"), "id:p", None, "FY", END),
    ]
    with pytest.raises(theme_evidence.ClaimSetRefused) as non_str:
        theme_evidence.validate(mixed_ids, names)
    assert non_str.value.code == "claim_field_invalid"
    assert non_str.value.keys == ("",)

    for blank_id in ("", "   "):
        blank_rows = [theme_evidence.ThemeClaim(_sourced(blank_id), "id:p", None, "FY", END)]
        with pytest.raises(theme_evidence.ClaimSetRefused) as blank:
            theme_evidence.validate(blank_rows, names)
        assert blank.value.code == "claim_field_invalid"
        assert blank.value.keys == (blank_id,)

    alien_unknown = [
        theme_evidence.ThemeClaim(SimpleNamespace(), "id:nobody", None, "FY", END),
    ]
    with pytest.raises(theme_evidence.ClaimSetRefused) as unknown:
        theme_evidence.validate(alien_unknown, names)
    assert unknown.value.code == "claim_field_invalid"


def test_b14_f6_theme_content_digest_rejects_duplicate_or_missing_stated_ids() -> None:
    pin = claims.PinnedRun("run-p", "a" * 64)
    row_obj = claims.SourceRow(
        pin.run_id, pin.digest, "Example P", "net leverage", "FY2025", "x", "5.1"
    )

    class _Resolver:
        def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
            return row_obj if (run, address) == (pin, "p-lev") else None

    names = (_theme_names()[0],)
    rows = (theme_evidence.ThemeClaim(_sourced("a1"), "id:p", None, "FY", END),)
    policy = claims.Policy({}, (), approved=True)
    evaluated = theme_evidence.evaluate_theme(rows, names, {"id:p": pin}, policy, 7, _Resolver())
    criterion = theme_sheet.Criterion("net leverage", "x", "FY", "lower_first")
    quarter = theme_sheet.Quarter(2025, 4)
    sheet = theme_sheet.build((criterion,), quarter, names, evaluated.evidence, ("id:p",))

    dup_eval = theme_evidence.ThemeEvaluated(
        (evaluated.parts[0], evaluated.parts[0]), evaluated.evidence
    )
    with pytest.raises(ValueError, match="Duplicate claim id"):
        theme_evidence.theme_content_digest(sheet, ("id:p",), dup_eval)

    empty_eval = theme_evidence.ThemeEvaluated((), evaluated.evidence)
    with pytest.raises(ValueError, match="missing from evaluated parts"):
        theme_evidence.theme_content_digest(sheet, ("id:p",), empty_eval)

    for bad_id in ("", "   ", 123, _LiarStr("a1"), ["a1"]):
        bad_claim = replace(_sourced("a1"), id=bad_id)
        bad_row = theme_evidence.ThemeClaim(bad_claim, "id:p", None, "FY", END)
        bad_part = replace(evaluated.parts[0], stated=(bad_row,))
        bad_eval = theme_evidence.ThemeEvaluated((bad_part,), evaluated.evidence)
        with pytest.raises(ValueError, match="Invalid claim id"):
            theme_evidence.theme_content_digest(sheet, ("id:p",), bad_eval)

    bad_sheet = replace(sheet, inventory=(replace(sheet.inventory[0], claim_id=["a1"]),))
    with pytest.raises(ValueError, match="missing from evaluated parts"):
        theme_evidence.theme_content_digest(bad_sheet, ("id:p",), evaluated)


# --- B14-F15, B14-F16: skill_verifications & method_skills ---


def test_b14_f15_record_rejects_liar_int_and_str_subclasses(tmp_path: Path) -> None:
    db_path = tmp_path / "iq.db"
    with closing(sqlite3.connect(db_path, isolation_level=None)) as db:
        skill_verifications.create_tables(db)
        with pytest.raises(TypeError):
            skill_verifications.record(
                db, _admin(), _approval(skill_author=_LiarInt(11), key_author=11), now=NOW
            )
        with pytest.raises(TypeError):
            skill_verifications.record(db, _admin(), _approval(key_author=_LiarInt(12)), now=NOW)
        with pytest.raises(skill_verifications.Refused) as bad_skill:
            skill_verifications.record(db, _admin(), _approval(skill=_LiarStr(SKILL)), now=NOW)
        assert bad_skill.value.code == "skill"

        bad_pairs = (method_skills.Pair(_LiarStr(SD), MD), method_skills.Pair(SD, _LiarStr(MD)))
        for bad_pair in bad_pairs:
            with pytest.raises(skill_verifications.Refused) as refused:
                skill_verifications.record(db, _admin(), _approval(pair=bad_pair), now=NOW)
            assert refused.value.code == "pair"

        base_repro = _approval().reproduction
        for over in (
            {"key_sha256": _LiarStr(KS)},
            {"reproduction": replace(base_repro, pair=method_skills.Pair(_LiarStr(E), MD))},
            {"reproduction": replace(base_repro, pair=method_skills.Pair(SD, _LiarStr(E)))},
            {"reproduction": replace(base_repro, key_sha256=_LiarStr(E))},
            {"reproduction": replace(base_repro, output_sha256=_LiarStr(OS))},
            {"reproduction": replace(base_repro, at=_LiarStr(RAT))},
        ):
            with pytest.raises(TypeError):
                skill_verifications.record(db, _admin(), _approval(**over), now=NOW)
        assert skill_verifications.records(db) == ()


def test_b14_f15_record_keeps_evidence_refused_for_non_subclass_invalid_fields(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "iq.db"
    base_repro = _approval().reproduction
    cases: tuple[tuple[dict[str, object], str], ...] = (
        ({"key_sha256": None}, "key"),
        ({"skill_author": None}, "author"),
        ({"key_author": None}, "key"),
        ({"reproduction": replace(base_repro, key_sha256=None)}, "version"),
        ({"reproduction": replace(base_repro, output_sha256=None)}, "output"),
        ({"reproduction": replace(base_repro, passed=None)}, "not_reproduced"),
        ({"reproduction": replace(base_repro, at=None)}, "order"),
    )
    with closing(sqlite3.connect(db_path, isolation_level=None)) as db:
        skill_verifications.create_tables(db)
        for over, code in cases:
            with pytest.raises(method_skills.EvidenceRefused) as refused:
                skill_verifications.record(db, _admin(), _approval(**over), now=NOW)
            assert refused.value.code == code
        assert skill_verifications.records(db) == ()


def test_b14_f15_method_skills_evidence_and_decide_reject_liar_subclasses() -> None:
    pair = method_skills.Pair(SD, MD)
    repro = method_skills.Reproduction(pair, KS, OS, True, RAT)
    valid = method_skills.Verification(
        SKILL, 1, pair, 11, KS, 12, repro, 7, "2026-12-18T10:00:00+00:00", "Valid."
    )
    assert method_skills.evidence(valid) is None

    bad_pair_repro = replace(repro, pair=method_skills.Pair(_LiarStr(E), MD))
    for bad, code in (
        (replace(valid, skill_author=_LiarInt(11), key_author=11), "author"),
        (replace(valid, key_author=_LiarInt(12)), "key"),
        (replace(valid, key_sha256=_LiarStr(KS)), "key"),
        (replace(valid, reproduction=bad_pair_repro), "version"),
        (replace(valid, reproduction=replace(repro, key_sha256=_LiarStr(E))), "version"),
        (replace(valid, reproduction=replace(repro, at=_LiarStr(RAT))), "order"),
    ):
        with pytest.raises(method_skills.EvidenceRefused) as refused:
            method_skills.evidence(bad)
        assert refused.value.code == code

    changed = method_skills.decide(method_skills.Pair(_LiarStr(E), MD), (valid,))
    assert changed == "changed_since_verified"
    assert method_skills.decide(method_skills.Pair(SD, _LiarStr(E)), (valid,)) == "method_changed"


def test_b14_f16_withdraw_raises_runtime_error_when_rowcount_not_one(tmp_path: Path) -> None:
    class _ZeroUpdateProxy:
        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def __getattr__(self, name: str) -> object:
            return getattr(self._conn, name)

        def execute(self, sql: str, params: tuple[object, ...] = ()) -> object:
            if sql.startswith("UPDATE skill_verifications"):
                return SimpleNamespace(rowcount=0)
            return self._conn.execute(sql, params)

    db_path = tmp_path / "iq.db"
    with closing(sqlite3.connect(db_path, isolation_level=None)) as db:
        skill_verifications.create_tables(db)
        skill_verifications.record(db, _admin(), _approval(), now=NOW)
        proxy = _ZeroUpdateProxy(db)
        req = skill_verifications.WithdrawalRequest(SKILL, 1, "Withdraw.")
        msg = "Expected exactly one withdrawn verification row."
        with pytest.raises(RuntimeError, match=msg):
            skill_verifications.withdraw(proxy, _admin(), req, now=LATER)
        assert skill_verifications.records(db)[0].withdrawn is None


# --- B14-F1, B14-F2, B14-F3: covers & cover_store ---


def test_b14_f2_valid_person_rejects_str_subclass_profile_type() -> None:
    with pytest.raises(InvalidValue) as caught:
        covers.valid_person(covers.Person(1, _LiarStr("admin"), False))
    assert caught.value.field == "people"


def test_b14_f1_f2_f3_cover_store_docstrings_normalization_and_subject_validation(
    tmp_path: Path,
) -> None:
    module_doc = cover_store.__doc__ or ""
    assert "every cover row is read again" in module_doc
    assert "accounts.db" in module_doc and "end_cover" in module_doc
    for fn in (
        cover_store.add_cover,
        cover_store.end_cover,
        cover_store.cover_inbox,
        cover_store.cover_mark_seen,
        cover_store.log_access,
    ):
        doc = fn.__doc__ or ""
        assert "accounts.db" in doc and "fresh" in doc

    db_path = tmp_path / "covers.sqlite"
    with closing(sqlite3.connect(db_path, isolation_level=None)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        alerts_schema.create_tables(db)
        db.commit()

        plus2 = timezone(timedelta(hours=2))
        starts_local = datetime(2026, 12, 14, 2, 0, tzinfo=plus2)
        ends_local = datetime(2026, 12, 21, 2, 0, tzinfo=plus2)
        people = {
            1: covers.Person(1, "analyst", False),
            2: covers.Person(2, "analyst", False),
        }
        new = covers.NewCover(1, 2, (10,), starts_local, ends_local, None)

        with (
            mock.patch.object(covers, "valid_person", wraps=covers.valid_person) as checked,
            mock.patch.object(
                cover_store, "valid_person", wraps=cover_store.valid_person
            ) as direct_valid,
            mock.patch.object(cover_store, "utc_text", wraps=cover_store.utc_text) as utc_spy,
        ):
            db.execute("BEGIN IMMEDIATE")
            created = cover_store.add_cover(
                db,
                new,
                actor_id=1,
                people=people,
                issuer_topics={10: "id:p"},
                owner_topics=frozenset({10}),
                now=datetime(2026, 12, 12, 0, 0, tzinfo=UTC),
            )
            db.commit()
        assert direct_valid.call_count == 0
        assert checked.call_count == 3
        assert len(utc_spy.call_args_list) == 4
        assert all(call.args[0].utcoffset() == timedelta(0) for call in utc_spy.call_args_list)
        assert created.starts == datetime(2026, 12, 14, 0, 0, tzinfo=UTC)
        assert created.ends == datetime(2026, 12, 21, 0, 0, tzinfo=UTC)

        bad_subjects = (
            "",
            "   ",
            "a\x00b",
            "a\nb",
            "a\rb",
            "a\tb",
            "a\x1bb",
            "a\x7fb",
            "a\u0085b",
            "a\u009bb",
            "a\u2028b",
            "a\u2029b",
            "a\u202eb",
            "a\ud800b",
            _LiarStr("thesis"),
        )
        for bad_subject in bad_subjects:
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(InvalidValue) as caught:
                cover_store.log_access(
                    db,
                    created.id,
                    actor=people[2],
                    action="view_thesis",
                    subject=bad_subject,
                    now=datetime(2026, 12, 16, 0, 0, tzinfo=UTC),
                )
            db.rollback()
            assert caught.value.field == "subject"


def test_b14_f2_cover_store_read_ops_validate_actor_once(tmp_path: Path) -> None:
    db_path = tmp_path / "covers_reads.sqlite"
    with closing(sqlite3.connect(db_path, isolation_level=None)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        alerts_schema.create_tables(db)
        db.commit()

        people = {
            1: covers.Person(1, "analyst", False),
            2: covers.Person(2, "analyst", False),
        }
        new = covers.NewCover(
            1,
            2,
            (10,),
            datetime(2026, 12, 14, 0, 0, tzinfo=UTC),
            datetime(2026, 12, 21, 0, 0, tzinfo=UTC),
            None,
        )
        db.execute("BEGIN IMMEDIATE")
        created = cover_store.add_cover(
            db,
            new,
            actor_id=1,
            people=people,
            issuer_topics={10: "id:p"},
            owner_topics=frozenset({10}),
            now=datetime(2026, 12, 12, 0, 0, tzinfo=UTC),
        )
        db.commit()

        when = datetime(2026, 12, 16, 0, 0, tzinfo=UTC)
        with mock.patch.object(
            cover_store, "valid_person", wraps=cover_store.valid_person
        ) as direct_valid:
            db.execute("BEGIN IMMEDIATE")
            assert cover_store.cover_inbox(db, actor=people[2], now=when) == ()
            db.rollback()
        assert direct_valid.call_count == 1

        with mock.patch.object(
            cover_store, "valid_person", wraps=cover_store.valid_person
        ) as direct_valid:
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(alerts.Missing):
                cover_store.cover_mark_seen(db, 1, rev=1, actor=people[2], now=when)
            db.rollback()
        assert direct_valid.call_count == 1

        with mock.patch.object(
            cover_store, "valid_person", wraps=cover_store.valid_person
        ) as direct_valid:
            db.execute("BEGIN IMMEDIATE")
            cover_store.log_access(
                db, created.id, actor=people[2], action="view_thesis", subject="thesis", now=when
            )
            db.commit()
        assert direct_valid.call_count == 1


# --- B14-F12, B14-F13: claims ---


def test_b14_f13_decimal_overflow_returns_not_computable() -> None:
    def overflow(_values: object) -> Decimal:
        return Decimal(f"1e{decimal.getcontext().Emax}") * Decimal("10")

    def same_output(operands: object) -> claims.Output:
        first = operands[0]
        return claims.Output(first.issuer, first.metric, first.periods, first.unit)

    pin = claims.PinnedRun("run-p", "a" * 64)
    row = claims.SourceRow(
        pin.run_id, pin.digest, "Example P", "net leverage", "FY2025", "x", "5.1"
    )

    class _Resolver:
        def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
            return row if (run, address) == (pin, "r1") else None

    c1 = claims.Sourced("c1", pin, "r1", "Example P", "net leverage", "FY2025", "x", "5.1")
    d1 = claims.Derived("d1", "huge", ("c1",), "Example P", "net leverage", ("FY2025",), "x", "5.1")
    policy = claims.Policy({"huge": claims.Operation(overflow, same_output)}, (), approved=True)
    evaluated = claims.evaluate(claims.Sheet(pin, (), (c1, d1), ""), policy, 7, _Resolver())
    assert evaluated[1] == claims.Evaluated(d1, "unresolved", "not_computable")


def test_b14_f12_quantities_in_intentionally_catches_unicode_digits() -> None:
    assert claims._NUMBER.fullmatch("\u0666") is None
    assert claims.quantities_in("covered \u0666 times", ()) == (
        claims.Quantity("digit", "\u0666", 8),
    )

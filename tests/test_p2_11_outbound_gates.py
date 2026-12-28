"""Exercise outbound decisions against the live IQ store."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from iq_1b_fixtures import add_session, iq_db, sid

from deploy_workflow.iq import (
    chat_schema,
    gates,
    notes_schema,
    outbound,
    outbound_policy,
    sdk_config,
    thesis,
)
from deploy_workflow.storage_core.publications import ScanStatus

NOW = datetime(2026, 12, 23, tzinfo=UTC)
STAMP = NOW.isoformat()
NOTE_ID = 11
CALLS = {
    "web_search": {"query": "Search for news about Example Co"},
    "sec_fetch": {"cik": "42", "accession": "0000000042-26-000001", "document": "report.htm"},
}
DENY = {"permissionDecision": "deny"}


@pytest.fixture
def iq_store(tmp_path: Path) -> Iterator[tuple[Path, sqlite3.Connection]]:
    path = tmp_path / "iq.db"
    with iq_db(path) as db:
        if os.name == "posix":
            tmp_path.chmod(0o700)
            path.chmod(0o600)
        with db:
            db.execute(next(sql for sql in chat_schema.DDL if sql.startswith("CREATE TABLE files")))
            db.execute(thesis.DDL[0])
            for sql in notes_schema.DDL:
                db.execute(sql)
            for idea in (NOTE_ID, 22):
                db.execute(
                    "INSERT INTO ideas VALUES (?, 1, 'Example', '[]', 'draft', 1, ?, ?)",
                    (idea, STAMP, STAMP),
                )
                db.execute(
                    "INSERT INTO research_notes "
                    "(idea_id, note_kind, mnpi_label, owner_id, status, created_at, updated_at) "
                    "VALUES (?, 'note', 'public', 1, 'draft', ?, ?)",
                    (idea, STAMP, STAMP),
                )
            for n, idea in ((1, NOTE_ID), (2, NOTE_ID), (3, 22)):
                session_id = add_session(db, sid(n))
                db.execute("UPDATE sessions SET idea_id = ? WHERE id = ?", (idea, session_id))
            add_session(db, sid(4), label="private")
        yield path, db


def _scan(db: sqlite3.Connection, status: ScanStatus) -> None:
    markers = '["CONFIDENTIAL"]' if status == "marker_hit" else "[]"
    with db:
        file_id = db.execute(
            "INSERT INTO files (session_id, name, sha256, size, mark, state) "
            "VALUES (?, 'memo.pdf', ?, 1, 'public', 'attached')",
            (sid(1), "0" * 64),
        ).lastrowid
        db.execute(
            "INSERT INTO note_file_scans "
            "(file_id, idea_id, scan_status, matched_markers_json, scanned_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (file_id, NOTE_ID, status, markers, STAMP),
        )


def _decisions(
    deps: sdk_config.HookDeps, n: int, calls: dict[str, dict[str, str]] = CALLS
) -> dict[str, dict[str, str] | None]:
    return {
        name: sdk_config.pre_tool_guard(deps, sid(n), 7, {"toolName": name, "toolArgs": args})
        for name, args in calls.items()
    }


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        ("clean", None),
        ("marker_hit", "mnpi_marker_hit"),
        ("partial_ocr", "file_scan_partial_ocr"),
        ("unreadable", "file_scan_unreadable"),
    ],
)
def test_scan_policy_is_read_live_across_sibling_sessions(
    iq_store: tuple[Path, sqlite3.Connection], status: ScanStatus, reason: str | None
) -> None:
    path, db = iq_store
    deps = sdk_config.HookDeps(path, frozenset(CALLS), outbound_policy.policy_for, lambda: NOW)
    allowed = dict.fromkeys(CALLS)
    assert _decisions(deps, 1) == allowed

    _scan(db, status)

    expected = dict.fromkeys(CALLS, DENY if reason else None)
    for n in (1, 2):
        assert outbound_policy.policy_for(db, sid(n)).deny_reason == reason
        assert _decisions(deps, n) == expected
    assert _decisions(deps, 3) == allowed
    assert db.execute("SELECT COUNT(*) FROM outbound_log").fetchone()[0] == 0


def test_clearance_is_read_live_from_a_second_connection(
    iq_store: tuple[Path, sqlite3.Connection],
) -> None:
    path, db = iq_store
    deps = sdk_config.HookDeps(path, frozenset(CALLS), outbound_policy.policy_for, lambda: NOW)
    _scan(db, "partial_ocr")
    assert _decisions(deps, 2) == dict.fromkeys(CALLS, DENY)

    with closing(sqlite3.connect(path)) as writer, writer:
        writer.execute(
            "UPDATE note_file_scans SET cleared_by = 4, cleared_reason = 'Reviewed original'"
        )

    assert _decisions(deps, 2) == dict.fromkeys(CALLS)


@pytest.mark.parametrize(
    ("label", "lock_reason", "expected"),
    [
        ("private", None, "private_session"),
        ("public", "admin_review", "admin_review"),
        ("public", " \t", "policy_unreadable"),
    ],
)
def test_persisted_note_lock_and_private_session(
    iq_store: tuple[Path, sqlite3.Connection],
    label: str,
    lock_reason: str | None,
    expected: str,
) -> None:
    path, db = iq_store
    with db:
        db.execute(
            "UPDATE research_notes SET mnpi_label = ?, web_lock_reason = ? WHERE idea_id = ?",
            (label, lock_reason, NOTE_ID),
        )

    deps = sdk_config.HookDeps(path, frozenset(CALLS), outbound_policy.policy_for, lambda: NOW)
    assert outbound_policy.policy_for(db, sid(2)).deny_reason == expected
    assert outbound_policy.policy_for(db, sid(4)).deny_reason == "private_session"
    assert _decisions(deps, 2) == _decisions(deps, 4) == dict.fromkeys(CALLS, DENY)
    assert _decisions(deps, 3) == dict.fromkeys(CALLS)


def test_corrupt_scan_denies_only_its_note(iq_store: tuple[Path, sqlite3.Connection]) -> None:
    path, db = iq_store
    _scan(db, "clean")
    with db:
        db.execute("UPDATE note_file_scans SET matched_markers_json = '[1]'")

    deps = sdk_config.HookDeps(path, frozenset(CALLS), outbound_policy.policy_for, lambda: NOW)
    assert outbound_policy.policy_for(db, sid(1)).deny_reason == "policy_unreadable"
    assert _decisions(deps, 2) == dict.fromkeys(CALLS, DENY)
    assert _decisions(deps, 3) == dict.fromkeys(CALLS)


def test_absent_family_differs_from_incomplete_family() -> None:
    with iq_db() as db:
        add_session(db, sid(1))
        db.execute("UPDATE sessions SET idea_id = ? WHERE id = ?", (NOTE_ID, sid(1)))
        assert outbound_policy.policy_for(db, sid(1)).deny_reason is None
        db.execute(notes_schema.DDL[0])
        assert outbound_policy.policy_for(db, sid(1)).deny_reason == "policy_unreadable"
        assert outbound_policy.policy_for(db, sid(2)).deny_reason == "policy_unreadable"


def test_missing_linked_note_is_unreadable(iq_store: tuple[Path, sqlite3.Connection]) -> None:
    _, db = iq_store
    with db:
        db.execute("DELETE FROM research_notes WHERE idea_id = ?", (NOTE_ID,))

    assert outbound_policy.policy_for(db, sid(1)).deny_reason == "policy_unreadable"
    assert outbound_policy.policy_for(db, sid(3)).deny_reason is None


def test_sec_hook_requires_policy_and_valid_structured_args(
    iq_store: tuple[Path, sqlite3.Connection],
) -> None:
    path, db = iq_store
    sec_args = CALLS["sec_fetch"]
    no_policy = sdk_config.HookDeps(path, frozenset({"sec_fetch"}), None, lambda: NOW)
    assert _decisions(no_policy, 1, {"sec_fetch": sec_args}) == {"sec_fetch": DENY}

    deps = sdk_config.HookDeps(path, frozenset(CALLS), outbound_policy.policy_for, lambda: NOW)
    assert _decisions(deps, 1, {"sec_fetch": {**sec_args, "note": "extra text"}}) == {
        "sec_fetch": DENY
    }
    assert db.execute("SELECT outcome FROM outbound_log").fetchone()[0] == "free_text"


def test_direct_authorisation_honours_the_note_policy(
    iq_store: tuple[Path, sqlite3.Connection],
) -> None:
    _, db = iq_store
    _scan(db, "marker_hit")
    guard = outbound.Guard(private_names=("Example Co",))
    policy = outbound_policy.policy_for(db, sid(1), guard=guard)
    assert policy.guard is guard
    sec = outbound.sec_query(CALLS["sec_fetch"])
    with pytest.raises(outbound.OutboundRefused, match="^mnpi_marker_hit$"):
        outbound.authorise(db, outbound.Turn(sid(1), 7, "sec"), sec, now=NOW, policy=policy)
    assert db.execute("SELECT COUNT(*) FROM outbound_log").fetchone()[0] == 0


@pytest.mark.parametrize("reason", ["", " \t\n"])
def test_blank_policy_denial_is_rejected(reason: str) -> None:
    with pytest.raises(ValueError, match="deny_reason"):
        outbound.Policy(outbound.Guard(), None, deny_reason=reason)


def test_capability_requires_both_code_witness_and_admin_toggle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert all(not gates.is_capability_active(part, True) for part in gates.PARTS)
    assert not gates.registrable("calculate_table")
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))

    assert gates.is_capability_active("sandbox", True)
    assert not gates.is_capability_active("sandbox", False)
    assert not gates.is_capability_active("sandbox", None)

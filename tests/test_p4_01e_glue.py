"""Cross-slice IQ admission, private Note search, and Signal staleness regressions."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Unpack
from unittest.mock import patch

import pytest

from deploy_workflow.iq import chat, notes, staleness, turn_prepare
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.signal import issuers, store
from tests import test_iq_chat_http_files as http_files
from tests import test_p2_14b1_notes_leading as note_cases
from tests import test_p2_14c_memory_staleness as signal_cases
from tests.test_iq_chat_http_wiring import Case

files_service = http_files.files_service
stores = note_cases.stores


@pytest.mark.parametrize(
    ("options", "expected", "locked"),
    [
        ({}, (True, False), False),
        ({"cosEnabled": False, "webEnabled": True}, (False, True), False),
        ({"webEnabled": True, "acceptPrivate": True}, (True, False), False),
        ({"cosEnabled": False, "webEnabled": True, "acceptPrivate": True}, (False, False), False),
        ({"cosEnabled": False, "webEnabled": True}, (False, False), True),
    ],
    ids=["default", "public", "elevated-default", "elevated-custom", "scan-locked"],
)
def test_send_persists_effective_tools_through_turn_preparation(
    files_service: Callable[..., Case],
    options: dict[str, bool],
    expected: tuple[bool, bool],
    locked: bool,
) -> None:
    case, sid = http_files._boot(files_service)
    body: dict[str, object] = {"text": "Review covenant terms.", "rev": 1, **options}
    elevates = options.get("acceptPrivate", False)
    if elevates:
        body["topicIds"] = ["id:xq"]
    if locked:
        status, uploaded, raw = http_files._upload(case.clients["admin"], sid, b"Clean memo")
        assert status == 201 and uploaded is not None, raw
        assert uploaded["webLockReason"] == "attachment_scan_not_recorded"
        body["rev"] = 2

    statements: list[str] = []
    prepare_turn = turn_prepare.prepare_turn

    def observe_preparation(
        db: sqlite3.Connection,
        session: chat.Session,
        prompt: turn_prepare.TurnPrompt,
        **kwargs: Unpack[turn_prepare._PrepareOptions],
    ) -> turn_prepare.PreparedTurn:
        db.set_trace_callback(statements.append)
        return prepare_turn(db, session, prompt, **kwargs)

    with patch.object(turn_prepare, "prepare_turn", side_effect=observe_preparation) as prepare:
        status, sent, raw = case.call("POST", f"/sessions/{sid}/messages", body, who="admin")
        assert status == 202, raw
        prepare.assert_called_once()
        prompt = prepare.call_args.args[2]
        assert (prompt.cos_enabled, prompt.web_enabled) == expected

    key = f"chat_turn_tools:{sent['messageId']}"
    writes = [sql for sql in statements if sql.startswith("INSERT ") and key in sql]
    stored = [] if expected == (True, False) else [(key, list(expected))]
    assert len(writes) == len(stored)
    with ChatStore(case.folder).read() as db:
        assert chat.session(db, sid).label == ("private" if elevates else "public")
        rows = db.execute(
            "SELECT key, value FROM meta WHERE key GLOB 'chat_turn_tools:*'"
        ).fetchall()
        assert [(key, json.loads(value)) for key, value in rows] == stored


@pytest.mark.parametrize("issuer_key", ["acme", "id:acme"])
@pytest.mark.parametrize("entitlement_key", ["acme", "id:acme"])
def test_private_note_search_accepts_either_entitlement_key(
    stores: note_cases._Stores, issuer_key: str, entitlement_key: str
) -> None:
    note_id = note_cases._new_draft(stores.iq, label="private", issuers=(issuer_key,))
    note_cases._publish(stores, note_id)
    reader = note_cases._READER
    query = "Refinancing"
    assert notes.search(stores.iq, stores.host, query, actor_id=reader) == ()
    with stores.host:
        stores.host.execute(
            "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', ?, ?)",
            (entitlement_key, reader, note_cases._OWNER, note_cases._NOW.isoformat()),
        )
    hits = notes.search(stores.iq, stores.host, query, actor_id=reader)
    assert [(hit.idea_id, hit.body) for hit in hits] == [(note_id, note_cases._TEXT)]
    assert notes.search(stores.iq, stores.host, query, actor_id=reader + 1) == ()


@pytest.mark.parametrize(
    ("note_keys", "signal_key", "event_issuer", "prior_issuer"),
    [
        (("acme",), "id:acme", "acme", "id:acme"),
        (("id:acme",), "acme", "id:acme", "acme"),
        (("id:acme", "acme"), "id:acme", "acme", "id:acme"),
        (("id:nbg",), "id:nbg", "id:nbg", "nbg"),
    ],
    ids=["prefixed-signal", "prefixed-note", "both-note-aliases", "legacy-ae6"],
)
def test_staleness_matches_aliases_and_preserves_note_issuer(
    tmp_path: Path,
    stores: note_cases._Stores,
    note_keys: tuple[str, ...],
    signal_key: str,
    event_issuer: str,
    prior_issuer: str,
) -> None:
    note_id = note_cases._new_draft(stores.iq, issuers=note_keys)
    note_cases._publish(stores, note_id)
    signal_root = tmp_path / "shared"
    signal_cases._story(signal_root, "Spread moved 340 -> 385.125 bps")
    with closing(store.open_db(signal_root)) as signal:
        issuer_id = signal.execute("SELECT id FROM issuers").fetchone()[0]
        issuers.set_library_key(signal, issuer_id, signal_key)

    statements: list[str] = []
    stores.host.set_trace_callback(statements.append)
    try:
        staleness.scan(signal_root, stores.iq, stores.host, now=signal_cases.NOW)
    finally:
        stores.host.set_trace_callback(None)
    assert sum(sql.lstrip().startswith("INSERT INTO stale_note_events") for sql in statements) == 1

    staleness.scan(signal_root, stores.iq, stores.host, now=signal_cases.NOW)
    rows = stores.host.execute(
        "SELECT note_id, issuer_id, trigger_kind, delta_bps FROM stale_note_events"
    ).fetchall()
    assert rows == [(str(note_id), event_issuer, "signal", 45.125)]

    # An acknowledged event stored under the other alias still suppresses the same story.
    with stores.host:
        stores.host.execute(
            "UPDATE stale_note_events SET issuer_id = ?, acknowledged_at = ?",
            (prior_issuer, signal_cases.STAMP),
        )
    staleness.scan(signal_root, stores.iq, stores.host, now=signal_cases.NOW)
    assert staleness.review_badge(stores.host, note_id) is None

"""Cross-slice IQ admission, private Note search, and Signal staleness regressions."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest

from deploy_workflow import http_base
from deploy_workflow.accounts.store import LOCAL_IDENTITY_KEY, Account
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, notes, staleness, turn_prepare
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import Store
from deploy_workflow.signal import issuers, store
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE
from react_frontend import _AppRoutes, _SignalReplies, iq, iq_chat, routes_admin_users, routes_notes
from react_frontend.coverage_engine.authz import Principal
from tests import test_iq_chat_http_files as http_files
from tests import test_p2_14b1_notes_leading as note_cases
from tests import test_p2_14c_memory_staleness as signal_cases
from tests.test_iq_chat_http_wiring import Case

files_service = http_files.files_service
stores = note_cases.stores
_ADMIN = Account(
    1, "admin", "Admin", "admin@example.test", None, None, "admin", note_cases._NOW, False
)


@pytest.mark.parametrize(
    ("options", "expected", "locked", "pin_only"),
    [
        ({}, (True, False), False, False),
        ({"cosEnabled": False, "webEnabled": True}, (False, True), False, False),
        ({"webEnabled": True, "acceptPrivate": True}, (True, False), False, False),
        (
            {"cosEnabled": False, "webEnabled": True, "acceptPrivate": True},
            (False, False),
            False,
            False,
        ),
        ({"webEnabled": True, "acceptPrivate": True}, (True, False), False, True),
        ({"cosEnabled": False, "webEnabled": True}, (False, False), True, False),
    ],
    ids=["default", "public", "elevated-default", "elevated-custom", "private-pin", "scan-locked"],
)
def test_send_persists_effective_tools_through_turn_preparation(
    files_service: Callable[..., Case],
    options: dict[str, bool],
    expected: tuple[bool, bool],
    locked: bool,
    pin_only: bool,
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
    send_in_tx = iq_chat._send_in_tx

    def observe_preparation(
        db: sqlite3.Connection,
        deps: iq_chat.Deps,
        found: chat.Session,
        args: tuple[str, tuple[chat.Pin, ...], bool, int | None, tuple[str, ...]],
        message: iq_chat._MessageBody,
    ) -> iq_chat.Sent | iq_chat.Refused:
        db.set_trace_callback(statements.append)
        try:
            return send_in_tx(db, deps, found, args, message)
        finally:
            db.set_trace_callback(None)

    with (
        patch.object(iq_chat, "_send_in_tx", side_effect=observe_preparation),
        patch.object(turn_prepare, "prepare_turn", wraps=turn_prepare.prepare_turn) as prepare,
        patch.object(iq_chat, "resolve_topic_picks", wraps=iq_chat.resolve_topic_picks) as resolve,
    ):
        if pin_only:
            pin = chat.Pin("id:xq", "private-run", "a" * 64, "private")
            resolve.return_value = ((pin.key,), (pin,), False)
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
    ("grants", "clearance", "remaining"),
    [
        ([("acme", "private_read"), ("id:acme", "private_read")], None, []),
        ([("id:acme", "private_read")], None, []),
        ([("acme", "private_read"), ("id:acme", "owner")], None, []),
        ([("id:acme", "private_read")], "private_write", [("acme", "private_write")]),
    ],
    ids=["both-keys", "legacy-only", "bare-precedence", "canonical-grant"],
)
def test_admin_update_retires_legacy_private_note_grants(
    tmp_path: Path,
    stores: note_cases._Stores,
    grants: list[tuple[str, str]],
    clearance: str | None,
    remaining: list[tuple[str, str]],
) -> None:
    note_id = note_cases._new_draft(stores.iq, label="private", issuers=("acme",))
    note_cases._publish(stores, note_id)
    reader, query = note_cases._READER, "Refinancing"
    with stores.host:
        stores.host.executemany(
            "INSERT INTO deal_entitlements VALUES (?, ?, ?, ?, ?)",
            [(key, reader, grant, _ADMIN.id, note_cases._NOW.isoformat()) for key, grant in grants],
        )
    initial = notes.search(stores.iq, stores.host, query, actor_id=reader)
    assert [hit.idea_id for hit in initial] == [note_id]

    assert routes_admin_users.handle_deal_entitlements_post(
        Principal(_ADMIN, "account"),
        host_private_db_path=tmp_path / "host" / HOST_PRIVATE_FILE,
        payload={
            "issuer_id": "acme",
            "user_id": reader,
            "clearance": clearance,
            "before": "private_read",
            "reason": "Update access",
        },
    ) == (200, {"ok": True})
    rows = stores.host.execute(
        "SELECT issuer_id, clearance FROM deal_entitlements WHERE user_id = ?", (reader,)
    ).fetchall()
    assert rows == remaining
    hits = notes.search(stores.iq, stores.host, query, actor_id=reader)
    if clearance is None:
        assert hits == ()
    else:
        assert [hit.idea_id for hit in hits] == [note_id]


@pytest.mark.usefixtures("stores")
@pytest.mark.parametrize(
    "case",
    [
        (1, False, False, ("GET", "notes"), 503, {"error": "notes_unavailable"}),
        (1, True, False, ("GET", "notes"), 200, {"notes": []}),
        (None, True, False, ("GET", "notes"), 401, {"error": "unauthorized"}),
        (1, True, True, ("POST", "notes"), 403, {"error": "forbidden"}),
        (1, False, False, ("POST", "evidence"), 503, {"error": "notes_unavailable"}),
        (1, True, False, ("POST", "evidence"), 200, {"outcome": "draft_run"}),
        (1, False, False, ("GET", "notes?optional=1"), 200, {"available": False}),
        (1, True, False, ("GET", "notes?optional=1"), 200, {"notes": []}),
        (1, False, False, ("POST", "notes?optional=1"), 503, {"error": "notes_unavailable"}),
        (None, False, False, ("GET", "notes?optional=1"), 401, {"error": "unauthorized"}),
        (1, False, False, ("GET", "notes/17?optional=1"), 503, {"error": "notes_unavailable"}),
        (1, False, False, ("GET", "notes?optional=2"), 503, {"error": "notes_unavailable"}),
        (
            1,
            False,
            False,
            ("GET", "notes?optional=1&issuer_id=acme"),
            503,
            {"error": "notes_unavailable"},
        ),
    ],
    ids=[
        "unconfigured",
        "configured",
        "unauthenticated",
        "preview-write",
        "evidence-unconfigured",
        "evidence-configured",
        "optional-unconfigured",
        "optional-configured",
        "optional-post",
        "optional-unauthenticated",
        "optional-detail",
        "optional-bad-value",
        "optional-extra-query",
    ],
)
def test_local_note_request(
    tmp_path: Path,
    case: tuple[int | None, bool, bool, tuple[str, str], int, dict[str, object]],
) -> None:
    local_user_id, configured, preview, (method, endpoint), status, body = case
    layout = Layout(tmp_path / "shared")
    accounts = tmp_path / "iq"
    routes = _AppRoutes(
        tmp_path,
        b"",
        {},
        {},
        None,
        None,
        None,
        preview=preview,
        iq=iq.Deps(Store(accounts), layout, accounts, None),
        host_private_dir=tmp_path / "host" if configured else None,
    )
    handler = SimpleNamespace(
        account=replace(_ADMIN, identity_key=LOCAL_IDENTITY_KEY),
        auth_routes=None,
        local_user_id=local_user_id,
        command=method,
        sized_body=lambda _limit: b'{"issuerKey":"id:acme"}',
        _layout=layout,
        _service=SimpleNamespace(
            scheduler=SimpleNamespace(settings=SimpleNamespace(host_private_dir=None))
        ),
    )
    url = urlsplit(f"/connected/iq/{endpoint}")
    note_path = routes_notes._NOTE_PATH.fullmatch(url.path)
    with pytest.raises(http_base.Reply) as reply:
        routes_notes._note_request(cast(_SignalReplies, handler), url, routes, note_path)
    assert reply.value.status == status
    assert {key: reply.value.body[key] for key in body} == body


def _licensed_story(signal_root: Path, key: str) -> None:
    signal_cases._story(signal_root, "Spread moved 340 -> 385.125 bps")
    with closing(store.open_db(signal_root)) as signal:
        issuer_id = signal.execute("SELECT id FROM issuers").fetchone()[0]
        issuers.set_library_key(signal, issuer_id, key)


@pytest.mark.parametrize(
    "case",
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
    case: tuple[tuple[str, ...], str, str, str],
) -> None:
    note_keys, signal_key, event_issuer, prior_issuer = case
    note_id = note_cases._new_draft(stores.iq, issuers=note_keys)
    note_cases._publish(stores, note_id)
    signal_root = tmp_path / "shared"
    _licensed_story(signal_root, signal_key)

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


def test_staleness_ignores_empty_issuer_alias(tmp_path: Path, stores: note_cases._Stores) -> None:
    note_id = note_cases._new_draft(stores.iq, issuers=("id:",))
    note_cases._publish(stores, note_id)
    signal_root = tmp_path / "shared"
    _licensed_story(signal_root, "id:")

    staleness.scan(signal_root, stores.iq, stores.host, now=signal_cases.NOW)

    assert staleness.review_badge(stores.host, note_id) is None

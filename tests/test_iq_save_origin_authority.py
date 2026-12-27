import json
import sqlite3
from contextlib import closing
from http.client import parse_headers
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from test_screens_v2_http import OWNER, V1, V2, WATCHLIST
from test_screens_v2_put_answer_key import ADMIN, _hidden_desk, _put, _store, _World

from deploy_workflow import http_base
from deploy_workflow.accounts import screens, watchlists
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend import screens as screen_routes
from react_frontend.coverage_engine import watchlist_routes


@pytest.fixture(params=["screens", "watchlists"])
def save_case(request, tmp_path, monkeypatch):
    kind = request.param
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    authority = tmp_path / "authority.json"
    monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(authority))

    def generation(value):
        record = {
            "restore_generation": value,
            "authority_revision": "fixture",
            "revoked_grants": [],
        }
        authority.write_text(json.dumps(record | {"dated_at": "2026-01-01T00:00:00+00:00"}))

    generation(10)
    is_screen = kind == "screens"
    store = screens.Store(folder) if is_screen else watchlists.WatchlistStore(folder)
    route = screen_routes.reply if is_screen else watchlist_routes.reply

    def send(method, suffix="", body=None):
        raw = json.dumps(body).encode()
        handler = http_base.Handler.__new__(http_base.Handler)
        handler.command, handler.rfile = method, BytesIO(raw)
        handler.headers = parse_headers(BytesIO(f"Content-Length: {len(raw)}\r\n\r\n".encode()))
        handler._routes = SimpleNamespace(host_private_dir=tmp_path / "host")
        schema = "?schema=2" if is_screen and suffix != "/save-capability" else ""
        try:
            reply = route(handler, urlsplit(f"/connected/{kind}{suffix}{schema}"), store, OWNER)
        except http_base.Reply as error:
            reply = error
        data = json.loads(reply.body) if isinstance(reply.body, bytes) else reply.body
        return reply.status, data

    return kind, send, folder / f"{kind}.db", generation, V2 if is_screen else WATCHLIST


@pytest.mark.parametrize(
    "influence",
    [
        {"columns": ["rv.Peer 3Y DM"]},
        {"filter": {"op": "is_missing", "field": "peer_basis"}},
        {"sort": [{"field": "rv_signal", "dir": "asc"}]},
    ],
)
def test_save_authority(save_case, influence):
    kind, send, database, generation, plain = save_case
    supplied = influence if kind == "screens" else {"displayedView": influence}
    op = send("POST", "/save-capability")[1]["createOperationId"]
    body = plain | supplied | {"createOperationId": op}
    status, original = send("POST", body=body)
    assert send("POST", body=body | {"name": "different"})[1]["error"] == "revision_conflict"
    assert not {"originState", "originCause", "origin_state", "origin_cause"} & original.keys()
    with closing(sqlite3.connect(database)) as db:
        state, revision_id, marker = db.execute(
            f"SELECT origin_state, revision_id, pending_marker FROM {kind}"
        ).fetchone()
        assert state == "derived"
        assert json.loads(marker) == {
            "objectId": original["id"],
            "objectRevision": revision_id,
            "originState": "derived",
            "operationId": op,
        }
        assert db.execute(
            "SELECT operation_id, result_ref FROM save_operations WHERE committed_at IS NOT NULL"
        ).fetchall() == [(op, original["id"])]
    path = "/" + original["id"]
    assert send("PUT", path, plain | {"revision": 1})[1]["error"] == "revision_conflict"
    _, edited = send("PUT", path, plain | {"expectedSourceRevision": original["revisionToken"]})
    assert edited["revision"] == 2
    assert send("POST", body=body) == (status, original)
    generation(11)
    assert send("POST", body=body) == (status, original)
    _, restored = send("GET", path)
    assert restored["revision"] == 2 and restored["revisionToken"] != edited["revisionToken"]
    assert send("PUT", path, plain | {"expectedSourceRevision": edited["revisionToken"]})[0] == 409
    if kind == "screens":
        assert "selectionCreateOperationId" not in send("GET")[1]["screens"][0]
    create = send("POST", "/save-capability")[1]["createOperationId"]
    token = restored["revisionToken"]
    provenance = {"copiedFromId": original["id"], "copiedFromRevisionToken": token}
    assert send("POST", body=plain | provenance | {"createOperationId": create})[0] == status
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(f"SELECT DISTINCT origin_state FROM {kind}").fetchall() == [("derived",)]


def test_unattested_display_cannot_establish_neutral_origin(save_case):
    kind, send, database, _, plain = save_case
    op = send("POST", "/save-capability")[1]["createOperationId"]
    display = {"columns": ["rv.Peer 3Y DM"]} if kind == "screens" else {"columns": []}
    status, _ = send("POST", body=plain | {"displayedView": display, "createOperationId": op})
    assert status in (200, 201)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(f"SELECT origin_state FROM {kind}").fetchall() == [("derived",)]


def test_same_save_recovers_pending_binding_after_generation_bump(save_case):
    kind, send, database, generation, plain = save_case
    folder = database.parent.parent / "host"
    op = send("POST", "/save-capability")[1]["createOperationId"]
    body = plain | {"createOperationId": op}
    status, saved = send("POST", body=body)
    generation(11)
    with closing(open_host_private(folder)) as host:
        assert send("POST", body=body) == (status, saved)
        with closing(sqlite3.connect(database)) as db:
            marker, revision = db.execute(
                f"SELECT pending_marker, revision_id FROM {kind}"
            ).fetchone()
        assert marker is None
        proof = host.execute(
            "SELECT value FROM schema_meta WHERE key=?", (f"iq_save_binding:{kind}:{saved['id']}",)
        ).fetchone()
        assert json.loads(proof[0]) | {"digest": None} == {
            "objectId": saved["id"],
            "objectRevision": revision,
            "originState": "derived",
            "operationId": op,
            "bindingState": "confirmed",
            "digest": None,
        }


def test_hidden_desk_clear_requires_current_opaque_revision(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    account_files = tmp_path / "accounts"
    account_files.mkdir(mode=0o700)
    authority = tmp_path / "authority.json"
    record = {"restore_generation": 4, "authority_revision": "r1", "revoked_grants": []}
    authority.write_text(json.dumps(record | {"dated_at": "2026-01-01T00:00:00+00:00"}))
    monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(authority))
    lists = watchlists.WatchlistStore(account_files)
    store = _store(account_files, lists, _World())
    saved = _hidden_desk(store, lists)
    screen_id = saved["id"]
    clear = {"deskDefault": False}
    for body in (clear, clear | {"expectedSourceRevision": "old-revision"}):
        with pytest.raises(http_base.Reply) as error:
            _put(store, ADMIN, screen_id, body)
        assert error.value.status == 409 and error.value.body["error"] == "revision_conflict"
        assert store.get(1, screen_id, schema=2)["revision"] == 2
    token = store.get(1, screen_id, schema=2)["revisionToken"]
    reply = _put(store, ADMIN, screen_id, clear | {"expectedSourceRevision": token})
    assert reply.status == 200
    assert reply.body == {"id": screen_id, "deskDefault": False, "revision": 3}
    with store._db() as db:
        marker = db.execute(
            "SELECT pending_marker FROM screens WHERE id=?", (screen_id,)
        ).fetchone()
        receipt = db.execute("SELECT operation_id FROM save_operations WHERE action='update'")
        assert [row[0] for row in receipt] == [json.loads(marker[0])["operationId"]]


@pytest.mark.parametrize(
    "field",
    ["peer-3y-dm", "PEER__BASIS", "  dm - vs _ peer  ", "RV.Signal"],
)
def test_desk_fields_normalizes_separators_and_case(field):
    assert watchlists.desk_fields({"field": field})


def test_confirm_refuses_stale_authority_or_host_generation(save_case):
    kind, send, database, _, plain = save_case
    folder = database.parent.parent / "host"
    op = send("POST", "/save-capability")[1]["createOperationId"]
    _, saved = send("POST", body=plain | {"createOperationId": op})
    journal = watchlists.SaveJournal(database.parent, kind)
    store = (
        screens.Store(database.parent)
        if kind == "screens"
        else watchlists.WatchlistStore(database.parent)
    )
    open_host_private(folder).close()
    with closing(sqlite3.connect(database)) as db, db:
        db.execute(f"UPDATE {kind} SET restore_generation=99 WHERE id=?", (saved["id"],))
    target = watchlists.ConfirmTarget(folder, None)
    journal.confirm(store._write, target, saved["id"], op)
    sql = f"SELECT pending_marker FROM {kind} WHERE id=?"
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(sql, (saved["id"],)).fetchone()[0] is not None
    with closing(open_host_private(folder)) as host, host:
        assert (
            host.execute("SELECT 1 FROM schema_meta WHERE key LIKE 'iq_save_binding:%'").fetchall()
            == []
        )
        with closing(sqlite3.connect(database)) as db, db:
            db.execute(f"UPDATE {kind} SET restore_generation=10 WHERE id=?", (saved["id"],))
        host.execute("INSERT OR REPLACE INTO host_restore_state VALUES (1, 11, 'fixture')")
    journal.confirm(store._write, target, saved["id"], op)
    with closing(sqlite3.connect(database)) as db:
        assert db.execute(sql, (saved["id"],)).fetchone()[0] is not None
    with closing(open_host_private(folder)) as host:
        assert (
            host.execute("SELECT 1 FROM schema_meta WHERE key LIKE 'iq_save_binding:%'").fetchall()
            == []
        )


def test_direct_update_returns_revision_token_and_clears_hidden_desk(tmp_path, monkeypatch):
    account_files = tmp_path / "accounts"
    account_files.mkdir(mode=0o700)
    authority = tmp_path / "authority.json"
    record = {"restore_generation": 4, "authority_revision": "r1", "revoked_grants": []}
    authority.write_text(json.dumps(record | {"dated_at": "2026-01-01T00:00:00+00:00"}))
    monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(authority))
    lists = watchlists.WatchlistStore(account_files)
    store = _store(account_files, lists, _World())
    made = _hidden_desk(store, lists)
    done = store.update(
        9,
        admin=True,
        screen_id=made["id"],
        record={"deskDefault": False},
        now=screen_routes._now(),
        schema=2,
        expected_revision=2,
    )
    assert done == {"id": made["id"], "deskDefault": False, "revision": 3}
    visible = store.create(1, admin=False, record=V2, now=screen_routes._now(), schema=2)
    updated = store.update(
        1,
        admin=False,
        screen_id=visible["id"],
        record=V2 | {"name": "Updated"},
        now=screen_routes._now(),
        schema=2,
        expected_revision=1,
    )
    assert "revisionToken" in updated


def test_schema_v1_save_returns_and_checks_revision_token(tmp_path, monkeypatch):
    account_files = tmp_path / "accounts"
    account_files.mkdir(mode=0o700)
    authority = tmp_path / "authority.json"
    record = {"restore_generation": 4, "authority_revision": "r1", "revoked_grants": []}
    authority.write_text(json.dumps(record | {"dated_at": "2026-01-01T00:00:00+00:00"}))
    monkeypatch.setenv("CREDIT_OS_IQ_AUTHORITY", str(authority))
    store = screens.Store(account_files)
    now = screen_routes._now()
    op = store.save_capability(1)["createOperationId"]
    payload, create_save = watchlists.SaveInput.split(V1 | {"createOperationId": op}, create=True)
    created = store.create(1, admin=False, record=payload, now=now, schema=1, save=create_save)
    assert "revisionToken" in created
    assert "revision" not in created
    fetched = store.get(1, created["id"], schema=1)
    listed = store.listing(1)
    assert fetched["revisionToken"] == created["revisionToken"]
    assert "revision" not in fetched
    assert [item["revisionToken"] for item in listed] == [created["revisionToken"]]
    assert all("revision" not in item for item in listed)
    edit_payload, update_save = watchlists.SaveInput.split(
        V1 | {"name": "Renamed", "expectedSourceRevision": created["revisionToken"]},
        create=False,
    )
    updated = store.update(
        1,
        admin=False,
        screen_id=created["id"],
        record=edit_payload,
        now=now,
        schema=1,
        save=update_save,
    )
    assert updated["name"] == "Renamed"
    assert "revisionToken" in updated
    assert updated["revisionToken"] != created["revisionToken"]
    assert "revision" not in updated


def test_standalone_budget_uses_per_row_generation(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDIT_OS_IQ_AUTHORITY", raising=False)
    account_files = tmp_path / "accounts"
    account_files.mkdir(mode=0o700)
    store = watchlists.WatchlistStore(account_files)
    now = screen_routes._now()
    legacy = store.create(OWNER, WATCHLIST, now=now)
    other_legacy = store.create(OWNER, WATCHLIST | {"name": "Peer"}, now=now)
    assert "revisionToken" not in legacy
    assert "revisionToken" not in other_legacy
    with store._db() as db:
        previous = db.execute("SELECT * FROM watchlists WHERE id = ?", (legacy["id"],)).fetchone()
        other_row = db.execute(
            "SELECT * FROM watchlists WHERE id = ?", (other_legacy["id"],)
        ).fetchone()
    assert previous["restore_generation"] is None
    assert watchlists.row_generation(previous, None) is None
    payload, save = watchlists.SaveInput.split(
        WATCHLIST | {"expectedSourceRevision": watchlists.revision_token(previous, -1)},
        create=False,
    )
    updated = store.update(OWNER, legacy["id"], payload, expected_revision=save, now=now)
    assert "revisionToken" in updated
    token_bytes = len(', "revisionToken": ""') + 64
    assert watchlists._wire_bytes(updated) == watchlists._wire_bytes(previous, None) + token_bytes
    exact = watchlists._wire_bytes(updated) + watchlists._wire_bytes(other_row, None)
    with store._write() as db:
        saved_row = db.execute("SELECT * FROM watchlists WHERE id = ?", (legacy["id"],)).fetchone()
        assert watchlists.row_generation(saved_row, None) == -1
        monkeypatch.setattr(watchlists, "OWNER_BUDGET_BYTES", exact)
        watchlists._check_budget(db, updated, previous, None)
        monkeypatch.setattr(watchlists, "OWNER_BUDGET_BYTES", exact - 1)
        with pytest.raises(watchlists.BudgetExceeded):
            watchlists._check_budget(db, updated, previous, None)

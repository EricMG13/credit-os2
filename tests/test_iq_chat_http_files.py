"""Task 35 acceptance examples: POST /connected/iq/sessions/<id>/files."""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import socket
import time
import tracemalloc
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, files, holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat

LUNA = "copilot-luna-xhigh"
NANO_ONE = 100_000_000_000


def _make_factory(
    scripts: dict[str, scripted.Script] | None = None,
    *,
    clients: list[scripted.ScriptedClient] | None = None,
) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    inner = scripted.factory(lambda text: chosen.get(text, scripted.Script([])))

    def make(request: iq_runtime.ClientRequest) -> iq_runtime.IqClient:
        client = inner(request)
        if clients is not None:
            assert isinstance(client, scripted.ScriptedClient)
            clients.append(client)
        return client

    return make


@pytest.fixture
def files_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(
            *,
            listen: bool = True,
            iq_client_factory: iq_runtime.ClientFactory | None = None,
        ) -> Case:
            monkeypatch.setattr(holds, "worst_case_call", lambda _model: Decimal("1.00"))
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            if listen:
                case.serve(iq_client_factory=iq_client_factory or _make_factory())
            return case

        yield start


def _seed_budget(case: Case, limit: Decimal = Decimal("100.00")) -> None:
    now, admin_id = datetime.now(UTC), case.sessions["admin"][0].id
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _model: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, admin_id, limit, LUNA, actor_id=admin_id, now=now)


def _boot(
    files_service: Callable[..., Case], *, factory: iq_runtime.ClientFactory | None = None
) -> tuple[Case, str]:
    case = files_service(listen=False)
    _seed_budget(case)
    case.serve(iq_client_factory=factory or _make_factory())
    st, payload, raw = case.call("POST", "/sessions", {}, who="admin")
    assert st == 201, raw
    return case, str(payload["id"])


def _std_headers(overrides: Mapping[str, str | None] | None = None) -> dict[str, str]:
    base: dict[str, str | None] = {"X-IQ-File-Name": "note.txt", "X-IQ-File-Mark": "public"}
    base["X-IQ-Rev"] = "1"
    if overrides is not None:
        base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}


def _upload(
    client: Any,
    sid: str,
    data: bytes | None = b"hello",
    headers: Mapping[str, str] | None = None,
) -> tuple[int, dict[str, Any] | None, bytes]:
    hdrs = _std_headers() if headers is None else dict(headers)
    conn = HTTPConnection("127.0.0.1", client.port, timeout=10)
    try:
        conn.putrequest(
            "POST",
            f"/connected/iq/sessions/{sid}/files",
            skip_host=True,
            skip_accept_encoding=True,
        )
        conn.putheader("Host", client.host)
        conn.putheader("Origin", f"http://{client.host}")
        conn.putheader("Content-Type", "application/octet-stream")
        if data is not None and not any(k.lower() == "content-length" for k in hdrs):
            conn.putheader("Content-Length", str(len(data)))
        for name, value in hdrs.items():
            conn.putheader(name, value)
        if client.token is not None:
            conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders(data)
        reply = conn.getresponse()
        raw = reply.read()
        parsed = json.loads(raw) if raw else None
        return reply.status, parsed, raw
    finally:
        conn.close()


def _send(case: Case, sid: str, rev: int, text: str) -> tuple[int, dict[str, Any], str]:
    return case.call("POST", f"/sessions/{sid}/messages", {"rev": rev, "text": text}, who="admin")


def _wait_complete(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who="admin")
        assert st == 200, raw
        if payload["messages"] and all(m["state"] not in chat.RUNNING for m in payload["messages"]):
            return payload
        time.sleep(0.02)
    raise AssertionError("message did not finish in time")


def _file_rows(case: Case, sid: str) -> tuple[files.StoredFile, ...]:
    with ChatStore(case.folder).read() as db:
        return files.files_of(db, sid)


def _disk_files(case: Case) -> list[Path]:
    root = case.folder / files.FILES
    if not root.exists():
        return []
    return sorted(p for p in root.rglob("*") if p.is_file())


def _session_rev(case: Case, sid: str) -> int:
    with ChatStore(case.folder).read() as db:
        return chat.session(db, sid).rev


def test_1a_8_a_file_with_no_mark_is_400(files_service: Callable[..., Case]) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    for mark in (None, "", "secret", "PUBLIC"):
        hdrs = _std_headers({"X-IQ-File-Mark": mark})
        st, payload, raw = _upload(client, sid, b"Example P", hdrs)
        assert st == 400, raw
        assert payload == {"error": "unmarked", "message": iq_chat.CODES["unmarked"][1]}
    assert _file_rows(case, sid) == () and _disk_files(case) == [] and _session_rev(case, sid) == 1


def test_a_private_file_on_a_public_session(files_service: Callable[..., Case]) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    st, payload, raw = _upload(
        client, sid, b"Secret text", _std_headers({"X-IQ-File-Mark": "private"})
    )
    assert st == 409, raw
    assert payload == {
        "error": "label_would_rise",
        "message": iq_chat.CODES["label_would_rise"][1],
    }
    assert _file_rows(case, sid) == () and _disk_files(case) == [] and _session_rev(case, sid) == 1
    assert case.call("GET", f"/sessions/{sid}", who="admin")[1]["label"] == "public"

    for bad_accept in ("yes", "1", "True", ""):
        hdrs = _std_headers({"X-IQ-File-Mark": "private", "X-IQ-Accept-Private": bad_accept})
        bad_st, bad_payload, bad_raw = _upload(client, sid, b"Secret text", hdrs)
        assert bad_st == 400 and bad_payload is not None, bad_raw
        assert bad_payload["error"] == "invalid_request"
        assert _file_rows(case, sid) == () and _disk_files(case) == []

    ok_hdrs = _std_headers({"X-IQ-File-Mark": "private", "X-IQ-Accept-Private": "true"})
    ok_st, ok_payload, ok_raw = _upload(client, sid, b"Secret text", ok_hdrs)
    assert ok_st == 201, ok_raw
    assert ok_payload == {
        "id": 1,
        "name": "note.txt",
        "mark": "private",
        "state": "attached",
        "rev": 2,
        "scanStatus": "clean",
        "webLocked": True,
        "webLockReason": "private_session",
    }
    sess_st, sess, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert sess_st == 200 and sess["label"] == "private" and sess["rev"] == 2
    assert sess["files"] == [{"id": 1, "name": "note.txt", "mark": "private", "state": "attached"}]
    ev_st, ev, _ = case.call("GET", f"/sessions/{sid}/events?after=0&wait=0", who="admin")
    assert ev_st == 200
    assert any(e["kind"] == "notice" and "private" in e["body"] for e in ev["events"])


def test_a_file_with_an_old_rev_is_409(files_service: Callable[..., Case]) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    st1, p1, raw1 = _upload(client, sid, b"First")
    assert st1 == 201 and p1 is not None and p1["rev"] == 2, raw1

    exp_st, expected_current, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert exp_st == 200
    st2, p2, raw2 = _upload(client, sid, b"Stale", _std_headers({"X-IQ-Rev": "1"}))
    assert st2 == 409 and p2 is not None, raw2
    assert p2["error"] == "revision_conflict"
    assert p2["message"] == iq_chat.CODES["revision_conflict"][1]
    assert p2["current"] == expected_current
    assert len(_file_rows(case, sid)) == 1 and _session_rev(case, sid) == 2

    for bad_rev in (None, "", "-1", "abc", "9" * 5000, str(1 << 63)):
        bad_st, bad_p, bad_raw = _upload(client, sid, b"Bad", _std_headers({"X-IQ-Rev": bad_rev}))
        assert bad_st == 400 and bad_p is not None and bad_p["error"] == "invalid_request", bad_raw


def test_a_replacement_over_http(files_service: Callable[..., Case]) -> None:
    script = scripted.Script(
        [
            scripted.TurnStart("t1"),
            scripted.Call("c1", "read_attached_file", {"file_id": 1}),
            scripted.Delta("Read it."),
            scripted.Charge("r1", NANO_ONE),
            scripted.Idle(),
        ]
    )
    case, sid = _boot(files_service, factory=_make_factory({"Read memo": script}))
    client = case.clients["admin"]

    st1, p1, raw1 = _upload(
        client, sid, b"First version", _std_headers({"X-IQ-File-Name": "memo.txt"})
    )
    assert st1 == 201 and p1 is not None and p1["id"] == 1, raw1
    assert _send(case, sid, 2, "Read memo")[0] == 202
    done = _wait_complete(case, sid)
    rev_before = done["rev"]

    rep_hdrs = _std_headers(
        {"X-IQ-File-Name": "memo.txt", "X-IQ-Rev": str(rev_before), "X-IQ-Replaces": "1"}
    )
    st2, p2, raw2 = _upload(client, sid, b"Second version", rep_hdrs)
    assert st2 == 201 and p2 is not None, raw2
    assert p2 == {
        "id": 2,
        "name": "memo.txt",
        "mark": "public",
        "state": "attached",
        "rev": rev_before + 1,
        "scanStatus": "clean",
        "webLocked": True,
        "webLockReason": "attachment_scan_not_recorded",
    }

    sess_st, sess, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert sess_st == 200
    assert sess["files"] == [
        {"id": 1, "name": "memo.txt", "mark": "public", "state": "replaced"},
        {"id": 2, "name": "memo.txt", "mark": "public", "state": "attached"},
    ]
    assert sess["messages"][-1]["flags"] == [files.REPLACED_FLAG]
    ev_st, ev, _ = case.call("GET", f"/sessions/{sid}/events?after=0&wait=0", who="admin")
    assert ev_st == 200
    assert any(e["kind"] == "notice" and e["body"] == files.REPLACED_NOTICE for e in ev["events"])

    cur_rev = sess["rev"]
    disk_before = _disk_files(case)
    stale_rep = _std_headers({"X-IQ-Rev": str(cur_rev), "X-IQ-Replaces": "1"})
    st_stale, p_stale, _ = _upload(client, sid, b"Again", stale_rep)
    assert st_stale == 400 and p_stale is not None and p_stale["error"] == "invalid_request"
    assert _disk_files(case) == disk_before

    miss_rep = _std_headers({"X-IQ-Rev": str(cur_rev), "X-IQ-Replaces": "999999"})
    st_miss, p_miss, _ = _upload(client, sid, b"Missing", miss_rep)
    assert st_miss == 404 and p_miss is not None and p_miss["error"] == "not_found"
    assert _disk_files(case) == disk_before

    st_s2, p_s2, raw_s2 = case.call("POST", "/sessions", {}, who="admin")
    assert st_s2 == 201, raw_s2
    sid2 = str(p_s2["id"])
    cross_rep = _std_headers({"X-IQ-Rev": "1", "X-IQ-Replaces": "1"})
    st_cross, p_cross, _ = _upload(client, sid2, b"Cross-session", cross_rep)
    assert st_cross == 404 and p_cross is not None and p_cross["error"] == "not_found"
    assert _disk_files(case) == disk_before

    priv_hdrs = _std_headers(
        {"X-IQ-File-Mark": "private", "X-IQ-Rev": str(cur_rev), "X-IQ-Accept-Private": "true"}
    )
    st_priv, p_priv, _ = _upload(client, sid, b"Priv", priv_hdrs)
    assert st_priv == 201 and p_priv is not None
    disk_priv = _disk_files(case)
    low_hdrs = _std_headers(
        {
            "X-IQ-File-Mark": "public",
            "X-IQ-Rev": str(p_priv["rev"]),
            "X-IQ-Replaces": str(p_priv["id"]),
        }
    )
    st_low, p_low, _ = _upload(client, sid, b"Pub", low_hdrs)
    assert st_low == 400 and p_low is not None and p_low["error"] == "mark_lowered"
    pub_hash = hashlib.sha256(b"Pub").hexdigest()
    assert _disk_files(case) == disk_priv
    assert not (case.folder / files.FILES / sid / pub_hash).exists()


def test_a_file_over_10_mib_is_413(files_service: Callable[..., Case]) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]

    no_len_st, no_len_p, no_len_raw = _upload(client, sid, None, _std_headers())
    assert no_len_st == 411 and no_len_p is not None, no_len_raw
    assert no_len_p["error"] == "body_length_required"

    for bad_len in ("abc", "-1", "9" * 20):
        bad_st, bad_p, _ = _upload(client, sid, None, _std_headers({"Content-Length": bad_len}))
        assert bad_st == 400 and bad_p is not None and bad_p["error"] == "invalid_request"

    over_hdrs = _std_headers({"Content-Length": str(files.MAX_BYTES + 1)})
    over_st, over_p, over_raw = _upload(client, sid, None, over_hdrs)
    assert over_st == 413 and over_p is not None, over_raw
    assert over_p["error"] == "file_too_large"
    assert _file_rows(case, sid) == () and _disk_files(case) == []

    exact_st, exact_p, exact_raw = _upload(client, sid, b"x" * files.MAX_BYTES)
    assert exact_st == 201 and exact_p is not None, exact_raw
    assert _file_rows(case, sid)[0].size == files.MAX_BYTES


def test_a_file_name_that_leaves_the_folder_is_400(files_service: Callable[..., Case]) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    bad_names = (None, "", "..%2Fx", "a%2Fb", "a%5Cb", "a%00b", "a%0Ab", "%2e%2e")
    for bad_name in (*bad_names, "%ff", "bad%ZZ.txt", "CON.txt"):
        hdrs = _std_headers({"X-IQ-File-Name": bad_name})
        st, payload, raw = _upload(client, sid, b"Example P", hdrs)
        assert st == 400 and payload is not None, (bad_name, raw)
        assert payload["error"] == "invalid_request"
    assert _file_rows(case, sid) == () and _disk_files(case) == []

    lower_hdrs = {"x-iq-file-name": "memo%20one%20%28v2%29.txt", "x-iq-file-mark": "public"}
    ok_st, ok_p, ok_raw = _upload(client, sid, b"Encoded", {**lower_hdrs, "x-iq-rev": "1"})
    assert ok_st == 201 and ok_p is not None, ok_raw
    assert ok_p["name"] == "memo one (v2).txt"


def test_a_failed_rename_is_a_fixed_500_with_no_row(
    files_service: Callable[..., Case],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]

    def refuse(*_args: object) -> None:
        raise OSError(5, "Example U disk")

    monkeypatch.setattr(os, "replace", refuse)
    name_canary = "canary_secret_name.txt"
    body_canary = b"CANARY_SECRET_BYTES_9f2a"
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        st, payload, raw = _upload(
            client, sid, body_canary, _std_headers({"X-IQ-File-Name": name_canary})
        )
    assert st == 500, raw
    assert payload == {"error": http_base.FAILED}
    for secret in ("canary_secret_name", "CANARY_SECRET_BYTES_9f2a", "Example U"):
        assert secret not in caplog.text
        assert secret.encode("utf-8") not in raw
    assert _file_rows(case, sid) == () and _disk_files(case) == []
    assert _session_rev(case, sid) == 1


def test_an_attached_file_is_readable_at_once(files_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [
        scripted.TurnStart("t1"),
        scripted.Call("c1", "read_attached_file", {"file_id": 1}),
        scripted.Delta("Covenant checked."),
        scripted.Charge("r1", NANO_ONE),
        scripted.Idle(),
    ]
    factory = _make_factory({"Check file": scripted.Script(steps)}, clients=clients)
    case, sid = _boot(files_service, factory=factory)

    st, attached, raw = _upload(
        case.clients["admin"],
        sid,
        b"Leverage ratio must stay below 4.00x.",
        _std_headers({"X-IQ-File-Name": "covenant.txt"}),
    )
    assert st == 201 and attached is not None, raw
    send_st, _, send_raw = _send(case, sid, int(attached["rev"]), "Check file")
    assert send_st == 202, send_raw
    done = _wait_complete(case, sid)
    assert clients[0].sessions[0].answered["c1"] == "Leverage ratio must stay below 4.00x."
    assert done["messages"][-1]["cites"] == [
        {"source": "covenant.txt", "run": None, "asOf": None, "fileId": attached["id"]}
    ]


def _raw_http(
    client: Any, sid: str, extra: str, body: bytes = b"", *, shutdown_wr: bool = False
) -> bytes:
    with socket.create_connection(("127.0.0.1", client.port), timeout=5) as sock:
        req = (
            f"POST /connected/iq/sessions/{sid}/files HTTP/1.1\r\n"
            f"Host: {client.host}\r\nOrigin: http://{client.host}\r\n"
            f"Cookie: credit_os_session={client.token}\r\n{extra}\r\n"
        ).encode("ascii") + body
        sock.sendall(req)
        if not shutdown_wr:
            return sock.recv(4096)
        sock.shutdown(socket.SHUT_WR)
        return b"".join(iter(lambda: sock.recv(4096), b""))


def test_bad_headers_rejected_before_reading_body(
    files_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    body_reads, real_read = 0, iq_chat._read_file_body

    def spy_read(handler: Any, length: int) -> bytes:
        nonlocal body_reads
        body_reads += 1
        return real_read(handler, length)

    monkeypatch.setattr(iq_chat, "_read_file_body", spy_read)
    for overrides in (
        {"X-IQ-File-Name": None},
        {"X-IQ-File-Name": "CON.txt"},
        {"X-IQ-File-Mark": "secret"},
        {"X-IQ-Rev": None},
        {"X-IQ-Rev": "1\xa0"},
        {"X-IQ-Rev": "\x0b1"},
        {"X-IQ-Accept-Private": "true\xa0"},
        {"X-IQ-Accept-Private": "\x0btrue"},
    ):
        st, payload, raw = _upload(client, sid, b"Payload", _std_headers(overrides))
        assert st == 400 and payload is not None, (overrides, raw)
    hdrs = (
        "Content-Length: 100\r\nX-IQ-File-Name: CON.txt\r\n"
        "X-IQ-File-Mark: public\r\nX-IQ-Rev: 1\r\n"
    )
    dup = (
        "Content-Length: 9\r\nX-IQ-File-Name: a.txt\r\n"
        "X-IQ-File-Mark: public\r\nX-IQ-Rev: 1\r\nX-IQ-Rev: 1\r\n"
    )
    assert b"400 Bad Request" in _raw_http(client, sid, hdrs)
    assert b"400 Bad Request" in _raw_http(client, sid, dup)
    assert body_reads == 0 and _file_rows(case, sid) == () and _disk_files(case) == []


def test_truncated_10_mib_body_fails_400_without_full_allocation(
    files_service: Callable[..., Case],
) -> None:
    case, sid = _boot(files_service)
    hdrs = (
        f"Content-Length: {files.MAX_BYTES}\r\nX-IQ-File-Name: big.bin\r\n"
        "X-IQ-File-Mark: public\r\nX-IQ-Rev: 1\r\n"
    )
    reply = _raw_http(case.clients["admin"], sid, hdrs, b"12345", shutdown_wr=True)
    assert b"400 Bad Request" in reply and b"invalid_request" in reply
    assert _file_rows(case, sid) == () and _disk_files(case) == []

    class _FakeHandler:
        rfile = io.BytesIO(b"12345")

    tracemalloc.start()
    try:
        with pytest.raises(http_base.Reply) as exc_info:
            iq_chat._read_file_body(cast(http_base.Handler, _FakeHandler()), files.MAX_BYTES)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert exc_info.value.status == 400 and peak < 256 * 1024


def test_mid_upload_account_changes_and_stale_rev_refusals(
    files_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case, sid = _boot(files_service)
    client = case.clients["admin"]
    admin_acct, token = case.sessions["admin"]
    admin_id, admin2_id = admin_acct.id, case.sessions["admin2"][0].id
    assert case.call("POST", f"/sessions/{sid}/read", {"reason": "audit"}, who="admin2")[0] == 200
    real_read = iq_chat._read_file_body
    pending: list[Callable[[], None]] = []

    def mutate_read(handler: Any, length: int) -> bytes:
        data = real_read(handler, length)
        if pending:
            pending.pop(0)()
        return data

    def adb_do(fn: Callable[[Any], Any]) -> Any:
        with closing(account_store.open_db(case.folder, create=False)) as adb:
            return fn(adb)

    monkeypatch.setattr(iq_chat, "_read_file_body", mutate_read)
    pending.append(lambda: adb_do(lambda a: account_store.set_profile_type(a, admin_id, "analyst")))
    st, p, _ = _upload(client, sid, b"Demoted")
    assert st == 404 and p is not None and p["error"] == "not_found"
    adb_do(lambda a: account_store.set_profile_type(a, admin_id, "admin"))
    pending.append(lambda: adb_do(lambda a: sessions.end_session(a, token)))
    st, p, _ = _upload(client, sid, b"SignedOut")
    assert st == 401 and p is not None and p["error"] == "unauthorized"
    client.token = adb_do(lambda a: sessions.mint_session(a, admin_id, now=datetime.now(UTC)))
    pending.append(lambda: adb_do(lambda a: account_store.disable_account(a, admin_id)))
    st, p, _ = _upload(client, sid, b"Disabled")
    assert st == 401 and p is not None and p["error"] == "unauthorized"
    assert _file_rows(case, sid) == () and _disk_files(case) == []
    adb_do(lambda a: account_store.enable_account(a, admin_id))
    client.token = adb_do(lambda a: sessions.mint_session(a, admin_id, now=datetime.now(UTC)))

    real_attach = files.attach

    def reassign(*args: Any, **kwargs: Any) -> files.StoredFile:
        with ChatStore(case.folder).write() as db:
            db.execute("UPDATE sessions SET owner_id = ?, rev = 2 WHERE id = ?", (admin2_id, sid))
        return real_attach(*args, **kwargs)

    monkeypatch.setattr(files, "attach", reassign)
    st_own, p_own, raw_own = _upload(client, sid, b"Reassigned")
    assert st_own == 403 and p_own is not None and p_own["error"] == "forbidden"
    assert b"adminReads" not in raw_own and b"audit" not in raw_own

    with ChatStore(case.folder).write() as db:
        db.execute("UPDATE sessions SET owner_id = ?, rev = 1 WHERE id = ?", (admin_id, sid))

    def drop_session(*_args: Any, **_kwargs: Any) -> files.StoredFile:
        with ChatStore(case.folder).write() as db:
            db.execute("DELETE FROM admin_reads WHERE session_id = ?", (sid,))
            db.execute("DELETE FROM events WHERE session_id = ?", (sid,))
            db.execute("DELETE FROM sessions WHERE id = ?", (sid,))
        raise chat.RevConflict(2)

    monkeypatch.setattr(files, "attach", drop_session)
    st_del, p_del, _ = _upload(client, sid, b"Deleted")
    assert st_del == 404 and p_del is not None and p_del["error"] == "not_found"

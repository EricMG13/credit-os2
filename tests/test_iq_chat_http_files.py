"""Task 35 acceptance examples: POST /connected/iq/sessions/<id>/files."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow import http_base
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
            clients.append(client)
        return client

    return make


@pytest.fixture
def files_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., Case]]:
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
    files_service: Callable[..., Case],
    *,
    factory: iq_runtime.ClientFactory | None = None,
) -> tuple[Case, str]:
    case = files_service(listen=False)
    _seed_budget(case)
    case.serve(iq_client_factory=factory or _make_factory())
    st, payload, raw = case.call("POST", "/sessions", {}, who="admin")
    assert st == 201, raw
    return case, str(payload["id"])


def _std_headers(overrides: Mapping[str, str | None] | None = None) -> dict[str, str]:
    base: dict[str, str | None] = {
        "X-IQ-File-Name": "note.txt",
        "X-IQ-File-Mark": "public",
        "X-IQ-Rev": "1",
    }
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
    assert _file_rows(case, sid) == ()
    assert _disk_files(case) == []
    assert _session_rev(case, sid) == 1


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
    assert _file_rows(case, sid) == ()
    assert _session_rev(case, sid) == 1
    assert case.call("GET", f"/sessions/{sid}", who="admin")[1]["label"] == "public"

    for bad_accept in ("yes", "1", "True", ""):
        hdrs = _std_headers({"X-IQ-File-Mark": "private", "X-IQ-Accept-Private": bad_accept})
        bad_st, bad_payload, bad_raw = _upload(client, sid, b"Secret text", hdrs)
        assert bad_st == 400 and bad_payload is not None, bad_raw
        assert bad_payload["error"] == "invalid_request"
        assert _file_rows(case, sid) == ()

    ok_hdrs = _std_headers({"X-IQ-File-Mark": "private", "X-IQ-Accept-Private": "true"})
    ok_st, ok_payload, ok_raw = _upload(client, sid, b"Secret text", ok_hdrs)
    assert ok_st == 201, ok_raw
    assert ok_payload == {
        "id": 1,
        "name": "note.txt",
        "mark": "private",
        "state": "attached",
        "rev": 2,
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
    stale_rep = _std_headers({"X-IQ-Rev": str(cur_rev), "X-IQ-Replaces": "1"})
    st_stale, p_stale, _ = _upload(client, sid, b"Again", stale_rep)
    assert st_stale == 400 and p_stale is not None and p_stale["error"] == "invalid_request"

    miss_rep = _std_headers({"X-IQ-Rev": str(cur_rev), "X-IQ-Replaces": "999999"})
    st_miss, p_miss, _ = _upload(client, sid, b"Missing", miss_rep)
    assert st_miss == 404 and p_miss is not None and p_miss["error"] == "not_found"

    priv_hdrs = _std_headers(
        {"X-IQ-File-Mark": "private", "X-IQ-Rev": str(cur_rev), "X-IQ-Accept-Private": "true"}
    )
    st_priv, p_priv, _ = _upload(client, sid, b"Priv", priv_hdrs)
    assert st_priv == 201 and p_priv is not None
    low_hdrs = _std_headers(
        {
            "X-IQ-File-Mark": "public",
            "X-IQ-Rev": str(p_priv["rev"]),
            "X-IQ-Replaces": str(p_priv["id"]),
        }
    )
    st_low, p_low, _ = _upload(client, sid, b"Pub", low_hdrs)
    assert st_low == 400 and p_low is not None and p_low["error"] == "mark_lowered"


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
    bad_names = (
        None,
        "",
        "..%2Fx",
        "a%2Fb",
        "a%5Cb",
        "a%00b",
        "a%0Ab",
        "%2e%2e",
        "%ff",
        "bad%ZZ.txt",
        "CON.txt",
    )
    for bad_name in bad_names:
        hdrs = _std_headers({"X-IQ-File-Name": bad_name})
        st, payload, raw = _upload(client, sid, b"Example P", hdrs)
        assert st == 400 and payload is not None, (bad_name, raw)
        assert payload["error"] == "invalid_request"
    assert _file_rows(case, sid) == () and _disk_files(case) == []

    lower_hdrs = {
        "x-iq-file-name": "memo%20one%20%28v2%29.txt",
        "x-iq-file-mark": "public",
        "x-iq-rev": "1",
    }
    ok_st, ok_p, ok_raw = _upload(client, sid, b"Encoded", lower_hdrs)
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

"""Independent answer key for IQ slice 1b HTTP core, start-up, and memory routes."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import make_account
from test_coverage_idor_http_answer_key import _Client, _mint_accounts, _serving

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, install, memory, schema_1b, signal_carry
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq, iq_1b, iq_chat

IQ = "/connected/iq"
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)
_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER", "BEGIN IMMEDIATE")


def _mint_extra_admin(accounts_dir: Path, name: str, email: str) -> tuple[accounts.Account, str]:
    now = datetime.now(UTC)
    first, last = name.split()
    with closing(accounts.open_db(accounts_dir)) as db:
        acct = make_account(db, name, email, "admin", given_name=first, family_name=last, now=now)
        return acct, sessions.mint_session(db, acct.id, now=now)


class Case:
    def __init__(self, layout: Layout, folder: Path, web: Path, stack: ExitStack) -> None:
        self.layout, self.folder, self.web, self.stack = layout, folder, web, stack
        self.sessions = _mint_accounts(folder)
        self.sessions["admin2"] = _mint_extra_admin(folder, "Second Admin", "o-adm2@example.org")
        self.sessions["former"] = _mint_extra_admin(folder, "Former Admin", "o-adm3@example.org")
        self.clients: dict[str, _Client] = {}

    def serve(self, *, sign_in: bool = True) -> Case:
        self.stack.close()
        factory = scripted.factory(lambda _text: scripted.Script([]))
        opts: dict[str, Any] = {"iq_client_factory": factory}
        if sign_in:
            opts.update(sign_in=True, accounts_dir=self.folder)
        self.server = self.stack.enter_context(_serving(self.layout.root, self.web, **opts))
        self.clients = {
            k: _Client(self.server, tok if sign_in else None)
            for k, (_, tok) in self.sessions.items()
        }
        return self

    def call(
        self, method: str, endpoint: str, body: Any = None, *, who: str = "admin"
    ) -> tuple[int, dict[str, Any], str]:
        return self.clients[who].send(method, IQ + endpoint, body)

    def raw(
        self, method: str, endpoint: str, body: bytes | None = None, *, who: str = "admin"
    ) -> tuple[int, bytes, dict[str, str]]:
        return self.clients[who].raw(method, IQ + endpoint, body)

    @property
    def iq_path(self) -> Path:
        return self.folder / iq_store.FILE

    def ensure_1b(self) -> None:
        iq_store.Store(self.folder)
        ChatStore(self.folder)
        install.ensure(self.folder, schema_1b.FAMILY)


@pytest.fixture
def iq_service(tmp_path: Path) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(*, listen: bool = True, sign_in: bool = True) -> Case:
            base = cleanup.enter_context(
                TemporaryDirectory(dir=None if os.name == "nt" else "/tmp")
            )
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            return case.serve(sign_in=sign_in) if listen else case

        yield start


def _assert_iq_unavailable(
    reply: tuple[int, dict[str, Any], str], *, reason: str | None = None
) -> None:
    status, payload, _ = reply
    assert status == 409, reply
    assert payload["error"] == "iq_unavailable"
    expected = {"error", "message", "reason"} if reason is not None else {"error", "message"}
    assert set(payload) == expected
    assert payload["message"] == iq._refusal("iq_unavailable")["message"]
    if reason is not None:
        assert payload["reason"] == reason


def _assert_404_byte_identical(
    case: Case, method: str, target_ep: str, absent_ep: str, body: bytes | None
) -> None:
    t_st, t_raw, t_hdrs = case.raw(method, target_ep, body, who="admin")
    a_st, a_raw, a_hdrs = case.raw(method, absent_ep, body, who="admin")
    assert t_st == a_st == 404 and t_raw == a_raw
    assert t_hdrs["content-type"] == a_hdrs["content-type"]
    assert json.loads(t_raw)["error"] == "not_found"


def _seed_memory_rows(case: Case) -> dict[str, memory.MemoryRow]:
    case.ensure_1b()
    a1, a2, former = (case.sessions[k][0].id for k in ("admin", "admin2", "former"))
    carried = signal_carry.Carried(
        1, "news", "https://news.example.test/p", False, 1, 0, "0123456789abcdef"
    )
    with ChatStore(case.folder).write() as db:
        sess = chat.new_session(db, a1, "copilot-luna-xhigh", context_bytes=100, now=NOW)
    with install.connect(case.iq_path) as db:
        a_pub = memory.add(db, memory.PageWriter(a1), "Admin A public note", now=NOW)
        a_sig = memory.add(
            db, memory.SessionWriter(a1, sess.id), "Admin A signal-carrying note", now=NOW
        )
        with db:
            signal_carry.carry(db, signal_carry.Holder("memory", a_sig.id), (carried,), now=NOW)
        b_priv = memory.add(
            db, memory.PageWriter(a2), "Admin B private note", now=NOW, label="private"
        )
        f_pub = memory.add(db, memory.PageWriter(former), "Former admin note", now=NOW)
    return {"a_pub": a_pub, "a_sig": a_sig, "b_priv": b_priv, "f_pub": f_pub}


def _assert_auth_and_origin_guards(
    case: Case, own_id: int, other_id: int, edit_bytes: bytes
) -> None:
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["admin2"][0].id)
    assert case.call("GET", "/memory", who="admin2")[0] == 401
    dis_edit = case.call("PATCH", f"/memory/{other_id}", {"rev": 1, "text": "x"}, who="admin2")
    assert dis_edit[0] == 401

    client = case.clients["admin"]
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        conn.putrequest("GET", f"{IQ}/memory", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.endheaders()
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 401
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        conn.putrequest("PATCH", f"{IQ}/memory/{own_id}", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(edit_bytes)))
        conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders(edit_bytes)
        resp = conn.getresponse()
        resp.read()
        assert resp.status == 403


def test_memory_routes_owner_only(iq_service: Callable[..., Case]) -> None:
    case = iq_service(listen=False)
    rows = _seed_memory_rows(case)
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, case.sessions["former"][0].id, "analyst")
    case.serve()

    st, body, _ = case.call("GET", "/memory", who="admin")
    assert st == 200 and body["privatePartExists"] is False
    assert [row["id"] for row in body["rows"]] == [rows["a_pub"].id, rows["a_sig"].id]
    assert "Admin B private note" not in json.dumps(body)

    st2, body2, _ = case.call("GET", "/memory", who="admin2")
    assert st2 == 200 and body2["privatePartExists"] is True
    assert [row["id"] for row in body2["rows"]] == [rows["b_priv"].id]

    for who in ("reader", "a", "former"):
        for method, endpoint, payload in (
            ("GET", "/memory", None),
            ("PATCH", f"/memory/{rows['f_pub'].id}", {"rev": 1, "text": "hijack"}),
            ("PUT", f"/memory/{rows['a_pub'].id}", {"rev": 1, "text": "hijack"}),
            ("POST", "/memory/999999/remove", {"rev": 1}),
            ("DELETE", f"/memory/{rows['f_pub'].id}", {"rev": 1}),
        ):
            err_st, err_body, _ = case.call(method, endpoint, payload, who=who)
            assert err_st == 403 and err_body["error"] == "forbidden"

    edit_bytes = json.dumps({"rev": 1, "text": "overwrite"}).encode("utf-8")
    rm_bytes = json.dumps({"rev": 1}).encode("utf-8")
    _assert_404_byte_identical(
        case, "PATCH", f"/memory/{rows['b_priv'].id}", "/memory/999999999", edit_bytes
    )
    _assert_404_byte_identical(
        case, "PUT", f"/memory/{rows['b_priv'].id}", "/memory/abc", edit_bytes
    )
    _assert_404_byte_identical(
        case, "POST", f"/memory/{rows['b_priv'].id}/remove", "/memory/999999999/remove", rm_bytes
    )
    _assert_404_byte_identical(
        case, "DELETE", f"/memory/{rows['b_priv'].id}", "/memory/0", rm_bytes
    )
    with install.connect(case.iq_path, "ro") as db:
        assert memory.listing(db, case.sessions["admin2"][0].id) == (rows["b_priv"],)

    _assert_auth_and_origin_guards(case, rows["a_pub"].id, rows["b_priv"].id, edit_bytes)
    no_sign_in = iq_service(listen=False).serve(sign_in=False)
    assert no_sign_in.call("GET", "/memory")[0] == 404


def _assert_invalid_edits(case: Case, memory_id: int) -> None:
    for bad_text in ("", "x" * 2001, "bad\ttext", "bad\0text"):
        txt_st, txt_body, _ = case.call(
            "PATCH", f"/memory/{memory_id}", {"rev": 4, "text": bad_text}
        )
        assert txt_st == 400 and txt_body["error"] == "invalid_text"
    for bad_payload in (
        {"rev": True, "text": "ok"},
        {"text": "missing rev"},
        {"rev": 4},
        {"rev": 4, "text": "ok", "label": "secret"},
    ):
        req_st, req_body, _ = case.call("PATCH", f"/memory/{memory_id}", bad_payload)
        assert req_st == 400 and req_body["error"] == "invalid_request"


def _expected_row(row: memory.MemoryRow) -> dict[str, object]:
    return {
        "id": row.id,
        "label": row.label,
        "text": row.text,
        "state": row.state,
        "rev": row.rev,
        "writtenInSession": row.written_in_session,
        "createdAt": row.created_at,
        "changedAt": row.changed_at,
    }


def test_memory_edit_label_rules_over_http(
    iq_service: Callable[..., Case],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(iq_chat, "_now", lambda: LATER)
    case = iq_service(listen=False)
    case.ensure_1b()
    admin_id = case.sessions["admin"][0].id
    with install.connect(case.iq_path) as db:
        pub = memory.add(db, memory.PageWriter(admin_id), "Initial public fact", now=NOW)
        priv = memory.add(
            db, memory.PageWriter(admin_id), "Initial private fact", now=NOW, label="private"
        )
    case.serve()

    st, listed, _ = case.call("GET", "/memory")
    assert st == 200 and listed["privatePartExists"] is True
    assert listed["rows"] == [_expected_row(pub), _expected_row(priv)]

    st1, r1, _ = case.call("PATCH", f"/memory/{pub.id}", {"rev": 1, "text": "Updated public fact"})
    assert st1 == 200 and r1["label"] == "public" and r1["rev"] == 2
    assert r1["changedAt"] == LATER.isoformat() and r1["createdAt"] == NOW.isoformat()

    st2, r2, _ = case.call(
        "PUT", f"/memory/{pub.id}", {"rev": 2, "text": "Kept public fact", "label": "public"}
    )
    assert st2 == 200 and r2["label"] == "public" and r2["rev"] == 3

    st3, r3, _ = case.call(
        "PATCH", f"/memory/{pub.id}", {"rev": 3, "text": "Raised private fact", "label": "private"}
    )
    assert st3 == 200 and r3["label"] == "private" and r3["rev"] == 4

    with caplog.at_level(logging.INFO):
        caplog.clear()
        bad_st, bad_body, bad_raw = case.call(
            "PATCH",
            f"/memory/{priv.id}",
            {"rev": 1, "text": "Sensitive secret text", "label": "public"},
        )
        assert bad_st == 400 and bad_body["error"] == "label_lowered"
        assert "Sensitive secret text" not in bad_raw
        assert "Sensitive secret text" not in caplog.text

    st4, r4, _ = case.call(
        "PATCH", f"/memory/{priv.id}", {"rev": 1, "text": "Still private fact", "label": None}
    )
    assert st4 == 200 and r4["label"] == "private" and r4["rev"] == 2
    _assert_invalid_edits(case, pub.id)

    c_st, c_body, _ = case.call("PATCH", f"/memory/{pub.id}", {"rev": 1, "text": "stale edit"})
    assert c_st == 409 and c_body["error"] == "revision_conflict"
    assert c_body["current"] == {"id": pub.id, "rev": 4, "state": "active"}

    rm_st, rm_body, _ = case.call("POST", f"/memory/{pub.id}/remove", {"rev": 4})
    assert rm_st == 200 and rm_body["state"] == "removed" and rm_body["rev"] == 5
    del_st, del_body, _ = case.call("DELETE", f"/memory/{priv.id}", {"rev": 2})
    assert del_st == 200 and del_body["state"] == "removed" and del_body["rev"] == 3

    st_after, body_after, _ = case.call("GET", "/memory")
    assert st_after == 200 and body_after == {"rows": [], "privatePartExists": False}

    for method, ep, payload in (
        ("PATCH", f"/memory/{pub.id}", {"rev": 5, "text": "after remove"}),
        ("POST", f"/memory/{pub.id}/remove", {"rev": 5}),
    ):
        rc_st, rc_body, _ = case.call(method, ep, payload)
        assert rc_st == 409 and rc_body["error"] == "revision_conflict"
        assert rc_body["current"] == {"id": pub.id, "rev": 5, "state": "removed"}

    status, created, _ = case.call("POST", "/memory", {"text": "New desk note"})
    assert status == 201
    assert (created["text"], created["label"], created["rev"]) == ("New desk note", "public", 1)
    assert case.call("POST", "/memory", {})[:2] == (
        400,
        {"error": "invalid_text", "message": iq_1b.CODES["invalid_text"][1]},
    )
    invalid = case.call("POST", "/memory", {"text": "Note", "label": "unknown"}, who="admin")
    assert invalid[0] == 400 and invalid[1]["error"] == "invalid_request"
    assert case.call("POST", "/memory", {"text": "Note"}, who="a")[0] == 403
    assert case.call("GET", f"/memory/{pub.id}")[0] == 405


def test_no_dollar_figure_in_any_1b_reply(iq_service: Callable[..., Case]) -> None:
    for code, (status, sentence) in iq_1b.CODES.items():
        assert isinstance(status, int) and sentence.endswith("."), code
        assert "$" not in sentence and "USD" not in sentence, code

    case = iq_service(listen=False)
    case.ensure_1b()
    with install.connect(case.iq_path) as db:
        writer = memory.PageWriter(case.sessions["admin"][0].id)
        row = memory.add(db, writer, "Management tone constructive", now=NOW)
    case.serve()

    oversized = b"x" * (iq_1b.MAX_BODY + 1)
    replies = [
        case.call("GET", "/memory", who="admin"),
        case.call("POST", "/memory", {"text": "Fresh public context"}),
        case.call("POST", "/memory", {"text": "Invalid label", "label": False}),
        case.call("PATCH", f"/memory/{row.id}", {"rev": 1, "text": "Updated view"}),
        case.call(
            "PUT", f"/memory/{row.id}", {"rev": 2, "text": "Raised view", "label": "private"}
        ),
        case.call("PATCH", f"/memory/{row.id}", {"rev": 3, "text": "bad", "label": "public"}),
        case.call("PATCH", f"/memory/{row.id}", {"rev": 3, "text": ""}),
        case.call("PATCH", f"/memory/{row.id}", {"rev": 1, "text": "stale"}),
        case.call("GET", "/memory", who="a"),
        case.call("GET", f"/memory/{row.id}"),
        case.call("DELETE", f"/memory/{row.id}", {"rev": 3}),
        case.call("PATCH", "/memory/999999", {"rev": 1, "text": "missing"}),
    ]
    over_st, over_raw, _ = case.raw("PATCH", f"/memory/{row.id}", oversized, who="admin")
    replies.append((over_st, json.loads(over_raw), over_raw.decode("utf-8")))

    off_case = iq_service(listen=False)
    with closing(sqlite3.connect(off_case.iq_path)) as db, db:
        db.execute("CREATE TABLE x (id INTEGER)")
    off_case.iq_path.chmod(0o600)
    off_case.serve()
    replies.append(off_case.call("GET", "/memory", who="admin"))
    replies.append(off_case.call("GET", "/memory", who="a"))

    for status, _, raw_text in replies:
        assert "$" not in raw_text and "USD" not in raw_text, (status, raw_text)


def _assert_partial_1b_starts_off(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    partial = iq_service(listen=False)
    iq_store.Store(partial.folder)
    ChatStore(partial.folder)
    with closing(sqlite3.connect(partial.iq_path)) as db, db:
        db.execute("CREATE TABLE memory_revs (id INTEGER)")
    original_bytes = partial.iq_path.read_bytes()
    recover_calls = 0

    def count_recover(_self: iq_runner.Runner) -> None:
        nonlocal recover_calls
        recover_calls += 1

    monkeypatch.setattr(iq_runner.Runner, "recover", count_recover)
    partial.serve()
    assert recover_calls == 0 and partial.iq_path.read_bytes() == original_bytes
    _assert_iq_unavailable(partial.call("GET", "/memory", who="admin"), reason="not_this_build")
    _assert_iq_unavailable(
        partial.call("POST", "/memory", {"text": "Note"}), reason="not_this_build"
    )
    _assert_iq_unavailable(partial.call("GET", "/memory", who="a"), reason=None)
    _assert_iq_unavailable(partial.call("GET", "/sessions", who="admin"), reason="not_this_build")


def _assert_copy_failure_stops_startup(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = iq_service(listen=False)
    iq_store.Store(broken.folder)
    ChatStore(broken.folder)
    before_fail = broken.iq_path.read_bytes()
    recover_calls = 0

    def count_recover(_self: iq_runner.Runner) -> None:
        nonlocal recover_calls
        recover_calls += 1

    def fail_copy(_live: Path, _backup_name: str) -> Path:
        raise install.CopyFailed("fixture iq1b backup failure")

    monkeypatch.setattr(iq_runner.Runner, "recover", count_recover)
    monkeypatch.setattr(install, "verified_copy", fail_copy)
    with pytest.raises(accounts.StoreError) as exc_info:
        broken.serve()
    assert not isinstance(exc_info.value, iq_store.StoreRefused)
    assert recover_calls == 0 and broken.iq_path.read_bytes() == before_fail


def test_every_ensure_returns_before_recover(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case = iq_service(listen=False)
    timeline: list[tuple[str, str]] = []
    original_ensure = install.ensure
    original_recover = iq_runner.Runner.recover

    def tracked_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        conn = _REAL_CONNECT(*args, **kwargs)
        target = str(args[0]) if args else ""
        if target.endswith(iq_store.FILE) or f"{iq_store.FILE}?" in target:
            conn.set_trace_callback(
                lambda sql: (
                    timeline.append(("sql_write", sql))
                    if sql.lstrip().upper().startswith(_WRITES)
                    else None
                )
            )
        return conn

    def tracked_ensure(
        folder: Path, family: install.Family, *, copy: Callable[[Path], Path] | None = None
    ) -> None:
        timeline.append(("ensure_start", family.name))
        try:
            original_ensure(folder, family, copy=copy)
        finally:
            timeline.append(("ensure_done", family.name))

    def tracked_recover(self_runner: iq_runner.Runner) -> None:
        timeline.append(("recover", ""))
        original_recover(self_runner)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", tracked_connect)
        patch.setattr(install, "ensure", tracked_ensure)
        patch.setattr(iq_runner.Runner, "recover", tracked_recover)
        case.serve()

    ensure_done = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_done"]
    ensure_start = [(i, n) for i, (k, n) in enumerate(timeline) if k == "ensure_start"]
    recover_at = [i for i, (k, _) in enumerate(timeline) if k == "recover"]
    assert len(recover_at) == 1 and len(ensure_done) == len(ensure_start)
    assert [n for _, n in ensure_done][:2] == ["chat", "iq1b"]
    assert all(idx < recover_at[0] for idx, _ in ensure_done)
    gaps = [
        *((ensure_done[i][0] + 1, ensure_start[i + 1][0]) for i in range(len(ensure_done) - 1)),
        (ensure_done[-1][0] + 1, recover_at[0]),
    ]
    assert all(item[0] != "sql_write" for start, end in gaps for item in timeline[start:end])

    _assert_partial_1b_starts_off(iq_service, monkeypatch)
    _assert_copy_failure_stops_startup(iq_service, monkeypatch)

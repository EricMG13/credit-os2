"""Task 30 acceptance examples: HTTP wiring and start-up for IQ chat."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import make_account
from test_coverage_idor_http_answer_key import _Client, _mint_accounts

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, chat_backup
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Sent, Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import Server, iq, iq_chat, make_server

IQ = "/connected/iq"
NOW = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
CHAT_ROUTES: tuple[tuple[str, str, dict[str, Any] | None], ...] = (
    ("GET", "/sessions", None),
    ("POST", "/sessions", {}),
    ("GET", "/sessions/s1", None),
    ("POST", "/sessions/s1/read", {"reason": "audit"}),
    ("POST", "/sessions/s1/messages", {"rev": 1, "text": "hello"}),
    ("GET", "/sessions/s1/events?after=0", None),
    ("POST", "/sessions/s1/stop", {}),
    ("POST", "/sessions/s1/files", {}),
    ("POST", "/sessions/s1/continue", {"rev": 1}),
    ("GET", "/picker?q=P", None),
    ("GET", "/budget", None),
    ("GET", "/admin/stops", None),
    ("POST", "/admin/stops/1/clear", {"reason": "ok"}),
    ("PUT", "/admin/budgets/1", {"limitUsd": "100.00"}),
    ("PUT", "/admin/settings", {"cap": 8, "allowance": 2}),
    ("POST", "/admin/holds/1/settle", {"reason": "ok", "percent": "10"}),
)


def _mint_second_admin(accounts_dir: Path) -> tuple[accounts.Account, str]:
    now = datetime.now(UTC)
    with closing(accounts.open_db(accounts_dir)) as db:
        acct = make_account(
            db,
            "Second Admin",
            "o-adm2@example.org",
            "admin",
            given_name="Second",
            family_name="Admin",
            now=now,
        )
        return acct, sessions.mint_session(db, acct.id, now=now)


@contextmanager
def _serve(
    root: Path, web: Path, *, environ: Mapping[str, str], **options: Any
) -> Iterator[Server]:
    with make_server(root, web=web, environ=environ, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


_SCRIPTED = object()


class Case:
    def __init__(self, layout: Layout, folder: Path, web: Path, stack: ExitStack) -> None:
        self.layout = layout
        self.folder = folder
        self.web = web
        self.stack = stack
        self.sessions = _mint_accounts(folder)
        self.sessions["admin2"] = _mint_second_admin(folder)
        self.clients: dict[str, _Client] = {}

    def serve(
        self,
        *,
        sign_in: bool = True,
        scripts: dict[str, scripted.Script] | None = None,
        environ: Mapping[str, str] | None = None,
        iq_client_factory: Any = _SCRIPTED,
    ) -> Case:
        self.stack.close()
        if environ is None:
            cli = self.web.parent / "copilot-runtime"
            cli.touch()
            env: Mapping[str, str] = {
                "COPILOT_GITHUB_TOKEN": "fixture-credential",
                "COPILOT_CLI_PATH": str(cli),
            }
        else:
            env = environ
        options: dict[str, Any] = {}
        if iq_client_factory is _SCRIPTED:
            chosen = scripts or {}
            options["iq_client_factory"] = scripted.factory(
                lambda text: chosen.get(text, scripted.Script([]))
            )
        elif iq_client_factory is not None:
            options["iq_client_factory"] = iq_client_factory
        if sign_in:
            options.update(sign_in=True, accounts_dir=self.folder)
        self.server = self.stack.enter_context(
            _serve(self.layout.root, self.web, environ=env, **options)
        )
        self.clients = {
            key: _Client(self.server, token if sign_in else None)
            for key, (_, token) in self.sessions.items()
        }
        return self

    def close(self) -> None:
        self.stack.close()

    def call(
        self, method: str, endpoint: str, body: Any = None, *, who: str = "a"
    ) -> tuple[int, dict[str, Any], str]:
        return self.clients[who].send(method, IQ + endpoint, body)

    def raw(
        self, method: str, endpoint: str, body: bytes | None = None, *, who: str = "a"
    ) -> tuple[int, bytes, dict[str, str]]:
        return self.clients[who].raw(method, IQ + endpoint, body)

    @property
    def iq_path(self) -> Path:
        return self.folder / iq_store.FILE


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

        def start(
            *,
            listen: bool = True,
            sign_in: bool = True,
            scripts: dict[str, scripted.Script] | None = None,
        ) -> Case:
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            return case.serve(sign_in=sign_in, scripts=scripts) if listen else case

        yield start


def _assert_iq_unavailable(
    reply: tuple[int, dict[str, Any], str], *, reason: str | None = None
) -> None:
    status, payload, _ = reply
    assert status == 409, reply
    assert payload["error"] == "iq_unavailable"
    expected_fields = {"error", "message", "reason"} if reason is not None else {"error", "message"}
    assert set(payload) == expected_fields
    assert payload["message"] == iq._refusal("iq_unavailable")["message"]
    if reason is not None:
        assert payload["reason"] == reason


def _get_page(
    server: Any, path: str, *, token: str | None = None, accept: str | None = None
) -> tuple[int, bytes]:
    port = server.server_address[1]
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as conn:
        conn.putrequest("GET", path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", f"127.0.0.1:{port}")
        if token is not None:
            conn.putheader("Cookie", f"credit_os_session={token}")
        if accept is not None:
            conn.putheader("Accept", accept)
        conn.endheaders()
        response = conn.getresponse()
        return response.status, response.read()


def test_a_refused_store_answers_every_chat_path_409(
    iq_service: Callable[..., Case], caplog: pytest.LogCaptureFixture
) -> None:
    case = iq_service(listen=False)
    with closing(sqlite3.connect(case.iq_path)) as db, db:
        db.execute("CREATE TABLE x (id INTEGER)")
    case.iq_path.chmod(0o600)
    original = case.iq_path.read_bytes()
    with caplog.at_level(logging.INFO):
        caplog.clear()
        case.serve()
    logged = [record for record in caplog.records if "IQ store" in record.getMessage()]
    assert len(logged) == 1 and logged[0].levelno == logging.ERROR
    assert case.iq_path.read_bytes() == original
    oversized = b"x" * (iq_chat.MAX_BODY + 1)
    for who in ("a", "reader", "admin", "admin2"):
        reason = "not_this_build" if who in ("admin", "admin2") else None
        for method, endpoint, body in CHAT_ROUTES:
            reply = case.call(method, endpoint, body, who=who)
            _assert_iq_unavailable(reply, reason=reason)
            assert str(case.folder) not in reply[2] and logged[0].getMessage() not in reply[2]
        head_status, head_body, head_headers = case.raw("HEAD", "/sessions", who=who)
        _, get_body, get_headers = case.raw("GET", "/sessions", who=who)
        assert head_status == 409 and head_body == b""
        assert head_headers["content-type"] == get_headers["content-type"]
        assert head_headers["content-length"] == str(len(get_body))
        for method in ("DELETE", "PUT", "PATCH", "OPTIONS"):
            _assert_iq_unavailable(case.call(method, "/sessions", who=who), reason=reason)
        over_status, over_body, _ = case.raw("POST", "/sessions", oversized, who=who)
        _assert_iq_unavailable(
            (over_status, json.loads(over_body), over_body.decode()), reason=reason
        )
    assert case.iq_path.read_bytes() == original


def test_a_partial_chat_schema_starts_with_iq_off(iq_service: Callable[..., Case]) -> None:
    case = iq_service(listen=False)
    iq_store.Store(case.folder)
    with closing(sqlite3.connect(case.iq_path)) as db, db:
        db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY)")
    original = case.iq_path.read_bytes()
    case.serve()
    for endpoint in ("/sessions", "/budget", "/admin/stops"):
        _assert_iq_unavailable(case.call("GET", endpoint, who="admin"), reason="not_this_build")
        _assert_iq_unavailable(case.call("GET", endpoint, who="a"), reason=None)
    assert case.iq_path.read_bytes() == original


def test_a_failed_copy_stops_start_up(
    iq_service: Callable[..., Case],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    case = iq_service(listen=False)
    iq_store.Store(case.folder)
    original = case.iq_path.read_bytes()

    def fail_copy(_live: Path) -> Path:
        raise chat_backup.CopyFailed("fixture failed copy")

    monkeypatch.setattr(chat_backup, "verified_copy", fail_copy)
    with caplog.at_level(logging.INFO), pytest.raises(accounts.StoreError) as exc_info:
        case.serve()
    assert not isinstance(exc_info.value, iq_store.StoreRefused)
    assert case.iq_path.read_bytes() == original
    assert "IQ store" not in caplog.text


def test_no_account_store_no_chat_routes(iq_service: Callable[..., Case]) -> None:
    case = iq_service(listen=False).serve(sign_in=False)
    assert not case.iq_path.exists()
    for method, endpoint, body in CHAT_ROUTES:
        assert case.call(method, endpoint, body)[0] == 404
    for method in ("DELETE", "PUT", "PATCH", "OPTIONS"):
        assert case.call(method, "/sessions")[0] == 404


def test_a_disabled_account_is_401(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["a"][0].id)
        accounts.disable_account(db, case.sessions["admin2"][0].id)
    assert case.call("GET", "/sessions", who="a")[0] == 401
    assert case.call("POST", "/sessions", {}, who="a")[0] == 401
    assert case.call("GET", "/admin/stops", who="admin2")[0] == 401


def test_post_without_origin_is_403(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    client = case.clients["admin"]
    payload = b"{}"
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        conn.putrequest("POST", IQ + "/sessions", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(payload)))
        conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders(payload)
        response = conn.getresponse()
        status = response.status
        response.read()
    assert status == 403


def test_a_body_over_the_limit_is_413(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    over_status, over_raw, _ = case.raw(
        "POST", "/sessions", b"a" * (iq_chat.MAX_BODY + 1), who="admin"
    )
    assert over_status == 413
    assert json.loads(over_raw)["error"] == "body_too_large"
    at_status, at_raw, _ = case.raw("POST", "/sessions", b"a" * iq_chat.MAX_BODY, who="admin")
    assert at_status == 400
    assert json.loads(at_raw)["error"] == "invalid_request"


def test_recover_runs_once_at_start_up(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case = iq_service(listen=False)
    iq_store.Store(case.folder)
    chat_store = ChatStore(case.folder)
    spend = Spend(call=lambda _model: Decimal("1.00"))
    admin_id = case.sessions["admin"][0].id
    with chat_store.write() as db:
        spend.set_budget(
            db, admin_id, Decimal("100.00"), "copilot-luna-xhigh", actor_id=admin_id, now=NOW
        )
        session = chat.new_session(db, admin_id, "copilot-luna-xhigh", context_bytes=100, now=NOW)
        sent = spend.send(
            db,
            session,
            rev=session.rev,
            text="Hello",
            pins=(),
            private_pick=False,
            accept_private=False,
            seat_tokens=None,
            now=NOW,
        )
        assert isinstance(sent, Sent)
        gen = chat.acquire_generation(db, sent.answer.id)
        assert gen is not None
        assert chat.begin_send(db, sent.answer.id, gen, 8, now=NOW)

    calls: list[str] = []
    original_recover = iq_runner.Runner.recover

    def tracked_recover(self_runner: iq_runner.Runner) -> None:
        calls.append("recover")
        original_recover(self_runner)

    monkeypatch.setattr(iq_runner.Runner, "recover", tracked_recover)
    case.serve()
    assert case.call("GET", "/sessions", who="admin")[0] == 200
    assert calls == ["recover"]
    with chat_store.read() as db:
        msg = db.execute("SELECT state FROM messages WHERE id = ?", (sent.answer.id,)).fetchone()
        hold = db.execute(
            "SELECT state, forced FROM holds WHERE id = ?", (sent.hold.id,)
        ).fetchone()
    assert msg["state"] == "interrupted"
    assert hold["state"] == "unknown" and hold["forced"] == 1


def test_the_runtime_is_closed_on_exit(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    runtimes: list[iq_runtime.Runtime] = []
    closed: list[iq_runtime.Runtime] = []
    original_init = iq_runtime.Runtime.__init__
    original_close = iq_runtime.Runtime.close

    def tracked_init(self_rt: iq_runtime.Runtime, *args: Any, **kwargs: Any) -> None:
        original_init(self_rt, *args, **kwargs)
        runtimes.append(self_rt)

    def tracked_close(self_rt: iq_runtime.Runtime) -> None:
        closed.append(self_rt)
        original_close(self_rt)

    monkeypatch.setattr(iq_runtime.Runtime, "__init__", tracked_init)
    monkeypatch.setattr(iq_runtime.Runtime, "close", tracked_close)

    case = iq_service()
    assert len(runtimes) == 1 and closed == [] and runtimes[0]._thread.is_alive()
    case.close()
    assert closed == runtimes and not runtimes[0]._thread.is_alive()

    case2 = iq_service(listen=False)

    def fail_recover(_self: iq_runner.Runner) -> None:
        raise RuntimeError("fixture recover failure")

    monkeypatch.setattr(iq_runner.Runner, "recover", fail_recover)
    with pytest.raises(RuntimeError, match="fixture recover failure"):
        case2.serve()
    assert len(runtimes) == 2 and closed == runtimes and not runtimes[1]._thread.is_alive()


def test_the_pages_are_served_only_with_sign_in(iq_service: Callable[..., Case]) -> None:
    session_hex = "0123456789abcdef" * 2
    valid_pages = ("/iq", "/iq/admin", f"/iq/s/{session_hex}")
    invalid_pages = ("/iq/s/bad", f"/iq/s/{'A' * 32}", f"/iq/s/{'0' * 31}")

    signed_in = iq_service()
    admin_token = signed_in.clients["admin"].token
    analyst_token = signed_in.clients["a"].token
    for path in valid_pages:
        for token in (admin_token, analyst_token):
            status, body = _get_page(signed_in.server, path, token=token)
            assert status == 200 and b"credit-os-sign-in" in body
        anon_status, _ = _get_page(signed_in.server, path)
        assert anon_status == 303
    for path in invalid_pages:
        for accept in (None, "text/html"):
            status, _ = _get_page(signed_in.server, path, token=admin_token, accept=accept)
            assert status == 404

    no_sign_in = iq_service(listen=False).serve(sign_in=False)
    for path in (*valid_pages, *invalid_pages):
        for accept in (None, "text/html"):
            status, _ = _get_page(no_sign_in.server, path, accept=accept)
            assert status == 404


def test_the_code_table_is_the_plans() -> None:
    expected_statuses = {
        "invalid_request": 400,
        "unknown_topic": 400,
        "unmarked": 400,
        "mark_lowered": 400,
        "reason_required": 400,
        "invalid_amount": 400,
        "invalid_settings": 400,
        "budget_below_one_hold": 400,
        "stopped": 402,
        "forbidden": 403,
        "read_not_logged": 403,
        "not_found": 404,
        "revision_conflict": 409,
        "answer_running": 409,
        "label_would_rise": 409,
        "model_unavailable": 409,
        "runtime_unavailable": 409,
        "session_closed": 409,
        "library_unavailable": 409,
        "iq_unavailable": 409,
        "will_not_fit": 413,
        "retention_not_permitted": 422,
        "model_processing_not_permitted": 422,
        "export_not_permitted": 422,
    }
    expected_sentences = {
        "answer_running": "An answer is running. Stop it to send another.",
        "label_would_rise": (
            "Reading this will turn the chat private, and it cannot be made public again. "
            "You can start a separate chat instead."
        ),
        "will_not_fit": "This chat is too long for its model. Continue in a new chat.",
        "iq_unavailable": iq._refusal("iq_unavailable")["message"],
        "retention_not_permitted": "This source cannot be retained.",
        "model_processing_not_permitted": "This source cannot be sent to a model.",
        "export_not_permitted": "This source cannot be exported.",
    }
    assert set(iq_chat.CODES) == set(expected_statuses)
    for code, status in expected_statuses.items():
        actual_status, actual_sentence = iq_chat.CODES[code]
        assert actual_status == status
        assert isinstance(actual_sentence, str) and actual_sentence.endswith(".")
        assert "$" not in actual_sentence and "USD" not in actual_sentence
    for code, sentence in expected_sentences.items():
        assert iq_chat.CODES[code][1] == sentence

"""Task 31 acceptance examples: sessions, authorisation, and the frozen route matrix."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import make_account
from test_iq_chat_http_wiring import NOW, Case

from deploy_workflow import http_base
from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import admission, iq_chat, iq_chat_v2, iq_tools, iq_tools_s2

IQ = "/connected/iq"
UNKNOWN_HEX = "0" * 32
ACTIVE: set[str] = {"1a-31", "1a-32", "1a-33", "1a-34", "1a-35", "1a-36", "1a-37", "1a-44"}

type Outcome = tuple[int, str | None] | None


@dataclass(frozen=True)
class MatrixRow:
    """Frozen caller-authorisation expectations for one IQ chat route (Q-15)."""

    tag: str
    method: str
    route: str
    owner: Outcome
    stale_rev: Outcome
    analyst: Outcome
    reader: Outcome
    admin_before: Outcome
    admin_after: Outcome
    disabled: Outcome
    demoted_owner: Outcome
    unknown_id: Outcome
    iq_off: Outcome


CALLERS: tuple[str, ...] = tuple(f.name for f in fields(MatrixRow)[3:])


def _open_iq_row(tag: str, method: str, route: str, ok_status: int) -> MatrixRow:
    ok: Outcome = (ok_status, None)
    head = (ok, None, (403, "forbidden"), (403, "forbidden"), ok, ok)
    tail = ((401, None), (403, "forbidden"), None, (409, "iq_unavailable"))
    return MatrixRow(tag, method, route, *head, *tail)


def _session_row(
    tag: str,
    method: str,
    route: str,
    outcomes: tuple[Outcome, Outcome],
    *,
    has_rev: bool = False,
) -> MatrixRow:
    owner, admin_read = outcomes
    stale: Outcome = (409, "revision_conflict") if has_rev else None
    head = (owner, stale, (404, "not_found"), (404, "not_found"), admin_read, admin_read)
    tail = ((401, None), (404, "not_found"), (404, "not_found"), (409, "iq_unavailable"))
    return MatrixRow(tag, method, route, *head, *tail)


def _admin_row(tag: str, method: str, route: str, *, has_id: bool) -> MatrixRow:
    head = ((200, None), None, (403, "forbidden"), (403, "forbidden"), (200, None), (200, None))
    unk: Outcome = (404, "not_found") if has_id else None
    tail = ((401, None), (403, "forbidden"), unk, (409, "iq_unavailable"))
    return MatrixRow(tag, method, route, *head, *tail)


MATRIX: tuple[MatrixRow, ...] = (
    _open_iq_row("1a-31", "POST", "/sessions", 201),
    _open_iq_row("1a-31", "GET", "/sessions", 200),
    _session_row("1a-31", "GET", "/sessions/<id>", ((200, None), (403, "read_not_logged"))),
    _session_row("1a-31", "POST", "/sessions/<id>/read", ((403, "forbidden"), (200, None))),
    _session_row(
        "1a-32", "POST", "/sessions/<id>/messages", ((202, None), (403, "forbidden")), has_rev=True
    ),
    _session_row("1a-33", "POST", "/sessions/<id>/stop", ((200, None), (403, "forbidden"))),
    _open_iq_row("1a-33", "GET", "/picker", 200),
    _session_row("1a-34", "GET", "/sessions/<id>/events", ((200, None), (403, "forbidden"))),
    _session_row(
        "1a-35", "POST", "/sessions/<id>/files", ((201, None), (403, "forbidden")), has_rev=True
    ),
    _open_iq_row("1a-36", "GET", "/budget", 200),
    _admin_row("1a-36", "GET", "/admin/stops", has_id=False),
    _admin_row("1a-36", "POST", "/admin/stops/<id>/clear", has_id=True),
    _admin_row("1a-36", "PUT", "/admin/budgets/<account>", has_id=True),
    _admin_row("1a-36", "PUT", "/admin/settings", has_id=False),
    _admin_row("1a-37", "POST", "/admin/holds/<id>/settle", has_id=True),
    _session_row(
        "1a-44", "POST", "/sessions/<id>/continue", ((202, None), (403, "forbidden")), has_rev=True
    ),
)


def _mint_extra_admin(accounts_dir: Path, name: str, oid: str) -> tuple[accounts.Account, str]:
    now = datetime.now(UTC)
    first, last = name.split()
    with closing(accounts.open_db(accounts_dir)) as db:
        acct = make_account(
            db, name, f"{oid}@example.org", "admin", given_name=first, family_name=last, now=now
        )
        return acct, sessions.mint_session(db, acct.id, now=now)


@pytest.fixture
def session_service(tmp_path: Path) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(*, listen: bool = True, scripts: dict[str, Any] | None = None) -> Case:
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            case.sessions["disabled"] = _mint_extra_admin(folder, "Disabled Admin", "o-dis")
            case.sessions["demoted"] = _mint_extra_admin(folder, "Demoted Admin", "o-dem")
            # The shared fixture assigns roles after capturing the Account objects.
            with closing(accounts.open_db(folder, create=False)) as db:
                for who, (account, token) in case.sessions.items():
                    saved = accounts.account_by_id(db, account.id)
                    assert saved is not None
                    case.sessions[who] = saved, token
            iq_seed.publish(case.layout, "base")
            if listen:
                case.serve(scripts=scripts)
                with closing(accounts.open_db(folder)) as db:
                    accounts.disable_account(db, case.sessions["disabled"][0].id)
            return case

        yield start


def _create_session(case: Case, *, who: str = "admin") -> dict[str, Any]:
    status, payload, raw = case.call("POST", "/sessions", {}, who=who)
    assert status == 201, raw
    return payload


def _expected_base_bytes(case: Case) -> int:
    chat_store = ChatStore(case.folder)
    deps = iq_tools.ToolDeps(
        case.layout,
        case.folder,
        WatchlistStore(case.folder),
        iq_store.Store(case.folder),
        chat_store,
        case.folder,
    )
    s2_deps = iq_tools_s2.Slice2ToolDeps(case.layout, chat_store, iq_chat._now)
    tools = (
        *iq_tools.tools(deps),
        *iq_tools_s2.tools(s2_deps),
        *iq_chat_v2.build_p4_extra_tools(
            layout=case.layout,
            open_library_ro=admission.open_library_ro,
            admitted_filter=admission.admitted_filter,
            shared_catalog_dir=None,
            host_private_dir=None,
            iq_db_path=case.folder / iq_store.FILE,
        ),
    )
    definitions = [
        {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
        for tool in tools
    ]
    tools_json = json.dumps(definitions, sort_keys=True, separators=(",", ":"))
    return len(iq_chat.SYSTEM.encode("utf-8")) + len(tools_json.encode("utf-8"))


def _raw_404(case: Case, method: str, endpoint: str, body: Any, *, who: str) -> bytes:
    raw_in = None if body is None else json.dumps(body).encode("utf-8")
    status, raw, _ = case.raw(method, endpoint, raw_in, who=who)
    assert status == 404, (method, endpoint, who, status, raw)
    return raw


def test_post_sessions_is_admin_only(session_service: Callable[..., Case]) -> None:
    case = session_service()
    assert iq_chat.may_open_iq(case.sessions["admin"][0]) is True
    assert iq_chat.may_open_iq(case.sessions["a"][0]) is False
    assert iq_chat.may_open_iq(case.sessions["reader"][0]) is False
    created = _create_session(case, who="admin")
    assert set(created) == {"id", "label", "rev"} and created["label"] == "public"
    assert created["rev"] == 1 and isinstance(created["id"], str) and len(created["id"]) == 32
    for who in ("a", "reader"):
        st, payload, _ = case.call("POST", "/sessions", {}, who=who)
        assert st == 403 and payload["error"] == "forbidden"
        lst_st, lst_payload, _ = case.call("GET", "/sessions", who=who)
        assert lst_st == 403 and lst_payload["error"] == "forbidden"
    with ChatStore(case.folder).read() as db:
        rows = db.execute("SELECT id, owner_id FROM sessions").fetchall()
    admin_id = case.sessions["admin"][0].id
    assert [(r["id"], r["owner_id"]) for r in rows] == [(created["id"], admin_id)]
    z_st, z_list, _ = case.call("GET", "/sessions", who="admin")
    assert z_st == 200 and [item["id"] for item in z_list["sessions"]] == [created["id"]]
    listed = z_list["sessions"][0]
    assert set(listed) == {
        "id",
        "label",
        "state",
        "rev",
        "createdAt",
        "updatedAt",
        "title",
        "preview",
        "messageCount",
    }
    assert (listed["title"], listed["preview"], listed["messageCount"]) == (None, None, 0)
    assert case.call("GET", "/sessions", who="admin2")[:2] == (200, {"sessions": []})


def test_a_new_session_starts_with_the_system_and_tool_bytes(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    created = _create_session(case, who="admin")
    expected = _expected_base_bytes(case)
    assert expected > 0
    with ChatStore(case.folder).read() as db:
        assert chat.session(db, created["id"]).context_bytes == expected


def _seed_transcript_fixture(case: Case, sid: str) -> None:
    with ChatStore(case.folder).write() as db:
        sess = chat.session(db, sid)
        pin = chat.Pin(key="id:xp", run="P2", digest="d1", label="public")
        _, ans = chat.add_turn(db, sess, text="Question", pins=(pin,), raise_private=False, now=NOW)
        db.execute(
            "INSERT INTO files (session_id, name, sha256, size, mark, replaces, state) "
            "VALUES (?, 'memo.txt', 'a', 4, 'public', NULL, 'attached')",
            (sid,),
        )
        cite = json.dumps([{"source": "P2", "run": "P2", "as_of": "2026-12-01", "file_id": None}])
        db.execute(
            "UPDATE messages SET cites = ?, flags = '[\"file replaced\"]' WHERE id = ?",
            (cite, ans.id),
        )


def test_1a_9_who_may_read_a_session(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case, who="admin")["id"]
    _seed_transcript_fixture(case, sid)
    unknown_get = _raw_404(case, "GET", f"/sessions/{UNKNOWN_HEX}", None, who="a")
    unk_read_ep = f"/sessions/{UNKNOWN_HEX}/read"
    unknown_read = _raw_404(case, "POST", unk_read_ep, {"reason": "audit"}, who="a")
    for who in ("a", "reader"):
        assert _raw_404(case, "GET", f"/sessions/{sid}", None, who=who) == unknown_get
        got_read = _raw_404(case, "POST", f"/sessions/{sid}/read", {"reason": "a"}, who=who)
        assert got_read == unknown_read

    assert case.call("GET", f"/sessions/{sid}", who="admin2")[:2] == (
        403,
        {"error": "read_not_logged", "message": iq_chat.CODES["read_not_logged"][1]},
    )
    empty = case.call("POST", f"/sessions/{sid}/read", {"reason": ""}, who="admin2")
    assert empty[0] == 400 and empty[1]["error"] == "reason_required"

    expected_keys = {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
    for reason in ("First review", "Second review"):
        st, read_payload, raw = case.call(
            "POST", f"/sessions/{sid}/read", {"reason": reason}, who="admin2"
        )
        assert st == 200 and set(read_payload) == expected_keys and "adminReads" not in read_payload
        assert "$" not in raw and "USD" not in raw
        assert set(read_payload["budget"]) == {"percent", "state", "cause", "since", "remedy"}
        assert case.call("GET", f"/sessions/{sid}", who="admin2")[0] == 403

    admin2 = case.sessions["admin2"][0]
    expected_name = accounts.effective_analyst_name(admin2) or admin2.display_name
    owner_st, owner_payload, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    owner_keys = {
        "adminReads",
        "title",
        "capabilities",
        "memoryNotice",
        "queued",
        "toolEvents",
        "ideaId",
        "cosDefault",
        "webLocked",
        "webLockReason",
    }
    assert owner_st == 200 and set(owner_payload) == expected_keys | owner_keys
    assert [m["draft"] for m in owner_payload["messages"]] == [False, True]
    cites_exp = [{"source": "P2", "run": "P2", "asOf": "2026-12-01", "fileId": None}]
    assert owner_payload["messages"][1]["cites"] == cites_exp
    assert owner_payload["messages"][1]["flags"] == ["file replaced"]
    exp_files = [{"id": 1, "name": "memo.txt", "mark": "public", "state": "attached"}]
    assert owner_payload["files"] == exp_files
    assert [e["reason"] for e in owner_payload["adminReads"]] == ["First review", "Second review"]
    for entry in owner_payload["adminReads"]:
        assert set(entry) == {"name", "at", "reason"} and entry["name"] == expected_name
        datetime.fromisoformat(entry["at"])


def test_the_owner_cannot_log_a_read_of_their_own_session(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    sid = _create_session(case, who="admin")["id"]
    status, payload, _ = case.call("POST", f"/sessions/{sid}/read", {"reason": "self"}, who="admin")
    assert status == 403 and payload["error"] == "forbidden"
    with ChatStore(case.folder).read() as db:
        assert chat.admin_reads(db, sid) == ()
        assert iq_chat._access(db, case.sessions["admin"][0], sid, "write").id == sid
        with pytest.raises(http_base.Reply) as exc_info:
            iq_chat._access(db, case.sessions["admin2"][0], sid, "write")
        assert exc_info.value.status == 403 and exc_info.value.body["error"] == "forbidden"


def test_a_demoted_owner_gets_404(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case, who="admin")["id"]
    unk_get = _raw_404(case, "GET", f"/sessions/{UNKNOWN_HEX}", None, who="admin")
    unk_read = _raw_404(case, "POST", f"/sessions/{UNKNOWN_HEX}/read", {"reason": "a"}, who="admin")
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, case.sessions["admin"][0].id, "analyst")
    assert _raw_404(case, "GET", f"/sessions/{sid}", None, who="admin") == unk_get
    assert _raw_404(case, "POST", f"/sessions/{sid}/read", {"reason": "a"}, who="admin") == unk_read
    assert case.call("GET", "/sessions", who="admin")[0] == 403
    assert case.call("POST", "/sessions", {}, who="admin")[0] == 403


def test_an_unknown_id_and_another_persons_session_are_the_same_bytes(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    z2_sid = _create_session(case, who="admin2")["id"]
    for method, suffix, body in (("GET", "", None), ("POST", "/read", {"reason": "audit"})):
        base = _raw_404(case, method, f"/sessions/{UNKNOWN_HEX}{suffix}", body, who="a")
        for bad_id in ("bad", "A" * 32, "0" * 31):
            assert _raw_404(case, method, f"/sessions/{bad_id}{suffix}", body, who="a") == base
        for who in ("a", "reader"):
            assert _raw_404(case, method, f"/sessions/{z2_sid}{suffix}", body, who=who) == base


def _seed_matrix_state(case: Case, admin_key: str) -> str:
    admin_id = case.sessions[admin_key][0].id
    spend = Spend(call=lambda _model: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(
            db, admin_id, Decimal("1000.00"), "copilot-luna-xhigh", actor_id=admin_id, now=NOW
        )
        session = chat.new_session(db, admin_id, "copilot-luna-xhigh", context_bytes=100, now=NOW)
        db.execute("UPDATE sessions SET sdk_session_id = 'sdk-matrix' WHERE id = ?", (session.id,))
        return session.id


def _seed_open_stop(case: Case, account_id: int) -> int:
    with ChatStore(case.folder).write() as db:
        existing = db.execute(
            "SELECT id FROM stops WHERE account_id = ? AND cause = 'charge above its hold' "
            "AND month IS NULL AND state = 'open' LIMIT 1",
            (account_id,),
        ).fetchone()
        if existing is not None:
            return int(existing[0])
        row = db.execute(
            "INSERT INTO stops (account_id, cause, month, opened_at, state) "
            "VALUES (?, 'charge above its hold', NULL, ?, 'open') RETURNING id",
            (account_id, NOW.isoformat()),
        ).fetchone()
        return int(row[0])


def _seed_unknown_hold(case: Case, account_id: int) -> int:
    with ChatStore(case.folder).write() as db:
        sess = chat.new_session(db, account_id, "copilot-luna-xhigh", context_bytes=100, now=NOW)
        _, answer = chat.add_turn(db, sess, text="q", pins=(), raise_private=False, now=NOW)
        row = db.execute(
            "INSERT INTO holds (account_id, message_id, month, model, cap, allowance, "
            "context_tokens, usd, state) VALUES (?, ?, '2026-12', 'copilot-luna-xhigh', "
            "8, 2, 1050000, '16.00', 'unknown') RETURNING id",
            (account_id, answer.id),
        ).fetchone()
        return int(row[0])


def _send_file_upload(client: Any, endpoint: str, rev: str) -> tuple[int, bytes]:
    data = b"hello"
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        conn.putrequest("POST", IQ + endpoint, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Origin", f"http://{client.host}")
        conn.putheader("Content-Type", "text/plain")
        conn.putheader("Content-Length", str(len(data)))
        conn.putheader("X-IQ-File-Name", "note.txt")
        conn.putheader("X-IQ-File-Mark", "public")
        conn.putheader("X-IQ-Rev", rev)
        if client.token is not None:
            conn.putheader("Cookie", f"credit_os_session={client.token}")
        conn.endheaders(data)
        reply = conn.getresponse()
        return reply.status, reply.read()


def _matrix_endpoint(case: Case, row: MatrixRow, caller: str, sid: str) -> str:
    route = row.route
    analyst_id = case.sessions["a"][0].id
    if "<id>" in route:
        if caller == "iq_off":
            target = "1"
        elif route.startswith("/admin/stops/"):
            target = "999999" if caller == "unknown_id" else str(_seed_open_stop(case, analyst_id))
        elif route.startswith("/admin/holds/"):
            target = (
                "999999" if caller == "unknown_id" else str(_seed_unknown_hold(case, analyst_id))
            )
        else:
            target = UNKNOWN_HEX if caller == "unknown_id" else sid
        route = route.replace("<id>", target)
    elif "<account>" in route:
        route = route.replace("<account>", str(999999 if caller == "unknown_id" else analyst_id))
    if route == "/picker":
        return "/picker?q=P"
    return f"{route}?after=0&wait=0" if route.endswith("/events") else route


def _matrix_body(row: MatrixRow, caller: str) -> Any:
    rev = 0 if caller == "stale_rev" else 1
    bodies: dict[tuple[str, str], Any] = {
        ("POST", "/sessions"): {},
        ("POST", "/sessions/<id>/read"): {"reason": "audit"},
        ("POST", "/sessions/<id>/messages"): {"rev": rev, "text": "What is a covenant?"},
        ("POST", "/sessions/<id>/stop"): {},
        ("POST", "/admin/stops/<id>/clear"): {"reason": "audit"},
        ("PUT", "/admin/budgets/<account>"): {"limitUsd": "1000.00", "model": "copilot-luna-xhigh"},
        ("PUT", "/admin/settings"): {"cap": 8, "allowance": 2},
        ("POST", "/admin/holds/<id>/settle"): {"reason": "audit", "percent": "10"},
        ("POST", "/sessions/<id>/continue"): {"rev": rev},
    }
    return bodies.get((row.method, row.route))


_CALLER_MAP = (
    dict.fromkeys(("owner", "stale_rev", "unknown_id", "iq_off"), "admin")
    | dict.fromkeys(("admin_before", "admin_after"), "admin2")
    | {"analyst": "a", "reader": "reader", "disabled": "disabled", "demoted_owner": "demoted"}
)


def _call_matrix_row(case: Case, row: MatrixRow, caller: str, sid: str) -> tuple[int, bytes]:
    who = _CALLER_MAP[caller]
    endpoint = _matrix_endpoint(case, row, caller, sid)
    if row.route == "/sessions/<id>/files":
        return _send_file_upload(case.clients[who], endpoint, "0" if caller == "stale_rev" else "1")
    status, _, raw_text = case.call(row.method, endpoint, _matrix_body(row, caller), who=who)
    return status, raw_text.encode("utf-8")


def _check_404_bytes(row: MatrixRow, raw_by_caller: dict[str, bytes]) -> None:
    if row.unknown_id != (404, "not_found"):
        return
    unknown_raw = raw_by_caller["unknown_id"]
    for caller in ("analyst", "reader", "demoted_owner"):
        if getattr(row, caller) == (404, "not_found"):
            assert raw_by_caller[caller] == unknown_raw, (row.method, row.route, caller)


def test_the_matrix_rows_switched_on(session_service: Callable[..., Case]) -> None:
    scripts = {"What is a covenant?": scripted.Script([scripted.Delta("Answer."), scripted.Idle()])}
    iq_off_case = session_service(listen=False)
    with closing(sqlite3.connect(iq_off_case.iq_path)) as db, db:
        db.execute("CREATE TABLE x (id INTEGER)")
    iq_off_case.serve()

    for row in MATRIX:
        if row.tag not in ACTIVE:
            continue
        case = session_service(scripts=scripts)
        sid = _seed_matrix_state(case, "admin")
        sid_after = _seed_matrix_state(case, "admin")
        pre = case.call("POST", f"/sessions/{sid_after}/read", {"reason": "p"}, who="admin2")
        assert pre[0] == 200
        demoted_sid = _seed_matrix_state(case, "demoted")
        with closing(accounts.open_db(case.folder)) as db:
            accounts.set_profile_type(db, case.sessions["demoted"][0].id, "analyst")
        sids = {"admin_after": sid_after, "demoted_owner": demoted_sid, "iq_off": UNKNOWN_HEX}
        raw_by_caller: dict[str, bytes] = {}
        for caller in CALLERS:
            expected: Outcome = getattr(row, caller)
            if expected is None:
                continue
            exp_status, exp_code = expected
            target_case = iq_off_case if caller == "iq_off" else case
            target_sid = sids.get(caller) or (
                _seed_matrix_state(case, "admin") if caller == "owner" else sid
            )
            status, raw = _call_matrix_row(target_case, row, caller, target_sid)
            assert status == exp_status, (row.method, row.route, caller, status, raw)
            if exp_code is not None:
                assert json.loads(raw)["error"] == exp_code
            raw_by_caller[caller] = raw
        _check_404_bytes(row, raw_by_caller)


def test_the_matrix_names_every_route_of_the_plan() -> None:
    assert [(row.method, row.route) for row in MATRIX] == [
        ("POST", "/sessions"),
        ("GET", "/sessions"),
        ("GET", "/sessions/<id>"),
        ("POST", "/sessions/<id>/read"),
        ("POST", "/sessions/<id>/messages"),
        ("POST", "/sessions/<id>/stop"),
        ("GET", "/picker"),
        ("GET", "/sessions/<id>/events"),
        ("POST", "/sessions/<id>/files"),
        ("GET", "/budget"),
        ("GET", "/admin/stops"),
        ("POST", "/admin/stops/<id>/clear"),
        ("PUT", "/admin/budgets/<account>"),
        ("PUT", "/admin/settings"),
        ("POST", "/admin/holds/<id>/settle"),
        ("POST", "/sessions/<id>/continue"),
    ]
    cont = {(row.method, row.route): row for row in MATRIX}[("POST", "/sessions/<id>/continue")]
    assert cont.owner == (202, None) and cont.stale_rev == (409, "revision_conflict")
    assert cont.analyst == (404, "not_found") and cont.reader == (404, "not_found")
    assert cont.admin_before == (403, "forbidden") and cont.admin_after == (403, "forbidden")
    assert cont.disabled == (401, None) and cont.demoted_owner == (404, "not_found")
    assert cont.unknown_id == (404, "not_found") and cont.iq_off == (409, "iq_unavailable")

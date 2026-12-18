"""Watchlist requests through the application handler with in-memory HTTP streams."""

import json
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from test_http_base import parse
from test_watchlists_http_answer_key import _mint_accounts, _wl

from deploy_workflow import http_base
from deploy_workflow.accounts import watchlists
from deploy_workflow.accounts.watchlists import WatchlistStore
from react_frontend import Server, _AppRoutes, _handler
from react_frontend.auth_routes import AuthRoutes
from react_frontend.coverage_engine import watchlist_routes

HOST = "127.0.0.1:8080"
ORIGIN = f"Origin: http://{HOST}"
HEADERS = (f"Host: {HOST}", ORIGIN)
COLLECTION = "/connected/watchlists"
METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS")


class Client:
    def __init__(self, accounts: Path | None = None, token: str | None = None) -> None:
        watchlists = WatchlistStore(accounts) if accounts is not None else None
        routes = _AppRoutes(Path("."), b"", {}, {}, None, None, None, watchlists=watchlists)
        self.handler_type = _handler(routes, read_only=accounts is None)
        self.handler_type.accounts = accounts
        self.handler_type.auth_routes = (
            None if accounts is None else AuthRoutes(accounts, None, {})
        )
        self.token = token

    def send(
        self, method: str, path: str, body: object = None, *, headers: tuple[str, ...] = HEADERS
    ) -> tuple[int, dict[str, str], bytes]:
        handler = self.handler_type.__new__(self.handler_type)
        server = Server.__new__(Server)
        server.advertised_port = 8080
        server.allowed_hosts = http_base.hosts("127.0.0.1", server.advertised_port)
        handler.server = server
        handler.client_address = ("127.0.0.1", 50000)
        raw = (
            body if isinstance(body, bytes) else b"" if body is None else json.dumps(body).encode()
        )
        request = [f"{method} {path} HTTP/1.1", *headers]
        if body is not None:
            request.append(f"Content-Length: {len(raw)}")
        if self.token is not None:
            request.append(f"Cookie: credit_os_session={self.token}")
        handler.rfile = BytesIO("\r\n".join((*request, "", "")).encode("latin-1") + raw)
        handler.wfile = BytesIO()
        handler.handle_one_request()
        return parse(handler.wfile.getvalue())


@pytest.fixture
def signed_in(tmp_path: Path) -> Client:
    accounts = tmp_path / "accounts"
    owner, _, _ = _mint_accounts(accounts)
    return Client(accounts, owner)


@pytest.mark.parametrize("body", ({}, {"revision": True}, {"revision": "1"}, []))
def test_put_requires_an_integer_revision(signed_in: Client, body: object) -> None:
    status, _, raw = signed_in.send("PUT", f"{COLLECTION}/abc", body)
    assert (status, json.loads(raw)) == (
        400,
        {"error": "invalid_watchlist", "message": "Expected revision must be an integer."},
    )


@pytest.mark.parametrize(
    ("method", "suffix", "status", "allow"),
    (
        ("GET", "?x=1", 400, None),
        ("PUT", "/abc?x=1", 400, None),
        ("PATCH", "/abc#fragment", 400, None),
        ("HEAD", "/", 404, None),
        ("PATCH", "/abc/def", 404, None),
        ("GET", "/a-b", 404, None),
        ("PUT", "/a_b", 404, None),
        ("PUT", "/é", 404, None),
        ("PUT", "/" + "a" * 65, 404, None),
        ("PUT", "/abc", 400, None),
        ("PUT", "", 405, "GET, POST"),
        ("HEAD", "/abc", 405, "GET, PUT, DELETE"),
        ("PATCH", "/a-b", 405, "GET, PUT, DELETE"),
    ),
)
def test_watchlist_target_and_method_order(
    signed_in: Client, method: str, suffix: str, status: int, allow: str | None
) -> None:
    actual, headers, raw = signed_in.send(method, COLLECTION + suffix, {})
    assert (actual, headers.get("Allow")) == (status, allow)
    if method == "HEAD":
        assert raw == b""
    elif status == 405:
        assert json.loads(raw) == {"error": "method_not_allowed", "message": "Method not allowed."}
    elif status == 404:
        assert json.loads(raw) == {"error": "not_found", "message": "Watchlist not found."}
    elif "?" in suffix or "#" in suffix:
        assert json.loads(raw) == {"error": "invalid_request", "message": "Invalid request."}


@pytest.mark.parametrize("method", METHODS)
def test_watchlists_use_host_origin_and_session_checks(
    tmp_path: Path, signed_in: Client, method: str
) -> None:
    target = f"{COLLECTION}/abc"
    assert (
        signed_in.send(method, target, headers=(f"Host: {HOST}", "Origin: http://elsewhere"))[0]
        == 403
    )
    assert signed_in.send(method, target, headers=("Host: localhost:8081", ORIGIN))[0] == 403
    status_without_origin = 404 if method == "GET" else 403
    assert signed_in.send(method, target, headers=(f"Host: {HOST}",))[0] == status_without_origin
    assert Client(tmp_path / "accounts").send(method, target)[0] == 401
    assert Client().send(method, target)[0] == 404


def test_watchlist_http_errors_follow_store_visibility_and_revision(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts"
    owner, peer, _ = _mint_accounts(accounts)
    original = Client(accounts, owner)
    other = Client(accounts, peer)
    body = {"name": "Coverage", "kind": "issuers", "items": ["issuer-1"], "shared": False}
    status, _, raw = original.send("POST", COLLECTION, body)
    created = json.loads(raw)
    assert status == 201 and created["revision"] == 1
    target = f"{COLLECTION}/{created['id']}"
    assert other.send("GET", target)[0] == 404
    assert other.send("PUT", target, {**body, "revision": 1})[0] == 404
    assert other.send("DELETE", target)[0] == 404
    status, _, raw = original.send("PUT", target, {**body, "shared": True, "revision": 1})
    assert status == 200 and json.loads(raw)["revision"] == 2
    status, _, raw = original.send("PUT", target, {**body, "revision": 1})
    assert (status, json.loads(raw)) == (
        409,
        {"error": "revision_conflict", "message": "Watchlist revision has changed."},
    )
    status, _, raw = other.send("GET", COLLECTION)
    assert status == 200 and json.loads(raw)["watchlists"][0]["id"] == created["id"]
    assert other.send("DELETE", target)[0] == 403
    assert original.send("DELETE", target)[0] == 200


@pytest.mark.parametrize(("method", "suffix"), (("POST", ""), ("PUT", "/abc")))
def test_watchlist_body_limit(signed_in: Client, method: str, suffix: str) -> None:
    body = "x" * (65536 - 2)  # JSON quotes add the last two bytes.
    assert signed_in.send(method, COLLECTION + suffix, body)[0] == 400
    status, _, raw = signed_in.send(method, COLLECTION + suffix, body + "x")
    assert (status, json.loads(raw)) == (
        413,
        {"error": "body_too_large", "message": "a request body is at most 64 KiB"},
    )


@pytest.mark.parametrize(
    ("body", "status", "code", "message"),
    (
        (b"{bad", 400, "invalid_json", "the request body is not valid JSON"),
        (None, 411, "length_required", "a body needs Content-Length"),
    ),
)
def test_watchlist_json_errors(
    signed_in: Client, body: bytes | None, status: int, code: str, message: str
) -> None:
    actual, _, raw = signed_in.send("POST", COLLECTION, body)
    assert (actual, json.loads(raw)) == (status, {"error": code, "message": message})


def test_watchlist_availability_errors(signed_in: Client, tmp_path: Path) -> None:
    handler = signed_in.handler_type.__new__(signed_in.handler_type)
    with pytest.raises(http_base.Reply) as denied:
        watchlist_routes.reply(
            handler, urlsplit(COLLECTION), WatchlistStore(tmp_path / "accounts"), None
        )
    assert (denied.value.status, denied.value.body) == (
        401,
        {"error": "unauthorized", "message": "Sign in first."},
    )
    status, _, raw = Client().send("GET", COLLECTION)
    assert (status, json.loads(raw)) == (
        404,
        {"error": "not_available", "message": "Watchlists are unavailable here."},
    )


def test_oversized_delete_leaves_watchlist_intact(signed_in: Client) -> None:
    status, _, raw = signed_in.send(
        "POST", COLLECTION, {"name": "Core", "kind": "issuers", "items": []}
    )
    assert status == 201
    target = f"{COLLECTION}/{json.loads(raw)['id']}"
    rejected, _, error = signed_in.send(
        "DELETE", target, headers=(*HEADERS, "Content-Length: 65537")
    )
    fetched, _, original = signed_in.send("GET", target)
    assert (rejected, fetched, original) == (413, 200, raw)
    assert json.loads(error) == {
        "error": "body_too_large",
        "message": "a request body is at most 64 KiB",
    }
    assert signed_in.send("DELETE", target)[0] == 200


RESPONSE_TOO_LARGE = {
    "error": "response_too_large",
    "message": "Watchlist collection exceeds the 4 MiB response limit.",
}


def test_preflight_413(signed_in: Client, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    items = [f"{index:03d}" + "x" * 117 for index in range(30)]
    assert signed_in.send("POST", COLLECTION, _wl("Core", items))[0] == 201
    statements: list[str] = []
    with WatchlistStore(tmp_path / "accounts")._db() as db:
        db.set_trace_callback(statements.append)
        monkeypatch.setattr(WatchlistStore, "_db", Mock(return_value=nullcontext(db)))
        monkeypatch.setattr(watchlist_routes, "MAX_RESPONSE_BYTES", 1024)
        status, _, raw = signed_in.send("GET", COLLECTION)
    assert (status, json.loads(raw)) == (413, RESPONSE_TOO_LARGE)
    assert not any(sql.startswith("SELECT *") for sql in statements)


def test_legacy_unicode(signed_in: Client, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    items = ["é" * 120]
    assert signed_in.send("POST", COLLECTION, _wl("Crédit", items))[0] == 201
    status, _, raw = signed_in.send("GET", COLLECTION)
    legacy = json.dumps(items, ensure_ascii=True)
    assert len(legacy) > len(raw)
    with WatchlistStore(tmp_path / "accounts")._write() as db:
        db.execute("UPDATE watchlists SET items = ?", (legacy,))
    monkeypatch.setattr(watchlist_routes, "MAX_RESPONSE_BYTES", len(raw))
    accepted, _, legacy_raw = signed_in.send("GET", COLLECTION)
    assert (status, accepted, legacy_raw) == (200, 200, raw)
    monkeypatch.setattr(watchlist_routes, "MAX_RESPONSE_BYTES", len(raw) - 1)
    status, _, error = signed_in.send("GET", COLLECTION)
    assert (status, json.loads(error)) == (413, RESPONSE_TOO_LARGE)


def test_watchlist_collection_stops_when_the_estimate_undercounts(
    signed_in: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("One", "Two", "Three"):
        body = {"name": name, "kind": "issuers", "items": []}
        assert signed_in.send("POST", COLLECTION, body)[0] == 201

    public = Mock(wraps=watchlists._public)
    monkeypatch.setattr(watchlists, "_public", public)
    monkeypatch.setattr(watchlist_routes, "MAX_RESPONSE_BYTES", 520)
    status, _, raw = signed_in.send("GET", COLLECTION)
    assert (status, json.loads(raw), public.call_count) == (413, RESPONSE_TOO_LARGE, 2)


def _big(index: int, *, shared: bool) -> dict[str, object]:
    items = [f"{index:03d}-{n:03d}" + "x" * 108 for n in range(480)]
    return {"name": f"Big {index:03d}", "kind": "issuers", "items": items, "shared": shared}


def test_one_account_cannot_make_the_shared_list_too_large_for_others(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts"
    token_a, token_b, _ = _mint_accounts(accounts)
    account_a, account_b = Client(accounts, token_a), Client(accounts, token_b)
    statuses = [account_a.send("POST", COLLECTION, _big(i, shared=True))[0] for i in range(90)]
    status, _, raw = account_b.send("GET", COLLECTION)
    assert status == 200
    assert len(raw) <= watchlist_routes.MAX_RESPONSE_BYTES
    assert set(statuses) <= {201, 409}
    assert 409 in statuses


def test_shared_budget_refusal_is_a_clear_409(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts"
    token_a, token_b, _ = _mint_accounts(accounts)
    account_a, account_b = Client(accounts, token_a), Client(accounts, token_b)
    for index in range(90):
        if account_a.send("POST", COLLECTION, _big(index, shared=True))[0] != 201:
            break
    status, _, raw = account_b.send("POST", COLLECTION, _big(500, shared=True))
    assert (status, json.loads(raw)["error"]) == (409, "shared_budget_exceeded")
    kept = account_b.send("POST", COLLECTION, _big(501, shared=False))
    assert kept[0] == 201
    mine = json.loads(account_b.send("GET", COLLECTION)[2])["watchlists"]
    private = next(row for row in mine if not row["shared"])
    body = {key: private[key] for key in ("name", "kind", "items", "revision")}
    status, _, raw = account_b.send(
        "PUT", f"{COLLECTION}/{private['id']}", {**body, "shared": True}
    )
    assert (status, json.loads(raw)["error"]) == (409, "shared_budget_exceeded")


def test_owner_budget_refusal_is_a_clear_409(tmp_path: Path) -> None:
    accounts = tmp_path / "accounts"
    token_a, _, _ = _mint_accounts(accounts)
    account_a = Client(accounts, token_a)
    statuses = [account_a.send("POST", COLLECTION, _big(i, shared=False))[0] for i in range(90)]
    assert 409 in statuses and set(statuses) <= {201, 409}
    status, _, raw = account_a.send("POST", COLLECTION, _big(900, shared=False))
    assert (status, json.loads(raw)["error"]) == (409, "owner_budget_exceeded")

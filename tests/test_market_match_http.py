"""Market-match requests through the real HTTP handler over in-memory streams."""

import json
from dataclasses import replace
from http.client import HTTPResponse
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_market_match_answer_key import _v2_book
from test_react_frontend_signal import mint_account

from deploy_workflow import rv_book as rvb
from react_frontend import _AppRoutes, _handler
from react_frontend.market import Desk, Snapshot
from react_frontend.market_match import MATCH_PATH

HOST = "127.0.0.1:8080"
ORIGIN = f"Origin: http://{HOST}"


def _call(
    desk: Desk,
    method: str = "GET",
    query: str = "",
    *,
    accounts: Path | None = None,
    headers: tuple[str, ...] = (ORIGIN,),
) -> HTTPResponse:
    handler_type = _handler(_AppRoutes(Path("."), b"", {}, {}, None, None, desk))
    handler = handler_type.__new__(handler_type)
    handler.accounts = accounts
    handler.server = SimpleNamespace(
        allowed_hosts={HOST}, advertised_port=8080, origin_scheme="http"
    )
    handler.client_address = ("127.0.0.1", 50000)
    request = (f"{method} {MATCH_PATH}{query} HTTP/1.1", f"Host: {HOST}", *headers, "", "")
    handler.rfile = BytesIO("\r\n".join(request).encode())
    handler.wfile = BytesIO()
    handler.handle_one_request()
    reply = HTTPResponse(
        SimpleNamespace(makefile=lambda *_: BytesIO(handler.wfile.getvalue())), method=method
    )
    reply.begin()
    return reply


@pytest.mark.parametrize(("stale", "kept"), ((False, False), (True, False), (False, True)))
def test_match_http_freshness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stale: bool, kept: bool
) -> None:
    desk, book = Desk(tmp_path), _v2_book()
    book = replace(book, tabs=(replace(book.tabs[0], kept=kept), *book.tabs[1:]))
    snap = Snapshot(book.read_at.isoformat(), stale, book=book)
    monkeypatch.setattr(desk, "snapshot", lambda: snap)
    reply = _call(desk, query="?name=Acme+Telecom+Holdings")
    body = json.load(reply)
    assert reply.status == 200 and body["matchState"] == ("stale" if stale or kept else "unique")
    assert body["classification"]["suggestedSector"] == "Communications / Telecommunications"
    assert body["catalog"]["l2ByL1"]["Communications"] == ["Telecommunications"]


@pytest.mark.parametrize(
    "query", ("%0A", "%00", "%FF", "%7F", "%C2%85", "&extra=x", "&name=x", "x" * 201)
)
def test_match_rejects_invalid_query(tmp_path: Path, query: str) -> None:
    assert _call(Desk(tmp_path), query=f"?name={query}").status == 400


@pytest.mark.parametrize("method", ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS"))
def test_match_http_auth_roles(tmp_path: Path, method: str) -> None:
    desk, accounts = Desk(tmp_path), tmp_path / "accounts"
    reader = mint_account(accounts, "Reader", "reader")
    if method != "GET":
        assert _call(desk, method, accounts=accounts, headers=()).status == 403
    assert _call(desk, method, accounts=accounts).status == 401
    headers = (ORIGIN, f"Cookie: credit_os_session={reader}")
    assert _call(desk, method, accounts=accounts, headers=headers).status == 403
    analyst = mint_account(accounts, "Analyst", "analyst")
    headers = (ORIGIN, f"Cookie: credit_os_session={analyst}")
    reply = _call(desk, method, accounts=accounts, headers=headers)
    assert reply.status == (200 if method == "GET" else 405)
    assert reply.getheader("Allow") == (None if method == "GET" else "GET")


@pytest.mark.parametrize("index", (0, 1))
@pytest.mark.parametrize("reverse", (False, True))
def test_alternate_bics_requires_agreement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: int, reverse: bool
) -> None:
    desk, book = Desk(tmp_path), _v2_book()
    tab = book.tabs[0]
    full = tab.rows[0]
    values = {**full.values, rvb.BICS_HEADERS[index]: rvb.RvValue(None)}
    partial = replace(full, line=4, values=values)
    rows = (partial, full) if reverse else (full, partial)
    book = replace(book, tabs=(replace(tab, rows=rows),))
    mapping = {"Universe": ("Communications", "Media")}
    snap = Snapshot(book.read_at.isoformat(), False, book=book, mapping=mapping)
    monkeypatch.setattr(desk, "snapshot", lambda: snap)
    reply = _call(desk, query="?name=Acme+Telecom+Holdings")
    body = json.load(reply)
    assert reply.status == 200 and body["matchState"] == "unique"
    assert (body["classification"]["bicsL1"], body["classification"]["bicsL2"]) == (None, None)

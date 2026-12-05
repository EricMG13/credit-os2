"""Market-match requests through the real HTTP handler over in-memory streams."""

import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_http_base import parse
from test_market_match_answer_key import _v2_book
from test_react_frontend_signal import mint_account

from deploy_workflow import rv_book as rvb
from deploy_workflow.bics_sectors import TabMapping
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
) -> tuple[int, dict[str, str], bytes]:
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
    return parse(handler.wfile.getvalue())


@pytest.mark.parametrize("freshness", ((False, False), (True, False), (False, True)))
@pytest.mark.parametrize("variant", (None, (0, False), (0, True), (1, False), (1, True)))
@pytest.mark.parametrize("mapping", ({}, {"Universe": ("Communications", "Media")}))
def test_match_http_classification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    freshness: tuple[bool, bool],
    variant: tuple[int, bool] | None,
    mapping: TabMapping,
) -> None:
    desk, book = Desk(tmp_path), _v2_book()
    stale, kept = freshness
    tab = book.tabs[0]
    if variant is not None:
        index, reverse = variant
        full = tab.rows[0]
        values = {**full.values, rvb.BICS_HEADERS[index]: rvb.RvValue(None)}
        partial = replace(full, line=9, values=values)
        tab = replace(tab, rows=(partial, *tab.rows) if reverse else (*tab.rows, partial))
    book = replace(book, tabs=(replace(tab, kept=kept), *book.tabs[1:]))
    snap = Snapshot(book.read_at.isoformat(), stale, book=book, mapping=mapping)
    monkeypatch.setattr(desk, "snapshot", lambda: snap)
    status, _, raw = _call(desk, query="?name=Acme+Telecom+Holdings")
    body = json.loads(raw)
    assert status == 200 and body["matchState"] == ("stale" if stale or kept else "unique")
    cls = body["classification"]
    assert cls["suggestedSector"] == "Communications / Telecommunications"
    expected_bics = (None, None) if variant else ("Communications", "Media")
    assert (cls["bicsL1"], cls["bicsL2"]) == expected_bics
    assert body["catalog"]["l2ByL1"]["Communications"] == ["Telecommunications"]


@pytest.mark.parametrize(
    "q", ("%0A", "%00", "%FF", "%7F", "%C2%85", "&extra=x", "&name=x", "x" * 201, "x&", "x#frag")
)
def test_match_rejects_invalid_query(tmp_path: Path, q: str) -> None:
    assert _call(Desk(tmp_path), query=f"?name={q}")[0] == 400


@pytest.mark.parametrize("method", ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD", "OPTIONS"))
def test_match_http_auth_roles(tmp_path: Path, method: str) -> None:
    desk, accounts = Desk(tmp_path), tmp_path / "accounts"
    reader = mint_account(accounts, "Reader", "reader")
    if method != "GET":
        assert _call(desk, method, accounts=accounts, headers=())[0] == 403
    assert _call(desk, method, accounts=accounts)[0] == 401
    headers = (ORIGIN, f"Cookie: credit_os_session={reader}")
    assert _call(desk, method, accounts=accounts, headers=headers)[0] == 403
    analyst = mint_account(accounts, "Analyst", "analyst")
    headers = (ORIGIN, f"Cookie: credit_os_session={analyst}")
    status, response_headers, _ = _call(desk, method, accounts=accounts, headers=headers)
    assert status == (200 if method == "GET" else 405)
    assert response_headers.get("Allow") == (None if method == "GET" else "GET")

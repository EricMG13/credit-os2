"""Market-match requests through the real HTTP handler over in-memory streams."""

import json
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_http_base import parse
from test_market_match_answer_key import _v2_book
from test_react_frontend_signal import mint_account

from deploy_workflow import rv_book as rvb
from deploy_workflow.bics_sectors import TabMapping
from react_frontend import _AppRoutes, _SignalReplies, _handler
from react_frontend.auth_routes import AuthRoutes
from react_frontend.market import Desk, Snapshot
from react_frontend.market_match import MATCH_PATH

HOST = "127.0.0.1:8080"
ORIGIN = f"Origin: http://{HOST}"


def _handler_with(desk: Desk, accounts: Path | None, router: AuthRoutes | None) -> _SignalReplies:
    handler_type = _handler(_AppRoutes(Path("."), b"", {}, {}, None, None, desk))
    handler = handler_type.__new__(handler_type)
    handler.accounts, handler.auth_routes = accounts, router
    handler.server = SimpleNamespace(
        allowed_hosts={HOST}, advertised_port=8080, origin_scheme="http"
    )
    handler.client_address = ("127.0.0.1", 50000)
    return handler


def _send(
    handler: _SignalReplies, method: str, target: str, headers: tuple[str, ...]
) -> tuple[int, dict[str, str], bytes]:
    request = (f"{method} {target} HTTP/1.1", f"Host: {HOST}", *headers, "", "")
    handler.rfile = BytesIO("\r\n".join(request).encode())
    handler.wfile = BytesIO()
    handler.handle_one_request()
    return parse(handler.wfile.getvalue())


def _call(
    desk: Desk,
    method: str = "GET",
    query: str = "",
    *,
    accounts: Path | None = None,
    headers: tuple[str, ...] = (ORIGIN,),
) -> tuple[int, dict[str, str], bytes]:
    router = None if accounts is None else AuthRoutes(accounts, None, {})
    return _send(_handler_with(desk, accounts, router), method, f"{MATCH_PATH}{query}", headers)


@pytest.mark.parametrize("freshness", ((False, False), (True, False), (False, True)))
@pytest.mark.parametrize("variant", (None, (0, False), (0, True), (1, False), (1, True)))
@pytest.mark.parametrize("mapping", ({}, {"Loans": ("Communications", "Media")}))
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
    assert cls["suggestedSector"] == "Telecommunications"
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


@pytest.mark.parametrize("signed_in", (False, True))
def test_a_store_without_sign_in_routes_refuses_every_request(
    tmp_path: Path, signed_in: bool
) -> None:
    desk, accounts = Desk(tmp_path), tmp_path / "accounts"
    analyst = mint_account(accounts, "Analyst", "analyst")
    cookie = (f"Cookie: credit_os_session={analyst}",) if signed_in else ()
    handler = _handler_with(desk, accounts, None)
    status, response_headers, raw = _send(handler, "GET", "/", (ORIGIN, *cookie))
    assert status == 401, status
    assert json.loads(raw) == {"error": "sign in first"}
    assert response_headers.get("Referrer-Policy") == "no-referrer"
    assert _send(_handler_with(desk, None, None), "GET", "/", (ORIGIN,))[0] == 200


def _northbridge_book() -> rvb.RvBookRead:
    """Two loans of one issuer, plus a second issuer, written as the Loans layout."""

    def row(line: int, name: str, ids: tuple[str, str], day: date) -> rvb.RvRow:
        loan_id, figi = ids
        values = {
            "Borrower Name": rvb.RvValue(name),
            "Company": rvb.RvValue(name),
            "Bloomberg": rvb.RvValue(loan_id),
            "FIGI": rvb.RvValue(figi),
            "Loan Type": rvb.RvValue("TLB"),
            "Ranking": rvb.RvValue("1st Lien"),
            "Maturity": rvb.RvValue(day),
            "Size": rvb.RvValue(Decimal("750.5")),
            "BICS_LEVEL_1_SECTOR_NAME": rvb.RvValue("Technology"),
            "BICS_LEVEL_2_INDUSTRY_GROUP_NAME": rvb.RvValue("Software & Tech Services"),
        }
        return rvb.RvRow("Loans", line, values)

    rows = (
        row(3, "Northbridge Holdings", ("BL4471234", "BBG00NB1TLB1"), date(2031, 3, 31)),
        row(4, "Northbridge Holdings", ("BL4471235", "BBG00NB1TLB2"), date(2029, 6, 30)),
        row(5, "Other Issuer", ("BL9", "BBG000OTHER1"), date(2030, 1, 1)),
    )
    book = _v2_book()
    return replace(book, tabs=(replace(book.tabs[0], rows=rows), *book.tabs[1:]))


def _loans(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    query: str,
    *,
    book: rvb.RvBookRead | None = None,
    stale: bool = False,
) -> dict[str, object]:
    desk, book = Desk(tmp_path), book or _northbridge_book()
    snap = Snapshot(book.read_at.isoformat(), stale, book=book, mapping={})
    monkeypatch.setattr(desk, "snapshot", lambda: snap)
    status, _, raw = _call(desk, query=query)
    assert status == 200
    body: dict[str, object] = json.loads(raw)
    return body


def test_ak_l10_match_reply_lists_each_matched_loan_as_written(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    body = _loans(monkeypatch, tmp_path, "?name=Northbridge+Holdings")
    assert body["matchState"] == "unique"
    loans = body["loans"]
    assert isinstance(loans, list)
    assert [(x["bloombergId"]["text"], x["figi"]["text"]) for x in loans] == [
        ("BL4471234", "BBG00NB1TLB1"),
        ("BL4471235", "BBG00NB1TLB2"),
    ]
    assert loans[0] == {
        "bloombergId": {"text": "BL4471234", "kind": "text"},
        "figi": {"text": "BBG00NB1TLB1", "kind": "text"},
        "loanType": {"text": "TLB", "kind": "text"},
        "ranking": {"text": "1st Lien", "kind": "text"},
        "maturity": {"text": "2031-03-31", "kind": "date"},
        "size": {"text": "750.5", "kind": "number"},
    }


@pytest.mark.parametrize("query", ("?name=No+Such+Issuer", "?name=", "?name=Northbridge+Hold"))
def test_match_reply_has_no_loans_without_a_match(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, query: str
) -> None:
    body = _loans(monkeypatch, tmp_path, query)
    assert body["matchState"] != "unique" and body["loans"] == []


def test_match_reply_has_no_loans_when_the_book_is_unavailable(tmp_path: Path) -> None:
    desk = Desk(tmp_path)
    status, _, raw = _call(desk, query="?name=Northbridge+Holdings")
    assert status == 200 and json.loads(raw)["loans"] == []


def test_match_reply_carries_loans_when_the_snapshot_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    body = _loans(monkeypatch, tmp_path, "?name=Northbridge+Holdings", stale=True)
    loans = body["loans"]
    assert body["matchState"] == "stale" and isinstance(loans, list)
    assert [x["bloombergId"]["text"] for x in loans] == ["BL4471234", "BL4471235"]


def test_match_reply_has_no_loans_when_the_issuer_rows_disagree_on_sector(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    book = _northbridge_book()
    tab = book.tabs[0]
    split = replace(
        tab.rows[1],
        values={**tab.rows[1].values, "BICS_LEVEL_1_SECTOR_NAME": rvb.RvValue("Industrials")},
    )
    book = replace(
        book, tabs=(replace(tab, rows=(tab.rows[0], split, tab.rows[2])), *book.tabs[1:])
    )
    body = _loans(monkeypatch, tmp_path, "?name=Northbridge+Holdings", book=book)
    assert body["matchState"] == "ambiguous" and body["loans"] == []


def test_match_reply_reads_the_bloomberg_id_header_through_the_parser(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Loans"
    ws.append(
        ["Company", "Borrower Name", "Bloomberg ID", "FIGI", "Ranking", "Rating", "Maturity", "OAS"]
    )
    ws.append(
        ["Zenith", "Zenith Corp", "BL5550001", "BBG000ZENI01", "1L", "B2", date(2030, 1, 15), 425]
    )
    path = tmp_path / "book.xlsx"
    wb.save(str(path))
    book = rvb.read_rv_book(path, read_at=_v2_book().read_at)
    body = _loans(monkeypatch, tmp_path, "?name=Zenith+Corp", book=book)
    loans = body["loans"]
    assert isinstance(loans, list) and [x["bloombergId"]["text"] for x in loans] == ["BL5550001"]


def _book_with_extra_northbridge_row(**override: rvb.RvValue) -> rvb.RvBookRead:
    book = _northbridge_book()
    tab = book.tabs[0]
    extra = replace(tab.rows[0], line=6, values={**tab.rows[0].values, **override})
    return replace(book, tabs=(replace(tab, rows=(*tab.rows, extra)), *book.tabs[1:]))


def _pairs(body: dict[str, object]) -> list[tuple[str, str]]:
    loans = body["loans"]
    assert isinstance(loans, list)
    return [(x["bloombergId"]["text"], x["figi"]["text"]) for x in loans]


_TWO_LOANS = [("BL4471234", "BBG00NB1TLB1"), ("BL4471235", "BBG00NB1TLB2")]


def test_match_reply_skips_a_row_with_no_loan_id_and_no_figi(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    book = _book_with_extra_northbridge_row(Bloomberg=rvb.RvValue(" "), FIGI=rvb.RvValue(None))
    body = _loans(monkeypatch, tmp_path, "?name=Northbridge+Holdings", book=book)
    assert _pairs(body) == _TWO_LOANS


def test_match_reply_lists_a_repeated_loan_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    book = _book_with_extra_northbridge_row()
    body = _loans(monkeypatch, tmp_path, "?name=Northbridge+Holdings", book=book)
    assert _pairs(body) == _TWO_LOANS

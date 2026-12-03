from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from rv_book_workbook import build_rv_book
from signal_app import Live

from deploy_workflow.market_file import MarketFileError, MarketIssuer
from react_frontend.market import ADMIN_PATH, DEFAULT_BANDS, Desk, Options, parse_options
from tests.test_react_frontend_signal import call


def _book(folder: Path, name: str) -> Path:
    folder.mkdir(exist_ok=True)
    return build_rv_book(folder / name)


def test_failed_read_keeps_the_last_good_table_and_marks_it_stale(tmp_path: Path) -> None:
    # G-21: the desk reads a built RV workbook; a file that is no workbook is the failed read.
    # G-22: `unmatched` rows are {issuer, name, reason} (an app issuer with no RV book row).
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    desk = Desk(tmp_path, lambda: now)
    owner = MarketIssuer("known", "Library name", "12345")
    assert desk.admin_status()["options"] == asdict(Options())
    assert list(tmp_path.iterdir()) == []  # P-12: no store before `configure`
    source = _book(tmp_path / "book", "desk.xlsx")
    desk.configure(Options(str(source), enabled=True))
    desk.refresh_due()
    first = desk.snapshot()
    assert first.read_at == "2026-12-01T10:00:00+00:00"
    assert not first.stale
    assert first.book is not None
    assert desk.admin_status()["row_count"] == 171  # K5 item 1: 80 + 40 + 35 + 16
    assert desk.admin_status([owner])["unmatched"] == [
        {"issuer": "known", "name": "Library name", "reason": "no RV book row"}
    ]

    good = source.read_bytes()
    source.write_bytes(b"not a workbook")
    now += timedelta(minutes=59)
    desk.refresh_due()
    assert not desk.snapshot().stale
    assert len(desk.admin_status()["history"]) == 1
    now += timedelta(minutes=1)
    desk.refresh_due()
    stale = Desk(tmp_path, lambda: now).snapshot()
    assert stale.stale and stale.read_at == first.read_at and stale.book == first.book
    assert str(source) not in repr(stale)
    assert desk.admin_status()["last_error"] == "RV book could not be parsed."
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 2

    source.write_bytes(good)
    now += timedelta(minutes=60)
    desk.refresh_due()
    recovery = desk.admin_status()
    assert recovery["row_count"] == 171
    assert recovery["last_error"] is None
    assert recovery["last_read"] == "2026-12-01T12:00:00+00:00"
    assert not recovery["stale"]


def test_path_change_is_due_after_restart_and_off_prevents_reads(tmp_path: Path) -> None:
    # G-21: built workbooks; the new one has the same four issuer sheets, so 171 rows are read.
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    desk = Desk(tmp_path, lambda: now)
    old = _book(tmp_path / "old", "old.xlsx")
    new = _book(tmp_path / "new", "new.xlsx")
    desk.configure(Options(str(old), 15, True))
    desk.refresh_due()
    desk.configure(Options(str(new), 15, True))
    restarted = Desk(tmp_path, lambda: now)
    assert restarted.snapshot().stale
    restarted.refresh_due()
    assert restarted.admin_status()["row_count"] == 171
    assert not restarted.snapshot().stale

    new.unlink()
    restarted.configure(Options(str(new), 15, False))
    now += timedelta(minutes=16)
    restarted.refresh_due()
    assert len(restarted.admin_status()["history"]) == 2


@pytest.mark.parametrize("interval", [True, 14, 1441, "60"])
def test_settings_validate_type_and_interval(interval: object) -> None:
    with pytest.raises(MarketFileError, match="15 to 1,440"):
        parse_options({**asdict(Options()), "interval_minutes": interval})


def test_settings_validate_boundary_direction_and_finiteness() -> None:
    for cover in ((2.0, 2.5), (float("inf"), 2.0), (True, 0.0)):
        with pytest.raises(MarketFileError, match="boundaries"):
            parse_options({**asdict(Options()), "bands": {**DEFAULT_BANDS, "cover": cover}})


def test_actual_http_gate_keeps_market_options_admin_only(tmp_path: Path) -> None:
    # G-21: the posted path is a built .xlsx workbook, not a flat CSV.
    source = _book(tmp_path / "private", "private-desk.xlsx")
    with Live(tmp_path, signed_in=True) as app:
        _, admin = app.create_account_session("Market Admin", "admin")
        _, analyst = app.create_account_session("Market Analyst", "analyst")
        _, reader = app.create_account_session("Market Reader", "reader")
        admin_cookie = {"Cookie": f"credit_os_session={admin}"}
        response = call(app.server, ADMIN_PATH, headers=admin_cookie)
        assert response[0] == 200
        assert json.loads(response[1])["options"]["interval_minutes"] == 60

        body = json.dumps(asdict(Options(str(source), 30, True)))
        response = call(app.server, ADMIN_PATH, "POST", headers=admin_cookie, body=body)
        assert response[0] == 200
        assert json.loads(response[1])["options"]["path"] == str(source)
        for token in (analyst, reader):
            headers = {"Cookie": f"credit_os_session={token}"}
            for method, payload in (("GET", None), ("POST", "not JSON")):
                status, reply, _ = call(
                    app.server, ADMIN_PATH, method, headers=headers, body=payload
                )
                assert status == 403
                assert str(source).encode() not in reply
        assert call(app.server, ADMIN_PATH)[0] == 401
        origin = {**admin_cookie, "Origin": "https://foreign.invalid"}
        assert call(app.server, ADMIN_PATH, "POST", headers=origin, body=body)[0] == 403


def _spaced_book(path: Path, rows: list[list[object] | None]) -> None:
    from datetime import date

    from openpyxl import Workbook

    from deploy_workflow.rv_book import ISSUER_HEADERS

    written = [
        "Bloomberg ID" if n == "Bloomberg" else "Ratings" if n == "Rating" else n
        for n in ISSUER_HEADERS
    ]
    book = Workbook()
    book.remove(book.active)
    sheet = book.create_sheet("Software")
    for line, cells in enumerate([written, *rows], 1):
        for column, value in enumerate(cells or [], 1):
            if value is None:
                continue
            cell = sheet.cell(row=line, column=column, value=value)
            if isinstance(value, date):
                cell.number_format = "dd-mmm-yy"
    book.save(path)


def test_a_desk_spacer_row_is_named_in_the_admin_tab_notes(tmp_path: Path) -> None:
    # R7a M1 (probe p2): rows under an empty line stay unread, and the admin status says so.
    from datetime import date

    from deploy_workflow.rv_book import ISSUER_HEADERS

    names = ["Alpha", "Beta", "Gamma", "Delta"]
    written = [
        "Bloomberg ID" if n == "Bloomberg" else "Ratings" if n == "Rating" else n
        for n in ISSUER_HEADERS
    ]

    def row(name: str, i: int) -> list[object]:
        base: dict[str, object] = {
            "Company": name,
            "Borrower Name": name + " Holdings",
            "Bloomberg ID": f"SYN{i}",
            "FIGI": f"SYN01AAAAAA{i}",
            "Ratings": "B1 / B+",
            "Ranking": "1L Sr. Secd",
            "Loan Type": "B",
            "Size": 1000,
            "Margin": 300,
            "Maturity": date(2030, 6, 30),
            "Bid": 99.5,
            "Ask": 100.5,
            "Mid YTM": 7.5,
            "Mid 3Y DM": 400,
        }
        return [base.get(h) for h in written]

    data = [row(n, i) for i, n in enumerate(names)]
    now = datetime(2026, 12, 3, 9, tzinfo=UTC)
    desk = Desk(tmp_path / "root", lambda: now)
    source = tmp_path / "rv.xlsx"
    _spaced_book(source, data)
    desk.configure(Options(str(source), 60, True))
    desk.refresh_due()
    assert desk.admin_status()["tabs"][0]["notes"] == []

    _spaced_book(source, [*data[:2], None, *data[2:]])
    now += timedelta(minutes=61)
    desk.refresh_due()
    tab = desk.admin_status()["tabs"][0]
    assert tab["result"] == "rows"
    assert tab["rows"] == 2
    assert tab["notes"] == ["rows below empty line 4 not read"]

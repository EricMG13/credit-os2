from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from signal_app import Live

from deploy_workflow.market_file import MarketFileError, MarketIssuer
from react_frontend.market import ADMIN_PATH, DEFAULT_BANDS, Desk, Options, parse_options
from tests.test_market_file import HEADERS, ROW, _csv
from tests.test_react_frontend_signal import call


def test_failed_read_keeps_the_last_good_table_and_marks_it_stale(tmp_path: Path) -> None:
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    desk = Desk(tmp_path, lambda: now)
    owner = MarketIssuer("known", "Library name", "12345")
    assert desk.admin_status()["options"] == asdict(Options())
    assert list(tmp_path.iterdir()) == []
    source = _csv(tmp_path / "desk.csv", HEADERS, ROW)
    desk.configure(Options(str(source), enabled=True))
    desk.refresh_due()
    first = desk.snapshot()
    assert first.read_at == "2026-12-01T10:00:00+00:00"
    assert not first.stale
    assert desk.admin_status([owner])["unmatched"] == []
    assert desk.admin_status()["unmatched"] == [
        {
            "line": 2,
            "issuer": "Example Industrial, Inc.",
            "ticker": "EXM",
            "cik": "0000012345",
            "instrument": "Term loan B",
        }
    ]

    source.write_bytes(b"Instrument\r\nIncomplete row\r\n")
    now += timedelta(minutes=59)
    desk.refresh_due()
    assert not desk.snapshot().stale
    assert len(desk.admin_status()["history"]) == 1
    now += timedelta(minutes=1)
    desk.refresh_due()
    stale = Desk(tmp_path, lambda: now).snapshot()
    assert stale.stale and stale.read_at == first.read_at and stale.rows == first.rows
    assert str(source) not in repr(stale)
    assert desk.admin_status()["last_error"].startswith("Missing market columns")
    desk.refresh_due()
    assert len(desk.admin_status()["history"]) == 2

    _csv(source, HEADERS)
    now += timedelta(minutes=60)
    desk.refresh_due()
    recovery = desk.admin_status()
    assert recovery["row_count"] == 0
    assert recovery["last_error"] is None
    assert recovery["last_read"] == "2026-12-01T12:00:00+00:00"
    assert not recovery["stale"]


def test_path_change_is_due_after_restart_and_off_prevents_reads(tmp_path: Path) -> None:
    now = datetime(2026, 12, 1, 10, tzinfo=UTC)
    desk = Desk(tmp_path, lambda: now)
    old = _csv(tmp_path / "old.csv", HEADERS, ROW)
    new = _csv(tmp_path / "new.csv", HEADERS)
    desk.configure(Options(str(old), 15, True))
    desk.refresh_due()
    desk.configure(Options(str(new), 15, True))
    restarted = Desk(tmp_path, lambda: now)
    assert restarted.snapshot().stale
    restarted.refresh_due()
    assert restarted.admin_status()["row_count"] == 0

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
    source = _csv(tmp_path / "private-desk.csv", HEADERS, ROW)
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

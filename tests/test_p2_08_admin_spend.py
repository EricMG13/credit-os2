"""Boundary checks for the Admin spend projection and audited cap edits."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from signal_app import local_user_dirs, served

import react_frontend
from deploy_workflow import http_base
from deploy_workflow.accounts.cost_visibility import (
    WORKING_ROUTE_SPEND_KEYS,
    strip_working_route_spend,
)
from deploy_workflow.accounts.store import Account
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, install, step_holds_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from deploy_workflow.iq.store import Store
from deploy_workflow.model.budget import BudgetError
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal.store import open_db
from deploy_workflow.storage_core.caps import new_run_cap
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend import _working_json_reply, routes_admin
from react_frontend.coverage_engine.http_routes import QUERY_PATH
from react_frontend.routes_admin import _bounded_cap, _write_cap

LITE = "lite_credit_assessment"
MODEL = "copilot-luna-xhigh"


def test_sanitizer_leaves_shared_payload_and_issuer_fields_intact() -> None:
    issuer = {"cap": 50, "held": 1, "estimate": "USD 1,250m"}
    original = {"revenue": "USD 1,250m", "runs": [{"cap_usd": "20", **issuer}]}
    assert strip_working_route_spend(original) == {
        "revenue": "USD 1,250m",
        "runs": [issuer],
    }
    assert original["runs"] == [{"cap_usd": "20", **issuer}]


def test_sanitizer_also_covers_preencoded_json_replies() -> None:
    body = rb'{"rows":[{"\u0063ap_usd":"20","cap":50,"debt":"USD 1,250m"}]}'
    headers = {"content-type": http_base.JSON, "Cache-Control": "no-store"}
    reply = http_base.Reply(200, body, headers)

    clean = _working_json_reply(reply)

    assert clean.status == 200
    assert clean.headers == headers
    assert json.loads(clean.body) == {"rows": [{"cap": 50, "debt": "USD 1,250m"}]}
    assert _working_json_reply(clean) is clean


def test_malformed_json_download_preserves_original_bytes() -> None:
    body = b'{"unfinished":'
    for root, web, _ in local_user_dirs():
        downloads = Layout(root).engine / "library" / "downloads"
        downloads.mkdir(parents=True)
        (downloads / "report.json").write_bytes(body)
        with served(root, web) as server:
            port = server.server_address[1]
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                client.request("GET", "/library/downloads/report.json")
                response = client.getresponse()
                assert response.status == 200
                assert response.read() == body


@pytest.mark.parametrize("body", [b'{"cap_usd":"20",', b'{"cap_usd":"20","value":NaN}'])
def test_malformed_working_json_fails_closed(body: bytes) -> None:
    reply = http_base.Reply(200, body, {"Content-Type": http_base.JSON})
    result = _working_json_reply(reply, path="/connected/snapshot")
    assert result.status == 500
    assert result.body == {"error": http_base.FAILED}


COVERAGE_PATH = QUERY_PATH
_JSON_HEADERS = {"Content-Type": http_base.JSON}


def _coverage_reply(body: bytes, path: str = COVERAGE_PATH) -> http_base.Reply:
    return _working_json_reply(http_base.Reply(200, body, _JSON_HEADERS), path=path)


def test_coverage_reply_without_spend_key_is_not_unpacked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a Coverage reply with no spend key must not be unpacked")

    no_json = SimpleNamespace(loads=refuse, dumps=refuse, JSONDecodeError=ValueError)
    monkeypatch.setattr(react_frontend, "json", no_json)
    monkeypatch.setattr(react_frontend, "strip_working_route_spend", refuse)
    reply = http_base.Reply(200, b'{"rows":[{"name":"Acme","cap":5}]}', _JSON_HEADERS)
    assert _working_json_reply(reply, path=COVERAGE_PATH) is reply


@pytest.mark.parametrize("key", sorted(WORKING_ROUTE_SPEND_KEYS))
def test_coverage_reply_still_drops_every_spend_key(key: str) -> None:
    document = {"rows": [{"name": "Acme", key: "9", "debt": "USD 1,250m"}, {"name": "B"}]}
    result = _coverage_reply(json.dumps(document).encode())
    assert json.loads(result.body) == {
        "rows": [{"name": "Acme", "debt": "USD 1,250m"}, {"name": "B"}]
    }


def _escaped_key_cases() -> list[tuple[str, int]]:
    cases = []
    for key in sorted(WORKING_ROUTE_SPEND_KEYS):
        for index in sorted({0, len(key) // 2, len(key) - 1}):
            cases.append((key, index))
    return cases


@pytest.mark.parametrize(("key", "index"), _escaped_key_cases())
def test_coverage_reply_still_drops_an_escaped_spend_key(key: str, index: int) -> None:
    spelled = key[:index] + f"\\u{ord(key[index]):04x}" + key[index + 1 :]
    body = f'{{"rows":[{{"name":"Acme","{spelled}":"9","debt":"x"}}]}}'.encode()
    assert json.loads(body)["rows"][0].get(key) == "9"
    result = _coverage_reply(body)
    assert json.loads(result.body) == {"rows": [{"name": "Acme", "debt": "x"}]}


@pytest.mark.parametrize("key", sorted(WORKING_ROUTE_SPEND_KEYS))
def test_coverage_reply_still_drops_a_fully_escaped_upper_case_spend_key(key: str) -> None:
    spelled = "".join(f"\\u{ord(char):04X}" for char in key)
    body = f'{{"rows":[{{"name":"Acme","{spelled}":"9","debt":"x"}}]}}'.encode()
    assert json.loads(body)["rows"][0].get(key) == "9"
    result = _coverage_reply(body)
    assert json.loads(result.body) == {"rows": [{"name": "Acme", "debt": "x"}]}


def test_coverage_reply_that_is_not_bytes_still_drops_spend_keys() -> None:
    value = {"rows": [{"name": "Acme", "cap_usd": "9", "debt": "x"}]}
    reply = http_base.Reply(200, value, _JSON_HEADERS)
    result = _working_json_reply(reply, path=COVERAGE_PATH)
    assert result.body == {"rows": [{"name": "Acme", "debt": "x"}]}


def test_spend_key_names_are_plain_ascii() -> None:
    """The byte search sees a name only if JSON writes it unescaped, which needs [a-z0-9_]."""
    assert all(re.fullmatch(r"[a-z0-9_]+", key) for key in WORKING_ROUTE_SPEND_KEYS)


_NAMES = ["cap", "hold", "cap_usd_note", "CAP_USD", "name", "\u00e9t\u00e9"]
_KEYS = st.sampled_from([*sorted(WORKING_ROUTE_SPEND_KEYS), *_NAMES]) | st.text(max_size=8)
_DOCUMENTS = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=8),
    lambda children: st.lists(children, max_size=4) | st.dictionaries(_KEYS, children, max_size=4),
    max_leaves=12,
)


@settings(max_examples=300, deadline=None)
@given(document=_DOCUMENTS, ensure_ascii=st.booleans())
def test_coverage_fast_path_matches_the_full_path(document: Any, ensure_ascii: bool) -> None:
    body = json.dumps(document, ensure_ascii=ensure_ascii).encode()
    result = _coverage_reply(body)
    assert json.loads(result.body) == strip_working_route_spend(document)


@pytest.mark.parametrize("body", [b'{"name":"Acme",', b'{"name":"Acme","value":NaN}'])
def test_malformed_json_without_spend_key_fails_closed_off_coverage(body: bytes) -> None:
    result = _coverage_reply(body, path="/connected/snapshot")
    assert result.status == 500
    assert result.body == {"error": http_base.FAILED}


@pytest.mark.parametrize("body", [b"NaN", b"Infinity", b"-Infinity"])
def test_json_constant_download_fails_closed(body: bytes) -> None:
    for root, web, _ in local_user_dirs():
        downloads = Layout(root).engine / "library" / "downloads"
        downloads.mkdir(parents=True)
        (downloads / "report.json").write_bytes(body)
        with served(root, web) as server:
            port = server.server_address[1]
            with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as client:
                client.request("GET", "/library/downloads/report.json")
                response = client.getresponse()
                assert response.status == 500
                assert json.loads(response.read()) == {"error": http_base.FAILED}


def _seed_unknown_hold(db: sqlite3.Connection, now: datetime, charges: tuple[str, ...]) -> int:
    session = chat.new_session(db, 1, MODEL, context_bytes=0, now=now)
    at = now.isoformat()
    (message_id,) = db.execute(
        """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
           VALUES (?, 1, 'assistant', 'turn', '', 'interrupted', ?) RETURNING id""",
        (session.id, at),
    ).fetchone()
    (hold_id,) = db.execute(
        """INSERT INTO holds (account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, state)
           VALUES (1, ?, ?, ?, 8, 2, 1050000, '16.00', 'unknown') RETURNING id""",
        (message_id, at[:7], MODEL),
    ).fetchone()
    db.executemany(
        """INSERT INTO charges (session_id, hold_id, request_id, usd, reported_at, late, month)
           VALUES (?, ?, ?, ?, ?, 0, ?)""",
        [
            (session.id, hold_id, f"early-{index}", amount, at, at[:7])
            for index, amount in enumerate(charges)
        ],
    )
    return int(hold_id)


def test_iq_unknown_exposure_reconciles_with_remaining_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    chats = ChatStore(tmp_path)
    now = datetime(2026, 12, 23, tzinfo=UTC)
    spend = Spend(call=lambda _model: Decimal(1))
    with chats.write() as db:
        spend.set_budget(db, 1, Decimal(100), MODEL, actor_id=1, now=now)
        reopened = _seed_unknown_hold(db, now, ("16.25",))
        spend.admin_settle(db, reopened, Decimal(110), actor_id=1, reason="Review", now=now)
        db.execute(
            "UPDATE holds SET state = 'unknown', settled_usd = NULL WHERE id = ?", (reopened,)
        )
        _seed_unknown_hold(db, now, ("8.50", "9.1256789012"))
    monkeypatch.setattr(routes_admin, "datetime", Mock(now=Mock(return_value=now)))
    account = Account(1, "test-admin", "Ada Lewis", "", "Ada", "Lewis", "admin", now, False)
    handler = Mock(
        account=account,
        auth_routes=object(),
        local_user_id=None,
        background=False,
        accounts=None,
        _routes=None,
        _layout=Layout(tmp_path),
    )
    handler._service.scheduler.settings.host_private_dir = None

    reply = routes_admin.spend_request(handler, chats, None)

    assert reply.status == 200
    # The reopened hold contributes 17.60, and the second hold contributes 17.6256789012.
    assert reply.body["unknown_exposure_usd"] == "35.2256789012"
    assert reply.body["iq_budget_remaining_usd"] == "64.7743210988"


def test_iq_unknown_exposure_includes_step_settlements(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    Store(tmp_path)
    chats = ChatStore(tmp_path)
    install.ensure(tmp_path, step_holds_schema.FAMILY)
    now = datetime(2026, 12, 23, tzinfo=UTC)
    at = now.isoformat()
    with chats.write() as db:
        hold_id = _seed_unknown_hold(db, now, ("0.60",))
        (message_id,) = db.execute(
            "UPDATE holds SET usd = '1.00' WHERE id = ? RETURNING message_id", (hold_id,)
        ).fetchone()
        db.executemany(
            """INSERT INTO step_holds
                   (message_id, step_index, reserved_usd, observed_usd, state,
                    created_at, updated_at)
               VALUES (?, ?, '1.00', ?, ?, ?, ?)""",
            [
                (message_id, 1, None, "settled", at, at),
                (message_id, 2, "0.60", "unknown", at, at),
            ],
        )
        db.execute(
            """INSERT INTO step_admin_settlements
                   (step_hold_id, settlement_usd_exact, actor_id, reason, settled_at)
               SELECT id, '0.90', 1, 'Review', ? FROM step_holds
               WHERE message_id = ? AND step_index = 1""",
            (at, message_id),
        )

    with chats.read() as db:
        assert routes_admin._iq_amounts(db, "2026-12").unknown == Decimal("1.50")


def test_run_amounts_rejects_a_non_text_timestamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = runs.Record("r1", LITE, "r1", "finished", "2026-12-01T00:00:00Z")
    monkeypatch.setattr(record, "started_at", 42)
    monkeypatch.setattr(
        routes_admin.run_activity, "_load_readable_cached", lambda _: ([record], [])
    )
    with pytest.raises(BudgetError, match="run timestamp"):
        list(routes_admin._run_amounts(Layout(tmp_path), "2026-12"))


def test_signal_month_breakdown_distinguishes_holds_and_unknowns(tmp_path: Path) -> None:
    now = datetime(2026, 12, 23, tzinfo=UTC)
    month = ai_ledger.month_of(now)
    limit = Decimal(5)
    model = "copilot-luna-xhigh"
    with closing(open_db(tmp_path)) as db:
        ai_ledger.set_cap(db, limit, now)
        settled = ai_ledger.reserve(db, "stories", model, Decimal(1), now, ruled_cap=limit)
        unknown = ai_ledger.reserve(db, "stories", model, Decimal("1.20"), now, ruled_cap=limit)
        ai_ledger.reserve(db, "stories", model, Decimal("0.45"), now, ruled_cap=limit)
        ai_ledger.settle(db, settled, Decimal("0.0123456789"), "ok", now)
        ai_ledger.settle(db, unknown, None, "sent_unknown", now)

        breakdown = ai_ledger.month_breakdown(db, month)
        assert breakdown.settled_usd == Decimal("0.0123456789")
        assert breakdown.held_usd == Decimal("0.45")
        assert breakdown.unknown_usd == Decimal("1.20")
        assert ai_ledger.totals(db, month).total == Decimal("1.6623456789")
        assert ai_ledger.month_breakdown(db, "2026-11") == ai_ledger.MonthBreakdown(
            Decimal(0), Decimal(0), Decimal(0)
        )


@pytest.mark.parametrize("value", [True, None, "0.99", "20.01", "NaN", "Infinity", "ten"])
def test_invalid_cap_amounts_are_refused(value: object) -> None:
    with pytest.raises((TypeError, ValueError, InvalidOperation)):
        _bounded_cap(value, 20)


def test_cap_edit_rejects_a_nul_in_the_reason() -> None:
    handler = Mock()
    handler.sized_body.return_value = rb'{"cap_usd":"15","reason":"audit\u0000edit"}'
    with pytest.raises(http_base.Reply) as rejected:
        routes_admin._cap_body(handler, 20)
    assert rejected.value.status == 400
    assert rejected.value.body == {"error": "invalid_cap_edit"}


def test_cap_edit_rolls_back_when_the_audit_insert_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "private"
    with closing(open_host_private(folder)) as db:
        _write_cap(db, LITE, Decimal("15.25"), "First edit", 1)
        db.execute(
            """CREATE TEMP TRIGGER fail_audit BEFORE INSERT ON main.adm_audit_log
               BEGIN SELECT RAISE(ABORT, 'audit unavailable'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="audit unavailable"):
            _write_cap(db, LITE, Decimal(11), "Second edit", 1)

    assert new_run_cap(LITE, host_private_dir=folder) == Decimal("15.25")
    with closing(open_host_private(folder, read_only=True)) as db:
        events = db.execute(
            "SELECT actor_id, action, target, before_json, after_json, reason FROM adm_audit_log"
        ).fetchall()
    assert events == [(1, "set_cap", f"cap_usd.{LITE}", '"20"', '"15.25"', "First edit")]

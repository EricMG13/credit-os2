"""R17a: the saved-screen, notification and Signal-link routes over the live HTTP server, and the
per-account boundary. Expected statuses: 401 unsigned, 403 forbidden, 404 unseen."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

from signal_app import Live

from deploy_workflow.accounts import screens as store_mod
from deploy_workflow.signal import issuers, store
from deploy_workflow.signal.issuers import Form, LibraryIssuer
from react_frontend import screens
from tests.test_react_frontend_signal import call

SCREEN: dict[str, Any] = {
    "name": "Mine",
    "view": "grid",
    "columns": ["cp-1/coverage-data/net-leverage"],
    "notify": {"membership": True},
}


def _as(app: Live, token: str, path: str, method: str = "GET", body: Any = None) -> tuple[int, Any]:
    status, raw, _ = call(
        app.server,
        path,
        method,
        headers={"Cookie": f"credit_os_session={token}"},
        body=None if body is None else json.dumps(body),
    )
    return status, json.loads(raw) if raw else None


def test_the_screen_routes_follow_the_ownership_rules(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        _, mara = app.create_account_session("Mara A", "analyst")
        _, other = app.create_account_session("Other B", "analyst")
        _, admin = app.create_account_session("Admin C", "admin")
        assert call(app.server, "/connected/screens")[0] == 401
        assert call(app.server, "/connected/notifications")[0] == 401

        status, made = _as(app, mara, "/connected/screens", "POST", SCREEN)
        assert status == 200 and made["owner"] and made["shared"] is False
        path = f"/connected/screens/{made['id']}"
        assert _as(app, other, "/connected/screens")[1] == {"screens": []}
        assert _as(app, other, path, "PUT", SCREEN)[0] == 404
        assert _as(app, other, path, "DELETE")[0] == 404

        shared = {**SCREEN, "shared": True}
        assert _as(app, mara, path, "PUT", shared)[0] == 200
        assert [s["id"] for s in _as(app, other, "/connected/screens")[1]["screens"]] == [
            made["id"]
        ]
        assert _as(app, other, path, "PUT", {**shared, "name": "Hijack"})[0] == 403
        assert _as(app, other, path, "DELETE")[0] == 403
        assert _as(app, other, path, "PUT", {**shared, "deskDefault": True})[0] == 403
        status, marked = _as(app, admin, path, "PUT", {**shared, "deskDefault": True})
        assert status == 200 and marked["deskDefault"] is True and marked["name"] == "Mine"

        assert _as(app, mara, "/connected/screens", "POST", {**SCREEN, "bogus": 1})[0] == 400
        assert _as(app, mara, path, "DELETE")[0] == 200
        assert _as(app, other, "/connected/screens")[1] == {"screens": []}


def test_notifications_list_and_mark_read_are_per_account(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        _, mara = app.create_account_session("Mara A", "analyst")
        _, other = app.create_account_session("Other B", "analyst")
        _, made = _as(app, mara, "/connected/screens", "POST", {**SCREEN, "shared": True})
        db = store_mod.Store(app.accounts_dir)
        item = db.to_evaluate()[0]
        note = {
            "kind": "entered",
            "issuer": "k",
            "issuerName": "K Corp",
            "message": "K Corp entered Mine",
        }
        assert db.record_evaluation(made["id"], item["revision"], {"members": []}, [note], _now())
        status, mine = _as(app, mara, "/connected/notifications")
        assert status == 200 and mine["unread"] == 1
        assert mine["notifications"][0]["message"] == "K Corp entered Mine"
        assert _as(app, other, "/connected/notifications")[1] == {"notifications": [], "unread": 0}
        nid = mine["notifications"][0]["id"]
        assert _as(app, other, "/connected/notifications/read", "POST", {"ids": [nid]})[1] == {
            "marked": 0
        }
        assert _as(app, mara, "/connected/notifications")[1]["unread"] == 1
        assert _as(app, mara, "/connected/notifications/read", "POST", {"ids": [nid]})[1] == {
            "marked": 1
        }
        assert _as(app, mara, "/connected/notifications")[1]["unread"] == 0
        assert _as(app, mara, "/connected/notifications/read", "POST", {"all": False})[0] == 400


def _now():
    from datetime import UTC, datetime

    return datetime(2026, 12, 1, tzinfo=UTC)


def test_signal_links_route_is_admin_only(tmp_path: Path) -> None:
    root = tmp_path / "signal-root"
    with store.open_db(root) as db:
        issuers.add_issuer(db, Form("Alpha Holdings"), "Mara L")
    with Live(root, signed_in=True) as app:
        _, analyst = app.create_account_session("Mara A", "analyst")
        _, admin = app.create_account_session("Admin C", "admin")
        assert call(app.server, "/connected/signal-links")[0] == 401
        assert _as(app, analyst, "/connected/signal-links")[0] == 403
        status, body = _as(app, admin, "/connected/signal-links")
        assert status == 200
        assert [u["name"] for u in body["unmatched"]] == ["Alpha Holdings"]
        assert (
            _as(app, admin, "/connected/signal-links", "POST", {"issuer": 1, "libraryKey": "x"})[0]
            == 400
        )
        assert (
            _as(app, admin, "/connected/signal-links", "POST", {"issuer": 1, "libraryKey": None})[0]
            == 409
        )


class _Handler(SimpleNamespace):
    def json_body(self, _limit: int) -> Any:
        return self.body


def test_an_admin_links_and_unlinks_by_writing_the_library_key(tmp_path: Path) -> None:
    root = tmp_path / "r"
    with store.open_db(root) as db:
        issuers.add_issuer(db, Form("Alpha Holdings"), "Mara L")
    admin = SimpleNamespace(id=1, disabled=False, profile_type="admin")
    library = [LibraryIssuer("lib-a", "Alpha Group")]

    def post(body: Any) -> dict[str, Any]:
        handler = _Handler(command="POST", body=body)
        found = screens.links_reply(
            handler, urlsplit("/connected/signal-links"), admin, root, lambda: library
        )
        assert found is not None
        return found.body  # type: ignore[no-any-return]

    linked = post({"issuer": 1, "libraryKey": "lib-a"})
    assert linked["linked"] == [
        {"id": 1, "name": "Alpha Holdings", "libraryKey": "lib-a", "how": "explicit"}
    ]
    assert linked["unmatched"] == []
    unlinked = post({"issuer": 1, "libraryKey": None})
    assert [u["id"] for u in unlinked["unmatched"]] == [1]


def test_signal_linked_route_lists_the_link_keys_for_any_signed_in_account(tmp_path: Path) -> None:
    root = tmp_path / "signal-root"
    with store.open_db(root) as db:
        issuers.add_issuer(db, Form("Alpha Holdings", library_key="lib-a"), "Mara L")
        issuers.add_issuer(db, Form("Beta Holdings"), "Mara L")
    with Live(root, signed_in=True) as app:
        _, analyst = app.create_account_session("Mara A", "analyst")
        assert call(app.server, "/connected/signal-linked")[0] == 401
        status, body = _as(app, analyst, "/connected/signal-linked")
        assert status == 200
        assert body == {"linked": [{"name": "Alpha Holdings", "libraryKey": "lib-a"}]}
        assert _as(app, analyst, "/connected/signal-linked", "POST", {})[0] == 405

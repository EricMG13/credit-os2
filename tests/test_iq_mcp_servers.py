"""Acceptance examples for the IQ outside MCP server registry."""

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from iq_1b_fixtures import iq_db

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import mcp_servers as registry

NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
LATER = datetime(2026, 12, 17, 10, tzinfo=UTC)
ADMIN = Account(7, "example-admin", "Example P", "p@example.test", None, None, "admin", NOW, False)
URL = "https://mcp.example.test/tools"
NEW = registry.NewServer("Example P", URL, "public")


@pytest.mark.parametrize(
    "url",
    [
        "http://mcp.example.test/tools",
        "https://mcp.example.test:8443/tools",
        "https://user:secret@mcp.example.test/tools",
        "https://mcp.example.test/tools?token=example",
        "https://mcp.example.test/tools#example",
        "https://mcp.example.test/tools?",
        "https://mcp.example.test/tools#",
        "https:///tools",
        "https://mcp.example.test:invalid/tools",
        "https://mcp.example.test:/tools",
        "https://[2001:db8::1]suffix/tools",
        "https://mcp.example.test/\ud800",
        "https://mcp.example.test/\npath",
        None,
    ],
)
def test_only_https_on_the_default_port_with_no_secret(url: Any) -> None:
    with iq_db() as db, pytest.raises(registry.Refused) as exc:
        registry.approve(db, ADMIN, replace(NEW, url=url), now=NOW)
    assert (exc.value.code, str(exc.value), exc.value.args) == ("bad_url", "bad_url", ("bad_url",))
    assert exc.value.__cause__ is None


@pytest.mark.parametrize("label", [None, "", "internal"])
def test_a_label_must_be_stated_and_recognised(label: Any) -> None:
    with iq_db() as db:
        with pytest.raises(registry.Refused, match="^bad_label$"):
            registry.approve(db, ADMIN, replace(NEW, label=label), now=NOW)
        assert registry.approved(db) == ()


@pytest.mark.parametrize("actor", ["analyst", "reader", "disabled"])
def test_only_an_active_admin_approves_or_removes(actor: str) -> None:
    unprivileged = (
        replace(ADMIN, disabled=True) if actor == "disabled" else replace(ADMIN, profile_type=actor)
    )
    change = registry.Removal(1, "Example reason")
    with iq_db() as db:
        with pytest.raises(registry.Forbidden):
            registry.approve(db, unprivileged, NEW, now=NOW)
        assert db.execute("SELECT id FROM mcp_servers").fetchall() == []
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        with pytest.raises(registry.Forbidden):
            registry.remove(db, server.id, unprivileged, change, now=LATER)
        assert db.execute("SELECT state, rev, removed_by FROM mcp_servers").fetchone()[:] == (
            "approved",
            1,
            None,
        )

        with pytest.raises(registry.RevisionConflict) as exc:
            registry.remove(db, server.id, ADMIN, replace(change, rev=0), now=LATER)
        assert (exc.value.server_id, exc.value.rev, exc.value.state) == (server.id, 1, "approved")
        assert exc.value.args == ("revision_conflict",)
        with pytest.raises(registry.Refused, match="^reason_required$"):
            registry.remove(db, server.id, ADMIN, replace(change, reason=""), now=LATER)
        assert registry.get(db, server.id) == server
        removed = registry.remove(db, server.id, ADMIN, change, now=LATER)
        assert removed == replace(server, state="removed", rev=2)
        assert db.execute("SELECT * FROM mcp_servers").fetchone()[:] == (
            1,
            "Example P",
            "https://mcp.example.test/tools",
            "mcp.example.test",
            "public",
            "removed",
            2,
            7,
            "2026-12-17T09:00:00+00:00",
            7,
            "2026-12-17T10:00:00+00:00",
            "Example reason",
        )
        assert registry.approved(db) == ()
        with pytest.raises(registry.Missing):
            registry.get(db, server.id)
        with pytest.raises(registry.RevisionConflict) as removed_conflict:
            registry.remove(db, server.id, ADMIN, change, now=LATER)
        assert removed_conflict.value.state == "removed"
        assert not db.in_transaction


def test_url_and_label_are_never_updated() -> None:
    with iq_db() as db:
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE mcp_servers SET url = 'https://other.example.test/'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE mcp_servers SET label = 'private'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE mcp_servers SET state = 'removed'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM mcp_servers")
        db.rollback()
        assert registry.get(db, server.id) == server

        registry.remove(db, server.id, ADMIN, registry.Removal(1, "Example reason"), now=LATER)
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE mcp_servers SET state = 'approved'")
        db.rollback()
        assert db.execute("SELECT state, rev FROM mcp_servers").fetchone()[:] == ("removed", 2)


def test_approval_preserves_url_and_reserves_name_after_removal() -> None:
    new = registry.NewServer("Example Q", "https://MCP.example.test:443/tools", "private")
    with iq_db() as db:
        result = registry.approve(db, ADMIN, new, now=NOW)
        assert result == registry.Server(
            1,
            "Example Q",
            "https://MCP.example.test:443/tools",
            "mcp.example.test",
            "private",
            "approved",
            1,
        )
        assert registry.get(db, 1) == result
        assert registry.approved(db) == (result,)
        with pytest.raises(registry.Refused, match="^name_taken$"):
            registry.approve(db, ADMIN, new, now=NOW)
        registry.remove(db, 1, ADMIN, registry.Removal(1, "Example reason"), now=LATER)
        with pytest.raises(registry.Refused, match="^name_taken$"):
            registry.approve(db, ADMIN, new, now=LATER)
        assert db.execute("SELECT name, state FROM mcp_servers").fetchone()[:] == (
            "Example Q",
            "removed",
        )
        assert not db.in_transaction


def test_hand_built_values_are_refused_before_binding() -> None:
    bad_names: tuple[Any, ...] = (None, "", "\ud800", "Example\x00P")
    with iq_db() as db:
        for bad in bad_names:
            with pytest.raises(registry.Refused, match="^bad_name$"):
                registry.approve(db, ADMIN, replace(NEW, name=bad), now=NOW)
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        for bad_id in (True, 2**63, -2**63 - 1):
            with pytest.raises(registry.Missing):
                registry.get(db, bad_id)
            with pytest.raises(registry.Missing):
                registry.remove(db, bad_id, ADMIN, registry.Removal(1, "Example reason"), now=NOW)
        for bad_rev in (True, 2**63):
            with pytest.raises(registry.RevisionConflict):
                registry.remove(db, 1, ADMIN, registry.Removal(bad_rev, "Example reason"), now=NOW)
        with pytest.raises(registry.Refused, match="^reason_required$"):
            registry.remove(db, 1, ADMIN, registry.Removal(1, "\ud800"), now=NOW)
        assert registry.get(db, 1) == server
        assert not db.in_transaction

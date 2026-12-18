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
    "case",
    [
        *(
            (replace(NEW, url=url), "bad_url")
            for url in (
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
            )
        ),
        *((replace(NEW, label=label), "bad_label") for label in (None, "", "internal")),
    ],
)
def test_only_https_on_the_default_port_with_no_secret(
    case: tuple[registry.NewServer, str],
) -> None:
    new, code = case
    with iq_db() as db:
        with pytest.raises(registry.Refused) as exc:
            registry.approve(db, ADMIN, new, now=NOW)
        assert (exc.value.code, str(exc.value), exc.value.args) == (code, code, (code,))
        assert exc.value.__cause__ is None
        assert exc.value.__context__ is None
        assert db.execute("SELECT * FROM mcp_servers").fetchall() == []


@pytest.mark.parametrize(
    "authority",
    [
        "[v1.example.test]",
        "[::1]",
        "[fe80::1%25eth0]",
        "127.0.0.1",
        "2130706433",
        "0x7f.1",
        "localhost",
        "xn--zz.example.test",
        "example%2etest",
        "mcp.example.test.",
        "MCP.example.test",
        "mcp.example.test,evil.example",
        "mcp.example.test;x",
        "mcp.example.test:0443",
        "-mcp.example.test",
        "mcp-.example.test",
        "mcp.example.te-st",
        "mcp.example.t3st",
        "a" * 64 + ".test",
        ".".join(["a" * 63] * 3 + ["a" * 62]),
    ],
)
def test_approval_requires_a_canonical_dns_authority(authority: str) -> None:
    with iq_db() as db:
        with pytest.raises(registry.Refused, match="^bad_url$"):
            registry.approve(db, ADMIN, replace(NEW, url=f"https://{authority}/tools"), now=NOW)
        assert db.execute("SELECT * FROM mcp_servers").fetchall() == []


def test_dns_authority_accepts_default_port_and_dns_length_limits() -> None:
    boundary = ".".join(["a" * 63] * 3 + ["a" * 61])
    for host, authority in (
        ("mcp.example.test", "mcp.example.test"),
        ("mcp.example.test", "mcp.example.test:443"),
        (boundary, boundary),
        ("mcp-1.t", "mcp-1.t"),
    ):
        url = f"https://{authority}/tools"
        with iq_db() as db:
            server = registry.approve(db, ADMIN, replace(NEW, url=url), now=NOW)
            assert (server.host, server.url) == (host, url)
            assert registry.get(db, server.id) == server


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

        for stale_rev in (0, 2):
            with pytest.raises(registry.RevisionConflict) as exc:
                registry.remove(db, server.id, ADMIN, replace(change, rev=stale_rev), now=LATER)
            current = (exc.value.server_id, exc.value.rev, exc.value.state)
            assert current == (server.id, 1, "approved")
            assert exc.value.args == ("revision_conflict",)
            assert registry.get(db, server.id) == server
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
    new = registry.NewServer("Example Q", "https://mcp.example.test:443/tools", "private")
    with iq_db() as db:
        result = registry.approve(db, ADMIN, new, now=NOW)
        assert result == registry.Server(
            1,
            "Example Q",
            "https://mcp.example.test:443/tools",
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
        for bad_id in (True, 2**63, -(2**63) - 1):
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


@pytest.mark.parametrize("value", ["A\u202eB", "A\nB", "Example P ", "Example  P", "Cafe\u0301"])
def test_name_and_removal_reason_require_canonical_text(value: str) -> None:
    with iq_db() as db:
        with pytest.raises(registry.Refused, match="^bad_name$"):
            registry.approve(db, ADMIN, replace(NEW, name=value), now=NOW)
        assert db.execute("SELECT * FROM mcp_servers").fetchall() == []
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        assert server.name == "Example P"
        before = db.execute("SELECT * FROM mcp_servers").fetchone()[:]
        with pytest.raises(registry.Refused, match="^reason_required$"):
            registry.remove(db, server.id, ADMIN, registry.Removal(1, value), now=LATER)
        assert db.execute("SELECT * FROM mcp_servers").fetchone()[:] == before
        removed = registry.remove(db, server.id, ADMIN, registry.Removal(1, "Example P"), now=LATER)
        assert removed.state == "removed"


def test_name_and_removal_reason_accept_joiners_and_nfc() -> None:
    name = "Caf\u00e9 A\u200cB\u200dC"
    with iq_db() as db:
        server = registry.approve(db, ADMIN, replace(NEW, name=name), now=NOW)
        assert server.name == name
        registry.remove(db, server.id, ADMIN, registry.Removal(1, name), now=LATER)
        assert db.execute("SELECT removed_reason FROM mcp_servers").fetchone()[0] == name


def test_invalid_write_arguments_are_refused_before_sql() -> None:
    no_actor: Any = None
    wrong_new: Any = {}
    no_change: Any = None
    naive = NOW.replace(tzinfo=None)
    with iq_db() as db:
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        before = db.execute("SELECT * FROM mcp_servers").fetchone()[:]
        change = registry.Removal(1, "Example reason")
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        with pytest.raises(registry.Forbidden, match="^forbidden$"):
            registry.approve(db, no_actor, NEW, now=NOW)
        with pytest.raises(registry.Forbidden, match="^forbidden$"):
            registry.remove(db, server.id, no_actor, change, now=LATER)
        with pytest.raises(registry.Forbidden, match="^forbidden$"):
            registry.approve(db, no_actor, wrong_new, now=naive)
        with pytest.raises(registry.Forbidden, match="^forbidden$"):
            registry.remove(db, server.id, no_actor, no_change, now=naive)
        for call, kind, message in (
            (
                lambda: registry.approve(db, ADMIN, wrong_new, now=NOW),
                registry.InvalidRequestTypeError,
                "^invalid approval$",
            ),
            (
                lambda: registry.remove(db, server.id, ADMIN, no_change, now=LATER),
                registry.InvalidRequestTypeError,
                "^invalid removal$",
            ),
            (lambda: registry.approve(db, ADMIN, NEW, now=naive), ValueError, None),
            (lambda: registry.remove(db, server.id, ADMIN, change, now=naive), ValueError, None),
        ):
            with pytest.raises(ValueError, match=message) as exc:
                call()
            assert type(exc.value) is kind
            assert isinstance(exc.value, TypeError) is (kind is not ValueError)
        db.set_trace_callback(None)
        assert statements == []
        assert not db.in_transaction
        assert db.execute("SELECT * FROM mcp_servers").fetchone()[:] == before


def test_writes_preserve_the_callers_open_transaction() -> None:
    with iq_db() as db:
        server = registry.approve(db, ADMIN, NEW, now=NOW)
        before = db.execute("SELECT * FROM mcp_servers").fetchone()[:]
        db.execute("INSERT INTO sessions VALUES (1, 1, NULL, 'public', NULL, 'm', 1, 'open')")
        statements: list[str] = []
        db.set_trace_callback(statements.append)
        with pytest.raises(ValueError) as approval:
            registry.approve(db, ADMIN, replace(NEW, name="Example Q"), now=NOW)
        assert type(approval.value) is ValueError
        with pytest.raises(ValueError) as removal:
            registry.remove(db, server.id, ADMIN, registry.Removal(1, "Example reason"), now=LATER)
        assert type(removal.value) is ValueError
        db.set_trace_callback(None)
        assert statements == []
        assert db.in_transaction
        assert db.execute("SELECT id FROM sessions").fetchone()[0] == 1
        db.rollback()
        assert db.execute("SELECT id FROM sessions").fetchall() == []
        assert [row[:] for row in db.execute("SELECT * FROM mcp_servers")] == [before]

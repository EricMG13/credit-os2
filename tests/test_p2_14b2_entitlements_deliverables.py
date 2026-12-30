"""Synthetic tests for the host Snapshot repository and revision API."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
import test_ae4_snapshot_entitlements_csp_answer_key as ae4
from account_fixtures import make_account
from test_ae4_snapshot_entitlements_csp_answer_key import world
from web_serving import serving, short_root, write_web_folder

from deploy_workflow import library_index
from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    CoverageOwnerDto,
    DealEntitlementDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from react_frontend import _SignalReplies, deliverables, routes_deliverables

__all__ = ["world"]

ISSUER, DIGEST, STAMP = ae4.ISSUER, ae4.SHA, ae4.STAMP
RUN = "private-run-sentinel"
STATE = '{"thesis":"private-thesis-sentinel"}'
SNAPSHOTS = ae4.SNAPSHOTS


def _draft(db: sqlite3.Connection, user: int, *, run: str = RUN, base: int = 0) -> DelivRevisionDto:
    seed = replace(ae4.DRAFT, id=None, run_folder=run, owner_id=user)
    with store.write_transaction(db):
        return entitlements.save_draft(db, seed, base_version=base, analyst_state_json=STATE)


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "host"


def test_deal_grants_revoke_for_both_read_and_write(host: Path) -> None:
    with closing(open_host_private(host)) as db, closing(open_host_private(host)) as other:
        draft = _draft(db, 1)
        for clearance, can_write in (("private_read", False), ("private_write", True)):
            with db:
                grant = DealEntitlementDto(ISSUER, 2, clearance, 1, STAMP)
                entitlements.grant_entitlement(db, grant)
            assert entitlements.can_read_private(other, draft, 2)
            assert entitlements.can_write_private(other, draft, 2) is can_write
        with db:
            entitlements.revoke_entitlement(db, ISSUER, 2)
        assert not entitlements.can_read_private(other, draft, 2)
        assert not entitlements.can_write_private(other, draft, 2)
        assert entitlements.can_write_private(other, draft, 1)


def test_coverage_assignment_and_feature_grants(host: Path) -> None:
    with closing(open_host_private(host)) as db, db:
        for user in (2, 3):
            owner = CoverageOwnerDto(ISSUER, user, 1, STAMP)
            entitlements.set_coverage_owner(db, owner)
            assert entitlements.get_coverage_owner(db, ISSUER) == owner
        entitlements.clear_coverage_owner(db, ISSUER)
        assert entitlements.get_coverage_owner(db, ISSUER) is None
        key = "iq_research_notes"
        entitlements.grant_feature(db, UserFeatureGrantDto(2, key, True, 1, STAMP))
        assert entitlements.has_feature(db, 2, key)
        assert not entitlements.has_feature(db, 3, key)
        assert not entitlements.has_feature(db, 2, "deliverables_publish")
        entitlements.grant_feature(db, UserFeatureGrantDto(2, key, False, 1, STAMP))
        assert not entitlements.has_feature(db, 2, key)
        entitlements.revoke_feature(db, 2, key)
        assert db.execute("SELECT count(*) FROM user_feature_grants").fetchone() == (0,)


def test_draft_versions_and_published_immutability(host: Path) -> None:
    with closing(open_host_private(host)) as db, closing(open_host_private(host)) as tab:
        first = _draft(db, 1)
        with store.write_transaction(db):
            second = entitlements.save_draft(db, first, base_version=1, analyst_state_json="{}")
        assert (second.base_version, second.version, second.supersedes_id) == (1, 2, first.id)
        with pytest.raises(entitlements.VersionConflict), store.write_transaction(tab):
            entitlements.save_draft(tab, first, base_version=1, analyst_state_json=STATE)
        with pytest.raises(ValueError, match="html_sha256"), store.write_transaction(db):
            entitlements.publish(db, second, base_version=2, html_sha256="invalid")
        assert entitlements.latest(tab, DIGEST) == second
        with store.write_transaction(db):
            edition = entitlements.publish(db, second, base_version=2, html_sha256="b" * 64)
        with pytest.raises(entitlements.VersionConflict), store.write_transaction(tab):
            entitlements.publish(tab, edition, base_version=2, html_sha256="c" * 64)
        with pytest.raises(entitlements.VersionConflict), store.write_transaction(tab):
            entitlements.save_draft(tab, edition, base_version=2, analyst_state_json=STATE)
        assert entitlements.latest(tab, DIGEST) == edition
        assert edition.id == second.id and edition.html_sha256 == "b" * 64


def test_create_draft_requires_integer_zero_and_retries_id_collision(
    host: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = iter((0, 0, 1))
    monkeypatch.setattr(entitlements, "randbelow", lambda limit: next(ids))
    with closing(open_host_private(host)) as db:
        with pytest.raises(entitlements.VersionConflict):
            _draft(db, 1, base=False)
        assert _draft(db, 1).id == "1"
        assert _draft(db, 1, run="second-run").id == "2"


class Client:
    def __init__(self, port: int, session: str | None = None) -> None:
        self.port = port
        self.session = session

    def send(self, method: str, path: str, **headers: str) -> tuple[int, bytes, dict[str, str]]:
        if self.session is not None:
            headers["Cookie"] = f"credit_os_session={self.session}"
        body = b'{"base_version":1,"analyst_state":{}}' if method == "POST" else None
        with closing(HTTPConnection("localhost", self.port, timeout=15)) as connection:
            connection.request(method, path, body, headers)
            reply = connection.getresponse()
            return reply.status, reply.read(), {k.lower(): v for k, v in reply.getheaders()}


@contextmanager
def _clients(tmp_path: Path, host: Path) -> Iterator[tuple[str, Client, Client, Client, int]]:
    accounts = tmp_path / "accounts"
    now = datetime.now(UTC)
    with closing(store.open_db(accounts)) as db:
        owner = make_account(db, "Owner", "owner@example.org", "analyst", now=now)
        other = make_account(db, "Other", "other@example.org", "analyst", now=now)
        owner_token = sessions.mint_session(db, owner.id, now=now)
        other_token = sessions.mint_session(db, other.id, now=now)
    with closing(open_host_private(host)) as db:
        draft = _draft(db, owner.id)
    web = write_web_folder(tmp_path / "web")
    options = {"sign_in": True, "accounts_dir": accounts, "host_private_dir": host}
    with contextmanager(short_root)() as root, serving(root, web, **options) as server:
        port = server.server_address[1]
        path = f"{SNAPSHOTS}/{draft.id}"
        yield path, Client(port), Client(port, owner_token), Client(port, other_token), other.id


def test_revision_http_auth_csrf_and_immediate_revocation(tmp_path: Path, host: Path) -> None:
    with _clients(tmp_path, host) as (path, signed_out, owner, other, other_id):
        origin = f"http://localhost:{owner.port}"
        assert signed_out.send("GET", path)[0] == 401
        assert signed_out.send("POST", path, Origin=origin)[0] == 401
        status, _, headers = owner.send("GET", path)
        assert status == 200 and headers["cache-control"] == "no-store"
        csrf = headers["x-csrf-token"]
        assert csrf and csrf != owner.session
        other_csrf = other.send("GET", SNAPSHOTS)[2]["x-csrf-token"]
        assert csrf != other_csrf
        csrf_and_origin = {"Origin": origin, "X-CSRF-Token": csrf}
        assert owner.send("POST", path, **csrf_and_origin)[0] == 403
        good = csrf_and_origin | {"Sec-Fetch-Site": "same-origin"}
        other_token = {"X-CSRF-Token": other_csrf}
        cross_origin = {"Origin": "https://other.example.org"}
        for change in ({"Sec-Fetch-Site": "none"}, cross_origin, other_token):
            assert owner.send("POST", path, **(good | change))[0] == 403
        with closing(open_host_private(host)) as db, db:
            grant = DealEntitlementDto(ISSUER, other_id, "private_write", None, STAMP)
            entitlements.grant_entitlement(db, grant)
        assert other.send("GET", path)[0] == 200
        with closing(open_host_private(host)) as db, db:
            entitlements.revoke_entitlement(db, ISSUER, other_id)
        for method in ("GET", "POST"):
            status, body, headers = other.send(method, path, **(good | other_token))
            assert status == 403 and json.loads(body) == {"error": "forbidden"}
            assert RUN.encode() not in body and b"private-thesis-sentinel" not in body
            assert "x-csrf-token" not in headers
        assert owner.send("POST", path, **good)[0] == 201


def test_create_snapshot_revision(world: ae4._World) -> None:
    draft = world.private
    owner, other = world.client("owner"), world.client("outsider")
    owner.load(draft.id)
    other.load(world.other.id)
    with closing(open_host_private(world.host)) as db, db:
        db.execute("DELETE FROM deliv_revisions WHERE id = ?", (draft.id,))

    body = {"run_folder": draft.run_folder, "run_digest": draft.run_digest}
    ae4._assert_refused(other.send("POST", SNAPSHOTS, body), 403, "forbidden")
    stale = owner.send("POST", SNAPSHOTS, body | {"run_digest": "0" * 64})
    ae4._assert_refused(stale, 409, "stale_run")
    status, response, _ = owner.send("POST", SNAPSHOTS, body)
    assert status == 201, response
    saved = json.loads(response)
    assert (saved["version"], saved["state"], saved["run_digest"]) == (1, "draft", draft.run_digest)
    ae4._assert_refused(owner.send("POST", SNAPSHOTS, body), 409, "version_conflict")


def test_snapshot_publish(
    world: ae4._World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = world.client("owner")
    owner.load(world.private.id)
    grant = UserFeatureGrantDto(world.private.owner_id, "deliverables_publish", True, None, STAMP)
    expected = json.loads(ae4.EDITION.analyst_state_json)
    checkpoint = {key: expected[key] for key in ("assumptions", "manualOverrides")}
    checkpoint.update(id="base", name="Base", at=STAMP)
    expected |= {
        "initialMode": "reader",
        "reviewDate": "2026-12-23",
        "evMultiple": 7.5,
        "equityValue": 1250,
        "inputs": {"cap": "50", "hold": "Hold"},
        "checkpoints": [checkpoint],
    }
    state = expected | dict.fromkeys(("version", "activeCase", "activeTab", "updatedAt"), "omit")
    private = ("PROVIDER_COST_USD", "X-CSRF-Token", "csrfToken", "session_token")
    connected = dict.fromkeys(private, "omit") | {"path": "/connected/a", "/connected/key": 1}
    state.update(schema="wrong/0", initialMode="edit")
    state["checkpoints"] = [checkpoint | connected, "/connected/b"]
    invalid = {"base_version": 1, "analyst_state": {"manualOverrides": ["x"]}}
    ae4._assert_refused(owner.send("POST", world.path, invalid), 400, "bad_request")
    saved = owner.write(world.path, {"base_version": 1, "analyst_state": state})
    assert saved["analyst_state"]["initialMode"] == "edit"
    assert json.loads(world.revisions()[-1].analyst_state_json) == state
    path = f"{SNAPSHOTS}/{saved['id']}/publish"
    publish = {"base_version": 2}
    with closing(open_host_private(world.host)) as db, db:
        entitlements.revoke_feature(db, grant.user_id, grant.feature)
    ae4._assert_refused(owner.send("POST", path, publish), 403, "forbidden")
    with closing(open_host_private(world.host)) as db, db:
        entitlements.grant_feature(db, grant)

    with monkeypatch.context() as patch:
        for error, status, code in (
            (library_index.Refused("could not render the report"), 409, "stale_run"),
            (FileNotFoundError("snapshot.js"), 500, "the service failed; see its log"),
        ):
            patch.setattr(deliverables, "_cached_report", Mock(side_effect=error))
            ae4._assert_refused(owner.send("POST", path, publish), status, code)

    owner.write(path, publish)
    layout = world.server.scheduler.layout
    html = routes_deliverables.portable_snapshot_bytes(
        layout, world.revisions()[-1], tmp_path / "web" / "snapshot-assets"
    )
    assert ae4._Page(html.decode()).data("credit-snapshot-analyst") == expected


def test_publish_rechecks_grant_after_body(
    world: ae4._World, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = world.client("owner")
    owner.load(world.private.id)
    read_body = routes_deliverables._snapshot_body

    def read_then_revoke(handler: _SignalReplies) -> dict[str, Any]:
        body = read_body(handler)
        with closing(open_host_private(world.host)) as db, db:
            entitlements.revoke_feature(db, world.private.owner_id, "deliverables_publish")
        return body

    monkeypatch.setattr(routes_deliverables, "_snapshot_body", read_then_revoke)
    denied = owner.send("POST", f"{world.path}/publish", {"base_version": 0})
    ae4._assert_refused(denied, 403, "forbidden")

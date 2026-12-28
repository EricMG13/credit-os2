"""Briefing ownership and quotas follow the same account through a display-name change."""

from contextlib import closing
from decimal import Decimal
from pathlib import Path

import pytest
from test_signal_briefings_authz_and_claim import CFG, NOW, USD, _api

from deploy_workflow.accounts import store as accounts
from deploy_workflow.signal import ai_briefing, ai_ledger, briefings, store
from react_frontend import _principal_lookup
from react_frontend.signal_host import SignalHost


def test_briefing_principal_requires_a_verified_account() -> None:
    principal = briefings.ScopePrincipal("Offline Analyst", "owner", mode="local_user")
    assert not briefings.principal_active(principal)


def test_account_rename_preserves_private_briefing_queued_run_and_quota(tmp_path: Path) -> None:
    account_dir = tmp_path / "accounts"
    account_dir.mkdir(mode=0o700)
    host = SignalHost(tmp_path, environ={})
    with closing(accounts.open_db(account_dir)) as account_db:
        account = accounts.ensure_local_admin(account_db, "Marie Taylor", now=NOW)
        form = {"name": "Daily credit", "mode": "pulse", "scope_kind": "desk_all"}
        created = _api(host, account, "POST", "/api/briefings", form)
        assert created.status == 200 and created.body["owner"] == "Marie Taylor"
        path = f"/api/briefings/{created.body['id']}"
        first = _api(host, account, "POST", f"{path}/run")
        assert first.status == 200 and first.body["triggered_by"] == "Marie Taylor"

        renamed = accounts.ensure_local_admin(account_db, "Marie A Taylor", now=NOW)
        assert renamed.id == account.id
        listed = _api(host, renamed, "GET", "/api/briefings")
        assert [item["id"] for item in listed.body["briefings"]] == [created.body["id"]]
        detail = _api(host, renamed, "GET", path)
        assert detail.status == 200 and detail.body["owner"] == "Marie A Taylor"
        second = _api(host, renamed, "POST", f"{path}/run")
        assert second.status == 200 and second.body["triggered_by"] == "Marie A Taylor"

    principal = briefings.ScopePrincipal(renamed.display_name, "owner", renamed, "local_user")
    with closing(store.open_db(tmp_path)) as signal_db:
        run_ids = tuple(int(reply.body["id"]) for reply in (first, second))
        for run_id in run_ids:
            assert briefings.authorize_queued_run(signal_db, run_id, principal, now=NOW)
        ai_ledger.set_cap(signal_db, Decimal(25), NOW)
        ai_ledger.set_briefings_per_name(signal_db, 1, NOW)
        stamp = store._utc_text(NOW)
        signal_db.execute("UPDATE briefing_runs SET status='claimed', claimed_at=?", (stamp,))
        signal_db.commit()
        first_claim, second_claim = (
            ai_ledger.BriefingClaim(run_id, triggered_by, stamp)
            for run_id, triggered_by in signal_db.execute(
                "SELECT id, triggered_by FROM briefing_runs ORDER BY id"
            )
        )
        assert first_claim.triggered_by == second_claim.triggered_by
        ai_ledger.reserve(
            signal_db,
            "briefing",
            CFG,
            USD,
            NOW,
            ruled_cap=Decimal(25),
            owner=first_claim.triggered_by,
            claim=first_claim,
        )
        with pytest.raises(ai_ledger.Refused, match="1 model calls"):
            ai_ledger.reserve(
                signal_db,
                "briefing",
                CFG,
                USD,
                NOW,
                ruled_cap=Decimal(25),
                owner=second_claim.triggered_by,
                claim=second_claim,
            )


def test_legacy_private_owner_name_is_retained_without_linking_to_current_account(
    tmp_path: Path,
) -> None:
    account_dir = tmp_path / "accounts"
    account_dir.mkdir(mode=0o700)
    with closing(accounts.open_db(account_dir)) as account_db:
        account = accounts.ensure_local_admin(account_db, "Marie Taylor", now=NOW)
    with closing(store.open_db(tmp_path)) as signal_db:
        stamp = store._utc_text(NOW)
        sql = (
            "INSERT INTO briefings(owner,name,mode,scope_kind,created_at,updated_at)"
            " VALUES(?,'Legacy briefing','pulse','desk_all',?,?)"
        )
        run = signal_db.execute(sql, (account.display_name, stamp, stamp))
        signal_db.commit()
        assert run.lastrowid is not None
        host = SignalHost(tmp_path, environ={})
        assert _api(host, account, "GET", f"/api/briefings/{run.lastrowid}").status == 404
        saved = signal_db.execute("SELECT owner FROM briefings WHERE id=?", (run.lastrowid,))
        assert saved.fetchone()[0] == "Marie Taylor"


def test_queued_runner_checks_the_resolved_account_identity(tmp_path: Path) -> None:
    account_dir = tmp_path / "accounts"
    account_dir.mkdir(mode=0o700)
    with closing(accounts.open_db(account_dir)) as db:
        account = accounts.ensure_local_admin(db, "Marie Taylor", now=NOW)
    host = SignalHost(tmp_path, environ={})
    form = {"name": "Daily credit", "mode": "pulse", "scope_kind": "desk_all"}
    created = _api(host, account, "POST", "/api/briefings", form)
    queued = _api(host, account, "POST", f"/api/briefings/{created.body['id']}/run")
    assert queued.status == 200
    principal = briefings.ScopePrincipal(account.display_name, "owner", account, "local_user")

    with closing(store.open_db(tmp_path)) as db:
        # A caller lookup can still recognize the display label, but the stored key owns the claim.
        run = ai_briefing.claim_next_run(
            db, NOW, {account.display_name: principal}.get, host.scope_provider
        )
        assert isinstance(run, ai_ledger.BriefingClaim)
        assert run.run_id == int(queued.body["id"])
        assert run.triggered_by == principal.key


def test_hosted_queue_resolves_the_same_account_after_rename(tmp_path: Path) -> None:
    account_dir = tmp_path / "accounts"
    account_dir.mkdir(mode=0o700)
    with closing(accounts.open_db(account_dir)) as db:
        original = accounts.ensure_local_admin(db, "Marie Taylor", now=NOW)
        host = SignalHost(tmp_path, environ={})
        form = {"name": "Daily credit", "mode": "pulse", "scope_kind": "desk_all"}
        created = _api(host, original, "POST", "/api/briefings", form)
        queued = _api(host, original, "POST", f"/api/briefings/{created.body['id']}/run")
        assert queued.status == 200
        renamed = accounts.ensure_local_admin(db, "Marie A Taylor", now=NOW)

    lookup = _principal_lookup(account_dir, original)
    assert lookup is not None
    key = briefings.account_key(original)
    principal = lookup(key)
    assert principal is not None and principal.account == renamed
    with closing(store.open_db(tmp_path)) as db:
        claim = ai_briefing.claim_next_run(db, NOW, lookup, host.scope_provider)
        assert isinstance(claim, ai_ledger.BriefingClaim)
        assert claim.run_id == int(queued.body["id"]) and claim.triggered_by == key

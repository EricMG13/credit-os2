"""Focused coverage for the Admin Ops projection and exact-FIGI review."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import NoReturn

import pytest

from deploy_workflow.accounts.store import Account, StoreError
from deploy_workflow.http_base import Reply
from deploy_workflow.storage_core.analytics_proj import record_metric_event, summarize_operations
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.identity import (
    VerifiedInstrument,
    batch_approve_exact_figi,
    list_unmatched_candidates,
)
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend.coverage_engine.authz import Principal
from react_frontend.routes_admin_ops import (
    handle_admin_analytics_get,
    handle_admin_maintenance_status_get,
    handle_admin_match_batch_approve_post,
    handle_admin_match_queue_get,
)

_AT = "2026-12-22T09:00:00+00:00"
_FIGI = "BBG000BLNNH6"
_OTHER_FIGI = "BBG000BVPV84"
_INSTRUMENT = VerifiedInstrument("issuer-a", "bond", "senior_unsecured", "USD")


@pytest.fixture
def stores(tmp_path: Path) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
    shared = tmp_path / "shared"
    with (
        closing(open_shared_catalog(shared)) as catalog,
        closing(open_host_private(tmp_path / "host", shared_root=shared)) as private,
    ):
        catalog.executemany(
            "INSERT INTO issuers (issuer_id, canonical_name, updated_at) VALUES (?, ?, ?)",
            [("issuer-a", "A", _AT), ("issuer-b", "B", _AT)],
        )
        catalog.commit()
        yield catalog, private


def _candidate(
    db: sqlite3.Connection,
    *,
    figi: str | None = _FIGI,
    kind: str = "exact_figi",
    issuer: str = "issuer-a",
    state: str = "pending",
) -> int:
    cursor = db.execute(
        "INSERT INTO issuer_identity_candidates "
        "(raw_name, normalized_name, candidate_issuer_id, figi, match_kind, state, updated_at) "
        "VALUES ('Issuer', 'issuer', ?, ?, ?, ?, ?)",
        (issuer, figi, kind, state, _AT),
    )
    db.commit()
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def _principal(role: str = "admin", *, disabled: bool = False) -> Principal:
    account = Account(
        7, "test-admin", "Operator", "", None, None, role, datetime.fromisoformat(_AT), disabled
    )
    return Principal(account, "account")


def test_nearest_rank_turnaround(stores: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    _, private = stores
    for duration in reversed(range(20)):
        record_metric_event(
            private,
            event_kind="run",
            issuer_id=None,
            pathway="lite" if duration < 10 else "full",
            duration_ms=duration,
            status="completed",
            recorded_at=_AT,
        )
    assert summarize_operations(private)["turnaround"] == {
        "overall": {"count": 20, "p50_ms": 9, "p95_ms": 18},
        "by_pathway": {
            "lite": {"count": 10, "p50_ms": 4, "p95_ms": 9},
            "full": {"count": 10, "p50_ms": 14, "p95_ms": 19},
        },
    }
    private.execute("UPDATE adm_metrics_proj SET recorded_at = ? WHERE duration_ms = 0", (_AT,))
    cutoff = summarize_operations(private, since_iso="2026-12-22T10:00:00+01:00")
    assert cutoff["turnaround"]["overall"] == {"count": 20, "p50_ms": 9, "p95_ms": 18}
    assert summarize_operations(private, since_iso="2026-12-22T09:00:00.000001Z")["turnaround"] == {
        "overall": {"count": 0, "p50_ms": None, "p95_ms": None},
        "by_pathway": {},
    }
    assert private.execute("SELECT name FROM sqlite_schema WHERE type = 'view'").fetchall() == []


def test_operation_mix(stores: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    _, private = stores
    record = partial(record_metric_event, private, issuer_id="issuer-a")
    first = record(
        event_kind="run",
        pathway="lite",
        duration_ms=None,
        status="failed",
        trust_evidence="Sparse",
        trust_grounding="Weak",
        trust_readiness="Not Decidable",
        payload={"blank_proposal_cause": "insufficient_peers", "provider_cost_usd": "17.50"},
        recorded_at=_AT,
    )
    for kind, status, duration, payload in (
        ("run", "capped", None, {}),
        ("run", "rejected", None, {}),
        ("run", "interrupted", None, {}),
        ("module", "refused", 800, {}),
        ("note_created", "completed", 800, {}),
        ("publish", "completed", 800, {"human_model_agreement": "agrees"}),
    ):
        record(event_kind=kind, pathway=None, duration_ms=duration, status=status, payload=payload)
    result = summarize_operations(private)
    assert first == 1
    assert result["turnaround"]["overall"] == {"count": 0, "p50_ms": None, "p95_ms": None}
    assert result["failures_by_status"] == {
        "run": {"failed": 1, "capped": 1, "rejected": 1, "interrupted": 1},
        "module": {"refused": 1},
    }
    assert result["trust_mix"] == {
        "evidence": {"Sparse": 1},
        "grounding": {"Weak": 1},
        "readiness": {"Not Decidable": 1},
    }
    assert result["blank_proposal_causes"] == {"insufficient_peers": 1}
    assert result["research_note_adoption_count"] == 1
    assert result["human_model_agreement"] == {"agrees": 1, "differs": 0, "count": 1}
    assert "provider_cost_usd" not in json.dumps(result)


def test_exact_figi_only(stores: tuple[sqlite3.Connection, sqlite3.Connection]) -> None:
    catalog, private = stores
    fuzzy = _candidate(catalog, kind="name_candidate")
    unmatched = _candidate(catalog, figi=None, kind="unmatched")
    exact = _candidate(catalog)
    invalid = _candidate(catalog, figi=" " * 12)
    missing = _candidate(catalog, figi=_OTHER_FIGI)
    conflict = _candidate(catalog, issuer="issuer-b")
    _candidate(catalog, state="rejected")
    expected = [exact, invalid, missing, conflict, fuzzy, unmatched]
    assert [row["id"] for row in list_unmatched_candidates(catalog)] == expected
    result = batch_approve_exact_figi(
        catalog,
        private,
        [fuzzy, unmatched, exact, invalid, missing, conflict, exact],
        actor_id=7,
        reason="Verified against instrument record",
        now_iso=_AT,
        verified_instruments={_FIGI: _INSTRUMENT},
    )
    assert result == {
        "approved": [exact],
        "rejected": {
            fuzzy: "exact_figi_required",
            unmatched: "exact_figi_required",
            invalid: "exact_figi_required",
            missing: "instrument_metadata_required",
            conflict: "figi_conflict",
        },
    }
    assert catalog.execute(
        "SELECT figi, issuer_id, asset_class, seniority_bucket, currency FROM instrument_figi_map"
    ).fetchall() == [(_FIGI, "issuer-a", "bond", "senior_unsecured", "USD")]
    assert catalog.execute(
        "SELECT state, reviewed_by FROM issuer_identity_candidates WHERE id = ?", (exact,)
    ).fetchone() == ("approved", 7)
    audit = private.execute(
        "SELECT actor_id, action, target, after_json, reason, created_at FROM adm_audit_log"
    ).fetchall()
    assert len(audit) == 1
    actor, action, target, after, reason, at = audit[0]
    assert actor == 7
    assert action == "authorize_exact_figi"
    assert target == f"issuer_identity_candidates/{exact}"
    assert json.loads(after) == {"issuer_id": "issuer-a", "figi": _FIGI}
    assert (reason, at) == ("Verified against instrument record", _AT)


@pytest.mark.parametrize("fail_catalog", [False, True])
def test_commit_failure_leaves_binding_pending(
    stores: tuple[sqlite3.Connection, sqlite3.Connection], fail_catalog: bool
) -> None:
    catalog, private = stores
    exact = _candidate(catalog)
    approve = partial(
        batch_approve_exact_figi,
        catalog,
        private,
        [exact],
        actor_id=7,
        now_iso=_AT,
        verified_instruments={_FIGI: _INSTRUMENT},
    )

    def authorize(
        action: int, operation: str | None, arg: str | None, db: str | None, trigger: str | None
    ) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and operation == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    failing_store = catalog if fail_catalog else private
    failing_store.set_authorizer(authorize)
    with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
        approve(reason="Review")
    assert catalog.execute("SELECT figi FROM instrument_figi_map").fetchall() == []
    assert list_unmatched_candidates(catalog)[0]["id"] == exact
    assert private.execute("SELECT COUNT(*) FROM adm_audit_log").fetchone() == (int(fail_catalog),)
    failing_store.set_authorizer(None)
    assert approve(reason="Retry") == {"approved": [exact], "rejected": {}}


@pytest.mark.parametrize(
    ("principal", "error"),
    [
        (Principal(None, "preview"), "auth_required"),
        (Principal(None, "account"), "auth_required"),
        (Principal(_principal().account, "local_user"), "auth_required"),
        (Principal(_principal().account, "account", background=True), "auth_required"),
        (_principal(disabled=True), "auth_required"),
        (_principal("analyst"), "forbidden"),
        (_principal("reader"), "forbidden"),
    ],
)
def test_routes_refuse_before_reading(principal: Principal, error: str) -> None:
    def unreachable(*_: object) -> NoReturn:
        pytest.fail("Refused requests must not read data or parse a body.")

    for route in (
        partial(handle_admin_analytics_get, open_private=unreachable),
        partial(handle_admin_match_queue_get, open_catalog=unreachable),
        partial(
            handle_admin_match_batch_approve_post,
            read_json=unreachable,
            open_catalog=unreachable,
            open_private=unreachable,
        ),
        partial(handle_admin_maintenance_status_get, store_probes={"iq.db": unreachable}),
    ):
        with pytest.raises(Reply) as caught:
            route(principal)
        assert (caught.value.status, caught.value.body) == (403, {"error": error})


def test_admin_approval_route(tmp_path: Path) -> None:
    admin = _principal()
    shared = tmp_path / "shared"
    host = tmp_path / "host"
    write_catalog = partial(open_shared_catalog, shared)
    write_private = partial(open_host_private, host, shared_root=shared)
    read_catalog = partial(open_shared_catalog, shared, read_only=True)
    with closing(write_catalog()) as catalog:
        catalog.execute("INSERT INTO issuers VALUES ('issuer-a', 'A', NULL, NULL, ?)", (_AT,))
        exact = _candidate(catalog)
    approved = handle_admin_match_batch_approve_post(
        admin,
        lambda _: {"candidate_ids": [exact], "reason": "Confirmed instrument"},
        open_catalog=write_catalog,
        open_private=write_private,
        verified_instruments={_FIGI: _INSTRUMENT},
    )
    assert (approved.status, approved.body) == (200, {"approved": [exact], "rejected": {}})
    assert handle_admin_match_queue_get(admin, open_catalog=read_catalog).body == {"candidates": []}


@pytest.mark.parametrize(
    "body",
    [
        {"candidate_ids": [True], "reason": "Review"},
        {"candidate_ids": [1], "reason": " "},
        {"candidate_ids": [1], "reason": "Review", "verified_instruments": {}},
    ],
)
def test_approval_rejects_invalid_request(body: object) -> None:
    def unreachable() -> NoReturn:
        pytest.fail("Invalid approval opened a store.")

    with pytest.raises(Reply) as caught:
        handle_admin_match_batch_approve_post(
            _principal(), lambda _: body, open_catalog=unreachable, open_private=unreachable
        )
    assert (caught.value.status, caught.value.body) == (400, {"error": "invalid_figi_approval"})


@pytest.mark.parametrize("error_type", [sqlite3.DatabaseError, StoreError])
def test_health_summary_enumerates_all_nine_stores(error_type: type[Exception]) -> None:
    def unreadable() -> NoReturn:
        raise error_type("unreadable")

    reply = handle_admin_maintenance_status_get(
        _principal(), store_probes={"accounts.db": lambda: True, "iq.db": unreadable}
    )
    assert reply.status == 200
    assert reply.body == {
        "stores": {
            "accounts.db": "healthy",
            "watchlists.db": "not_configured",
            "screens.db": "not_configured",
            "iq.db": "unavailable",
            "host_private.db": "not_configured",
            "library.db": "not_configured",
            "market.sqlite": "not_configured",
            "signal.db": "not_configured",
            "shared_catalog.db": "not_configured",
        }
    }

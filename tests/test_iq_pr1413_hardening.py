"""Causal regression tests for PR #1413 backend hardening (H1, H2, M1, M2, M3, Lows)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_p2_13_evidence_tools import projected

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    event_serializer,
    evidence,
    holds,
    install,
    note_assembly,
    readiness,
    typed_results,
)
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.storage_core import external_authority
from deploy_workflow.storage_core.external_authority import Authority, issuer_grant_key
from deploy_workflow.storage_core.publications import DealEntitlementDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import _open_iq, iq_chat_v2, iq_selections, routes_notes
from react_frontend.iq_evidence_tools import EvidenceToolDeps, build_registry, list_runs

__all__ = ["projected"]

NOW = datetime(2026, 12, 27, tzinfo=UTC)
AUTHOR, READER = 17, 21
_DIGEST = "a" * 64
_CHAIN_ID = "1" * 32
_PLAN_KEY = "2" * 64


def _write_authority(path: Path, grants: list[dict[str, object]]) -> None:
    state = {
        "authority_revision": "fixture",
        "restore_generation": 0,
        "dated_at": NOW.isoformat(),
        "revoked_grants": grants,
    }
    path.write_text(json.dumps(state), encoding="utf-8")


def _open_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[sqlite3.Connection, sqlite3.Connection, Path]:
    accounts = tmp_path / "accounts"
    accounts.mkdir(parents=True, mode=0o700)
    _open_iq(accounts, Layout(tmp_path / "shared"), None)
    authority = tmp_path / "authority.json"
    _write_authority(authority, [])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    iq_db = install.connect(accounts / "iq.db")
    host_db = entitlements.open_host_private(tmp_path / "host")
    return iq_db, host_db, authority


def _seed_answer(
    db: sqlite3.Connection,
    *,
    pins: tuple[chat.Pin, ...] = (),
    body: str = "Retained analyst answer.",
    label: str = "public",
) -> tuple[str, int]:
    with write_transaction(db):
        session = chat.new_session(db, AUTHOR, holds.DEFAULT_MODEL, context_bytes=0, now=NOW)
        _, answer = chat.add_turn(
            db,
            session,
            text="Check issuer",
            pins=pins,
            raise_private=label == "private",
            now=NOW,
        )
        db.execute("UPDATE messages SET state='complete', body=? WHERE id=?", (body, answer.id))
    return session.id, answer.id


def _grant(host: sqlite3.Connection, issuer: str, user: int = AUTHOR) -> None:
    with host:
        entitlements.grant_entitlement(
            host, DealEntitlementDto(issuer, user, "private_read", None, NOW.isoformat())
        )


def _attach_chain_step(
    db: sqlite3.Connection,
    target: tuple[str, int],
    *,
    topic_key: str,
    members: dict[str, list[str]] | None = None,
    readiness_pins: dict[str, dict[str, object]] | None = None,
) -> None:
    sid, mid = target
    stamp = utc_text(NOW)
    with write_transaction(db):
        db.execute(
            "INSERT INTO iq_chains (id, session_id, owner_id, plan_key, mode, "
            "thesis_version_id, evidence_outcome, state, rev, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'auto', NULL, 'use_run', 'queued', 1, ?, ?)",
            (_CHAIN_ID, sid, AUTHOR, _PLAN_KEY, stamp, stamp),
        )
        db.execute(
            "INSERT INTO iq_chain_steps (chain_id, idx, skill_id, topic_key, depends_on, "
            "required_points, state, message_id, hold_id, cause) "
            "VALUES (?, 0, 'earnings-refresh', ?, '[]', '[]', 'queued', NULL, NULL, NULL)",
            (_CHAIN_ID, topic_key),
        )
        db.execute(
            "UPDATE iq_chain_steps SET state='running', message_id=? WHERE chain_id=? AND idx=0",
            (mid, _CHAIN_ID),
        )
        if members is not None:
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (f"chain_topic_members:{_CHAIN_ID}", json.dumps(members)),
            )
        if readiness_pins is not None:
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (f"chain_readiness_pins:{_CHAIN_ID}", json.dumps(readiness_pins)),
            )


def test_m1_case_normalization_in_authority_and_selections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert issuer_grant_key("name:Acme Corp") == "name:acme corp"
    assert issuer_grant_key("NAME:Acme Corp") == "name:acme corp"
    assert issuer_grant_key("ID:ACME") == "acme"

    authority = tmp_path / "authority.json"
    _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "ID:ACME"}])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    auth = external_authority.read_authority(clock=lambda: NOW, outside=(tmp_path / "inside",))
    assert (AUTHOR, "acme") in auth.revoked_grants
    assert (AUTHOR, "ACME") in auth.revoked_grants
    assert auth.revoked_issuers(AUTHOR) == {"acme"}

    class _Query:
        def query(self, _principal: Any, _spec: Any) -> dict[str, Any]:
            row = {"key": "r1", "issuerKey": "id:ACME", "runFolder": "R1"}
            return {"data": {"rows": [row], "totalCount": 1}, "snapshotRevision": "s1"}

    proj: Any = SimpleNamespace(actor=AUTHOR, auth=auth)
    screen = {
        "id": "a" * 32,
        "name": "Screen",
        "scope": {"kind": "all"},
        "recommendationReference": None,
        "sort": [],
        "filter": {"op": "and", "children": []},
        "period": {"mode": "latest"},
        "subView": "issuers",
        "columns": [],
    }
    view, _ = iq_selections._project_view(proj, None, _Query(), screen, ("tok", "independent"))
    assert view["rowOrder"] == [] and view["rowRevisions"] == {}

    saved_view = {
        "originatingRoute": "/coverage",
        "screenId": screen["id"],
        "screenRevision": "tok",
        "viewLabel": "Screen",
        "filters": [],
        "labels": [],
        "sort": [],
        "columns": [],
        "rowOrder": ["r1"],
        "rowRevisions": {"r1": ["id:ACME", None, "rev1"]},
    }
    saved = {
        "view": "v1",
        "returnView": saved_view,
        "members": [],
        "sourceKind": "selection",
    }
    monkeypatch.setattr(iq_selections, "_saved_view", lambda *_a: (dict(saved_view), "independent"))
    refreshed = iq_selections._current_view(proj, SimpleNamespace(), saved)
    assert refreshed.projection is not None
    assert refreshed.projection["rowOrder"] == []

    proj.store = SimpleNamespace(
        purge=lambda: None,
        _read=lambda *_a: (saved, None),
        _display=lambda *_a: None,
    )
    monkeypatch.setattr(iq_selections, "_current_view", lambda *_a: refreshed)
    monkeypatch.setattr(iq_selections, "iq_workspace_flags", lambda *_a: (True, True, True))
    monkeypatch.setattr(iq_selections, "_ref", lambda value: value)
    returned = iq_selections._selection(
        proj, SimpleNamespace(), "return", {"selectionRef": "x" * 43}
    )
    assert returned["returnView"]["rowOrder"] == []


def test_h1_keep_blocks_revoked_public_pin_and_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_db, host_db, authority = _open_stores(tmp_path, monkeypatch)
    with closing(iq_db), closing(host_db):
        pin = chat.Pin("id:ACME", "RUN-1", _DIGEST, "public")
        sid, mid = _seed_answer(iq_db, pins=(pin,), label="public")
        req = note_assembly.KeepAnswer(sid, mid, mnpi_label="public")
        op = note_assembly.Operation(AUTHOR, "OP-PUB-1", NOW)
        replayed, receipt = note_assembly.keep_answer(iq_db, host_db, op, req)
        assert not replayed and receipt["note"]["mnpi_label"] == "public"

        _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "id:acme"}])
        with pytest.raises(note_assembly.NotFound, match="source answer not found"):
            note_assembly.keep_answer(iq_db, host_db, op, req)
        with pytest.raises(note_assembly.NotFound, match="source answer not found"):
            note_assembly.keep_answer(
                iq_db, host_db, note_assembly.Operation(AUTHOR, "OP-PUB-2", NOW), req
            )


def test_h1_keep_blocks_mixed_case_private_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_db, host_db, authority = _open_stores(tmp_path, monkeypatch)
    with closing(iq_db), closing(host_db):
        _grant(host_db, "ACME")
        pin = chat.Pin("id:ACME", "RUN-1", _DIGEST, "private")
        sid, mid = _seed_answer(iq_db, pins=(pin,), label="private")
        _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "id:acme"}])
        req = note_assembly.KeepAnswer(sid, mid)
        with pytest.raises(note_assembly.NotFound):
            note_assembly.keep_answer(
                iq_db, host_db, note_assembly.Operation(AUTHOR, "OP-PRIV-1", NOW), req
            )


def test_h1_keep_blocks_revoked_chain_and_typed_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_db, host_db, authority = _open_stores(tmp_path, monkeypatch)
    with closing(iq_db), closing(host_db):
        sid, mid = _seed_answer(iq_db)
        _attach_chain_step(
            iq_db,
            (sid, mid),
            topic_key="watchlist:w1",
            members={"watchlist:w1": ["id:ACME"]},
        )
        _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "acme"}])
        with pytest.raises(note_assembly.NotFound, match="source answer not found"):
            note_assembly.keep_answer(
                iq_db,
                host_db,
                note_assembly.Operation(AUTHOR, "OP-CHAIN", NOW),
                note_assembly.KeepAnswer(sid, mid),
            )

    tmp_tr = tmp_path / "tr"
    iq_db2, host_db2, authority2 = _open_stores(tmp_tr, monkeypatch)
    with closing(iq_db2), closing(host_db2):
        sid2, mid2 = _seed_answer(iq_db2)
        with write_transaction(iq_db2):
            typed_results.record_result(
                iq_db2,
                typed_results.ResultInput(
                    sid2,
                    "analysis",
                    {"body": "x"},
                    [{"issuerKey": "id:BETA"}],
                    message_id=mid2,
                ),
                edges=[],
                now=NOW,
            )
        _write_authority(authority2, [{"actor_id": AUTHOR, "issuer_id": "beta"}])
        with pytest.raises(note_assembly.NotFound, match="source answer not found"):
            note_assembly.keep_answer(
                iq_db2,
                host_db2,
                note_assembly.Operation(AUTHOR, "OP-TR", NOW),
                note_assembly.KeepAnswer(sid2, mid2),
            )


def test_h1_keep_readers_normalizes_mixed_case_revocation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_db, host_db, _ = _open_stores(tmp_path, monkeypatch)
    with closing(iq_db), closing(host_db):
        _grant(host_db, "ACME", AUTHOR)
        _grant(host_db, "ACME", READER)
        _, receipt = note_assembly.start_bound_note(
            iq_db,
            note_assembly.Operation(AUTHOR, "OP-NOTE", NOW),
            note_assembly.BoundNote(0, title="N", issuer_id="ACME"),
        )
        note_id = int(receipt["note"]["id"])
        stores = routes_notes.NoteStores(iq_db, host_db)
        revoked = Authority("r1", 0, NOW, frozenset({(READER, "id:acme")}))
        other = Authority("r1", 0, NOW, frozenset({(READER, "id:other")}))
        assert not routes_notes._keep_readers(stores, note_id, frozenset({"ACME"}), revoked)
        assert routes_notes._keep_readers(stores, note_id, frozenset({"ACME"}), other)


@pytest.mark.parametrize("fact_count", [1])
def test_h2_and_m3_evidence_tools_revocation_fail_closed_and_null_sort(
    projected: EvidenceToolDeps, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = ToolContext(7, "1" * 32, "private", ())
    authority = tmp_path / "ext-authority.json"
    _write_authority(authority, [{"actor_id": 7, "issuer_id": "id:ISSUER"}])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    deps = replace(projected, authority_outside=(projected.layout.root,))
    _, facts, listing, search = (tool.run for tool in build_registry(deps).tools())

    assert json.loads(listing({}, ctx).text)["runs"] == []
    assert json.loads(facts({"run_folder": "case"}, ctx).text)["facts"] == []
    assert json.loads(search({"query": "Debt"}, ctx).text)["passages"] == []

    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(tmp_path / "missing.json"))
    assert listing({}, ctx).text == list_runs.UNAVAILABLE
    assert facts({"run_folder": "case"}, ctx).text == list_runs.UNAVAILABLE
    assert search({"query": "Debt"}, ctx).text == list_runs.UNAVAILABLE

    inside = projected.layout.root / "inside-authority.json"
    _write_authority(inside, [])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(inside))
    assert facts({"run_folder": "case"}, ctx).text == list_runs.UNAVAILABLE

    _write_authority(authority, [])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    seal = next((projected.layout.runs / "case").glob("delivery-*.json"))
    digest = seal.stem.removeprefix("delivery-")
    assert deps.shared_catalog_dir is not None
    with closing(open_shared_catalog(deps.shared_catalog_dir)) as db, db:
        db.executemany(
            "INSERT INTO public_lib_facts (issuer_id, run_folder, run_digest, module, "
            "metric_key, period, value_exact, lifecycle, source_locator, updated_at) "
            "VALUES ('issuer', 'case', ?, 'CP-2', 'note_flag', 'FY26', NULL, "
            "'published', 'p1', 'now')",
            [(digest,), (digest,)],
        )
    rows = json.loads(facts({"run_folder": "case"}, ctx).text)["facts"]
    null_rows = [row for row in rows if row["metric_key"] == "note_flag"]
    assert len(null_rows) == 2 and all(row["value_exact"] is None for row in null_rows)

    other_pin = ToolContext(
        7, "1" * 32, "public", (chat.Pin("id:other", "OTHER", _DIGEST, "public"),)
    )
    assert json.loads(facts({"run_folder": "case"}, other_pin).text)["facts"] == []


def test_m2_auto_advance_catches_fallback_sqlite_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls = 0

    def fail_write(*_args: Any) -> Any:
        nonlocal calls
        calls += 1
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(iq_chat_v2, "_auto_target", lambda *_a: (SimpleNamespace(), 0, "m"))
    monkeypatch.setattr(iq_chat_v2, "_check_auto_seat", lambda *_a: 1)
    monkeypatch.setattr(iq_chat_v2, "_auto_write", fail_write)

    with caplog.at_level("ERROR"):
        result = asyncio.run(iq_chat_v2.auto_advance_after_step(SimpleNamespace(), "s", 1))
    assert result is None and calls == 2
    assert "IQ Auto advancement fallback write failed" in caplog.text


def test_event_serializer_withholds_chain_binding_and_corrupt_meta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_db, host_db, _ = _open_stores(tmp_path, monkeypatch)
    with closing(iq_db), closing(host_db):
        sid, mid = _seed_answer(iq_db)
        _attach_chain_step(
            iq_db,
            (sid, mid),
            topic_key="watchlist:w1",
            members={"watchlist:w1": ["id:secret"]},
        )
        view = event_serializer.session_entitlement_view(
            iq_db, sid, entitled_issuers=frozenset({"id:allowed"}), include_results=False
        )
        assert mid in view.withheld_assistant_ids

        with write_transaction(iq_db):
            iq_db.execute(
                "UPDATE meta SET value=? WHERE key=?",
                ("{not-json", f"chain_topic_members:{_CHAIN_ID}"),
            )
        corrupt = event_serializer.session_entitlement_view(
            iq_db, sid, entitled_issuers=frozenset({"id:allowed"}), include_results=False
        )
        assert mid in corrupt.withheld_assistant_ids


def test_readiness_check_issuance_converts_instruments_to_tuple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[object] = []
    real_check = evidence.check_evidence

    def spy_check(
        query: evidence.EvidenceQuery,
        run: evidence.EvidenceRun | None,
        files: Any,
    ) -> evidence.EvidenceResult:
        if run is not None:
            captured.append(run.instruments)
        return real_check(query, run, files)

    monkeypatch.setattr(evidence, "check_evidence", spy_check)
    run = evidence.EvidenceRun("P1", _DIGEST, "2026-09-30", "FY25", ("TLB", "SSN"), "DOC", "public")
    query = evidence.EvidenceQuery(None, "FY25", "TLB", "DOC", "2026-09-30")
    result = real_check(query, run, ())
    snapshot = readiness._snapshot(run, ())
    assert isinstance(snapshot["instruments"], list)
    query_map = dict.fromkeys(readiness.QUERY_FIELDS) | {
        "period": "FY25",
        "instrument": "TLB",
        "termsVersion": "DOC",
        "eventDate": "2026-09-30",
    }
    receipt = {
        "runFolder": "P1",
        "runDigest": _DIGEST,
        "query": query_map,
        "outcome": result.outcome,
        "dimensions": result.dimensions,
        "gaps": [{"field": g.field, "reason": g.reason} for g in result.gaps],
    }
    readiness._check_issuance(receipt, snapshot)
    assert captured == [("TLB", "SSN")] and isinstance(captured[0], tuple)

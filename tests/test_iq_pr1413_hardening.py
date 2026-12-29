"""Causal regression tests for PR #1413 backend hardening (H1, H2, M1, M2, M3, Lows)."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from test_p2_13_evidence_tools import projected

from deploy_workflow import http_base
from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chains,
    chat,
    event_serializer,
    evidence,
    holds,
    inputs,
    install,
    note_assembly,
    readiness,
    typed_results,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.storage_core import external_authority
from deploy_workflow.storage_core.external_authority import Authority, issuer_grant_key
from deploy_workflow.storage_core.publications import DealEntitlementDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import _open_iq, iq_chat, iq_chat_v2, iq_selections, iq_tools_s2, routes_notes
from react_frontend import iq as iq_routes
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


@contextmanager
def _open_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection, Path]]:
    accounts = tmp_path / "accounts"
    accounts.mkdir(parents=True, mode=0o700)
    _open_iq(accounts, Layout(tmp_path / "shared"), None)
    authority = tmp_path / "authority.json"
    _write_authority(authority, [])
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    with (
        install.connect(accounts / "iq.db") as iq_db,
        closing(entitlements.open_host_private(tmp_path / "host")) as host_db,
    ):
        yield iq_db, host_db, authority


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
    current_view = dict(saved_view, rowOrder=[], rowRevisions={})
    monkeypatch.setattr(iq_selections, "_saved_view", lambda *_a: (current_view, "independent"))
    refreshed = iq_selections._current_view(proj, SimpleNamespace(), saved)
    assert refreshed.revision == saved["view"]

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
    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, authority):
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
    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, authority):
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
    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, authority):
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
    with _open_stores(tmp_tr, monkeypatch) as (iq_db2, host_db2, authority2):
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
    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, _):
        _grant(host_db, "ACME", AUTHOR)
        _grant(host_db, "ACME", READER)
        _, receipt = note_assembly.start_bound_note(
            iq_db,
            note_assembly.Operation(AUTHOR, "OP-NOTE", NOW),
            note_assembly.BoundNote(0, title="N", issuer_id="ACME"),
            host_db=host_db,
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

    monkeypatch.setattr(
        iq_chat_v2, "_auto_target", lambda *_a: (SimpleNamespace(owner_id=1), 0, "m")
    )
    monkeypatch.setattr(iq_chat_v2, "_check_auto_seat", lambda *_a: 1)
    monkeypatch.setattr(iq_chat_v2, "_auto_write", fail_write)

    with caplog.at_level("ERROR"):
        result = asyncio.run(iq_chat_v2.auto_advance_after_step(SimpleNamespace(), "s", 1))
    assert result is None and calls == 2
    assert "IQ Auto advancement fallback write failed" in caplog.text


def test_event_serializer_withholds_chain_binding_and_corrupt_meta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _open_stores(tmp_path, monkeypatch) as (iq_db, _host_db, _):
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
    query = evidence.EvidenceQuery("", "FY25", "TLB", "DOC", "2026-09-30")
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


def test_m1_keep_blocks_revoked_name_alias(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail_runs() -> tuple[inputs.RunRef, ...]:
        raise OSError("library unavailable")

    def _none_runs() -> Any:
        return None

    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, authority):
        pin = chat.Pin("name:Acme Corp", "RUN-1", _DIGEST, "public")
        upper_pin = chat.Pin("NAME:Acme Corp", "RUN-1", _DIGEST, "public")
        sid, mid = _seed_answer(iq_db, pins=(pin,), label="public")
        upper_sid, upper_mid = _seed_answer(iq_db, pins=(upper_pin,), label="public")
        _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "id:acme"}])
        run = inputs.RunRef(
            "RUN-1", "acme", "Acme Corp", "2026-09-30", None, _DIGEST, "public", "public"
        )
        other_run = inputs.RunRef(
            "RUN-2", "other", "Other Corp", "2026-09-30", None, _DIGEST, "public", "public"
        )
        req = note_assembly.KeepAnswer(sid, mid, mnpi_label="public")
        upper_req = note_assembly.KeepAnswer(upper_sid, upper_mid, mnpi_label="public")

        for idx, (target_req, policy) in enumerate(
            [
                (req, note_assembly.AccessPolicy(admitted_runs=lambda: (run,))),
                (upper_req, note_assembly.AccessPolicy(admitted_runs=lambda: (run,))),
                (req, note_assembly.AccessPolicy()),
                (req, note_assembly.AccessPolicy(admitted_runs=_fail_runs)),
                (req, note_assembly.AccessPolicy(admitted_runs=_none_runs)),
            ],
            start=1,
        ):
            with pytest.raises(note_assembly.NotFound, match="source answer not found"):
                note_assembly.keep_answer(
                    iq_db,
                    host_db,
                    note_assembly.Operation(AUTHOR, f"OP-NAME-{idx}", NOW),
                    target_req,
                    policy=policy,
                )

        replayed, receipt = note_assembly.keep_answer(
            iq_db,
            host_db,
            note_assembly.Operation(AUTHOR, "OP-NAME-OK", NOW),
            req,
            policy=note_assembly.AccessPolicy(admitted_runs=lambda: (other_run,)),
        )
        assert not replayed and receipt["note"]["mnpi_label"] == "public"


def test_m1_case_insensitive_topic_prefixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _open_stores(tmp_path, monkeypatch) as (iq_db, _, _):
        sid, mid = _seed_answer(iq_db)
        _attach_chain_step(iq_db, (sid, mid), topic_key="NAME:Acme Corp")
        assert note_assembly._message_chain_issuers(iq_db, sid, mid) == {"NAME:Acme Corp"}
        view = event_serializer.session_entitlement_view(
            iq_db, sid, entitled_issuers=frozenset({"id:allowed"}), include_results=False
        )
        assert mid in view.withheld_assistant_ids


def test_evidence_ref_resolves_public_run_without_pins(tmp_path: Path) -> None:
    run = inputs.RunRef(
        "RUN-1", "acme", "Acme Corp", "2026-09-30", None, _DIGEST, "public", "public"
    )
    assert callable(routes_notes.handle_evidence_check_post)
    assert routes_notes._evidence_ref((run,), "id:acme", AUTHOR, Layout(tmp_path), None) == run
    assert iq_tools_s2._resolve_ref((run,), "id:acme", include_private=False) == run


class _JsonHandler:
    command = "POST"

    def __init__(self, account: Account, body: bytes) -> None:
        self.account = account
        self._body = body

    def sized_body(self, limit: int) -> bytes:
        assert len(self._body) <= limit
        return self._body


def _seed_ready_library(layout: Layout, specs: tuple[tuple[str, str, str], ...]) -> None:
    library_dir = layout.engine / "library"
    library_dir.mkdir(parents=True, exist_ok=True)
    writes = [
        library_store.RunWrite(
            row=library_store.RunRow(
                folder=folder,
                run_key=f"{issuer_id}:{folder}",
                issuer_key=f"id:{issuer_id}",
                issuer_id=issuer_id,
                issuer_name=issuer_name,
                recorded_name=issuer_name,
                as_of="2026-09-30",
                case_kind="public",
                published_at=NOW.isoformat(),
                publication_verified=1,
                latest=1,
                delivery_sha256=_DIGEST,
                workflow_sha256=_DIGEST,
                completion_sha256=_DIGEST,
                run_fingerprint_sha256=_DIGEST,
                catalogue_json="{}",
                run_summary_json="{}",
                not_assessable_json="[]",
                delivered_with_gaps_json="[]",
                updated_at=NOW.isoformat(),
            ),
            payload={"run": {"folder": folder, "issuerName": issuer_name}},
        )
        for folder, issuer_id, issuer_name in specs
    ]
    with closing(library_store.open_db(library_dir, create=True)) as db:
        library_store.rebuild_atomic(db, runs=writes, meta_updates={})


@pytest.mark.parametrize("state", ["absent", "unreadable", "blocked"])
def test_h1_keep_route_fails_closed_when_library_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    with _open_stores(tmp_path, monkeypatch) as (iq_db, host_db, authority):
        layout = Layout(tmp_path / "shared")
        if state == "unreadable":
            lib_dir = layout.engine / "library"
            lib_dir.mkdir(parents=True, exist_ok=True)
            library_store.db_path(lib_dir).write_bytes(b"not-sqlite")
        elif state == "blocked":
            library_store.open_db(layout.engine / "library", create=True).close()
            layout.state.write_text("not-a-dir", encoding="utf-8")
        assert iq_routes._library(layout).status == state

        _write_authority(authority, [{"actor_id": AUTHOR, "issuer_id": "id:acme"}])
        with host_db:
            host_db.execute(
                "INSERT INTO adm_settings VALUES ('iq_note_writes_enabled', 'true', NULL, ?)",
                (NOW.isoformat(),),
            )
        actor = Account(
            id=AUTHOR,
            identity_key="local:author",
            display_name="Author",
            email="author@example.com",
            given_name=None,
            family_name=None,
            profile_type="admin",
            created_at=NOW,
            disabled=False,
        )
        stores = routes_notes.NoteStores(iq_db, host_db)
        accounts = tmp_path / "accounts"
        deps = iq_routes.Deps(iq_store.Store(accounts), layout, accounts, None)
        routes: Any = SimpleNamespace(iq=deps, iq_chat=None)

        for idx, issuer_key in enumerate(("name:Acme Corp", "NAME:Acme Corp"), start=1):
            pin = chat.Pin(issuer_key, "RUN-1", _DIGEST, "public")
            sid, mid = _seed_answer(iq_db, pins=(pin,), label="public")
            payload: dict[str, object] = {
                "operation_id": f"OP-LIB-{idx}",
                "source_session_id": sid,
                "source_message_id": mid,
                "mnpi_label": "public",
            }
            with pytest.raises(external_authority.AuthorityUnavailableError):
                routes_notes.handle_notes_keep_post(actor, stores, deps, payload)

            handler: Any = _JsonHandler(actor, json.dumps(payload).encode("utf-8"))
            with pytest.raises(http_base.Reply) as exc_info:
                routes_notes._assembly_route(handler, routes_notes._KEEP, stores, routes, None)
            assert exc_info.value.status == 409
            assert exc_info.value.body == {"error": "library_unavailable"}

        assert iq_db.execute("SELECT COUNT(*) FROM research_notes").fetchone()[0] == 0
        assert iq_db.execute("SELECT COUNT(*) FROM note_operations").fetchone()[0] == 0


def test_h2_issuer_entitlements_blocks_uppercase_name_alias_and_mentions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entitled = iq_chat._IssuerEntitlements(
        frozenset({"acme", "other"}),
        frozenset({"other"}),
        frozenset({"acme"}),
        {"acme corp": {"acme"}, "other corp": {"other"}},
    )
    assert "name:Acme Corp" not in entitled
    assert "NAME:Acme Corp" not in entitled
    assert "Name:Acme Corp" not in entitled
    assert "ID:ACME" not in entitled
    assert "name:Other Corp" in entitled

    with _open_stores(tmp_path, monkeypatch) as (iq_db, _host_db, _):
        pin = chat.Pin("NAME:Acme Corp", "RUN-1", _DIGEST, "public")
        sid, mid = _seed_answer(iq_db, pins=(pin,), label="public")
        with write_transaction(iq_db):
            rid = typed_results.record_result(
                iq_db,
                typed_results.ResultInput(
                    sid,
                    "analysis",
                    {"body": "x"},
                    [{"issuerKey": "NAME:Acme Corp"}],
                    message_id=None,
                ),
                edges=[],
                now=NOW,
            )
        view = event_serializer.session_entitlement_view(iq_db, sid, entitled_issuers=entitled)
        assert mid in view.withheld_assistant_ids
        assert rid in view.withheld_result_ids

    layout = Layout(tmp_path / "shared")
    _seed_ready_library(
        layout,
        (("RUN-A", "iss-1", "Acme Corp"), ("RUN-O", "other", "Other Corp")),
    )
    assert iq_routes._library(layout).status == "ready"
    deps: Any = SimpleNamespace(tools=SimpleNamespace(layout=layout))
    assert iq_chat._mentions_revoked_issuer(deps, {"ID:ISS-1"}, "Check ISS-1")
    assert iq_chat._mentions_revoked_issuer(deps, {"ID:ISS-1"}, "Check Acme Corp")
    assert iq_chat._mentions_revoked_issuer(deps, {"NAME:Acme Corp"}, "Check Acme Corp")
    assert not iq_chat._mentions_revoked_issuer(deps, {"ID:ISS-1"}, "Check Other Corp")
    assert not iq_chat._mentions_revoked_issuer(deps, {"id:"}, "Check Other Corp.")


def test_m3_chain_visible_and_step_sources_case_insensitive_prefixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entitled = iq_chat._IssuerEntitlements(
        frozenset({"acme", "other"}),
        frozenset({"other"}),
        frozenset({"acme"}),
        {"acme corp": {"acme"}, "other corp": {"other"}},
    )
    with _open_stores(tmp_path, monkeypatch) as (iq_db, _host_db, _):
        with write_transaction(iq_db):
            session = chat.new_session(iq_db, AUTHOR, holds.DEFAULT_MODEL, context_bytes=0, now=NOW)
        stamp = utc_text(NOW)
        cases = (
            ("3" * 32, "ID:acme", None, False),
            ("4" * 32, "NAME:Acme Corp", None, False),
            ("5" * 32, "id:other", None, True),
            ("6" * 32, "watchlist:w1", json.dumps({"watchlist:w1": ["id:acme"]}), False),
            ("7" * 32, "watchlist:w1", "{bad", False),
        )
        with write_transaction(iq_db):
            for idx, (cid, topic_key, raw_members, _) in enumerate(cases):
                iq_db.execute(
                    "INSERT INTO iq_chains (id, session_id, owner_id, plan_key, mode, "
                    "thesis_version_id, evidence_outcome, state, rev, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, 'auto', NULL, 'use_run', 'queued', 1, ?, ?)",
                    (cid, session.id, AUTHOR, f"{idx:064x}", stamp, stamp),
                )
                iq_db.execute(
                    "INSERT INTO iq_chain_steps (chain_id, idx, skill_id, topic_key, "
                    "depends_on, required_points, state, message_id, hold_id, cause) "
                    "VALUES (?, 0, 'earnings-refresh', ?, '[]', '[]', 'queued', NULL, "
                    "NULL, NULL)",
                    (cid, topic_key),
                )
                if raw_members is not None:
                    iq_db.execute(
                        "INSERT INTO meta (key, value) VALUES (?, ?)",
                        (f"chain_topic_members:{cid}", raw_members),
                    )

        for cid, topic_key, _, expected_visible in cases:
            ch = chains._load_chain(iq_db, cid)
            assert iq_chat_v2._chain_visible(iq_db, ch, entitled) is expected_visible
            if topic_key in ("NAME:Acme Corp", "ID:acme"):
                sources = chains._step_sources(iq_db, ch, ch.steps[0], ())
                assert topic_key in sources

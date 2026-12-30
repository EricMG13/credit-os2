"""Frozen EX-20A-13 through EX-20A-15 receipts and capability checks."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from test_iq_chat_http_wiring import Case
from test_iq_chat_v2_http import NOW, P, Q, _j, _new, _poll
from test_iq_cr1_http_hardening import _seed_reverse_mixed

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.iq import chat, chat_store, files, gates, topic_keys, web_search
from deploy_workflow.storage_core import host_private
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat_v2, iq_topics

pytest_plugins = ["test_iq_chat_v2_http"]


@pytest.fixture(autouse=True)
def no_external_calls(monkeypatch: pytest.MonkeyPatch) -> Any:
    submit = Mock(side_effect=AssertionError("Unexpected CP-OS submission"))
    search = Mock(side_effect=AssertionError("Unexpected external web search"))
    monkeypatch.setattr(Scheduler, "submit", submit)
    monkeypatch.setattr(web_search, "engine", search)
    yield
    cp_os_submissions, external_web_searches = submit.call_count, search.call_count
    assert cp_os_submissions == 0 and external_web_searches == 0


def _check(c: Case, s: str, key: str, *, who: str = "admin", **query: str) -> dict[str, Any]:
    return _j(c, f"POST {s}/evidence-check", {"issuerKey": key, **query}, who=who)


def _request(skill: str = "covenants", *topics: str) -> dict[str, Any]:
    return {"skills": [skill], "topics": list(topics) or [P], "mode": "guided"}


def _attach(c: Case, sid: str, rev: int, mark: chat.Label) -> None:
    options = {
        "rev": rev,
        "name": "earnings.txt",
        "data": b"Earnings materials.",
        "mark": mark,
        "replaces": None,
        "accept_private": True,
        "now": NOW,
    }
    files.attach(chat_store.ChatStore(c.folder), c.folder, sid, **options)


def _update_run(c: Case, folder: str, digest: str, **metadata: Any) -> None:
    with closing(library_store.open_db(c.layout.engine / "library")) as db, db:
        payload = library_store.get_run_payload(db, folder)
        assert payload is not None
        payload["run"].update(metadata)
        db.execute(
            "UPDATE run_payloads SET payload_zlib=? WHERE folder=?",
            (library_store._pack(payload), folder),
        )
        db.execute("UPDATE runs SET delivery_sha256=? WHERE folder=?", (digest, folder))


def _pin(c: Case, sid: str, folder: str, digest: str) -> None:
    with chat_store.ChatStore(c.folder).write() as db:
        pins = [chat.Pin(P, folder, digest, "public")]
        _, answer = chat.add_turn(
            db,
            chat.session(db, sid),
            text=f"Pin {folder}.",
            pins=pins,
            raise_private=False,
            now=NOW,
        )
        db.execute("UPDATE messages SET state='complete' WHERE id=?", (answer.id,))


def _pinned(c: Case, terms: str) -> str:
    terms_doc = {"terms_version": terms, "period": "2026Q3", "instruments": ["TL-B"]}
    event = {"scope": "instrument", "event_id": "FY26Q3", "event_date": "2025-06-30"}
    _update_run(c, "P1", "1" * 64, **terms_doc, **event)
    _update_run(c, "P2", "0" * 64, terms_version="DOC-LATEST")
    sid, _ = _new(c)
    _pin(c, sid, "P1", "1" * 64)
    return f"/sessions/{sid}"


@pytest.mark.parametrize("leaf", ["chains", "chains/plan"])
def test_ex_20a_13_only_host_receipts(v2_service: Any, leaf: str) -> None:
    c = v2_service()
    s, other = (f"/sessions/{_new(c)[0]}" for _ in range(2))
    second_owner = _j(c, "POST /sessions", {}, 201, who="admin2")["id"]
    req, endpoint = _request(), f"POST {s}/{leaf}"
    for extra in ({}, {"evidenceOutcome": "use_run"}):
        assert _j(c, endpoint, req | extra, 409)["error"] == "readiness_required"
    for rid in (
        "f" * 32,
        _check(c, other, P)["readinessReceiptId"],
        _check(c, f"/sessions/{second_owner}", P, who="admin2")["readinessReceiptId"],
        _check(c, s, Q)["readinessReceiptId"],
    ):
        invalid = _j(c, endpoint, req | {"readinessReceiptId": rid}, 409)
        assert invalid["error"] == "readiness_invalid"
    assert _j(c, f"GET {s}/chains")["chains"] == []


@pytest.mark.parametrize(
    ("checked", "asked", "changed", "error"),
    [
        ({"termsVersion": "DOC-X1"}, {"termsVersion": "DOC-X1"}, False, "readiness_terms_gap"),
        ({}, {}, False, "readiness_terms_gap"),
        ({"period": "2026Q3"}, {"period": "2026Q4"}, False, "readiness_dimension_mismatch"),
        ({"termsVersion": "DOC-P1"}, {"termsVersion": "DOC-P1"}, True, "readiness_stale"),
    ],
    ids=["wrong-terms", "missing-terms", "wrong-period", "stale-digest"],
)
def test_ex_20a_14_pinned_gaps_and_staleness(
    v2_service: Any, checked: dict[str, str], asked: dict[str, str], changed: bool, error: str
) -> None:
    c = v2_service()
    s = _pinned(c, "DOC-P1")
    receipt = _check(c, s, P, **checked)
    assert (receipt["runFolder"], receipt["runDigest"]) == ("P1", "1" * 64)
    if changed:
        _update_run(c, "P1", "2" * 64)
    skill = "earnings-refresh" if "period" in asked else "covenants"
    body = (
        _request(skill)
        | asked
        | {"readinessReceiptId": receipt["readinessReceiptId"], "evidenceOutcome": "use_run"}
    )
    refused = _j(c, f"POST {s}/chains", body, 409)
    assert refused["error"] == error
    if checked.get("termsVersion") == "DOC-X1":
        assert "DOC-P1" in refused["message"] and "DOC-X1" in refused["message"]
    assert _j(c, f"GET {s}/chains")["chains"] == []


def test_ex_20a_15a_verified_terms_and_canonical_query(v2_service: Any) -> None:
    c = v2_service()
    s = _pinned(c, "DOC-X1")
    terms = {
        "terms_version": "DOC-X1",
        "scope": "instrument",
        "instrument": "TL-B",
        "period": "2026Q3",
    }
    event = {"event": "Earnings", "event_id": "FY26Q3", "event_date": "2025-06-30"}
    ev = _check(c, s, P, **terms, **event)
    assert set(ev["dimensions"].values()) == {"verified"}
    canonical = {
        "issuerKey": P,
        "termsVersion": "DOC-X1",
        "eventId": "FY26Q3",
        "eventDate": "2025-06-30",
    }
    assert ev["query"] == dict(
        canonical, scope="instrument", instrument="TL-B", period="2026Q3", event="Earnings"
    )
    rid = ev["readinessReceiptId"]
    with chat_store.ChatStore(c.folder).read() as db:
        stored = db.execute("SELECT value FROM meta WHERE key=?", ("readiness_receipt:" + rid,))
        persisted = json.loads(stored.fetchone()[0])
    assert datetime.fromisoformat(persisted.pop("issuedAt")).tzinfo
    basis = {"runFolder": "P1", "runDigest": "1" * 64, "outcome": "use_run", "gaps": []}
    identity = {
        "receiptId": rid,
        "sessionId": s.rsplit("/", 1)[-1],
        "ownerId": c.sessions["admin"][0].id,
    }
    assert persisted == dict(
        basis, **identity, issuerKey=P, query=ev["query"], dimensions=ev["dimensions"]
    )
    req = _request() | {
        "termsVersion": "DOC-X1",
        "event": "Earnings",
        "readinessReceiptId": rid,
        "evidenceOutcome": "draft_run",
    }
    assert _j(c, f"POST {s}/chains/plan", req)["evidenceOutcome"] == "use_run"
    assert _j(c, f"POST {s}/chains", req, 201)["evidenceOutcome"] == "use_run"


def test_ex_20a_15b_multi_issuer_uses_worst_receipt(v2_service: Any) -> None:
    c = v2_service()
    sid, rev = _new(c)
    s = f"/sessions/{sid}"
    _attach(c, sid, rev, "private")
    first, second = _check(c, s, P), _check(c, s, Q, period="2026Q4")
    assert (first["outcome"], second["outcome"]) == ("use_run", "use_run_with_gap")
    receipts = {P: first["readinessReceiptId"], Q: second["readinessReceiptId"]}
    req = _request("earnings-refresh", P, Q) | {"evidence": "use_run"}
    for leaf, want in (("chains/plan", 200), ("chains", 201)):
        endpoint = f"POST {s}/{leaf}"
        partial = _j(c, endpoint, req | {"readinessReceiptIds": {P: receipts[P]}}, 409)
        assert partial["error"] == "readiness_required"
        assert (
            _j(c, endpoint, req | {"readinessReceiptIds": receipts}, want)["evidenceOutcome"]
            == "use_run_with_gap"
        )


@pytest.mark.parametrize(("attached", "outcome"), [(True, "use_files"), (False, "draft_run")])
def test_ex_20a_15c_aggregate_receipts_cover_unique_issuers(
    v2_service: Any, monkeypatch: pytest.MonkeyPatch, attached: bool, outcome: str
) -> None:
    c = v2_service()
    sid, rev = _new(c)
    s = f"/sessions/{sid}"
    if attached:
        _attach(c, sid, rev, "public")
    members = {"sector:Software": (P,), "industry:Tech": (P, Q)}
    catalogue = topic_keys.Catalogue(("Tech",), ("Software",))
    monkeypatch.setattr(
        iq_topics,
        "members",
        lambda *_: iq_topics.Membership(members, (), catalogue, "ready", False),
    )
    watch = WatchlistStore(c.folder).create(
        c.sessions["admin"][0], {"name": "Core", "kind": "issuers", "items": ["Example P"]}, now=NOW
    )
    topics = _j(c, "GET /topics")
    assert topics["watchlists"][0]["key"] == f"watchlist:{watch['id']}"
    assert topics["watchlists"][0]["memberKeys"] == [P]
    assert topics["sectors"]["items"][0]["memberKeys"] == [P]
    assert topics["industries"]["items"][0]["memberKeys"] == [P, Q]
    first, second = _check(c, s, P, period="2026Q4"), _check(c, s, Q)
    assert (first["outcome"], second["outcome"]) == ("use_run_with_gap", outcome)
    ids = [first["readinessReceiptId"], second["readinessReceiptId"]]
    req = _request("earnings-refresh", *members) | {
        "acceptPrivate": True,
        "evidenceOutcome": "use_run",
    }
    for leaf, want in (("chains/plan", 200), ("chains", 201)):
        endpoint = f"POST {s}/{leaf}"
        missing = _j(c, endpoint, req | {"readinessReceiptIds": ids[:1]}, 409)
        duplicate = _j(c, endpoint, req | {"readinessReceiptIds": [*ids, ids[0]]}, 409)
        accepted = _j(c, endpoint, req | {"readinessReceiptIds": ids[::-1]}, want)
        assert (missing["error"], duplicate["error"], accepted["evidenceOutcome"]) == (
            "readiness_required",
            "readiness_invalid",
            outcome,
        )


def test_ex_20a_15d_legacy_skill_without_receipt(v2_service: Any) -> None:
    c = v2_service()
    sid, _ = _new(c)
    created = _j(c, f"POST /sessions/{sid}/chains", _request("set-up-issuer"), 201)
    assert created["evidenceOutcome"] == "use_run"


def test_fresh_receipt_replaces_idle_chain_created_without_readiness(v2_service):
    c = v2_service()
    s = f"/sessions/{_new(c)[0]}"
    endpoint = f"POST {s}/chains"
    req = _request("set-up-issuer")
    old = _j(c, endpoint, req, 201)
    new = _j(c, endpoint, req | {"readinessReceiptId": _check(c, s, P)["readinessReceiptId"]}, 201)
    assert new["id"] != old["id"]
    states = {chain["id"]: chain["state"] for chain in _j(c, f"GET {s}/chains")["chains"]}
    assert states == {old["id"]: "failed", new["id"]: "queued"}


def test_capability_reads_setting_before_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    layout = Layout(tmp_path / "shared")
    dbpath = tmp_path / "settings.db"
    with closing(sqlite3.connect(dbpath)) as db, db:
        db.execute("CREATE TABLE adm_settings (key TEXT, value_json TEXT)")
        db.execute("INSERT INTO adm_settings VALUES ('iq.capability.web_search', 'true')")
        db.execute("INSERT INTO adm_settings VALUES ('iq.capability.sandbox', 'true')")
    monkeypatch.setattr(
        host_private, "open_host_private", lambda *_a, **_kw: sqlite3.connect(dbpath)
    )
    assert not gates.enabled("web_search")
    assert iq_chat_v2.capability_status("web_search", layout, tmp_path) == "disabled"
    assert not iq_chat_v2.web_search_enabled(layout, tmp_path)
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    assert iq_chat_v2.capability_status("sandbox", layout, tmp_path) == "enabled"
    assert iq_chat_v2.capability_status("sandbox", layout, None) == "disabled"
    with closing(sqlite3.connect(dbpath)) as db, db:
        db.execute("UPDATE adm_settings SET value_json='invalid'")
    assert iq_chat_v2.capability_status("web_search", layout, tmp_path) == "unreadable"
    assert not iq_chat_v2.web_search_enabled(layout, tmp_path)
    assert "IQ capability setting unreadable for web_search" in caplog.text


def test_verified_pin_survives_continue_and_detects_digest_change(v2_service):
    c = v2_service(False)
    script = scripted.Script([scripted.TurnStart("t"), scripted.Idle()])
    c.serve(iq_client_factory=scripted.factory(lambda _: script))
    s = _pinned(c, "DOC-X1")
    req = _request() | {"skills": ["covenants", "earnings-refresh"], "termsVersion": "DOC-X1"}
    req["readinessReceiptId"] = _check(c, s, P, termsVersion="DOC-X1")["readinessReceiptId"]
    assert _j(c, f"POST {s}/chains/plan", req)["evidenceOutcome"] == "use_run"
    chain = _j(c, f"POST {s}/chains", req, 201)
    endpoint = f"POST {s}/chains/{chain['id']}/continue"
    first = {
        "rev": chain["rev"],
        "viewFirst": {"direction": "Hold", "what_would_change": "New covenant terms"},
    }
    advanced = _j(c, endpoint, first)
    assert advanced["status"] == "running"
    mid = advanced["messageId"]
    with chat_store.ChatStore(c.folder).read() as db:
        pins = json.loads(db.execute("SELECT pins FROM messages WHERE id=?", (mid,)).fetchone()[0])
    assert [(pin["run"], pin["digest"]) for pin in pins] == [("P1", "1" * 64)]
    current = _poll(c, f"{s}/chains")["chains"][0]
    _update_run(c, "P1", "2" * 64)
    assert _j(c, endpoint, {"rev": current["rev"]}, 409)["error"] == "readiness_stale"


def test_reassigned_pinned_folder_is_readiness_stale(v2_service):
    c = v2_service()
    s = _pinned(c, "DOC-X1")
    receipt = _check(c, s, P, termsVersion="DOC-X1")
    with closing(library_store.open_db(c.layout.engine / "library")) as db, db:
        db.execute(
            "UPDATE runs SET issuer_id='XQ', issuer_name='Example Q', recorded_name='Example Q' "
            "WHERE folder='P1'"
        )
    assert _j(c, f"POST {s}/evidence-check", {"issuerKey": P}, 409)["error"] == "readiness_stale"
    req = _request() | {
        "readinessReceiptId": receipt["readinessReceiptId"],
        "termsVersion": "DOC-X1",
    }
    assert _j(c, f"POST {s}/chains", req, 409)["error"] == "readiness_stale"


@pytest.mark.parametrize("change", ["dimensions", "outcome"])
def test_inconsistent_stored_receipt_decision_rejected(v2_service, change):
    c = v2_service()
    s = _pinned(c, "DOC-P1")
    rid = _check(c, s, P, termsVersion="DOC-X1")["readinessReceiptId"]
    key = ("readiness_receipt:" + rid,)
    with chat_store.ChatStore(c.folder).write() as db:
        receipt = json.loads(db.execute("SELECT value FROM meta WHERE key=?", key).fetchone()[0])
        if change == "dimensions":
            receipt["dimensions"]["terms_version"] = "verified"
        else:
            receipt["outcome"] = "use_run"
        db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(receipt), *key))
    req = _request("earnings-refresh") | {"readinessReceiptId": rid}
    assert _j(c, f"POST {s}/chains", req, 409)["error"] == "readiness_invalid"


def test_public_alias_receipt_covers_reverse_mixed_issuer(v2_service):
    c = v2_service(False)
    iq_seed.publish(c.layout, "mixed")
    _seed_reverse_mixed(c)
    c.serve()
    s = f"/sessions/{_new(c)[0]}"
    key, alias = "id:secret42", "name:Shared Public"
    visible, hidden = _check(c, s, alias), _check(c, s, key)
    assert (visible["outcome"], visible["runFolder"]) == ("use_run", "P2")
    assert (hidden["outcome"], hidden["runFolder"]) == ("draft_run", None)
    req = _request("earnings-refresh", key) | {
        "acceptPrivate": True,
        "readinessReceiptIds": {key: visible["readinessReceiptId"]},
    }
    for map_key in (key, alias):
        mapped = req | {"readinessReceiptIds": {map_key: visible["readinessReceiptId"]}}
        assert _j(c, f"POST {s}/chains/plan", mapped)["evidenceOutcome"] == "use_run"
    assert _j(c, f"POST {s}/chains", req, 201)["evidenceOutcome"] == "use_run"


@pytest.mark.parametrize("alias", [False, True], ids=["repeated-pin", "public-alias"])
def test_evidence_check_and_chain_agree_on_session_pin(v2_service, monkeypatch, alias):
    c = v2_service(False)
    if alias:
        monkeypatch.setitem(
            iq_seed._SCENARIOS,
            "readiness-alias",
            (
                iq_seed._Run("P0", "XP", "Example P", "2025-01-01", case_kind="private"),
                iq_seed._Run("P1", None, "Example P", iq_seed.JUNE, iq_seed.JULY),
                iq_seed._Run("P2", None, "Example P"),
            ),
        )
        iq_seed.publish(c.layout, "readiness-alias")
    c.serve()
    sid, _ = _new(c)
    s = f"/sessions/{sid}"
    _update_run(c, "P1", "1" * 64)
    _update_run(c, "P2", "2" * 64)
    _pin(c, sid, "P1", "1" * 64)
    if not alias:
        _pin(c, sid, "P2", "2" * 64)
    key, folder, digest = ("name:Example P", "P1", "1") if alias else (P, "P2", "2")
    ev = _check(c, s, key)
    assert (ev["runFolder"], ev["runDigest"]) == (folder, digest * 64)
    req = _request("earnings-refresh") | {
        "acceptPrivate": True,
        "readinessReceiptId": ev["readinessReceiptId"],
    }
    assert _j(c, f"POST {s}/chains/plan", req)["evidenceOutcome"] == "use_run"
    assert _j(c, f"POST {s}/chains", req, 201)["evidenceOutcome"] == "use_run"


def test_no_run_binding_persists_and_blocks_unverified_run_on_continue(v2_service):
    c = v2_service()
    sid, _ = _new(c)
    s = f"/sessions/{sid}"
    ev = _check(c, s, Q)
    assert (ev["outcome"], ev["runFolder"]) == ("draft_run", None)
    req = _request("earnings-refresh", Q) | {
        "acceptPrivate": True,
        "readinessReceiptId": ev["readinessReceiptId"],
    }
    chain = _j(c, f"POST {s}/chains", req, 201)
    body = {
        "rev": chain["rev"],
        "acceptPrivate": True,
        "viewFirst": {"direction": "Hold", "what_would_change": "New earnings"},
    }
    assert _j(c, f"POST {s}/chains/{chain['id']}/continue", body, 409)["error"] == "readiness_stale"
    with chat_store.ChatStore(c.folder).read() as db:
        row = db.execute(
            "SELECT value FROM meta WHERE key=?", (f"chain_readiness_pins:{chain['id']}",)
        ).fetchone()
    assert json.loads(row[0]) == {Q: {"folder": None, "digest": None, "issuerKey": Q}}
    assert _j(c, f"GET {s}")["messages"] == []


def test_aggregate_membership_change_returns_readiness_stale_on_continue(v2_service, monkeypatch):
    c = v2_service(False)
    monkeypatch.setitem(
        iq_seed._SCENARIOS, "aggregate", (*iq_seed._BASE, iq_seed._Run("Z1", "XZ", "Example Z"))
    )
    iq_seed.publish(c.layout, "aggregate")
    c.serve()
    s = f"/sessions/{_new(c)[0]}"
    topic = "sector:Software"
    members = {topic: (P,)}
    catalogue = topic_keys.Catalogue((), ("Software",))
    monkeypatch.setattr(
        iq_topics,
        "members",
        lambda *_: iq_topics.Membership(members, (), catalogue, "ready", False),
    )
    req = _request("earnings-refresh", topic) | {
        "readinessReceiptId": _check(c, s, P)["readinessReceiptId"]
    }
    chain = _j(c, f"POST {s}/chains", req, 201)
    members[topic] = ("id:xz",)
    body = {
        "rev": chain["rev"],
        "viewFirst": {"direction": "Hold", "what_would_change": "New earnings"},
    }
    assert _j(c, f"POST {s}/chains/{chain['id']}/continue", body, 409)["error"] == "readiness_stale"
    assert _j(c, f"GET {s}")["messages"] == []


@pytest.mark.parametrize("running", [False, True], ids=["idle", "running"])
def test_restart_stale_chain_with_fresh_receipt(v2_service, running):
    c = v2_service(False)
    end = scripted.Barrier("held-step") if running else scripted.Idle()
    script = scripted.Script([scripted.TurnStart("t"), end])
    c.serve(iq_client_factory=scripted.factory(lambda _: script))
    s = _pinned(c, "DOC-X1")
    req = _request("earnings-refresh") | {"mode": "auto"}
    endpoint = f"POST {s}/chains"
    rid = _check(c, s, P)["readinessReceiptId"]
    old = _j(c, endpoint, req | {"readinessReceiptId": rid}, 201)
    advance = f"{endpoint}/{old['id']}/continue"
    body = {"rev": old["rev"], "viewFirst": {"direction": "Hold", "what_would_change": "New terms"}}
    if running:
        assert _j(c, advance, body)["status"] == "running"
    _update_run(c, "P1", "2" * 64)
    fresh = req | {"readinessReceiptId": _check(c, s, P)["readinessReceiptId"]}
    if running:
        assert _j(c, endpoint, fresh, 409)["error"] == "readiness_stale"
        assert _j(c, f"GET {s}/chains")["chains"][0]["state"] == "running"
        return
    assert _j(c, advance, body, 409)["error"] == "readiness_stale"
    new = _j(c, endpoint, fresh, 201)
    assert new["id"] != old["id"]
    assert _j(c, endpoint, fresh)["id"] == new["id"]
    assert (
        next(x for x in _j(c, f"GET {s}/chains")["chains"] if x["id"] == old["id"])["state"]
        == "failed"
    )
    accepted = _j(c, f"{endpoint}/{new['id']}/continue", body | {"rev": new["rev"]})
    assert accepted["status"] == "running"
    with chat_store.ChatStore(c.folder).read() as db:
        pins = db.execute(
            "SELECT pins FROM messages WHERE id=?", (accepted["messageId"],)
        ).fetchone()
    assert [(pin["run"], pin["digest"]) for pin in json.loads(pins[0])] == [("P1", "2" * 64)]


def test_issuer_moving_between_overlapping_topics_is_stale(v2_service, monkeypatch):
    c = v2_service(False)
    z = "id:xz"
    runs = (*iq_seed._BASE, iq_seed._Run("Z1", "XZ", "Example Z"))
    monkeypatch.setitem(iq_seed._SCENARIOS, "overlap", runs)
    iq_seed.publish(c.layout, "overlap")
    script = scripted.Script([scripted.TurnStart("t"), scripted.Idle()])
    c.serve(iq_client_factory=scripted.factory(lambda _: script))
    s = f"/sessions/{_new(c)[0]}"
    sector, industry = "sector:Software", "industry:Tech"
    members = {sector: (P,), industry: (P, z)}
    catalogue = topic_keys.Catalogue(("Tech",), ("Software",))
    found = iq_topics.Membership(members, (), catalogue, "ready", False)
    monkeypatch.setattr(iq_topics, "members", lambda *_: found)
    ids = {key: _check(c, s, key)["readinessReceiptId"] for key in (P, z)}
    req = _request("earnings-refresh", *members) | {"mode": "auto", "readinessReceiptIds": ids}
    old = _j(c, f"POST {s}/chains", req, 201)
    members[sector] = (z,)  # The union is still {P, Z}.
    body = {
        "rev": old["rev"],
        "viewFirst": {"direction": "Hold", "what_would_change": "New earnings"},
    }
    stale = _j(c, f"POST {s}/chains/{old['id']}/continue", body, 409)
    assert stale["error"] == "readiness_stale"
    assert _j(c, f"GET {s}")["messages"] == []
    ids[z] = _check(c, s, z)["readinessReceiptId"]
    new = _j(c, f"POST {s}/chains", req, 201)
    states = {x["id"]: x["state"] for x in _j(c, f"GET {s}/chains")["chains"]}
    assert states == {old["id"]: "failed", new["id"]: "queued"}
    members[industry] = (z, P)  # Reordering members preserves the binding.
    go = _j(c, f"POST {s}/chains/{new['id']}/continue", body | {"rev": new["rev"]})
    assert go["status"] == "running"
    with chat_store.ChatStore(c.folder).read() as db:
        row = db.execute("SELECT pins FROM messages WHERE id=?", (go["messageId"],)).fetchone()
    assert [pin["run"] for pin in json.loads(row[0])] == ["Z1"]


def test_changed_outcome_cannot_start_beside_a_running_step(v2_service):
    c = v2_service(False)
    script = scripted.Script([scripted.TurnStart("t"), scripted.Barrier("held-step")])
    c.serve(iq_client_factory=scripted.factory(lambda _: script))
    s = _pinned(c, "DOC-X1")
    full, gap = _check(c, s, P), _check(c, s, P, period="2026Q4")
    assert (full["outcome"], gap["outcome"]) == ("use_run", "use_run_with_gap")

    def start(mode, receipt, status):
        req = _request("earnings-refresh") | {
            "mode": mode,
            "readinessReceiptId": receipt["readinessReceiptId"],
        }
        return _j(c, f"POST {s}/chains", req, status)

    start("guided", full, 201)
    start("guided", gap, 201)
    chain = start("auto", full, 201)
    body = {
        "rev": chain["rev"],
        "viewFirst": {"direction": "Hold", "what_would_change": "New earnings"},
    }
    assert _j(c, f"POST {s}/chains/{chain['id']}/continue", body)["status"] == "running"
    assert start("auto", gap, 409)["error"] == "readiness_stale"
    assert start("auto", full, 200)["id"] == chain["id"]
    assert len(_j(c, f"GET {s}/chains")["chains"]) == 3

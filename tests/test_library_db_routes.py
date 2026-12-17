"""SQLite reader fidelity against the legacy replies and explicit expected values."""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from importlib import reload
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import pytest
from test_library_calendar_payload_answer_key import events_table, section
from test_library_evidence import NOW, _desk, _mint
from test_react_library_cards import publication

from deploy_workflow import changes, credit_os_catalogue, http_base
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store as store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio
from react_frontend import (
    _library_index,
    _library_issuers,
    admission,
    coverage_typed,
    library,
    library_evidence,
    run_metadata,
    screens,
)
from react_frontend.coverage_engine.authz import Principal
from react_frontend.coverage_engine.signal_projection import (
    SignalProjectionPublisher,
    SignalProjectionReader,
)

_DAY = "2025-12-31"
_PATHWAY = "credit_snapshot"
_PRINCIPAL = Principal(None, "local_user")
_EVIDENCE = "/connected/library/evidence"


def _directory(layout: Layout) -> Path:
    return layout.engine / "library"


def _legacy_file(layout: Layout, snap: dict[str, Any]) -> Path:
    directory = _directory(layout)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "data.js"
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snap)};", encoding="utf-8")
    return path


def _write(key, record, entry, workspace, documents=()):
    folder = record["folder"]
    outputs = {
        out: value for out, value in workspace.get("outputs", {}).items() if value["run"] == key
    }
    hashes = {out["sha256"] for out in outputs.values()}
    handoffs = {sha: value for sha, value in workspace.get("handoffs", {}).items() if sha in hashes}
    row: store.RunRow = {
        "folder": folder,
        "run_key": key,
        "run_id": record.get("runId"),
        "issuer_key": record["issuerKey"],
        "issuer_name": entry["name"],
        "as_of": entry["date"],
        "pathway": record["pathway"],
        "publication_verified": int(record["publicationVerified"]),
        "latest": int(entry.get("latest", True)),
        "delivery_sha256": "1" * 64,
        "workflow_sha256": "2" * 64,
        "completion_sha256": "3" * 64,
        "run_fingerprint_sha256": "4" * 64,
        "catalogue_json": json.dumps(entry),
        "run_summary_json": json.dumps(
            {k: v for k, v in record.items() if k not in {"modules", "evidence"}}
        ),
        "not_assessable_json": "[]",
        "delivered_with_gaps_json": "[]",
        "updated_at": NOW.isoformat(),
    }
    payload = {
        "run": record,
        "outputs": outputs,
        "handoffs": handoffs,
        "inputs": {},
        "chips": {},
        "catalogue": entry,
    }
    return store.RunWrite(row, payload, documents)


def _publish(layout: Layout, *writes: store.RunWrite, **meta: str) -> store.PublicationState:
    with closing(store.open_db(_directory(layout), create=True)) as db:
        return store.rebuild_atomic(db, runs=writes, meta_updates=meta)


def _record(folder: str, name: str) -> runs.Record:
    return runs.Record(
        folder, _PATHWAY, folder, "finished", NOW.isoformat(), issuer_name=name, as_of=_DAY
    )


def _unexpected_payload(*_args: object) -> None:
    pytest.fail("Decompressed a run whose card cache should have been used")


def _no_legacy_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        pytest.fail("SQLite selected but the legacy publication was read")

    original_open, original_read_bytes = admission._open_regular_reader, Path.read_bytes

    def open_reader(path: Path):
        if path.name in {"data.js", "library.db"}:
            pytest.fail(f"Opened {path.name} as a raw file")
        return original_open(path)

    def read_bytes(path: Path) -> bytes:
        if path.name in {"data.js", "library.db"}:
            pytest.fail(f"Read raw bytes of {path.name}")
        return original_read_bytes(path)

    monkeypatch.setattr(admission, "published", refuse)
    monkeypatch.setattr(admission, "_open_regular_reader", open_reader)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.setattr(http_base, "read_regular", refuse)


def _card_handoffs(ws):
    ws["outputs"]["case/CP-1.md"]["parseError"] = "retained unreadable CP-1"
    events = ws["outputs"]["case/CP-2D.md"]
    events["events"] = [{"table": 20, "lane": "Wall", "gap": None}]
    ws["handoffs"][events["sha256"]].append(section("Events: Wall", 3, 19, events_table(20)))


@pytest.fixture
def card_workspace(tmp_path: Path):
    layout = publication(
        tmp_path,
        [
            ("CP-1", "Operations."),
            ("CP-2", "Free cash flow supports deleveraging."),
            ("CP-2D", "Liquidity is adequate."),
            ("CP-4A", "Covenant cushion is adequate."),
        ],
    )
    path = _directory(layout) / "data.js"
    snap = json.loads(path.read_text(encoding="utf-8").split("=", 1)[1].rstrip(";"))
    ws = snap["workspace"]
    _card_handoffs(ws)
    name = "Kestrel Ridge Finco Inc"
    entry = {"id": "case", "name": name, "date": _DAY, "files": ["discard me"], "latest": True}
    prior_entry = {**entry, "id": "prior-case", "date": "2025-09-30", "latest": False}
    snap["catalogue"]["real"] = [entry, prior_entry]
    record = ws["runs"]["case-key"]
    record.update(
        issuerKey="ridge-key",
        issuerName=name,
        issuerTerms=[name],
        asOf=_DAY,
        runId="recorded-id",
        assessmentScope="standard",
        publishedAt=NOW.isoformat(),
    )
    prior = {
        **record,
        "folder": "prior-case",
        "asOf": prior_entry["date"],
        "modules": {},
        "runId": "prior-id",
        "publicationVerified": False,
    }
    ws["runs"]["prior-key"] = prior
    ws["models"] = [{"sources": [{"run": "recorded-id", "module": "CP-2G"}]}]
    _legacy_file(layout, snap)
    writes = (_write("case-key", record, entry, ws), _write("prior-key", prior, prior_entry, ws))
    return layout, writes, json.dumps(ws["models"])


def _cache_count(layout: Layout) -> int:
    with closing(admission.open_library_ro(layout)) as db:
        return db.execute(
            "SELECT count(*) FROM run_cache WHERE cache_kind='library_meta'"
        ).fetchone()[0]


def _portfolios(layout: Layout) -> None:
    holdings = (rp.Position(2, "Different legal name", "loan", identifier="SYN01884PBNZ"),)
    standing = rp.Portfolio("clo", "CLO portfolio", "clo", NOW.date(), NOW, (), holdings)
    local = rp.Portfolio("custom", "Analyst run portfolio", "custom", NOW.date(), NOW, (), holdings)
    rp.Store(reference_portfolio.standing_root(layout)).save(standing)
    reference_portfolio.run_store(layout, "case").save(local)


def _reply(reply: http_base.Reply) -> tuple[int, Any, dict[str, str]]:
    return reply.status, reply.body, reply.headers


def _assert_card(body):
    assert [entry["id"] for entry in body["catalogue"]["real"]] == ["case", "prior-case"]
    card = body["workspace"]["runs"]["case-key"]
    assert card["lead"]["text"] == "Free cash flow supports deleveraging."
    assert card["calendar"]["outputs"]["case/CP-2D.md"]["events"][0]["table"] == 20
    assert card["securedLeverage"]["gap"] == "CP-1 output could not be read"
    chips = body["completeness"]["ridge-key"]
    assert [chips[key]["state"] for key in "RFCMS"] == ["Delivered", *(["available"] * 4)]
    assert chips["S"]["count7d"] == 3
    assert body["rv"]["desk"] == "configured" and body["signalState"] == "ok"
    assert body["watchlists"][0]["issuerKeys"] == ["ridge-key"]
    members = {p["name"]: p["issuerKeys"] for p in body["portfolios"]}
    assert members["CLO portfolio"] == members["Analyst run portfolio"] == ["ridge-key"]


def test_library_matches_legacy_and_uses_warm_cache(card_workspace, monkeypatch):
    layout, writes, models = card_workspace
    accounts = layout.root / "accounts"
    _, analyst, _ = _mint(accounts)
    watches = WatchlistStore(accounts)
    watches.create(
        analyst,
        {"name": "Desk", "kind": "instruments", "items": ["SYN01884PBNZ"], "shared": True},
        now=NOW,
    )
    _portfolios(layout)
    layout.state.mkdir(parents=True)
    runs.save(layout, replace(_record("case", "Kestrel Ridge Finco Inc"), account_id=analyst.id))
    publisher = SignalProjectionPublisher(layout.root)
    publisher.publish_candidate(1, {"news": {"ridge-key": {"count7d": 3}}, "identities": []})
    with (
        closing(_desk(layout.root, layout.root)) as desk,
        closing(SignalProjectionReader()) as reader,
    ):
        ctx = library.LibraryContext(
            desk, layout.root, reader, watches, Principal(analyst, "account")
        )
        legacy = _library_index(layout, library_ctx=ctx)
        assert _reply(library.library_index_reply(layout, library_ctx=ctx)) == _reply(legacy)
        _publish(layout, *writes, models_json=models)
        (_directory(layout) / "data.js").unlink()
        actual = library.library_index_reply(layout, library_ctx=ctx)
        assert _reply(actual) == _reply(legacy)
        _assert_card(actual.body)
        assert _cache_count(layout) == 2
        monkeypatch.setattr(store, "get_run_payload", _unexpected_payload)
        assert _reply(library.library_index_reply(layout, library_ctx=ctx)) == _reply(actual)


@pytest.mark.parametrize(
    "ctx",
    [
        library.LibraryContext(preview=True),
        library.LibraryContext(read_only=True),
        library.LibraryContext(principal=Principal(None, "preview")),
    ],
)
def test_read_only_views_do_not_write_cache(card_workspace, ctx):
    layout, writes, models = card_workspace
    expected = _library_index(layout, library_ctx=ctx)
    _publish(layout, *writes, models_json=models)
    assert _reply(library.library_index_reply(layout, library_ctx=ctx)) == _reply(expected)
    assert _cache_count(layout) == 0


def test_warm_library_reuses_stat_validated_portfolio_ownership(card_workspace, monkeypatch):
    layout, writes, models = card_workspace
    accounts, analyst, _ = _mint(layout.root / "accounts")
    _portfolios(layout)
    layout.state.mkdir(parents=True)
    record = replace(_record("case", "Kestrel Ridge Finco Inc"), account_id=analyst.id)
    runs.save(layout, record)
    _publish(layout, *writes, models_json=models)
    ctx = library.LibraryContext(principal=Principal(analyst, "account"))

    def owned_folders():
        portfolios = library.library_index_reply(layout, library_ctx=ctx).body["portfolios"]
        assert any(p["name"] == "CLO portfolio" for p in portfolios)
        return [p["runFolder"] for p in portfolios if p["portfolioScope"] == "run"]

    assert owned_folders() == ["case"]

    def no_load(*_args):
        pytest.fail("Library reparsed a scheduler record through runs._load")

    monkeypatch.setattr(runs, "_load", no_load)
    with monkeypatch.context() as patch:
        patch.setattr(admission, "_decode_record", no_load)
        assert owned_folders() == ["case"]
    runs.save(layout, replace(record, account_id=accounts["b"][0]))
    assert owned_folders() == []
    runs.save(layout, record)
    assert owned_folders() == ["case"]
    state_file = layout.state / "case.json"
    state_file.write_text("{unreadable", encoding="utf-8")
    assert owned_folders() == []
    runs.save(layout, record)
    assert owned_folders() == ["case"]
    target = state_file.rename(layout.engine / "previous-record.json")
    assert owned_folders() == []
    state_file.symlink_to(target)
    assert owned_folders() == []


@pytest.mark.parametrize("module", [coverage_typed, credit_os_catalogue, changes])
def test_transitive_source_change_invalidates_warm_library_cards(
    card_workspace, monkeypatch, module
):
    layout, writes, models = card_workspace
    writes[0].payload["outputs"]["case/CP-1.md"].pop("parseError")
    _publish(layout, *writes, models_json=models)

    def card():
        return library.library_index_reply(layout).body["workspace"]["runs"]["case-key"]

    assert "securedLeverage" not in card()
    assert _cache_count(layout) == 2
    version = library.LIBRARY_META_VERSION
    source = Path(module.__file__)
    altered = source.read_bytes() + b"\n# updated extractor dependency\n"
    reason = "updated typed table rule"
    try:
        with monkeypatch.context() as patch:
            if module is coverage_typed:
                read_bytes = Path.read_bytes

                def changed_source(path):
                    return altered if path == source else read_bytes(path)

                patch.setattr(Path, "read_bytes", changed_source)
            else:
                replacement = layout.root / source.name
                replacement.write_bytes(altered)
                patch.setattr(module, "__file__", str(replacement))
            patch.setattr(
                coverage_typed,
                "read",
                lambda *_a, **_kw: coverage_typed.Read(coverage_typed.UNREADABLE, reason=reason),
            )
            reload(library)
            assert library.LIBRARY_META_VERSION != version
            fresh = card()
            assert fresh["securedLeverage"]["gap"] == reason
            patch.setattr(store, "get_run_payload", _unexpected_payload)
            assert card() == fresh
    finally:
        reload(library)


def test_warm_cards_use_current_summary_and_model_budget(card_workspace, monkeypatch):
    layout, writes, models = card_workspace
    _publish(layout, *writes, models_json=models)
    assert library.library_index_reply(layout).body["completeness"]["ridge-key"]["F"]["available"]
    row = writes[0].row
    summary = json.loads(row["run_summary_json"])
    summary.update(
        issuerKey="renamed-key", issuerName="Renamed issuer", issuerTerms=["Renamed issuer"]
    )
    entry = {**json.loads(row["catalogue_json"]), "name": "Renamed issuer"}
    patch = store.RunSummaryPatch(
        "case", "renamed-key", "Renamed issuer", 1, 0, json.dumps(entry), json.dumps(summary)
    )
    with closing(store.open_db(_directory(layout))) as db:
        store.upsert_runs_atomic(
            db,
            upserts=[],
            remove_folders=[],
            meta_updates={"models_json": "[]"},
            refresh_run_summaries=[patch],
        )
    monkeypatch.setattr(store, "get_run_payload", _unexpected_payload)
    body = library.library_index_reply(layout).body
    assert body["catalogue"]["real"][1]["name"] == "Renamed issuer"
    assert body["workspace"]["runs"]["case-key"]["issuerKey"] == "renamed-key"
    assert body["completeness"]["renamed-key"]["F"]["state"] == "absent"


def _runs(layout: Layout) -> dict[str, Any]:
    # The overlaid records: index cards never carry issuerTerms, the private record does.
    return library._sqlite_library(layout, read_only=False)[0]["workspace"]["runs"]


def test_warm_cards_drop_cross_run_keys_the_patched_summary_lost(card_workspace):
    layout, writes, models = card_workspace
    _publish(layout, *writes, models_json=models)
    # Warm the per-run cache so the stored record still carries the cross-run keys.
    library.library_index_reply(layout)
    assert _cache_count(layout) >= 1
    assert _runs(layout)["case-key"]["issuerTerms"]
    row = writes[0].row
    summary = json.loads(row["run_summary_json"])
    for field in ("issuerHeading", "issuerTerms", "revisions"):
        summary.pop(field, None)
    patch = store.RunSummaryPatch(
        "case",
        "ridge-key",
        "Kestrel Ridge Finco Inc",
        1,
        0,
        row["catalogue_json"],
        json.dumps(summary),
    )
    with closing(store.open_db(_directory(layout))) as db:
        store.upsert_runs_atomic(
            db,
            upserts=[],
            remove_folders=[],
            meta_updates={},
            refresh_run_summaries=[patch],
        )
    record = _runs(layout)["case-key"]
    for field in ("issuerHeading", "issuerTerms", "revisions"):
        assert field not in record


def test_library_retains_published_order_and_catalogue_only_entries(card_workspace):
    layout, writes, models = card_workspace
    snapshot = deepcopy(admission.published(layout))
    prior = writes[1]
    prior_run = {**prior.payload["run"], "issuerKey": None, "issuerTerms": []}
    snapshot["workspace"]["runs"] = {
        "prior-key": prior_run,
        "case-key": snapshot["workspace"]["runs"]["case-key"],
    }
    other = {"id": "catalogue-only", "name": "Seen in catalogue", "date": _DAY}
    snapshot["catalogue"]["real"].insert(0, other)
    _legacy_file(layout, snapshot)
    expected = _library_index(layout).body
    prior_summary = {
        **json.loads(prior.row["run_summary_json"]),
        "issuerKey": "prior-case",
        "issuerTerms": [],
    }
    prior_row = {
        **prior.row,
        "issuer_key": "prior-case",
        "run_summary_json": json.dumps(prior_summary),
    }
    prior = replace(prior, row=prior_row, payload={**prior.payload, "run": prior_run})
    _publish(
        layout,
        writes[0],
        prior,
        models_json=models,
        run_order_json='["prior-key", "case-key"]',
        catalogue_order_json='["catalogue-only", "case", "prior-case"]',
        unshown_catalogue_json=json.dumps([other]),
    )
    body = library.library_index_reply(layout).body
    assert body == expected
    assert list(body["workspace"]["runs"]) == ["prior-key", "case-key"]
    assert body["workspace"]["runs"]["prior-key"]["issuerKey"] is None


def test_card_cache_miss_stays_on_its_publication_revision(card_workspace, monkeypatch):
    layout, writes, models = card_workspace
    _publish(layout, *writes, models_json=models)
    load_payload = store.get_run_payload
    original = writes[0]
    row = {**original.row, "run_fingerprint_sha256": "5" * 64, "publication_verified": 0}
    record = {**original.payload["run"], "publicationVerified": False}
    updated = replace(original, row=row, payload={**original.payload, "run": record})

    def publish_before_load(db, folder):
        if folder == "case":
            with closing(store.open_db(_directory(layout))) as publisher:
                store.upsert_runs_atomic(
                    publisher,
                    upserts=[updated],
                    remove_folders=[],
                    meta_updates={"models_json": "[]"},
                )
        return load_payload(db, folder)

    with monkeypatch.context() as patch:
        patch.setattr(store, "get_run_payload", publish_before_load)
        before = library.library_index_reply(layout).body
    assert before["workspace"]["runs"]["case-key"]["publicationVerified"] is True
    assert before["completeness"]["ridge-key"]["F"]["available"] is True
    assert _cache_count(layout) == 1  # Only the prior's keys still matched the publisher.
    after = library.library_index_reply(layout).body
    assert after["workspace"]["runs"]["case-key"]["publicationVerified"] is False
    assert after["completeness"]["ridge-key"]["F"]["available"] is False
    assert _cache_count(layout) == 2


def _evidence_case(folder, name, day, document_name):
    key = f"issuer-{folder}"
    source = "Private" if folder in {"unfinished", "unreadable"} else "SEC EDGAR"
    doc = {
        "name": document_name,
        "type": "pdf",
        "origin": {"provider": source},
        "documentDate": "2025-01-01",
        "readBy": ["CP-1"],
        "sha256": "a" * 64,
    }
    record = {
        "folder": folder,
        "issuerKey": key,
        "pathway": _PATHWAY,
        "publicationVerified": False,
        "asOf": day,
        "evidence": {"sources": [doc]},
    }
    entry = {"id": folder, "name": name, "date": day}
    doc_row = store.EvidenceDocument(
        document_name,
        "pdf",
        source,
        "used",
        f"/report/{folder}#evidence",
        "2025-01-01",
        ("CP-1",),
        "a" * 64,
    )
    return entry, record, _write(folder, record, entry, {}, (doc_row,))


@pytest.fixture
def evidence_workspace(tmp_path: Path):
    layout = Layout(tmp_path)
    layout.state.mkdir(parents=True)
    specs = [
        ("a-tie", "Straße & Co", _DAY, "Margin_100%.pdf"),
        ("b-tie", "STRASSE & CO", _DAY, "Margin_100%.pdf"),
        ("c-valid", "Value Co", "2025-12-30", "MarginX1000.pdf"),
        ("d-missing", "Alpha Co", None, "Null.pdf"),
        ("e-malformed", "Beta Co", "2025-13-45", "Invalid.pdf"),
        ("unfinished", "Withheld Co", _DAY, "Hidden.pdf"),
        ("unreadable", "Broken Co", _DAY, "Corrupt.pdf"),
    ]
    entries, records, writes = zip(*(_evidence_case(*spec) for spec in specs), strict=True)
    indexed = dict(zip((row[0] for row in specs), records, strict=True))
    snap = {
        "catalogue": {"real": list(entries)},
        "workspace": {"runs": indexed},
        "chips": {},
        "activity": {},
    }
    _legacy_file(layout, snap)
    runs.save(layout, replace(_record("unfinished", "Withheld Co"), status="failed"))
    (layout.state / "UNREADABLE.json").write_text("{broken", encoding="utf-8")
    return layout, snap, writes


@pytest.mark.parametrize(
    ("params", "folders", "count"),
    [
        ({}, ["a-tie", "b-tie", "c-valid", "d-missing", "e-malformed"], 5),
        ({"issuer": "issuer-b-tie"}, ["b-tie"], 1),
        ({"issuer": "strasse & co"}, ["a-tie", "b-tie"], 2),
        ({"issuer": "ISSUER-B-TIE"}, [], 0),
        (
            {"q": "_100%", "documentType": "PDF", "source": "sec EDGAR", "limit": 1, "offset": 1},
            ["b-tie"],
            2,
        ),
        ({"q": "_"}, ["a-tie", "b-tie"], 2),
        ({"q": "%"}, ["a-tie", "b-tie"], 2),
        ({"q": "STRASSE", "issuerKey": "issuer-a-tie", "runFolder": "a-tie"}, ["a-tie"], 1),
        ({"q": "Hidden"}, [], 0),
    ],
)
def test_evidence_sql_parity(evidence_workspace, monkeypatch, params, folders, count):
    layout, snapshot, writes = evidence_workspace
    url = urlsplit(f"{_EVIDENCE}?{urlencode(params)}")
    legacy = library_evidence.evidence_reply(admission.admitted(snapshot, layout), url, _PRINCIPAL)
    assert _reply(library_evidence.evidence_reply_for_layout(layout, url, _PRINCIPAL)) == _reply(
        legacy
    )
    _publish(layout, *writes)
    _no_legacy_reads(monkeypatch)
    actual = library_evidence.evidence_reply_for_layout(layout, url, _PRINCIPAL)
    assert _reply(actual) == _reply(legacy)
    assert [row["runFolder"] for row in actual.body["documents"]] == folders
    assert actual.body["totalCount"] == count
    assert actual.body["facets"]["sources"] == ["SEC EDGAR"]
    assert actual.body["facets"]["documentTypes"] == ["pdf"]
    assert len(actual.body["facets"]["issuers"]) == 5


def test_blocked_state_and_invalid_evidence_queries(evidence_workspace, monkeypatch):
    layout, _, writes = evidence_workspace
    _publish(layout, *writes)
    layout.state.rename(layout.engine / "moved-state")
    layout.state.write_text("not a directory", encoding="utf-8")
    _no_legacy_reads(monkeypatch)
    assert admission.admitted_run_folders(layout) == []
    assert admission.list_admitted_run_rows(layout)[0] == []
    assert library.library_index_reply(layout).body["catalogue"]["real"] == []
    assert library_evidence.evidence_reply_for_layout(
        layout, urlsplit(_EVIDENCE), _PRINCIPAL
    ).body == {
        "documents": [],
        "totalCount": 0,
        "facets": {"documentTypes": [], "sources": [], "issuers": []},
    }
    url = urlsplit(f"{_EVIDENCE}?q=%FF")
    bad = library_evidence.evidence_reply(None, url, _PRINCIPAL)
    assert _reply(library_evidence.evidence_reply_for_layout(layout, url, _PRINCIPAL)) == _reply(
        bad
    )
    with pytest.raises(http_base.Reply) as exc:
        library_evidence.evidence_reply_for_layout(layout, url, Principal(None, "account"))
    assert exc.value.status == 403


def test_single_run_admission_parity(evidence_workspace, monkeypatch):
    layout, _, writes = evidence_workspace
    present = _record("a-tie", "Straße & Co")
    records = [
        present,
        replace(present, id="unknown"),
        replace(present, status="queued"),
        replace(present, status="running"),
        _record("unfinished", "Withheld Co"),
        _record("unreadable", "Broken Co"),
        replace(present, issuer_name="STRASSE & CO"),
        replace(present, as_of="2026-01-01"),
        replace(present, pathway="earnings_update"),
    ]
    expected = ["listed", *(["not-listed"] * 5), *([None] * 3)]
    assert [run_metadata.library_admission(layout, rec) for rec in records] == expected
    _publish(layout, *writes)
    _no_legacy_reads(monkeypatch)
    monkeypatch.setattr(store, "list_runs", _unexpected_payload)
    monkeypatch.setattr(store, "get_run_payload", _unexpected_payload)
    assert [run_metadata.library_admission(layout, rec) for rec in records] == expected


def _sources(layout: Layout) -> screens.Sources:
    return screens.Sources(
        scope=lambda: None,
        library=list,
        coverage=lambda *_a, **_kw: None,
        desk=None,
        read_at=lambda: None,
        signal_root=None,
        publication=_directory(layout) / "data.js",
    )


def test_sqlite_paths_do_not_open_legacy_or_hash_db_bytes(evidence_workspace, monkeypatch):
    layout, _, writes = evidence_workspace
    data_file = _directory(layout) / "data.js"
    assert (
        admission.publication_digest(layout) == hashlib.sha256(data_file.read_bytes()).hexdigest()
    )
    assert admission.admitted_run_folders(layout) is None
    assert admission.list_admitted_run_rows(layout) is None
    legacy_probe = screens.probe(_sources(layout))
    first_pub = _publish(layout, *writes)
    data_file.unlink()
    _no_legacy_reads(monkeypatch)
    sources = replace(
        _sources(layout),
        admitted_folders=lambda: admission.admitted_run_folders(layout),
        scope=_unexpected_payload,
    )
    initial = screens.probe(sources)
    assert initial != legacy_probe
    assert admission.publication_digest(layout) == first_pub.digest
    assert library.library_index_reply(layout).status == 200
    assert (
        library_evidence.evidence_reply_for_layout(layout, urlsplit(_EVIDENCE), _PRINCIPAL).status
        == 200
    )
    assert run_metadata.library_admission(layout, _record("a-tie", "Straße & Co")) == "listed"
    read = admission.list_admitted_run_rows(layout)
    assert [row["folder"] for row in read[0]] == admission.admitted_run_folders(layout)
    assert read[1]["publication_digest"] == first_pub.digest
    with closing(store.open_db(_directory(layout))) as db:
        changed = store.upsert_runs_atomic(
            db, upserts=[], remove_folders=[], meta_updates={"visuals_sha256": "b" * 64}
        )
    assert changed.digest != first_pub.digest
    assert screens.probe(sources) != initial


def test_corrupt_db_is_unknown_and_changes_probe(evidence_workspace, monkeypatch, caplog):
    layout, _, writes = evidence_workspace
    _publish(layout, *writes)
    sources = replace(
        _sources(layout), admitted_folders=lambda: admission.admitted_run_folders(layout)
    )
    healthy = screens.probe(sources)
    store.db_path(_directory(layout)).write_bytes(b"not a database")
    _no_legacy_reads(monkeypatch)
    with caplog.at_level(logging.DEBUG):
        assert run_metadata.library_admission(layout, _record("a-tie", "Straße & Co")) is None
        assert screens.probe(sources) != healthy
    assert "admission unknown" in caplog.text
    assert "library publication could not be read for the fingerprint" in caplog.text


def test_probe_fails_open_with_live_library_issuers_when_db_corrupt(evidence_workspace, caplog):
    layout, _, writes = evidence_workspace
    _publish(layout, *writes)
    db_file = store.db_path(_directory(layout))
    with closing(store.open_db(_directory(layout))) as db:
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    saved = db_file.read_bytes()
    sources = replace(
        _sources(layout),
        library=lambda: _library_issuers(layout),
        admitted_folders=lambda: admission.admitted_run_folders(layout),
    )
    healthy = screens.probe(sources)
    db_file.write_bytes(b"not a database")
    with caplog.at_level(logging.DEBUG):
        down = screens.probe(sources)
    assert isinstance(down, str) and down != healthy
    assert "library issuers could not be read for the fingerprint" in caplog.text
    db_file.write_bytes(saved)
    assert screens.probe(sources) == healthy


def test_probe_changes_when_models_json_or_publisher_code_digest_changes(evidence_workspace):
    layout, _, writes = evidence_workspace
    first_pub = _publish(layout, *writes)
    sources = replace(
        _sources(layout),
        library=lambda: _library_issuers(layout),
        admitted_folders=lambda: admission.admitted_run_folders(layout),
    )
    initial = screens.probe(sources)
    with closing(store.open_db(_directory(layout))) as db:
        changed_models = store.upsert_runs_atomic(
            db, upserts=[], remove_folders=[], meta_updates={"models_json": '[{"id":"m1"}]'}
        )
    assert changed_models.digest == first_pub.digest
    after_models = screens.probe(sources)
    assert after_models != initial
    with closing(store.open_db(_directory(layout))) as db:
        changed_code = store.upsert_runs_atomic(
            db,
            upserts=[],
            remove_folders=[],
            meta_updates={"publisher_code_digest": "f" * 64},
        )
    assert changed_code.digest == first_pub.digest
    after_code = screens.probe(sources)
    assert after_code != after_models and after_code != initial


def test_build_library_extension_preview_flag_overrides_account_principal(card_workspace):
    layout, writes, models = card_workspace
    accounts = layout.root / "accounts"
    _, analyst, _ = _mint(accounts)
    watches = WatchlistStore(accounts)
    watches.create(
        analyst,
        {"name": "Desk", "kind": "instruments", "items": ["SYN01884PBNZ"], "shared": True},
        now=NOW,
    )
    _portfolios(layout)
    _publish(layout, *writes, models_json=models)
    visible, run_meta = library._sqlite_library(layout, read_only=True)
    ctx = library.LibraryContext(
        watchlist_store=watches,
        principal=Principal(analyst, "account"),
        preview=True,
    )
    _, extended = library.build_library_extension(layout, visible, run_meta, ctx)
    assert extended["watchlists"] == []
    assert extended["portfolios"] == []
    assert extended["completeness"]["ridge-key"]["R"]["state"] == "Test preview"

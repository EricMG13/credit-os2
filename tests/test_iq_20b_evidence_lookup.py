"""Offline evidence lookups against frozen examples EX-20B-06 through EX-20B-09."""

import json
from contextlib import closing
from dataclasses import asdict, replace
from decimal import Decimal
from shutil import copyfile

import pytest
from test_iq_20a_readiness import _attach, _check, _pinned, _request, _update_run, no_external_calls
from test_iq_chat_v2_http import NOW, P, Q, _j, _new
from test_iq_cr1_http_hardening import _tool_deps
from test_p2_13_evidence_tools import projected

from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chat, chat_store, runner
from deploy_workflow.storage_core import external_authority
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from proof import iq_scripted_runtime as scripted
from react_frontend import admission, iq_tools, iq_tools_s2
from react_frontend.iq_evidence_tools import EvidenceToolDeps, build_registry

__all__ = ["no_external_calls", "projected"]
pytest_plugins = ["test_iq_chat_v2_http"]
_AS_OF = "2026-09-30"
_DIMS = {
    "scope": "instrument",
    "event_id": "EV-Q4",
    "event_date": _AS_OF,
    "period": "FY 2025",
    "instrument": "TLB",
    "terms_version": "DOC-X1",
}
_DECISION = {"direction": "Hold", "what_would_change": "New filings"}


def _invoke(c, sid, key, **dims):
    _, deps = _tool_deps(c)
    ctx = runner.ToolContext(c.sessions["admin"][0].id, sid, "public", ())
    tool = iq_tools_s2.tools(deps)[0]
    return json.loads(tool.run({"issuer_key": key, **dims}, ctx).text)


def _seal(c, projected):
    seed = projected.layout.runs / "case"
    target = c.layout.runs / "P1"
    target.mkdir(parents=True, exist_ok=True)
    for source in seed.glob("*.json"):
        copyfile(source, target / source.name)
    digest = next(seed.glob("delivery-*.json")).stem.removeprefix("delivery-")
    with closing(library_store.open_db(c.layout.engine / "library")) as db, db:
        db.execute("UPDATE runs SET manifest_sha256=?, as_of=? WHERE folder='P1'", (digest, _AS_OF))
    return digest


def _insert(db, table, owner, rows):
    db.executemany(
        f"INSERT INTO {table} (issuer_id, run_folder, run_digest, module, metric_key, period,"
        "value_exact, unit, currency, source_locator, lifecycle, updated_at)"
        " VALUES (?,?,?,'CP-2',?,?,?,'m','USD',?,'published',?)",
        [(*owner, *row, _AS_OF) for row in rows],
    )


@pytest.mark.parametrize("fact_count", [1])
def test_ex_20b_06_filing_boundary_and_ex_09_cite_reload(v2_service, projected):
    c = v2_service()
    s = _pinned(c, "DOC-X1")
    sid = s.rsplit("/", 1)[-1]
    digest = _seal(c, projected)
    _update_run(c, "P1", "1" * 64, **_DIMS, instruments=["TLB"])
    http = _check(c, s, P, **_DIMS)
    tool = _invoke(c, sid, P, **_DIMS)
    for key, expected in (("outcome", "use_run"), ("runFolder", "P1")):
        assert tool[key] == http[key] == expected
    assert set(tool["dimensions"].values()) == set(http["dimensions"].values()) == {"verified"}
    body = _request() | {
        "readinessReceiptId": tool["readiness_receipt_id"],
        "termsVersion": "DOC-X1",
    }
    assert _j(c, f"POST {s}/chains/plan", body)["evidenceOutcome"] == "use_run"
    assert _j(c, f"POST {s}/chains", body, 201)["evidenceOutcome"] == "use_run"
    shared = c.layout.root / "catalog"
    deps = EvidenceToolDeps(c.layout, admission.open_library_ro, admission.admitted_filter, shared)
    _, facts, _, search = (tool.run for tool in build_registry(deps).tools())
    ctx = runner.ToolContext(c.sessions["admin"][0].id, sid, "public", ())
    with closing(open_shared_catalog(shared)) as db, db:
        rows = [
            ("revenue", "FY2024", "1000", "FY2024 filing p. 21"),
            ("revenue", "FY2025", "1120", "FY2025 filing p. 21"),
            ("acquired_revenue", "FY2025", "70", "FY2025 filing p. 32"),
        ]
        _insert(db, "public_lib_facts", ("XP", "P1", digest), rows)
        passage = "2026-09-30 filing: Acquisition contributed USD 70m to FY2025 revenue."
        db.execute(
            "INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("acq", "XP", "P1", digest, "FY2025 filing", "32", passage),
        )
    args = {"run_folder": "P1", "issuer_key": P}
    wrong = replace(ctx, pinned=(chat.Pin(P, "P2", "0" * 64, "public"),))
    assert not json.loads(facts(args, wrong).text)["facts"]
    assert not json.loads(search({"query": "Acquisition"}, wrong).text)["passages"]
    rows = json.loads(facts(args, ctx).text)["facts"]
    amounts = {(f["metric_key"], f["period"]): Decimal(f["value_exact"]) for f in rows}
    base, reported = amounts["revenue", "FY2024"], amounts["revenue", "FY2025"]
    acquired = amounts["acquired_revenue", "FY2025"]
    assert (base, reported, acquired) == (1000, 1120, 70)
    assert {(f["currency"], f["unit"]) for f in rows} == {("USD", "m")}
    assert (reported / base - 1) * 100 == Decimal("12.0")
    assert ((reported - acquired) / base - 1) * 100 == Decimal("5.0")
    hit = search({"query": "Acquisition", "issuer_key": P}, ctx)
    assert passage in hit.text and json.loads(hit.text)["passages"][0]["page_ref"] == "32"
    assert hit.cites == (chat.Cite("FY2025 filing", "P1", _AS_OF),)
    with closing(open_shared_catalog(shared)) as db, db:
        db.execute("DELETE FROM public_lib_facts WHERE metric_key='acquired_revenue'")
        db.execute(
            "UPDATE fts_public_passages SET body=?",
            ("Acquisition included. Acquired revenue amount was not disclosed.",),
        )
    assert {row["metric_key"] for row in json.loads(facts(args, ctx).text)["facts"]} == {"revenue"}
    assert "Acquired revenue amount was not disclosed" in search({"query": "Acquisition"}, ctx).text
    _assert_reloaded_cites(c, s, ctx, hit.cites)


def _assert_reloaded_cites(c, s, ctx, cites):
    _attach(c, ctx.session_id, _j(c, f"GET {s}")["rev"], "public")
    store = chat_store.ChatStore(c.folder)
    with store.write() as db:
        db.execute("UPDATE files SET id=7 WHERE session_id=?", (ctx.session_id,))
    deps, _ = _tool_deps(c)
    att = iq_tools._read_attached_file_run(deps, {"file_id": 7}, ctx)
    with store.write() as db:
        session = chat.session(db, ctx.session_id)
        _, answer = chat.add_turn(
            db, session, text="Compare filings", pins=[], raise_private=False, now=NOW
        )
        db.execute(
            "UPDATE messages SET state='complete', cites=? WHERE id=?",
            (json.dumps([asdict(cite) for cite in cites + att.cites]), answer.id),
        )
    assert _j(c, f"GET {s}")["messages"][-1]["cites"] == [
        {"source": "FY2025 filing", "run": "P1", "asOf": _AS_OF, "fileId": None},
        {"source": "earnings.txt", "run": None, "asOf": None, "fileId": 7},
    ]


@pytest.mark.parametrize("fact_count", [1])
def test_evidence_lookup_requires_pinned_manifest_digest(v2_service, projected):
    c = v2_service(False)
    manifest_digest = _seal(c, projected)
    with closing(library_store.open_db(c.layout.engine / "library")) as db:
        row = library_store.get_run_row(db, "P1")
    assert row is not None
    delivery_digest = row["delivery_sha256"]
    assert delivery_digest and delivery_digest != manifest_digest
    shared = c.layout.root / "catalog"
    deps = EvidenceToolDeps(c.layout, admission.open_library_ro, admission.admitted_filter, shared)
    _, facts, _, search = (tool.run for tool in build_registry(deps).tools())
    passage = "Acquisition contributed USD 70m to FY2025 revenue."
    with closing(open_shared_catalog(shared)) as db, db:
        _insert(
            db,
            "public_lib_facts",
            ("XP", "P1", manifest_digest),
            [("acquired_revenue", "FY2025", "70", "FY2025 filing p. 32")],
        )
        db.execute(
            "INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("acq", "XP", "P1", manifest_digest, "FY2025 filing", "32", passage),
        )

    ctx = runner.ToolContext(c.sessions["admin"][0].id, "1" * 32, "public", ())
    fact_args = {"run_folder": "P1", "issuer_key": P}
    search_args = {"query": "Acquisition", "issuer_key": P}
    for digest in (delivery_digest, manifest_digest):
        live_ctx = replace(ctx, pinned=(chat.Pin(P, "P1", digest, "public"),))
        live_facts = json.loads(facts(fact_args, live_ctx).text)["facts"]
        live_passages = json.loads(search(search_args, live_ctx).text)["passages"]
        assert [row["value_exact"] for row in live_facts] == ["70"]
        assert [row["body"] for row in live_passages] == [passage]
    for digest in ("0" * 64, ""):
        stale_ctx = replace(ctx, pinned=(chat.Pin(P, "P1", digest, "public"),))
        stale_facts = json.loads(facts(fact_args, stale_ctx).text)["facts"]
        stale_passages = json.loads(search(search_args, stale_ctx).text)["passages"]
        assert (stale_facts, stale_passages) == ([], [])


@pytest.mark.parametrize("case", ["terms", "period", "running"])
def test_ex_20b_06_metadata_drift_and_recovery(v2_service, case):
    c = v2_service(False)
    script = scripted.Script([scripted.TurnStart("t"), scripted.Barrier("running")])
    c.serve(iq_client_factory=scripted.factory(lambda _: script))
    s = _pinned(c, "DOC-X1")
    req = _request("earnings-refresh") | {"mode": "auto"}
    start = f"POST {s}/chains"
    checked = {"termsVersion": "DOC-X1"} if case == "terms" else {}
    old = _check(c, s, P, **checked)["readinessReceiptId"]
    first = _j(c, start, req | {"readinessReceiptId": old}, 201)
    cont = f"{start}/{first['id']}/continue"
    advance = {"rev": first["rev"], "viewFirst": _DECISION}
    if case == "running":
        assert _j(c, cont, advance)["status"] == "running"
    change = {"terms_version": "DOC-X2"} if case == "terms" else {"period": "2026Q4"}
    _update_run(c, "P1", "1" * 64, **change)
    assert _j(c, start, req | {"readinessReceiptId": old}, 409)["error"] == "readiness_stale"
    fresh = _check(c, s, P)["readinessReceiptId"]
    if case == "running":
        assert _j(c, start, req | {"readinessReceiptId": fresh}, 409)["error"] == "readiness_stale"
        return
    assert _j(c, cont, advance, 409)["error"] == "readiness_stale"
    second = _j(c, start, req | {"readinessReceiptId": fresh}, 201)
    assert second["id"] != first["id"]
    equivalent = _check(c, s, P)["readinessReceiptId"]
    assert _j(c, start, req | {"readinessReceiptId": equivalent})["id"] == second["id"]
    with chat_store.ChatStore(c.folder).write() as db:
        key = "readiness_receipt:" + old
        row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        tampered = json.loads(row[0]) | {"outcome": "draft_run"}
        db.execute("UPDATE meta SET value=? WHERE key=?", (json.dumps(tampered), key))
    assert _j(c, start, req | {"readinessReceiptId": old}, 409)["error"] == "readiness_invalid"


def test_ex_20b_06_attachment_drift_and_revoked_grant(v2_service, monkeypatch, tmp_path):
    c = v2_service()
    sid, rev = _new(c)
    s = f"/sessions/{sid}"
    _update_run(c, "P2", "2" * 64, terms_version="DOC-P1")
    assert _check(c, s, P, termsVersion="DOC-X1")["outcome"] == "use_run_with_gap"
    ev = _check(c, s, Q)
    assert ev["outcome"] == "draft_run"
    req = _request("earnings-refresh", Q) | {
        "acceptPrivate": True,
        "readinessReceiptId": ev["readinessReceiptId"],
    }
    chain = _j(c, f"POST {s}/chains", req, 201)
    _attach(c, sid, rev, "public")
    assert _check(c, s, Q)["outcome"] == "use_files"
    assert _j(c, f"POST {s}/chains", req, 409)["error"] == "readiness_stale"
    cont = _j(c, f"POST {s}/chains/{chain['id']}/continue", {"rev": chain["rev"]}, 409)
    assert cont["error"] == "readiness_stale"
    authority = tmp_path / "evidence-authority.json"
    state = {
        "authority_revision": "fixture",
        "restore_generation": 0,
        "dated_at": "2020-01-01T00:00:00Z",
        "revoked_grants": [{"actor_id": c.sessions["admin"][0].id, "issuer_id": "XP"}],
    }
    authority.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setenv(external_authority.AUTHORITY_ENV, str(authority))
    http, tool = _check(c, s, P), _invoke(c, sid, P)
    assert http["runFolder"] is None and tool["runFolder"] is None
    assert http["outcome"] == tool["outcome"] == "use_files"


@pytest.mark.parametrize("fact_count", [40])
def test_ex_20b_07_crossed_rows_and_ex_08_combined_pages(projected):
    deps = projected
    _, facts, _, search = (tool.run for tool in build_registry(deps).tools())
    ctx = runner.ToolContext(7, "1" * 32, "private", ())
    case = deps.layout.runs / "case"
    seal = next(case.glob("delivery-*.json"))
    digest = seal.stem.removeprefix("delivery-")
    public_args = {"run_folder": "case", "issuer_key": "id:issuer"}
    with closing(open_shared_catalog(deps.shared_catalog_dir)) as db, db:
        db.execute("DELETE FROM public_lib_facts")
        public = [("revenue", "FY26", str(n), f"p{n:03d}") for n in reversed(range(40))]
        _insert(db, "public_lib_facts", ("issuer", "case", digest), public)
        for crossed in (("iss-b", "case", digest), ("issuer", "case", "wrong-digest")):
            _insert(db, "public_lib_facts", crossed, [("Debt", "FY26", "999", "wrong")])
            db.execute(
                "INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("crossed", *crossed, "wrong", "1", "Debt"),
            )
    with closing(open_host_private(deps.host_private_dir, shared_root=deps.layout.root)) as db, db:
        private = [("revenue", "FY26", str(n), f"p{n:03d}") for n in reversed(range(40, 65))]
        _insert(db, "private_lib_facts", ("issuer", "case", digest), private)
    page1 = json.loads(facts(public_args, ctx).text)
    page2 = json.loads(facts(public_args | {"offset": 50}, ctx).text)
    assert (len(page1["facts"]), page1["truncated"], page1["next_offset"]) == (50, True, 50)
    assert (len(page2["facts"]), page2["truncated"], page2["next_offset"]) == (15, False, None)
    combined = page1["facts"] + page2["facts"]
    assert [int(row["value_exact"]) for row in combined] == [*range(40, 65), *range(40)]
    invalid = [{"offset": -1}, {"limit": 0}, {"limit": 51}, {"limit": True}, {"issuer_key": 7}]
    assert all(facts(public_args | arg, ctx).text == "Invalid fact arguments." for arg in invalid)
    hits = {"query": "Debt", "issuer_key": "id:issuer"}
    assert len(json.loads(search(hits, ctx).text)["passages"]) == 2
    for key, folder in (("id:issuer", "B1"), ("id:iss-b", "case")):
        pinned = replace(ctx, pinned=(chat.Pin(key, folder, digest, "public"),))
        assert not json.loads(facts(public_args, pinned).text)["facts"]
        assert not json.loads(search(hits, pinned).text)["passages"]
    assert not json.loads(facts(public_args | {"issuer_key": "id:iss-b"}, ctx).text)["facts"]
    assert not json.loads(search(hits | {"issuer_key": "id:iss-b"}, ctx).text)["passages"]
    seal.write_text("{}", encoding="utf-8")
    assert facts(public_args, ctx).text == '{"facts": [], "truncated": false}'


@pytest.mark.parametrize("fact_count", [1])
def test_latest_pin_and_issuer_filter_before_passage_limit(projected):
    root = projected.layout.runs
    path = projected.layout.engine / "library"
    with closing(library_store.open_db(path)) as db:
        seed = library_store.get_run_row(db, "case")
        assert seed is not None
        original = {key: seed[key] for key in library_store.RunRow.__annotations__}
        digest = original["manifest_sha256"]
        writes = []
        for key, folder, date in (("XP", "P1", _AS_OF), ("XP", "P2", None), ("XQ", "Q1", _AS_OF)):
            target = root / folder
            target.mkdir()
            for source in (root / "case").glob("*.json"):
                copyfile(source, target / source.name)
            row = library_store.RunRow(
                **(
                    original
                    | {
                        "folder": folder,
                        "run_key": folder,
                        "issuer_id": key,
                        "as_of": date,
                    }
                )
            )
            writes.append(library_store.RunWrite(row, {}))
        library_store.upsert_runs_atomic(db, upserts=writes, remove_folders=[], meta_updates={})
    shared = projected.shared_catalog_dir
    _, facts, _, search = (tool.run for tool in build_registry(projected).tools())
    pins = tuple(chat.Pin(P, folder, digest, "public") for folder in ("P1", "P2"))
    ctx = runner.ToolContext(7, "1" * 32, "public", pins)
    insert = "INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)"
    with closing(open_shared_catalog(shared)) as db, db:
        for key, folder in (("XP", "P1"), ("XP", "P2"), ("XQ", "Q1"), ("XP", "Q1")):
            _insert(
                db, "public_lib_facts", (key, folder, digest), [("revenue", "FY25", "1120", folder)]
            )
        db.executemany(
            insert,
            [(f"q-{i}", "XQ", "Q1", digest, "Unrelated", "5", "Debt Debt Debt") for i in range(105)]
            + [
                ("p1", "XP", "P1", digest, "Stale", "5", "Debt Debt"),
                ("p2", "XP", "P2", digest, "Target", "6", "Debt"),
                ("q-crossed", "XP", "Q1", digest, "Crossed", "5", "Debt"),
            ],
        )
    query = {"query": "Debt", "issuer_key": P}
    unpinned = search(query, replace(ctx, pinned=()))
    assert {cite for cite in unpinned.cites} == {
        chat.Cite("Stale", "P1", _AS_OF),
        chat.Cite("Target", "P2", None),
    }
    for folder in ("P1", "P2", "Q1"):
        rows = json.loads(facts({"run_folder": folder, "issuer_key": P}, ctx).text)["facts"]
        assert [row["run_folder"] for row in rows] == (["P2"] if folder == "P2" else [])
    hit = search(query, ctx)
    assert [(row["run_folder"], row["as_of"]) for row in json.loads(hit.text)["passages"]] == [
        ("P2", None)
    ]
    assert hit.cites == (chat.Cite("Target", "P2", None),)


@pytest.mark.parametrize("missing", ["snapshot", "chain_binding"])
def test_pre_wave_receipt_requires_fresh_issuance(v2_service, missing):
    c = v2_service()
    path = _pinned(c, "DOC-X1")
    rid = _check(c, path, P)["readinessReceiptId"]
    request = _request("earnings-refresh") | {"readinessReceiptId": rid}
    chain = _j(c, f"POST {path}/chains", request, 201)
    key = (
        f"readiness_snapshot:{rid}"
        if missing == "snapshot"
        else f"chain_readiness_receipts:{chain['id']}"
    )
    with chat_store.ChatStore(c.folder).write() as db:
        db.execute("DELETE FROM meta WHERE key = ?", (key,))
    if missing == "snapshot":
        for suffix in ("/plan", ""):
            reply = _j(c, f"POST {path}/chains{suffix}", request, 409)
            assert reply["error"] == "readiness_stale"
    reply = _j(c, f"POST {path}/chains/{chain['id']}/continue", {"rev": chain["rev"]}, 409)
    assert reply["error"] == "readiness_stale"
    assert _j(c, f"GET {path}/chains")["chains"] == [chain]

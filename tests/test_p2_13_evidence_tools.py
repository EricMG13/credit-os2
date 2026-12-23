"""Focused regressions for exact figures and live evidence authority."""

import ast
import json
import os
from contextlib import closing
from dataclasses import replace
from decimal import Decimal, localcontext
from hashlib import sha256
from pathlib import Path

import pytest

import react_frontend.iq_evidence_tools.compare_figures as comparison
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import evidence, rv_tools, signal_carry
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import admission
from react_frontend.iq_evidence_tools import (
    EVIDENCE_TOOL_NAMES,
    EvidenceToolDeps,
    build_registry,
    search_signal_passages,
)

_CTX = ToolContext(7, "1" * 32, "public", ())
_ARGS = {"run_folder": "case"}


def test_comparison_exact_under_low_precision() -> None:
    tree = ast.parse(Path(comparison.__file__).read_bytes())
    imports = [ast.dump(n) for n in ast.walk(tree) if isinstance(n, ast.Import | ast.ImportFrom)]
    assert all("rv_tools" not in node and "signal_tools" not in node for node in imports)
    assert comparison._DESK_COLUMNS == rv_tools.DESK_COLUMNS
    row = {"issuer": "Issuer", "metric": " NET  leverage ", "period": "FY26", "unit": "x"}
    with localcontext() as ctx:
        ctx.prec = 3
        result = comparison.compare_figures(
            "net leverage", [row | {"value": n} for n in ("10000.00001", "0.00002")]
        )
    assert result["median"] == Decimal("5000.000015")
    for invalid in (True, 4.2, "NaN", "Infinity"):
        with pytest.raises((TypeError, ValueError)):
            comparison.compare_figures("net leverage", [row | {"value": invalid}])


def test_structured_evidence_and_legacy_cutoff() -> None:
    run = evidence.EvidenceRun("case", "seal", "2026-11-30", "FY26", None, None, "public")
    legacy = evidence.EvidenceQuery("Earnings", "FY26", None, None, "2026-10-30")
    assert evidence.check_evidence(legacy, run, ()).outcome == "use_run"
    query = replace(legacy, scope="issuer", event_id="earnings-Q3")
    run = replace(run, scope="issuer", event_date="2026-10-31")
    result = evidence.check_evidence(query, run, ())
    assert result.dimensions == {
        "scope": "verified",
        "event_date": "mismatch",
        "event_id": "not_recorded",
        "period": "verified",
        "instrument": "not_applicable",
        "terms_version": "not_applicable",
    }
    assert result.outcome == "use_run_with_gap"
    assert evidence.check_evidence(legacy, None, ()).dimensions["scope"] == "not_supplied"


@pytest.fixture
def projected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fact_count: int) -> EvidenceToolDeps:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    layout = Layout(tmp_path / "root")
    folder = layout.runs / "case"
    folder.mkdir(parents=True)
    seal = (
        b'{"signal_authority_schema":"signal_authority/1","signal_authority":'
        b'{"schema":"signal_authority/1","signal_store_id":null,"items":[]}}'
    )
    digest = sha256(seal).hexdigest()
    (folder / f"delivery-{digest}.json").write_bytes(seal)
    completion = {"kind": "cpos-markdown-delivery/1", "delivery_manifest_sha256": digest}
    receipt = json.dumps(completion).encode()
    receipt_sha = sha256(receipt).hexdigest()
    (folder / f"completed-{receipt_sha}.json").write_bytes(receipt)
    row = library_store.RunRow(
        folder="case",
        run_key="case",
        issuer_key="issuer",
        issuer_name="Issuer",
        case_kind="public",
        publication_verified=1,
        latest=1,
        delivery_sha256="d" * 64,
        workflow_sha256=digest,
        completion_sha256=receipt_sha,
        manifest_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json="{}",
        run_summary_json="{}",
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at="now",
    )
    with closing(library_store.open_db(layout.engine / "library", create=True)) as db:
        library_store.upsert_runs_atomic(
            db, upserts=[library_store.RunWrite(row, {})], remove_folders=[], meta_updates={}
        )
    shared, private = layout.root / "catalog", tmp_path / "private"
    with closing(open_shared_catalog(shared)) as catalog, catalog:
        catalog.executemany(
            "INSERT INTO public_lib_facts (issuer_id, run_folder, run_digest, module, metric_key, "
            "period, value_exact, lifecycle, source_locator, updated_at) "
            "VALUES ('issuer', 'case', ?, 'CP-2', 'revenue', 'FY26', ?, ?, 'p1', 'now')",
            [(digest, "91", "revoked"), *[(digest, "0.00", "published")] * fact_count],
        )
        passage = ("p1", "issuer", "case", digest, "OM", "1", "Debt")
        catalog.execute("INSERT INTO fts_public_passages VALUES (?, ?, ?, ?, ?, ?, ?)", passage)
    with closing(open_host_private(private, shared_root=layout.root)) as host, host:
        host.execute("INSERT INTO deal_entitlements VALUES ('issuer', 7, 'private_read', 1, 'now')")
        passage = ("p2", "issuer", "case", digest, "OM", "2", "Debt")
        host.execute("INSERT INTO fts_private_passages VALUES (?, ?, ?, ?, ?, ?, ?)", passage)
    open_ro, admitted = admission.open_library_ro, admission.admitted_filter
    return EvidenceToolDeps(layout, open_ro, admitted, shared, private)


@pytest.mark.parametrize("fact_count", [1, 50, 51])
def test_registry_reads_live_projections(projected: EvidenceToolDeps, fact_count: int) -> None:
    registry = build_registry(projected)
    assert registry.names() == EVIDENCE_TOOL_NAMES
    _, facts, listing, search = (tool.run for tool in registry.tools())
    seal = next((projected.layout.runs / "case").glob("delivery-*.json"))
    manifest = seal.stem.removeprefix("delivery-")
    runs = json.loads(listing({}, _CTX).text)["runs"]
    assert [(r["run_folder"], r["run_digest"]) for r in runs] == [("case", manifest)]
    payload = json.loads(facts(_ARGS, _CTX).text)
    assert [r["value_exact"] for r in payload["facts"]] == ["0.00"] * min(fact_count, 50)
    assert payload["truncated"] is (fact_count > 50)
    public = search({"query": "Debt"}, _CTX)
    private = search({"query": "Debt"}, replace(_CTX, label="private"))
    outsider = search({"query": "Debt"}, replace(_CTX, account_id=8, label="private"))
    assert public.label == outsider.label == "public" and public == outsider
    assert private.label == "private" and len(json.loads(private.text)["passages"]) == 2
    assert json.loads(search({"query": "Debt OR Foreign*"}, _CTX).text)["passages"] == []
    seal.write_text("{}", encoding="utf-8")
    assert json.loads(facts(_ARGS, _CTX).text) == {"facts": [], "truncated": False}
    assert json.loads(search({"query": "Debt"}, _CTX).text)["passages"] == []


def test_signal_witness_precedes_catalog_read(tmp_path: Path) -> None:
    deps = EvidenceToolDeps(
        Layout(tmp_path), admission.open_library_ro, admission.admitted_filter, tmp_path
    )
    with pytest.raises(signal_carry.NoLongerPermitted):
        search_signal_passages(deps, "Debt")

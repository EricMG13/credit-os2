"""Exercise receipt-bound deal fields with the ordinary offline producer."""

import importlib.util
import json
import re
import shutil
import socket
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

import pytest
from library_fixtures import make_run, rewrite_completion, with_changes
from test_credit_snapshot_html import assets as snapshot_assets
from test_p4_01d_snapshot_library_payloads import _analysis_run

from deploy_vii.context import load_context
from deploy_workflow import (
    analysis_projection,
    changes,
    credit_snapshot,
    library_index,
    update_library,
)
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from proof import DUMMY_KEY
from react_frontend import deliverables, library, routes_deliverables

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "proof" / "syn-k3"
HOLD = "Deal fields for new-issue runs are not released yet."
UNPROVED = "The sealed run could not be verified."
FIELDS = ("trust_strip", "tranche_proposals")
LEAKS = ("1.6666", "43.3333", "Indicative (Talk)")
CASES = ("P", "E", "SEC", "RES", "EARN", "HOLD", "PUB", "OPEN", "N2", "PUBLIC_SEC")
FINAL_CASES = {"E", "SEC", "RES", "EARN", "PUBLIC_SEC", "PLAIN"}


def _package(work: Path, case: str) -> list[str]:
    final = case in FINAL_CASES
    name = "K3-E" if final else "K3-P"
    context = json.loads((FROZEN / f"context-{name}.json").read_bytes())
    run = context["run"]
    if case in {"SEC", "PUBLIC_SEC"}:
        run.update(run_type="secondary", deal_stage="secondary")
    if case in {"RES", "EARN", "PLAIN"}:
        run.update(run_type="earnings" if case == "EARN" else "research", deal_stage="")
    if case == "EARN":
        run.update(current_period="fy-2025", prior_period="fy-2024")
    if case in {"PUB", "PUBLIC_SEC"}:
        run["case_kind"] = "public"
    if case == "OPEN":
        del run["deal_stage"]
    (work / "context.json").write_text(json.dumps(context), encoding="utf-8")
    sources = work / "sources"
    sources.mkdir()
    numbers = ("02", "11", "12", "13") if final else ("01", "02", "03", "04")
    for number in numbers:
        shutil.copy(FROZEN / f"SYN-K3-{number}.txt", sources)
    if case != "PLAIN":
        market = "SYN-K3-15" if final else "SYN-K3-05"
        shutil.copy(FROZEN / market, sources / "valuation-market.json")
    lead = ["CP-1A"] if case == "N2" else ["CP-2", "CP-3"]
    return [*lead, "CP-4", "CP-4B", "CP-5"]


def _answers(work: Path, case: str) -> None:
    edits = json.loads((FROZEN / "package-edits.json").read_bytes())
    overlay = edits["K3-E" if case in FINAL_CASES else "K3-P"]
    if case == "N2":
        overlay = edits["K3-N2"]
    if case in {"SEC", "PUBLIC_SEC"}:
        line = (FROZEN / "CP-0.md").read_text(encoding="utf-8").splitlines()[1]
        prefix, raw = line.split(": ", 1)
        coverage = json.loads(raw)
        facts = coverage["facts"]
        facts["core_1"] = facts["core_2"]
        for key in ("core_2", "core_3", "core_4", "supporting_1", "supporting_2", "supporting_3"):
            facts[key] = None
        del facts["supporting_4"]
        table = {key: value for key, value in overlay["CP-0"].items() if key not in line}
        new = json.dumps(coverage, separators=(",", ":"))
        overlay["CP-0"] = {line: f"{prefix}: {new}", **table}
    if case == "HOLD":
        front = "---\nreadiness_blockers:"
        overlay["CP-3"] = {front: "---\ncommittee_status: Restricted\nreadiness_blockers:"}
    (work / "overlay.json").write_text(json.dumps(overlay), encoding="utf-8")


def _produce(work: Path, case: str) -> Layout:
    work.mkdir()
    modules = _package(work, case)
    _answers(work, case)
    layout = Layout(work / "root")
    layout.runs.mkdir(parents=True)
    filing = work / "sources" / "SYN-K3-02.txt"
    argv = ["--config", "copilot-sol-medium", "--prior", "none", "--no-library", "--live"]
    argv.extend(["--max-turns", "2"])
    argv.extend(["--context", str(work / "context.json"), "--sources", str(filing.parent)])
    argv.extend(["--modules", *modules, "--out", str(layout.runs / case.lower())])
    argv.extend(["--ruling", str(ROOT / "docs/rulings/2026-11-11-run-start-submit.md")])
    env = {
        "COPILOT_CLI_PATH": __file__,
        "COPILOT_GITHUB_TOKEN": DUMMY_KEY,
        "CREDIT_OS_PROOF_HANDOFFS": str(work.parent / "answers"),
        "CREDIT_OS_PROOF_HANDOFF_OVERLAY": str(work / "overlay.json"),
    }
    spec = importlib.util.spec_from_file_location("k3_launcher", ROOT / "proof/launcher.py")
    assert spec is not None and spec.loader is not None
    launcher = importlib.util.module_from_spec(spec)
    digest = sha256(filing.read_bytes()).hexdigest()
    with patch.dict("os.environ", env):
        spec.loader.exec_module(launcher)
        with (
            patch.object(launcher, "verify_case", return_value=digest),
            patch.object(launcher, "FILING", filing),
            patch.object(socket.socket, "connect", launcher.reject_network),
            patch.object(socket.socket, "connect_ex", launcher.reject_network),
            patch.object(socket, "getaddrinfo", launcher.reject_network),
        ):
            assert launcher.run_engine(argv) == 0
    with patch.object(analysis_projection, "RELEASE_PRIMARY_DEALS", True, create=True):
        library_result = update_library.update_library(layout.engine, write_legacy_data_js=True)
        assert not library_result.excluded
    return layout


def packages(root: Path, cases: tuple[str, ...]) -> dict[str, Layout]:
    answers = root / "answers"
    answers.mkdir()
    for source in FROZEN.glob("CP-*.md"):
        name = "CP-4-structural.md" if source.stem == "CP-4" else source.name
        shutil.copy(source, answers / name)
    return {case: _produce(root / case, case) for case in cases}


@pytest.fixture(scope="module")
def published(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Layout]:
    return packages(tmp_path_factory.mktemp("deals"), tuple(c for c in CASES if c != "N2"))


def _copy(source: Layout, tmp_path: Path) -> Layout:
    return Layout(shutil.copytree(source.root, tmp_path / "root"))


def _snapshot(layout: Layout, folder: str, assets: Path, query: str = "") -> dict[str, Any]:
    path = f"/connected/deliverables/{folder}/credit-snapshot.html"
    match = deliverables.SNAPSHOT.fullmatch(path)
    assert match is not None
    reply = routes_deliverables._deliverable_reply(
        match, layout, deliverables.Serving(query=query, assets_dir=assets)
    )
    assert reply.status == 200
    pattern = rb'id="credit-snapshot-data" type="application/json">(.*?)</script>'
    data = re.search(pattern, reply.body)
    assert data is not None
    result: dict[str, Any] = json.loads(data[1])
    return result


def _rows(layout: Layout, folder: str) -> Iterator[dict[str, Any]]:
    for target in (folder, None):
        encoded, _ = routes_deliverables._visible_scope(layout, target)
        yield next(iter(json.loads(encoded)["workspace"]["runs"].values()))
    yield next(iter(library.library_index_reply(layout).body["workspace"]["runs"].values()))


def _no_score(data: dict[str, Any]) -> dict[str, Any]:
    card = dict(data["kpis"]["creditScore"])
    trace = data["sources"]["traceById"][card.pop("traceId")]
    assert trace["kind"] == "gap"
    assert trace["reason"] == data["deal_hold"]
    assert card == {
        "value": None,
        "display": "–",
        "unit": None,
        "subline": [],
        "modelRef": None,
    }
    reply = json.dumps(data)
    assert "No Credit Score: the run has no credit scorecard." not in reply
    assert "The scorecard is not available." not in reply
    score = data["recommendations"]["creditScore"]
    assert score == {
        "score": None,
        "scoreName": None,
        "scoredCount": 0,
        "totalFactors": 17,
        "mean": None,
        "floored": False,
        "floorReason": None,
        "gaps": [],
    }
    sources = data["sources"]
    (entry,) = [
        row
        for row in sources["register"]
        if row["block"] == row["row"] == "Credit Score" and row["column"] == "Value"
    ]
    assert entry["kind"] == "gap"
    for trace in sources["traceById"].values():
        for operand in trace["operands"]:
            if operand["label"] == "Credit Score":
                assert operand["value"] is None
    return entry


def _held(data: dict[str, Any], reason: str) -> None:
    assert data["deal_hold"] == reason
    assert not any(data.get(field) for field in (*FIELDS, "trust_inputs", "valuation_inputs"))
    assert not any(value in json.dumps(data) for value in LEAKS)
    if "kpis" in data:
        entry = _no_score(data)
        assert entry["written"] == reason
        card = data["kpis"]["creditScore"]
        assert data["sources"]["traceById"][card["traceId"]]["reason"] == reason


@pytest.mark.parametrize("case", ["E", "SEC"])
def test_comparison_hides_both_scores(
    published: dict[str, Layout], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    layout = _copy(published[case], tmp_path)
    current = layout.runs / case.lower()
    inputs = _sealed_inputs(current)
    run = inputs.context.run
    earlier = Path(shutil.copytree(published["P"].runs / "p", layout.runs / "p"))
    before = _sealed_inputs(earlier).handoffs()
    prior = changes.PriorRun(
        folder="p",
        run_id=library_index.workflow_run(earlier)[2]["run_id"],
        as_of="2026-12-08",
        pathway="custom",
        earlier_format=False,
        issuer_id="syn-0417",
        case_kind="synthetic",
        methods_changed=(),
        started_at=None,
        modules=tuple(before),
        selection="explicit",
        phase_selection={"CP-4": ("CP-4B",)},
    )
    pack = changes.pack_builder(
        prior,
        run.as_of,
        run.pathway,
        "explicit",
        history=[changes.history_snapshot(prior, before)],
        current_run=current.name,
        issuer_id=inputs.context.identity.issuer_id,
        case_kind=run.case_kind,
        phase_selection=inputs.workflow["run"]["phase_selection"],
    )({f"prior/{name}.md": raw for name, raw in before.items()}, inputs.handoffs())
    with_changes(current, pack=pack)
    result = update_library.update_library(layout.engine)
    assert not result.excluded
    with closing(library_store.open_db(layout.engine / "library")) as db:
        payload = library_store.get_run_payload(db, current.name)
        assert payload is not None
        earlier_row, current_row = payload["run"]["changes"]["pack"]["run_history"]
        assert earlier_row["run"] == "p"
        assert earlier_row["scorecard_avg"] is None
        assert earlier_row["scorecard_gap"] == (
            "No Credit Score: 9 of 17 factors are scored and 12 are needed."
        )
        assert current_row["scorecard_avg"] == "3.00"
    for enabled, target in product((False, True), (current.name, None)):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", enabled)
        encoded, _ = routes_deliverables._visible_scope(layout, target)
        rows = json.loads(encoded)["workspace"]["runs"].values()
        (record,) = [row for row in rows if row["folder"] == current.name]
        if case == "E" and not enabled:
            assert record["deal_hold"] == HOLD
        else:
            assert "deal_hold" not in record
        history = record["changes"]["pack"]["run_history"]
        assert [row["run"] for row in history] == ["p", current.name]
        for row in history:
            assert "scorecard_avg" not in row
            assert "scorecard_gap" not in row


def _sealed_inputs(folder: Path) -> analysis_projection.SealedInputs:
    _, workflow, _ = library_index.workflow_run(folder)
    digest = workflow["sources"]["context"]["sha256"]
    context = load_context(library_index.read_pinned(folder, f"inputs/{digest}", digest))
    delivery = library_index.verified_delivery(folder, library_index.report_completion(folder))
    return analysis_projection.SealedInputs(folder, workflow, delivery, context)


def _check_strip(strip: dict[str, Any], case: str, primary: bool) -> None:
    evidence = strip["evidence"]
    assert evidence["band"] == ("Preliminary" if primary else "Sparse")
    assert (evidence["core_present"], evidence["core_due"]) == (4 if primary else 1, 4)
    assert (evidence["supp_present"], evidence["supp_due"]) == (0, 4 if primary else 3)
    assert strip["grounding"]["band"] == "Weak"
    assert strip["grounding"]["verified_assessable"] == 0
    assert strip["grounding"]["assessable"] == (239 if primary else 242)
    assert strip["readiness"]["band"] == "Not Decidable"
    assert strip["readiness"]["conditional_count"] == (2 if primary else 1)
    if case in {"SEC", "PUBLIC_SEC"}:
        assert evidence["deal_stage"] == "secondary"


def _shown(data: dict[str, Any], case: str) -> None:
    assert data.get("deal_hold") != HOLD
    if case in {"SEC", "PUBLIC_SEC", "RES", "EARN"}:
        assert "deal_hold" not in data
    primary = case in {"P", "OPEN", "HOLD"}
    if case == "E":
        assert data["trust_strip"]
    elif case in {"RES", "EARN"}:
        assert "trust_strip" not in data
    else:
        _check_strip(data["trust_strip"], case, primary)
    if case == "HOLD":
        assert "tranche_proposals" not in data
        if "kpis" in data:
            _no_score(data)
        elif "actionTreatment" in data:
            assert "owner restricted" in data["actionTreatment"]["CP-3"]["reason"]
        return
    if case in {"SEC", "PUBLIC_SEC", "RES", "EARN"} and "kpis" in data:
        credit = data["recommendations"]["creditScore"]
        assert data["kpis"]["creditScore"]["value"] == "3"
        assert (credit["score"], credit["scoredCount"], credit["totalFactors"]) == (3, 12, 17)
    assert "deal_hold" not in data
    (proposal,) = data["tranche_proposals"]
    if case != "E":
        assert proposal["instrument_id"] == "Alder tranche A"
    assert proposal["uncapped_call"] == "Hold"
    score = proposal["credit_score"]
    assert score["status"] == ("Provisional" if primary else "Full")
    assert score["scored_count"] == (9 if primary else 12)
    assert score["total_factors"] == 17
    value = proposal["valuation"]
    assert value["valuation_band"] == "Fair"
    if case != "E":
        assert score["composite_score"] == "3.00"
        assert value["peer_issuer_count"] == 5
    if primary:
        assert value["indicative_badge"] == "Indicative (Talk)"
        precision = Decimal("0.000001")
        assert Decimal(value["spread_diff_bps"]).quantize(precision) == Decimal("1.666667")
        assert Decimal(value["wide_diff_bps"]).quantize(precision) == Decimal("43.333333")
        assert value["wide_band"] == "Cheap"
    else:
        assert value["spread_diff_bps"] == "20"
        assert not value.get("indicative_badge") and not proposal["provisional"]
        assert not proposal.get("indicative_badge")


@pytest.mark.parametrize("case", [case for case in CASES if case != "N2"])
def test_receipted_routes(
    published: dict[str, Layout], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    layout = _copy(published[case], tmp_path)
    folder = case.lower()
    assets = snapshot_assets(tmp_path, js="", css="")
    library.clear_meta_cache()
    with (
        patch.object(library, "_run_library_meta", wraps=library._run_library_meta) as miss,
        patch.object(deliverables, "_build_html", wraps=deliverables._build_html) as build,
        patch.object(
            deliverables.credit_snapshot_html,
            "render_html",
            wraps=deliverables.credit_snapshot_html.render_html,
        ) as render,
    ):
        for index, enabled in enumerate((True, True, False, True, False, True)):
            if index >= 4:
                library.clear_meta_cache()
            monkeypatch.setattr(
                analysis_projection, "RELEASE_PRIMARY_DEALS", enabled, raising=False
            )
            rows = list(_rows(layout, folder))
            rows.append(_snapshot(layout, folder, assets))
            assert render.call_count - build.call_count == index + 1
            rows.append(_snapshot(layout, folder, assets, "download=1"))
            for data in rows:
                if case == "PUB" or (not enabled and case in {"P", "E", "HOLD", "OPEN"}):
                    _held(data, HOLD)
                else:
                    _shown(data, case)
            assert miss.call_count == 1
            if index == 1:
                assert build.call_count == 1
                with closing(library_store.open_db(layout.engine / "library")) as db:
                    cached = db.execute("SELECT payload_zlib FROM run_cache").fetchone()
                    assert cached is not None
                    assert cached[0]
            if case == "P" and index == 2:
                assert build.call_count == 2
        assert build.call_count == (2 if case in {"P", "E", "HOLD", "OPEN"} else 1)
    if case == "P":
        copy = _copy(published[case], tmp_path / "stored")
        _alter(copy, "copy", "primary")
        for data in _rows(copy, folder):
            _shown(data, case)


@pytest.mark.parametrize("stopped", ["CP-3", "CP-2", "market"])
def test_method_stop_keeps_strip_and_withholds_tranches(
    published: dict[str, Layout], monkeypatch: pytest.MonkeyPatch, stopped: str
) -> None:
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    inputs = _sealed_inputs(published["P"].runs / "p")
    handoffs = inputs.handoffs()
    if stopped == "market":
        workflow = dict(inputs.workflow)
        del workflow["valuation_market"]
        inputs = replace(inputs, workflow=workflow)
    else:
        handoffs[stopped] = b"---\nmodule_status: Blocked\n---\n"
    result = analysis_projection.project_analysis(inputs, handoffs)
    if stopped == "CP-3":
        assert result["deal_hold"] == "The instrument assessment was stopped before completion."
    else:
        assert result["deal_hold"] == (
            "The credit scorecard or the market prices for this run are missing or could "
            "not be used, so no score or call is given."
        )
    assert result["trust_strip"]
    assert "tranche_proposals" not in result


def test_secondary_without_scorecard_has_no_deal_hold(published: dict[str, Layout]) -> None:
    inputs = _sealed_inputs(published["SEC"].runs / "sec")
    handoffs = {name: raw for name, raw in inputs.handoffs().items() if name != "CP-2"}
    assert inputs.context.run.run_type == "secondary"
    assert "deal_hold" not in analysis_projection.project_analysis(inputs, handoffs)


def test_public_claim(
    published: dict[str, Layout], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = _copy(published["PUB"], tmp_path)
    _alter(copy, "public", "primary")
    assets = snapshot_assets(tmp_path, js="", css="")
    for enabled in (False, True):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", enabled, raising=False)
        for data in _rows(copy, "pub"):
            _held(data, HOLD)
        _held(_snapshot(copy, "pub", assets), HOLD)


def _alter(layout: Layout, state: str, claim: str) -> None:
    folder = "pub" if state == "public" else "p"
    directory = layout.engine / "library"
    with closing(library_store.open_db(directory)) as db:
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
        assert row is not None and payload is not None
        record = payload["run"]
        summary = json.loads(row["run_summary_json"])
        delivery = summary["_publisher"]["delivery"]
        if state in {"stored", "fallback"}:
            del summary["_publisher"]["delivery"]
        elif state == "bad_digest":
            delivery["delivery_sha256"] = "0" * 64
        elif state == "altered":
            workflow = layout.runs / folder / "workflow.json"
            workflow.write_bytes(workflow.read_bytes() + b"\n")
        if state == "fallback":
            for field in FIELDS:
                del record[field]
            inputs = _analysis_run()
            record["trust_inputs"] = inputs["trust_inputs"]
            record["valuation_inputs"] = inputs["valuation_inputs"]
        elif state != "public":
            record["tranche_proposals"][0]["instrument_id"] = "STORED COPY"
        kind = "synthetic" if claim else None
        record.update(case_kind=kind, caseKind=kind, run_type=claim, runType=claim)
        for publisher in (summary["_publisher"], payload["_publisher"]):
            publisher["listing"].update(case_kind=kind, run_type=claim)
        if state != "public":
            field = "trust_inputs" if state == "fallback" else "trust_strip"
            stage = {"primary": "marketed", "secondary": "secondary"}.get(claim)
            record[field]["evidence"]["deal_stage"] = stage
        record["_analysis_receipt"] = True
        if state in {"stored", "fallback"}:
            path = directory / "data.js"
            script = path.read_text(encoding="utf-8").strip()
            legacy = json.loads(script.removeprefix("window.CREDIT_OS_DATA=")[:-1])
            legacy["workspace"]["runs"][row["run_key"]] = record
            path.write_text(f"window.CREDIT_OS_DATA={json.dumps(legacy)};", encoding="utf-8")
        db.execute("UPDATE runs SET case_kind=?, run_summary_json=?", (kind, json.dumps(summary)))
        db.execute("UPDATE run_payloads SET payload_zlib=?", (library_store._pack(payload),))


@pytest.mark.parametrize("state", ["stored", "fallback", "bad_digest", "altered"])
@pytest.mark.parametrize("claim", ["primary", "secondary", ""])
def test_unproved_rows(
    published: dict[str, Layout],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    state: str,
    claim: str,
) -> None:
    layout = _copy(published["P"], tmp_path)
    _alter(layout, state, claim)
    assets = snapshot_assets(tmp_path, js="", css="")
    stores = (False, True) if state in {"stored", "fallback"} else (False,)
    for legacy in stores:
        if legacy:
            library_store.db_path(layout.engine / "library").unlink()
        for enabled in (False, True):
            monkeypatch.setattr(
                analysis_projection, "RELEASE_PRIMARY_DEALS", enabled, raising=False
            )
            for data in _rows(layout, "p"):
                _held(data, UNPROVED)
            if state == "altered":
                _held(_snapshot(layout, "p", assets), UNPROVED)
                _held(_snapshot(layout, "p", assets, "download=1"), UNPROVED)


def _context_path(layout: Layout) -> Path:
    folder = layout.runs / "p"
    _, workflow, _ = library_index.workflow_run(folder)
    return folder / "inputs" / workflow["sources"]["context"]["sha256"]


@pytest.mark.parametrize("source", ["context", "market"])
@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_unreadable_context(
    published: dict[str, Layout],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
    source: str,
) -> None:
    layout = _copy(published["P"], tmp_path)
    assets = snapshot_assets(tmp_path, js="", css="")
    path = _context_path(layout)
    if source == "market":
        inputs = _sealed_inputs(layout.runs / "p")
        path = inputs.folder / inputs.workflow["valuation_market"]["path"]
    original = path.read_bytes()
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b" " + original[1:])
    for enabled in (False, True):
        monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", enabled, raising=False)
        reason = HOLD if source == "market" and not enabled else UNPROVED
        for data in _rows(layout, "p"):
            _held(data, reason)
        for query in ("", "download=1"):
            _held(_snapshot(layout, "p", assets, query), reason)
    path.write_bytes(original)
    for data in _rows(layout, "p"):
        _shown(data, "P")
    for query in ("", "download=1"):
        _shown(_snapshot(layout, "p", assets, query), "P")


def _stored_run(layout: Layout, folder: str) -> dict[str, Any]:
    with closing(library_store.open_db(layout.engine / "library")) as db:
        payload = library_store.get_run_payload(db, folder)
        assert payload is not None
        record: dict[str, Any] = payload["run"]
        return record


def test_lost_context_without_extract(tmp_path: Path) -> None:
    layout = packages(tmp_path, ("PLAIN",))["PLAIN"]
    assets = snapshot_assets(tmp_path, js="", css="")
    inputs = _sealed_inputs(layout.runs / "plain")
    path = inputs.folder / "inputs" / inputs.workflow["sources"]["context"]["sha256"]
    original = path.read_bytes()
    for data in _rows(layout, "plain"):
        assert not any(field in data for field in (*FIELDS, "deal_hold"))
    path.unlink()
    for data in _rows(layout, "plain"):
        _held(data, UNPROVED)
    _held(_snapshot(layout, "plain", assets), UNPROVED)
    path.write_bytes(original)
    for data in _rows(layout, "plain"):
        assert "deal_hold" not in data
    assert "deal_hold" not in _snapshot(layout, "plain", assets)

    other = Layout(tmp_path / "other")
    run = make_run(other.engine, "legacy", report_page=False)
    digest = sha256((run / "workflow.json").read_bytes()).hexdigest()
    rewrite_completion(run, lambda record: record.update(workflow_sha256=digest))
    update_library.update_library(other.engine)
    assert "_analysis_applicable" not in _stored_run(other, "legacy")


@pytest.mark.parametrize("failure", ["receipt", "analysis"])
def test_failed_publication_is_checked_again(
    published: dict[str, Layout], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str
) -> None:
    layout = _copy(published["P"], tmp_path)

    def read(folder: Path, relative: str, digest: object) -> bytes:
        if relative.endswith("/delivery.json"):
            raise OSError
        return library_index.read_pinned(folder, relative, digest)

    with monkeypatch.context() as patcher:
        if failure == "receipt":
            patcher.setattr(update_library, "read_pinned", read)
        else:
            patcher.setattr(credit_snapshot, "delivery_analysis", Mock(side_effect=OSError))
        update_library.update_library(layout.engine, rebuild=True)
    assert "deal_hold" not in _stored_run(layout, "p")
    update_library.update_library(layout.engine)
    for data in _rows(layout, "p"):
        _held(data, HOLD)
    monkeypatch.setattr(analysis_projection, "RELEASE_PRIMARY_DEALS", True)
    for data in _rows(layout, "p"):
        _shown(data, "P")

    inputs = _sealed_inputs(layout.runs / "p")
    changed = {**inputs.delivery, "manifest_sha256": "0" * 64}
    with pytest.raises(library_index.Refused):
        credit_snapshot.delivery_analysis(inputs.folder, changed)


def test_held_run_gives_one_score_reason(published: dict[str, Layout]) -> None:
    run = credit_snapshot.load_run(published["P"].runs / "p", ())
    handoffs = dict(run.handoffs)
    handoffs["CP-2"] = handoffs["CP-2"].replace(b"| Liquidity |", b"| Liquidty |", 1)
    snapshot = credit_snapshot.gather(replace(run, handoffs=handoffs))
    (block,) = [block for block in snapshot.blocks if block.name == "Credit Score"]
    (cell,) = block.cells
    assert cell.text == HOLD

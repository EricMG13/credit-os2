"""Slice P1b: `credit_snapshot_payload.build_payload`, the typed JSON of the interactive report.

SYNTHETIC: the invented "Northbridge" cases and the retained TransDigm CP-1
(`tests/credit_snapshot_case.py`). Expected values are read by hand from the fixture handoffs, the
methodology and `web/src/snapshot/types.ts`, never from the code under test. The one exception is
the golden `sample_payload_full.json`, which holds the builder's own output for downstream slices.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod
from deploy_workflow import drawn_names as dn
from deploy_workflow import recommendation as rec
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.cp2_scorecard import FACTORS, FactorScore, Scorecard
from deploy_workflow.recommendation_review import Contradiction, Review, review_handoffs

pytestmark = pytest.mark.slow

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = cs.FIXTURES / "sample_payload_full.json"
PARITY = json.loads((cs.FIXTURES / "recommendation_parity.json").read_text("utf-8"))
TYPES = (ROOT / "web/src/snapshot/types.ts").read_text("utf-8")
CASES = {
    "full": cs.CASES["full"],
    "no_scorecard": cs.CASES["no_scorecard"],
    "tdg_cp1": cs.CASES["tdg_cp1"],
    "interim_adjusted": cs.MODEL_CASES["interim_adjusted"],
}
TOP = {
    *("schema", "meta", "header", "recommendations", "kpis", "narrative", "ebitdaBridge"),
    *("transaction", "capitalStructure", "relativeValue", "scorecard", "model", "sources"),
}
KPIS = {
    *("creditScore", "valuation", "ltmAdjEbitda", "ltmNetLeverage", "ltmInterestCover"),
    "liquidity",
}
# The leak pattern the retired workbook writer used: provenance never reaches the drawn report.
LEAKS = re.compile(
    r"CP-\w+|\w\.[A-Za-z]{2,7}\b|\b[0-9a-f]{64}\b"
    r"|https?://|/Users/|/tmp/|\b\d{8}-\d{6}-\d{2}\b|∅",
    re.IGNORECASE,
)
REGISTER_KEYS = {
    *("sheet", "block", "row", "column", "kind", "module", "section", "line", "written"),
    "sha256",
}


def gathered(tmp_path: Path, case: cs.Case) -> snap.Snapshot:
    built = cs.build_case(tmp_path, case)
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


@pytest.fixture(scope="module")
def snapshots(tmp_path_factory):
    return {name: gathered(tmp_path_factory.mktemp(name), case) for name, case in CASES.items()}


@pytest.fixture(scope="module")
def payloads(snapshots):
    return {name: payload_mod.build_payload(s) for name, s in snapshots.items()}


def run_of(handoffs: dict[str, str], *, issuer: str = cs.ISSUER_NAME) -> snap.SnapshotRun:
    return snap.SnapshotRun(
        issuer=issuer,
        as_of=cs.AS_OF,
        pathway="credit_snapshot",
        run_id="synthetic-run-0001",
        handoffs={module: text.encode() for module, text in handoffs.items()},
        context=None,
        references=(),
    )


def handoffs() -> dict[str, str]:
    return {m: p.read_text("utf-8") for m, p in cs.ALL_MODULES.items()}


def trace(payload: dict, trace_id: str) -> dict:
    return payload["sources"]["traceById"][trace_id]


def strings(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string leaf and dict key of `value`, with where it is."""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield f"{path}/{key}#key", key
            yield from strings(item, f"{path}/{key}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from strings(item, f"{path}/{index}")


def trace_ids(value: object) -> Iterator[str]:
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "traceId" and item is not None:
                yield item
            else:
                yield from trace_ids(item)
    elif isinstance(value, list):
        for item in value:
            yield from trace_ids(item)


def exact_fields(payload: dict) -> Iterator[str]:
    """Every `Exact` figure the contract names."""
    yield from (card["value"] for card in payload["kpis"].values())
    bridge = payload["ebitdaBridge"]
    for key in ("reported", "adjustmentsTotal", "adjEbitda", "structuringEbitda"):
        yield bridge[key]
    for key in ("realisedAddBacks", "unrealisedAddBacks", "unclassifiedAddBacks"):
        yield from (step["value"] for step in bridge[key])
    capital = payload["capitalStructure"]
    for key in ("ltmAdjEbitda", "ltmStructuringEbitda", "financeLeases", "totalDebt", "cash"):
        yield capital[key]
    yield capital["netDebt"]
    for item in capital["instruments"]:
        yield from (item[k] for k in ("outstanding", "spreadBps", "bid", "ask"))
    yield from (entry["amount"] for entry in capital["maturityWall"])
    for section in payload["model"]["sections"]:
        for row in section["rows"]:
            yield from (cell["value"] for cell in row["cells"].values())
    engine = payload["model"]["forecastEngine"]
    for year in [*engine["base_years"], *engine["downside_years"]]:
        yield from (v for k, v in year.items() if k not in ("period_id", "drivers"))
        yield from year["drivers"].values()
    for portfolio in payload["recommendations"]["portfolios"]:
        yield portfolio["weight"]
        yield from (m["median"] for m in portfolio["medians"])
        yield from (f["floor"] for f in portfolio["priceFloors"])


def model_row(payload: dict, row_id: str) -> dict:
    [found] = [r for s in payload["model"]["sections"] for r in s["rows"] if r["id"] == row_id]
    return found


# --- Schema strictness and serialization -----------------------------------------------------


def test_the_module_reads_no_spreadsheet_library():
    for name in ("credit_snapshot_payload", "credit_snapshot_model_blocks", "credit_snapshot_axis"):
        source = (ROOT / f"src/deploy_workflow/{name}.py").read_text("utf-8")
        assert "openpyxl" not in source
    imported = [
        alias.name
        for node in ast.walk(
            ast.parse(
                (ROOT / "src/deploy_workflow" / "credit_snapshot_model_blocks.py").read_text(
                    "utf-8"
                )
            )
        )
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    ]
    assert "credit_snapshot_formulas" not in imported


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_payload_has_the_contracts_keys_and_is_strict_json(payloads, name):
    payload = payloads[name]
    assert payload["schema"] == payload_mod.SCHEMA_VERSION == "credit-snapshot-html/1"
    assert set(payload) == TOP
    assert set(payload["kpis"]) == KPIS
    assert json.loads(json.dumps(payload, allow_nan=False)) == payload


def _interface_keys(name: str) -> set[str]:
    body = re.search(rf"interface {name} (?:extends \w+ )?\{{\n(.*?)\n\}}", TYPES, re.DOTALL)
    assert body is not None, name
    return set(re.findall(r"^  (\w+)\??:", body[1], re.MULTILINE))


def test_every_object_has_exactly_the_keys_of_the_typescript_interface(payloads):
    p = payloads["full"]
    rv = payload_mod.build_payload
    assert callable(rv)
    recommendations = p["recommendations"]
    section = p["model"]["sections"][0]
    checks = {
        "SnapshotMeta": p["meta"],
        "SnapshotHeader": p["header"],
        "Recommendations": recommendations,
        "RecommendationPortfolio": recommendations["portfolios"][0],
        "D666Review": recommendations["d666Review"],
        "CreditScoreSummary": recommendations["creditScore"],
        "MatrixRules": recommendations["matrixRules"],
        "KpiCard": p["kpis"]["liquidity"],
        "KpiModelRef": p["kpis"]["liquidity"]["modelRef"],
        "Narrative": p["narrative"],
        "EbitdaBridge": p["ebitdaBridge"],
        "Transaction": p["transaction"],
        "CapitalStructure": p["capitalStructure"],
        "CapitalInstrument": p["capitalStructure"]["instruments"][0],
        "RelativeValue": p["relativeValue"],
        "PeerRow": p["relativeValue"]["valuationPeers"][0],
        "ScorecardSummary": p["scorecard"],
        "SnapshotModel": p["model"],
        "ModelSection": section,
        "ModelRow": section["rows"][0],
        "ModelCell": next(iter(section["rows"][0]["cells"].values())),
        "ModelPeriod": p["model"]["periods"][0],
        "AsReportedTable": p["model"]["asReportedTables"][0],
        "ForecastEngineSpec": p["model"]["forecastEngine"],
        "SnapshotSources": p["sources"],
        "TraceEntry": next(iter(p["sources"]["traceById"].values())),
    }
    for interface, value in checks.items():
        assert set(value) == _interface_keys(interface), interface


@pytest.mark.parametrize("name", sorted(CASES))
def test_no_figure_is_written_in_scientific_notation_and_every_figure_is_text(payloads, name):
    for value in exact_fields(payloads[name]):
        assert value is None or re.fullmatch(r"-?\d+(\.\d+)?", value), value


def test_a_tiny_decimal_is_written_in_fixed_point():
    assert payload_mod._decimal_str(Decimal("1E-7")) == "0.0000001"
    assert payload_mod._decimal_str(Decimal("2.5E+3")) == "2500"
    assert payload_mod._decimal_str(None) is None


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_trace_id_resolves_and_no_module_name_is_a_code(payloads, name):
    payload = payloads[name]
    held = payload["sources"]["traceById"]
    used = set(trace_ids({k: v for k, v in payload.items() if k != "sources"}))
    assert used and used <= set(held)
    for entry in held.values():
        assert entry["moduleName"] is None or not entry["moduleName"].startswith("CP-")
    for row in payload["sources"]["register"]:
        assert set(row) == REGISTER_KEYS
        assert all(value is None or isinstance(value, str) for value in row.values())


@pytest.mark.parametrize("name", sorted(CASES))
def test_model_row_ids_are_unique_and_every_kpi_reference_names_one(payloads, name):
    payload = payloads[name]
    model = payload["model"]
    ids = [r["id"] for s in model["sections"] for r in s["rows"]]
    assert len(ids) == len(set(ids))
    periods = {p["id"] for p in model["periods"]}
    for section in model["sections"]:
        for row in section["rows"]:
            assert row["id"] == f"{section['title']}|{row['label']}"
            assert set(row["cells"]) == periods
            assert row["formatKind"] in ("money", "multiple", "percent")
            if row["style"] in ("ratio", "memo") or row["label"] in ("CFO", "FCF", "Adj. EBITDA"):
                assert not row["editable"], row["id"]
    for card in payload["kpis"].values():
        ref = card["modelRef"]
        if ref is None:
            continue
        assert ref["rowId"] in ids and ref["rowId"].startswith(f"{ref['section']}|")
        assert {ref["primaryPeriodId"], *ref["comparePeriodIds"]} <= periods


# --- AK-2: fidelity ---------------------------------------------------------------------------


def test_full_run_header_meta_and_narrative(snapshots, payloads):
    p = payloads["full"]
    meta = p["meta"]
    assert (meta["issuer"], meta["issuerSlug"]) == (cs.ISSUER_NAME, "northbridge-holdings-plc")
    assert (meta["asOf"], meta["pathwayTitle"]) == ("2026-03-31", "Full credit assessment")
    assert (meta["reportingCurrency"], meta["currencySymbol"], meta["unitLabel"]) == (
        "GBP",
        "£",
        "£m",
    )
    assert meta["hasActiveDeal"] is True
    header = p["header"]
    assert header["company"]["value"] == cs.ISSUER_NAME
    assert (header["sector"]["value"], header["country"]["value"]) == (
        "Capital Goods",
        "United Kingdom",
    )
    assert header["sponsors"]["value"] is None and header["issuerFigi"]["value"] is None
    assert [s["value"] for s in header["shareholders"]] == [
        "Northbridge Capital LP (sponsor): 62.4%",
        "Public shareholders: 37.6%",
    ]
    assert header["ratings"]["moodys"]["value"] == "B2 Stable"
    assert header["ratings"]["fitch"]["value"] is None
    assert [a["label"] for a in header["assessments"]] == [
        "Management",
        "Sector Outlook",
        "Sponsor Quality",
        "Credit Direction",
    ]
    assert header["assessments"][2]["value"] == "Not assessed"
    company = trace(p, header["company"]["traceId"])
    assert (company["kind"], company["state"], company["line"]) == ("copied", "source", 11)
    events = p["narrative"]["catalysts"]["events"]
    assert (events[0]["date"], events[0]["event"]) == (
        "2026-Q2",
        "Launch of the term loan refinancing",
    )
    triggers = p["narrative"]["catalysts"]["triggers"]
    assert triggers[0]["trigger"] == "Net leverage above 5.0x"
    assert triggers[0]["signal"] == "Two consecutive quarters"
    strengths = p["narrative"]["creditSummary"]["strengths"]
    assert strengths[0]["value"].startswith("Aftermarket annuity: Aftermarket is 38% of sales")
    assert p["narrative"]["recentPerformance"]["value"].startswith("Northbridge grew revenue")


def test_full_run_recommendations(payloads):
    recommendations = payloads["full"]["recommendations"]
    by_key = {p["key"]: p for p in recommendations["portfolios"]}
    clo, jnk = by_key["clo"], by_key["jnk"]
    assert (clo["state"], clo["weight"], clo["asOf"]) == ("stored", "3.25", "20 March 2026")
    assert clo["breachedLimits"] == ["Industrials max"]
    assert clo["notReadLimits"] == ["Top 10 obligors"]
    assert clo["priceFloors"] == [{"parameter": "Minimum price", "floor": "90"}]
    medians = {(m["assetType"], m["bucket"]): m for m in clo["medians"]}
    assert medians["loan", "B"]["median"] == "450" and not medians["loan", "B"]["underFive"]
    assert medians["loan", "CCC"]["underFive"] and medians["loan", "CCC"]["names"] == 3
    assert (jnk["state"], jnk["message"], jnk["weight"]) == (
        "not stored",
        "no reference stored",
        None,
    )
    # The run states no rating bucket, level or price for an instrument: nothing is proposed.
    assert (clo["proposedCode"], clo["proposedName"], clo["heldToMw"]) == (None, None, False)
    assert "rating bucket" in clo["message"]
    score = recommendations["creditScore"]
    assert (score["score"], score["scoreName"], score["mean"]) == (3, "Fair", "2.50")
    assert (score["scoredCount"], score["totalFactors"], score["gaps"]) == (
        16,
        17,
        ["Market share"],
    )
    assert score["floored"] is False and score["floorReason"] is None


def test_full_run_bridge_capital_structure_and_kpis(payloads):
    p = payloads["full"]
    bridge = p["ebitdaBridge"]
    assert (bridge["reported"], bridge["structuringEbitda"], bridge["adjEbitda"]) == (
        "312.4",
        "351.2",
        None,
    )
    assert bridge["realisedAddBacks"] == [] and bridge["unrealisedAddBacks"] == []
    assert [(s["label"], s["value"]) for s in bridge["unclassifiedAddBacks"]] == [
        ("Restructuring costs", "20.0"),
        ("Run-rate synergies", "12.5"),
        ("Pro forma acquisition EBITDA", "8.3"),
        ("Other adjustments", "-2.0"),
    ]
    assert bridge["adjustmentsTotal"] is None
    assert bridge["gapReason"] == "needs add-back ids in the bridge"
    assert (bridge["period"], bridge["unit"]) == ("FY2025 / 2025-12-31", "GBP millions")
    capital = p["capitalStructure"]
    assert [(i["name"], i["outstanding"], i["currency"]) for i in capital["instruments"]] == [
        ("Term Loan B", "600.0", "USD"),
        ("Revolving Credit Facility", None, "GBP"),
        ("4.50% Senior Notes 2030", "350.0", "GBP"),
        ("6.25% Senior Notes 2032", "500.0", "EUR"),
        ("Receivables facility", "80.0", "GBP"),
    ]
    assert all(
        i["multiple"] is None and i["structuringMultiple"] is None for i in capital["instruments"]
    )
    assert [(w["year"], w["amount"]) for w in capital["maturityWall"]] == [
        ("2027", "80.0"),
        ("2030", "350.0"),
        ("2031", "600.0"),
        ("2032", "500.0"),
    ]
    # Instruments of more than one currency are never summed: each entry names its currency.
    assert capital["maturityWall"][2]["seniority"] == "Senior secured (USD)"
    assert (capital["totalDebt"], capital["cash"], capital["netDebt"]) == (
        "1450.0",
        "174.3",
        "1275.7",
    )
    assert (capital["ltmStructuringEbitda"], capital["ltmAdjEbitda"]) == ("351.2", None)
    assert capital["evComparable"] is True
    assert all(i["evShareComparable"] is False for i in capital["instruments"])
    kpis = p["kpis"]
    assert (kpis["creditScore"]["value"], kpis["creditScore"]["display"]) == ("3", "3 · Fair")
    assert (kpis["valuation"]["value"], kpis["valuation"]["display"]) == (None, "–")
    assert kpis["valuation"]["subline"] == [] and kpis["valuation"]["modelRef"] is None
    ebitda = kpis["ltmAdjEbitda"]
    assert (ebitda["value"], ebitda["display"]) == (None, "–")
    assert "Structuring EBITDA £351.2m" in ebitda["subline"]
    assert ebitda["modelRef"] == {
        "section": "Income statement",
        "rowId": "Income statement|Adj. EBITDA",
        "primaryPeriodId": "FY2025 / 2025-12-31",
        "comparePeriodIds": [],
        "formatKind": "money",
    }
    liquidity = kpis["liquidity"]
    assert (liquidity["value"], liquidity["display"]) == ("174.3", "£174.3m")
    assert liquidity["subline"][0] == "Cash only"
    assert liquidity["modelRef"]["rowId"] == "Balance sheet|Cash"


def test_full_run_model_cells_keep_text_value_and_gaps_apart(payloads):
    p = payloads["full"]
    fy24, fy25 = "FY2024 / 2024-12-31", "FY2025 / 2025-12-31"
    revenue = model_row(p, "Income statement|Revenue")
    assert revenue["editable"] and revenue["unit"] == "GBP millions"
    assert (revenue["cells"][fy24]["value"], revenue["cells"][fy24]["display"]) == (
        "1180.0",
        "1,180.0",
    )
    yoy = model_row(p, "Income statement|Revenue YoY")
    assert (yoy["display"], yoy["formatKind"], yoy["editable"]) == ("YoY", "percent", False)
    assert (yoy["cells"][fy25]["value"], yoy["cells"][fy25]["display"]) == ("0.046186", "4.6%")
    assert yoy["cells"][fy24]["value"] is None and yoy["cells"][fy24]["display"] == "–"
    cfo = model_row(p, "Cash flow|CFO")["cells"][fy25]
    assert (cfo["value"], cfo["display"]) == (None, "212.0m")
    leverage = model_row(p, "Credit metrics|Total leverage on Structuring EBITDA")
    assert leverage["cells"][fy25]["display"] == "4.13x"
    assert "Credit metrics|Gap" not in str(p["model"])
    assert "The Operating KPIs table could not be read." in p["sources"]["limitations"]
    assert p["transaction"] is not None
    assert any(r["analystSlot"] for r in p["transaction"]["rows"])


def test_missing_modules_give_nulls_never_zero(payloads):
    p = payloads["no_scorecard"]
    assert p["recommendations"]["creditScore"]["score"] is None
    assert p["recommendations"]["creditScore"]["mean"] is None
    assert p["kpis"]["creditScore"]["value"] is None
    assert all(f["level"] is None for f in p["scorecard"]["factors"])
    assert [f["factor"] for f in p["scorecard"]["factors"]] == list(FACTORS)
    assert all(a["value"] is None for a in p["scorecard"]["assessments"])
    assert p["header"]["ratings"]["moodys"]["value"] is None


@pytest.mark.parametrize("name", ["tdg_cp1", "interim_adjusted"])
def test_a_run_with_no_deal_has_no_transaction(payloads, name):
    assert payloads[name]["transaction"] is None
    assert payloads[name]["meta"]["hasActiveDeal"] is False


def test_tdg_run_units_and_bridge(payloads):
    p = payloads["tdg_cp1"]
    assert (p["meta"]["currencySymbol"], p["meta"]["unitLabel"]) == ("$", "$m")
    assert p["ebitdaBridge"]["reported"] == "3813"
    assert p["ebitdaBridge"]["structuringEbitda"] == "4173"
    assert p["ebitdaBridge"]["adjEbitda"] is None
    wall = [int(w["year"]) for w in p["capitalStructure"]["maturityWall"]]
    assert wall == sorted(wall) and wall


def test_interim_adjusted_separates_realised_from_unrealised_add_backs(payloads):
    bridge = payloads["interim_adjusted"]["ebitdaBridge"]
    assert [(s["label"], s["value"]) for s in bridge["realisedAddBacks"]] == [
        ("Restructuring costs", "20.0"),
        ("Pro forma acquisition EBITDA", "4.0"),
    ]
    assert [(s["label"], s["value"]) for s in bridge["unrealisedAddBacks"]] == [
        ("Run-rate synergies", "8.0")
    ]
    assert bridge["unclassifiedAddBacks"] == []
    assert (bridge["adjustmentsTotal"], bridge["adjEbitda"], bridge["structuringEbitda"]) == (
        "24.0",
        "332",
        "340",
    )


def test_interim_adjusted_forecast_engine_is_the_projected_one(payloads):
    engine = payloads["interim_adjusted"]["model"]["forecastEngine"]
    assert (engine["ebitda_basis"], engine["downside_mode"]) == ("structuring_ebitda", "shock")
    assert (engine["anchor_period_id"], engine["anchor_revenue"]) == ("LTM FY2025", "1260.0")
    assert engine["outflow_signs"]["capex"] == -1
    [base] = engine["base_years"]
    assert (base["period_id"], base["revenue"], base["ebitda"]) == ("Base FY2026", "1320.0", None)
    assert base["drivers"] == {"revenue_growth": "0.05"}
    assert engine["downside_years"][0]["closing_cash"] == "160.0"
    growth = model_row(payloads["interim_adjusted"], "Assumptions|Revenue growth")
    assert growth["formatKind"] == "percent"
    assert growth["cells"]["Base FY2026"]["display"] == "5.0%"
    cover = payloads["interim_adjusted"]["kpis"]["ltmNetLeverage"]["modelRef"]
    assert cover["primaryPeriodId"] == "LTM FY2025"
    assert cover["comparePeriodIds"] == ["PF LTM", "Base FY2026"]


def test_the_golden_fixture_is_the_payload_of_the_full_case(payloads):
    text = json.dumps(payloads["full"], indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    assert GOLDEN.read_text("utf-8") == text


def test_two_builds_of_one_snapshot_are_identical(snapshots, payloads):
    assert payload_mod.build_payload(snapshots["full"]) == payloads["full"]


# --- AK-3: relative value ----------------------------------------------------------------------


def peers(count: int) -> list[dict[str, str]]:
    return [
        {"Company": f"Synthetic Peer {n}", "Margin": "350", "Bid": "99.50", "Ask": "100.50"}
        for n in range(1, count + 1)
    ]


def test_ten_of_fifteen_peers_are_shown_with_an_exact_computed_mid(snapshots):
    extract = peers(15)
    extract[1] = {"Company": "No Ask Plc", "Bid": "99.50"}
    extract[2] = {"Company": "Error Plc", "Bid": "99.50", "Ask": "#N/A N/A"}
    extract[3] = {"Company": "Odd Plc", "Bid": "99.125", "Ask": "99.250"}
    p = payload_mod.build_payload(snapshots["full"], rv_peer_extract=extract)
    rv = p["relativeValue"]
    assert (len(rv["peerRows"]), rv["totalSelectedPeers"]) == (10, 15)
    first, no_ask, error, odd = rv["peerRows"][:4]
    assert (first["name"], first["mid"], first["figures"]) == (
        "Synthetic Peer 1",
        "100.00",
        {"Margin": "350"},
    )
    computed = trace(p, first["traceId"])
    assert computed["kind"] == "computed"
    assert computed["operands"] == [
        {"label": "Bid", "value": "99.50"},
        {"label": "Ask", "value": "100.50"},
    ]
    assert (no_ask["mid"], no_ask["ask"], error["mid"]) == (None, None, None)
    assert odd["mid"] == "99.1875"
    names = {row["name"] for row in rv["peerRows"]}
    valuation = {row["name"] for row in rv["valuationPeers"]}
    assert valuation >= {"Alder Valves plc", "Elm Fluid Systems"} and not names & valuation
    assert all(row["mid"] is None and row["bid"] is None for row in rv["valuationPeers"])
    # D413: the rest of the selected set stays readable, on Sources only.
    assert any(r["written"] == "Synthetic Peer 15" for r in p["sources"]["register"])


def test_without_an_extract_no_peer_row_is_made_from_the_valuation_peers(payloads):
    rv = payloads["full"]["relativeValue"]
    assert (rv["peerRows"], rv["totalSelectedPeers"], len(rv["valuationPeers"])) == ([], 0, 5)
    assert rv["indexRow"] is None and rv["hasLoans"] and rv["hasBonds"]
    assert rv["issuerRows"] == []  # no instrument of this case joins the RV sheet by FIGI


def test_a_joined_instrument_is_an_issuer_row(snapshots):
    cells = tuple(
        snap.SnapshotCell(
            "Snapshot", "Peers and relative value", "Term Loan B", column, snap.COPIED, value
        )
        for column, value in (("FIGI", "BBG000SYNTH1"), ("Margin", "375"))
    )
    block = snap.Block("Snapshot", "Peers and relative value", cells)
    others = tuple(b for b in snapshots["full"].blocks if b.name != block.name)
    p = payload_mod.build_payload(replace(snapshots["full"], blocks=(*others, block)))
    [row] = p["relativeValue"]["issuerRows"]
    assert (row["name"], row["figures"], row["mid"]) == (
        "Term Loan B",
        {"FIGI": "BBG000SYNTH1", "Margin": "375"},
        None,
    )


# --- AK-4: D666 --------------------------------------------------------------------------------


def test_gather_carries_the_review(snapshots):
    snapshot = snapshots["full"]
    built = {m: p.read_bytes() for m, p in cs.ALL_MODULES.items()}
    assert snapshot.review == review_handoffs(built, cs.AS_OF)
    assert snapshot.proposal_label == snapshot.review.label


def test_a_d666_contradiction_reaches_the_review_and_each_portfolios_trace(snapshots):
    figures = ("Liquidity scored 2 of 5", "4 months to empty, from the Liquidity module")
    review = Review((Contradiction("Liquidity", 2, figures),), (), "")
    p = payload_mod.build_payload(replace(snapshots["full"], review=review))
    found = p["recommendations"]["d666Review"]
    assert (found["label"], found["ran"]) == ("proposed · to review", True)
    assert found["contradictions"] == [
        {"factor": "Liquidity", "level": 2, "figures": list(figures)}
    ]
    for portfolio in p["recommendations"]["portfolios"]:
        entry = trace(p, portfolio["traceId"])
        assert (entry["state"], entry["d666Figures"]) == ("limitation", list(figures))


def test_a_snapshot_with_no_review_says_the_check_did_not_run(snapshots):
    p = payload_mod.build_payload(replace(snapshots["full"], review=None))
    assert p["recommendations"]["d666Review"] == {
        "label": "proposed",
        "ran": False,
        "contradictions": [],
    }


# --- AK-5: provenance stays inside `sources` ---------------------------------------------------


def outside_sources(payload: dict) -> Iterator[tuple[str, str]]:
    return strings({k: v for k, v in payload.items() if k != "sources"})


@pytest.mark.parametrize("name", sorted(CASES))
def test_no_provenance_is_drawn_outside_sources(snapshots, payloads, name):
    run_id = snapshots[name].run_id
    for path, text in outside_sources(payloads[name]):
        assert LEAKS.search(text) is None and run_id not in text, (path, text)


HOSTILE = (
    "CP-1",
    "See report.pdf for detail",
    "a" * 64,
    "https://example.com/x",
    "/Users/secret/file",
    "20260331-120000-01",
    "CP-2E-GAP-001",
    "CP-99 and amazon.com",
    "∅ [G1]",
    "synthetic-run-0001",
)


@pytest.mark.parametrize("hostile", HOSTILE)
def test_hostile_handoff_and_extract_text_is_cleaned(hostile):
    files = handoffs()
    files["CP-1A"] = files["CP-1A"].replace("designs and makes", f"designs {hostile} and makes")
    files["CP-1A"] = files["CP-1A"].replace("| Proposed |", f"| {hostile} |")
    files["CP-1"] = files["CP-1"].replace("| Term Loan B |", f"| Term Loan B {hostile} |")
    files["CP-2"] = files["CP-2"].replace("Aftermarket annuity", f"Aftermarket {hostile}")
    snapshot = snap.gather(run_of(files))
    review = Review((Contradiction("Liquidity", 2, (hostile, "two")),), (), "")
    extract = [{"Company": hostile, "Margin": hostile, "Bid": "1", "Ask": "2"}]
    p = payload_mod.build_payload(replace(snapshot, review=review), rv_peer_extract=extract)
    for path, text in outside_sources(p):
        assert LEAKS.search(text) is None and "synthetic-run-0001" not in text, (path, text)
    assert p["sources"]["runId"] == "synthetic-run-0001"


def test_an_instrument_code_closing_a_name_is_left_off_outside_sources():
    files = handoffs()
    files["CP-1"] = files["CP-1"].replace("| Term Loan B |", "| Term Loan B / BL4793859 |")
    p = payload_mod.build_payload(snap.gather(run_of(files)))
    names = [i["name"] for i in p["capitalStructure"]["instruments"]]
    assert "Term Loan B" in names
    assert not any("BL4793859" in text for _, text in outside_sources(p))
    assert any("BL4793859" in (r["written"] or "") for r in p["sources"]["register"])


# --- AK-7: recommendation parity, the Python half ----------------------------------------------


@pytest.mark.parametrize("case", PARITY["credit_score_cases"], ids=lambda c: c["id"])
def test_credit_score_vectors(case):
    card = Scorecard(
        tuple(FactorScore(name, case["factors"][name], "basis") for name in FACTORS), ()
    )
    found = rec.credit_score(card)
    expected = case["expected"]
    assert (found.score, found.scored, found.floored) == (
        expected["score"],
        expected["scored"],
        expected["floored"],
    )
    mean = None if found.mean is None else rec.mean_hundredths(found.mean)
    assert mean == expected["mean_text"]
    name = None if found.score is None else rec.SCORE_NAMES[found.score - 1]
    assert name == expected["score_name"]


@pytest.mark.parametrize("case", PARITY["valuation_band_cases"], ids=str)
def test_valuation_vectors(case):
    names = case["bucket_names"]
    if case["diff_bp"] is None or names < rec.MIN_NAMES:
        assert case["expected"] is None
    else:
        assert rec.band(Decimal(str(case["diff_bp"]))) == case["expected"]


def test_matrix_vectors_and_rules(payloads):
    rules = payloads["full"]["recommendations"]["matrixRules"]
    assert rules["table"] == PARITY["matrix_5x5"]
    for credit, row in enumerate(PARITY["matrix_5x5"], 1):
        for valuation, expected in enumerate(row, 1):
            assert rec.proposal(credit, valuation) == expected
    assert (rules["minScored"], rules["floorLevel"], rules["minNames"]) == (12, 4, 5)
    assert rules["bandEdges"] == [100, 40, -40, -100]
    assert [rec.band(Decimal(v)) for v in (100, 40, -40, -100)] == [1, 3, 3, 5]
    assert rules["floorFactors"] == ["Liquidity", "Maturity profile"]
    assert rules["scoreNames"] == ["Strong", "Good", "Fair", "Weak", "Stressed"]
    assert rules["recommendationNames"] == [
        "Strong OW",
        "Modest OW",
        "MW",
        "Modest UW",
        "Strong UW",
    ]


@pytest.mark.parametrize("case", PARITY["portfolio_proposal_cases"], ids=lambda c: c["id"])
def test_portfolio_proposal_vectors(case):
    """The breach cap and the ranking are `recommendation`'s own: `_candidate` and `_rank`."""
    credit = rec.CreditScore(case["credit_score"], 17, None, (), False, "")
    ranked = []
    for item in case["instruments"]:
        cell = rec.proposal(credit.score, item["valuation"])
        final = rec.CAP_AT if cell is not None and cell < rec.CAP_AT and item["breached"] else cell
        valued = rec.Valuation(item["valuation"], None, None, "B", 5, 5, (), "")
        instrument = rec.Instrument(item["name"], "loan", "B", Decimal(1), Decimal(100))
        ranked.append(rec._Candidate(instrument, valued, (), cell, final, ()))
    best = min(ranked, key=rec._rank)
    expected = case["expected"]
    assert best.final == expected["result"]
    assert (best.final != best.cell) is expected["held_to_mw"]
    assert best.instrument.name == expected["winning_instrument"]
    name = None if best.final is None else rec.RECOMMENDATION_NAMES[best.final - 1]
    assert name == expected["recommendation_name"]


# --- Debt units: the retained T4.18 reading rules ------------------------------------------------

RECONCILIATION_NOTE = (
    "Individual term-tranche carrying values are not allocated; their combined carrying value "
    "is disclosed. The aggregate financing adjustment reconciles principal-equivalent instrument "
    "balances to total carrying-value debt without treating either net proceeds or commitments "
    "as debt."
)
FIXED_RATE_NOTE = (
    "Fixed-rate notes have no scheduled principal payments before maturity; their annual "
    "amortisation is therefore zero. The term facility is shown at aggregate carrying value "
    "because tranche-level carrying values are not stated."
)


def test_debt_notes_are_the_retained_ones():
    assert payload_mod._DEBT_RECONCILIATION_NOTE == RECONCILIATION_NOTE
    assert payload_mod._DEBT_FIXED_RATE_NOTE == FIXED_RATE_NOTE


@pytest.mark.parametrize(
    ("declaration", "principal", "heading", "noted"),
    [
        ("", None, None, False),
        ("All money columns below are GBP millions.", "GBP millions", "GBP millions", True),
        (
            "All money columns below are GBP millions at the annual end.",
            "GBP millions",
            "GBP millions",
            True,
        ),
        (
            f"All money columns below are GBP millions. {RECONCILIATION_NOTE}",
            "GBP millions",
            "GBP millions",
            True,
        ),
        (
            f"All monetary entries in this table are USD m. {FIXED_RATE_NOTE}",
            None,
            "USD m",
            True,
        ),
        ("All monetary entries in this table are USD m. Another sentence.", None, None, True),
        ("All money columns below are widgets.", None, None, True),
    ],
)
def test_debt_units_follow_the_retained_reading_rules(declaration, principal, heading, noted):
    text = handoffs()["CP-1"]
    lines = text.split("\n")
    start = next(i for i, line in enumerate(lines) if line.startswith("### T4.18"))
    # The fixture's own declaration line stands two lines below the heading.
    assert lines[start + 2].startswith("All money columns below")
    lines[start + 2] = declaration
    doc = snap._doc("CP-1", "\n".join(lines).encode())
    assert payload_mod.principal_unit(doc) == principal
    assert payload_mod.debt_heading_unit(doc) == heading
    assert payload_mod.debt_noted(doc) is noted


def test_the_portfolio_names_are_the_stores_own_and_distinct(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    built.stores.run.save(
        replace(cs.lvln_portfolio(), key="custom", name="CLO portfolio", kind="custom")
    )
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    names = [
        p["name"] for p in payload_mod.build_payload(snapshot)["recommendations"]["portfolios"]
    ]
    assert {"CLO portfolio", "CLO portfolio (2)"} <= set(names) and len(names) == len(set(names))
    assert rp.STANDING  # the standing references are what the custom name collides with


# --- Fix round 1: the cross-vendor audit (H1, M1-M3, L1-L4) -------------------------------------


def cleaner(
    *, run_id: str = "synthetic-run-0001", issuer: str = "Acme plc"
) -> payload_mod._Cleaner:
    return payload_mod._Cleaner(payload_mod.dn.Names({}), {}, run_id, issuer)


@pytest.mark.parametrize(
    "leak",
    (
        "ref=/home/secret/file",
        "ref=/private/var/secret",
        "ref=/var/folders/ab/cd/x",
        r"ref=C:\Users\secret\doc",
        "[/tmp/x]",
        "see news_pack:abc123",
        "see web-0a1b2c3d4e",
    ),
)
def test_h1_a_prefixed_local_path_or_pack_reference_is_replaced(leak):
    assert cleaner().text(leak) == snap.SOURCE_REFERENCE


@pytest.mark.parametrize(
    "issuer",
    (
        "Acme CP-1 plc",
        "Acme /Users/x/y",
        "Acme ref=/home/x",
        "https://acme.example",
        "Acme " + "a" * 64,
        "Acme synthetic-run-0001",
        "Acme ∅",
        "Acme news_pack:abc123",
    ),
)
def test_h1_the_issuer_name_still_passes_the_provenance_checks(issuer):
    assert cleaner(issuer=issuer).text(issuer) == snap.SOURCE_REFERENCE


def test_h1_a_legal_name_with_a_dot_is_kept():
    assert cleaner(issuer="Amazon.com, Inc.").text("Amazon.com, Inc.") == "Amazon.com, Inc."


def build_with(snapshot: snap.Snapshot, name: str, cells: tuple[snap.SnapshotCell, ...]) -> dict:
    block = snap.Block("Snapshot", name, cells)
    others = tuple(b for b in snapshot.blocks if b.name != name)
    return payload_mod.build_payload(replace(snapshot, blocks=(*others, block)))


def cell(
    block: str, row: str, column: str, text: str, kind: str = snap.COPIED
) -> snap.SnapshotCell:
    return snap.SnapshotCell("Snapshot", block, row, column, kind, text)


def test_m1_a_code_inside_a_composed_string_is_left_off(snapshots, tmp_path):
    full = snapshots["full"]
    p = build_with(
        full,
        "Transaction summary",
        (cell("Transaction summary", "Use of proceeds / BL4793859", "Amount", "100"),),
    )
    labels = [r["label"] for r in p["transaction"]["rows"]]
    assert "Use of proceeds · Amount" in labels
    q = build_with(
        full,
        "Strengths and weaknesses",
        (
            cell("Strengths and weaknesses", "Strength 1", "Label", "Moat / BL4793859"),
            cell("Strengths and weaknesses", "Strength 1", "Mechanism", "Sticky demand"),
        ),
    )
    assert [s["value"] for s in q["narrative"]["creditSummary"]["strengths"]] == [
        "Moat: Sticky demand"
    ]


def test_m1_a_code_before_a_synthesized_suffix_is_left_off(tmp_path):
    snapshot = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    raw = snapshot.model_handoffs["CP-1"]
    changed = raw.replace(b"Run-rate synergies", b"Run-rate synergies / BL4793859")
    blocks = tuple(
        replace(
            b,
            cells=tuple(
                replace(
                    c, row=c.row.replace("Run-rate synergies", "Run-rate synergies / BL4793859")
                )
                for c in b.cells
            ),
        )
        for b in snapshot.blocks
    )
    p = payload_mod.build_payload(
        replace(snapshot, blocks=blocks, model_handoffs={"CP-1": changed})
    )
    [row] = [r for s in p["model"]["sections"] for r in s["rows"] if "synergies" in r["label"]]
    assert (row["label"], row["display"]) == (
        "Run-rate synergies",
        "Run-rate synergies (unrealised)",
    )
    assert not any("BL4793859" in text for _, text in outside_sources(p))


def test_m2_transaction_keys_are_unique_and_never_the_cleaned_text(snapshots):
    cells = tuple(
        cell("Transaction summary", f"Fee see {name}.pdf", "Value", "1")
        for name in ("report", "other")
    )
    p = build_with(snapshots["full"], "Transaction summary", cells)
    keys = [r["key"] for r in p["transaction"]["rows"]]
    assert len(set(keys)) == len(keys) and all("Source reference" not in k for k in keys)


@pytest.mark.parametrize("run_id", ("t000", "model", "id", "Q1"))
def test_m2_a_short_run_id_corrupts_no_key_trace_id_or_period_id(snapshots, tmp_path, run_id):
    snapshot = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    p = payload_mod.build_payload(replace(snapshot, run_id=run_id))
    assert set(p) == TOP
    known = set(p["sources"]["traceById"])
    assert set(trace_ids({k: v for k, v in p.items() if k != "sources"})) <= known
    ids = [x["id"] for x in p["model"]["periods"]]
    assert len(set(ids)) == len(ids)
    for section in p["model"]["sections"]:
        for row in section["rows"]:
            assert set(row["cells"]) == set(ids)
    engine = p["model"]["forecastEngine"]
    engine_ids = {engine["anchor_period_id"]} | {
        y["period_id"] for y in (*engine["base_years"], *engine["downside_years"])
    }
    assert engine_ids <= set(ids)
    refs = [card["modelRef"] for card in p["kpis"].values() if card["modelRef"]]
    assert refs
    row_ids = {r["id"] for s in p["model"]["sections"] for r in s["rows"]}
    for ref in refs:
        assert ref["rowId"] in row_ids
        assert {ref["primaryPeriodId"], *ref["comparePeriodIds"]} <= set(ids)


def test_m3_a_model_output_row_carries_the_files_sha256(tmp_path):
    snapshot = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    p = payload_mod.build_payload(snapshot)
    rows = [r for r in p["sources"]["register"] if r["module"] == "Model output"]
    assert rows
    for row in rows:
        assert row["sha256"] == snapshot.source_sha256[f"model:{row['section']}"]


def test_l1_an_instrument_named_peer_is_an_issuer_row_and_a_placeholder_is_not(snapshots):
    block = "Peers and relative value"
    cells = (
        cell(block, "Peer Holdings 2030 Notes", "FIGI", "BBG000SYNTH1"),
        cell(block, "Peer 1", "FIGI", payload_mod.DASH, snap.GAP),
    )
    p = build_with(snapshots["full"], block, cells)
    assert [r["name"] for r in p["relativeValue"]["issuerRows"]] == ["Peer Holdings 2030 Notes"]


def test_l2_a_bridge_without_a_structuring_row_is_not_a_stated_gap(snapshots):
    block = "EBITDA bridge"
    full = snapshots["full"]
    kept = tuple(
        c for b in full.blocks if b.name == block for c in b.cells if c.row != "Structuring EBITDA"
    )
    p = build_with(full, block, kept)
    assert p["ebitdaBridge"]["reported"] is not None
    assert trace(p, p["ebitdaBridge"]["traceId"])["reason"] != "No EBITDA bridge is stated."


def test_l3_a_copied_multiple_is_drawn_with_its_x(tmp_path):
    snapshot = gathered(tmp_path, cs.MODEL_CASES["interim"])
    p = payload_mod.build_payload(snapshot)
    row = model_row(p, "Credit metrics|Total leverage")
    assert row["cells"]["LTM FY2025"]["display"] == "4.71x"


def test_l4_a_blank_figure_and_a_none_quote_are_absent_not_crashes(snapshots):
    extract = [{"Name": "Peer A", "Spread": "  ", "Bid": None, "Ask": "101", "Mid": None}]
    p = payload_mod.build_payload(snapshots["full"], rv_peer_extract=extract)
    [peer] = p["relativeValue"]["peerRows"]
    assert peer["figures"]["Spread"] is None
    assert (peer["bid"], peer["mid"]) == (None, None)


# --- Fix round 2: residual issuer, slug and suffix leaks (H1-R, M1-R) ----------------------------


@pytest.mark.parametrize(
    "bad",
    (
        "file:///etc/passwd",
        "www.evil.test",
        "javascript:alert(1)",
        "vbscript:msgbox(1)",
        "mailto:a@evil.test",
        "data:text/html,x",
        "Acme report.pdf",
        "Acme /etc/passwd",
        "Acme ~/secret/file",
    ),
)
def test_h1r_issuer_address_and_file_references_are_replaced(snapshots, bad):
    assert cleaner(issuer=bad).text(bad) == snap.SOURCE_REFERENCE
    p = payload_mod.build_payload(replace(snapshots["full"], issuer=bad))
    assert (p["meta"]["issuer"], p["meta"]["issuerSlug"]) == (snap.SOURCE_REFERENCE, "issuer")
    for path, text in outside_sources(p):
        assert bad not in text, (path, text)


@pytest.mark.parametrize(
    ("issuer", "expected_issuer", "expected_slug"),
    (
        ("Acme CP-1", snap.SOURCE_REFERENCE, "issuer"),
        ("20260331-120000-01", snap.SOURCE_REFERENCE, "issuer"),
        ("Acme synthetic-run-0001", snap.SOURCE_REFERENCE, "issuer"),
        ("CP 1 Holdings", "CP 1 Holdings", "issuer"),
        ("Acme / BL4793859", "Acme", "acme"),
        ("Amazon.com, Inc.", "Amazon.com, Inc.", "amazon-com-inc"),
    ),
)
def test_h1r_issuer_slug_uses_cleaned_issuer_and_blocks_synthesized_codes(
    snapshots, issuer, expected_issuer, expected_slug
):
    full = replace(snapshots["full"], issuer=issuer, run_id="synthetic-run-0001")
    p = payload_mod.build_payload(full)
    assert (p["meta"]["issuer"], p["meta"]["issuerSlug"]) == (expected_issuer, expected_slug)
    for path, text in outside_sources(p):
        assert text == expected_issuer or LEAKS.search(text) is None, (path, text)
        assert "synthetic-run-0001" not in text and "BL4793859" not in text, (path, text)


def _synergies(full: snap.Snapshot, code: str) -> dict:
    """`full` with its `Run-rate synergies` add-back written with a closing Bloomberg `code`."""
    old, new = "Run-rate synergies", f"Run-rate synergies / {code}"
    handoffs_ = {
        m: raw.replace(old.encode(), new.encode()) for m, raw in full.model_handoffs.items()
    }
    blocks = tuple(
        replace(b, cells=tuple(replace(c, row=c.row.replace(old, new)) for c in b.cells))
        for b in full.blocks
    )
    return payload_mod.build_payload(replace(full, blocks=blocks, model_handoffs=handoffs_))


def test_m1r_unclassified_addback_strips_bloomberg_code_in_id_label_and_display(snapshots):
    p = _synergies(snapshots["full"], "BL4793859")
    [row] = [r for s in p["model"]["sections"] for r in s["rows"] if "synergies" in r["label"]]
    name = "Run-rate synergies (unclassified)"
    assert (row["id"], row["label"], row["display"]) == (f"Income statement|{name}", name, name)
    assert not any("BL4793859" in text for _, text in outside_sources(p))


_WRITTEN = frozenset({"Revolver / BL4793859", "Term Loan B / BL1111111 (EUR)"})
LABELS = (
    ("Run-rate synergies / BL4793859 (unclassified)", (), "Run-rate synergies (unclassified)"),
    ("Run-rate synergies / BL4793859 (unrealised)", (), "Run-rate synergies (unrealised)"),
    ("Cash / BL4793859 (facility)", (), "Cash (facility)"),
    ("DSO / BL4793859 (KPI)", (), "DSO (KPI)"),
    ("Aerospace / BL4793859 YoY", (), "Aerospace YoY"),
    ("Aerospace / BL4793859 (segment) YoY", (), "Aerospace (segment) YoY"),
    ("Term Loan B / BL4793859 (USD m)", (), "Term Loan B (USD m)"),
    ("Term Loan B / BL4793859 (USD m) (2)", (), "Term Loan B (USD m) (2)"),
    (
        "Run-rate synergies (Phase 1 (Q2)) / BL4793859 (unclassified)",
        (),
        "Run-rate synergies (Phase 1 (Q2)) (unclassified)",
    ),
    ("Term Loan B / BL4793859 (100 (est))", (" (100 (est))",), "Term Loan B (100 (est))"),
    (
        "Term Loan B / BL4793859 (Proxy / BL9999999 (USD m))",
        (" (Proxy / BL9999999 (USD m))",),
        "Term Loan B (Proxy (USD m))",
    ),
    (
        "Term Loan B / BL4793859 (f3) (facility) (2)",
        (" (f3)",),
        "Term Loan B (f3) (facility) (2)",
    ),
    ("Retail / BL1111111 Gross margin", (" Gross margin",), "Retail Gross margin"),
    ("Term Loan B / BL4793859 (EUR)", (" (EUR)",), "Term Loan B (EUR)"),
    ("Revolver / BL4793859 (f3)", (), "Revolver (f3)"),
    ("Term Loan B / BL1111111 (EUR)", (), "Term Loan B / BL1111111 (EUR)"),
    ("Report (G1)", (" (G1)",), "Report"),
)


@pytest.mark.parametrize(("value", "extras", "expected"), LABELS)
def test_m1r_cleaner_label_handles_synthesized_suffixes_nested_parens_and_authored_parens(
    value, extras, expected
):
    c = payload_mod._Cleaner(
        payload_mod.dn.Names({}), {}, "synthetic-run-0001", "Acme plc", _WRITTEN
    )
    assert c.label(value, extras) == expected
    assert c.text(c.label(value, extras)) == c.label(value, extras)


def test_m1r_other_composed_and_numbered_surfaces_strip_bloomberg_codes(snapshots, tmp_path):
    full = snapshots["full"]
    code = "BL4793859"

    def cells(block: str, row: str, column: str, text: str, suffix: str = "") -> snap.SnapshotCell:
        return replace(cell(block, row, column, text), row_suffix=suffix)

    def built(name: str, *new: snap.SnapshotCell) -> dict:
        return build_with(full, name, new)

    outputs = [
        built(
            "EBITDA bridge",
            cells("EBITDA bridge", f"Reported / {code}", "Amount", "1"),
            cells("EBITDA bridge", f"Synergies / {code} (2)", "Amount", "2", " (2)"),
            cells("EBITDA bridge", f"Synergies / {code}", "Amount", "3"),
        ),
        built(
            "Transaction summary",
            cells("Transaction summary", f"Fee / {code}", "Amount", "1"),
            cells("Transaction summary", f"Fee / {code} (2)", "Amount", "2", " (2)"),
        ),
        built(
            "Capital structure",
            cells("Capital structure", f"Term Loan B / {code} (2)", "Principal", "5", " (2)"),
            cells(
                "Capital structure", f"Term Loan B / {code} (2)", "Maturity", "2031-01-01", " (2)"
            ),
            cells("Capital structure", f"Term Loan B / {code} (2)", "Currency", "USD", " (2)"),
            cells(
                "Capital structure",
                f"Term Loan B / {code} (2)",
                "Ranking",
                f"Senior secured / {code}",
            ),
            cells("Capital structure", "Notes", "Principal", "5"),
            cells("Capital structure", "Notes", "Maturity", "2031-01-01"),
            cells("Capital structure", "Notes", "Currency", "EUR"),
            cells("Capital structure", "Notes", "Ranking", f"Senior secured / {code}"),
        ),
        built(
            "Peers and relative value",
            cells(
                "Peers and relative value", f"Peer Co / {code} (2)", "FIGI", "BBG000SYNTH1", " (2)"
            ),
        ),
        built(
            "Historical performance",
            cells("Historical performance", "Bottom line 1", "Text", f"One / {code}"),
            cells("Historical performance", "Bottom line 2", "Text", f"Two / {code}"),
        ),
    ]
    for p in outputs:
        assert not any(code in text for _, text in outside_sources(p))
    portfolio = replace(full.references[0], name=f"CLO / {code} (2)") if full.references else None
    if portfolio is not None:
        p = payload_mod.build_payload(replace(full, references=(portfolio,)))
        assert not any(code in text for _, text in outside_sources(p))
    interim = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    blocks = tuple(
        replace(
            b,
            cells=tuple(
                replace(c, row=f"Aerospace / {code}", row_suffix=" (100 (est))")
                if (b.name, c.row) == ("Income statement", "Revenue")
                else c
                for c in b.cells
            ),
        )
        for b in interim.blocks
    )
    p = payload_mod.build_payload(replace(interim, blocks=blocks))
    assert not any(code in text for _, text in outside_sources(p))


# --- Fix round 2: row labels with a reference suffix (root-cause plan) -------------------------


@pytest.mark.parametrize(
    ("value", "extras", "issuer", "parts", "label"),
    (
        ("Closing Cash (G1)", (" (G1)",), "Acme plc", ("Closing Cash", ""), "Closing Cash"),
        (
            "Closing Cash (G1) (USD)",
            (" (G1)", " (USD)"),
            "Acme plc",
            ("Closing Cash", " (USD)"),
            "Closing Cash (USD)",
        ),
        ("Series A (G1)", (" (G1)",), "Acme plc", ("Series A", " (G1)"), "Series A (G1)"),
        ("Acme plc (G1)", (" (G1)",), "Acme plc", ("Acme plc", ""), "Acme plc"),
        ("p. 4 (G1)", (" (G1)",), "Acme plc", ("", ""), "Unnamed row, name on Sources"),
        ("Closing Cash p. 4", (" p. 4",), "Acme plc", ("Closing Cash", ""), "Closing Cash"),
        ("Fee (Acme CP-1)", (" (Acme CP-1)",), "Acme CP-1", ("Fee", ""), "Fee"),
    ),
)
def test_r2_label_parts_drop_a_reference_suffix_and_keep_a_named_one(
    value, extras, issuer, parts, label
):
    c = cleaner(issuer=issuer)
    assert c.label_parts(value, extras) == parts
    assert c.label(value, extras) == label


def _model_rows(p: dict, title: str) -> list[dict]:
    return [r for s in p["model"]["sections"] if s["title"] == title for r in s["rows"]]


def _rows_named(snapshot: snap.Snapshot, rows: dict[str, str]) -> dict:
    """The payload with the model rows renamed `rows` (old name to new name), in the
    cells and in the CP-1 handoff alike, each new name's closing `(...)` as the row's own suffix."""
    raw = snapshot.model_handoffs["CP-1"]
    for old, new in rows.items():
        raw = raw.replace(old.encode(), new.encode())
    blocks = tuple(
        replace(
            b,
            cells=tuple(
                replace(
                    c,
                    row=rows[c.row],
                    row_suffix=rows[c.row][rows[c.row].index(" (") :] if "(" in rows[c.row] else "",
                )
                if c.row in rows
                else c
                for c in b.cells
            ),
        )
        for b in snapshot.blocks
    )
    return payload_mod.build_payload(
        replace(snapshot, blocks=blocks, model_handoffs={**snapshot.model_handoffs, "CP-1": raw})
    )


def test_r2_a_repeated_reference_suffixed_row_is_numbered_without_the_reference(tmp_path):
    interim = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    p = _rows_named(
        interim,
        {
            "Restructuring costs": "Closing Cash",
            "Pro forma acquisition EBITDA": "Closing Cash (G1)",
        },
    )
    rows = [r for r in _model_rows(p, "Income statement") if r["label"].startswith("Closing")]
    assert sorted(r["label"] for r in rows) == ["Closing Cash", "Closing Cash (2)"]
    for r in rows:
        assert "(G1)" not in r["id"] + r["label"] + r["display"]
        assert r["label"] == r["display"]


def test_r2_a_named_series_suffix_is_kept_and_numbered_whole(tmp_path):
    interim = gathered(tmp_path, cs.MODEL_CASES["interim_adjusted"])
    p = _rows_named(
        interim,
        {
            "Restructuring costs": "Series A (G1)",
            "Pro forma acquisition EBITDA": "Series A (G1) (G1)",
        },
    )
    labels = sorted(
        r["label"] for r in _model_rows(p, "Income statement") if r["label"].startswith("Series")
    )
    assert len(labels) == 2
    assert all(not snap.contains_reference(label) for label in labels)


# --- Fix round 1 of R1: as-reported tables keep every column and row, and draw clean labels ------


def as_reported(snapshot: snap.Snapshot, columns: tuple[str, ...], rows) -> dict:
    ctx = payload_mod._context(snapshot, {}, cleaner())
    table = payload_mod.axis_mod.AsReportedTable("Debt facilities", columns, tuple(rows))
    return payload_mod._as_reported_table(ctx, table)


def table_cell(row: str, column: str, text: str) -> snap.SnapshotCell:
    return snap.SnapshotCell("Model", "Debt facilities", row, column, snap.COPIED, text)


def test_r1_two_columns_cleaning_alike_both_stay_with_their_figures(snapshots):
    a, b = "Note a.pdf", "Note b.pdf"
    drawn = as_reported(
        snapshots["full"],
        (a, b),
        [
            (
                "Term Loan B",
                {a: table_cell("Term Loan B", a, "10"), b: table_cell("Term Loan B", b, "20")},
            )
        ],
    )
    assert len(set(drawn["columns"])) == len(drawn["columns"]) == 2
    assert sorted(c["display"] for c in drawn["rows"][0]["cells"].values()) == ["10", "20"]


def test_r1_two_rows_cleaning_alike_get_distinct_labels(snapshots):
    col = "Amount"
    rows = [("Term Loan B", {col: table_cell("Term Loan B", col, "1")}) for _ in range(2)]
    drawn = as_reported(snapshots["full"], (col,), rows)
    assert [r["label"] for r in drawn["rows"]] == ["Term Loan B", "Term Loan B (2)"]


def test_r1_a_code_closing_a_column_name_is_left_off_before_its_unit(snapshots):
    col = "Security / BL4793859 (USD m)"
    drawn = as_reported(
        snapshots["full"], (col,), [("Term Loan B", {col: table_cell("Term Loan B", col, "5")})]
    )
    assert drawn["columns"] == ["Security (USD m)"]


# --- Fix round 1 of R1: a computed tile takes the unit of the EBITDA row it is computed from -----


def interim_tile(tmp_path: Path, unit: str) -> dict:
    """The interim run's Adj. EBITDA tile with the stated EBITDA row's unit set."""
    snapshot = gathered(tmp_path, cs.MODEL_CASES["interim"])

    def edit(c: snap.SnapshotCell) -> snap.SnapshotCell:
        if c.block != "Financials" or c.row != "EBITDA (Reported)":
            return c
        return replace(c, text=unit) if c.column == "Unit" else c

    blocks = tuple(replace(b, cells=tuple(edit(c) for c in b.cells)) for b in snapshot.blocks)
    return payload_mod.build_payload(replace(snapshot, blocks=blocks))["kpis"]["ltmAdjEbitda"]


def test_r1_a_computed_adj_ebitda_tile_keeps_the_ebitda_rows_unit(tmp_path):
    tile = interim_tile(tmp_path, "GBP millions")
    assert (tile["display"], tile["unit"]) == ("£308.0m", "£m")


def test_r1_a_thousands_ebitda_row_gives_a_thousands_tile(tmp_path):
    tile = interim_tile(tmp_path, "GBP thousands")
    assert (tile["display"], tile["unit"]) == ("£308.0k", "£k")


def test_r1_an_ebitda_row_with_no_unit_gives_no_invented_money(tmp_path):
    tile = interim_tile(tmp_path, "")
    assert tile["unit"] is None
    assert "£" not in tile["display"] and not tile["display"].endswith("m")


# --- Fix round 2 of R1: a unit is drawn only from a row the model computed the figure from --------


def edited_payload(tmp_path: Path, name: str, edit, **others: Path) -> dict:
    """The payload of case `name` (a `CASES` or `MODEL_CASES` key) with its CP-1 text edited and
    the handoffs `others` (by module with `_` for `-`) swapped in."""
    case = cs.CASES.get(name) or cs.MODEL_CASES[name]
    path = tmp_path / "CP-1.md"
    path.write_text(edit(case.handoffs["CP-1"].read_text("utf-8")), encoding="utf-8")
    handoffs = {
        **case.handoffs,
        "CP-1": path,
        **{k.replace("_", "-"): v for k, v in others.items()},
    }
    built = cs.build_case(tmp_path / "run", replace(case, handoffs=handoffs))
    return payload_mod.build_payload(snap.gather(snap.load_run(built.folder, built.stores.both())))


@pytest.mark.parametrize("reported_unit", ["GBP millions", "GBP thousands"])
def test_r1_copied_structuring_ebitda_with_blank_unit_invents_no_money(tmp_path, reported_unit):
    def blanked(text: str) -> str:
        lines = text.split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        assert lines[15].startswith("| EBITDA (Adjusted) |")
        lines[14] = lines[14].replace("| GBP millions |", f"| {reported_unit} |")
        lines[15] = lines[15].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    kpis = edited_payload(tmp_path, "full", blanked)["kpis"]
    assert kpis["ltmAdjEbitda"]["subline"] == ["Structuring EBITDA 351.2"]


def test_r1_copied_liquidity_with_blank_unit_invents_no_money(snapshots):
    cell = snap.SnapshotCell(
        "Snapshot",
        "Financials",
        "Accessible liquidity",
        "FY2025",
        snap.COPIED,
        "324.3",
        module="Model output",
        section="calculation.json",
    )
    blocks = tuple(
        replace(b, cells=(*b.cells, cell)) if (b.sheet, b.name) == ("Snapshot", "Financials") else b
        for b in snapshots["full"].blocks
    )
    assert any(cell in b.cells for b in blocks)
    card = payload_mod.build_payload(replace(snapshots["full"], blocks=blocks))["kpis"]["liquidity"]
    assert (card["display"], card["unit"]) == ("324.3", None)


def bridge_free(text: str) -> str:
    """The full CP-1 with its bridge chart replaced by a FY2025 T4.17 register (CS-R8 case 3):
    312.4 + 20.0 + 8.0 + 10.8 = 351.2, of which AB-2 (8.0) CP-1D calls unrealised."""
    head, _, _ = text.partition("### Chart data: EBITDA bridge")
    rows = (("AB-1", "Restructuring costs", "20.0"), ("AB-2", "Run-rate synergies", "8.0"))
    rows += (("AB-3", "Pro forma acquisition EBITDA", "10.8"),)
    return (
        head + "### T4.14 Model Period Register\n\n"
        "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date | "
        "currency | unit |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| fy25 | 2025 |  | FY | 2025-01-01 | 2025-12-31 | GBP | millions |\n\n"
        "### T4.17 Adjusted EBITDA Bridge\n\n"
        "| addback_id | addback_label | addback_classification | realization_status | "
        "display_priority | period_id | value | status | source_definition | source_id | "
        "source_locator |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        + "".join(
            f"| {i} | {label} | addback | realised | 1 | fy25 | {value} | rep | P | s | p.2 |\n"
            for i, label, value in rows
        )
    )


@pytest.mark.parametrize(
    ("reported", "adjusted", "expected"),
    [
        ("GBP millions", "GBP millions", ("£343.2m", "£m")),
        ("GBP thousands", "GBP millions", ("£343.2m", "£m")),
        ("GBP millions", "", ("343.2", None)),
    ],
)
def test_r1_t417_computed_adj_ebitda_uses_structuring_unit_never_reported_on_blank(
    tmp_path, reported, adjusted, expected
):
    def edit(text: str) -> str:
        lines = bridge_free(text).split("\n")
        for label, unit in (("EBITDA (Reported)", reported), ("EBITDA (Adjusted)", adjusted)):
            (at,) = [i for i, line in enumerate(lines) if line.startswith(f"| {label} |")]
            lines[at] = lines[at].replace("| GBP millions |", f"| {unit} |")
        return "\n".join(lines)

    others = {"CP_1D": cs.HANDOFFS / "CP-1D-interim.md"}
    card = edited_payload(tmp_path, "full", edit, **others)["kpis"]["ltmAdjEbitda"]
    assert (card["display"], card["unit"]) == expected


@pytest.mark.parametrize(
    ("undrawn_unit", "expected"),
    [
        ("GBP millions", ("£324.3m", "£m")),
        (None, ("£324.3m", "£m")),
        ("USD millions", ("324.3", None)),
    ],
)
def test_r1_computed_liquidity_takes_cash_unit_only_when_undrawn_agrees(
    snapshots, payloads, undrawn_unit, expected
):
    snapshot = snapshots["full"]
    ctx = payload_mod._context(
        snapshot, {}, payload_mod._Cleaner(dn.Names({}), {}, "", "", frozenset())
    )
    model = json.loads(json.dumps(payloads["full"]["model"]))
    rows = {r["id"]: r for s in model["sections"] for r in s["rows"]}
    period = payload_mod._Tile.of(model).period
    computed_trace = ctx.traces.add("computed", "note")
    cell = {"value": "324.3", "display": "324.3", "traceId": computed_trace}
    rows["Balance sheet|Liquidity"]["cells"][period] = cell
    rows["Balance sheet|Liquidity"]["unit"] = None
    rows["Balance sheet|Undrawn revolver"]["unit"] = undrawn_unit
    rows["Balance sheet|Undrawn revolver"]["cells"][period] = {
        "value": "150.0",
        "display": "150.0",
        "traceId": None,
    }
    card = payload_mod._liquidity_card(ctx, payload_mod._Tile.of(model))
    assert (card["display"], card["unit"]) == expected


# --- Pre-merge fixes: C-L5 + G-L3 provenance regex and G-L5 ragged T4.18 guard ------------------


def test_cl5_gl3_domain_names_survive_while_filenames_and_32_char_hashes_are_stripped(snapshots):
    c = cleaner()
    assert c.text("Booking.com grew revenue.") == "Booking.com grew revenue."
    assert c.text("growth.Revenue") == "growth.Revenue"
    assert c.label("Booking.com / BL4793859") == "Booking.com"
    assert payload_mod._LEAKS.search("Booking.com") is None
    assert payload_mod._LEAKS.search("growth.Revenue") is None
    for filename in ("notes.pdf", "CP-1.md", "book.xlsx", "data.csv", "notes.docx", "report.pdf"):
        assert payload_mod._LEAKS.search(filename) is not None
        assert c.text(f"See {filename} for detail.") == snap.SOURCE_REFERENCE
        assert c.label(filename) == payload_mod._UNNAMED_ROW
    for short_hash in ("a" * 32, "0" * 64, "deadbeef" * 4):
        assert payload_mod._LEAKS.search(short_hash) is not None
        assert c.text(f"digest {short_hash}") == snap.SOURCE_REFERENCE
        assert c.label(short_hash) == payload_mod._UNNAMED_ROW
        assert short_hash not in c.label(f"Item {short_hash} row")

    files = handoffs()
    files["CP-1A"] = files["CP-1A"].replace("designs and makes", "designs Booking.com and makes")
    files["CP-2"] = files["CP-2"].replace("Aftermarket annuity", "Aftermarket notes.pdf")
    p = payload_mod.build_payload(snap.gather(run_of(files)))
    assert "Booking.com" in (p["narrative"]["businessDescription"]["value"] or "")
    for path, text in outside_sources(p):
        assert "notes.pdf" not in text, (path, text)


def test_gl5_asset_types_ignores_ragged_t418_rows(snapshots, monkeypatch):
    full = snapshots["full"]
    short_table = snap._Table(
        "CP-1",
        "T4.18",
        ("Instrument", "Asset Type"),
        (
            snap._Row(1, ()),
            snap._Row(2, ("Term Loan B",)),
            snap._Row(3, ("Senior Notes", "Bond")),
        ),
    )

    class _FakeDoc:
        def register(self, ident: str) -> snap._Table:
            assert ident == "T4.18"
            return short_table

    ctx = payload_mod._context(full, {}, cleaner())
    monkeypatch.setattr(snap, "_doc", lambda module, raw: _FakeDoc())
    assert payload_mod._asset_types(ctx) == {"bond"}


def test_repeating_decimal_fractions_survive_while_hex_and_64_digit_hashes_are_stripped():
    c = cleaner()
    for fraction in (
        "8.333333333333333333333333333333333333",
        "0.08333333333333333333333333333333333333",
        "8." + "3" * 64,
    ):
        assert payload_mod._LEAKS.search(fraction) is None
        assert c.text(fraction) == fraction
    for digest in (
        "a1b2c3d4" * 4,
        "0" * 64,
        "1234567890" * 6 + "1234",
        "file." + "a" * 64,
        "file." + "a1b2c3d4" * 8,
        "file." + "a1b2c3d4" * 4,
    ):
        assert payload_mod._LEAKS.search(digest) is not None
        assert payload_mod._ISSUER_LEAKS.search(digest) is not None
        assert c.text(f"digest {digest}") == snap.SOURCE_REFERENCE
        assert c.label(digest) == payload_mod._UNNAMED_ROW


def test_ics_d1_single_currency_maturity_wall_with_bracketed_rankings(snapshots):
    full = snapshots["full"]
    p = build_with(
        full,
        "Capital structure",
        (
            cell("Capital structure", "Term Loan A", "Principal", "200.0"),
            cell("Capital structure", "Term Loan A", "Maturity", "2029-06-30"),
            cell("Capital structure", "Term Loan A", "Currency", "GBP"),
            cell("Capital structure", "Term Loan A", "Ranking", "Senior secured (first lien)"),
            cell("Capital structure", "Term Loan B", "Principal", "100.0"),
            cell("Capital structure", "Term Loan B", "Maturity", "2030-06-30"),
            cell("Capital structure", "Term Loan B", "Currency", "GBP"),
            cell("Capital structure", "Term Loan B", "Ranking", "Senior secured (second lien)"),
        ),
    )
    cap = p["capitalStructure"]
    assert cap["maturityWallMixed"] is False
    assert cap["maturityWall"] == [
        {
            "year": "2029",
            "seniority": "Senior secured (first lien)",
            "amount": "200.0",
            "currency": "GBP",
        },
        {
            "year": "2030",
            "seniority": "Senior secured (second lien)",
            "amount": "100.0",
            "currency": "GBP",
        },
    ]


def test_ics_d1_multi_currency_maturity_wall_emits_mixed_flag_and_currency(snapshots):
    full = snapshots["full"]
    p = build_with(
        full,
        "Capital structure",
        (
            cell("Capital structure", "Term Loan B", "Principal", "600.0"),
            cell("Capital structure", "Term Loan B", "Maturity", "2031-03-31"),
            cell("Capital structure", "Term Loan B", "Currency", "USD"),
            cell("Capital structure", "Term Loan B", "Ranking", "Senior secured"),
            cell("Capital structure", "Senior Notes", "Principal", "500.0"),
            cell("Capital structure", "Senior Notes", "Maturity", "2032-09-01"),
            cell("Capital structure", "Senior Notes", "Currency", "EUR"),
            cell("Capital structure", "Senior Notes", "Ranking", "Senior unsecured"),
        ),
    )
    cap = p["capitalStructure"]
    assert cap["maturityWallMixed"] is True
    assert cap["maturityWall"] == [
        {
            "year": "2031",
            "seniority": "Senior secured (USD)",
            "amount": "600.0",
            "currency": "USD",
        },
        {
            "year": "2032",
            "seniority": "Senior unsecured (EUR)",
            "amount": "500.0",
            "currency": "EUR",
        },
    ]


def test_gl2_maturity_wall_does_not_flag_mixed_when_raw_currencies_clean_equal(snapshots):
    full = snapshots["full"]
    p = build_with(
        full,
        "Capital structure",
        (
            cell("Capital structure", "Term Loan A", "Principal", "200.0"),
            cell("Capital structure", "Term Loan A", "Maturity", "2029-06-30"),
            cell("Capital structure", "Term Loan A", "Currency", "GBP / BL4793859"),
            cell("Capital structure", "Term Loan A", "Ranking", "Senior secured"),
            cell("Capital structure", "Term Loan B", "Principal", "100.0"),
            cell("Capital structure", "Term Loan B", "Maturity", "2030-06-30"),
            cell("Capital structure", "Term Loan B", "Currency", "GBP"),
            cell("Capital structure", "Term Loan B", "Ranking", "Senior secured"),
        ),
    )
    cap = p["capitalStructure"]
    assert cap["maturityWallMixed"] is False
    assert cap["maturityWall"] == [
        {
            "year": "2029",
            "seniority": "Senior secured",
            "amount": "200.0",
            "currency": "GBP",
        },
        {
            "year": "2030",
            "seniority": "Senior secured",
            "amount": "100.0",
            "currency": "GBP",
        },
    ]

    p_blank = build_with(
        full,
        "Capital structure",
        (
            cell("Capital structure", "Term Loan A", "Principal", "200.0"),
            cell("Capital structure", "Term Loan A", "Maturity", "2029-06-30"),
            cell("Capital structure", "Term Loan A", "Currency", ""),
            cell("Capital structure", "Term Loan A", "Ranking", "Senior secured"),
            cell("Capital structure", "Term Loan B", "Principal", "100.0"),
            cell("Capital structure", "Term Loan B", "Maturity", "2030-06-30"),
            cell("Capital structure", "Term Loan B", "Currency", "currency not stated"),
            cell("Capital structure", "Term Loan B", "Ranking", "Senior secured"),
        ),
    )
    assert p_blank["capitalStructure"]["maturityWallMixed"] is False

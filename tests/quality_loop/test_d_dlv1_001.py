"""D-DLV1-001, edges beside the answer key (`test_f_dlv1_002.py`): Model row names and column
headings are module text too, rows drawn alike stay apart, and cells without a reference are
untouched. SYNTHETIC: the invented "Northbridge" case with registers appended to its CP-1 handoff.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod

REGISTERS = (
    "\n### T4.10 Operating KPIs\n\n"
    "| KPI | FY2025 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    "| Orders shipped (CP-1D) | 240 | units | Audited count. | |\n"
    "| Churn per NBG_annual_2025.pdf | 11 | units | Per CP-1D. | |\n"
    "| Returns per NBG_interim_2025.pdf | 12 | units | Audited count. | |\n"
)


def _debt(text: str) -> str:
    """The fixture's debt register with a module code in a heading and a reference in a cell."""
    for old, new in (
        ("Annual Amortisation |", "Held (CP-1D) |"),
        ("| First lien | Senior secured | USD", "| Secured. Per NBG_x.pdf, page 3. | A | USD"),
    ):
        assert old in text
        text = text.replace(old, new, 1)
    return text


def _payload(tmp_path: Path, cp1: str) -> dict[str, Any]:
    """The payload with `cp1` as the Model's CP-1."""
    built = cs.build_case(tmp_path / "workspace", cs.CASES["full"])
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    handoffs = {**snapshot.model_handoffs, "CP-1": cp1.encode()}
    return payload_mod.build_payload(replace(snapshot, model_handoffs=handoffs))


def _model_rows(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The payload's model rows by id (`<section title>|<drawn label>`)."""
    return {row["id"]: row for section in payload["model"]["sections"] for row in section["rows"]}


def _strings(tree: object) -> list[str]:
    if isinstance(tree, str):
        return [tree]
    if isinstance(tree, dict):
        return [t for key, item in tree.items() for t in (key, *_strings(item))]
    if isinstance(tree, list):
        return [t for item in tree for t in _strings(item)]
    return []


def _register(payload: dict[str, Any], **where: str) -> list[dict[str, Any]]:
    return [r for r in payload["sources"]["register"] if all(r[k] == v for k, v in where.items())]


def _drawn(payload: dict[str, Any]) -> list[str]:
    """Every string the report draws: all of the payload outside `sources`."""
    return [t for name, tree in payload.items() if name != "sources" for t in _strings(tree)]


def test_model_labels_are_reader_text_and_rows_stay_apart(tmp_path: Path) -> None:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    payload = _payload(tmp_path, _debt(text) + REGISTERS)
    assert not [t for t in _drawn(payload) if "CP-1D" in t or ".pdf" in t]
    rows = _model_rows(payload)
    # the workbook drew "Orders shipped (Earnings quality) (units)": the unit is the row's `unit`
    assert "Credit metrics|Orders shipped (Earnings quality)" in rows
    assert rows["Credit metrics|Orders shipped (Earnings quality)"]["unit"] == "units"

    def row_of(value: str) -> dict[str, Any]:
        (found,) = [
            row
            for row in rows.values()
            if row["id"].startswith("Credit metrics|")
            and any(c["value"] == value for c in row["cells"].values())
        ]
        return found

    churn, returns = row_of("11"), row_of("12")
    assert churn["id"] != returns["id"]
    assert row_of("240")["id"] == "Credit metrics|Orders shipped (Earnings quality)"
    # Sources keeps the written row names exactly
    written = {r["row"] for r in _register(payload, sheet="Model", block="Credit metrics")}
    assert {
        "Churn per NBG_annual_2025.pdf",
        "Returns per NBG_interim_2025.pdf",
        "Orders shipped (CP-1D)",
    } <= written


CITED_LABELS = (
    "\n### T4.10 Operating KPIs\n\n"
    "| KPI | FY2025 | Unit | Basis | Source |\n| --- | --- | --- | --- | --- |\n"
    "| Backlog (annual report p. 14) | 900 | units | Audited count. | |\n"
    "| Headcount (annual report p. 52) | 1,200 | units | Audited count. | |\n"
    "| Backlog (annual report p. 15) | 901 | units | Audited count. | |\n"
    "| Backlog | 902 | units | Audited count. | |\n"
    "| Churn per NBG_annual_2025.pdf | 11 | units | Audited count. | |\n"
    "| NBG_annual_2025.pdf, page 7 | 21 | units | Audited count. | |\n"
    "| NBG_interim_2025.pdf p. 2 | 22 | units | Audited count. | |\n"
    "\n### T4.4 Income statement\n\n"
    "| Metric Name | FY2025 |\n| --- | --- |\n| Order intake | 55 |\n"
    "\n### T4.9 Calculations\n\n"
    "| Metric Name | Period | Calculated Value |\n| --- | --- | --- |\n"
    "| Order intake | FY2025 | Per NBG_annual_2025.pdf, page 3. |\n"
)


def test_a_cited_row_name_stays_distinct_and_reference_free(tmp_path: Path) -> None:
    payload = _payload(tmp_path, CITED_LABELS)
    rows = _model_rows(payload)
    kpis = {
        value: row
        for row in rows.values()
        if row["id"].startswith("Credit metrics|")
        for value in (c["value"] for c in row["cells"].values())
        if value in {"900", "1200", "901", "902", "11", "21", "22"}
    }
    assert set(kpis) == {"900", "1200", "901", "902", "11", "21", "22"}
    assert len({row["id"] for row in kpis.values()}) == 7  # seven rows, none merged
    assert not [t for t in _drawn(payload) if snap.contains_reference(t)]
    assert kpis["902"]["label"] == "Backlog"
    written = {r["row"] for r in _register(payload, sheet="Model", block="Credit metrics")}
    assert {
        "Backlog (annual report p. 14)",
        "Headcount (annual report p. 52)",
        "NBG_annual_2025.pdf, page 7",
        "NBG_interim_2025.pdf p. 2",
    } <= written  # Sources keeps the written names


@pytest.mark.xfail(
    strict=True,
    reason="payload drawn-name gap: a cited row name draws as 'Source reference: see Sources'; the "
    "workbook kept the words (Backlog (2), Churn, Order intake (2)); reported to the controller",
)
def test_a_cited_row_name_keeps_its_own_words(tmp_path: Path) -> None:
    rows = _model_rows(_payload(tmp_path, CITED_LABELS))
    by_value = {
        c["value"]: row["label"]
        for row in rows.values()
        if row["id"].startswith(("Credit metrics|", "As reported|"))
        for c in row["cells"].values()
        if c["value"] in {"900", "1200", "901", "902", "11", "21", "22"}
    }
    assert by_value == {
        "902": "Backlog",
        "900": "Backlog (2)",
        "901": "Backlog (3)",
        "1200": "Headcount",
        "11": "Churn",
        "21": "Unnamed row, name on Sources",
        "22": "Unnamed row, name on Sources (2)",
    }
    assert "As reported|Order intake (2)" in rows


def test_dated_debt_amount_basis_strips_references_and_keeps_written_on_sources(
    tmp_path: Path,
) -> None:
    raw = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8").replace("T4.18", "T4.98")
    period_reg = (
        "\n### T4.14 Period Register\n\n"
        "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date"
        " | currency | unit |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| fy24 | 2024 | | FY | 2024-01-01 | 2024-12-31 | USD | millions |\n"
    )
    debt_table = (
        "\n### T4.18 Debt Facilities\n\n"
        "| facility_id | facility_name | period_id | carrying_value (20261204-120000-01) |\n"
        "| --- | --- | --- | --- |\n"
        "| f1 | Term Loan | fy24 | 500 |\n"
    )
    payload = _payload(tmp_path, raw + period_reg + debt_table)
    assert [t for t in _drawn(payload) if snap.contains_reference(t)] == []
    # GAP (reported): the payload draws no `Amount basis` caption and no debt-instrument "As
    # written" cell, so the basis row `carrying value` and the written column heading
    # `carrying value (20261204-120000-01)` have no payload counterpart. What remains: the dated
    # debt amount is drawn under its facility, and the written text is kept by the register.
    rows = _model_rows(payload)
    (drawn,) = [r for r in rows.values() if r["id"] == "Balance sheet|Term Loan"]
    assert [c["value"] for c in drawn["cells"].values() if c["value"]] == ["500"]
    (kept,) = _register(
        payload, sheet="Model", block="Balance sheet", row="Term Loan", kind="copied"
    )
    assert kept["written"] == "500"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Revenue, per NBG_annual_2025.pdf", "Revenue"),
        ("Revenue; see p. 5", "Revenue"),
        ("Revenue — from annual.pdf", "Revenue"),
        ("Revenue: source NBG.pdf", "Revenue"),
        ("Revenue, see p. 5, from annual.pdf", "Revenue"),
        ("Revenue (see NBG_annual_2025.pdf [p. 5])", "Revenue"),
        ("Revenue (USD [see NBG_annual_2025.pdf])", "Revenue (USD)"),
        ("Revenue (see [p. 5])", "Revenue"),
        ("Per NBG_annual_2025.pdf: Revenue", "Revenue"),
        ("Per unit cost (annual.pdf)", "Per unit cost"),
        ("Revenue by source (NBG_annual_2025.pdf)", "Revenue by source"),
        ("2025 (annual.pdf)", "2025"),
        ("100% (p. 5)", "100%"),
        ("NBG_annual_2025.pdf", ""),
        ("(p. 5)", ""),
    ],
)
def test_label_text_edge_cases(raw: str, expected: str) -> None:
    assert snap.label_text(raw, chips.module_names("full")) == expected


def test_model_composition_with_units_and_closing_bloomberg_codes(tmp_path: Path) -> None:
    """#365 + #412 + #429 composition: Liquidity cash unit, debt money unit on a cited column
    header, and Model rows carrying both a citation and a closing Bloomberg code stay clean and
    distinct while Sources preserves the written names."""
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    old_note = (
        "All money columns below are in the instrument's own currency unless the Reporting "
        "Currency Amount column says otherwise."
    )
    assert old_note in text
    text = text.replace(old_note, "All monetary entries in this table are GBP millions.", 1)
    text, count = re.subn(
        r"(\| (?:Senior secured|Senior unsecured|Secured) \| )(?:USD|EUR|GBP)( \|)",
        r"\g<1>GBP\g<2>",
        text,
    )
    assert count == 5
    for old, new in (
        ("Commitment |", "Commitment (20261204-120000-01) |"),
        ("| Term Loan B | Term loan |", "| Term Loan B (see p. 4) / BL1111111 | Term loan |"),
        ("| Revolving Credit Facility |", "| Term Loan B / BL2222222 |"),
        ("| First lien | Senior secured |", "| First lien / BL9999999 | Senior secured |"),
    ):
        assert old in text
        text = text.replace(old, new, 1)

    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(text, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": cp1_path})
    built = cs.build_case(tmp_path / "workspace", case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    payload = payload_mod.build_payload(snapshot)

    # #429 the Liquidity cash unit is GBP millions: the payload draws it as the card's unit.
    assert payload["kpis"]["liquidity"]["unit"] == "£m"
    assert payload["meta"]["reportingCurrency"] == "GBP"

    # Zero citations, run-code headers or Bloomberg codes leak into anything the report draws.
    drawn = _drawn(payload)
    for leaked in ("see p. 4", "20261204-120000-01", "BL1111111", "BL2222222", "BL9999999"):
        assert not [t for t in drawn if leaked in t], leaked

    # #365 + #412: the cited + coded instruments stay two instruments with their own ids.
    instruments = payload["capitalStructure"]["instruments"]
    assert len({i["id"] for i in instruments}) == len(instruments)
    names = [i["name"] for i in instruments]
    assert "Term Loan B" in names  # the BL2222222 name, code closed off

    # Sources preserves the written names and never stores drawn `· 2` in Row/Handoff text.
    written_rows = {
        r["row"] for r in _register(payload, sheet="Snapshot", block="Capital structure")
    }
    assert {"Term Loan B (see p. 4) / BL1111111", "Term Loan B / BL2222222"} <= written_rows
    assert not [r for r in payload["sources"]["register"] if "· 2" in (r["written"] or "")]
    # GAP (reported): the old `Liquidity (GBP millions)` column header, the Model's debt
    # `Commitment (GBP millions)` header and the written `First lien / BL9999999` cell are not
    # drawn by the payload, so they have no counterpart.


@pytest.mark.xfail(
    strict=True,
    reason="payload drawn-name gap: a cited instrument name draws as 'Source reference: see "
    "Sources'; the workbook drew 'Term Loan B (2)'; reported to the controller",
)
def test_a_cited_and_a_coded_instrument_draw_distinct_names(tmp_path: Path) -> None:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    for old, new in (
        ("| Term Loan B | Term loan |", "| Term Loan B (see p. 4) / BL1111111 | Term loan |"),
        ("| Revolving Credit Facility |", "| Term Loan B / BL2222222 |"),
    ):
        text = text.replace(old, new, 1)
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(text, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": cp1_path})
    built = cs.build_case(tmp_path / "workspace", case)
    payload = payload_mod.build_payload(
        snap.gather(snap.load_run(built.folder, built.stores.both()))
    )
    names = [i["name"] for i in payload["capitalStructure"]["instruments"]]
    assert "Term Loan B (2)" in names


def _suffix_case(tmp_path: Path) -> dict[str, Any]:
    """M1 + L1: a synthesized `row_suffix` containing kept words and a citation strips the
    citation without breaking closing Bloomberg code removal."""
    base = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    anchor = (
        "| Closing Cash | 174.3 | 150.0 | GBP millions | Reported | NBG_annual_2025.pdf, page 55 |"
    )
    assert anchor in base
    t44_add = (
        f"{anchor}\n"
        "| Tranche X / BL4444444 | 100 | 90 | USD millions | Reported | doc, p1 |\n"
        "| Tranche X / BL4444444 | USD (p. 4) | 200 | EUR thousands | Reported | doc, p2 |\n"
        "| Tranche X (see p. 5) / BL8888888 | 300 | 310 | USD millions | Reported | doc, p3 |\n"
        "| Tranche X (see p. 5) / BL8888888 | USD (p. 6) | 400 | EUR thousands | Reported"
        " | doc, p4 |\n"
    )
    raw = base.replace(anchor, t44_add, 1).split("### T4.18", 1)[0]
    raw += (
        "\n### T4.14 Period Register\n\n"
        "| period_id | fiscal_year | period_type | start_date | end_date |\n"
        "| --- | --- | --- | --- | --- |\n"
        "| fy24 | 2024 | FY | 2024-01-01 | 2024-12-31 |\n"
        "\n### T4.18 Debt Facilities\n\n"
        "All monetary entries in this table are GBP millions.\n\n"
        "| facility_id | facility_name | period_id | principal"
        " | Commitment (20261204-120000-01) | Commitment (GBP millions) | Coupon (p. 4) |\n"
        "| --- | --- | --- | --- | --- | --- | --- |\n"
        "| f1 | Term Loan Z / BL5555555 | fy24 | 100 | 50 | note | 5% |\n"
        "| f1 | Term Loan Z / BL5555555 | fy24 | | | | 6% |\n"
    )
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(raw, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": cp1_path})
    built = cs.build_case(tmp_path / "ws", case)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    return payload_mod.build_payload(snapshot)


def test_model_row_suffix_with_citation_strips_closing_bloomberg_code(tmp_path: Path) -> None:
    """M1 + L1: a synthesized `row_suffix` containing kept words and a citation strips the
    citation without breaking closing Bloomberg code removal. GAP (reported): the second Term Loan
    Z row's written key (`... (second FY2024 / Coupon (p. 4) value)`) and the `_debt_caption`
    header-collision check (L1) have no payload counterpart."""
    payload = _suffix_case(tmp_path)
    drawn = _drawn(payload)
    for leaked in (
        *("BL4444444", "BL5555555", "BL8888888", "p. 4", "p. 5", "p. 6"),
        "20261204-120000-01",
    ):
        assert not [t for t in drawn if leaked in t], leaked

    rows = _model_rows(payload)
    assert rows["As reported|Tranche X"]["unit"] == "USD millions"
    assert rows["As reported|Tranche X (200)"]["unit"] == "EUR thousands"
    assert "As reported|Term Loan Z" in rows
    written = {
        r["row"]
        for r in _register(payload, sheet="Model", block="As reported")
        if r["row"].startswith(("Tranche X", "Term Loan Z"))
    }
    assert {
        "Tranche X / BL4444444",
        "Tranche X / BL4444444 (200)",
        "Tranche X (see p. 5) / BL8888888",
        "Tranche X (see p. 5) / BL8888888 (400)",
        "Term Loan Z / BL5555555",
    } <= written


@pytest.mark.xfail(
    strict=True,
    reason="payload drawn-name gap: a cited row suffix draws as 'Source reference: see Sources'; "
    "the workbook kept the words; reported to the controller",
)
def test_model_row_suffix_with_citation_keeps_its_own_words(tmp_path: Path) -> None:
    rows = _model_rows(_suffix_case(tmp_path))
    drawn = {r["label"] for r in rows.values() if r["id"].startswith("As reported|Tranche X")}
    assert drawn == {
        "Tranche X",
        "Tranche X (USD)",
        "Tranche X (200)",
        "Tranche X (2)",
        "Tranche X (2) (USD)",
        "Tranche X (400)",
    }


def test_snapshot_matrix_labels_and_model_comments_strip_citations_paths_and_urls(tmp_path):
    """D-DLV1-001: T4.18 instrument citations never appear on anything the report draws, and Model
    reasons never expose server paths, URLs, or page citations from module gap reasons."""
    import json

    base = cs.CASES["full"]
    cp1_text = (
        base.handoffs["CP-1"]
        .read_text(encoding="utf-8")
        .replace("| Term Loan B |", "| Term Loan B (see p. 12) |")
    )
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(cp1_text, encoding="utf-8")
    built = cs.build_case(
        tmp_path / "run", replace(base, handoffs={**base.handoffs, "CP-1": cp1_path})
    )
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))

    adj = cs.MODEL_CASES["interim_adjusted"]
    built_adj = cs.build_case(tmp_path / "adj", adj)
    snap_adj = snap.gather(snap.load_run(built_adj.folder, built_adj.stores.both()))
    calc = json.loads(snap_adj.model_files["calculation.json"])
    calc["history"]["columns"][0]["values"]["total_leverage"] = {
        "amount": None,
        "reason": "See /Users/secret/run1 p. 12 http://127.0.0.1:8080/x",
    }
    snap_adj = replace(
        snap_adj,
        model_files={**snap_adj.model_files, "calculation.json": json.dumps(calc).encode()},
    )

    drawn_full = _drawn(payload_mod.build_payload(snapshot))
    assert not [t for t in drawn_full if "(see p. 12)" in t]

    # The Model cell comments of the workbook are the payload's `reason` and trace texts.
    payload_adj = payload_mod.build_payload(snap_adj)
    drawn_adj = _drawn(payload_adj)
    # the reason reached the payload, and only Sources holds its text as written
    assert "See /Users/secret/run1 p. 12 http://127.0.0.1:8080/x" in {
        r["written"] for r in payload_adj["sources"]["register"]
    }
    for text in drawn_adj:
        assert "/Users/secret/run1" not in text
        assert "http://127.0.0.1:8080" not in text
        assert "p. 12" not in text

"""D-DLV1-001, edges beside the answer key (`test_f_dlv1_002.py`): Model row names and column
headings are module text too, rows drawn alike stay apart, and cells without a reference are
untouched. SYNTHETIC: the invented "Northbridge" case with registers appended to its CP-1 handoff.
"""

from __future__ import annotations

import re
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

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


def _sheets(tmp_path: Path, cp1: str) -> tuple[Any, list[dict[str, Any]]]:
    """The saved workbook's Model sheet and Sources rows, with `cp1` as the Model's CP-1."""
    built = cs.build_case(tmp_path / "workspace", cs.CASES["full"])
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    handoffs = {**snapshot.model_handoffs, "CP-1": cp1.encode()}
    book = load_workbook(BytesIO(writer.workbook_bytes(replace(snapshot, model_handoffs=handoffs))))
    rows = iter(book["Sources"].values)
    header = next(rows)
    return book["Model"], [dict(zip(header, row, strict=True)) for row in rows]


def test_model_labels_are_reader_text_and_rows_stay_apart(tmp_path: Path) -> None:
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    model, sources = _sheets(tmp_path, _debt(text) + REGISTERS)
    shown = [c.value for row in model.iter_rows() for c in row if isinstance(c.value, str)]
    assert not [t for t in shown if "CP-1D" in t or ".pdf" in t]
    assert "Orders shipped (Earnings quality) (units)" in shown
    assert "Held (Earnings quality)" in shown
    assert "Secured." in shown  # a reference-bearing cell keeps its own words
    # a basis cell without a reference keeps its own words in Sources context
    bases = {
        r["Handoff text"]
        for r in sources
        if r["Sheet"] == "Model" and r["Column"] == "Reported basis"
    }
    assert "Audited count." in bases

    figures = {
        r["Row"]: model[r["Cell"]]
        for r in sources
        if r["Sheet"] == "Model" and r["Block"] == "Credit metrics" and r["Column"] == "FY2025"
    }
    churn = figures["Churn per NBG_annual_2025.pdf"]
    returns = figures["Returns per NBG_interim_2025.pdf"]
    assert (churn.value, returns.value) == (11, 12)
    assert churn.row != returns.row
    assert figures["Orders shipped (CP-1D)"].value == 240
    written = {r["Handoff text"] for r in sources if r["Column"] == "As written"}
    assert "Secured. Per NBG_x.pdf, page 3." in written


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


def test_a_cited_row_name_keeps_its_own_words_and_stays_distinct(tmp_path: Path) -> None:
    model, sources = _sheets(tmp_path, CITED_LABELS)
    names = {
        (r["Block"], r["Row"]): model[r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model" and r["Column"] == "Row label"
    }
    kpis = {
        raw: shown
        for (block, raw), shown in names.items()
        if block == "Credit metrics" and (raw.startswith(("Backlog", "Headcount", "Churn", "NBG_")))
    }
    assert kpis == {
        "Backlog": "Backlog (units)",
        "Backlog (annual report p. 14)": "Backlog (2) (units)",
        "Backlog (annual report p. 15)": "Backlog (3) (units)",
        "Headcount (annual report p. 52)": "Headcount (units)",
        "Churn per NBG_annual_2025.pdf": "Churn (units)",
        "NBG_annual_2025.pdf, page 7": "Unnamed row, name on Sources (units)",
        "NBG_interim_2025.pdf p. 2": "Unnamed row, name on Sources (2) (units)",
    }
    financials = {raw: shown for (block, raw), shown in names.items() if block == "As reported"}
    assert financials["Order intake"] == "Order intake"
    assert financials["Order intake (Per NBG_annual_2025.pdf, page 3.)"] == "Order intake (2)"
    assert not [t for t in names.values() if snap.contains_reference(t)]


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
    model, sources = _sheets(tmp_path, raw + period_reg + debt_table)
    leaked = [
        (c.coordinate, c.value)
        for row in model.iter_rows()
        for c in row
        if isinstance(c.value, str) and snap.contains_reference(c.value)
    ]
    assert leaked == []
    basis_rows = [
        r
        for r in sources
        if r["Block"] == "Balance sheet"
        and r["Row"] == "Term Loan"
        and r["Column"] == "Amount basis"
    ]
    assert len(basis_rows) == 1
    assert basis_rows[0]["Kind"] == "context"
    assert basis_rows[0]["Line"] is None
    assert basis_rows[0]["Handoff text"] == "carrying value"
    written = {
        r["Handoff text"]
        for r in sources
        if r["Block"] == "Debt instruments" and r["Column"] == "As written"
    }
    assert "carrying value (20261204-120000-01)" in written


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
    book = load_workbook(BytesIO(writer.workbook_bytes(snapshot)))

    rows = iter(book["Sources"].values)
    header = next(rows)
    sources = [dict(zip(header, row, strict=True)) for row in rows]

    # #429 Liquidity cash unit header is preserved on Snapshot.
    liquidity_headers = [
        book["Snapshot"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Snapshot"
        and r["Block"] == "Key figures"
        and r["Column"] == "Liquidity"
        and str(r["Row"]).startswith("(header")
    ]
    assert liquidity_headers == ["Liquidity (GBP millions)"]

    # #429 + #365: Debt money unit attaches to the reference-stripped column caption.
    debt_commitment_headers = [
        book["Model"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and r["Column"] == "Commitment (20261204-120000-01)"
        and str(r["Row"]) == "(Debt instruments header)"
    ]
    assert debt_commitment_headers == ["Commitment (GBP millions)"]

    # #365 + #412: Cited + Bloomberg-coded row labels stay distinct without refs or BL codes.
    debt_rows = {
        r["Row"]: book["Model"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and r["Column"] == "Row label"
        and r["Row"].startswith("Term Loan B")
    }
    assert debt_rows["Term Loan B / BL2222222"] == "Term Loan B"
    assert debt_rows["Term Loan B (see p. 4) / BL1111111"] == "Term Loan B (2)"
    assert len(set(debt_rows.values())) == len(debt_rows)

    # Zero citations leak onto Model, and zero Bloomberg codes or run-code headers leak onto any
    # reader sheet.
    for sheet_name in ("Snapshot", "Model", "Inputs", "Matrix"):
        for row in book[sheet_name].iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and not cell.value.startswith("="):
                    if sheet_name == "Model":
                        assert "see p. 4" not in cell.value
                    assert "20261204-120000-01" not in cell.value
                    assert "BL1111111" not in cell.value
                    assert "BL2222222" not in cell.value
                    assert "BL9999999" not in cell.value

    # Sources preserves the written names and never stores drawn `· 2` in Row/Handoff text.
    written_rows = {r["Row"] for r in sources if r["Block"] == "As reported"}
    assert {"Term Loan B (see p. 4) / BL1111111", "Term Loan B / BL2222222"} <= written_rows
    assert any(r["Handoff text"] == "First lien / BL9999999" for r in sources)


def test_model_row_suffix_with_citation_strips_closing_bloomberg_code(tmp_path: Path) -> None:
    """M1 + L1: a synthesized `row_suffix` containing kept words and a citation strips the
    citation without breaking closing Bloomberg code removal, and `_debt_caption` avoids
    colliding with a non-money column sharing `<column> (<unit>)`."""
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
    book = load_workbook(BytesIO(writer.workbook_bytes(snapshot)))

    rows = iter(book["Sources"].values)
    header = next(rows)
    sources = [dict(zip(header, row, strict=True)) for row in rows]

    model_strings = [
        cell.value
        for row in book["Model"].iter_rows()
        for cell in row
        if isinstance(cell.value, str)
    ]
    leaked_tokens = (
        "BL4444444",
        "BL5555555",
        "BL8888888",
        "p. 4",
        "p. 5",
        "p. 6",
        "20261204-120000-01",
    )
    for leaked in leaked_tokens:
        assert not [v for v in model_strings if leaked in v], (leaked, model_strings)

    src_rows = {
        r["Row"]: book["Model"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and r["Column"] == "Row label"
        and r["Row"].startswith("Tranche X")
    }
    assert src_rows == {
        "Tranche X / BL4444444": "Tranche X",
        "Tranche X / BL4444444 (USD (p. 4))": "Tranche X (USD)",
        "Tranche X / BL4444444 (200)": "Tranche X (200)",
        "Tranche X (see p. 5) / BL8888888": "Tranche X (2)",
        "Tranche X (see p. 5) / BL8888888 (USD (p. 6))": "Tranche X (2) (USD)",
        "Tranche X (see p. 5) / BL8888888 (400)": "Tranche X (400)",
    }
    src_units = {
        r["Row"]: r["Handoff text"]
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and r["Column"] == "Unit"
        and r["Row"].startswith("Tranche X")
    }
    assert src_units["Tranche X / BL4444444 (200)"] == "EUR thousands"
    assert src_units["Tranche X (see p. 5) / BL8888888 (400)"] == "EUR thousands"

    debt_rows = {
        r["Row"]: book["Model"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and r["Column"] == "Row label"
        and r["Row"].startswith("Term Loan Z")
    }
    assert debt_rows == {
        "Term Loan Z / BL5555555": "Term Loan Z",
        "Term Loan Z / BL5555555 (second FY2024 / Coupon (p. 4) value)": (
            "Term Loan Z (second FY2024 / Coupon value)"
        ),
    }

    # L1: Commitment (20261204-120000-01) with unit does not collide with non-money
    # "Commitment (GBP millions)" on Model!Debt instruments.
    debt_headers = {
        r["Column"]: book["Model"][r["Cell"]].value
        for r in sources
        if r["Sheet"] == "Model"
        and r["Block"] == "As reported"
        and str(r["Row"]) == "(Debt instruments header)"
    }
    literal_header = "FY2024 / Commitment (GBP millions)"
    assert debt_headers[literal_header] == literal_header
    commit_header = debt_headers["FY2024 / Commitment (20261204-120000-01)"]
    assert commit_header != literal_header
    assert "GBP millions" in commit_header


def test_snapshot_matrix_labels_and_model_comments_strip_citations_paths_and_urls(tmp_path):
    """D-DLV1-001: T4.18 instrument citations never appear on Snapshot or Matrix, and Model cell
    comments never expose server paths, URLs, or page citations from module gap reasons."""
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

    book_full = load_workbook(BytesIO(writer.workbook_bytes(snapshot)))
    for sheet_name in ("Snapshot", "Matrix"):
        assert not any(
            "(see p. 12)" in str(c.value)
            for row in book_full[sheet_name].iter_rows()
            for c in row
            if c.value is not None
        ), sheet_name

    book_adj = load_workbook(BytesIO(writer.workbook_bytes(snap_adj)))
    for row in book_adj["Model"].iter_rows():
        for cell in row:
            if cell.comment is not None:
                text = cell.comment.text
                assert "/Users/secret/run1" not in text
                assert "http://127.0.0.1:8080" not in text
                assert "p. 12" not in text

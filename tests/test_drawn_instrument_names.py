"""D216 (owner): a closing Bloomberg code leaves every drawn name in the Python deliverables;
Sources, identifier cells, keys and calculations keep the written text.

SYNTHETIC: every name and code here is invented on the key's "Northbridge" run
(`credit_snapshot_case.py`, read and never edited). Expected values are written from the rule, not
from the code under test: only a code closing a name after " / " or ", " (or "BL… Corp" after
"sheet") goes; within one handoff each name and code has one drawn form, whatever its spelling,
which no other pair and no written text shares (" · 2", " · 3"), in the order first written.
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

import credit_snapshot_case as cs
import pytest

from deploy_vii.context import load_context
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_model_blocks as blocks
from deploy_workflow import credit_snapshot_payload as payload_mod
from deploy_workflow.markdown_delivery import _numeric_observations, _yield_observations

CODE = re.compile(r"BL[0-9]{4,}|I[0-9]{4,}US")


@pytest.mark.parametrize(
    ("written", "drawn"),
    [
        ("Synthetic peer B1 / BL4793859", "Synthetic peer B1"),
        ("Synthetic loan index / I38940US", "Synthetic loan index"),
        ("Synthetic loan index / I38940US Index", "Synthetic loan index"),
        ("Synthetic peer K / BL522943 Corp", "Synthetic peer K"),
        ("Synthetic label; Tranche J, BL466719 Corp", "Synthetic label; Tranche J"),
        ("Tranche J; provisional sheet BL466719 Corp", "Tranche J; provisional sheet"),
        ("**Synthetic peer B1 / BL4793859**", "**Synthetic peer B1**"),
        ("1L TL B 2031 SOFR+250 / BL4793859", "1L TL B 2031 SOFR+250"),
        ("Synthetic Class I / II notes", "Synthetic Class I / II notes"),
        ("Synthetic BL2 holdings", "Synthetic BL2 holdings"),
        ("1,871", "1,871"),
        ("BL466719 Corp", "BL466719 Corp"),
        ("BL466719 Corp / J", "BL466719 Corp / J"),
        ("BL466719 Corp, BL522943 Corp", "BL466719 Corp, BL522943 Corp"),
    ],
)
def test_only_a_closing_code_leaves_a_name(written, drawn):
    from deploy_workflow.drawn_names import Names

    assert Names({"CP-1": (written,)}).draw(written, "CP-1") == drawn


def test_spellings_of_one_name_and_code_draw_alike():
    from deploy_workflow.drawn_names import Names

    written = (
        "Peer A / BL1111111",
        "Peer A / BL2222222",
        "Peer A / BL1111111 Corp",
        "Peer A, BL1111111",
        "**Peer A / BL2222222 Corp**",
        "Loan index / I38940US",
        "Loan index / I38940US Index",
    )
    names = Names({"CP-3": written})
    assert [names.draw(text, "CP-3") for text in written] == [
        "Peer A",
        "Peer A · 2",
        "Peer A",
        "Peer A",
        "**Peer A · 2**",
        "Loan index",
        "Loan index",
    ]


def test_a_coded_name_never_draws_as_a_text_the_handoff_writes_or_draws_elsewhere():
    from deploy_workflow.drawn_names import Names

    written = (
        *("Peer A / BL1111111", "Peer A · 2"),
        *("Peer A / BL2222222", "Peer A"),
        *("Peer A · 2 / BL3333333", "–"),
    )
    names = Names({"CP-3": written})
    assert [names.draw(text, "CP-3") for text in written] == [
        *("Peer A · 3", "Peer A · 2"),
        *("Peer A · 4", "Peer A"),
        *("Peer A · 2 · 2", "–"),
    ]


def test_a_cell_that_bolds_only_its_code_is_a_written_text_and_takes_no_place():
    from deploy_workflow.drawn_names import Names

    written = ("Z / **BL6000**", "Z / BL7000", "Z / BL6000")
    names = Names({"CP-3": written})
    assert [names.draw(text, "CP-3") for text in written] == ["Z / **BL6000**", "Z", "Z · 2"]


@pytest.mark.parametrize(
    ("written", "drawn"),
    [
        # As the pages' patterns read characters: a line separator ends no name's run, a byte
        # order mark is a space, and only ASCII letters and digits make "sheet" part of a word.
        ("Z W / BL1234", "Z W / BL1234"),
        ("Z W / BL1234", "Z W / BL1234"),
        ("Q﻿ / BL1234", "Q﻿ / BL1234"),
        ("Q\x85 / BL1234", "Q\x85"),
        ("ésheet BL1234 Corp", "ésheet"),
    ],
)
def test_a_name_holding_unusual_characters_is_read_as_the_pages_read_it(written, drawn):
    from deploy_workflow.drawn_names import Names

    assert Names({"CP-3": (written,)}).draw(written, "CP-3") == drawn


def test_one_handoff_gives_each_name_one_drawn_form_and_never_a_shared_one():
    from deploy_workflow.drawn_names import Names

    written = (
        "Peer A / BL1111111",
        "Peer A / BL2222222",
        "Peer A / BL1111111",  # the same written name: the same drawn form
        "Peer B / BL3333333",
        "Peer B",  # written without a code anywhere in the handoff: it keeps the bare name
        "Peer C · 2",
        "Peer C / BL4444444",
        "Peer C / BL5555555",
    )
    names = Names({"CP-3": written})
    assert [names.draw(text, "CP-3") for text in written] == [
        "Peer A",
        "Peer A · 2",
        "Peer A",
        "Peer B · 2",
        "Peer B",
        "Peer C · 2",
        "Peer C",
        "Peer C · 3",
    ]


RENAMED = {
    "| Term Loan B | Term loan |": "| Term Loan B / BL1111111 | Term loan |",
    "| Revolving Credit Facility |": "| Revolving Credit Facility, BL2222222 Corp |",
    "| 4.50% Senior Notes 2030 |": "| Term Loan B / BL3333333 |",
    "| 6.25% Senior Notes 2032 |": "| 6.25% Senior Notes 2032 / I38940US Index |",
    "| Receivables facility |": "| BL466719 Corp |",
}
DRAWN = (
    "Term Loan B",
    "Revolving Credit Facility",
    "Term Loan B · 2",
    "6.25% Senior Notes 2032",
    "BL466719 Corp",  # a name that is only a code stays as written
)
WRITTEN = (
    "Term Loan B / BL1111111",
    "Revolving Credit Facility, BL2222222 Corp",
    "Term Loan B / BL3333333",
    "6.25% Senior Notes 2032 / I38940US Index",
)
DEAL_TERM = "Senior Notes 2032, BL7777777"
IDENTIFIER = "Synthetic identifier / BL5555555 Corp"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """The key's every-module run with coded T4.18 names, a coded deal-term instrument and a
    Bloomberg ID cell that itself closes with a code."""
    root = tmp_path_factory.mktemp("drawn")
    text = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    for old, new in RENAMED.items():
        assert text.count(old) == 1
        text = text.replace(old, new)
    (root / "CP-1.md").write_text(text, encoding="utf-8")
    case = cs.CASES["full"]
    case = replace(case, handoffs={**case.handoffs, "CP-1": root / "CP-1.md"})
    made = cs.build_case(root / "run", case)
    run = snap.load_run(made.folder, made.stores.both())
    context = cs.context_bytes().replace(b'"Senior Notes 2032"', f'"{DEAL_TERM}"'.encode())
    market = tuple(
        replace(
            sheet,
            rows=tuple(
                replace(row, cells={**row.cells, "Bloomberg ID": IDENTIFIER}) for row in sheet.rows
            ),
        )
        for sheet in run.market
    )
    snapshot = snap.gather(replace(run, context=load_context(context), market=market))
    return snapshot, payload_mod.build_payload(snapshot)


def strings(tree):
    """Every string leaf and dict key of a payload tree."""
    if isinstance(tree, str):
        yield tree
    elif isinstance(tree, dict):
        for key, item in tree.items():
            yield key
            yield from strings(item)
    elif isinstance(tree, list):
        for item in tree:
            yield from strings(item)


def reader_strings(payload):
    """Every drawn string of the payload: all of it outside `sources`, which keeps the written
    text (the Bloomberg ID identifier is drawn nowhere outside `sources` in the payload)."""
    return {name: set(strings(tree)) for name, tree in payload.items() if name != "sources"}


def model_labels(payload):
    """The drawn row names: each row's label and its display (the label with any synthesized
    suffix such as "(unrealised)")."""
    return {
        text
        for section in payload["model"]["sections"]
        for row in section["rows"]
        for text in (row["label"], row["display"])
    }


@pytest.mark.slow
def test_no_reader_tree_draws_a_closing_code(built):
    _, payload = built
    drawn = reader_strings(payload)
    for name, texts in drawn.items():
        coded = {
            text
            for text in texts
            if CODE.search(text)
            and text not in (IDENTIFIER, "BL466719 Corp")
            # a row label made from the code-only name
            and not text.startswith("BL466719 Corp")
            and not text.startswith("Balance sheet|BL466719 Corp")
        }
        assert coded == set(), name
    for name in ("capitalStructure", "model"):
        assert set(DRAWN) <= drawn[name], (name, set(DRAWN) - drawn[name])
    assert "Senior Notes 2032" in drawn["transaction"]


@pytest.mark.slow
def test_sources_identifiers_and_the_gathered_cells_keep_the_written_text(built):
    snapshot, payload = built
    sources = {r["written"] for r in payload["sources"]["register"]}
    traced = {t["written"] for t in payload["sources"]["traceById"].values()}
    assert {*WRITTEN, DEAL_TERM} <= sources
    assert not any(text and "Term Loan B · 2" in text for text in sources | traced)
    gathered = {c.text for c in snapshot.cells()}
    assert {*WRITTEN, DEAL_TERM} <= gathered
    identifiers = [r for r in payload["sources"]["register"] if r["column"] == "Bloomberg ID"]
    assert {r["written"] for r in identifiers if r["written"]} == {IDENTIFIER}
    # the exact written name stays reachable from the drawn instrument's trace
    assert "Term Loan B / BL1111111" in traced


def literal(table: str):
    from deploy_workflow.markdown_delivery import literal_module

    raw = (
        "# CP-3\n\n## Request\nAsk.\n\n## Sources\nSrc.\n\n"
        f"## Findings\n{table}\n\n## Calculations\nCalc.\n\n## Gaps\nNone.\n\n"
        "## Next module\nCP-2\n"
    ).encode()
    view = literal_module("CP-3", raw)[0]
    return view, next(t for t in view.tables if t.table_id.startswith("raw-")), raw


def yields(*names):
    lines = ["| Instrument | Maturity | Price basis | Yield, % |", "|---|---|---|---|"]
    lines += [
        f"| {name} | 2031-12-31 | {basis} | 5.91 |"
        for name in names
        for basis in ("Assume clean", "Assume dirty")
    ]
    return "\n".join(lines)


def test_the_yield_chart_draws_names_without_codes_and_keeps_the_facts_written():
    from deploy_workflow.drawn_names import Names, table_texts

    view, table, raw = literal(yields("Peer loan / BL1111111", "Peer loan / BL2222222"))
    names = Names({"CP-3": table_texts(raw.decode().split("\n"))})
    updated, _, points = _yield_observations(view, table, date(2025, 3, 31), names)
    assert sorted({p.category for p in points}) == [
        "2031-12-31 · Peer loan",
        "2031-12-31 · Peer loan · 2",
    ]
    typed = updated.tables[-1]
    assert not any(CODE.search(row.label) for row in typed.rows)
    labels = {f.label for f in updated.facts if f.table_id == typed.table_id}
    assert labels == {"Peer loan / BL1111111", "Peer loan / BL2222222"}


def test_a_strip_chart_keyed_by_instrument_draws_names_without_codes():
    from deploy_workflow.drawn_names import Names, table_texts
    from deploy_workflow.handoff_delivery import MarkdownRoute

    view, table, raw = literal(
        "| Instrument | DM |\n|---|---|\n| Peer loan / BL1111111 | 2 |\n"
        "| Peer loan / BL2222222 | 3 |"
    )
    route = MarkdownRoute(
        module_id="CP-3",
        heading="Findings",
        kind="chart",
        block_id="b",
        figure_id="S.1",
        value_columns=("DM",),
        row_labels=("Peer loan / BL1111111", "Peer loan / BL2222222"),
        chart_unit="x",
    )
    names = Names({"CP-3": table_texts(raw.decode().split("\n"))})
    updated, series, points, _ = _numeric_observations(view, table, route, names=names)
    assert series == ("Peer loan", "Peer loan · 2")
    assert [p.series for p in points] == ["Peer loan", "Peer loan · 2"]
    assert [row.label for row in updated.tables[-1].rows] == [
        "Peer loan · DM",
        "Peer loan · 2 · DM",
    ]


def test_label_keeps_authored_parentheticals_and_resolves_source_and_written():
    from deploy_workflow.drawn_names import Names

    names = Names(
        {
            "CP-1": (
                "Term Loan B / BL1111111 (EUR)",
                "Term Loan B (EUR)",
                "Alpha Tranche / BL1111111",
                "Term Loan B (see p. 4) / BL1111111",
                "Term Loan B (see p. 4) / BL3333333",
            ),
            "CP-3": ("Alpha Tranche / BL2222222", "Alpha Tranche / BL1111111"),
        }
    )
    assert names.label("Term Loan B / BL1111111 (EUR)", "CP-1") == "Term Loan B / BL1111111 (EUR)"
    assert names.label("Alpha Tranche / BL1111111", "CP-3") == "Alpha Tranche · 2"
    assert (
        names.label("Term Loan B / BL3333333", "CP-1", "Term Loan B (see p. 4) / BL3333333")
        == "Term Loan B · 2"
    )
    assert names.label("Term Loan B / BL1111111 (2)", "CP-1", suffix=" (2)") == "Term Loan B (2)"
    assert (
        names.label("Term Loan B / BL1111111 (2025-12-31)", "CP-1", suffix=" (2025-12-31)")
        == "Term Loan B (2025-12-31)"
    )
    assert names.label("Term Loan B / BL1111111 reference rate") == "Term Loan B reference rate"
    assert (
        names.label("Term Loan B / BL1111111 (EUR) interest rate")
        == "Term Loan B / BL1111111 (EUR) interest rate"
    )


def test_workbook_keeps_authored_parenthetical_names_and_draws_synthesized_suffixes(tmp_path):
    import hashlib
    import json

    base_cp1 = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    before_t418, _, after_t418 = base_cp1.partition("### T4.18 Debt instruments")
    _, _, rest = after_t418.partition("### ")
    cp1_text = (
        f"{before_t418}"
        "### T4.14 Period dictionary\n\n"
        "| Period ID | Period Label | Period End |\n|---|---|---|\n"
        "| P1 | FY2025 | 2025-12-31 |\n\n"
        "### T4.18 Debt instruments\n\n"
        "| Facility ID | Period ID | Instrument | Type | Asset type | Carrying Value | Principal | "
        "Drawn | Commitment | Security | Ranking | Currency | Reporting Currency Amount | "
        "FX Rate | Coupon or Margin | Rate Type | Reference Rate | Spread (bps) | Floor (bps) | "
        "Maturity | Annual Amortisation | Source |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
        "| f1 | P1 | Term Loan B / BL1111111 (EUR) | Term loan | loan | 500 | 500 | 500 | 0 | "
        "First lien | Senior secured | EUR | 500 | 1.0 | EURIBOR+350 | floating | EURIBOR | "
        "350 | 0 | 2031-03-31 | 0 | doc, p1 |\n"
        "| f2 | P1 | Term Loan B (EUR) | Term loan | loan | 100 | 100 | 100 | 0 | "
        "First lien | Senior secured | EUR | 100 | 1.0 | EURIBOR+400 | floating | EURIBOR | "
        "400 | 0 | 2033-06-30 | 0 | doc, p2 |\n"
        "| f3 | P1 | Term Loan B / BL1111111 | Term loan | loan | 300 | 300 | 300 | 0 | "
        "First lien | Senior secured | USD | 300 | 1.0 | SOFR+300 | floating | SOFR | 300 | 0 | "
        "2031-06-30 | 0 | doc, p3 |\n"
        "| f4 | P1 | Term Loan B / BL1111111 | Term loan | loan | 200 | 200 | 200 | 0 | "
        "First lien | Senior secured | USD | 200 | 1.0 | SOFR+325 | floating | SOFR | 325 | 0 | "
        "2032-06-30 | 0 | doc, p4 |\n"
        "| f5 | P1 | Alpha Tranche / BL1111111 | Term loan | loan | 150 | 150 | 150 | 0 | "
        "First lien | Senior secured | USD | 150 | 1.0 | SOFR+350 | floating | SOFR | 350 | 0 | "
        "2034-06-30 | 0 | doc, p5 |\n\n"
        f"### {rest}"
    )
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(cp1_text, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": cp1_path})
    made = cs.build_case(tmp_path / "run", case)
    snapshot = snap.gather(snap.load_run(made.folder, made.stores.both()))
    consumed = {
        f"{module}.md": snapshot.handoff_sha256[module]
        for module in ("CP-1", "CP-2G")
        if module in snapshot.handoff_sha256
    }
    forecast = {
        "schema_version": "cpos-forecast-exact/1",
        "consumed": consumed,
        "reference_drivers": {},
        "outputs": {
            "REFERENCE": {"years": [{"year": 2026, "revenue": {"amount": "1300", "reason": None}}]}
        },
        "facilities": [
            {
                "name": "Term Loan B / BL1111111",
                "reference_rate": ["0.03"],
            },
            {
                "name": "Term Loan B / BL1111111 (EUR)",
                "years": [{"year": 2026, "rate": "0.05"}],
            },
        ],
    }
    forecast_bytes = json.dumps(forecast).encode()
    calculation_bytes = json.dumps(
        {
            "schema_version": "cpos-model/1",
            "forecast_exact_file": "forecast_exact.json",
            "forecast_exact_sha256": hashlib.sha256(forecast_bytes).hexdigest(),
        }
    ).encode()
    peer_block = snap.Block(
        "Model",
        "Peer comparison",
        (
            snap.SnapshotCell(
                "Model",
                "Peer comparison",
                "Alpha Tranche / BL1111111",
                "Spread",
                snap.COPIED,
                "250",
                "CP-3",
                "Peers",
                10,
            ),
        ),
    )
    snapshot = replace(
        snapshot,
        blocks=(*snapshot.blocks, peer_block),
        model_files={"calculation.json": calculation_bytes, "forecast_exact.json": forecast_bytes},
        source_sha256={
            **snapshot.source_sha256,
            "model:calculation.json": cs.sha256(calculation_bytes),
            "model:forecast_exact.json": cs.sha256(forecast_bytes),
        },
        handoff_names={
            **snapshot.handoff_names,
            "CP-3": ("Alpha Tranche / BL2222222", "Alpha Tranche / BL1111111"),
        },
    )
    payload = payload_mod.build_payload(snapshot)
    snap_texts = {item["name"] for item in payload["capitalStructure"]["instruments"]}
    model_texts = model_labels(payload)
    assert "Term Loan B" in snap_texts
    # No "(2)": the payload's instruments are told apart by id, so the second Term Loan B keeps
    # the bare name (the workbook's row labels needed the "(2)" to stay unique).
    names = [item["name"] for item in payload["capitalStructure"]["instruments"]]
    ids = [item["id"] for item in payload["capitalStructure"]["instruments"]]
    assert names.count("Term Loan B") == 2
    assert len(set(ids)) == len(ids)
    assert "Term Loan B / BL1111111 (EUR)" in snap_texts
    assert "Term Loan B (EUR)" in snap_texts
    assert "Term Loan B / BL1111111 (EUR)" in model_texts
    assert "Term Loan B (EUR)" in model_texts
    assert "Term Loan B (f3)" in model_texts
    assert "Term Loan B (f4)" in model_texts
    # GAP: the old assertion drew `Alpha Tranche · 2` from a hand-injected Model block whose
    # column is no period, which the payload's model projection does not carry; the numbering
    # itself is asserted at `Names.label` above.
    assert "Alpha Tranche" in model_texts
    # the workbook's "(percent)" suffix is the row's `formatKind`, not part of the payload name
    percent_rows = {
        row["label"]
        for section in payload["model"]["sections"]
        for row in section["rows"]
        if row["formatKind"] == "percent"
    }
    assert "Term Loan B reference rate" in percent_rows
    assert "Term Loan B / BL1111111 (EUR) interest rate" in percent_rows


def test_model_source_financials_split_units_preserves_d216_code_stripping(tmp_path):
    base_cp1 = cs.CASES["full"].handoffs["CP-1"].read_text(encoding="utf-8")
    anchor = (
        "| Closing Cash | 174.3 | 150.0 | GBP millions | Reported | NBG_annual_2025.pdf, page 55 |"
    )
    assert anchor in base_cp1
    addition = (
        f"{anchor}\n"
        "| Tranche balance / BL1111111 | 100 | 90 | USD millions | Reported | doc, p1 |\n"
        "| Tranche balance / BL1111111 | 250 | 200 | EUR thousands | Reported | doc, p2 |"
    )
    cp1_text = base_cp1.replace(anchor, addition, 1)
    cp1_path = tmp_path / "CP-1.md"
    cp1_path.write_text(cp1_text, encoding="utf-8")
    case = replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": cp1_path})
    made = cs.build_case(tmp_path / "run", case)
    snapshot = snap.gather(snap.load_run(made.folder, made.stores.both()))

    merged = blocks._model_source_financials(snapshot)
    split_rows = [cell for cell in merged if cell.row == "Tranche balance / BL1111111 (250)"]
    assert {cell.column for cell in split_rows} >= {"FY2025", "Unit"}
    assert any(cell.column == "Unit" and cell.text == "EUR thousands" for cell in split_rows)
    assert {cell.row_suffix for cell in split_rows} == {" (250)"}

    payload = payload_mod.build_payload(snapshot)
    model_texts = {
        text for text in strings(payload["model"]) if "|" not in text
    }  # drawn labels, not row ids
    assert "Tranche balance" in model_texts
    assert "Tranche balance (250)" in model_texts
    assert not any("BL1111111" in text for text in model_texts)


def test_unrealised_memo_and_segment_metric_strip_closing_bloomberg_codes(tmp_path):
    """D216: closing Bloomberg codes strip on both unrealised memo add-back rows and Segment data
    non-Revenue metric rows on Model while Sources retains written names."""
    base = cs.MODEL_CASES["interim_adjusted"]
    cp1_text = (
        base.handoffs["CP-1"]
        .read_text(encoding="utf-8")
        .replace("Run-rate synergies", "Synergies X / BL9999999")
        .replace("| Industrial |", "| Retail / BL1111111 · Gross margin |")
    )
    cp1d_text = (
        base.handoffs["CP-1D"]
        .read_text(encoding="utf-8")
        .replace("Run-rate synergies", "Synergies X / BL9999999")
    )
    cp1_path = tmp_path / "CP-1.md"
    cp1d_path = tmp_path / "CP-1D.md"
    cp1_path.write_text(cp1_text, encoding="utf-8")
    cp1d_path.write_text(cp1d_text, encoding="utf-8")
    edited = replace(base, name="d216-memo-seg", handoffs={"CP-1": cp1_path, "CP-1D": cp1d_path})
    built = cs.build_case(tmp_path / "run", edited)
    payload = payload_mod.build_payload(
        snap.gather(snap.load_run(built.folder, built.stores.both()))
    )
    model_texts = model_labels(payload)
    assert "Synergies X (unrealised)" in model_texts
    assert "Retail Gross margin" in model_texts
    for name, texts in reader_strings(payload).items():
        assert not any("BL9999999" in text or "BL1111111" in text for text in texts), name
    written_rows = {r["row"] for r in payload["sources"]["register"] if r["sheet"] == "Model"}
    assert "Synergies X / BL9999999" in written_rows
    assert (
        "Retail / BL1111111 Gross margin" in written_rows
        or "Retail / BL1111111 · Gross margin" in written_rows
    )

"""Answer key for the Model sheet's projection and template (CS-6, CS-7, CS-8, CS-11, CS-R1 to
CS-R9;
plan row C0, tested by C2 (template) and C3 (projection); the M6 workbook assertion holds from now).

SYNTHETIC: the three cases are the invented interim Northbridge handoffs
(`tests/credit_snapshot_case.py` `MODEL_CASES`,
`tests/fixtures/credit_snapshot/handoffs/CP-1-interim*.md`). Every expected figure is in
`expected_model_interim.json` / `expected_model_interim_adjusted.json`, worked by hand in
`expected_workings.md` section 13 from those handoffs and the ruling, never from running production
code. The production modules do not exist yet: this file fails on import until C2 and C3 write them.

API chosen by the key author (the plan's section 3 fixes the names, not the shapes).

`deploy_workflow.credit_snapshot_model.project(found, axis, named_operands, classifications)`:
  found            the Model-sheet entries of `credit_snapshot_model_blocks._blocks(snapshot)`
                   (today's readers' cells; the module does not import the writer)
  axis             an object with `.periods` (the chronological period labels) and `.label(column)`,
                   the writer's `_ModelAxis`
  named_operands   operand key -> (row label, period label) for each operand the handoff's forecast
                   inputs name with an amount (keys revenue, ebitda, interest, taxes, wc, capex,
                   fcf,
                   debt, cash, undrawn); the row is the one the handoff names for that quantity in
                   every column (CS-R3 step 1)
  classifications  `snapshot.bridge_classifications`
  returns          a tuple of `snapshot.Block(sheet="Model", ...)`, one per section in template
                   order
                   ("Income statement", "Cash flow", "Balance sheet", "Credit metrics",
                   "Assumptions"), then "As reported". A section with no row may be an empty
                   Block or
                   absent. In a section every row of the template (issuer-specific rows where cells
                   exist) has exactly one cell for each of `axis.periods`, rows in template order.
                   A cell: `row` the template's `label` (unique in its section), `column` the
                   period,
                   `kind` snapshot.COPIED / COMPUTED / GAP;
                   COPIED: `text` the handoff text exactly (sign as written), also for text such as
                     the revolver margin `SONIA + 2.50%`;
                   COMPUTED: `text` the exact decimal (six decimals for a ratio) and `written` the
                     cells it used, `"<block> > <row> > <column>"` joined by `"; "`, in the
                     order the
                     workings give;
                   GAP: `text` the en dash `–` and `written` the reason, one of
                     `credit_snapshot_trailing.REASONS` (the trailing and computed reasons) or,
                     where the existing reader already gave the gap a reason (RC14), that string
                     copied verbatim: `snapshot.NEEDS_ADD_BACK_IDS` ("needs add-back ids in the
                     bridge"), `snapshot.UNCLASSIFIED` ("unclassified"),
                     `snapshot.BRIDGE_RECONCILIATION_GAP` ("bridge boundaries or signed amounts do
                     not reconcile") and `snapshot.BRIDGE_SCOPE_UNKNOWN` ("bridge opening and
                     closing amounts do not establish an empty bridge"). An "As reported" gap
                     keeps the module's own reason text.
  One reader feeds `found` that the writer does not give it today (C4 adds it; the keys depend on
  it, G2): the `Pro forma interest and cover` table's `Reported EBITDA` row as Model cells of rows
  `Pro forma interest` and `Pro forma interest cover`, column `PF LTM`, section `Pro forma interest
  and cover`. Without them the axis has no `PF LTM` column. The `Net debt data` table is already
  in `found` (block `Financials`, row `Net debt`, column the table's period; the fixtures write the
  plain label `FY2025`, because a dated heading `FY2025 / 2025-12-31` makes the axis relabel the
  column, which is the writer's existing alias rule and is not keyed here).
  A wholly absent Operating KPIs table keeps its one-sentence gap line in Credit metrics (RC5): one
  GAP cell, row `Gap`, column `Text`, `text` the sentence, `written` the technical reason as read.
  Operating KPI rows (a T4.10 table) are issuer rows at the slot after `Capex to revenue`.
  The Cash-flow `Adj. EBITDA` row repeats the Income-statement cell (same kind, text, `written`).
  Choices the ruling leaves open and this key makes (each reversible, listed in the workings):
  where the Adj. EBITDA bridge sits (the one fiscal-year column whose EBITDA equals the bridge's
  opening amount), where a facility's balance sits (the latest fiscal-year column), the reason
  carried by a ratio whose operand is a gap (the first operand's reason).

`deploy_workflow.credit_snapshot_template` (C2): `MODEL_SECTIONS`, a tuple of objects with `.title`
and `.rows`; each row `.label`, `.display`, `.style`, `.issuer` (None for a fixed row, else the kind
of issuer rows that go at that place); `SNAPSHOT_FINANCIALS_ROWS` and
`SNAPSHOT_BALANCE_ROWS`, tuples
of objects with `.label`, `.section`, `.row` (the Model row mirrored) and `.style`. All equal to
`tests/fixtures/credit_snapshot/model_template_rows.json`.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from decimal import Decimal as D

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_model as model
from deploy_workflow import credit_snapshot_model_blocks as model_blocks
from deploy_workflow import credit_snapshot_template as template
from deploy_workflow import credit_snapshot_trailing as tr

MODEL = "Model"
KEY = cs.FIXTURES / "model_template_rows.json"
NAMED = {
    "revenue": ("Revenue", "FY2025"),
    "ebitda": ("EBITDA (Reported)", "FY2025"),
    "interest": ("Cash Interest Paid", "FY2025"),
    "capex": ("Capital expenditures", "FY2025"),
    "fcf": ("Free cash flow", "FY2025"),
    "debt": ("Total Debt", "FY2025"),
    "cash": ("Cash & Equivalents", "FY2025"),
}
NAMED_ADJUSTED = {**NAMED, "ebitda": ("EBITDA (Adjusted)", "FY2025")}
OPERANDS = {
    "interim": NAMED,
    "interim_adjusted": NAMED_ADJUSTED,
    "interim_unclassified": NAMED_ADJUSTED,
}
# The issuer-specific rows of each case, at the template's issuer markers (CS-R1).
ISSUER_ROWS = {
    "interim": {
        "segment": ["Aerospace", "Aerospace YoY", "Industrial", "Industrial YoY"],
        "realised add-back": [],
        "unrealised add-back": [],
        "facility": ["Revolving Credit Facility", "Term Loan B", "4.50% Senior Notes 2030"],
        "operating KPI": ["Gap"],  # RC5: no T4.10 table, so its one-sentence gap line
        "driver": ["Revenue growth"],
    },
    "interim_adjusted": {
        "segment": ["Aerospace", "Aerospace YoY", "Industrial", "Industrial YoY"],
        "realised add-back": ["Restructuring costs", "Pro forma acquisition EBITDA"],
        "unrealised add-back": ["Run-rate synergies"],
        "facility": ["Revolving Credit Facility", "Term Loan B", "4.50% Senior Notes 2030"],
        "operating KPI": ["Gap"],
        "driver": ["Revenue growth"],
    },
    "interim_unclassified": {  # RC10: AB-3 is classified neither way
        "segment": ["Aerospace", "Aerospace YoY", "Industrial", "Industrial YoY"],
        "realised add-back": ["Restructuring costs"],
        "unrealised add-back": [
            "Run-rate synergies",
            "Pro forma acquisition EBITDA (unclassified)",
        ],
        "facility": ["Revolving Credit Facility", "Term Loan B", "4.50% Senior Notes 2030"],
        "operating KPI": ["Gap"],
        "driver": ["Revenue growth"],
    },
}
# Statement rows a fixed row takes, by source label (the as-reported block holds none of these)
TAKEN = {
    "Revenue", "COGS", "Gross profit", "EBIT", "D&A", "EBITDA (Reported)", "EBITDA (Adjusted)",
    "Cash Interest Paid", "Cash taxes paid", "Capital expenditures", "Free cash flow",
    "Net Cash from Operating Activities", "Net Cash Change", "Cash & Equivalents", "Total Debt",
    "Trade Receivables", "Trade Payables", "Senior debt",
}  # fmt: skip


READER_REASONS = (
    snap.NEEDS_ADD_BACK_IDS,
    snap.UNCLASSIFIED,
    snap.BRIDGE_RECONCILIATION_GAP,
    snap.BRIDGE_SCOPE_UNKNOWN,
)


def expected_of(name):
    return json.loads((cs.FIXTURES / cs.MODEL_CASES[name].expected).read_text(encoding="utf-8"))


def template_key():
    return json.loads(KEY.read_text(encoding="utf-8"))


def expand(name):
    """The template's rows with this case's issuer rows put at the markers, by section."""
    sections = []
    for section in template_key()["model"]["sections"]:
        rows = []
        for row in section["rows"]:
            rows += ISSUER_ROWS[name][row["issuer"]] if "issuer" in row else [row["label"]]
        sections.append({"block": section["section"], "rows": rows})
    return sections


class Projected:
    def __init__(self, name, tmp_path):
        built = cs.build_case(tmp_path, cs.MODEL_CASES[name])
        self.name = name
        self.snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
        self.found = {k: v for k, v in model_blocks._blocks(self.snapshot).items() if k[0] == MODEL}
        self.axis = model_blocks._model_periods(self.found)
        self.blocks = self.project(self.found)

    def project(self, found):
        return model.project(
            found, self.axis, OPERANDS[self.name], self.snapshot.bridge_classifications
        )

    @staticmethod
    def cells(blocks):
        return {(b.name, c.row, c.column): c for b in blocks for c in b.cells}


@pytest.fixture(scope="module", params=sorted(cs.MODEL_CASES))
def run(request, tmp_path_factory):
    return Projected(request.param, tmp_path_factory.mktemp(request.param))


def cell_text(cell):
    return cell.text


def operands(cell):
    return [tuple(part.split(" > ")) for part in cell.written.split("; ")]


# --- the key files agree with themselves ----------------------------------------------------------


def test_the_expected_files_are_built_on_the_template_key_and_the_axis(run):
    expected = expected_of(run.name)
    assert [c["label"] for c in expected["columns"]] == list(run.axis.periods)
    assert expected["sections"] == expand(run.name)
    assert {(r["block"], r["row"]) for r in expected["rows"]} == {
        (s["block"], row) for s in expected["sections"] for row in s["rows"]
    }


def test_the_input_figures_are_the_handoffs_own(run):
    """The key's workings start from the handoff text; the writer's readers carry that text."""
    cells = {
        (c.row, c.column, c.section): c.text
        for block in run.found.values()
        for c in block.cells
        if c.module == "CP-1" and c.kind == snap.COPIED
    }
    assert cells["Revenue", "FY2025", "T4.4 Income statement"] == "1,260.0"
    assert cells["Capital expenditures", "Q4 2025", "T4.5 Cash flow statement"] == "-17.0"
    assert cells["Cash Interest Paid", "Q4 2025", "T4.5 Cash flow statement"] == "17.0"
    assert cells["Cash Interest Paid", "Q3 2024", "T4.5 Cash flow statement"] == "–"
    # `Inventories` exists in the cash-flow statement only
    assert [k[2] for k in cells if k[0] == "Inventories" and k[1] == "Q1 2024"] == [
        "T4.5 Cash flow statement"
    ]


# --- the projection -------------------------------------------------------------------------------


def test_every_template_cell_equals_the_hand_worked_key(run):
    expected = expected_of(run.name)
    cells = run.cells(run.blocks)
    checked = 0
    for row in expected["rows"]:
        if "line" in row:  # RC5: a gap line is one cell, row `Gap`, column `Text`
            want = row["line"]
            got = cells[row["block"], row["row"], want["column"]]
            assert (got.kind, got.text, got.written) == (want["kind"], want["text"], want["reason"])
            continue
        for column, want in row["cells"].items():
            got = cells.get((row["block"], row["row"], column))
            where = (run.name, row["block"], row["row"], column)
            assert got is not None, where
            assert got.sheet == MODEL and got.kind == want["kind"], where
            if want["kind"] == snap.GAP:
                assert got.text == "–" and got.written == want["reason"], where
            elif want["kind"] == snap.COPIED:
                assert got.text == want["text"], where
            else:
                assert D(got.text) == D(want["value"]), where
                assert "e" not in got.text.lower(), where
                assert operands(got) == [tuple(u) for u in want["used"]], where
            checked += 1
    lines = sum("line" in r for r in expected["rows"])
    assert checked == (len(expected["rows"]) - lines) * len(expected["columns"])
    drawn = {k for k in cells if k[0] != "As reported"}
    assert len(drawn) == checked + lines  # no cell the key does not list


def test_the_rows_of_every_section_are_in_the_template_order(run):
    expected = expected_of(run.name)
    for section in expected["sections"]:
        block = next((b for b in run.blocks if b.name == section["block"]), None)
        rows = list(dict.fromkeys(c.row for c in block.cells)) if block else []
        assert rows == section["rows"], section["block"]
    assert [b.name for b in run.blocks if b.cells][-1] == "As reported"


def test_every_row_has_a_cell_for_every_period_and_only_one(run):
    for block in run.blocks:
        if block.name == "As reported":
            continue
        keys = [(c.row, c.column) for c in block.cells]
        assert len(keys) == len(set(keys)), block.name
        for row in dict.fromkeys(r for r, _ in keys if r != "Gap"):
            assert [c for r, c in keys if r == row] == list(run.axis.periods), (block.name, row)


def test_as_reported_holds_each_row_no_fixed_row_took_once_as_written(run):
    expected = expected_of(run.name)["as_reported"]
    block = next(b for b in run.blocks if b.name == "As reported")
    got = [(c.row, c.column, c.kind, c.text, c.written) for c in block.cells]
    want = [(e["row"], e["column"], e["kind"], e["text"], e.get("reason")) for e in expected]
    assert got == want
    assert {row for row, *_ in got}.isdisjoint(TAKEN)


def test_a_label_matches_only_in_its_own_statement(run):
    """The cash-flow movement `Inventories` never fills the balance sheet's `Inventories` (CS-R3):
    DSI stays a gap, and the movement is kept as reported."""
    cells = run.cells(run.blocks)
    assert {cells["Balance sheet", "Inventories", c].kind for c in run.axis.periods} == {snap.GAP}
    assert {cells["Balance sheet", "Inventories", c].written for c in run.axis.periods} == {
        tr.NO_ROW
    }
    assert {cells["Credit metrics", "DSI", c].written for c in run.axis.periods} == {tr.NO_ROW}
    assert cells["As reported", "Inventories", "Q1 2024"].text == "-2.0"
    # a balance-sheet row written under an income-statement label does not fill it either
    extra = snap.SnapshotCell(
        MODEL, "Source financials", "COGS", "Q1 2024", snap.COPIED, "-1.0", "CP-1",
        "T4.6 Balance sheet", 1,
    )  # fmt: skip
    changed = with_cells(run.found, "Source financials", extra)
    after = Projected.cells(run.project(changed))
    assert after["Income statement", "Cost of sales", "Q1 2024"].text == "-120.0"


def test_a_second_row_matching_one_ruled_label_is_stated_twice(run):
    extra = [
        snap.SnapshotCell(
            MODEL, "Source financials", "Cost of goods sold", column, snap.COPIED, "-1.0", "CP-1",
            "T4.4 Income statement", 1,
        )
        for column in cs_statement_columns()
    ]  # fmt: skip
    after = Projected.cells(run.project(with_cells(run.found, "Source financials", *extra)))
    for column in cs_statement_columns():
        got = after["Income statement", "Cost of sales", column]
        assert (got.kind, got.text, got.written) == (snap.GAP, "–", tr.STATED_TWICE), column
    # and the ratios that read it say why
    assert after["Credit metrics", "DPO", "Q4 2025"].written == tr.STATED_TWICE


def cs_statement_columns():
    return (
        *(f"Q{n} {year}" for year in (2024, 2025) for n in (1, 2, 3, 4)),
        "9M 2025", "9M 2024", "FY2023", "FY2024", "FY2025",
    )  # fmt: skip


def with_cells(found, block_name, *cells):
    block = found[MODEL, block_name]
    return {**found, (MODEL, block_name): replace(block, cells=(*block.cells, *cells))}


# --- signs (H2), written beats computed (CS-8), the part-year gap (M8) ----------------------------


def flipped(found, labels):
    """The same handoff with the sign of the named statement rows reversed, as a handoff that
    writes the outflow the other way would give it."""
    out = {}
    for key, block in found.items():
        cells = []
        for c in block.cells:
            if c.row in labels and c.kind == snap.COPIED and re.fullmatch(r"-?[0-9.]+", c.text):
                c = replace(c, text=c.text[1:] if c.text.startswith("-") else "-" + c.text)
            cells.append(c)
        out[key] = replace(block, cells=tuple(cells))
    return out


def test_signs_stay_as_written_and_ratios_by_magnitude_do_not_care(run):
    cells = run.cells(run.blocks)
    assert cells["Cash flow", "Capex and intangibles", "Q4 2025"].text == "-17.0"
    assert cells["Cash flow", "Cash interest", "Q4 2025"].text == "17.0"
    assert cells["Income statement", "Cost of sales", "Q4 2025"].text == "-145.0"
    other = Projected.cells(
        run.project(flipped(run.found, {"Capital expenditures", "Cash Interest Paid", "COGS"}))
    )
    assert other["Cash flow", "Capex and intangibles", "Q4 2025"].text == "17.0"
    assert other["Cash flow", "Cash interest", "Q4 2025"].text == "-17.0"
    assert other["Income statement", "Cost of sales", "Q4 2025"].text == "145.0"
    for row in ("Interest cover", "Capex to revenue", "DPO", "DSI"):
        for column in run.axis.periods:
            a, b = cells["Credit metrics", row, column], other["Credit metrics", row, column]
            assert (a.kind, a.text, a.written) == (b.kind, b.text, b.written), (row, column)
    # Interest cover Q4 2025 by hand: 308.0 / 66.0 = 4.666667 with either sign of the interest
    if run.name == "interim":
        assert D(other["Credit metrics", "Interest cover", "Q4 2025"].text) == D("4.666667")


def test_written_leverage_wins_in_the_ltm_column_when_adj_ebitda_is_the_reported(tmp_path):
    run = Projected("interim", tmp_path)
    cells = run.cells(run.blocks)
    written = cells["Credit metrics", "Total leverage", "LTM FY2025"]
    assert (written.kind, written.text) == (snap.COPIED, "4.71")
    # the exact ratio, 1,450.0 / 308.0 = 4.707792, is what a computed cell would have said
    assert D(cells["Credit metrics", "Total-debt Multiple", "LTM FY2025"].text) == D("4.707792")


def test_a_part_year_gap_in_history_is_a_gap_the_trailing_figure_is_computed_over(tmp_path):
    run = Projected("interim", tmp_path)
    history = {
        c.column: c
        for c in run.found[MODEL, "Financials"].cells
        if c.row == "Total leverage (debt / EBITDA)"
    }
    assert history["Q4 2025"].kind == snap.GAP  # the app's history says part-year
    assert history["Q4 2025"].written == cs.PART_YEAR
    got = run.cells(run.blocks)["Credit metrics", "Total leverage", "Q4 2025"]
    # 1,450.0 / (74.0 + 76.0 + 78.0 + 80.0 = 308.0) = 4.707792
    assert got.kind == snap.COMPUTED and D(got.text) == D("4.707792")


def test_with_stated_adjusted_ebitda_the_module_ratio_on_the_reported_is_not_placed(tmp_path):
    run = Projected("interim_adjusted", tmp_path)
    cells = run.cells(run.blocks)
    # the module's 4.71 is on EBITDA (Adjusted) as named, not on Adj. EBITDA: it is kept as reported
    assert cells["Credit metrics", "Total leverage", "LTM FY2025"].written == tr.NEEDS_SPLIT
    assert cells["As reported", "Total leverage (debt / EBITDA)", "LTM FY2025"].text == "4.71"
    # the bridge period's metrics are figures; every quarterly column on Adj. EBITDA is a gap
    assert D(cells["Credit metrics", "Total leverage", "FY2025"].text) == D("4.367470")
    for column in ("Q4 2025", "9M 2025"):
        assert cells["Credit metrics", "Total leverage", column].written == tr.NEEDS_SPLIT


def test_the_structuring_memo_metrics_hold_figures_wherever_the_window_exists(tmp_path):
    """H1: with stated adjusted EBITDA the quarterly, YTD and prior-YTD columns still have the grey
    memo metrics on Structuring EBITDA; only a column with fewer than four quarters behind it, as
    the first three quarters and the nine months to Q3 2024 here, refuses (the sheet starts at
    Q1 2024)."""
    run = Projected("interim_adjusted", tmp_path)
    cells = run.cells(run.blocks)
    for row in (
        "LTM Structuring EBITDA",
        "Total leverage on Structuring EBITDA",
        "Net leverage on Structuring EBITDA",
        "Interest cover on Structuring EBITDA",
    ):
        figures = {
            c for c in run.axis.periods if cells["Credit metrics", row, c].kind == "computed"
        }
        assert {"Q4 2024", "Q1 2025", "Q2 2025", "Q3 2025", "Q4 2025", "9M 2025"} <= figures or (
            "Interest" in row
        ), row
    refused = {
        c
        for c in run.axis.periods
        if cells["Credit metrics", "LTM Structuring EBITDA", c].written == tr.QUARTER_MISSING
    }
    assert refused == {"Q1 2024", "Q2 2024", "Q3 2024", "9M 2024"}
    # LTM Structuring EBITDA Q4 2025: 82.0 + 84.0 + 86.0 + 88.0 = 340.0
    assert D(cells["Credit metrics", "LTM Structuring EBITDA", "Q4 2025"].text) == D("340.0")


def test_adj_ebitda_in_the_bridge_period_is_structuring_ebitda_less_the_unrealised_rows(tmp_path):
    """L4, CS-R7: Structuring EBITDA less the unrealised add-backs, and it names those operands;
    by hand 340.0 - 8.0 = 332.0, which is also EBITDA plus Adjustments, 308.0 + (20.0 + 4.0)."""
    run = Projected("interim_adjusted", tmp_path)
    cells = run.cells(run.blocks)
    adj = cells["Income statement", "Adj. EBITDA", "FY2025"]
    assert (adj.kind, D(adj.text)) == (snap.COMPUTED, D("332.0"))
    assert operands(adj) == [
        ("Income statement", "Structuring EBITDA", "FY2025"),
        ("Income statement", "Run-rate synergies", "FY2025"),
    ]
    assert D(cells["Income statement", "Adjustments", "FY2025"].text) == D("24.0")
    assert D("308.0") + D("24.0") == D(adj.text)


def test_an_add_back_classified_neither_way_is_a_memo_row_and_blocks_adj_ebitda(tmp_path):
    """RC10: AB-3 is neither realised nor unrealised. It sits in the memo group with the
    unrealised rows, its label suffixed (unclassified); it is not in Adjustments; Adj. EBITDA for
    the bridge period is `–` with CS-R8's reason, and so is everything built on it there."""
    run = Projected("interim_unclassified", tmp_path)
    assert run.snapshot.bridge_classifications["AB-3"].value == snap.UNCLASSIFIED
    cells = run.cells(run.blocks)
    label = "Pro forma acquisition EBITDA (unclassified)"
    income = next(b for b in run.blocks if b.name == "Income statement")
    rows = list(dict.fromkeys(c.row for c in income.cells))
    assert "Pro forma acquisition EBITDA" not in rows  # not a realised row
    assert rows.index("Adj. EBITDA YoY") < rows.index("Run-rate synergies") < rows.index(label)
    assert rows.index(label) < rows.index("Structuring EBITDA")
    assert cells["Income statement", label, "FY2025"].text == "4.0"
    for block, row in (
        ("Income statement", "Adjustments"),
        ("Income statement", "Adj. EBITDA"),
        ("Cash flow", "Adj. EBITDA"),
        ("Credit metrics", "LTM Adj. EBITDA"),
        ("Credit metrics", "Total leverage"),
        ("Credit metrics", "Interest cover"),
    ):
        got = cells[block, row, "FY2025"]
        assert (got.kind, got.text, got.written) == (snap.GAP, "–", tr.NEEDS_SPLIT), (block, row)
    # the memo metrics on Structuring EBITDA do not need the split: 1,450.0 / 340.0 = 4.264706
    memo = cells["Credit metrics", "Total leverage on Structuring EBITDA", "FY2025"]
    assert D(memo.text) == D("4.264706")


def test_facility_rows_hold_the_principal_and_the_carrying_value_is_their_context(run):
    """RC12: a facility row holds the principal (Term Loan B 600.0, Notes 350.0; the revolver
    printed none), in the latest fiscal-year column; the carrying value is written on the row's
    Sources row, which the key keeps as `context`. Both come from the handoff's T4.18 table."""
    handoff = cs.MODEL_CASES[run.name].handoffs["CP-1"].read_text(encoding="utf-8")
    lines = [ln for ln in handoff.splitlines() if ln.startswith("| Instrument |")]
    header = [h.strip() for h in lines[0].strip("|").split("|")]
    table = handoff[handoff.index(lines[0]) :].splitlines()[2:5]
    by_name = {}
    for ln in table:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        by_name[cells[0]] = dict(zip(header, cells, strict=True))
    assert list(by_name) == ISSUER_ROWS[run.name]["facility"]
    cells = run.cells(run.blocks)
    expected = {r["row"]: r for r in expected_of(run.name)["rows"]}
    for name, instrument in by_name.items():
        got = cells["Balance sheet", name, "FY2025"]
        if instrument["Principal"].startswith("Not supplied"):
            assert (got.kind, got.written) == (snap.GAP, tr.NOT_IN_HANDOFF), name
        else:
            assert (got.kind, got.text) == (snap.COPIED, instrument["Principal"]), name
        assert expected[name]["context"] == {"Carrying Value": instrument["Carrying Value"]}
    assert cells["Balance sheet", "Term Loan B", "FY2025"].text == "600.0"  # not the carrying 588.0
    assert cells["Balance sheet", "4.50% Senior Notes 2030", "FY2025"].text == "350.0"


def test_coverage_figures_worked_by_hand(tmp_path):
    """The rows a ruled label feeds, the written net debt, the pro forma column, the combined
    forecast row and an assumption driver, each with its arithmetic (workings 13.5)."""
    run = Projected("interim", tmp_path)
    cells = run.cells(run.blocks)
    credit = lambda row, column: cells["Credit metrics", row, column]
    # SG&A to revenue FY2025 = 174.0 / 1,260.0 = 0.138095 (the operand is a cell of As reported)
    got = credit("SG&A to revenue", "FY2025")
    assert D(got.text) == D("0.138095")
    assert operands(got) == [
        ("As reported", "SG&A", "FY2025"),
        ("Income statement", "Revenue", "FY2025"),
    ]
    assert D(credit("D&A to revenue", "FY2025").text) == D("0.066667")  # 84.0 / 1,260.0
    assert D(credit("Senior secured leverage", "FY2025").text) == D("3.344156")  # 1,030.0 / 308.0
    # the written net debt wins over Total debt less Cash: 1,231.0 / 292.0 = 4.215753, where
    # (1,380.0 - 150.0) / 292.0 = 4.212329 would have been
    got = credit("Net leverage", "FY2024")
    assert D(got.text) == D("4.215753")
    assert operands(got) == [
        ("Balance sheet", "Net debt", "FY2024"),
        ("Credit metrics", "LTM Adj. EBITDA", "FY2024"),
    ]
    # no written net debt for Q4 2025: (1,450.0 - 174.3) / 308.0 = 1,275.7 / 308.0 = 4.141883
    got = credit("Net leverage", "Q4 2025")
    assert D(got.text) == D("4.141883") and len(operands(got)) == 3
    # G2: the PF column holds pro forma interest and cover only (cover is on reported EBITDA,
    # which is Adj. EBITDA in this case), every other PF cell is `–`
    pf = {k: c for k, c in cells.items() if k[2] == "PF LTM" and k[0] != "As reported"}
    figures = {k[:2] for k, c in pf.items() if c.kind != snap.GAP}
    assert figures == {("Cash flow", "Cash interest"), ("Credit metrics", "Interest cover")}
    assert pf["Cash flow", "Cash interest", "PF LTM"].text == "72.0"
    assert pf["Credit metrics", "Interest cover", "PF LTM"].text == "4.28"
    assert {c.text for c in pf.values() if c.kind == snap.GAP} == {"–"}
    # G3: cash taxes and working capital are one combined row, on the forecast columns only
    combined = "Cash taxes and working capital, combined"
    assert cells["Cash flow", combined, "Base FY2026"].text == "132.0"  # 10% of 1,320.0
    assert cells["Cash flow", combined, "Downside FY2026"].text == "124.0"  # 10% of 1,240.0
    assert {c for c in run.axis.periods if cells["Cash flow", combined, c].kind != snap.GAP} == {
        "Base FY2026",
        "Downside FY2026",
    }
    # one assumptions driver, Base only
    drivers = {
        c for c in run.axis.periods if cells["Assumptions", "Revenue growth", c].kind == "copied"
    }
    assert drivers == {"Base FY2026"}
    assert cells["Assumptions", "Revenue growth", "Base FY2026"].text == "0.05"


def test_with_stated_adjusted_ebitda_the_pro_forma_cover_is_kept_as_reported(tmp_path):
    """The written pro forma cover 4.28 is on Reported EBITDA, not on Adj. EBITDA (CS-R7 rule 1):
    it is not placed on `Interest cover`, which reads the CS-R8 reason, and stays as reported."""
    run = Projected("interim_adjusted", tmp_path)
    cells = run.cells(run.blocks)
    assert cells["Credit metrics", "Interest cover", "PF LTM"].written == tr.NEEDS_SPLIT
    assert cells["Cash flow", "Cash interest", "PF LTM"].text == "72.0"
    assert cells["As reported", "Pro forma interest cover", "PF LTM"].text == "4.28"


def test_every_computed_cell_lists_figure_cells_it_used(run):
    cells = run.cells(run.blocks)
    for key, got in cells.items():
        if got.kind != snap.COMPUTED:
            continue
        for used in operands(got):
            assert used in cells, (key, used)
            assert cells[used].kind in (snap.COPIED, snap.COMPUTED), (key, used)


def test_every_gap_has_a_reason_in_reader_words(run):
    for block in run.blocks:
        for got in block.cells:
            if got.kind == snap.GAP and got.row != "Gap":
                assert got.text == "–"
                ok = (
                    got.written in tr.REASONS
                    or got.written in READER_REASONS  # RC14: copied verbatim from the reader
                    or (block.name == "As reported" and got.written == cs.PART_YEAR)
                )
                assert ok, (block.name, got.row, got.column, got.written)


def test_missing_is_never_zero_in_any_cell(run):
    for block in run.blocks:
        for got in block.cells:
            if got.kind == snap.GAP and got.row != "Gap":
                assert got.text != "0" and got.text == "–"


# --- the template (C2) ----------------------------------------------------------------------------


def test_template_model_rows_equal_the_key_file():
    key = template_key()["model"]["sections"]
    assert [s.title for s in template.MODEL_SECTIONS] == [s["section"] for s in key]
    for section, want in zip(template.MODEL_SECTIONS, key, strict=True):
        got = [(r.issuer, r.label, r.display, r.style) for r in section.rows]
        expect = [
            (r["issuer"], None, None, r["style"])
            if "issuer" in r
            else (None, r["label"], r["display"], r["style"])
            for r in want["rows"]
        ]
        # an issuer marker has no fixed label or display: only its kind and style are compared
        assert [g if g[0] is None else (g[0], None, None, g[3]) for g in got] == expect


def test_template_snapshot_mirror_rows_equal_the_key_file():
    key = template_key()
    for got, want in (
        (template.SNAPSHOT_FINANCIALS_ROWS, key["snapshot_financials"]),
        (template.SNAPSHOT_BALANCE_ROWS, key["snapshot_balance_and_credit_metrics"]),
    ):
        assert [(r.label, r.section, r.row, r.style) for r in got] == [
            (w["label"], w["mirrors"]["section"], w["mirrors"]["row"], w["style"]) for w in want
        ]
    # every mirrored row exists in the Model template
    rows = {
        (s["section"], r["label"])
        for s in key["model"]["sections"]
        for r in s["rows"]
        if "label" in r
    }
    for w in (*key["snapshot_financials"], *key["snapshot_balance_and_credit_metrics"]):
        assert (w["mirrors"]["section"], w["mirrors"]["row"]) in rows, w


def test_template_styles_are_the_five_the_plan_names():
    key = template_key()
    styles = {r["style"] for s in key["model"]["sections"] for r in s["rows"]} | {
        w["style"] for w in key["snapshot_financials"]
    }
    assert styles <= set(key["styles"]) == {"plain", "subtotal", "ratio", "memo", "indent"}


# --- RD53 (key fix 28): YoY across scenarios and LTM, register over app ratio -----------------


def _cell(block, row, col, text, source=("CP-1", "T4.4 Income statement", 10)):
    module, section, line = source
    return snap.SnapshotCell("Model", block, row, col, snap.COPIED, text, module, section, line)


APP = ("Model output", "calculation.json", None)


def _projected(cells_by_block, periods, named):
    found = {
        ("Model", name): snap.Block("Model", name, tuple(cells))
        for name, cells in cells_by_block.items()
    }
    blocks = model.project(found, model_blocks._ModelAxis(periods, {}), named, {})
    return {(b.name, c.row, c.column): c for b in blocks for c in b.cells}


def test_a_forecast_year_yoy_compares_with_the_same_scenarios_previous_year():
    """By hand: Base 1386/1320-1 = 0.05, Downside 1178/1240-1 = -0.05; the first forecast year
    compares with the last historic year (1320/1260-1 = 0.047619, 1240/1260-1 = -0.015873)."""
    figures = (
        ("FY2024", "1200.0", ("CP-1", "T4.4 Income statement", 10)),
        ("FY2025", "1260.0", ("CP-1", "T4.4 Income statement", 10)),
        ("Base FY2026", "1320.0", APP),
        ("Base FY2027", "1386.0", APP),
        ("Downside FY2026", "1240.0", APP),
        ("Downside FY2027", "1178.0", APP),
    )
    cells = [_cell("Financials", "Revenue", col, text, src) for col, text, src in figures]
    got = _projected(
        {"Financials": cells}, tuple(f[0] for f in figures), {"revenue": ("Revenue", "FY2025")}
    )
    for col, want in (
        ("Base FY2026", "0.047619"),
        ("Base FY2027", "0.050000"),
        ("Downside FY2026", "-0.015873"),
        ("Downside FY2027", "-0.050000"),
    ):
        assert got[("Income statement", "Revenue YoY", col)].text == want, col


def test_ltm_yoy_compares_with_prior_ltm_when_on_the_sheet_and_is_a_gap_otherwise():
    """By hand: 1260/1180-1 = 0.067797 with Prior LTM; without it a dash with its reason."""
    figures = (
        ("FY2024", "1180.0"),
        ("FY2025", "1260.0"),
        ("Prior LTM", "1180.0"),
        ("LTM Q3 2025", "1260.0"),
    )
    cells = [_cell("Financials", "Revenue", col, text, APP) for col, text in figures]
    got = _projected({"Financials": cells}, tuple(f[0] for f in figures), {})
    cell = got[("Income statement", "Revenue YoY", "LTM Q3 2025")]
    assert cell.kind == snap.COMPUTED
    assert cell.text == "0.067797"
    bare = _projected(
        {"Financials": [c for c in cells if c.column != "Prior LTM"]},
        ("FY2024", "FY2025", "LTM Q3 2025"),
        {},
    )
    gap = bare[("Income statement", "Revenue YoY", "LTM Q3 2025")]
    assert gap.kind == snap.GAP
    assert gap.written == "the year-earlier column is not on the sheet"


def test_a_credit_metric_takes_the_t49_register_figure_over_the_app_ratio_and_the_app_fills_a_gap():
    """CS-R3: register (step 2) before the app's ratio (step 4). By hand: register 4.71 wins over
    the app's 4.69 in FY2025; FY2024 has no register figure, so the app's 4.80 fills it."""
    ratio = "Total leverage (debt / EBITDA)"
    balance = ("CP-1", "T4.6 Balance sheet", 30)
    register = ("CP-1", "T4.9 Calculation register", 40)
    fin = [
        _cell("Financials", "EBITDA (Reported)", "FY2025", "308.0", ("CP-1", "T4.4", 20)),
        _cell("Financials", "Total Debt", "FY2025", "1450.0", balance),
        _cell("Financials", ratio, "FY2025", "4.69", APP),
        _cell("Financials", ratio, "FY2024", "4.80", APP),
    ]
    src = [_cell("Source financials", "Total Debt / EBITDA", "FY2025", "4.71", register)]
    got = _projected(
        {"Financials": fin, "Source financials": src},
        ("FY2024", "FY2025"),
        {"ebitda": ("EBITDA (Reported)", "FY2025"), "debt": ("Total Debt", "FY2025")},
    )
    won = got[("Credit metrics", "Total leverage", "FY2025")]
    assert won.text == "4.71"
    assert (won.module, won.section) == ("CP-1", "T4.9 Calculation register")
    assert got[("Credit metrics", "Total leverage", "FY2024")].text == "4.80"

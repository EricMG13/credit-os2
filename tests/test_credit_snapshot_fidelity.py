"""The Credit Snapshot answer key and its fidelity check (PR 4, Delivers item 4).

The key is `tests/fixtures/credit_snapshot/` (handoffs, `expected_cells*.json`,
`expected_workings.md`) and `tests/credit_snapshot_case.py`. The implementer of Tasks 2 and 3 edits
none of it. The expected files were written by hand from the handoff text and
`docs/methodology/portfolio-recommendation.md`, never by running `credit_snapshot` or the payload
builder.

Two groups of tests:

- The key itself (pass now): the run folders pass `report_completion` and `verified_delivery`, the
  context pin loads, the references load from a `Store`, every expected copied value is a cell of
  its handoff line, and every hand-derived value equals what `recommendation.py` returns.
- The product against the key: `gather` yields the expected cells, and the report's JSON (the
  payload `credit_snapshot_payload.build_payload` builds, read back from the `credit-snapshot-data`
  script of the HTML `credit_snapshot_html.render_html` writes) is compared with the handoffs
  through its `sources.register` and its drawn sections, using this file's own readers
  (`credit_snapshot_case.pipe_cells`, `physical_lines`), not the builder's.

Entry vocabulary of the expected files: `sheet`, `block`, `row`, `column`, `kind` (copied, gap,
computed, entered at run start, analyst), `value`; copied entries also `module` and the 1-based
`line` of the handoff; `number: true` when the cell must hold a number. A table row's `row` is its
first column's cell; a prose paragraph's is `<section> <n>`. See `expected_workings.md`.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import credit_snapshot_case as cs
import pytest

from deploy_vii.context import load_context
from deploy_workflow import credit_snapshot_axis as axis_mod
from deploy_workflow import credit_snapshot_html as page
from deploy_workflow import credit_snapshot_model_blocks as model_blocks
from deploy_workflow import credit_snapshot_payload as payload_mod
from deploy_workflow import library_index
from deploy_workflow import recommendation as rec
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.cp2_scorecard import parse_scorecard

pytestmark = pytest.mark.slow

READER_SHEETS = ("Snapshot", "Model", "Inputs", "Matrix")
KINDS = ("copied", "gap", "computed", "entered at run start")
SOURCE_KINDS = (*KINDS, "analyst", "basis")
PLACEHOLDER_WORDS = ("FIGI", "bps", "px", "score", "date", "name", "S&P", "Fitch")
MODEL_REFERENCE = re.compile(r"=(?:Model|'Model')!\$([A-Z]+)\$([1-9][0-9]*)")
WORDS = {
    "breached": "breached",
    "within": "within",
    "not_read": "not read",
    "does_not_apply": "does not apply",
}
TDG_SCOPE = "retained real CP-1 handoff, TransDigm, as of 2024-09-30, CP-1 blocks only"
DAMAGED = (
    "The stored portfolio 'jnk' cannot be read: its file is damaged or is not a stored portfolio."
)


# The methodology's constants, typed from docs/methodology/portfolio-recommendation.md (sections 2,
# 4, 5, 6 and 7), never imported from recommendation.py. Each is one `rule` row on Matrix:
# (block, row, column) -> the cell's value (a number, or text for a name).
def _rules() -> dict[tuple[str, str, str], int | str]:
    rules: dict[tuple[str, str, str], int | str] = {}
    table = ((1, 2, 2, 3, 3), (2, 2, 3, 3, 4), (2, 3, 3, 4, 4), (3, 3, 4, 4, 5), (3, 4, 4, 5, 5))
    for credit, line in enumerate(table, start=1):  # section 6: row Credit Score, column Valuation
        for valuation, result in enumerate(line, start=1):
            rules["Recommendation table", f"Credit Score {credit}", f"Valuation {valuation}"] = (
                result
            )
    for row, edge in (("Score 1 edge", 100), ("Score 2 edge", 40), ("Score 4 edge", -40)):
        rules["Valuation bands", row, "Difference (bp)"] = edge  # section 5
    rules["Valuation bands", "Score 5 edge", "Difference (bp)"] = -100
    names = {  # section 2; Valuation 2, 3 and 4 are "not named in the approved design"
        "Credit Score": ("Strong", "Good", "Fair", "Weak", "Stressed"),
        "Valuation": ("Very attractive", None, None, None, "Very unattractive"),
        "Recommendation": ("Strong OW", "Modest OW", "MW", "Modest UW", "Strong UW"),
    }
    for scale, words in names.items():
        for level, word in enumerate(words, start=1):
            rules["Scales", f"{scale} {level}", "Level"] = level
            if word is not None:
                rules["Scales", f"{scale} {level}", "Name"] = word
    rules["Credit Score rules", "Minimum scored factors", "Value"] = 12  # section 4
    rules["Credit Score rules", "Floor level", "Value"] = 4
    rules["Credit Score rules", "Floor factor 1", "Value"] = "Liquidity"
    rules["Credit Score rules", "Floor factor 2", "Value"] = "Maturity profile"
    rules["Credit Score rules", "Cap level", "Value"] = 3  # section 7
    return rules


RULES = _rules()


@pytest.fixture(params=list(cs.CASES))
def built(request, tmp_path):
    return cs.build_case(tmp_path, cs.CASES[request.param])


@pytest.fixture
def full(tmp_path):
    return cs.build_case(tmp_path, cs.CASES["full"])


def expected_of(built) -> dict:
    return cs.expected_cells(built.case)


def key_of(entry: dict) -> tuple[str, str, str, str, str]:
    return (entry["sheet"], entry["block"], entry["row"], entry["column"], entry["kind"])


def gather_only(expected: dict, entry: dict) -> bool:
    """CS-R10, CS-R15: an entry `gather` still produces whose cell the Snapshot no longer draws (its
    home is the Model, or a `context` row on Sources); the key names them in `gather_only`. A
    `Financials` entry is not here: it is resolved on the Model (`Opened.mirror_origin`)."""
    for item in expected.get("gather_only", []):
        if item["block"] != entry["block"] or entry["sheet"] != "Snapshot":
            continue
        if item.get("rows") and entry["row"] not in item["rows"]:
            continue
        if item.get("columns") is not None and entry["column"] not in item["columns"]:
            continue
        return True
    return False


def in_scope(expected: dict, block: str) -> bool:
    return expected["scope_blocks"] is None or block in expected["scope_blocks"]


# --- The key: run folders, context, references (pass now) -----------------------------------------


def test_each_run_folder_passes_report_completion_and_verified_delivery(built):
    completion = library_index.report_completion(built.folder)
    delivery = library_index.verified_delivery(built.folder, completion)
    assert set(delivery["handoffs"]) == set(built.case.handoffs)
    assert completion["delivery_sha256"] == delivery["delivery_sha256"]
    for module, pin in delivery["handoffs"].items():
        raw = library_index.read_pinned(built.folder, pin["path"], pin["sha256"])
        assert raw == built.case.handoffs[module].read_bytes()


def test_a_changed_handoff_no_longer_passes_verified_delivery(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["full"])
    delivery = cs.verified(built.folder)
    path = built.folder / delivery["handoffs"]["CP-1B"]["path"]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(library_index.Refused):
        cs.verified(built.folder)


def test_the_pinned_context_loads_by_its_hash(full):
    completion = library_index.report_completion(full.folder)
    raw_workflow = library_index.read_inside(full.folder, "workflow.json")
    assert completion["workflow_sha256"] == cs.sha256(raw_workflow)
    pin = json.loads(raw_workflow)["sources"]["context"]
    raw = library_index.read_pinned(full.folder, f"inputs/{pin['sha256']}", pin["sha256"])
    context = load_context(raw)
    assert context.identity.sector == "Industrials"
    assert context.run.as_of == cs.AS_OF
    assert [d.instrument for d in context.deal_terms] == ["Term Loan B 2031", "Senior Notes 2032"]
    assert [(r.agency, r.scope) for r in context.ratings] == [
        ("Moody's", "issuer"),
        ("S&P", "issuer"),
        ("Moody's", "facility"),
    ]
    assert [q.kind for q in context.quotes] == ["observed", "indicative_talk"]


@pytest.mark.parametrize("name", ["no_scorecard", "tdg_cp1"])
def test_the_other_runs_pin_no_context(tmp_path, name):
    built = cs.build_case(tmp_path, cs.CASES[name])
    workflow = json.loads((built.folder / "workflow.json").read_text())
    assert "context" not in workflow.get("sources", {})
    assert not (built.folder / "inputs").exists()


def test_references_load_from_a_store(full):
    clo, lvln = full.stores.standing.load("clo"), full.stores.standing.load("lvln")
    assert (len(clo.positions), len(clo.limits), clo.as_of.isoformat()) == (15, 6, "2026-03-20")
    assert (len(lvln.positions), len(lvln.limits), lvln.as_of.isoformat()) == (11, 0, "2026-03-19")
    with pytest.raises(rp.NotStored):
        full.stores.standing.load("jnk")
    assert full.stores.run.keys() == ()


def test_the_reference_less_runs_have_empty_stores(tmp_path):
    built = cs.build_case(tmp_path, cs.CASES["no_scorecard"])
    assert built.stores.standing.keys() == () and built.stores.run.keys() == ()


def test_the_synthetic_fixtures_say_so_in_their_first_line():
    for path in sorted(cs.HANDOFFS.glob("*.md")):
        assert "SYNTHETIC" in path.read_text(encoding="utf-8").split("\n", 1)[0], path.name
    first = (cs.FIXTURES / "expected_workings.md").read_text(encoding="utf-8").split("\n", 1)[0]
    assert "synthetic" in first.lower()


def test_each_expected_file_states_its_scope_and_has_unique_keys():
    for case in cs.CASES.values():
        expected = cs.expected_cells(case)
        assert next(iter(expected)) == "scope"
        assert (expected["scope"] == TDG_SCOPE) == (case.name == "tdg_cp1")
        if case.name != "tdg_cp1":
            assert expected["scope"].startswith("synthetic regression")
        keys = [key_of(e) for e in expected["entries"]]
        assert len(keys) == len(set(keys)), case.name
        assert {e["kind"] for e in expected["entries"]} <= {*KINDS, "analyst"}


def test_every_expected_copied_value_is_a_cell_of_its_handoff_line():
    for case in cs.CASES.values():
        for entry in cs.expected_cells(case)["entries"]:
            if entry["kind"] != "copied":
                continue
            if entry["module"] == cs.RV_MODULE:
                text = cs.rv_cell(case, entry["section"], entry["line"], entry["column"])
                assert text == entry["value"], (case.name, entry)
                continue
            lines = cs.physical_lines(case.handoffs[entry["module"]].read_text("utf-8"))
            if "lines" in entry:  # CS-R10: one cell of lines, `Owner / class: Economic interest`
                rows = [cs.pipe_cells(lines[n - 1]) for n in entry["lines"]]
                assert entry["value"] == "\n".join(f"{r[0]}: {r[2]}" for r in rows), entry
                continue
            raw = lines[entry["line"] - 1]
            held = cs.pipe_cells(raw) if raw.lstrip().startswith("|") else [raw]
            assert entry["value"] in held, (case.name, entry)


def test_the_awkward_cases_are_still_in_the_fixtures():
    cp1 = (cs.HANDOFFS / "CP-1.md").read_text(encoding="utf-8")
    for literal in (
        "| Gross profit | 676.0 | – |",  # a period the table has and leaves empty
        "298.12345678901234567",  # more than 15 significant digits
        "212.0m",  # a unit inside the cell
        "| (40.0) |",  # a bracketed negative stays text
        "| -85.2 | -70.4 |",  # a negative
        "| Revenues, net |",  # the near miss of Revenue
        "| Reporting Currency Amount | FX Rate |",  # T4.18 with them (and none in the other CP-1)
    ):
        assert literal in cp1, literal
    assert "Reporting Currency Amount" not in (cs.HANDOFFS / "CP-1-without-fx.md").read_text(
        "utf-8"
    )
    assert "RESTRUCTURING   COSTS" in (cs.HANDOFFS / "CP-1D.md").read_text(encoding="utf-8")
    assert "| Insufficient Information |" in (cs.HANDOFFS / "CP-1D.md").read_text("utf-8")
    assert "| Market share | Not scored |" in (cs.HANDOFFS / "CP-2.md").read_text("utf-8")


# --- The key against recommendation.py (pass now) -------------------------------------------------


def test_the_credit_score_by_hand_equals_recommendation():
    text = (cs.HANDOFFS / "CP-2.md").read_text(encoding="utf-8")
    scorecard = parse_scorecard(text)
    assert scorecard is not None
    levels = [f.level for f in scorecard.factors if f.level is not None]
    # By hand: 16 factors scored (Market share is Not scored), levels sum to 40, mean 40/16 = 2.5,
    # an exact half rounds toward the weaker score: 3. Liquidity 2 and Maturity profile 3: no floor.
    assert (len(levels), sum(levels)) == (16, 40)
    credit = rec.credit_score(scorecard)
    assert (credit.score, credit.mean, credit.floored) == (3, Fraction(5, 2), False)
    expected = {key_of(e): e for e in cs.expected_cells(cs.CASES["full"])["entries"]}
    assert expected[("Inputs", "Credit Score", "Credit Score", "Value", "computed")]["value"] == "3"


def reading_of(portfolio, bucket, expected):
    return rec.read_limits(
        portfolio,
        sector=expected["cross_check"]["sector"],
        rating_bucket=bucket,
        price=None,
    )


def test_the_hand_derived_reference_values_equal_recommendation(full):
    expected = {key_of(e): e["value"] for e in cs.expected_cells(full.case)["entries"]}
    check = cs.expected_cells(full.case)["cross_check"]
    for item in check["references"]:
        portfolio = full.stores.standing.load(item["key"])
        name = item["name"]
        pairs = {(p.asset_type, p.rating_bucket) for p in portfolio.positions}
        rows = {k[2] for k in expected if k[:2] == ("Matrix", "Reference medians")}
        assert {f"{name} / {a} / {b}" for a, b in pairs} == {r for r in rows if r.startswith(name)}
        for asset, bucket in pairs:
            probe = rec.Instrument("probe", asset, bucket, Decimal(0), Decimal(100))
            valued = rec.valuation(probe, portfolio)
            row = f"{name} / {asset} / {bucket}"

            def got(column, row=row):
                return expected[("Matrix", "Reference medians", row, column, "computed")]

            assert cs.same_figure(str(valued.median_bp), got("Median"))
            assert (str(valued.names), rec.MEASURE_WORDS[valued.measures[0]]) == (
                got("Names"),
                got("Measure"),
            )
            assert got("As of") == rp.long_date(portfolio.as_of)
            assert (valued.names < rec.MIN_NAMES) == (
                ("Matrix", "Reference medians", row, "Note", "computed") in expected
            )
        assert_limits_by_hand(expected, check, item, portfolio)


def assert_limits_by_hand(expected, check, item, portfolio):
    name, parameters = item["name"], item["rating_limits"] + item["price_floors"]
    sector = reading_of(portfolio, None, {"cross_check": check})
    breached = [r.limit.parameter for r in sector if r.outcome == "breached"]
    shown = [
        expected[k]
        for k in expected
        if k[1:3] == ("Breached sector limits", name) and k[0] == "Matrix"
    ]
    assert shown == breached
    unread = [
        r.limit.parameter
        for r in sector
        if r.outcome == "not_read" and r.limit.parameter not in parameters
    ]
    count = expected.get(("Matrix", "Limits not read", name, "Count", "computed"))
    assert count == str(len(unread))
    names = expected.get(("Matrix", "Limits not read", name, "Names", "computed"))
    assert names == ("; ".join(unread) if unread else None)
    for parameter in item["rating_limits"]:
        for bucket in check["buckets"]:
            outcome = next(
                r.outcome
                for r in reading_of(portfolio, bucket, {"cross_check": check})
                if r.limit.parameter == parameter
            )
            row = f"{name} / {parameter}"
            assert expected[("Matrix", "Rating limits", row, bucket, "computed")] == WORDS[outcome]
    for parameter in item["price_floors"]:
        floor = next(r for r in sector if r.limit.parameter == parameter).limit.quantity
        assert expected[
            ("Matrix", "Price floors", f"{name} / {parameter}", "Floor", "computed")
        ] == (str(floor.value))
    weight = rp.issuer_weight(portfolio, borrower=check["issuer"])
    gap = ("Matrix", "Issuer weight", name, "Weight (%)", "gap")
    if item["weight"] is None:
        assert weight.weight is None and weight.matched == 0 and gap in expected
    else:
        assert str(weight.weight) == item["weight"]
        assert (
            expected[("Matrix", "Issuer weight", name, "Weight (%)", "computed")] == item["weight"]
        )


def test_the_number_rule_and_renderer_the_fidelity_test_uses():
    for text in ("2", "-85.2", "1,234.5", "600.0", "0.7875", "123456789012345", "-0.5"):
        assert cs.is_plain_decimal(text), text
    for text in (
        "212.0m",
        "(40.0)",
        "3.73x",
        "12.5%",
        "298.12345678901234567",
        "1,23,4",
        "–",
        "2-3",
    ):
        assert not cs.is_plain_decimal(text), text
    assert cs.render_number(1234.5, "#,##0.0") == "1234.5"
    assert cs.render_number(-2347, "#,##0;(#,##0)") == "-2347"
    assert cs.render_number(0.7875, "0.0000") == "0.7875"
    assert cs.render_number(600.0, "0.0") == "600.0"
    for bad in ("General", "0.00%", "General;General", "#,##0.0;(#,##0)", "0.0E+00"):
        with pytest.raises(AssertionError):
            cs.render_number(1.5, bad)
    assert cs.pipe_cells("| a | b \\| c | |") == ["a", "b | c", ""]
    assert cs.physical_lines("a\r\nb\n") == ["a", "b"]


# --- The product against the key: gather (red until Task 2) ---------------------------------------


def gathered(built):
    from deploy_workflow import credit_snapshot as snapshot

    return snapshot.gather(snapshot.load_run(built.folder, built.stores.both()))


def test_gather_yields_exactly_the_expected_cells(built):
    expected = expected_of(built)
    cells = [c for c in gathered(built).cells() if c.kind in KINDS]
    got = {(c.block, c.row, c.column, c.kind): c for c in cells}
    # One value may be listed twice (a median on Matrix and on Inputs) but never two values.
    assert len({(c.block, c.row, c.column, c.kind, c.text) for c in cells}) == len(got)
    # `writer_only`: a cell the retired workbook's formula layer drew (a `–` multiple on a facility
    # row, CS-R10), not one `gather` produces
    wanted = {
        key_of(e)[1:]: e
        for e in expected["entries"]
        if e["kind"] in KINDS and not e.get("writer_only")
    }
    for key, entry in wanted.items():
        assert key in got, f"missing {key}"
        assert cs.same_figure(got[key].text, entry.get("gather_text", entry["value"])), (
            key,
            got[key].text,
        )
        if entry["kind"] == "copied":
            assert (got[key].module, got[key].line) == (entry["module"], entry["line"]), key
            if "section" in entry:
                assert got[key].section == entry["section"], key
    unexpected = [k for k in got if in_scope(expected, k[0]) and k not in wanted]
    assert unexpected == []
    assert {c.block for c in cells}.isdisjoint(expected["absent_blocks"])


def test_an_unreadable_reference_shows_the_stores_sentence(full):
    (full.stores.standing.root / "jnk.json").write_bytes(b"not a stored portfolio")
    cells = [c for c in gathered(full).cells() if c.block == "Reference status"]
    row = [c for c in cells if c.row == rp.JNK.name]
    assert [(c.column, c.kind, c.text) for c in row] == [("Status", "gap", DAMAGED)]


def test_a_context_the_completion_does_not_pin_is_a_gap_not_a_crash(full):
    from deploy_workflow import credit_snapshot as snapshot

    path = full.folder / "workflow.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "edited": True}))
    run = snapshot.load_run(full.folder, full.stores.both())
    assert isinstance(run.context, snapshot.ContextGap) and run.context.reason
    cells = snapshot.gather(run).cells()
    assert not [c for c in cells if c.kind == "entered at run start" and c.block != "Header"]


def test_load_run_refuses_what_is_not_verified(tmp_path):
    from deploy_workflow import credit_snapshot as snapshot

    tampered = cs.build_case(tmp_path / "a", cs.CASES["full"])
    delivery = cs.verified(tampered.folder)
    path = tampered.folder / delivery["handoffs"]["CP-2"]["path"]
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(library_index.Refused):
        snapshot.load_run(tampered.folder, tampered.stores.both())
    unfinished = cs.build_case(tmp_path / "b", cs.CASES["full"])
    for record in unfinished.folder.glob("completed-*.json"):
        record.unlink()
    with pytest.raises(library_index.Refused):
        snapshot.load_run(unfinished.folder, unfinished.stores.both())


# --- The product against the key: the report's JSON -----------------------------------------------

PUBLIC = cs.TESTS.parent / "web" / "public"
REPORT_SECTIONS = {
    *("schema", "meta", "header", "recommendations", "kpis", "narrative", "ebitdaBridge"),
    *("transaction", "capitalStructure", "relativeValue", "scorecard", "model", "sources"),
}
DATA_SCRIPT = re.compile(
    r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>', re.DOTALL
)


def report_json(payload: dict, tmp_path: Path) -> dict:
    """The payload as the standalone HTML carries it: rendered with stand-in bundle files (the
    page's own assembly is pinned in test_credit_snapshot_html.py), the data script read back."""
    assets = tmp_path / "snapshot-assets"
    assets.mkdir(exist_ok=True)
    (assets / "snapshot.js").write_text("window.ran = 1;", encoding="utf-8")
    (assets / "snapshot.css").write_text(":root { --a: 1 }", encoding="utf-8")
    document = page.render_html(payload, assets_dir=assets, public_dir=PUBLIC)
    found = DATA_SCRIPT.search(document)
    assert found is not None
    return json.loads(found.group(1))


def source_rows(payload: dict) -> list[dict]:
    """`sources.register`, each row under the heading the retired Sources sheet gave its fields."""
    sources = payload["sources"]
    return [
        {
            "Sheet": r["sheet"],
            "Kind": r["kind"],
            "Block": r["block"],
            "Row": r["row"],
            "Column": r["column"],
            "Module": r["module"],
            "Section": r["section"],
            "Line": None if r["line"] is None else int(r["line"]),
            "Handoff text": r["written"],
            "Handoff sha256": r["sha256"],
            "Run": sources["runId"],
            "As of": payload["meta"]["asOf"],
        }
        for r in sources["register"]
    ]


def drawn_strings(payload: dict, *, skip: tuple[str, ...] = ("sources",)) -> list[str]:
    """Every string the report draws outside its `sources` (and the sections named in `skip`):
    values, not keys."""
    found: list[str] = []

    def walk(value: object) -> None:
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk({k: v for k, v in payload.items() if k not in skip})
    return found


def model_cell(payload: dict, title: str, label: str, period: str) -> dict:
    """The drawn Model cell of section `title`, row `label`, period `period` (its written label)."""
    ids = {p["label"]: p["id"] for p in payload["model"]["periods"]}
    (section,) = [s for s in payload["model"]["sections"] if s["title"] == title]
    (row,) = [r for r in section["rows"] if r["label"] == label]
    return row["cells"][ids[period]]


def _is_undrawn(row: dict) -> bool:
    """A cell the report draws no text for: the register holds it and its own check reads it."""
    return (
        row["Kind"] in FACE_ONLY
        or (row["Block"], row["Column"]) in UNDRAWN
        or (
            (row["Block"], row["Column"]) == ("EBITDA bridge", "Step")
            and row["Row"] in BRIDGE_ENDPOINTS
        )
        # earlier years of the EBITDA measures and the card's key findings stay on Sources
        or (row["Block"] == "EBITDA measures" and row["Column"] in EARLIER_YEARS)
        or (row["Block"] == HISTORY_CARD and row["Row"].startswith("Key findings"))
    )


def _input_text(payload: dict, row: dict, written: str) -> str:
    """An analyst input the report draws on more than one surface: `written` where every surface
    shows it, else a marker that matches nothing."""
    if row["Block"] == "Credit Score":
        shown = [
            payload["kpis"]["creditScore"]["value"],
            payload["recommendations"]["creditScore"]["score"],
        ]
        drawn = [[v] for v in shown]
    else:
        drawn = [
            [a["value"] for a in payload[name]["assessments"] if a["label"] == row["Row"]]
            for name in ("header", "scorecard")
        ]
    ok = all(any(v is not None and holds(str(v), written) for v in values) for values in drawn)
    return written if ok else NOT_DRAWN


def _cell_texts(cell: dict) -> set[str | None]:
    return {cell["display"], cell["value"], cell["reason"]}


def _drawn_cell_text(cell: dict, row: dict, written: str) -> str | None:
    """What a drawn Model cell shows for the register row: a computed figure is its value; any
    other cell shows `written` or none."""
    if row["Kind"] == "computed" and cell["value"] is not None:
        return str(cell["value"])
    return written if holds_any(_cell_texts(cell), written) else None


def _period_dates_text(model: dict, row: dict, written: str) -> str:
    periods = [p for p in model["periods"] if p["id"].split(" / ")[0] == row["Row"]]
    return written if holds_any({t for p in periods for t in scalars(p)}, written) else NOT_DRAWN


def _section_model_text(model: dict, row: dict, written: str) -> str | None:
    period = row["Column"].split(" / ")[0]
    ids = {p["id"] for p in model["periods"] if p["id"].split(" / ")[0] == period}
    for section in (s for s in model["sections"] if s["title"] == row["Block"]):
        for drawn_row in (r for r in section["rows"] if r["label"] == row["Row"]):
            for at in ids & drawn_row["cells"].keys():
                if (text := _drawn_cell_text(drawn_row["cells"][at], row, written)) is not None:
                    return text
    return None


def _table_model_text(model: dict, row: dict, written: str) -> str | None:
    for table in (t for t in model["asReportedTables"] if t["title"] == row["Block"]):
        for drawn_row in (r for r in table["rows"] if r["label"] == row["Row"]):
            cell = drawn_row["cells"].get(row["Column"])
            if cell is not None and (text := _drawn_cell_text(cell, row, written)) is not None:
                return text
    return None


class Opened:
    """The report of one built case, read back from its HTML data script, with its register rows
    (`sources.register`) and the gathered cells they were built from."""

    def __init__(self, built, tmp_path: Path):
        self.built = built
        self.expected = expected_of(built)
        self.snapshot = gathered(built)
        drawn = payload_mod.build_payload(self.snapshot)
        self.payload = report_json(drawn, tmp_path)
        assert self.payload == json.loads(json.dumps(drawn)), "the HTML carries the payload"
        self.rows = source_rows(self.payload)

    def on_sheets(self):
        return [r for r in self.rows if r["Sheet"] in READER_SHEETS]

    def find(self, entry: dict) -> list[dict]:
        wanted = dict(zip(("Sheet", "Block", "Row", "Column", "Kind"), key_of(entry), strict=True))
        return [r for r in self.rows if all(r[k] == v for k, v in wanted.items())]

    def text_in(self, row: dict) -> str:
        """The text the report DRAWS for a register row's cell, read from the drawn payload
        section that carries its block (`DRAWN_BY`), never from the gathered cells or the
        register's own text: the row's written text when the section draws it, else a marker
        that matches nothing. A Model row is found in the drawn section or as-reported table of
        its title; a block with no reader surface (Inputs, Sources) is the register's own text."""
        written = row["Handoff text"] or ""
        if _is_undrawn(row):
            return written  # the report draws no text for it; the register holds it
        if (own := self.own_surface_text(row, written)) is not None:
            return own
        sections = DRAWN_BY.get((row["Sheet"], row["Block"]))
        if (row["Block"], row["Row"]) in (
            ("Header", "Run date"),
            ("Header", "Run kind"),
            ("Header", "Pathway"),
        ):
            sections = ("meta",)  # the run's own date and kind are the report's meta
        if sections is None:
            raise AssertionError(f"no drawn section is named for {row['Sheet']}/{row['Block']}")
        if not sections:  # no reader surface: the register is the only place the cell is held
            return written
        drawn = {text for name in sections for text in scalars(self.payload[name])}
        if is_marker(written):  # a marker is drawn as the dash on the section's own figure
            return written if any(self.payload[name] for name in sections) else NOT_DRAWN
        if written == NOT_SCORED:  # a factor with no level
            levels = [f["level"] for f in self.payload["scorecard"]["factors"]]
            return written if None in levels else NOT_DRAWN
        if row["Block"] == "Strengths and weaknesses":  # drawn as `Label: Mechanism`
            drawn |= {part for text in drawn for part in text.split(": ", 1)}
        return written if holds_any(drawn, written) else NOT_DRAWN

    def own_surface_text(self, row: dict, written: str) -> str | None:
        """The text of a cell read at its own coordinates (a Model cell, an input drawn on two
        surfaces), or None where the block's drawn sections carry it."""
        if row["Sheet"] == "Model":
            return self.model_text(row, written)
        if row["Sheet"] == "Inputs" and row["Block"] in ("Assessments", "Credit Score"):
            return _input_text(self.payload, row, written)
        return None

    def model_text(self, row: dict, written: str) -> str:
        """A Model cell as the report draws it, found by its own coordinates: a period's dates, the
        drawn section row at the period, or the as-reported table's row and column."""
        model = self.payload["model"]
        if row["Block"] == "Period dates":
            return _period_dates_text(model, row, written)
        for read in (_section_model_text, _table_model_text):
            if (text := read(model, row, written)) is not None:
                return text
        return NOT_DRAWN

    def value_of(self, entry: dict) -> tuple[str, dict | None]:
        """The text the key's entry resolves to and the register row holding its provenance."""
        if (entry["sheet"], entry["block"]) == ("Snapshot", "Financials"):
            return self.mirror_origin(entry)
        found = self.find(entry)
        assert len(found) == 1, (entry, found)
        return self.text_in(found[0]), found[0]

    def mirror_origin(self, entry: dict) -> tuple[str, dict | None]:
        """Resolve a Snapshot Financials entry to its Model cell. RC7: the origin is the Model row
        the template names for the row (`cs.model_cell_name`: a template section and row, or `As
        reported`); a unit or currency is the Snapshot's own copied text (RC2)."""
        unit = entry["column"] in ("Unit", "Currency")
        if unit:
            own = self.find(entry)
            assert len(own) == 1, (entry, "Snapshot unit", own)
            return self.text_in(own[0]), own[0]
        origin, repeated = self.model_origin(entry)
        # a shared Model cell (a Balance sheet row the Net debt table repeats) or a gap stands for
        # several handoff lines and has none of its own to compare
        return self.text_in(origin), (None if repeated else origin)

    def model_origin(self, entry: dict) -> tuple[dict, bool]:
        """The one Model register row of a Financials entry, and whether it is shared or a gap."""
        block, row = cs.model_cell_name(entry["block"], entry["row"])
        shared = (block, row) in (("Balance sheet", "Cash"), ("Balance sheet", "Total debt"))
        # K2 (13.3 item 1, RC8): a written dash is a gap cell on the Model
        kind = "gap" if entry["value"] == "–" else entry["kind"]
        # RC39: the Model draws a period under one column, `FY2025 / 2025-12-31`, whichever of its
        # written forms (`FY2025`, the long table's `FY2025 / 2025-12-31`) the handoff row used
        period = entry["column"].split(" / ")[0]
        origins = [
            r
            for r in self.rows
            if (r["Sheet"], r["Block"], r["Row"], r["Kind"]) == ("Model", block, row, kind)
            and r["Column"].split(" / ")[0] == period
        ]
        assert len(origins) == 1, (entry, "Model value", origins)
        return origins[0], shared or kind == "gap"

    def text_of(self, entry: dict) -> str:
        return self.value_of(entry)[0]


def open_report(built, tmp_path):
    return Opened(built, tmp_path)


HISTORY_CARD = "Historical performance"  # RD30: one passage per Sources row, in the key's order


# RD40, RD44: the texts a module writes to say a figure is missing. Sources keeps such a copied
# cell's text exactly. The pattern is the key's own copy of the ruling, not the builder's.
GAP_MARKER = re.compile(
    r"^(Not supplied|Not applicable|Not calculable)|^(–|n\.a\.|Not scored)$|source dash",
    re.IGNORECASE,  # RD50(i): delivery writes `not applicable` in lower case
)
GAP_FACE = "–"
NOT_SCORED = "Not scored"


def is_marker(text: object) -> bool:
    return isinstance(text, str) and bool(GAP_MARKER.search(text))


def marker_holds(opened: Opened, row: dict, text: str, reason: str | None = None) -> bool:
    """RD40, RD44: Sources holds the marker's text exactly; a level `Not scored` has no text of its
    own to show, so the row's basis holds the line's reason (RD23) as one of its lines
    (audit L5)."""
    if row["Handoff text"] != text:
        return False
    if text != NOT_SCORED:
        return True
    basis = [
        r["Handoff text"]
        for r in opened.rows
        if r["Kind"] == "basis"
        and (r["Sheet"], r["Block"], r["Row"]) == (row["Sheet"], row["Block"], row["Row"])
    ]
    return any(reason in (b or "").split("\n") for b in basis)


def holds_line(text: str, line: str) -> bool:
    """RD30: `line` is one exact passage of the card."""
    return text == line


def holds(text: str, expected: str) -> bool:
    """The cell shows the handoff's text: as written, or, for a plain decimal, as the same exact
    number (thousands commas aside)."""
    if text == expected:
        return True
    if not cs.is_plain_decimal(expected) or not cs.is_plain_decimal(text):
        return False
    return Decimal(text.replace(",", "")) == Decimal(expected.replace(",", ""))


NOT_DRAWN = "<<not drawn>>"
# A gap is drawn as its dash (its reason is on the trace) and an analyst cell as an empty slot:
# neither has drawn text of its own to compare.
FACE_ONLY = ("gap", "analyst")
# Cells the report draws no text for: the card's fixed row identity, an instrument's type, a
# period's status, a trigger's impact, the unit of a ratio, the file column a median came from.
# They stay on Sources, held by the register and checked there.
EARLIER_YEARS = ("FY2023", "FY2024")
# The bridge's two endpoints are the report's own fixed ends; every other step is a drawn add-back.
BRIDGE_ENDPOINTS = frozenset(
    {"Reported EBITDA", "EBITDA (Reported)", "Adjusted EBITDA", "EBITDA (Adjusted)"}
)
UNDRAWN = {
    ("Corporate ratings", "As of"),
    ("Capital structure", "Type"),
    ("Capital structure totals", "Unit"),
    ("Near-term events", "Status"),
    ("Monitoring triggers", "Why It Matters"),
    ("Monitoring triggers", "Credit Impact"),
    ("Reference medians", "File column"),
    ("Reference medians", "Note"),
    ("Capital structure", "Ranking"),  # drawn only inside the maturity wall's composite label
    ("Limits not read", "Count"),  # the report draws the limits themselves
}
# The payload sections that draw each register block; an empty tuple is a block with no reader
# surface (the analyst's inputs and the Sources register hold it).
_NARRATIVE = ("narrative",)
DRAWN_BY: dict[tuple[str, str], tuple[str, ...]] = {
    **{("Snapshot", b): ("header",) for b in ("Header", "Shareholders", "Corporate ratings")},
    **{
        ("Snapshot", b): _NARRATIVE
        for b in (
            *("Business description", "Strengths and weaknesses", "Historical performance"),
            *("Near-term events", "Monitoring triggers", "Investment thesis"),
        )
    },
    ("Snapshot", "Scorecard"): ("scorecard",),
    ("Snapshot", "Recommendation"): ("recommendations",),
    ("Snapshot", "Capital structure"): ("capitalStructure",),
    ("Snapshot", "Capital structure totals"): ("capitalStructure", "model"),
    ("Snapshot", "EBITDA bridge"): ("ebitdaBridge",),
    ("Snapshot", "EBITDA measures"): ("ebitdaBridge", "kpis"),
    ("Snapshot", "Key figures"): ("kpis",),
    ("Snapshot", "Transaction summary"): ("transaction",),
    ("Snapshot", "New issue"): ("transaction",),
    ("Snapshot", "Peers"): ("relativeValue",),
    ("Snapshot", "Peers and relative value"): ("relativeValue",),
    ("Snapshot", "Financials"): (),  # resolved on the Model (`Opened.mirror_origin`)
    ("Matrix", "Reference status"): ("recommendations",),
    ("Matrix", "Reference medians"): ("recommendations",),
    ("Matrix", "Issuer weight"): ("recommendations",),
    ("Matrix", "Breached sector limits"): ("recommendations",),
    ("Matrix", "Limits not read"): ("recommendations",),
    ("Matrix", "Rating limits"): ("recommendations",),
    ("Matrix", "Price floors"): ("recommendations",),
    **{
        ("Inputs", b): ()
        for b in (
            *("Market identifiers", "Quotes as entered", "Instruments", "Operating model"),
            *("Reference medians", "Equity value"),
        )
    },
    ("Inputs", "Assessments"): ("header", "scorecard"),  # both surfaces draw each assessment
    ("Inputs", "Credit Score"): ("kpis", "recommendations"),  # the card and the recommendation
}


def scalars(value: object) -> Iterator[str]:
    """Every string, and every number as text, a drawn payload part holds."""
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, str | int | float):
        yield str(value)
    elif isinstance(value, dict):
        for item in value.values():
            yield from scalars(item)
    elif isinstance(value, list):
        for item in value:
            yield from scalars(item)


def holds_any(drawn: set[str | None], written: str) -> bool:
    """The drawn parts show `written`: as written (alone or as a line of a drawn passage), or as
    the same plain decimal (thousands commas aside)."""
    if "\n" in written:  # a cell of lines the report draws line by line
        return all(holds_any(drawn, line) for line in written.split("\n"))
    lines = {line for d in drawn if d is not None for line in (d, *d.split("\n"))}
    return written in lines or any(holds(d, written) for d in lines)


def test_the_report_has_every_section_and_the_html_carries_it(built, tmp_path):
    opened = open_report(built, tmp_path)
    assert set(opened.payload) == REPORT_SECTIONS
    assert opened.payload["schema"] == payload_mod.SCHEMA_VERSION
    assert (opened.payload["meta"]["issuer"], opened.payload["meta"]["asOf"]) == (
        built.case.issuer_name,
        built.case.as_of,
    )
    assert opened.payload["sources"]["runId"] == built.case.run_id
    sheets = {r["Sheet"] for r in opened.rows}
    assert {"Snapshot", "Model"} <= sheets


def test_synthetic_model_periods_share_one_ordered_axis_even_with_sparse_rows(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31."""
    from deploy_workflow import credit_snapshot as snapshot

    expected = (
        *(f"Q{quarter} FY{year}" for year in range(2019, 2023) for quarter in range(1, 5)),
        "2023-01-01–2023-03-31",
        "Q1 FY2024 / 2024-03-31",
        "Q3 FY2024",
        "PYTD Sep 2023",
        "H1 2024 / 2024-06-30",
        "YTD Sep 2024",
        "FY2022",
        "FY2023",
        "Prior LTM",
        "LTM Sep 2024",
        "PF Sep 2024",
        "Base FY2025",
        "Base FY2026",
        "Downside FY2025",
        "Downside FY2026",
    )
    cells = (
        snapshot.SnapshotCell("Snapshot", "Financials", "Revenue", "FY2023", "copied", "100"),
        snapshot.SnapshotCell("Snapshot", "Financials", "Revenue", "Q1 FY2024", "copied", "20"),
        snapshot.SnapshotCell("Snapshot", "Financials", "Revenue", "H1 2024", "copied", "47"),
        *(
            snapshot.SnapshotCell("Snapshot", "Financials", "Cash", period, "copied", "15")
            for period in reversed(expected)
            if period != "FY2023"
        ),
    )
    prepared = gathered(full)
    modified = replace(
        prepared,
        blocks=tuple(
            replace(block, cells=cells)
            if (block.sheet, block.name) == ("Snapshot", "Financials")
            else block
            for block in prepared.blocks
        ),
    )
    payload = payload_mod.build_payload(modified)
    # RC7: the header's periods are one per period label as written, in the axis order; every Model
    # cell of a period sits in its column
    periods = [p for p in payload["model"]["periods"] if p["label"] in expected]
    assert tuple(p["label"] for p in periods) == expected
    columns = {p["label"]: p["id"] for p in periods}
    drawn = [
        r
        for r in source_rows(payload)
        if r["Sheet"] == "Model" and r["Column"] in columns and r["Kind"] != "label"
    ]
    assert {r["Block"] for r in drawn} >= {"Income statement", "Balance sheet"}
    copied = [r for r in drawn if r["Kind"] == "copied"]
    assert {r["Column"] for r in copied} >= {
        "FY2023",
        "Q1 FY2024 / 2024-03-31",
        "H1 2024 / 2024-06-30",
    }
    for r in copied:
        cell = model_cell(payload, r["Block"], r["Row"], r["Column"])
        assert cell["value"] == r["Handoff text"].replace(",", ""), r


@pytest.mark.parametrize(
    ("name", "fiscal_end", "statement_row"),
    [
        ("full", "2024-12-31", "Revenue"),  # Synthetic Northbridge Holdings plc, 2026-03-31
        ("tdg_cp1", "2024-09-30", "GROSS PROFIT"),  # Retained TransDigm CP-1, 2024-09-30
    ],
)
def test_model_aligns_the_same_fiscal_year_across_statements_and_ratios(
    tmp_path, name, fiscal_end, statement_row
):
    built = cs.build_case(tmp_path, cs.CASES[name])
    opened = open_report(built, tmp_path)
    visible_period = f"FY2024 / {fiscal_end}"
    expected = opened.expected["entries"]
    statement = next(
        entry
        for entry in expected
        if (entry["block"], entry["row"], entry["column"])
        == ("Financials", statement_row, "FY2024")
    )  # RC7: its Model home is the template row `cs.model_cell_name` names
    ratio = next(
        entry
        for entry in expected
        if (entry["block"], entry["row"], entry["column"])
        == ("Financials", "Total debt / EBITDA", visible_period)
    )
    statement_origin, _ = opened.model_origin(statement)
    ratio_origin, _ = opened.model_origin(ratio)
    # one column for both: the statement's FY2024 and the ratio's `FY2024 / <end>` are one period
    assert statement_origin["Column"] == ratio_origin["Column"] == visible_period
    periods = {p["label"]: p for p in opened.payload["model"]["periods"]}
    assert periods[visible_period]["compactLabel"] == "FY24"  # RC36: the compact header label
    for entry, origin in ((statement, statement_origin), (ratio, ratio_origin)):
        cell = model_cell(opened.payload, origin["Block"], origin["Row"], visible_period)
        assert cell["value"] == entry["value"].replace(",", ""), entry
        assert cell["traceId"] is not None, entry


@pytest.mark.parametrize(
    "columns_by_row",
    [
        (
            ("Revenue", "FY2024"),
            ("Interest", "FY2024 / 2024-09-30"),
            ("Debt", "FY2024 / 2024-12-31"),
        ),
        (("Revenue", "FY2024"), ("Revenue", "FY2024 / 2024-09-30")),
    ],
)
def test_synthetic_model_preserves_conflicting_period_columns(columns_by_row):
    """Synthetic Northbridge Holdings plc, 2026-03-31."""
    from deploy_workflow import credit_snapshot as snapshot

    block = snapshot.Block(
        "Model",
        "Financials",
        tuple(
            snapshot.SnapshotCell("Model", "Financials", row, col, "copied", str(index))
            for index, (row, col) in enumerate(columns_by_row, start=1)
        ),
    )
    axis = model_blocks._model_periods({("Model", "Financials"): block})
    assert set(axis.periods) == {col for _, col in columns_by_row}
    assert all(axis.label(col) == col for _, col in columns_by_row)


def _synthetic_bound_model(baseline, forecast, *, history=None):
    exact = json.dumps(
        {
            "schema_version": "cpos-forecast-exact/1",
            "consumed": {"CP-1.md": baseline.handoff_sha256["CP-1"]},
            **forecast,
        }
    ).encode()
    exact_pin = cs.sha256(exact)
    calculation = {
        "schema_version": "cpos-model/1",
        "forecast_exact_file": "forecast_exact.json",
        "forecast_exact_sha256": exact_pin,
    }
    if history is not None:
        calculation["history"] = {"schema_version": "cpos-history/1", **history}
    files = {
        "forecast_exact.json": exact,
        "calculation.json": json.dumps(calculation).encode(),
    }
    snapshot = replace(
        baseline,
        model_files=files,
        source_sha256=baseline.source_sha256
        | {f"model:{name}": cs.sha256(raw) for name, raw in files.items()},
    )
    payload = payload_mod.build_payload(snapshot)
    rows = [row for row in source_rows(payload) if row["Sheet"] == "Model"]
    return payload, rows, exact_pin, snapshot


def model_sheet(snapshot):
    """The Model as the axis projects it, before the payload draws it: its row units and the words a
    handoff wrote about a row (`context`), each a cell with its module, section and line."""
    found = axis_mod._blocks(snapshot)
    model = {key: block for key, block in found.items() if key[0] == axis_mod.MODEL}
    return axis_mod._model_sheet(snapshot, model, axis_mod._model_periods(found))


def model_unit(snapshot, where: tuple[str, str]):
    """The unit cell of a Model row, with the module, section and line it was read from: the
    payload draws a row's unit once, in the row's `unit`, and `sources.register` does not hold
    it."""
    return model_sheet(snapshot).units[where]


def model_context(snapshot, where: tuple[str, str]) -> list:
    """The context cells of a Model row (RC2, RC3): an add-back's `<year> linked realization`, a
    record's `Period not stated`, an instrument's type and the like."""
    return model_sheet(snapshot).context.get(where, [])


def test_synthetic_model_keeps_exact_percentages_beyond_15_significant_digits(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31. Shift the written fraction two places."""
    # D144 (E-DL-04): the model computes these; each is a number of 15 significant digits.
    expected = (
        (2026, "0.1234567890123456789012345678", 0.123456789012346),
        (2027, "-0.00001234567890123456789012", -0.0000123456789012346),
    )
    years = [
        {"year": year, "fcf_to_debt": {"amount": raw, "reason": None}} for year, raw, _ in expected
    ]
    payload, rows, pin, _ = _synthetic_bound_model(
        gathered(full), {"outputs": {"REFERENCE": {"years": years}}}
    )
    for year, raw, shown in expected:
        (origin,) = [
            r for r in rows if r["Row"] == "Cash proxy / debt" and r["Column"] == f"Base FY{year}"
        ]
        assert origin["Handoff text"] == raw and origin["Handoff sha256"] == pin
        cell = model_cell(payload, origin["Block"], origin["Row"], origin["Column"])
        # the report holds the model's exact decimal, with no float in between; the 15 significant
        # digits an Excel number could keep (the old workbook's cell, D144 E-DL-04) are its rounding
        assert cell["value"] == raw
        assert float(format(Decimal(cell["value"]), ".15g")) == shown


def test_synthetic_model_skips_absent_periods_and_traces_model_currency_to_exact_forecast(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31. Only FY2025 has a reporting period."""
    gap = "The issuer states no interest for FY2025."
    no_ytd = "the latest reported period is fiscal year FY2025; there is no year to date"
    no_pf = (
        "pro forma figures are not placed in this column; the financial foundation shows "
        "any it states"
    )
    absent = (
        ("YTD", "YTD", no_ytd),
        ("PYTD", "PYTD", no_ytd),
        (
            "Quarter",
            "QUARTER",
            "the tables holding the named rows print no quarter column that can be read",
        ),
        ("PF LTM", "PF", no_pf),
    )
    columns = [
        {
            "id": "FY2025",
            "label": "FY2025",
            "kind": "FY",
            "reason": None,
            "start": "2025-01-01",
            "end": "2025-12-31",
            "values": {
                "closing_debt": {"amount": "487.5", "reason": None},
                "interest": {"amount": None, "reason": gap},
            },
        },
        *(
            {
                "id": label,
                "kind": kind,
                "label": label,
                "reason": reason,
                "values": {"closing_debt": {"amount": None, "reason": reason}},
            }
            for label, kind, reason in absent
        ),
    ]
    payload, rows, pin, bound = _synthetic_bound_model(
        gathered(full),
        {"scale": 1000, "units": "USD millions", "outputs": {}},
        history={"columns": columns},
    )
    hidden = {label for label, _, _ in absent}
    assert not [row for row in rows if row["Column"] in hidden]
    (debt,) = [
        row
        for row in rows
        if row["Row"] == "Closing debt (carrying value)"
        and row["Column"].split(" / ")[0]
        == "FY2025"  # RC39: the Model's column is `FY2025 / <end>`
    ]
    unit = model_unit(bound, (debt["Block"], debt["Row"]))
    (missing,) = [
        row
        for row in rows
        if row["Row"] == "Interest" and row["Column"].split(" / ")[0] == "FY2025"
    ]
    assert (debt["Handoff text"], debt["Section"]) == ("487.5", "calculation.json")
    drawn = model_cell(payload, debt["Block"], debt["Row"], debt["Column"])
    assert drawn["value"] == "487.5"
    # RC2: the unit is the Sources text of the row's own Unit row, not a drawn cell
    assert (unit.text, unit.section) == ("USD millions", "forecast_exact.json")
    assert bound.source_sha256[f"model:{unit.section}"] == pin
    drawn_row = [
        r
        for s in payload["model"]["sections"]
        if s["title"] == debt["Block"]
        for r in s["rows"]
        if r["label"] == debt["Row"]
    ]
    assert [r["unit"] for r in drawn_row] == ["USD millions"]
    # RD23, RD35b: the face is the dash; the reason `gap` is on Sources (asserted below)
    assert (missing["Kind"], missing["Section"]) == ("gap", "calculation.json")
    face = model_cell(payload, missing["Block"], missing["Row"], missing["Column"])
    assert (face["value"], face["display"]) == (None, "–")
    assert any(row["Handoff text"] == gap for row in source_rows(payload))


def test_synthetic_unscaled_model_traces_request_units_to_cp1(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31. Older exact record has no scale fields."""
    baseline = gathered(full)
    lines = baseline.model_handoffs["CP-1"].splitlines(keepends=True)
    assert lines[1].strip() == b"## Request"
    lines[2] = b"USD thousands\n"
    cp1 = b"".join(lines)
    inputs = replace(
        baseline,
        model_handoffs={"CP-1": cp1},
        handoff_sha256=baseline.handoff_sha256 | {"CP-1": cs.sha256(cp1)},
    )
    record = {"year": 2026, "closing_debt": {"amount": "487.5", "reason": None}}
    payload, _rows, _, bound = _synthetic_bound_model(
        inputs, {"outputs": {"REFERENCE": {"years": [record]}}}
    )
    unit = model_unit(bound, ("As reported", "Closing debt (carrying value)"))
    assert (unit.text, unit.module, unit.section, unit.line) == (
        "USD thousands",
        "CP-1",
        "Request",
        3,
    )
    assert bound.handoff_sha256["CP-1"] == cs.sha256(cp1)
    (section,) = [s for s in payload["model"]["sections"] if s["title"] == "As reported"]
    (drawn,) = [r for r in section["rows"] if r["label"] == "Closing debt (carrying value)"]
    assert drawn["unit"] == "USD thousands"


def test_synthetic_model_register_keeps_quarter_and_ytd_values_and_their_date_sources(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31. Exact windows disambiguate fiscal labels."""
    baseline = gathered(full)
    markers = (
        ("Q2 FY2025 / 2025-04-01 to 2025-06-30", "q2", "QUARTER", "2025-04-01", 32),
        ("Q2 FY2025 / 2025-03-01 to 2025-06-30", "q2_long", "QUARTER", "2025-03-01", 41),
        ("Q2 FY2025 / 2025-07-01 to 2025-09-30", "q2_late", "QUARTER", "2025-07-01", 28),
        ("YTD 2025-06-30", "sixmonth", "YTD", "2025-01-01", 64),
        ("FY2025", "year", "FY", "2025-01-01", 120),
    )
    end_date = {
        "q2": "2025-06-30",
        "q2_long": "2025-06-30",
        "q2_late": "2025-09-30",
        "sixmonth": "2025-06-30",
        "year": "2025-12-31",
    }
    quarter = {"q2": 2, "q2_long": 2, "q2_late": 2, "sixmonth": 2, "year": 4}
    dates = {
        marker: f"| {marker} | 2025 | {quarter[marker]} | {kind} | {start} | "
        f"{end_date[marker]} | USD | millions |"
        for _, marker, kind, start, _ in markers
    }
    amounts = {marker: f"| Controls | {marker} | {value} |" for _, marker, _, _, value in markers}
    period_header = (
        "| period_id | fiscal_year | fiscal_quarter | period_type | start_date | end_date | "
        "currency | unit |"
    )
    additions = [
        "",
        "### T4.14 Model Period Register",
        "",
        period_header,
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *dates.values(),
        "",
        "### T4.16 Segment Revenue Schedule",
        "",
        "| segment_name | period_id | revenue |",
        "| --- | --- | --- |",
        *amounts.values(),
        "",
    ]
    raw = baseline.model_handoffs["CP-1"] + "\n".join(additions).encode()
    snapshot = replace(
        baseline,
        model_handoffs={"CP-1": raw},
        handoff_sha256=baseline.handoff_sha256 | {"CP-1": cs.sha256(raw)},
    )
    payload = payload_mod.build_payload(snapshot)
    rows = [
        r for r in source_rows(payload) if (r["Sheet"], r["Block"]) == ("Model", "Income statement")
    ]  # RC32 segment revenue and RC1 period dates are Income statement rows
    physical = raw.decode().splitlines()
    order = [p["label"] for p in payload["model"]["periods"]]
    columns = {}
    for written, marker, _, start, amount in markers:
        # RC39: the Model draws the fiscal year under `FY2025 / <end>`, a window as it is written
        (period,) = [
            label for label in order if label in (written, f"{written} / {end_date[marker]}")
        ]
        value = next(r for r in rows if (r["Row"], r["Column"]) == ("Controls", period))
        starts = next(r for r in rows if (r["Row"], r["Column"]) == ("Period start", period))
        ends = next(r for r in rows if (r["Row"], r["Column"]) == ("Period end", period))
        assert value["Handoff text"] == str(amount)
        drawn = model_cell(payload, "Income statement", "Controls", period)
        assert drawn["value"] == str(amount)
        columns[marker] = order.index(period)
        assert value["Section"] == "T4.16 Segment Revenue Schedule"
        assert value["Line"] == physical.index(amounts[marker]) + 1
        # RC1: the period's dates are its start and end rows, from the register line
        assert (starts["Handoff text"], ends["Handoff text"]) == (start, end_date[marker])
        for dates_row in (starts, ends):
            assert dates_row["Section"] == "T4.14 Model Period Register"
            assert dates_row["Line"] == physical.index(dates[marker]) + 1
            assert dates_row["Handoff sha256"] == cs.sha256(raw)
        (drawn_period,) = [p for p in payload["model"]["periods"] if p["label"] == period]
        assert drawn_period["endDate"] == end_date[marker]
    assert columns["q2_long"] < columns["q2"] < columns["q2_late"]
    assert columns["q2_late"] < columns["sixmonth"] < columns["year"]


def test_synthetic_retained_model_formats_the_declared_fraction_on_every_measure(full):
    """Synthetic Northbridge Holdings plc, 2026-03-31. The producer declares FRACTION."""
    baseline = gathered(full)
    files = {
        "annual.md": full.handoff_text["CP-1"].encode(),
        "current_synthesis.md": full.handoff_text["CP-2"].encode(),
    }
    fractions = {"FY2024": "0.25", "FY2025": "0.1234567890123456789012345678"}
    calculation = {
        "schema_version": "retained-handoff-model/1",
        "annual_periods": list(fractions),
        "inputs": {
            name.removesuffix(".md"): {"path": name, "sha256": cs.sha256(raw)}
            for name, raw in files.items()
        },
        "values": {
            year: {"revenue_growth": {"amount": amount, "unit": "FRACTION", "reason": None}}
            for year, amount in fractions.items()
        },
    }
    files["calculation.json"] = json.dumps(calculation).encode()
    snapshot = replace(
        baseline,
        model_files=files,
        source_sha256=baseline.source_sha256
        | {f"model:{name}": cs.sha256(raw) for name, raw in files.items()},
    )
    payload = payload_mod.build_payload(snapshot)
    rows = {
        row["Column"].split(" / ")[0]: row
        for row in source_rows(payload)
        if (row["Sheet"], row["Block"], row["Row"], row["Section"])
        == ("Model", "As reported", "Revenue growth", "calculation.json")
    }
    short = model_cell(payload, "As reported", "Revenue growth", rows["FY2024"]["Column"])
    exact = model_cell(payload, "As reported", "Revenue growth", rows["FY2025"]["Column"])
    (section,) = [s for s in payload["model"]["sections"] if s["title"] == "As reported"]
    (growth,) = [r for r in section["rows"] if r["label"] == "Revenue growth"]
    assert growth["formatKind"] == "percent"  # the declared FRACTION is drawn as a percentage
    assert short["value"] == "0.25"
    assert exact["value"] == fractions["FY2025"]  # the exact decimal, never a float
    assert rows["FY2025"]["Handoff text"] == fractions["FY2025"]


def test_synthetic_debt_facility_terms_use_registered_periods_on_one_model_row():
    """Synthetic Northbridge Holdings plc, 2026-03-31. One revolver has two dated records."""
    from deploy_workflow import credit_snapshot as snapshot

    cp1 = b"""# Northbridge Holdings plc
## Findings
### T4.14 Model Period Register

| period_id | fiscal_year | period_type | start_date | end_date | currency | unit |
| --- | --- | --- | --- | --- | --- | --- |
| year_a | 2024 | FY | 2024-01-01 | 2024-12-31 | USD | millions |
| year_b | 2025 | FY | 2025-01-01 | 2025-12-31 | USD | millions |

### T4.18 Debt Facility Register

| facility_id | facility_name | period_id | principal | currency | margin_or_coupon |
| --- | --- | --- | --- | --- | --- |
| fac_a | Revolver | year_a | 120 | USD | 200 bps |
| fac_a | Revolver | year_b | 100 | EUR | 250 bps |
| fac_b | Other facility | unknown_window | 65 | USD | 300 bps |
"""
    run = snapshot.SnapshotRun(
        issuer="Northbridge Holdings plc",
        as_of="2026-03-31",
        pathway="credit_snapshot",
        run_id="synthetic-debt-periods",
        handoffs={"CP-1": cp1},
        context=None,
        references=(),
    )
    gathered_run = snapshot.gather(run)
    payload = payload_mod.build_payload(gathered_run)
    sources = [r for r in source_rows(payload) if r["Sheet"] == "Model"]
    # G7, RC23b: the Balance sheet facility row holds the latest balance only (FY2025); the other
    # period's figure, with its currency and margin, is kept in As reported
    terms = {
        r["Column"]: r for r in sources if (r["Block"], r["Row"]) == ("Balance sheet", "Revolver")
    }
    assert terms["FY2025"]["Handoff text"] == "100"
    assert model_cell(payload, "Balance sheet", "Revolver", "FY2025")["value"] == "100"
    assert terms["FY2025"]["Section"] == "T4.18 Debt Facility Register"
    assert terms["FY2024"]["Kind"] == "gap"
    assert model_cell(payload, "Balance sheet", "Revolver", "FY2024")["display"] == "–"
    kept = [
        row
        for row in sources
        if row["Block"] == "As reported"
        and row["Kind"] == "copied"
        and row["Section"] == "T4.18 Debt Facility Register"
    ]
    figures = {
        (row["Column"], row["Handoff text"])
        for row in kept
        if str(row["Row"]).startswith("Revolver")
    }
    assert {("FY2024", "120"), ("FY2025", "100")} <= figures
    (start,) = [row for row in sources if (row["Row"], row["Column"]) == ("Period start", "FY2024")]
    (end,) = [row for row in sources if (row["Row"], row["Column"]) == ("Period end", "FY2024")]
    assert (start["Handoff text"], end["Handoff text"]) == ("2024-01-01", "2024-12-31")
    assert (start["Section"], start["Line"]) == ("T4.14 Model Period Register", 7)
    # RD52a: the no-period gap record keeps its reason (pinned from the pre-RD52 single row at
    # c95a2ad11) in a dash in every drawn period cell of its row; the reason itself is the row's
    # `Period not stated` context cell (the payload's register does not carry context cells)
    pinned = "A period label is unavailable for this source row."
    periods = {p["label"] for p in payload["model"]["periods"]}
    missing = [r for r in sources if r["Row"] == "Other facility" and r["Kind"] == "gap"]
    assert periods and missing
    assert {row["Column"] for row in missing} == periods
    assert len(missing) == len(periods)
    for period in periods:
        assert model_cell(payload, "Balance sheet", "Other facility", period)["display"] == "–"
    (reason,) = model_context(gathered_run, ("Balance sheet", "Other facility"))
    assert (reason.text, reason.column, reason.kind) == (pinned, "Period not stated", "gap")
    assert not any(
        value in {"year_a", "year_b", "unknown_window"} for value in drawn_strings(payload)
    )


def test_sources_rows_are_of_known_kinds_and_one_per_cell(built, tmp_path):
    opened = open_report(built, tmp_path)
    assert {r["Kind"] for r in opened.rows} <= set(SOURCE_KINDS)
    # RD30, RD38d: the Historical performance card is one Sources row per passage
    figures = [r for r in opened.on_sheets() if r["Kind"] != "basis" and r["Block"] != HISTORY_CARD]
    card = [r for r in opened.on_sheets() if r["Block"] == HISTORY_CARD and r["Kind"] == "copied"]
    assert len({(r["Row"], r["Column"], r["Handoff text"]) for r in card}) == len(card), card
    keys = Counter((r["Sheet"], r["Block"], r["Row"], r["Column"]) for r in figures)
    assert max(keys.values()) == 1, [k for k, n in keys.items() if n > 1]


@pytest.mark.parametrize(
    "conflict", ["row", "column", "currency", "relative_unit", "unitless_assessment"]
)
def test_tagged_adjustments_keep_written_amount_when_linkage_is_unresolved(conflict):
    """Synthetic Northbridge Holdings plc, 2026-03-31, one period and no chart bridge."""
    from deploy_workflow import credit_snapshot as snapshot

    cp1 = """# Northbridge Holdings plc
## Findings
### T4.14 Model Period Register

| period_id | fiscal_year | period_type | start_date | end_date | currency | unit |
| --- | --- | --- | --- | --- | --- | --- |
| annual | 2025 | FY | 2025-01-01 | 2025-12-31 | USD | millions |

### T4.17 Adjusted EBITDA Bridge

"""
    if conflict == "row":
        tag = """| Add-Back ID | addback_label | period_id | value |
| --- | --- | --- | --- |
| AB-1 | Savings A | annual | 20 |
| **AB-1** | Savings B | annual | 30 |
| `AB-2` | Control | annual | 15 |
| AB-3 | Evidence gap | annual | 8 |
"""
        expected = {
            "Savings A": (20, "unclassified", "CP-1"),
            "Savings B": (30, "unclassified", "CP-1"),
            "Control": (15, "realised", "CP-1D"),
            "Evidence gap": (8, "unclassified", "CP-1D"),
        }
    elif conflict == "column":
        tag = """| Add-Back ID | **Add-Back ID** | addback_label | period_id | value |
| --- | --- | --- | --- | --- |
| AB-1 | AB-2 | Savings A | annual | 20 |
"""
        expected = {"Savings A": (20, "unclassified", "CP-1")}
    else:
        tag = """| Add-Back ID | addback_label | period_id | value |
| --- | --- | --- | --- |
| AB-1 | Savings A | annual | 20 |
"""
        expected = {"Savings A": (20, "unclassified", "CP-1D")}
    cp1d = b"""# Northbridge Holdings plc
## Findings
### T1D.1 Add-Back Register

| Add-Back ID | Description |
| --- | --- |
| AB-1 | A different source label |
| AB-2 | Another source label |
| AB-3 | Evidence gap |

### T1D.2 Achievability Assessment

| Add-Back ID | Run-Rate Claimed | Realized To Date | Assessment |
| --- | --- | --- | --- |
| AB-1 | 20 | 20 | Supported |
| AB-2 | 15 | 15 | Supported |
| AB-3 | 8 | 8 | Insufficient Information |
"""
    if conflict in {"currency", "relative_unit"}:
        cp1d = (
            cp1d.split(b"### T1D.2")[0]
            + b"""### T1D.2 Achievability Assessment

| Add-Back ID | Run-Rate Claimed | Realized To Date | Assessment | Reporting unit |
| --- | --- | --- | --- | --- |
| AB-1 | 20 | 20 | Supported | GBP millions |
"""
        )
    if conflict in {"relative_unit", "unitless_assessment"}:
        cp1 = cp1.replace("| USD | millions |", "| USD | millions per share |")
    if conflict == "relative_unit":
        cp1d = cp1d.replace(b"GBP millions", b"USD millions")
    run = snapshot.SnapshotRun(
        issuer="Northbridge Holdings plc",
        as_of="2026-03-31",
        pathway="credit_snapshot",
        run_id="synthetic-tagged-duplicate",
        handoffs={"CP-1": (cp1 + tag).encode(), "CP-1D": cp1d},
        context=None,
        references=(),
    )
    gathered_run = snapshot.gather(run)
    payload = payload_mod.build_payload(gathered_run)
    rows = source_rows(payload)
    assert not any(
        (r["Sheet"], r["Block"], r["Column"]) == ("Sources", "EBITDA adjustments", "As written")
        for r in rows
    )
    for label, (value, status, module) in expected.items():
        name = f"{label} (unclassified)" if status == "unclassified" else label  # RC22
        written = [r for r in rows if (r["Row"], r["Column"]) == (name, "FY2025")]
        assert [r["Handoff text"] for r in written] == [str(value)]
        assert model_cell(payload, "Income statement", name, "FY2025")["value"] == str(value)
        # RC3: the status is the row's linked-realization context cell, `text` the status
        (linked,) = [
            c
            for c in model_context(gathered_run, ("Income statement", name))
            if c.column == "FY2025 linked realization"
        ]
        assert linked.text == status
        assert linked.module == module
        if module == "CP-1D":
            assert linked.section == "T1D.2 Achievability Assessment"
            assert gathered_run.handoff_sha256["CP-1D"] == cs.sha256(cp1d)


@pytest.mark.parametrize("second_id", ["AB-2", "**AB-1**", ""])
@pytest.mark.parametrize("prior_currency", ["USD", "GBP"])
def test_model_keeps_each_adjustment_with_the_same_written_label(second_id, prior_currency):
    """Synthetic Northbridge Holdings plc, 2026-03-31, repeated adjustment caption."""
    from deploy_workflow import credit_snapshot as snapshot

    cp1 = f"""# Northbridge Holdings plc
## Findings
### T4.14 Model Period Register

| period_id | fiscal_year | period_type | start_date | end_date | currency | unit |
| --- | --- | --- | --- | --- | --- | --- |
| prior | 2024 | FY | 2024-01-01 | 2024-12-31 | {prior_currency} | millions |
| annual | 2025 | FY | 2025-01-01 | 2025-12-31 | USD | millions |

### T4.17 Adjusted EBITDA Bridge

| addback_label | Add-Back ID | period_id | value |
| --- | --- | --- | --- |
| Savings | AB-1 | prior | 18 |
| Savings | AB-1 | annual | 20 |
| Savings | {second_id} | annual | 30 |
""".encode()
    if second_id == "AB-2":
        cp1 += b"""
### Chart data: EBITDA bridge

| Step | Amount | Add-Back ID | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| Reported EBITDA | 100 | Not applicable | USD millions | Opening: reported. |
| Savings | 20 | AB-1 | USD millions | Signed adjustment. |
| Savings | 30 | AB-2 | USD millions | Signed adjustment. |
| Adjusted EBITDA | 150 | Not applicable | USD millions | Closing: adjusted. |
"""
    cp1d = b"""# Northbridge Holdings plc
## Findings
### T1D.1 Add-Back Register

| Add-Back ID | Description |
| --- | --- |
| AB-1 | Operations |
| AB-2 | Procurement |

### T1D.2 Achievability Assessment

| Add-Back ID | Run-Rate Claimed | Realized To Date | Assessment |
| --- | --- | --- | --- |
| AB-1 | 20 | 20 | Supported |
| AB-2 | 30 | 10 | Challenged |
"""
    run = snapshot.SnapshotRun(
        issuer="Northbridge Holdings plc",
        as_of="2026-03-31",
        pathway="credit_snapshot",
        run_id="synthetic-repeated-adjustment-caption",
        handoffs={"CP-1": cp1, "CP-1D": cp1d},
        context=None,
        references=(),
    )
    gathered_run = snapshot.gather(run)
    payload = payload_mod.build_payload(gathered_run)
    rows = source_rows(payload)
    sources = [
        r
        for r in rows
        if (r["Sheet"], r["Block"]) == ("Model", "Income statement")
        and str(r["Row"]).startswith("Savings")  # RC22: a repeated caption gets a suffixed row
    ]
    amounts = {
        int(r["Handoff text"]): r
        for r in sources
        if r["Column"] in {"FY2024", "FY2025"} and r["Kind"] == "copied"
    }
    assert set(amounts) == {18, 20, 30}
    same_row = amounts[18]["Row"] == amounts[20]["Row"]
    assert same_row == (prior_currency == "USD")
    assert amounts[20]["Row"] != amounts[30]["Row"]
    for amount, source in amounts.items():
        assert model_cell(payload, "Income statement", source["Row"], source["Column"])[
            "value"
        ] == (str(amount))
    # RC2: a row whose unit differs carries it on its own row, else the sheet's unit
    unit_of = {
        r["label"]: r["unit"]
        for s in payload["model"]["sections"]
        if s["title"] == "Income statement"
        for r in s["rows"]
    }
    assert unit_of[amounts[18]["Row"]] == f"{prior_currency} millions"
    assert unit_of[amounts[20]["Row"]] == "USD millions"
    assert unit_of[amounts[30]["Row"]] == "USD millions"
    statuses = {
        "AB-2": (("realised", 14), ("unrealised", 15)),
        "**AB-1**": (("unclassified", 15), ("unclassified", 16)),
        "": (("realised", 14), ("needs add-back ids in the bridge", 16)),
    }
    for amount, (status, line) in zip((20, 30), statuses[second_id], strict=True):
        written = amounts[amount]
        assert written["Line"] == (15 if amount == 20 else 16)
        assert written["Handoff sha256"] == cs.sha256(cp1)
        [linked] = [
            c
            for c in model_context(gathered_run, ("Income statement", written["Row"]))
            if c.column == "FY2025 linked realization"
        ]
        assert linked.text == status
        assert linked.line == line
        assert gathered_run.handoff_sha256[linked.module] == cs.sha256(
            cp1d if status in {"realised", "unrealised"} else cp1
        )
    if second_id == "AB-2":
        for sheet, block, column in (
            ("Snapshot", "EBITDA bridge", "Amount"),
            ("Model", "Income statement", None),  # RC3: the step amounts are the rows' cells
        ):
            chart = [
                r
                for r in rows
                if (r["Sheet"], r["Block"]) == (sheet, block)
                and (
                    r["Column"] == column
                    if column
                    else r["Kind"] == "copied" and r["Column"] == "FY2025"
                )
                and r["Row"] in {"Savings", "Savings (2)"}
            ]
            assert {r["Handoff text"] for r in chart} == {"20", "30"}
            assert len({r["Row"] for r in chart}) == 2


def check_rv_row(opened, row: dict) -> None:
    """A cell copied from a supplied RV worksheet: Section is the file, Line the 1-based row of the
    sheet, Column the header; the text is that cell read with the stdlib `csv` module."""
    case = opened.built.case
    text = cs.rv_cell(case, row["Section"], int(row["Line"]), row["Column"])
    assert row["Handoff text"] == text, row
    assert holds(opened.text_in(row), text), row
    assert row["Handoff sha256"] == cs.sha256(dict(case.sources)[row["Section"]].read_bytes()), row


def test_every_copied_sources_row_is_the_handoff_text(built, tmp_path):
    opened = open_report(built, tmp_path)
    copied = [r for r in opened.on_sheets() if r["Kind"] == "copied"]
    assert copied
    for row in copied:
        module, text = row["Module"], row["Handoff text"]
        if module == cs.RV_MODULE:
            check_rv_row(opened, row)
            continue
        raw_file = opened.built.handoff_text[module]
        raw = cs.physical_lines(raw_file)[int(row["Line"]) - 1]
        held = cs.pipe_cells(raw) if raw.lstrip().startswith("|") else [raw]
        if row["Block"] == "Shareholders":  # CS-R10: one cell of lines, each from its own row
            assert text.split("\n")[0].split(": ")[0] == held[0], row
        else:
            assert text in held, row
        shown = opened.text_in(row)
        if is_marker(text) and row["Sheet"] in ("Snapshot", "Model"):
            # RD40, RD47a: Sources keeps the handoff's text exactly; a level `Not scored` keeps the
            # line's reason in the row's basis
            assert marker_holds(opened, row, text, held[-1]), (row, shown)
        else:
            assert (holds_line if row["Block"] == HISTORY_CARD else holds)(shown, text), row
        assert row["Handoff sha256"] == cs.sha256(raw_file.encode("utf-8")), row
        assert (row["Run"], row["As of"]) == (opened.built.case.run_id, opened.built.case.as_of)


def writer_only_holds(opened: Opened, entry: dict) -> bool:
    """A `writer_only` entry: a cell the retired workbook's formula layer drew, not `gather`. The
    report carries each one in its payload: a `–` multiple on a facility row is that instrument's
    null `multiple` and `structuringMultiple` (CS-R10, Q4; the total row draws none), the Credit
    Score reading is the credit card's `<scored>/<factors> factors · <trend>` line, and a `–`
    Valuation is the valuation card's no-score display."""
    payload = opened.payload
    capital = payload["capitalStructure"]
    if entry["block"] == "Capital structure":
        assert (entry["kind"], entry["value"]) == ("gap", GAP_FACE), entry
        rows = list(
            dict.fromkeys(
                c.row
                for c in opened.snapshot.cells()
                if (c.sheet, c.block) == ("Snapshot", "Capital structure") and c.row != "Gap"
            )
        )
        if entry["row"] not in rows:  # the total row: the report draws no multiple of its own
            return entry["row"] == "Total debt" and not {"multiple", "structuringMultiple"} & {
                *capital
            }
        item = capital["instruments"][rows.index(entry["row"])]
        field = {"Multiple": "multiple", "Structuring multiple": "structuringMultiple"}
        return item[field[entry["column"]]] is None
    if (entry["block"], entry["column"]) == ("Key figures", "Credit Score"):
        return any(
            line.endswith(entry["value"]) for line in payload["kpis"]["creditScore"]["subline"]
        )
    assert (entry["block"], entry["column"], entry["value"]) == ("Key figures", "Valuation", "–")
    card = payload["kpis"]["valuation"]
    return (card["value"], card["display"]) == (None, entry["value"])


def marker_entry_holds(opened: Opened, text: str, origin: dict | None, entry: dict) -> bool:
    """RD40, RD47b, RD51(a): the marker's text exactly, as Sources keeps it (a level `Not scored`:
    the entry's `comment`, the line's reason, in the row's basis); a marker delivery writes (kind
    computed, e.g. `not applicable`) reads the same way."""
    if origin is None:  # a mirror of a shared Model cell has no row of its own to hold a reason
        return text == entry["value"]
    return marker_holds(opened, origin, entry["value"], entry.get("comment")) and (
        text == entry["value"]
    )


def figure_entry_holds(opened: Opened, entry: dict) -> bool:
    """A computed entry shows its figure; a computed marker (RD51(a)) reads as a marker."""
    text, origin = opened.value_of(entry)
    if entry["kind"] == "computed" and is_marker(entry["value"]):
        return marker_entry_holds(opened, text, origin, entry)
    if entry["kind"] == "gap":  # the face is the dash; the cell's text is the gap's reason
        return cs.same_figure(text, entry.get("gather_text", entry["value"]))
    return cs.same_figure(text, entry["value"])


def assert_copied_entry(opened, entry, text, origin):
    if (entry["block"], entry["value"]) == ("Financials", GAP_FACE):
        # K2 (RC8): a dash a table writes is a gap cell on the Model, whose reason is the
        # gap's own text (RD23), not a copied marker's text
        assert text.strip(), entry
    elif is_marker(entry["value"]):
        assert marker_entry_holds(opened, text, origin, entry), entry
    else:
        assert holds(text, entry["value"]), entry
    if origin is not None and origin["Line"] is not None:
        # a mirror of a gap or of a shared Model cell has no handoff line of its own
        assert (origin["Module"], origin["Line"]) == (entry["module"], entry["line"])
        assert origin["Section"] == entry.get("section", origin["Section"]), entry


def assert_entries_written(opened: Opened) -> None:
    """Every expected entry of the case is drawn with its kind and value."""
    last_passage = -1
    for entry in opened.expected["entries"]:
        if gather_only(opened.expected, entry):
            continue  # gathered, kept on the Model or Sources, not drawn (CS-R10, CS-R15)
        if entry.get("model_only"):
            continue  # RD14: the Snapshot draws no cell for it; the Model's own key checks it
        if entry.get("writer_only"):
            assert writer_only_holds(opened, entry), entry
            continue
        if entry["kind"] == "analyst":
            # CS-R11: an analyst cell is the analyst's to fill. The run writes none (its register
            # row, where `gather` yields one, is blank or a placeholder word); the report's Edit
            # mode draws the rest (ICS-6).
            held = opened.find(entry)
            assert len(held) <= 1, entry
            assert all(opened.text_in(r) in ("", *PLACEHOLDER_WORDS) for r in held), entry
            continue
        text, origin = opened.value_of(entry)
        if entry["kind"] == "copied" and entry["block"] == HISTORY_CARD:
            # RD30, RD38d: each passage is an exact line of the card, in the key's voice order
            assert holds_line(text, entry["value"]), entry
            at = opened.rows.index(origin)
            assert at > last_passage, (entry, "out of voice order")
            last_passage = at
        elif entry["kind"] == "copied":
            assert_copied_entry(opened, entry, text, origin)
        else:
            assert figure_entry_holds(opened, entry), entry
        if entry.get("number"):
            assert cs.PLAIN_NUMBER.fullmatch(text), entry


def test_every_expected_entry_is_written_with_its_kind_and_value(built, tmp_path):
    assert_entries_written(open_report(built, tmp_path))


# --- Fix round 2 of R1: a change to what the report draws fails the check ----------------------


def change_bridge_label(payload):
    payload["ebitdaBridge"]["unclassifiedAddBacks"][0]["label"] = "MUTATED"


def change_assessment(*sections):
    def change(payload):
        for name in sections:
            payload[name]["assessments"][0]["value"] = "MUTATED"

    return change


def change_credit_score(*, kpi):
    def change(payload):
        payload["recommendations"]["creditScore"]["score"] = 4
        if kpi:
            payload["kpis"]["creditScore"].update(value="4", display="4 · Good")

    return change


def wipe_periods(payload):
    payload["model"]["periods"] = []


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(change_bridge_label, id="bridge-label"),
        pytest.param(change_assessment("header", "scorecard"), id="assessment-both"),
        pytest.param(change_assessment("header"), id="assessment-header-only"),
        pytest.param(change_assessment("scorecard"), id="assessment-scorecard-only"),
        pytest.param(change_credit_score(kpi=True), id="credit-score-both"),
        pytest.param(change_credit_score(kpi=False), id="credit-score-recommendation-only"),
        pytest.param(wipe_periods, id="no-periods"),
    ],
)
def test_r1_a_changed_drawn_value_fails_the_entry_check(full, tmp_path, change):
    opened = open_report(full, tmp_path)
    change(opened.payload)
    with pytest.raises(AssertionError):
        assert_entries_written(opened)


def test_r1_a_computed_model_cell_reads_its_drawn_value(full, tmp_path):
    opened = open_report(full, tmp_path)
    (row,) = opened.find(
        dict(
            zip(
                ("sheet", "block", "row", "column", "kind"),
                ("Model", "Income statement", "Revenue YoY", "FY2025 / 2025-12-31", "computed"),
                strict=True,
            )
        )
    )
    assert opened.text_in(row) == "0.046186"
    cell = model_cell(opened.payload, "Income statement", "Revenue YoY", "FY2025 / 2025-12-31")
    cell["value"] = "9.999999"
    assert opened.text_in(row) == "9.999999"


def test_nothing_unexpected_is_written(built, tmp_path):
    opened = open_report(built, tmp_path)
    wanted = {key_of(e) for e in opened.expected["entries"]}
    # CS-R12: with fewer than two qualifying columns the chart block shows one gap line (its text
    # is not ruled)
    layout = json.loads((cs.FIXTURES / "expected_layout.json").read_text(encoding="utf-8"))
    chart = layout["snapshot"]["chart"]
    if chart["expected"].get(built.case.name, "absent") is None:
        wanted.add(("Snapshot", chart["gap_line_block"], "Gap", "Text", "gap"))
    for row in opened.on_sheets():
        if row["Sheet"] == "Model":
            continue  # Section 7 adds independently checked lines beyond this Snapshot answer key.
        key = (row["Sheet"], row["Block"], row["Row"], row["Column"], row["Kind"])
        if row["Kind"] in KINDS and in_scope(opened.expected, row["Block"]):
            assert key in wanted, key


def test_hidden_blocks_and_near_misses_are_absent_from_snapshot_views(built, tmp_path):
    opened = open_report(built, tmp_path)
    blocks = {r["Block"] for r in opened.on_sheets()}
    assert blocks.isdisjoint(opened.expected["absent_blocks"])
    # The Model includes source statement rows outside the Snapshot key, as it did on its own sheet.
    texts = drawn_strings(opened.payload, skip=("sources", "model"))
    for absent in opened.expected["absent_values"]:
        assert not [t for t in texts if absent in t], absent


def test_basis_lines_stay_on_sources_beside_their_paragraph(built, tmp_path):
    opened = open_report(built, tmp_path)
    kept = [str(r["Handoff text"]) for r in opened.rows]
    shown = drawn_strings(opened.payload)
    for basis in opened.expected["basis_lines"]:
        assert basis["text"] in kept, basis
        assert not [t for t in shown if "Basis:" in t or basis["text"] in t], basis
        lines = cs.physical_lines(opened.built.handoff_text[basis["module"]])
        assert lines[basis["line"] - 1] == basis["text"]


def test_computed_cells_equal_recommendation_on_the_same_inputs(built, tmp_path):
    opened = open_report(built, tmp_path)
    expected = opened.expected
    computed = [
        e
        for e in expected["entries"]
        if e["kind"] == "computed" and not gather_only(expected, e) and not e.get("writer_only")
    ]
    assert all(
        writer_only_holds(opened, e)
        for e in expected["entries"]
        if e["kind"] == "computed" and e.get("writer_only")
    )
    # RD51(a): a computed gap marker keeps its text on Sources; any other figure is exact
    assert all(figure_entry_holds(opened, e) for e in computed)
    text = opened.built.handoff_text.get("CP-2")
    credit = {e["value"] for e in computed if e["block"] == "Credit Score"}
    if text is None:
        assert credit == set()
        return
    scorecard = parse_scorecard(text)
    assert scorecard is not None
    assert credit == {str(rec.credit_score(scorecard).score)}
    for item in expected["cross_check"]["references"]:
        portfolio = opened.built.stores.standing.load(item["key"])
        for entry in (e for e in computed if e["block"] == "Reference medians"):
            name, asset, bucket = entry["row"].split(" / ")
            if name != item["name"] or entry["column"] != "Median" or entry["sheet"] != "Matrix":
                continue
            probe = rec.Instrument("probe", asset, bucket, Decimal(0), Decimal(100))
            assert cs.same_figure(
                opened.text_of(entry), str(rec.valuation(probe, portfolio).median_bp)
            )


def test_no_module_id_hash_file_name_or_run_id_is_in_the_drawn_report(built, tmp_path):
    opened = open_report(built, tmp_path)
    banned = (
        re.compile(r"CP-\w+"),
        re.compile(r"\b[0-9a-f]{64}\b"),
        re.compile(r"\.(?:md|json|jsonl|pdf|htm|html|xlsx|csv)\b"),
        re.compile(re.escape(opened.built.case.run_id)),
    )
    for text in drawn_strings(opened.payload):
        for pattern in banned:
            assert not pattern.search(text), text


def test_every_non_empty_cell_has_a_sources_row(built, tmp_path):
    opened = open_report(built, tmp_path)
    # every gathered cell of the reader sheets has one register row, and no row stands alone
    cells = Counter(
        (c.sheet, c.block, c.row, c.column, c.kind)
        for c in opened.snapshot.cells()
        if c.sheet in ("Snapshot", "Inputs", "Matrix") and c.kind != "blank"
    )
    listed = Counter(
        (r["Sheet"], r["Block"], r["Row"], r["Column"], r["Kind"])
        for r in opened.on_sheets()
        if r["Sheet"] in ("Snapshot", "Inputs", "Matrix") and r["Kind"] != "basis"
    )
    assert listed == cells
    # every figure the Model draws is a register row, and every trace it names is held
    held = opened.payload["sources"]["traceById"]
    for section in opened.payload["model"]["sections"]:
        for row in section["rows"]:
            for period, cell in row["cells"].items():
                assert cell["traceId"] is None or cell["traceId"] in held, (row["id"], period)
                if cell["value"] is None:
                    continue
                label = next(
                    p["label"] for p in opened.payload["model"]["periods"] if p["id"] == period
                )
                found = [
                    r
                    for r in opened.rows
                    if (r["Sheet"], r["Block"], r["Row"], r["Column"])
                    == ("Model", section["title"], row["label"], label)
                ]
                assert found, (section["title"], row["label"], label)
    # the as-reported tables are drawn from register rows too: every figure one draws holds a
    # register row of its table that writes it, and every trace it names is held
    for table in opened.payload["model"]["asReportedTables"]:
        written = {r["Handoff text"] for r in opened.rows if r["Block"] == table["title"]}
        for row in table["rows"]:
            for column, cell in row["cells"].items():
                assert cell["traceId"] is None or cell["traceId"] in held, (table["title"], row)
                if cell["value"] is not None:
                    assert holds_any(written, cell["value"]), (table["title"], row["label"], column)


def test_every_methodology_constant_is_carried_by_the_report(built, tmp_path):
    opened = open_report(built, tmp_path)
    rules = opened.payload["recommendations"]["matrixRules"]
    carried = Counter()
    for (block, row, column), want in RULES.items():
        name = " ".join(row.split()[:-1]) if row.split()[-1].isdigit() else row
        if block == "Recommendation table":
            credit, valuation = int(row.split()[-1]), int(column.split()[-1])
            got = rules["table"][credit - 1][valuation - 1]
        elif block == "Valuation bands":
            got = rules["bandEdges"][
                ("Score 1 edge", "Score 2 edge", "Score 4 edge", "Score 5 edge").index(row)
            ]
        elif block == "Scales" and name == "Credit Score" and column == "Name":
            got = rules["scoreNames"][int(row.split()[-1]) - 1]
        elif block == "Scales" and name == "Recommendation" and column == "Name":
            got = rules["recommendationNames"][int(row.split()[-1]) - 1]
        elif block == "Scales" and column == "Level":
            got = int(row.split()[-1])  # a level is its place in its scale; each scale has five
            assert len(rules["scoreNames"]) == len(rules["recommendationNames"]) == 5
        elif (block, row) == ("Credit Score rules", "Minimum scored factors"):
            got = rules["minScored"]
        elif (block, row) == ("Credit Score rules", "Floor level"):
            got = rules["floorLevel"]
        elif block == "Credit Score rules" and row.startswith("Floor factor"):
            got = rules["floorFactors"][int(row.split()[-1]) - 1]
        elif (block, row) == ("Credit Score rules", "Cap level"):
            got = rec.CAP_AT  # the report draws no cap; the methodology's own constant is read
        else:
            got = None  # the Valuation 1 and 5 names: the report draws no valuation scale words
        carried[got is not None] += 1
        if got is not None:
            assert got == want, (block, row, column)
    assert carried == {True: len(RULES) - 2, False: 2}, carried


def blank_in(opened: Opened, entry: dict) -> list:
    """The gathered blank cells of an instrument's `column`, in the row `entry` names."""
    return [
        c
        for c in opened.snapshot.cells()
        if (c.sheet, c.block, c.row, c.column)
        == (entry["sheet"], entry["block"], entry["row"], entry["column"])
        and c.kind == "blank"
    ]


def test_a_joined_instruments_missing_identifier_is_a_blank_unfilled_cell_with_no_sources_row(
    built, tmp_path
):
    opened = open_report(built, tmp_path)
    for entry in opened.expected["blank_cells"]:
        assert len(blank_in(opened, entry)) == 1, entry
        assert not opened.find({**entry, "kind": "blank"}), entry
        assert not [
            r
            for r in opened.rows
            if (r["Sheet"], r["Block"], r["Row"], r["Column"])
            == (entry["sheet"], entry["block"], entry["row"], entry["column"])
        ], entry
        other = opened.find({**entry, "column": "Bloomberg ID", "kind": "copied"})
        assert len(other) == 1 and other[0]["Handoff text"], entry


def test_the_rv_worksheet_is_pinned_like_a_run_source_and_has_the_sheets_layout(full):
    raw_workflow = library_index.read_inside(full.folder, "workflow.json")
    pin = json.loads(raw_workflow)["sources"][cs.RV_NAME]
    raw = library_index.read_pinned(full.folder, f"inputs/{pin['sha256']}", pin["sha256"])
    assert raw == (cs.FIXTURES / cs.RV_NAME).read_bytes()
    real = (cs.TESTS / "fixtures" / "market-data" / "it-services.csv").read_text(encoding="utf-8")
    ours = raw.decode("utf-8")
    assert csv.reader(ours.splitlines()).__next__() == next(csv.reader(real.splitlines()))
    assert len(next(csv.reader(ours.splitlines()))) == 25


def test_the_joins_by_hand_rules_t5_d_to_t5_f_leave_only_the_term_loan_b_joined(full):
    """Re-derived here with stdlib only: matched rows, maturities on one matched row and one T4.18
    row, a loan on both sides, and an identifier present (FIGI of 12 capital letters and digits,
    or a Bloomberg ID that is not a vendor error token)."""
    rows = list(csv.reader((cs.FIXTURES / cs.RV_NAME).read_text(encoding="utf-8").splitlines()))
    head, body = rows[0], rows[1:]
    fold = lambda t: " ".join(t.split()).casefold()
    matched = [r for r in body if fold(r[head.index("Company")]) == fold(cs.ISSUER_NAME)]
    assert len(matched) == 6
    day = lambda r: datetime.strptime(r[head.index("Maturity")], "%d-%b-%y").date()
    t418 = full.handoff_text["CP-1"].split("### T4.18")[1].split("### T4.9")[0].splitlines()
    table = [cs.pipe_cells(line) for line in t418 if line.startswith("|")]
    names = table[0]
    joined = []
    for cells in table[2:]:
        kind, when = cells[names.index("Type")].casefold(), cells[names.index("Maturity")]
        same = [r for r in matched if day(r).isoformat() == when]
        others = [c for c in table[2:] if c[names.index("Maturity")] == when]
        loan_side = "loan" in kind
        if len(same) != 1 or len(others) != 1 or not loan_side:
            continue
        row = same[0]
        figi, bbg = row[head.index("FIGI")], row[head.index("Bloomberg ID")]
        identified = re.fullmatch(r"[A-Z0-9]{12}", figi) or (bbg and not bbg.startswith("#"))
        loan_type = row[head.index("Loan Type")]
        if loan_type and not loan_type.startswith("#") and identified:
            joined.append(cells[0])
    assert joined == ["Term Loan B"]
    expected = {key_of(e): e for e in cs.expected_cells(cs.CASES["full"])["entries"]}
    assert ("Inputs", "Instruments", "Term Loan B", "Bloomberg ID", "copied") in expected
    assert ("Inputs", "Instruments", "Term Loan B", "FIGI", "analyst") not in expected
    assert len([k for k in expected if k[:2] == ("Inputs", "Market identifiers")]) == 6 * 9

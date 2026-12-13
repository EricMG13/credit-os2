"""Regression cases for the S8b marker, document dates and stored note validation."""

from pathlib import Path

import pytest
import test_qa_s8b_marker_compaction_date as key
from library_fixtures import make_run
from test_qa_s8b_marker_compaction_date import FINDING_ROW, SHA, _deliver, _sources_table

from deploy_workflow.audit_marker import audit_markers
from deploy_workflow.credit_os import store
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.library_index import module_notes
from deploy_workflow.markdown_delivery import literal_module


@pytest.mark.parametrize(
    "cell",
    [
        "Legal & covenants",
        "**Legal & covenants (cp-4)**",
        "`cp-4a`",
        "Structural priority",
        "Intercreditor control",
        "CP-2, CP-4",
        "Liquidity; CP-4",
        "CP-2 / CP-4",
        "CP-2<br>CP-4",
        "CP-2 and CP-4",
        "CP-4, CP-4A",
    ],
)
def test_finding_resolves_modules_once(tmp_path: Path, cell: str) -> None:
    row = FINDING_ROW.replace("Critical | CP-4", f"Critical | {cell}")
    marker = _deliver(tmp_path, finding=row, compaction=None)["CP-4"].get("audit_marker")
    assert marker == {"counts": [["Critical", 1]], "href": "#modules/CP-5"}


def test_phase_names_and_comma_names_place_one_finding_on_each_owner(tmp_path: Path) -> None:
    prepared, _, context = key.good_task(tmp_path, "CP-4", "covenant_refinancing")
    routes = list(prepared.plan.layout.routes)
    row = FINDING_ROW.replace(
        "CP-4", "Rates, FX & hedging; Event and catalyst risk (CP-2B) and Portfolio posture"
    )
    handoffs = {
        code: key.cpos_answer(dict(context, module_id=code), routes)
        for code in ("CP-5", "CP-2A", "CP-2E", "CP-6")
    }
    stub = key.T59_STUB
    head = key.T59_HEAD
    handoffs["CP-5"] = handoffs["CP-5"].replace(stub, head + row)
    views = [literal_module(code, text.encode())[0] for code, text in handoffs.items()]
    markers = audit_markers(
        views, module_names("covenant_refinancing"), handoffs["CP-5"].splitlines()
    )
    assert {code: marker.counts for code, marker in markers.items()} == dict.fromkeys(
        ("CP-2A", "CP-2E", "CP-6"), (("Critical", 1),)
    )


@pytest.mark.parametrize(
    ("severity", "label"),
    [
        ("CRITICAL", "Critical"),
        ("mAtErIaL — wording", "Material"),
        ("MINOR: wording", "Minor"),
        ("Critical. Wording", "Critical"),
        ("Critical wording", "Other"),
        ("Scope limit", "Other"),
    ],
)
def test_severity_carries_only_a_fixed_label(tmp_path: Path, severity: str, label: str) -> None:
    row = FINDING_ROW.replace("Critical", severity)
    assert _deliver(tmp_path, finding=row, compaction=None)["CP-4"]["audit_marker"]["counts"] == [
        [label, 1]
    ]


@pytest.mark.parametrize("cell", ["None", "N/A", "—", "Not applicable"])
def test_gap_cells_do_not_count_or_warn(tmp_path: Path, caplog, cell: str) -> None:
    rows = "\n".join([FINDING_ROW.replace("Critical", cell), FINDING_ROW.replace("CP-4", cell)])
    assert "audit_marker" not in _deliver(tmp_path, finding=rows, compaction=None)["CP-4"]
    assert not any("CP-5" in record.message for record in caplog.records)


@pytest.mark.parametrize(
    "heading",
    ["#### T5.9: Issue log", "### **T5.9**", "### `T5.9`", "<!-- table-id: CP-5.T5.9 -->"],
)
def test_launcher_register_forms_are_delivered(tmp_path: Path, monkeypatch, heading: str) -> None:
    monkeypatch.setattr(key, "T59_HEAD", key.T59_HEAD.replace("### T5.9 - Register", heading))
    marker = _deliver(tmp_path, finding=FINDING_ROW, compaction=None)["CP-4"].get("audit_marker")
    assert marker == {"counts": [["Critical", 1]], "href": "#modules/CP-5"}


def test_only_first_table_under_register_heading_counts(tmp_path: Path) -> None:
    second = key.T59_HEAD.split("\n\n", 1)[1] + FINDING_ROW.replace("CP5-001", "CP5-002")
    modules = _deliver(tmp_path, finding=FINDING_ROW + "\n\n" + second, compaction=None)
    assert modules["CP-4"]["audit_marker"]["counts"] == [["Critical", 1]]


def test_unplaced_finding_is_logged_without_cell_text(tmp_path: Path, caplog) -> None:
    rows = "\n".join([FINDING_ROW, FINDING_ROW.replace("CP-4", "Unrecognised module")])
    _deliver(tmp_path, finding=rows, compaction=None)
    warning = next((r.message for r in caplog.records if "CP-5" in r.message), "")
    assert "row 2" in warning
    assert "Unrecognised module" not in warning


def test_closed_finding_is_excluded(tmp_path: Path) -> None:
    row = FINDING_ROW.replace("| Open |", "| Closed |")
    assert "audit_marker" not in _deliver(tmp_path, finding=row, compaction=None)["CP-4"]


@pytest.mark.parametrize(
    "gap",
    [
        "`not stated`",
        "**N/A**.",
        "[Insufficient Information]",
        "n.a.",
        "Not supplied",
        "Not available",
        "Not established",
        "Unknown",
        "Undated",
    ],
)
def test_date_gap_leaves_room_for_later_module(tmp_path: Path, gap: str) -> None:
    stated = "Undisclosed effective date: 1 May 2024"
    make_run(
        tmp_path,
        "run-a",
        supplied=("filing.pdf",),
        cp0_extra=_sources_table(f"| filing.pdf | Filing | {gap} | {SHA} | Debt |"),
        cp1_extra=_sources_table(f"| filing.pdf | Filing | {stated} | {SHA} | Debt |"),
    )
    row = {"id": "run-a", "name": "run-a", "sector": "", "period": "", "artifacts": []}
    evidence = store.workspace_store(tmp_path, {"real": [row], "issues": []})["runs"]["run-a"][
        "evidence"
    ]
    assert [source["documentDate"] for source in evidence["sources"]] == [stated]


@pytest.mark.parametrize("date", ["12 November 2024", "FY2024"])
def test_document_date_preserves_written_value(date: str) -> None:
    sections = store.sections_of(_sources_table(f"| filing.pdf | Filing | {date} | {SHA} | Debt |"))
    assert store.document_dates(sections) == {"filing.pdf": date}


@pytest.mark.parametrize(
    ("label", "count", "href"),
    [
        ("Critical", True, "#modules/CP-5"),
        ("Critical", 0, "#modules/CP-5"),
        ("Critical", -1, "#modules/CP-5"),
        ("Critical", 1, "#modules/CP-4"),
        ("Critical. Recheck legal headroom.", 1, "#modules/CP-5"),
    ],
)
def test_rejects_invalid_stored_marker(caplog, label: str, count: object, href: str) -> None:
    module = {"module_id": "CP-4", "audit_marker": {"counts": [[label, count]], "href": href}}
    assert module_notes({"modules": [module]}) == {}
    assert "CP-4 audit_marker" in caplog.text

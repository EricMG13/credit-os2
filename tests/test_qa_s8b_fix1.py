"""Regression cases for the S8b marker, document dates and stored note validation."""

from pathlib import Path

import pytest
import test_qa_s8b_marker_compaction_date as key
from library_fixtures import make_run
from test_qa_s8b_marker_compaction_date import FINDING_ROW, SHA, _deliver, _sources_table

from deploy_vii.contracts import ModuleView, ReportTable, TableColumn
from deploy_workflow.audit_marker import audit_markers
from deploy_workflow.credit_os import store
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.library_index import module_notes
from deploy_workflow.markdown_delivery import literal_module
from deploy_workflow.method_scripts import is_gap_cell

ISSUE_TABLE = key.T59_HEAD.split("\n\n", 1)[1] + FINDING_ROW


@pytest.mark.parametrize(
    "cell",
    [
        "Legal & covenants",
        "Legal & covenants<!-- note | private -->",
        "**Legal & covenants (cp-4)**",
        "`cp-4a`",
        "Structural priority",
        "Intercreditor control",
        "CP-2, CP-4",
        "Liquidity; CP-4",
        "CP-2 / CP-4",
        "CP-2<br>CP-4",
        "CP-2 and CP-4",
        "CP-2 & CP-4",
        "CP-4, CP-4A",
    ],
)
def test_finding_resolves_modules_once(tmp_path: Path, cell: str) -> None:
    row = FINDING_ROW.replace("Critical | CP-4", f"Critical | {cell}")
    marker = _deliver(tmp_path, finding=row, compaction=None)["CP-4"].get("audit_marker")
    assert marker == {"counts": [["Critical", 1]], "href": "#modules/CP-5"}


@pytest.mark.parametrize("name", ["Covenant capacity", "CP-4A (Covenant capacity)"])
def test_phase_names_and_comma_names_place_one_finding_on_each_owner(
    tmp_path: Path, name: str
) -> None:
    prepared, _, context = key.good_task(tmp_path, "CP-4", "covenant_refinancing")
    routes = list(prepared.plan.layout.routes)
    row = FINDING_ROW.replace(
        "CP-4",
        f"Rates, FX & hedging; Event and catalyst risk (CP-2B) and Portfolio posture; {name}",
    )
    handoffs = {
        code: key.cpos_answer(dict(context, module_id=code), routes)
        for code in ("CP-5", "CP-2A", "CP-2E", "CP-6", "CP-4")
    }
    stub = key.T59_STUB
    head = key.T59_HEAD
    handoffs["CP-5"] = handoffs["CP-5"].replace(stub, head + row)
    views = [literal_module(code, text.encode())[0] for code, text in handoffs.items()]
    markers = audit_markers(
        views,
        {**module_names("covenant_refinancing"), "CP-4A": "Custom display"},
        handoffs["CP-5"].splitlines(),
    )
    assert {code: marker.counts for code, marker in markers.items()} == dict.fromkeys(
        ("CP-2A", "CP-2E", "CP-6", "CP-4"), (("Critical", 1),)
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


@pytest.mark.parametrize(
    "cell", ["N/A — no findings", "_None_", "Not applicable (clean)", "---", "[Not established]"]
)
def test_gap_cells_do_not_count_or_warn(tmp_path: Path, caplog, cell: str) -> None:
    rows = "\n".join([FINDING_ROW.replace("Critical", cell), FINDING_ROW.replace("CP-4", cell)])
    assert "audit_marker" not in _deliver(tmp_path, finding=rows, compaction=None)["CP-4"]
    assert not any("CP-5" in record.message for record in caplog.records)


@pytest.mark.parametrize(
    "heading",
    [
        "#### T5.9: Issue log",
        "### **T5.9**",
        "### `T5.9`",
        "<!-- table-id: CP-5.T5.9 -->",
        "### T5.8 / T5.9",
        "### T5.8 & T5.9",
        "### T5.8 and T5.9",
        "<!-- table-id: CP-5.T5.9 -->\n\n### Consolidated issue log",
        "<!-- table-id: CP-5.T5.9 -->\n\n### T5.9 — Consolidated issue log",
    ],
)
def test_launcher_register_forms_are_delivered(tmp_path: Path, monkeypatch, heading: str) -> None:
    monkeypatch.setattr(key, "T59_HEAD", key.T59_HEAD.replace("### T5.9 - Register", heading))
    marker = _deliver(tmp_path, finding=FINDING_ROW, compaction=None)["CP-4"].get("audit_marker")
    assert marker == {"counts": [["Critical", 1]], "href": "#modules/CP-5"}


def test_only_first_table_under_register_heading_counts(tmp_path: Path) -> None:
    second = key.T59_HEAD.split("\n\n", 1)[1] + FINDING_ROW.replace("CP5-001", "CP5-002")
    modules = _deliver(tmp_path, finding=FINDING_ROW + "\n\n" + second, compaction=None)
    assert modules["CP-4"]["audit_marker"]["counts"] == [["Critical", 1]]


@pytest.mark.parametrize(
    ("register", "warnings"),
    [
        (f"### T5.9.notes\n\n{ISSUE_TABLE}", 0),
        (f"### T5.9.1\n\n{ISSUE_TABLE}", 0),
        (f"### T5.9\n\n### T5.9\n\n{ISSUE_TABLE}", 1),
        (f"<!-- table-id: CP-5.T5.9 -->\n\nNo issues.\n\n### T5.10\n\n{ISSUE_TABLE}", 1),
        (f"<!--\n### T5.9\n\n{ISSUE_TABLE}\n-->", 0),
        ("### T5.9\n\nNo issue table", 1),
    ],
)
def test_only_a_readable_issue_register_counts(
    tmp_path: Path, monkeypatch, caplog, register: str, warnings: int
) -> None:
    monkeypatch.setattr(key, "T59_HEAD", "")
    modules = _deliver(tmp_path, finding=register, compaction=None)
    assert "audit_marker" not in modules["CP-4"]
    messages = [r.message for r in caplog.records if r.name == "deploy_workflow.audit_marker"]
    assert len(messages) == warnings
    assert all("CP-5 T5.9" in m and "Zebra" not in m for m in messages)


def test_header_only_issue_register_has_no_marker_or_warning(caplog) -> None:
    table = ReportTable(
        table_id="empty",
        title="Issue log",
        rows=(),
        columns=tuple(
            TableColumn(field=name.lower(), label=name) for name in ("Severity", "Module")
        ),
    )
    audit = ModuleView(
        module_id="CP-5",
        title="Audit",
        aliases=(),
        status="candidate",
        tables=(table,),
        artifact_sha256=SHA,
    )
    assert not audit_markers([audit], {}, key.T59_HEAD.splitlines())
    assert not caplog.records


def test_unplaced_finding_is_logged_without_cell_text(tmp_path: Path, caplog) -> None:
    rows = "\n".join([FINDING_ROW, FINDING_ROW.replace("CP-4", "Unrecognised module")])
    _deliver(tmp_path, finding=rows, compaction=None)
    warning = next((r.message for r in caplog.records if "CP-5" in r.message), "")
    assert "row 2" in warning
    assert "Unrecognised module" not in warning


@pytest.mark.parametrize("status", ["Closed", "Closed — resolved", "Closed/resolved"])
def test_closed_finding_is_excluded(tmp_path: Path, status: str) -> None:
    row = FINDING_ROW.replace("| Open |", f"| {status} |")
    assert "audit_marker" not in _deliver(tmp_path, finding=row, compaction=None)["CP-4"]


@pytest.mark.parametrize(
    "gap",
    [
        "Not stated: no date shown",
        "_Not stated_",
        "[Not stated]",
        "Not applicable",
        "None",
        "[Insufficient Information]",
        "n.a. — undated",
        "---",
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


@pytest.mark.parametrize(
    "date",
    [
        "FY2024",
        "Undisclosed effective date: 1 May 2024",
        "Not stated on the cover; filed 12 November 2024",
        "[Not stated] on the cover; filed 12 November 2024",
    ],
)
def test_document_date_preserves_written_value(date: str) -> None:
    sections = store.sections_of(_sources_table(f"| filing.pdf | Filing | {date} | {SHA} | Debt |"))
    assert store.document_dates(sections) == {"filing.pdf": date}


@pytest.mark.parametrize(
    "cell",
    [
        "[Insufficient Information].",
        "[Insufficient Information] - no date shown",
        "[Insufficient Information] — not in the file",
        "(Not stated): cover page missing",
        "**[Not supplied]** by the issuer",
    ],
)
def test_bracketed_marker_with_suffix_is_a_gap(cell: str) -> None:
    assert is_gap_cell(cell)
    table = _sources_table(f"| f.pdf | Filing | {cell} | {SHA} | Debt |")
    assert store.document_dates(store.sections_of(table)) == {}


@pytest.mark.parametrize(
    "cell", ["[Draft] 1 May 2024", "[Nonexempt] note", "(Notes) 12 November 2024", "Critical"]
)
def test_other_bracketed_text_is_not_a_gap(cell: str) -> None:
    assert not is_gap_cell(cell)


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

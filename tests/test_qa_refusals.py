"""Synthetic answer key for validator repairs. Exercise the rejected and repaired drafts."""

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from test_handoff_loop import task
from test_qa_cp3_quotes import UNKNOWN_REPAIR, WHERE

from deploy_workflow import confidence
from deploy_workflow.changes_check import _analysis_issues
from deploy_workflow.markdown_delivery import gap_limitations
from deploy_workflow.model.handoff import ModuleTools
from deploy_workflow.owners.cpos_launch_tables import (
    _cover_issue,
    _coverage_rows,
    split_cell_issues,
)
from deploy_workflow.prose_checks import figure_issues, gap_severity_issues
from deploy_workflow.research.weblookup import (
    Retained,
    RunScope,
    Runtime,
    WebLookup,
    web_handoff_issues,
)

SIGNAL = "Signal was unavailable for one or more searches."
GAPS = "| Gap | Severity |\n| --- | --- |\n"
REORDERED_GAPS = (
    "| Basis | Severity | Gap |\n| --- | --- | --- |\n| Filing | Minor | No schedule |\n"
)


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("None.\n", GAPS + f"| {SIGNAL} | Scope limit |\n"),
        (REORDERED_GAPS, REORDERED_GAPS + f"| – | Scope limit | {SIGNAL} |\n"),
    ],
)
def test_signal_adds_an_accepted_gap_once(tmp_path, before, after):
    lookup = WebLookup(RunScope(tmp_path, date(2024, 9, 30), "CP-DR"), Runtime())
    tools = ModuleTools(
        replace(task(), module_id="CP-DR"),
        tmp_path,
        lambda task, raw: gap_severity_issues(task.module_id, raw.decode()),
        lookup=lookup,
        lookup_dir=tmp_path,
    )
    assert tools.signal_search("Example issuer").startswith("ERROR: signal_archive_unavailable:")
    prefix = (
        "## Request\nCheck evidence\n## Sources\nNone\n## Findings\nEvidence is limited.\n"
        "## Calculations\nNone\n## Gaps\n\n"
    )
    end = "\n## Next module\nDelivery\n"
    assert tools.write_handoff(prefix + before + end) == "ACCEPTED"
    repaired = prefix + after + end
    assert (tmp_path / "1.draft.md").read_text() == repaired
    assert tools.write_handoff(repaired.replace("Scope limit", "Minor")) == "ACCEPTED"
    assert (tmp_path / "2.draft.md").read_text() == repaired
    assert sum(SIGNAL in gap for gap in gap_limitations(repaired)) == 1


BASKET_PREFIX = "CP-4 `### Covenant baskets`: "
BASKETS = (
    "## Findings\n\n### T4C.5 Baskets\n\n"
    "| Basket / Test | Source |\n| --- | --- |\n| General debt basket | Filing |\n\n"
    "### Covenant baskets\n\n"
    "| Basket | Type | Floor | Share of EBITDA | Ratio test |\n| --- | --- | --- | --- | --- |\n"
)


def test_basket_reports_all_bad_cells_together():
    faulty = BASKETS + "| General debt basket | | 250m | 10 | |\n"
    expected = (
        BASKET_PREFIX
        + "row 1 (General debt basket): give Type as stated or `Not supplied: <reason>`. "
        "Give Floor as a nonnegative amount, ISO currency and scale (e.g. `250 USD million`), "
        "or `Not supplied: <reason>`. Give Share of EBITDA as a nonnegative percentage "
        "(e.g. `10%`) or `Not supplied: <reason>`. Give Ratio test as stated or "
        "`Not supplied: <reason>`.",
    )
    assert split_cell_issues("CP-4", faulty) == expected
    assert split_cell_issues("CP-4", faulty.replace("| | 250m", "| Grower | 250m"))
    repaired = BASKETS + (
        "| General debt basket | Grower | 250 USD million | 10% | Not supplied: no ratio test |\n"
    )
    assert split_cell_issues("CP-4", repaired) == ()


def confidence_table(counts):
    values = {"Fields present": "1", "Fields total": "1", "Source gate": "Pass", **counts}
    rows = "".join(f"| {name} | {values.get(name, '0')} |\n" for name in confidence.INPUT_ROWS)
    return "## Findings\n\n### Confidence inputs\n\n| Input | Value |\n| --- | --- |\n" + rows


def test_confidence_names_every_malformed_count():
    faulty = {
        "Directly Sourced": "1 source",
        "Calculated": "0 sources",
        "CRITICAL": "0 claims",
        "MINOR": "0 claims",
    }
    assert (confidence.from_handoff(confidence_table(faulty)),) == (
        confidence.Refused(
            "Confidence inputs: use digits only in the Value cells for `Directly Sourced` "
            "(“1 source”), `Calculated` (“0 sources”), `CRITICAL` (“0 claims”), "
            "`MINOR` (“0 claims”). State the actual counts",
            shown=confidence.SHOWN_NOT_WHOLE,
        ),
    )
    partial = confidence_table({**faulty, "Directly Sourced": "1"})
    assert isinstance(confidence.from_handoff(partial), confidence.Refused)
    assert confidence.from_handoff(confidence_table({"Directly Sourced": "1"})) == (
        100,
        "High",
        "Passed",
    )


def test_fraction_unit_lists_two_allowed_spellings():
    row = ["FCF / debt", "FY2024", "Not supplied: no downside figure", "x", "Filing"]
    fields = {"FCF / debt": "fraction or %"}
    assert tuple(_coverage_rows([row], fields, None)[1]) == (
        (
            "row 1 (`FCF / debt`, `FY2024`): write Unit as `fraction` or `%`, matching the source "
            "when it states one"
        ),
    )
    assert _coverage_rows([[*row[:3], "fraction", row[4]]], fields, None)[1] == []
    assert _coverage_rows([[*row[:3], "%", row[4]]], fields, None)[1] == []
    assert _coverage_rows([[*row[:3], "fraction or %", row[4]]], fields, None)[1]


def test_unknown_basket_lists_the_supported_label():
    row = "| Debt basket | Grower | 250 USD million | 10% | Secured leverage |\n"
    assert split_cell_issues("CP-4", BASKETS + row) == (
        BASKET_PREFIX + "row 1 (Debt basket): `Basket` is absent from T4C.5. "
        "Copy the exact supported `Basket / Test` label from T4C.5: `General debt basket`.",
    )
    assert (
        split_cell_issues("CP-4", BASKETS + row.replace("Debt basket", "General debt basket")) == ()
    )


def test_new_module_repairs_cause_and_keeps_status():
    pack = {
        "prior": {"selection": "preset"},
        "current": {"selection": "preset"},
        "modules": [{"module": "CP-3D", "ran_prior": False, "ran_current": True}],
    }
    row = ["Market-implied risk (CP-3D)", "New", "Presentation", "Scope added"]
    assert tuple(_analysis_issues([row], pack)) == (
        (
            "Analysis register, CP-3D: both runs used the pathway's own modules, so the pathway's "
            "module set changed between them. Keep Status `New` and write the Cause "
            "`Method change`."
        ),
    )
    assert _analysis_issues([[*row[:2], "Method change", row[3]]], pack) == []
    assert _analysis_issues([[row[0], "Unchanged", *row[2:]]], pack)


def test_undated_source_advice_passes_both_checks():
    url = "https://example.com/statement"
    retained = Retained(
        "web-001",
        url,
        url,
        "2025-01-01",
        "a" * 64,
        10,
        "text/plain",
        None,
        None,
        "2025-01-01",
        "undated",
        "fetch_page",
        "CP-DR",
    )
    known = {"web-001": (retained, "Statement with no date")}
    source = (
        "## Sources\n\n| Source | URL | Date status |\n| --- | --- | --- |\n"
        f"| web-001 | {url} | Undated |\n\n## Gaps\n\n"
    )
    row = "| The page states no date. | Minor | web-001 |"
    assert tuple(web_handoff_issues(source + "None.\n", known)) == (
        (
            "## Gaps needs a row for undated source web-001. Remove any standalone `None.`. "
            f"Use `| Gap | Severity | Basis |` with `{row}`. If the gap table already has "
            "these columns, add the row in its column order."
        ),
    )
    repaired = source + "| Gap | Severity | Basis |\n| --- | --- | --- |\n" + row + "\n"
    assert web_handoff_issues(repaired, known) == []
    assert gap_severity_issues("CP-DR", repaired) == ()
    assert gap_severity_issues("CP-DR", source + "- Page states no date.\nBasis: web-001\n")


def test_calculable_cover_prints_the_accepted_value():
    label = "`### Pro forma interest and cover` 2025-01-01 (row 1)"
    assert (_cover_issue(label, "100", "455", "4.6"),) == (
        (
            f"{label}: Pro forma interest cover 4.6 must be a plain number with exactly two "
            "decimal places. Write `4.55`, calculated from EBITDA 455 and interest 100."
        ),
    )
    assert _cover_issue(label, "100", "455", "4.55") is None
    assert _cover_issue(label, "100", "455", "Not supplied: wrong precision")


def test_fidelity_repairs_against_the_passages_own_metric():
    draft = (
        "## Findings\n\n### Bottom line\n\nFCF was −25 million.\n\n"
        "### Figures\n\n| Metric | Value |\n| --- | --- |\n| Cash tax | +25 million |\n"
    )
    assert figure_issues(draft) == (
        (
            'Fidelity check, line 5: "−25 million" does not match the handoff. Other figures using '
            "those digits include 25 million. Add the sourced figure for this metric with its "
            "sign, unit and scale, or correct the passage against that metric's evidence."
        ),
    )
    assert figure_issues(draft + "| FCF | −25 million |\n") == ()


def test_unknown_issuer_row_does_not_replace_an_existing_issuer_row():
    draft = (Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3.md").read_text()
    issuer = next(line for line in draft.splitlines() if "| Issuer |" in line)
    unconfirmed = issuer.replace("Synthetic term loan", "Unconfirmed note")
    faulty = draft.replace(issuer, f"{issuer}\n{unconfirmed}", 1)
    assert split_cell_issues("CP-3", faulty) == (
        (
            f"{WHERE}Unknown References. Instrument data lists `Synthetic secured notes`, "
            f"`Synthetic term loan`, `Synthetic unsecured notes`. {UNKNOWN_REPAIR}"
        ),
        f"{WHERE}Reference `Unconfirmed note` (1 row) is not an instrument in Instrument data.",
    )
    assert split_cell_issues("CP-3", faulty.replace(unconfirmed, issuer, 1))
    assert split_cell_issues("CP-3", faulty.replace(f"\n{unconfirmed}", "", 1)) == ()

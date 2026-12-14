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
from deploy_workflow.model.handoff import ModuleTools, _signal_gap_row
from deploy_workflow.owners.cpos_launch_tables import (
    _cover_issue,
    _coverage_rows,
    split_cell_issues,
)
from deploy_workflow.prose_checks import figure_issues, gap_severity_issues, lost_values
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
    ("before", "after", "issue"),
    [
        ("None.\n", GAPS + f"| {SIGNAL} | Scope limit |\n", None),
        ("None. <!-- draft placeholder -->\n", GAPS + f"| {SIGNAL} | Scope limit |\n", None),
        (REORDERED_GAPS, REORDERED_GAPS + f"| – | Scope limit | {SIGNAL} |\n", None),
        (
            REORDERED_GAPS + f"| **Filing** \\| p. 4 <!-- | note --> | Urgent | {SIGNAL} |\n",
            REORDERED_GAPS + f"| **Filing** \\| p. 4 <!-- | note --> | Urgent | {SIGNAL} |\n",
            "CP-DR `Gaps`: row 2: Severity must be one of Critical, Material, Minor, Scope limit.",
        ),
    ],
)
def test_signal_adds_a_gap_once_and_checks_existing_severity(tmp_path, before, after, issue):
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
    result = tools.write_handoff(prefix + before + end)
    if issue is None:
        assert result == "ACCEPTED"
    else:
        assert result.startswith("REJECTED")
        assert result.splitlines()[1:] == [issue]
    repaired = prefix + after + end
    assert (tmp_path / "1.draft.md").read_text() == repaired
    retry = repaired.replace("| Scope limit |", "| Minor |").replace("| Urgent |", "| Minor |")
    assert tools.write_handoff(retry) == "ACCEPTED"
    assert (tmp_path / "2.draft.md").read_text() == retry
    assert sum(SIGNAL in gap for gap in gap_limitations(repaired)) == 1


@pytest.mark.parametrize(
    "split", ["```md\n| Example |\n```\n", "Notes follow.\n", "<!-- split -->\n"]
)
def test_signal_leaves_separated_tables_separate(split):
    tail = "| Basis | Severity | Gap |\n| --- | --- | --- |\n| Filing | Minor | " + SIGNAL + " |\n"
    draft = "## Gaps\n\n" + GAPS + split + tail
    assert _signal_gap_row(draft) == draft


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
        'Give Floor "250m" as a nonnegative amount, ISO currency and scale (e.g. 250 USD million), '
        'or `Not supplied: <reason>`. Give Share of EBITDA "10" as a nonnegative percentage '
        "(e.g. 10%) or `Not supplied: <reason>`. Give Ratio test as stated or "
        "`Not supplied: <reason>`.",
    )
    assert split_cell_issues("CP-4", faulty) == expected
    assert split_cell_issues("CP-4", faulty.replace("| | 250m", "| Grower | 250m"))
    repaired = BASKETS + (
        "| General debt basket | Grower | 250 USD million | 10% | Not supplied: no ratio test |\n"
    )
    assert split_cell_issues("CP-4", repaired) == ()
    assert lost_values(faulty, repaired.replace(" | 10% |", " | 12% |"), expected) == []


def confidence_table(counts):
    values = {"Fields present": "1", "Fields total": "1", "Source gate": "Pass", **counts}
    rows = "".join(f"| {name} | {values.get(name, '0')} |\n" for name in confidence.INPUT_ROWS)
    return "## Findings\n\n### Confidence inputs\n\n| Input | Value |\n| --- | --- |\n" + rows


def test_confidence_names_every_malformed_count():
    faulty = {
        "Directly Sourced": "1.5",
        "Calculated": "0 sources",
        "CRITICAL": "0 claims",
        "MINOR": "0 claims",
        "Fields total": "0",
    }
    before = confidence_table(faulty)
    issue = confidence.from_handoff(before)
    assert (issue,) == (
        confidence.Refused(
            "Confidence inputs: use digits only in the Value cells for `Directly Sourced` "
            '("1.5"), `Calculated` ("0 sources"), `CRITICAL` ("0 claims"), '
            '`MINOR` ("0 claims"). Fields total "0" must be positive. State the actual counts',
            shown=confidence.SHOWN_NOT_WHOLE,
        ),
    )
    partial = confidence_table({**faulty, "Directly Sourced": "1"})
    assert isinstance(confidence.from_handoff(partial), confidence.Refused)
    assert lost_values(before, confidence_table({}), (issue.reason,)) == []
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
    both = (
        "row 1 (`FCF / debt`, `FY2024`): write Unit as `fraction` or `%`, matching the source "
        "when it states one. Write a plain decimal or `Not supplied: <reason>`"
    )
    assert tuple(_coverage_rows([[*row[:2], "3x", *row[3:]]], fields, None)[1]) == (both,)
    assert _coverage_rows([[*row[:2], "10", "%", row[4]]], fields, None)[1] == []


BASKET_LABEL_REPAIR = "use basket names from T4C.5."
UNNAMED_BASKET_ISSUES = (
    "(unnamed basket): name the basket.",
    f"(unnamed basket): {BASKET_LABEL_REPAIR}",
)
BASKET_GAP_REPAIR = "use `No basket assessed` as the sole row and give explicit gaps."


def test_unsupported_baskets_get_one_issue_per_row():
    row = "| Restricted payments basket | Grower | 250 USD million | 10% | Secured leverage |\n"
    extra = row.replace("Restricted payments basket", "Acquisition basket")
    assert split_cell_issues("CP-4", BASKETS + row + extra) == (
        BASKET_PREFIX + f'row 1 ("Restricted payments basket"): {BASKET_LABEL_REPAIR}',
        BASKET_PREFIX + f'row 2 ("Acquisition basket"): {BASKET_LABEL_REPAIR}',
    )
    gaps = " | ".join(["Not supplied: no filing"] * 4)
    assert split_cell_issues("CP-4", BASKETS + f"| No basket assessed | {gaps} |\n") == ()


def test_basket_name_must_match_t4c5_case():
    row = "| General Debt basket | Grower | 250 USD million | 10% | Secured leverage |\n"
    assert split_cell_issues("CP-4", BASKETS + row) == (
        BASKET_PREFIX + f'row 1 ("General Debt basket"): {BASKET_LABEL_REPAIR}',
    )


@pytest.mark.parametrize(
    ("name", "issues"),
    [
        ("Restricted payments basket", (f'("Restricted payments basket"): {BASKET_LABEL_REPAIR}',)),
        ("", UNNAMED_BASKET_ISSUES),
        ("Not supplied", UNNAMED_BASKET_ISSUES),
        ("Not supplied: name missing", UNNAMED_BASKET_ISSUES),
    ],
)
def test_unsupported_basket_repair_keeps_the_supported_row(name, issues):
    used = "| General debt basket | Grower | 250 USD million | 10% | Secured leverage |\n"
    extra = used.replace("General debt basket", name)
    assert split_cell_issues("CP-4", BASKETS + used + extra) == tuple(
        BASKET_PREFIX + f"row 2 {issue}" for issue in issues
    )
    assert split_cell_issues("CP-4", BASKETS + used) == ()


def test_blocked_basket_needs_a_reason_in_every_other_cell():
    blocked = "---\nmodule_status: Blocked\n---\n" + BASKETS
    assert split_cell_issues(
        "CP-4", blocked + "| | Grower | 250m | 10% | Secured leverage |\n"
    ) == (BASKET_PREFIX + BASKET_GAP_REPAIR,)
    reasons = " | ".join(["Not supplied: no filing"] * 4)
    assert split_cell_issues("CP-4", blocked + f"| No basket assessed | {reasons} |\n") == ()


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
    for before, now, status in ((False, True, "New"), (True, False, "Not run this time")):
        pack["modules"][0].update(ran_prior=before, ran_current=now)
        assert tuple(_analysis_issues([[row[0], "Unchanged", "Method change", row[3]]], pack)) == (
            f"Analysis register, CP-3D: write Status `{status}`.",
        )
        assert _analysis_issues([[row[0], status, "Method change", row[3]]], pack) == []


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
    advice = (
        "## Gaps needs a row for undated source web-001. Remove any standalone `None.`. "
        'In a new row, follow the gap table\'s column order. Write "The page states no date." '
        "as Gap, `Minor` as Severity, and web-001 in any other cell."
    )
    repaired = source + "| Gap | Severity | Basis |\n| --- | --- | --- |\n" + row + "\n"
    assert tuple(web_handoff_issues(source + "None.\n", known)) == (
        advice + f" If no gap table exists, use `| Gap | Severity | Basis |` with `{row}`.",
    )
    assert tuple(web_handoff_issues(source + GAPS, known)) == (
        advice + " Add a `Basis` column to the gap table.",
    )
    four = "| ID | Gap | Severity | Basis |\n| --- | --- | --- | --- |\n"
    assert tuple(web_handoff_issues(source + four, known)) == (advice,)
    assert web_handoff_issues(repaired, known) == []
    assert gap_severity_issues("CP-DR", repaired) == ()
    reordered = source + four + "| G-1 | The page states no date. | Minor | web-001 |\n"
    assert not (web_handoff_issues(reordered, known) or gap_severity_issues("CP-DR", reordered))
    assert gap_severity_issues("CP-DR", source + "- Page states no date.\nBasis: web-001\n")


def test_calculable_cover_prints_the_accepted_value():
    label = "`### Pro forma interest and cover` 2025-01-01 (row 1)"
    assert (_cover_issue(label, "100", "455", "4.6"),) == (
        (
            f'{label}: Pro forma interest cover "4.6" must be a plain number with exactly two '
            "decimal places. Write 4.55, calculated from EBITDA 455 and interest 100."
        ),
    )
    assert _cover_issue(label, "100", "455", "4.55") is None
    assert _cover_issue(label, "100", "455", "Not supplied: wrong precision")
    issue = _cover_issue(label, "100", "455", "4.6")
    assert lost_values("| 4.6 | 4.55 |", "| 7 |", (issue,)) == [
        {"value": "4.55", "previous_line": 1, "context": "| 4.6 | 4.55 |"},
    ]
    issues = (_cover_issue(label, "0", "455", "4.6"),)
    assert issues == (
        f'{label}: Pro forma interest cover "4.6": write `Not supplied: interest is zero`.',
    )
    assert _cover_issue(label, "0", "455", "Not supplied: interest is zero") is None
    assert lost_values("| 4.6 |", "| Not supplied: interest is zero |", issues) == []


def test_fidelity_repairs_against_the_passages_own_metric():
    draft = (
        "## Findings\n\n### Bottom line\n\nFCF was −25 million.\n\n"
        "### Figures\n\n| Metric | Value |\n| --- | --- |\n| Cash tax | +25 million |\n"
    )
    assert figure_issues(draft) == (
        (
            'Fidelity check, line 5: "−25 million" does not match the handoff. Other figures using '
            "those digits include 25 million. Add the sourced figure for this metric with its "
            "sign, unit and scale as a table value outside the reader passages, or correct the "
            "passage against that metric's evidence."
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

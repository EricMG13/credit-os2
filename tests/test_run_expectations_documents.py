"""C10 fix A: wider credit-agreement and indenture titles, wrapped amendment titles, and export
findings that always name their file. Expected values are literal."""

from __future__ import annotations

import time

import pytest

from deploy_vii.inputs.rv_quotes import Issue
from deploy_workflow.portfolio_workbook import finding_text
from deploy_workflow.run_expectations import LINE_PHRASES_BY_KIND, guess_kind


def _kind(name: str, *lines: str) -> str:
    return guess_kind(name, ["\n".join(lines)] if lines else [""]).kind


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("FIRST LIEN CREDIT AGREEMENT", "credit_agreement"),
        ("TERM LOAN CREDIT AGREEMENT", "credit_agreement"),
        ("SECOND AMENDED AND RESTATED CREDIT AGREEMENT", "credit_agreement"),
        ("SENIOR SECURED CREDIT AGREEMENT", "credit_agreement"),
        ("SENIOR NOTES INDENTURE", "indenture"),
    ],
)
def test_qualified_titles_are_recognised(title: str, kind: str) -> None:
    assert _kind("a.pdf", title, "among the Borrower and the Lenders") == kind


@pytest.mark.parametrize("name", ["TDG_Credit_Agreement.pdf", "Executed_Credit_Agreement.pdf"])
def test_file_names_with_an_empty_cover_are_recognised(name: str) -> None:
    assert guess_kind(name, [""]).kind == "credit_agreement"


@pytest.mark.parametrize(
    "line",
    [
        "Lenders under the credit agreement may demand repayment.",
        "The Borrower entered into a credit agreement with the Lenders.",
        "Our senior secured credit agreement matures in 2029.",
    ],
)
def test_prose_mentioning_a_credit_agreement_stays_unrecognised(line: str) -> None:
    assert _kind("notes.txt", line) == "unrecognised"


@pytest.mark.parametrize(
    ("title", "kind"),
    [
        ("CREDIT AGREEMENT", "credit_agreement"),
        ("THIS CREDIT AGREEMENT", "credit_agreement"),
        ("AMENDED AND RESTATED CREDIT AGREEMENT", "credit_agreement"),
        ("SECOND SUPPLEMENTAL INDENTURE", "indenture"),
        ("INDENTURE", "indenture"),
        ("AMENDMENT NO. 3 TO CREDIT AGREEMENT", "amendment"),
    ],
)
def test_titles_recognised_before_stay_recognised(title: str, kind: str) -> None:
    assert _kind("a.pdf", title) == kind


def test_a_file_name_keeps_its_title_start_reading() -> None:
    assert guess_kind("Amendment_No_3_to_Credit_Agreement.pdf", [""]).kind == "amendment"
    assert guess_kind("Credit_Agreement_and_Indenture.pdf", [""]).kind == "credit_agreement"


@pytest.mark.parametrize(
    "lines",
    [
        ("AMENDMENT NO. 3 TO", "CREDIT AGREEMENT"),
        ("FIRST AMENDMENT TO", "CREDIT AGREEMENT"),
    ],
)
def test_a_wrapped_amendment_title_is_the_amendment(lines: tuple[str, ...]) -> None:
    assert _kind("a.pdf", *lines) == "amendment"


def test_an_amendment_line_then_a_separate_agreement_title_stays_ambiguous() -> None:
    assert _kind("a.pdf", "AMENDMENT NO. 3", "CREDIT AGREEMENT") == "unrecognised"


def test_an_export_finding_at_a1_names_its_file() -> None:
    issue = Issue(
        file="exposure.csv", sheet="layout", cell="A1", problem="no sections found", fix="x"
    )
    assert finding_text(issue, export=True) == "exposure.csv, layout, A1: no sections found"


def test_a_workbook_finding_is_unchanged() -> None:
    issue = Issue(file="w.xlsx", sheet="Limits", cell="B4", problem="blank", fix="x")
    assert finding_text(issue) == "Limits!B4: blank"
    assert finding_text(issue, export=False) == "Limits!B4: blank"


# --- C10 fix round 2: regressions against BASE 030805f ---------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Executed_Credit_Agreement_summary.pdf",  # BASE: unrecognised
        "TDG_Credit_Agreement_summary_executed.pdf",  # BASE: unrecognised
        "Q3_Credit_Agreement_Compliance_Certificate.pdf",  # BASE: unrecognised
        "Amendment_1_to_Credit_Agreement.pdf",  # BASE: unrecognised
        "TDG_Second_Amendment_Credit_Agreement_executed.pdf",  # BASE: unrecognised
        "TDG_Credit_Agreement_blackline.pdf",  # BASE: unrecognised
        "Amendments-to-Credit-Agreement.pdf",  # BASE: unrecognised
        "Amending-Agreement-to-Credit-Agreement.pdf",  # BASE: unrecognised
    ],
)
def test_a_file_name_with_a_summary_or_amendment_word_is_not_a_primary_agreement(
    name: str,
) -> None:
    assert guess_kind(name, [""]).kind == "unrecognised"


def test_title_start_file_names_with_those_words_keep_their_base_reading() -> None:
    assert guess_kind("Credit_Agreement_Memo.pdf", [""]).kind == "credit_agreement"  # BASE
    assert guess_kind("Second_Amendment_to_Credit_Agreement.pdf", [""]).kind == "amendment"  # BASE
    assert guess_kind("Notes_Indenture_2029.pdf", [""]).kind == "indenture"


@pytest.mark.parametrize(
    "line",
    [
        "The first lien credit agreement permits incremental debt up to USD 100 million.",
        "Senior notes indenture permits more debt",
        "Term loan credit agreement requires hedging",
        "FIRST LIEN CREDIT AGREEMENT among the Borrower",
    ],
)
def test_a_prose_line_with_a_qualifier_is_not_a_title(line: str) -> None:
    assert _kind("notes.txt", line) == "unrecognised"  # BASE: unrecognised


@pytest.mark.parametrize(
    ("line", "kind"),
    [
        ("FIRST LIEN CREDIT AGREEMENT dated as of June 1, 2024", "credit_agreement"),
        (
            "SECOND AMENDED AND RESTATED CREDIT AGREEMENT dated as of 12 June 2024",
            "credit_agreement",
        ),
        ("THE SENIOR NOTES INDENTURE.", "indenture"),
        ("The credit agreement permits more.", "credit_agreement"),  # BASE: title-start
    ],
)
def test_a_qualified_title_with_a_date_or_dot_is_a_title(line: str, kind: str) -> None:
    assert _kind("a.pdf", line) == kind


# --- W-07: Conformed Credit Agreement vs amendment & 2033 Senior Notes Indenture -----------------


@pytest.mark.parametrize(
    ("name", "pages", "expected_kind"),
    [
        ("a.pdf", ["CONFORMED CREDIT AGREEMENT"], "credit_agreement"),
        ("a.pdf", ["CONFORMED SECOND AMENDED AND RESTATED CREDIT AGREEMENT"], "credit_agreement"),
        (
            "a.pdf",
            ["SECOND AMENDED AND RESTATED CREDIT AGREEMENT (as amended through Amendment No. 5)"],
            "credit_agreement",
        ),
        (
            "a.pdf",
            ["CONFORMED CREDIT AGREEMENT (as amended through Amendment No. 6)"],
            "credit_agreement",
        ),
        (
            "a.pdf",
            ["CONFORMED CREDIT AGREEMENT\n(as amended through Amendment No. 6)"],
            "credit_agreement",
        ),
        (
            "a.pdf",
            ["CREDIT AGREEMENT (as amended through Amendment No. 6)"],
            "credit_agreement",
        ),
        (
            "ALSN-2026-01-02-Credit-Agreement-EX10.1.htm.jsonl",
            [
                (
                    "Visible text of ALSN-2026-01-02-Credit-Agreement-EX10.1.htm, sha256 0000.\n"
                    "Exhibit 10.1\nExecution Version\nAMENDMENT NO. 5 TO CREDIT AGREEMENT\n"
                    "Section 2.1. Amendments."
                ),
                (
                    "EXHIBIT A\nAMENDED CREDIT AGREEMENT\n(Attached)\n"
                    "SECOND AMENDED AND RESTATED CREDIT AGREEMENT"
                ),
            ],
            "credit_agreement",
        ),
        ("Third_Amended_and_Restated_Credit_Agreement.pdf", [""], "credit_agreement"),
        ("ALSN_Credit_Agreement_as_amended_through_Amendment_No_6.pdf", [""], "credit_agreement"),
        ("Credit_Agreement_Amended_through_Amendment_No_6.pdf", [""], "credit_agreement"),
        ("a.pdf", ["Credit Agreement (amended through Amendment No. 6)"], "credit_agreement"),
        ("Conformed_Credit_Agreement_Amendment_No_6.pdf", [""], "credit_agreement"),
        ("Conformed_Credit_Agreement.pdf", [""], "credit_agreement"),
        # Pure amendments stay amendments, never promoted to credit_agreement.
        ("a.pdf", ["AMENDMENT NO. 6 TO CREDIT AGREEMENT"], "amendment"),
        (
            "ALSN-2026-06-16-Credit-Agreement-Amendment-EX10.1.htm",
            ["Exhibit 10.1\nExecution Version\nAMENDMENT NO. 6 TO CREDIT AGREEMENT"],
            "amendment",
        ),
        # Senior Notes Indentures including 2033 notes and TOC with Compliance Certificate.
        ("a.pdf", ["2033 Notes Indenture"], "indenture"),
        ("a.pdf", ["2033 Senior Notes Indenture"], "indenture"),
        ("a.pdf", ["5.875% Senior Notes due 2033 Indenture"], "indenture"),
        ("a.pdf", ["Senior Unsecured Notes Indenture due 2033"], "indenture"),
        (
            "a.pdf",
            ["Indenture dated as of November 21, 2025 5.875% Senior Notes due 2033"],
            "indenture",
        ),
        ("2033_Notes_Indenture.pdf", [""], "indenture"),
        ("Senior_Unsecured_Notes_Indenture.pdf", [""], "indenture"),
        (
            "ALSN-2025-11-24-Senior-Notes-Indenture-EX4.1.htm.jsonl",
            [
                (
                    "Visible text of ALSN-2025-11-24-Senior-Notes-Indenture-EX4.1.htm, "
                    "sha256 0000.\n"
                    "Exhibit 4.1\nExecution Version\nALLISON TRANSMISSION, INC.\nas Issuer\n"
                    "INDENTURE\nDated as of November 21, 2025\n"
                    "WILMINGTON TRUST, NATIONAL ASSOCIATION,\nas Trustee\n"
                    "TABLE OF CONTENTS\nPage\nARTICLE I\nSECTION 4.04.\n"
                    "Compliance Certificate; Statement by Officers as to Default"
                )
            ],
            "indenture",
        ),
    ],
)
def test_conformed_credit_agreements_and_senior_notes_indentures(
    name: str, pages: list[str], expected_kind: str
) -> None:
    assert guess_kind(name, pages).kind == expected_kind


def test_alsn_indenture_cover_preserves_executed_mark_despite_toc() -> None:
    page = (
        "Exhibit 4.1\nExecution Version\nALLISON TRANSMISSION, INC.\nas Issuer\n"
        "INDENTURE\nDated as of November 21, 2025\nTABLE OF CONTENTS\n"
        "Compliance Certificate; Statement by Officers as to Default"
    )
    guess = guess_kind("ALSN-2025-11-24-Senior-Notes-Indenture-EX4.1.htm.jsonl", [page])
    assert (guess.kind, guess.executed) == ("indenture", True)


def test_title_end_does_not_backtrack_on_long_spaces() -> None:
    long_title = "CONFORMED CREDIT AGREEMENT" + " " * 1000 + "X"
    started = time.perf_counter()
    match = LINE_PHRASES_BY_KIND["credit_agreement"].match(long_title.lower())
    by_name = guess_kind(f"{long_title}.pdf", [""])
    by_text = guess_kind("a.pdf", [long_title])
    elapsed = time.perf_counter() - started
    assert elapsed < 0.1
    assert match is None
    assert by_name.kind == "credit_agreement"
    assert by_text.kind == "unrecognised"
    assert guess_kind("CONFORMED   CREDIT   AGREEMENT.pdf", [""]).kind == "credit_agreement"
    repeated_tails = [
        "CONFORMED CREDIT AGREEMENT" + " (amended)" * 200 + " X",
        "CONFORMED CREDIT AGREEMENT" + " due 2033" * 200 + " X",
    ]
    tail_started = time.perf_counter()
    for text in repeated_tails:
        assert LINE_PHRASES_BY_KIND["credit_agreement"].match(text.lower()) is None
    assert time.perf_counter() - tail_started < 0.1


@pytest.mark.parametrize(
    ("pages", "expected_kind"),
    [
        (
            [
                (
                    "First lien credit agreement as amended through Amendment No. 6 "
                    "permits incremental debt."
                )
            ],
            "unrecognised",
        ),
        (
            ["Senior notes indenture due 2033 restricts dividends."],
            "unrecognised",
        ),
        (
            ["First lien credit agreement dated as of June 1, 2024 permits incremental debt."],
            "unrecognised",
        ),
        (
            ["Senior notes indenture due 2033, dated as of May 1, 2025"],
            "indenture",
        ),
        (
            ["AMENDMENT NO. 6 TO CREDIT AGREEMENT", "EXHIBIT A\nFORM OF\nAMENDED CREDIT AGREEMENT"],
            "amendment",
        ),
        (
            [
                "AMENDMENT NO. 6 TO CREDIT AGREEMENT",
                "EXHIBIT A\nCONFORMED CREDIT AGREEMENT\n(REDLINE)",
            ],
            "amendment",
        ),
        (
            [
                "AMENDMENT NO. 6 TO CREDIT AGREEMENT",
                "EXHIBIT A\n(BLACKLINE)\nCONFORMED CREDIT AGREEMENT",
            ],
            "amendment",
        ),
    ],
)
def test_prose_tails_and_non_primary_exhibits_stay_unpromoted(
    pages: list[str], expected_kind: str
) -> None:
    assert guess_kind("a.pdf", pages).kind == expected_kind


def test_pure_amendment_with_execution_version_exhibit_prose_stays_amendment() -> None:
    """M-2(a) causal test: EXECUTION VERSION + prose about Credit Agreement must not promote."""
    pages = [
        "AMENDMENT NO. 5 TO CREDIT AGREEMENT\nSection 1. Definitions.",
        (
            "EXHIBIT A\nEXECUTION VERSION\n"
            "The Credit Agreement is hereby amended by deleting Section 7.01 in its entirety."
        ),
    ]
    assert guess_kind("a.pdf", pages).kind == "amendment"

    # Prose under an explicit CONFORMED COPY marker also never promotes without a standalone title.
    conformed_prose_pages = [
        "AMENDMENT NO. 5 TO CREDIT AGREEMENT\nSection 1. Definitions.",
        (
            "EXHIBIT A\nCONFORMED COPY\n"
            "The Credit Agreement is hereby amended by deleting Section 7.01 in its entirety."
        ),
    ]
    assert guess_kind("a.pdf", conformed_prose_pages).kind == "amendment"

    # Generic EXECUTION VERSION without conformed/amended title skips conformed promotion.
    exec_only_pages = [
        "AMENDMENT NO. 5 TO CREDIT AGREEMENT",
        "EXHIBIT A\nEXECUTION VERSION\nCREDIT AGREEMENT",
    ]
    assert guess_kind("a.pdf", exec_only_pages).kind == "amendment"

    # Explicit conformed markers with standalone Credit Agreement title DO promote.
    for marker in ("CONFORMED COPY", "MARKED CONFORMED"):
        conformed_pages = [
            "AMENDMENT NO. 5 TO CREDIT AGREEMENT",
            f"EXHIBIT A\n{marker}\nFIRST LIEN CREDIT AGREEMENT dated as of June 1, 2024",
        ]
        assert guess_kind("a.pdf", conformed_pages).kind == "credit_agreement"


def test_amendment_filename_with_amended_and_restated_base_stays_amendment() -> None:
    """M-2(b) causal test: bare 'Amended' + Amendment No. N in name classifies as amendment."""
    assert (
        guess_kind(
            "Issuer - Amended and Restated Credit Agreement - Amendment No. 5.pdf",
            [""],
        ).kind
        == "amendment"
    )
    assert (
        guess_kind(
            "Amended and Restated Credit Agreement - Amendment No. 5.pdf",
            ["Signature Page Follows"],
        ).kind
        == "amendment"
    )
    # Real conformed agreements with explicit conformed markers still classify as credit_agreement.
    for name in (
        "Conformed Credit Agreement through Amendment No. 5.pdf",
        "Credit Agreement (as amended through Amendment No. 3).pdf",
        "Issuer - Credit Agreement (as amended through Amendment No. 5).pdf",
    ):
        assert guess_kind(name, [""]).kind == "credit_agreement"

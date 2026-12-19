"""BACKEND-Q-013: a page range that runs backwards is a gap, not a page lookup."""

from __future__ import annotations

from deploy_workflow import credit_os_chips as chips

BACKWARDS = "runs backwards"


def test_reversed_page_range_in_text_is_a_gap_saying_so():
    (loc,) = chips.parse_locators("report.pdf, page 9-3", ["report.pdf"])
    assert loc["kind"] == "gap"
    assert BACKWARDS in (loc["note"] or "")
    assert BACKWARDS in (loc["label"] or "")


def test_forward_page_range_is_unchanged():
    (loc,) = chips.parse_locators("report.pdf, page 3-9", ["report.pdf"])
    assert (loc["kind"], loc["source"], loc["page"], loc["page_end"]) == (
        "issuer_page",
        "report.pdf",
        3,
        9,
    )


def test_reversed_basis_range_is_a_gap_saying_so():
    files = {"report.pdf": "report.pdf"}
    locs = chips.basis_locators("Basis: report.pdf, pages 2, 9-3.", files)
    assert [loc["kind"] for loc in locs] == ["issuer_page", "gap"]
    assert BACKWARDS in (locs[1]["note"] or "")

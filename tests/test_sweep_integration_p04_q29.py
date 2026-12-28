"""P04 Q29: a tab-separated register or terms row is refused, never dropped silently.

Answer key: P04 probe q3-hostile-cp2h-last-row-dropped (the row must not vanish from the register
or the trigger list); the coordinator override permits refusing the source instead of reading the
tab as a field separator. A well-formed source reads as before.
"""

import pytest

from deploy_workflow.owners import cp2h as h

R, S, T = h.REGISTER_HEADER, h.SCALE_HEADER, h.TERMS_HEADER
PUB = "Published January 5, 2025.\n"
REG = "Alder Ratings  Senior  A  Stable  2025-01-01"
SCALE = "1  A  A\n2  BBB  BBB"
TERMS = "Alder Ratings  Downgrade  Total debt to EBITDA  Above  5.00x"
TAB_REG = "Brook Credit\tSenior\tBBB\tStable\t2025-01-01"
TAB_TERMS = "Alder Ratings\tUpgrade\tTotal debt to EBITDA\tBelow\t3.00x"
SPACED_REG = "Brook Credit  Senior  BBB  Stable  2025-01-01"
SPACED_TERMS = "Alder Ratings  Upgrade  Total debt to EBITDA  Below  3.00x"


def _pages(reg: str, terms: str) -> list[str]:
    return [PUB + R + "\n" + reg, S + "\n" + SCALE, PUB + T + "\n" + terms]


@pytest.mark.parametrize(
    ("reg", "terms"),
    [
        (REG + "\n" + TAB_REG, TERMS),
        (REG, TERMS + "\n" + TAB_TERMS),
        (TAB_REG, TERMS),
    ],
)
def test_tab_separated_row_is_refused(reg: str, terms: str) -> None:
    with pytest.raises(h.SourceIssue):
        h.parse_ratings(_pages(reg, terms))


def test_well_formed_source_reads_as_before() -> None:
    src = h.parse_ratings(_pages(REG + "\n" + SPACED_REG, TERMS + "\n" + SPACED_TERMS))
    assert [r.agency for r in src.register] == ["Alder Ratings", "Brook Credit"]
    assert [t.direction for t in src.triggers] == ["Downgrade", "Upgrade"]


def test_trailing_prose_line_still_ends_the_block() -> None:
    src = h.parse_ratings(_pages(REG + "\nSource: agency sites", TERMS))
    assert [r.agency for r in src.register] == ["Alder Ratings"]


@pytest.mark.parametrize(
    ("reg", "terms"),
    [
        (REG + "\n\n" + TAB_REG, TERMS),
        (REG + "\nNote: rated pairs\n" + TAB_REG, TERMS),
        (REG, TERMS + "\n\n" + TAB_TERMS),
        (REG + "\n" + TAB_REG + "   ", TERMS),
    ],
)
def test_tab_row_after_a_blank_or_prose_line_is_refused(reg: str, terms: str) -> None:
    # q29_block_matrix: the block ended before the tab row, which was dropped silently
    with pytest.raises(h.SourceIssue):
        h.parse_ratings(_pages(reg, terms))


@pytest.mark.parametrize("tail", ["\n\t", "\n\t\n", "\n \t "])
def test_tab_without_two_fields_after_a_block_loses_no_row(tail: str) -> None:
    src = h.parse_ratings(_pages(REG + tail, TERMS))
    assert [r.agency for r in src.register] == ["Alder Ratings"]
    src = h.parse_ratings(_pages(REG, TERMS + tail))
    assert [t.direction for t in src.triggers] == ["Downgrade"]


@pytest.mark.parametrize(
    "tail",
    [
        "\nBrook Credit Senior BBB Stable 2025-01-01\t",
        "\n\tBrook Credit Senior BBB Stable 2025-01-01",
        "\nSource: agency sites\t",  # round 2: refused as at the parent
    ],
)
def test_ending_line_holding_a_tab_and_text_is_refused_as_before(tail: str) -> None:
    # q29_refused_before_now_dropped: a source refused at the parent never parses with a row lost
    with pytest.raises(h.SourceIssue):
        h.parse_ratings(_pages(REG + tail, TERMS))
    with pytest.raises(h.SourceIssue):
        h.parse_ratings(_pages(REG, TERMS + tail))

"""V5-Q04: a money row whose last cell carries a trailing sign, footnote or currency mark, or a
spaced negative `( 567 )`, is listed in `omitted` as printed, never dropped and never parsed.

Answer key: V5 probes q1host-suffixed-last-cell-lost and q1host-spaced-paren-lost (each row is
returned or listed) and the module docstring (missing content stays an explicit gap).
Well-formed output is pinned unchanged.
"""

import pytest

from deploy_vii.statement_extract import extract_statement_lines


@pytest.mark.parametrize(
    "last", ["1,234-", "1,234*", "(1,234)*", "1,234†", "1,234 €", "( 567 )", "1,234−"]
)
def test_marked_last_cell_is_listed_not_parsed(last: str) -> None:
    text = f"Total assets  2,000  {last}"
    table = extract_statement_lines(text, "p1")
    assert table.lines == ()
    assert [o.text for o in table.omitted] == [text]
    assert table.omitted[0].line_no == 1


@pytest.mark.parametrize(
    "text",
    ["Section 3", "Senior notes due 2031", "Net revenues", "see note (a)"],
)
def test_prose_is_not_a_candidate_beyond_the_old_rule(text: str) -> None:
    table = extract_statement_lines(text, "p1")
    old = text in {"Section 3", "Senior notes due 2031"}
    assert (len(table.omitted) == 1) is old
    assert table.lines == ()


def test_well_formed_page_is_unchanged() -> None:
    text = (
        "Statement  2025  2024\n"
        "Net revenues  1,234  (567)\n"
        "Net loss  $ 1,234  (567 )\n"
        "Senior notes due 2031\n"
        "See note 3\n"
        "Total  2,000  1,000"
    )
    table = extract_statement_lines(text, "p1")
    assert [(line.label, line.raw_values) for line in table.lines] == [
        ("Statement", ("2025", "2024")),
        ("Net revenues", ("1,234", "(567)")),
        ("Total", ("2,000", "1,000")),
    ]
    assert [(o.line_no, o.text) for o in table.omitted] == [
        (3, "Net loss  $ 1,234  (567 )"),
        (4, "Senior notes due 2031"),
        (5, "See note 3"),
    ]

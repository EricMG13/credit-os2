"""P04 Q27: CP-8 refuses "(2.10x)" the way it refuses "(2.10)x" (a bracketed multiple is not read
as the positive figure).

Answer key: P04 probe q3-hostile-cp8-paren-multiple (the two spellings must agree). Well-formed
quotes are pinned as accepted.
"""

import pytest

from deploy_workflow.owners import cp8


def _accepted(metric: str, value: str, quote: str) -> bool:
    n = cp8._norm(quote)
    return (
        cp8._token_once(value, n)
        and cp8._on_page(value, quote, quote)
        and cp8._labelled(metric, value, n)
    )


@pytest.mark.parametrize(
    "quote",
    [
        "interest cover (2.10)x",
        "interest cover (2.10x)",
        "interest cover ( 2.10x)",
        "interest cover (2.10x )",
        "interest cover ( 2.10 )x",
    ],
)
def test_bracketed_multiple_is_refused(quote: str) -> None:
    assert not _accepted("interest_cover", "2.10", quote)


@pytest.mark.parametrize(
    "quote",
    [
        "interest cover 2.10x",
        "interest cover of 2.10x (down from 2.30x)",
        "interest cover was 2.10x.",
    ],
)
def test_plain_multiple_is_still_accepted(quote: str) -> None:
    assert _accepted("interest_cover", "2.10", quote)


@pytest.mark.parametrize(
    ("metric", "value", "quote"),
    [
        ("interest_cover", "2.10", "interest cover (2.10x) against a minimum of 2.10x"),
        ("interest_cover", "2.10", "interest cover fell to (2.10x) from 2.10x"),
        ("total_leverage", "4.20", "total leverage (2.10x); covenant level 4.20x"),
        ("total_leverage", "4.20", "total leverage (4.20x)"),
    ],
)
def test_bracketed_multiple_is_not_the_labelled_figure(metric: str, value: str, quote: str) -> None:
    # q27_twin_figure_bypass: the label binds "(N x)", not "Nx", whatever follows
    assert not _accepted(metric, value, quote)


@pytest.mark.parametrize(
    ("metric", "value", "quote"),
    [
        ("interest_cover", "3.29", "interest cover 3.2927 (3.29x)"),
        ("interest_cover", "3.03", "FFO interest cover 3.0268 (3.03x)"),
        ("interest_cover", "2.10", "interest cover 2.10x (2.10x)"),
        ("interest_cover", "3.29", "interest cover 3.2927 ( 3.29x )"),
    ],
)
def test_note_form_after_a_figure_is_accepted(metric: str, value: str, quote: str) -> None:
    # Reader ruling 2026-11-11 Amendment item 2: a bracket carrying x directly after a figure
    # is a positive note
    assert _accepted(metric, value, quote)


@pytest.mark.parametrize(
    ("metric", "value", "quote"),
    [
        ("interest_cover", "2.10", "interest cover at June 30, 2025 (2.10x)"),
        ("total_leverage", "4.20", "total leverage as of June 30, 2025 (4.20x)"),
        ("interest_cover", "2.10", "interest cover for 2025 (2.10x) at June 30, 2025"),
        ("interest_cover", "2.10", "interest cover FY2024 (2.10x)"),
        ("interest_cover", "2.10", "interest cover in Q3 (2.10x)"),
        ("interest_cover", "2.10", "interest cover in Year 2 (2.10x)"),
        ("interest_cover", "2.10", "interest cover, see Note 4 (2.10x)"),
        ("interest_cover", "2.10", "interest cover on page 12 (2.10x)"),
        ("interest_cover", "2.10", "interest cover 45 (2.10x)"),
        ("interest_cover", "2.10", "interest cover Sep-24 (2.10x)"),
        ("interest_cover", "2.10", "interest cover 24/25 (2.10x)"),
        ("interest_cover", "2.10", "interest cover LTM 2025 (2.10x)"),
        ("interest_cover", "3.29", "interest cover (3.2927) (3.29x)"),
        ("interest_cover", "3.29", "interest cover (3.2927 (3.29x))"),
        ("interest_cover", "3.29", "interest cover ( 3.2927 (3.29x) )"),
        ("interest_cover", "2.10", "interest cover ((2.10x))"),
        ("interest_cover", "2.10", "interest cover (2.10x) (2.10x)"),
        ("interest_cover", "2.10", "interest cover (3.29x) (2.10x)"),
        ("total_leverage", "5.89", "total leverage 5.8905x (5.89x)"),
        ("interest_cover", "3.29", "interest cover -3.2927 (3.29x)"),
    ],
)
def test_bracket_after_a_label_or_date_is_not_a_note(metric: str, value: str, quote: str) -> None:
    # Reader ruling 2026-11-11 Amendment item 2: the bracket is a note only after a real amount
    assert not _accepted(metric, value, quote)


@pytest.mark.parametrize(
    "quote",
    [
        "interest cover 3.2927 (3.29x)",
        "interest cover 3.2927\t(3.29x)",
        "interest cover 3.2927  (3.29x)",
        "interest cover 3.2927(3.29x)",
        "interest cover 3.2927 ( 3.29x )",
        "interest cover 3.2927 (3.29x) (3.29x)",
    ],
)
def test_note_after_a_real_amount_is_accepted(quote: str) -> None:
    assert _accepted("interest_cover", "3.29", quote)


def test_note_after_a_large_unitless_figure_and_a_percentage_is_accepted() -> None:
    assert _accepted("interest_cover", "2.10", "interest cover 250 (2.10x)")
    assert _accepted("interest_cover", "2.10", "interest cover 51.6% (2.10x)")


def test_level_path_reads_a_dated_bracket_as_negative_not_a_second_occurrence() -> None:
    quote = "total leverage above 4.20x at June 30, 2025 (4.20x)"
    assert cp8._token_once("4.20", quote)
    assert cp8._on_page("4.20", quote, quote)


# Round 3: a note needs only spaces or tabs before the bracket in the RAW text (reader ruling
# 2026-11-11, Amendment item 2, condition 1); the reading turns a line break into one space.
# Answer key: prose_checks._figures, probe q27r2_line_break_observation.
_AT = "April 1, 2026"
_REFUSED = ["p: value_text 6.50 does not occur in the quote"]
_BREAK_RAW = [
    "interest cover 3.2927\n(3.29x)",
    "interest cover 3.2927\r\n(3.29x)",
    "interest cover 3.2927 \n (3.29x)",
    "interest cover 3.2927\x0c(3.29x)",
]
_BREAK_QUOTES = [*_BREAK_RAW, "interest cover 3.2927 (3.29x)"]


def _observation(quote: str, page: str) -> list[str]:
    from datetime import date

    ref = cp8.QuoteRef(source_id="update", locator="p1", quote=quote)
    obs = cp8.ObservationEntry(
        side="expected", metric="total_leverage", value_text="6.50", as_of_text=_AT, quote=ref
    )
    checker = object.__new__(cp8._Checker)
    checker.decision_date = date(2026, 3, 31)
    checker._observation_source = lambda path, o: []
    checker._page = lambda r: page
    return checker._observation("p", obs)


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        (f"Total leverage 6.5021\n(6.50x) as of {_AT}",) * 2,
        (
            f"Total leverage 6.5021 (6.50x) as of {_AT}",
            f"Total leverage 6.5021\n(6.50x) as of {_AT}",
        ),
        (
            f"Total leverage 6.5021 (6.50x) as of {_AT}",
            f"Total leverage 6.5021\r\n(6.50x) as of {_AT}",
        ),
        (
            f"Total leverage 6.5021 (6.50x) as of {_AT}",
            f"Net debt / EBITDA\nTotal leverage 6.5021\n  (6.50x) as of {_AT}\n",
        ),
    ],
)
def test_line_break_before_note_is_refused_end_to_end(quote: str, page: str) -> None:
    assert _observation(quote, page) == _REFUSED


def test_same_note_on_one_line_is_accepted_end_to_end() -> None:
    one = f"Total leverage 6.5021 (6.50x) as of {_AT}"
    assert _observation(one, one) == []


@pytest.mark.parametrize("q", _BREAK_RAW)
def test_on_page_and_labelled_refuse_raw_line_break_note(q: str) -> None:
    assert not cp8._on_page("3.29", q, q)
    assert not cp8._labelled("interest_cover", "3.29", q)
    assert not cp8._token_once("3.29", q)


def test_on_page_refuses_when_only_the_page_breaks_the_line() -> None:
    assert not cp8._on_page(
        "3.29", "interest cover 3.2927 (3.29x)", "interest cover 3.2927\n(3.29x)"
    )


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        ("interest cover 3.2927\t(3.29x)",) * 2,
        ("interest cover 3.2927 \t (3.29x)",) * 2,
        ("interest cover 3.2927 (3.29x)", "interest cover 3.2927  \t(3.29x)"),
        ("interest cover 3.2927 (\n3.29x)",) * 2,
    ],
)
def test_space_or_tab_gap_note_stays_accepted(quote: str, page: str) -> None:
    assert cp8._token_once("3.29", quote) is True
    assert cp8._on_page("3.29", quote, page) is True
    assert cp8._labelled("interest_cover", "3.29", quote) is True


@pytest.mark.parametrize("raw", [*_BREAK_RAW, "a 1.5\n(2.00x) b", "x (2.10x) y"])
def test_notes_plain_keeps_the_reading_length(raw: str) -> None:
    from deploy_vii.quotes import normalise

    out = cp8._notes_plain(raw)
    assert len(out) == len(normalise(raw))
    if "(" in out:
        assert out == normalise(raw)

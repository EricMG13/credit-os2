"""Low batch item 10: a signed figure before a bracketed multiple is refused whatever the sign's
spelling: `-3.2927`, `- 3.2927`, `-$3.2927`, `-USD 3.2927` and `– 3.2927` before `(3.29x)` are not
a figure with a note. An unsigned figure before the bracket is still a note. Answer key: the
'fixer' rows of probe q27r2_wrong_sign_forms (scratchpad)."""

import pytest

from deploy_workflow.owners import cp8


def accepted(quote: str, value: str = "3.29") -> bool:
    """The acceptance chain of `cp8._observation_refusal` for a figure read from `quote`."""
    plain = cp8._norm(quote)
    return bool(
        cp8._FIGURE.match(value)
        and cp8._token_once(value, plain)
        and cp8._on_page(value, quote, quote)
        and cp8._labelled("interest_cover", value, plain)
    )


@pytest.mark.parametrize(
    "figure",
    ["-3.2927", "- 3.2927", "-$3.2927", "-USD 3.2927", "– 3.2927", "−3.2927", "− 3.2927"],
)
def test_a_signed_figure_before_the_bracket_is_refused(figure: str) -> None:
    assert not accepted(f"interest cover {figure} (3.29x)")


@pytest.mark.parametrize(
    "quote",
    [
        "interest cover 3.2927 (3.29x)",
        "interest cover $3.2927 (3.29x)",
        "interest cover USD 3.2927 (3.29x)",
        "interest cover | 3813 / 1158 | 3.2927 (3.29x) | FY2024",
        "interest cover 3.2927\t(3.29x)",
    ],
)
def test_an_unsigned_figure_before_the_bracket_is_still_a_note(quote: str) -> None:
    assert accepted(quote)

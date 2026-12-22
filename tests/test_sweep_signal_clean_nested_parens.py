"""A Source parenthesis holding its own parentheses leaves no stray ")" (SIGNAL-Q-011)."""

import pytest

from react_frontend import signal_companions as sc


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Leverage 4.2x (Source: Annual report (p.12)) held at 5.1x", "Leverage 4.2x held at 5.1x"),
        ("Leverage 4.2x (Source: a (b (c)) d) held at 5.1x", "Leverage 4.2x held at 5.1x"),
        (
            "Cash EUR 5.5m (sources: a.md); revolver EUR 2m undrawn",
            "Cash EUR 5.5m; revolver EUR 2m undrawn",
        ),
        ("Leverage 4.2x (Source: open", "Leverage 4.2x"),
        (
            "Leverage 4.2x (Source: open\nNext line (with note).",
            "Leverage 4.2x\nNext line (with note).",
        ),
        (
            "Leverage 4.2x (Source: Q3 deck (p. 4), Management call",
            "Leverage 4.2x",
        ),
        (
            (
                "Leverage 4.2x (Source: Q3 deck (draft; see note. "
                "Leverage improved (before refinancing)."
            ),
            "Leverage 4.2x. Leverage improved (before refinancing).",
        ),
        (
            "(Source: Q3 deck (draft; see note. Leverage improved (before refinancing).",
            "Leverage improved (before refinancing).",
        ),
        ("Leverage 4.2x (Source: Acme Corp. Annual report (draft", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Acme Inc. Debt schedule", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: U.S. SEC filing", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: FRED St. Louis series", "Leverage 4.2x"),
        (
            "Leverage 4.2x (Source: Sec. IV, Ex. A, Art. 2, Ch. 3, Fig. 1",
            "Leverage 4.2x",
        ),
        (
            "Leverage 4.2x (Source: Q3 presentation\n(p. 12)) held at 5.1x",
            "Leverage 4.2x held at 5.1x",
        ),
        (
            "Leverage 4.2x (Source: Q3 report,\npage 12) held flat.",
            "Leverage 4.2x held flat.",
        ),
        (
            "Leverage 4.2x (Source: What happened? Leverage improved.",
            "Leverage 4.2x. Leverage improved.",
        ),
        (
            "Leverage 4.2x. (Source: See note. Leverage improved.",
            "Leverage 4.2x. Leverage improved.",
        ),
        (
            "Leverage 4.2x (Source: open\n\nNext paragraph (with note).",
            "Leverage 4.2x\n\nNext paragraph (with note).",
        ),
        (
            "Leverage 4.2x (Source: open\r\n\r\nNext paragraph (with note).",
            "Leverage 4.2x\r\n\r\nNext paragraph (with note).",
        ),
        (
            "Leverage 4.2x (Source: open\n \nNext paragraph (with note).",
            "Leverage 4.2x\n \nNext paragraph (with note).",
        ),
        (
            "Leverage 4.2x (Source: a. Note (with (Source: b) held.",
            "Leverage 4.2x. Note (with held.",
        ),
        ("Leverage 4.2x (Source: U.K. FCA report", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: U.S.A. Today", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: J.P. Morgan", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: e.g. Q3 deck", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Annex A. Revenue fell.", "Leverage 4.2x. Revenue fell."),
        ("Leverage 4.2x (Source: foo.a. Revenue fell.", "Leverage 4.2x. Revenue fell."),
        ("Leverage 4.2x (Source: Annual report, p. A2", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Q3 deck, p. IV", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Smith v. Jones", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Debt schedule c. USD 50m", "Leverage 4.2x"),
        ("Leverage 4.2x (Source: Annex V. Revenue fell.", "Leverage 4.2x. Revenue fell."),
        ("Leverage 4.2x (Source: foo.p. Revenue fell.", "Leverage 4.2x. Revenue fell."),
        ("Leverage 4.2x (Source: Annual report [p. A2", "Leverage 4.2x"),
    ],
)
def test_source_span_is_removed_whole(text: str, expected: str) -> None:
    assert sc._clean(text, None) == expected


def test_many_unclosed_source_spans_in_single_paragraph() -> None:
    text = " ".join(["(Source: a. B"] * 500)
    assert sc._clean(text, None) == ". ".join(["B"] * 500)

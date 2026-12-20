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
            "Leverage 4.2x (Source: Q3 deck (draft; see note. Leverage improved (before refinancing).",
            "Leverage 4.2x. Leverage improved (before refinancing).",
        ),
        (
            "(Source: Q3 deck (draft; see note. Leverage improved (before refinancing).",
            "Leverage improved (before refinancing).",
        ),
    ],
)
def test_source_span_is_removed_whole(text: str, expected: str) -> None:
    assert sc._clean(text, None) == expected

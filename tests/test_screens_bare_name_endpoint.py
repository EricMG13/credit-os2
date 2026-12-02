"""T15 review Low: a bare base name ("net leverage", "interest cover", the any-module path of
`_Reply.direction`) carries the endpoint rule like its typed id, as `ruleOfField` in
`web/src/pages/connected/directionRule.ts` does. Expected values are written from
`docs/superpowers/specs/2026-11-30-redo-redesign.md` section 1.9.2, not computed."""

from __future__ import annotations

from typing import Any

import pytest

from react_frontend import screens

GROUP = "FY/2024-Q4"
PRIOR = "FY/2023-Q4"


def _reply(field: str, before: str, now: str) -> dict[str, Any]:
    def fact(period: str, group: str, text: str) -> dict[str, Any]:
        return {
            "field": field, "issuer": "a", "run": "ra", "period": period, "row": None,
            "text": text, "at": float(text), "gap": False, "unit": "x", "group": group,
        }  # fmt: skip

    return {
        "facts": [fact("FY2023", PRIOR, before), fact("FY2024", GROUP, now)],
        "periodGroups": {
            "groups": [
                {"id": GROUP, "members": [{"issuer": "a", "period": "FY2024"}]},
                {"id": PRIOR, "members": [{"issuer": "a", "period": "FY2023"}]},
            ],
            "opens": GROUP,
        },
    }


@pytest.mark.parametrize(
    ("field", "before", "now", "expected"),
    [
        ("net leverage", "-0.50", "1.50", None),
        ("interest cover", "-0.70", "-0.20", None),
        ("net leverage", "3.00", "2.25", "better"),
        ("interest cover", "2.00", "3.00", "better"),
    ],
)
def test_bare_name_trend_word(field: str, before: str, now: str, expected: str | None) -> None:
    view = screens._Reply(_reply(field, before, now), GROUP)
    assert view.trend_word(field, "a", "YoY") == expected

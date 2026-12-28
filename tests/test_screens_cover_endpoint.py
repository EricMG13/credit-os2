"""T15 (C-D6): `trend_word` for the two cover fields. A negative endpoint gives no direction
(`None`), not a better or worse by the sign of the change; a zero change is still "no change"; a
zero endpoint is judged. Expected values are written from `docs/superpowers/specs/
2026-11-30-redo-redesign.md` section 1.9.2, not computed."""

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


TYPED = "cp-1/coverage-data/interest-cover"
MODULE = "cp-1/interest-cover/ebitda-cash-interest"


@pytest.mark.parametrize(
    ("field", "before", "now", "expected"),
    [
        (TYPED, "-0.70", "-0.20", None),
        (TYPED, "-0.50", "-1.00", None),
        (MODULE, "-0.50", "2.00", None),
        (MODULE, "2.00", "-0.50", None),
        (TYPED, "-1.00", "-1.00", "no change"),
        (TYPED, "0.00", "0.50", "better"),
        (MODULE, "2.0", "2.5", "better"),
    ],
)
def test_cover_trend_word(field: str, before: str, now: str, expected: str | None) -> None:
    view = screens._Reply(_reply(field, before, now), GROUP)
    assert view.trend_word(field, "a", "YoY") == expected

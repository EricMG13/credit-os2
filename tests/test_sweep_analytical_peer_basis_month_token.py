"""ANALYTICAL-Q-008: a bare month-length token (12m, 9m) is not a millions scale."""

import pytest

from deploy_vii.contracts import Citation
from deploy_workflow.research.peer_basis import scales
from deploy_workflow.research.peers import LocatedFigure, _basis_issues


def _issues(span: str) -> list[object]:
    cit = Citation(source_id="ev-1", source_sha256="a" * 64, locator="page:1", quote="450")
    fig = LocatedFigure(
        peer_id="p1",
        operand="ebitda",
        unit="millions",
        currency="USD",
        period_end="2024-12-31",
        citation=cit,
    )
    return list(_basis_issues("p1.ebitda", fig, span, []))


def test_month_token_span_refused_like_unscaled_span() -> None:
    with_token = _issues("LTM 12m EBITDA USD 450 as of December 31, 2024")
    without = _issues("LTM EBITDA USD 450 as of December 31, 2024")
    assert without
    assert with_token == without


@pytest.mark.parametrize(
    "text", ["LTM 12m EBITDA 450", "9m to Sept 2024 EBITDA 450", "FY24 12m", "6m 3m 18m 24m"]
)
def test_bare_month_token_states_no_scale(text: str) -> None:
    assert scales(text) == frozenset()


@pytest.mark.parametrize(
    ("text", "scale"),
    [
        ("USD 450m", "millions"),
        ("$450m", "millions"),
        ("EUR 12m", "millions"),
        ("$12m", "millions"),
        ("$ 12m", "millions"),
        ("£ 12m", "millions"),
        ("€ 24m", "millions"),
        ("US$ 12m", "millions"),
        ("USD$ 12m", "millions"),
        ("(USD) 12m", "millions"),
        ("USD: 12m", "millions"),
        ("USD, 12m", "millions"),
        ("USD  12m", "millions"),
        ("450m", "millions"),
        ("1,200m", "millions"),
        ("450 m", "millions"),
        ("450mn", "millions"),
        ("2bn", "billions"),
        ("500k", "thousands"),
        ("12m EBITDA USD 450m", "millions"),
    ],
)
def test_money_scales_still_read(text: str, scale: str) -> None:
    assert scales(text) == frozenset({scale})

"""D-MOD3-300 / T-MOD3-019-B80: the period token `12m` in a column header is not a scale."""

import pytest

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import cp2e

HEADER = "Estimated Cash Impact (EUR, next 12m)"


def test_a_12m_period_token_is_not_a_scale() -> None:
    assert (ms.scale_of("EUR m"), ms.scale_of("EUR 1,250m")) == ("m", "m")
    # SYNTHETIC CP-2E handoff of tests/test_method_scripts.py in EUR, its T2F.5 impact a bare
    # figure under a header that states a currency and a 12-month period but no scale.
    text = (
        cp2e(impact="5,000")
        .replace("USD", "EUR")
        .replace("| Estimated Cash Impact |", f"| {HEADER} |")
    )
    shock = next(o for o in ms.run("CP-2E", text) if o.figure == ms.method_scripts_cp2e.SHOCK)
    seen = (ms.scale_of(HEADER), shock.status, shock.stated, shock.unit, shock.recomputed)
    assert seen[:2] == (None, "not checked"), (seen, ms.issues("CP-2E", text))


@pytest.mark.parametrize(
    ("cell", "scale"),
    [
        ("Amount (EUR, LTM 12m)", None),
        ("Amount (EUR, 12m)", None),
        ("Amount (EUR, over the next 12 m)", None),
        ("Amount (EUR, 12m forward)", None),
        ("Amount (EUR m, next 12m)", "m"),
        ("Amount (EUR bn, next 12m)", "bn"),
        ("Amount (EUR thousands, 12m)", "k"),
        ("Forward 12m EBITDA (USD m)", "m"),
        # A million amount is still read, whatever its figure or the words after it.
        ("EUR 12m", "m"),
        ("€12m", "m"),
        ("EUR 12m forward", "m"),
        ("12m", "m"),
        ("USD 1,12m", "m"),
        ("LTM 450m", "m"),
        ("next EUR 12m", "m"),
        ("USD m, 2,000m", "m"),
    ],
)
def test_months_are_a_period_only_where_written_as_one(cell: str, scale: str | None) -> None:
    assert ms.scale_of(cell) == scale


def test_a_stated_scale_beside_a_period_is_still_compared() -> None:
    # Hand: unhedged 500 x 1.00% = 5; a header in USD m over 12 months still sends 50 back.
    header = "Estimated Cash Impact (USD m, next 12m)"
    for impact, status in (("5", "agreed"), ("50", "disagreed")):
        text = cp2e(impact=impact).replace("| Estimated Cash Impact |", f"| {header} |")
        shock = next(o for o in ms.run("CP-2E", text) if o.figure == ms.method_scripts_cp2e.SHOCK)
        assert shock.status == status, (shock.stated, shock.unit, shock.reason)

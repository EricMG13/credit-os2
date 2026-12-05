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


@pytest.mark.parametrize(
    ("cell", "scale"),
    [
        # a currency named apart from the count: the count is a period, whatever the words
        ("Estimated Cash Impact (EUR, over 12m)", None),
        ("Estimated Cash Impact (EUR, within 12m)", None),
        ("Estimated Cash Impact (EUR, in 12m)", None),
        ("Estimated Cash Impact over 12m (EUR)", None),
        ("Revenue 9M 2024 (EUR)", None),
        ("Impact during 6m (USD)", None),
        ("Estimated Cash Impact (EUR bn, over 12m)", "bn"),
        # after the comma that ends a unit
        ("EBITDA, 12m", None),
        # an amount: a currency against the count, or no currency named at all
        ("EURm", "m"),
        ("USD +12m ahead", "m"),
        ("EUR −12m forward", "m"),
        ("12m EUR", "m"),
        ("LTM 12m", "m"),
        ("12m LTM", "m"),
        ("LTM 18m", "m"),
    ],
)
def test_a_month_count_states_millions_only_as_an_amount(cell: str, scale: str | None) -> None:
    assert ms.scale_of(cell) == scale


@pytest.mark.parametrize(
    "header",
    [
        "Estimated Cash Impact (EUR, over 12m)",
        "Estimated Cash Impact (EUR, within 12m)",
        "Estimated Cash Impact (EUR, in 12m)",
        "Estimated Cash Impact over 12m (EUR)",
        # no currency in the header at all: a column header is never itself an amount
        "Estimated Cash Impact over 12m",
    ],
)
def test_a_period_header_supplies_no_scale_to_its_column(header: str) -> None:
    text = (
        cp2e(impact="EUR 5,000")
        .replace("USD", "EUR")
        .replace("| Estimated Cash Impact |", f"| {header} |")
    )
    shock = next(o for o in ms.run("CP-2E", text) if o.figure == ms.method_scripts_cp2e.SHOCK)
    assert shock.status == "not checked", (shock.stated, shock.unit, shock.recomputed)


@pytest.mark.parametrize("figure", [18, 450])
def test_an_amount_cell_keeps_its_own_scale_whatever_the_number(figure: int) -> None:
    tables = ms._loaded(ms.method_scripts_cp2e.RATE_FX).tables
    # `bare` does not strip a scale before a trailing word, so the cell is read to its unit only
    assert ms.scale_of(f"LTM {figure}m") == "m"
    read = ms.money(f"LTM {figure}m", "EBITDA (EUR bn)", tables)
    assert (read.value, read.unit) == (float(figure), "EUR m")

"""Facility FX binding validation and the converted amount (V5-F21).

Oracle: docs/rulings/2026-11-16-reporting-currency-from-sources.md. Synthetic book; expected
values are written by hand.
"""

from datetime import date
from decimal import Decimal

from deploy_vii.facility_fx import fx_conversion_issues, normalize_facilities
from deploy_vii.financial_contracts import Observation
from tests.test_facility_fx_undated import CITE, KNOWN, conflicting, dated_book, facility, quote


def rate(value: str) -> Observation:
    return Observation(observation_id="r", status="known", amount=Decimal(value), citations=(CITE,))


def with_quotes(*quotes, rows=(("fy", KNOWN),), kinds=None):
    b = dated_book(*rows, kinds=kinds or {"fy": "FY"})
    return b.model_copy(update={"facility_fx_conversions": tuple(quotes)})


def fy_quote(value: str = "2", **update):
    row = facility("fy", KNOWN)
    return quote(row, rate(value)).model_copy(update=update)


def test_a_valid_binding_is_accepted_and_converts_exactly():
    b = with_quotes(fy_quote("2"))
    assert fx_conversion_issues(b) == ()
    converted = next(n for n in normalize_facilities(b) if n.field == "carrying_value")
    assert converted.amount == Decimal(20)


def test_a_zero_rate_is_refused():
    assert any(
        "rate must be positive" in i for i in fx_conversion_issues(with_quotes(fy_quote("0")))
    )


def test_a_conversion_on_a_book_currency_facility_is_refused():
    row = facility("fy", KNOWN).model_copy(update={"currency": "USD"})
    q = quote(row, rate("2")).model_copy(update={"source_currency": "USD"})
    b = with_quotes(q).model_copy(update={"facilities": (row,)})
    assert any("currencies must match" in i for i in fx_conversion_issues(b))


def test_a_rate_date_other_than_the_period_end_is_refused():
    b = with_quotes(fy_quote(rate_date=date(2025, 12, 30)))
    assert any("rate date must equal" in i for i in fx_conversion_issues(b))


def test_a_stale_facility_hash_is_refused():
    b = with_quotes(fy_quote(facility_sha256="0" * 64))
    assert any("stale facility hash" in i for i in fx_conversion_issues(b))


def test_two_different_same_date_rates_for_one_facility_are_refused():
    rows = (("fy", KNOWN), ("fy-b", KNOWN))
    quotes = (
        quote(facility("fy", KNOWN), rate("2")),
        quote(facility("fy-b", KNOWN), rate("3")),
    )
    b = with_quotes(*quotes, rows=rows, kinds={"fy": "FY", "fy-b": "FY"})
    assert any("same-date facility rates disagree" in i for i in fx_conversion_issues(b))


def test_no_converted_amount_while_a_same_date_alias_conflicts():
    rows = (("fy", KNOWN), ("fy-b", conflicting()))
    b = with_quotes(
        quote(facility("fy", KNOWN), rate("2")),
        rows=rows,
        kinds={"fy": "FY", "fy-b": "FY"},
    )
    got = next(
        n for n in normalize_facilities(b) if n.period_id == "fy" and n.field == "carrying_value"
    )
    assert got.reason == "Same-date source amount is conflicting"
    assert got.amount is None

"""P03-R-009: parameters every caller passes carry no default."""

import inspect
from decimal import Decimal

import pytest

from deploy_workflow.owners import cp2a, cp2d, cp2e, cpl10
from deploy_workflow.owners.period_basis import DEFAULT_BASIS

REQUIRED = [
    (cp2a.offered_bases, "currency"),
    (cp2d._currency_gap, "base"),
    (cp2d._usd_principal, "base"),
    (cp2d._schedule, "base"),
    (cp2d._undrawn_term, "base"),
    (cp2d._wall, "base"),
    (cp2d.amount_text, "unit"),
    (cp2d.exact_amount_text, "unit"),
    (cp2d._facility_limitations, "base"),
    (cp2d._facility_cause, "base"),
    (cp2d.bind45, "basis"),
    (cp2d.bind46, "basis"),
    (cp2d.bind410, "basis"),
    (cp2d.fact_bindings, "basis"),
    (cp2d._usd_millions, "basis"),
    (cp2d._operand_of, "basis"),
    (cp2d._shape, "currency"),
    (cp2d._Claims.__init__, "unit"),
    (cp2e.validate_macro_fx, "periods"),
    (cp2e.validate_macro_fx, "currency"),
    (cpl10.bind_operands, "quarters"),
    (cpl10._topic_row, "currency"),
    (cpl10._comparison_issues, "quarters"),
]


@pytest.mark.parametrize(
    ("function", "name"), REQUIRED, ids=lambda v: getattr(v, "__qualname__", v)
)
def test_parameter_has_no_default(function: object, name: str) -> None:
    parameter = inspect.signature(function).parameters[name]  # type: ignore[arg-type]
    assert parameter.default is inspect.Parameter.empty


def test_spelling_with_the_run_unit_is_unchanged() -> None:
    unit = DEFAULT_BASIS.money_unit
    assert unit == "US$ m"
    assert cp2d.amount_text(Decimal("-1234.5"), unit) == "(1,235) US$ m"
    assert cp2d.exact_amount_text(Decimal("-1.2500"), unit) == "(1.25) US$ m"


def test_bindings_follow_the_basis() -> None:
    b = DEFAULT_BASIS
    assert cp2d.bind45("X", b).period == b.t45_period
    assert cp2d.bind410("m", b).label == f"{b.ltm_column} · m"

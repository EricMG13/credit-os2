"""Track 30C acceptance against the frozen EX-30C-01 and EX-30C-02 examples."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from functools import partial
from time import perf_counter_ns
from typing import cast

import pytest

from deploy_workflow.iq import calc_table, gates, holds, signal_carry
from deploy_workflow.iq.calculator_qualification import (
    BoundedCalculationResult,
    BoundedCalculatorAuthority,
    BoundedCalculatorPolicy,
    CalculatorInputError,
    CalculatorUnavailableError,
    QualificationReport,
    execute_bounded_calculation,
    is_eligible,
    qualify_bounded_calculator,
    verify_qualification_report,
)

type _Value = Decimal | int | str
type _Rows = Sequence[Sequence[_Value]]

_ARITHMETIC = (
    ("sum", [["12.34", "56.78"], ["0.88", "30.00"]], "100.00", None),
    ("diff", [["125.50", "80.25"]], "45.25", None),
    ("ratio", [["420", "100"]], "4.2", None),
    ("cagr", [["100", "121"]], "0.1", "0.5"),
    ("pct_change", [["200", "250"]], "25", None),
    ("median", [["3.8"], ["4.2"], ["4.5"], ["5.1"]], "4.35", None),
    ("weighted_avg", [["4.0", "100"], ["5.5", "300"]], "5.125", None),
    ("spread_per_turn", [["360", "4.5"]], "80", None),
    ("ltm", [["25.5"], ["26.25"], ["24.75"], ["28.5"]], "105.00", None),
    ("ebitda_bridge", [["100"], ["12.5"], ["-4.25"], ["6.75"]], "115.00", None),
)
_CLOSED_SURFACES = dict.fromkeys(
    ("sandbox", "web_search", "outside_mcp", "run_code", "SG3_WITNESSED"), False
)


@pytest.fixture(scope="module")
def qualification() -> QualificationReport:
    report = qualify_bounded_calculator()
    assert report.passed
    return report


@pytest.fixture
def calculate(qualification: QualificationReport) -> partial[BoundedCalculationResult]:
    authority = BoundedCalculatorAuthority()
    return partial(
        execute_bounded_calculation,
        authority=authority,
        policy=authority.enable(qualification),
        qualification=qualification,
    )


def test_qualification_is_deterministic_and_verifies_within_budget() -> None:
    started = perf_counter_ns()
    report = qualify_bounded_calculator()
    assert perf_counter_ns() - started < 500_000_000
    assert report.passed is True
    assert report.checks and all(check.passed is True for check in report.checks)
    assert report.operations == tuple(case[0] for case in _ARITHMETIC)
    assert report.closed_surfaces == _CLOSED_SURFACES
    assert calc_table.MAX_OPS == 10_000
    assert calc_table.MAX_CAGR_EXPONENT == Decimal(100)
    assert len(report.digest) == 64
    assert report == qualify_bounded_calculator()

    started = perf_counter_ns()
    assert verify_qualification_report(report)
    assert perf_counter_ns() - started < 500_000_000


@pytest.mark.parametrize(
    ("operation", "rows", "expected", "exponent"),
    [
        *(pytest.param(*case, id=case[0]) for case in _ARITHMETIC),
        pytest.param("sum", [("9" * 38,)], "9" * 38, None, id="digits-38"),
        pytest.param("sum", [(1,)] * 500, "500", None, id="rows-500"),
        pytest.param("sum", [(1,) * 50], "50", None, id="cols-50"),
        pytest.param("sum", [(1,) * 50] * 200, "10000", None, id="ops-10000"),
        pytest.param("sum", [("0" * 127 + "1",)], "1", None, id="literal-128"),
        pytest.param("sum", [("1E+999",)], "1E+999", None, id="exponent-999"),
        pytest.param("cagr", [[1, 1]], "0", "100", id="cagr-exponent-100"),
    ],
)
def test_frozen_arithmetic_and_accepted_limits(
    operation: str,
    rows: _Rows,
    expected: str,
    exponent: str | None,
    calculate: partial[BoundedCalculationResult],
) -> None:
    result = calculate(operation, rows, cagr_exponent=exponent)
    assert result.operation == operation
    assert isinstance(result.value, Decimal)
    assert result.value == Decimal(expected)
    assert result.display == str(result.value)


@pytest.mark.parametrize(
    ("operation", "rows", "exponent", "reason"),
    [
        ("ratio", [[10, 0]], None, "undefined"),
        ("pct_change", [[0, 10]], None, "undefined"),
        ("spread_per_turn", [[250, 0]], None, "undefined"),
        ("weighted_avg", [[10, 0], [20, 0]], None, "undefined"),
        ("cagr", [[0, 10]], "0.5", "positive starting value"),
        ("cagr", [[1, 1]], "100.01", "CAGR exponent exceeds"),
        ("cagr", [[1, 1]], "-100.01", "CAGR exponent exceeds"),
    ],
)
def test_denominator_and_cagr_refusals(
    operation: str,
    rows: _Rows,
    exponent: str | None,
    reason: str,
    calculate: partial[BoundedCalculationResult],
) -> None:
    with pytest.raises(CalculatorInputError, match=reason):
        calculate(operation, rows, cagr_exponent=exponent)


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([("9" * 39,)], "digit limit"),
        ([(1,)] * 501, "row limit"),
        ([(1,) * 51], "column limit"),
        pytest.param([(1,) * 41] * 244, "operation limit", id="ops-10004"),
        pytest.param([(1,) * 50] * 201, "operation limit", id="ops-10050"),
        pytest.param([(1,) * 137] * 73, "column limit", id="wide-10001"),
        ([("0" * 128 + "1",)], "bounded decimal value"),
        ([("1E+1000",)], "exponent limit"),
        ([[True]], "bounded decimal value"),
        ([[1.0]], "bounded decimal value"),
        ([[Decimal("NaN")]], "finite"),
        ([[Decimal("Infinity")]], "finite"),
        ([[Decimal("-Infinity")]], "finite"),
        ([[1], [1, 2]], "rectangular"),
    ],
)
def test_rejected_sum_limits(
    rows: object, reason: str, calculate: partial[BoundedCalculationResult]
) -> None:
    with pytest.raises(CalculatorInputError, match=reason):
        calculate("sum", cast(_Rows, rows))


@pytest.mark.parametrize(
    "operation", ("exec", "eval", "run_code", "__import__", "shell", "signal_fetch", "web_search")
)
def test_refuses_unregistered_operations(
    operation: str, calculate: partial[BoundedCalculationResult]
) -> None:
    with pytest.raises(CalculatorInputError, match="Unknown calculation operation"):
        calculate(operation, [[1]])


def _assert_unavailable(
    authority: BoundedCalculatorAuthority,
    policy: BoundedCalculatorPolicy | None,
    qualification: QualificationReport | None,
) -> None:
    assert is_eligible(authority, policy, qualification=qualification) is False
    with pytest.raises(CalculatorUnavailableError):
        execute_bounded_calculation(
            "sum", [[1]], authority=authority, policy=policy, qualification=qualification
        )


def test_withdrawal_invalidates_retained_policy_across_reenablement(
    qualification: QualificationReport,
) -> None:
    authority = BoundedCalculatorAuthority()
    assert (authority.enabled, authority.withdrawn, authority.epoch) == (False, False, 0)
    assert authority.qualification_digest is None
    _assert_unavailable(authority, None, qualification)

    policy = authority.enable(qualification)
    assert (authority.enabled, authority.withdrawn, authority.epoch) == (True, False, 1)
    assert (policy.authority_id, policy.epoch) == (authority.authority_id, 1)
    assert policy.qualification_digest == authority.qualification_digest == qualification.digest
    _assert_unavailable(authority, None, qualification)
    result = execute_bounded_calculation(
        "sum", [[1]], authority=authority, policy=policy, qualification=qualification
    )
    assert result.value == Decimal(1)
    assert result.qualification_digest == qualification.digest
    for target, field, replacement in ((result, "value", Decimal(2)), (policy, "epoch", 2)):
        with pytest.raises(FrozenInstanceError):
            setattr(target, field, replacement)

    authority.withdraw()
    assert (authority.enabled, authority.withdrawn, authority.epoch) == (False, True, 2)
    _assert_unavailable(authority, policy, qualification)

    renewed = authority.enable(qualification)
    assert (authority.enabled, authority.withdrawn, renewed.epoch) == (True, False, 3)
    assert is_eligible(authority, renewed, qualification=qualification)
    result = execute_bounded_calculation(
        "sum", [[1]], authority=authority, policy=renewed, qualification=qualification
    )
    assert result.display == "1"
    _assert_unavailable(authority, policy, qualification)


def test_qualification_tampering_is_refused(qualification: QualificationReport) -> None:
    authority = BoundedCalculatorAuthority()
    policy = authority.enable(qualification)
    for invalid in (
        None,
        QualificationReport(passed=True, digest="forged"),
        replace(qualification, passed=False),
        replace(qualification, digest="wrong"),
        replace(qualification, checks=qualification.checks[:-1]),
        replace(qualification, operations=qualification.operations[:-1]),
        replace(qualification, closed_surfaces={**qualification.closed_surfaces, "sandbox": True}),
    ):
        assert verify_qualification_report(invalid) is False
        with pytest.raises(CalculatorUnavailableError):
            authority.enable(invalid)
        _assert_unavailable(authority, policy, invalid)
        assert is_eligible(authority, policy, qualification=qualification)


def test_policy_is_bound_to_its_authority_and_digest(qualification: QualificationReport) -> None:
    authority = BoundedCalculatorAuthority()
    own = authority.enable(qualification)
    foreign = BoundedCalculatorAuthority().enable(qualification)
    assert own.epoch == foreign.epoch
    assert own.authority_id != foreign.authority_id
    _assert_unavailable(authority, foreign, qualification)
    _assert_unavailable(authority, replace(own, qualification_digest="wrong"), qualification)
    _assert_unavailable(authority, replace(own, epoch=True), qualification)


def test_live_qualification_refuses_open_gates_and_keeps_luna_only(
    monkeypatch: pytest.MonkeyPatch, qualification: QualificationReport
) -> None:
    authority = BoundedCalculatorAuthority()
    policy = authority.enable(qualification)
    assert gates.PARTS == ("fork", "sandbox", "web_search", "outside_mcp")
    assert gates.ON == frozenset()
    assert gates.PART_TOOLS["sandbox"] == frozenset({"run_code", "calculate_table"})
    assert all(gates.enabled(part) is False for part in ("sandbox", "web_search", "outside_mcp"))
    assert gates.registrable("run_code") is signal_carry.SG3_WITNESSED is False
    assert holds.DEFAULT_MODEL == "copilot-luna-xhigh"
    assert holds.ALLOWED_IQ_MODELS == ("copilot-luna-xhigh",)

    monkeypatch.setattr(gates, "ON", frozenset({"sandbox"}))
    assert verify_qualification_report(qualification) is False
    _assert_unavailable(authority, policy, qualification)

"""Qualify and authorize the offline IQ calculator without enabling any IQ tools."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from threading import RLock
from types import MappingProxyType
from typing import TypedDict, Unpack, cast
from uuid import uuid4

from deploy_workflow.iq import calc_table, gates, signal_carry

type _Value = Decimal | int | str
type _Rows = Sequence[Sequence[_Value]]


class CalculatorUnavailableError(RuntimeError):
    """The calculator has no current qualified authorization."""


class CalculatorInputError(ValueError):
    """The operation or its inputs are outside the calculator contract."""


@dataclass(frozen=True)
class QualificationCheck:
    name: str
    passed: bool


@dataclass(frozen=True)
class QualificationReport:
    passed: bool
    digest: str
    checks: tuple[QualificationCheck, ...] = ()
    operations: tuple[str, ...] = ()
    closed_surfaces: Mapping[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "closed_surfaces", MappingProxyType(dict(self.closed_surfaces)))


@dataclass(frozen=True)
class BoundedCalculatorPolicy:
    authority_id: str
    epoch: int
    qualification_digest: str


@dataclass(frozen=True)
class BoundedCalculationResult:
    operation: str
    value: Decimal
    display: str
    qualification_digest: str


@dataclass(frozen=True)
class _Probe:
    name: str
    operation: str
    rows: _Rows
    expected: Decimal | str
    exponent: _Value | None = None

    def run(self) -> QualificationCheck:
        try:
            value = calc_table.calculate_table(
                self.operation, self.rows, cagr_exponent=self.exponent
            )
        except ValueError as error:
            passed = isinstance(self.expected, str) and self.expected in str(error)
        else:
            passed = (
                isinstance(self.expected, Decimal)
                and isinstance(value, Decimal)
                and value.is_finite()
                and value == self.expected
            )
        return QualificationCheck(self.name, passed)


# EX-30C-01 fixes the operands and expected values independently of calculate_table.
_ARITHMETIC_PROBES = (
    _Probe("sum", "sum", (("12.34", "56.78"), ("0.88", "30.00")), Decimal("100.00")),
    _Probe("diff", "diff", (("125.50", "80.25"),), Decimal("45.25")),
    _Probe("ratio", "ratio", (("420", "100"),), Decimal("4.2")),
    _Probe("cagr", "cagr", (("100", "121"),), Decimal("0.1"), "0.5"),
    _Probe("pct_change", "pct_change", (("200", "250"),), Decimal(25)),
    _Probe("median", "median", (("3.8",), ("4.2",), ("4.5",), ("5.1",)), Decimal("4.35")),
    _Probe("weighted_avg", "weighted_avg", (("4.0", "100"), ("5.5", "300")), Decimal("5.125")),
    _Probe("spread_per_turn", "spread_per_turn", (("360", "4.5"),), Decimal(80)),
    _Probe("ltm", "ltm", (("25.5",), ("26.25",), ("24.75",), ("28.5",)), Decimal("105.00")),
    _Probe(
        "ebitda_bridge",
        "ebitda_bridge",
        (("100",), ("12.5",), ("-4.25",), ("6.75",)),
        Decimal("115.00"),
    ),
)
_OPERATIONS = tuple(probe.operation for probe in _ARITHMETIC_PROBES)
_UNDEFINED = "Calculation is undefined"
_BOUNDED_DECIMAL = "bounded decimal value"
_UNKNOWN_OPS = ("exec", "eval", "run_code", "__import__", "shell", "signal_fetch", "web_search")
_GATED_PARTS = ("sandbox", "web_search", "outside_mcp")
_REFUSAL_PROBES = (
    _Probe("ratio-zero", "ratio", ((10, 0),), _UNDEFINED),
    _Probe("pct_change-zero", "pct_change", ((0, 10),), _UNDEFINED),
    _Probe("spread_per_turn-zero", "spread_per_turn", ((250, 0),), _UNDEFINED),
    _Probe("weighted_avg-zero", "weighted_avg", ((10, 0), (20, 0)), _UNDEFINED),
    _Probe("cagr-zero", "cagr", ((0, 10),), "positive starting value", "0.5"),
    _Probe("bool", "sum", ((True,),), _BOUNDED_DECIMAL),
    _Probe("float", "sum", cast(_Rows, ((1.0,),)), _BOUNDED_DECIMAL),
    _Probe("nan", "sum", ((Decimal("NaN"),),), "finite"),
    _Probe("infinity", "sum", ((Decimal("Infinity"),),), "finite"),
    *(
        _Probe(f"unknown-{name}", name, ((1,),), "Unknown calculation operation")
        for name in _UNKNOWN_OPS
    ),
)
_BOUNDARY_PROBES = (
    _Probe("digits-38", "sum", (("9" * 38,),), Decimal("9" * 38)),
    _Probe("digits-39", "sum", (("9" * 39,),), "digit limit"),
    _Probe("rows-500", "sum", ((1,),) * 500, Decimal(500)),
    _Probe("rows-501", "sum", ((1,),) * 501, "row limit"),
    _Probe("cols-50", "sum", ((1,) * 50,), Decimal(50)),
    _Probe("cols-51", "sum", ((1,) * 51,), "column limit"),
    _Probe("ops-10000", "sum", ((1,) * 50,) * 200, Decimal(10_000)),
    _Probe("ops-10004", "sum", ((1,) * 41,) * 244, "operation limit"),
    _Probe("ops-10050", "sum", ((1,) * 50,) * 201, "operation limit"),
    _Probe("wide-10001", "sum", ((1,) * 137,) * 73, "column limit"),
    _Probe("literal-128", "sum", (("0" * 127 + "1",),), Decimal(1)),
    _Probe("literal-129", "sum", (("0" * 128 + "1",),), _BOUNDED_DECIMAL),
    _Probe("exponent-999", "sum", (("1E+999",),), Decimal("1E+999")),
    _Probe("exponent-1000", "sum", (("1E+1000",),), "exponent limit"),
    _Probe("cagr-limit", "cagr", ((1, 1),), Decimal(0), "100"),
    _Probe("cagr-above-limit", "cagr", ((1, 1),), "exponent exceeds", "100.01"),
    _Probe("cagr-below-limit", "cagr", ((1, 1),), "exponent exceeds", "-100.01"),
)


def _closed_surfaces() -> dict[str, bool]:
    surfaces = {part: part not in gates.PARTS or gates.enabled(part) for part in _GATED_PARTS}
    surfaces["run_code"] = gates.registrable("run_code")
    surfaces["SG3_WITNESSED"] = signal_carry.SG3_WITNESSED
    return surfaces


def qualify_bounded_calculator() -> QualificationReport:
    """Run the fixed arithmetic, refusal, limit, and closed-surface probes offline."""
    surfaces = _closed_surfaces()
    checks = (
        *(probe.run() for probe in (*_ARITHMETIC_PROBES, *_REFUSAL_PROBES, *_BOUNDARY_PROBES)),
        QualificationCheck("max_digits", calc_table.MAX_DIGITS == 38),
        QualificationCheck("max_rows", calc_table.MAX_ROWS == 500),
        QualificationCheck("max_cols", calc_table.MAX_COLS == 50),
        QualificationCheck("max_ops", calc_table.MAX_OPS == 10_000),
        QualificationCheck("max_cagr_exponent", calc_table.MAX_CAGR_EXPONENT == Decimal(100)),
        QualificationCheck("gate_parts", gates.PARTS == ("fork", *_GATED_PARTS)),
        QualificationCheck("gates_off", gates.ON == frozenset()),
        *(QualificationCheck(name, active is False) for name, active in surfaces.items()),
    )
    evidence = json.dumps(
        ([(check.name, check.passed) for check in checks], _OPERATIONS, surfaces), sort_keys=True
    )
    return QualificationReport(
        passed=all(check.passed for check in checks),
        digest=sha256(evidence.encode()).hexdigest(),
        checks=checks,
        operations=_OPERATIONS,
        closed_surfaces=surfaces,
    )


def verify_qualification_report(report: QualificationReport | None) -> bool:
    """Match supplied evidence against a fresh run on the live calculator and gates."""
    live = qualify_bounded_calculator()
    return (
        report is not None
        and report.passed is True
        and live.passed is True
        and report.digest == live.digest
        and report.checks == live.checks
        and all(check.passed is True for check in report.checks)
        and report.operations == live.operations
        and report.closed_surfaces == live.closed_surfaces
        and all(active is False for active in report.closed_surfaces.values())
    )


class BoundedCalculatorAuthority:
    """Own the live policy and serialize execution with enablement and withdrawal."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._authority_id = uuid4().hex
        self._epoch = 0
        self._policy: BoundedCalculatorPolicy | None = None

    @property
    def authority_id(self) -> str:
        return self._authority_id

    @property
    def epoch(self) -> int:
        with self._lock:
            return self._epoch

    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._policy is not None

    @property
    def withdrawn(self) -> bool:
        with self._lock:
            return self._epoch > 0 and self._policy is None

    @property
    def qualification_digest(self) -> str | None:
        with self._lock:
            return self._policy.qualification_digest if self._policy is not None else None

    def enable(self, qualification: QualificationReport | None) -> BoundedCalculatorPolicy:
        with self._lock:
            if not verify_qualification_report(qualification) or qualification is None:
                raise CalculatorUnavailableError("A passing calculator qualification is required")
            self._epoch += 1
            self._policy = BoundedCalculatorPolicy(
                self.authority_id, self._epoch, qualification.digest
            )
            return self._policy

    def withdraw(self) -> None:
        with self._lock:
            self._epoch += 1
            self._policy = None


def is_eligible(
    authority: BoundedCalculatorAuthority,
    policy: BoundedCalculatorPolicy | None,
    *,
    qualification: QualificationReport | None,
) -> bool:
    with authority._lock:
        return (
            type(policy) is BoundedCalculatorPolicy
            and type(policy.epoch) is int
            and policy == authority._policy
            and verify_qualification_report(qualification)
            and qualification is not None
            and policy.qualification_digest == qualification.digest
        )


class _CalculationOptions(TypedDict, total=False):
    cagr_exponent: _Value | None


def execute_bounded_calculation(
    operation: str,
    rows: _Rows,
    *,
    authority: BoundedCalculatorAuthority,
    policy: BoundedCalculatorPolicy | None,
    qualification: QualificationReport | None,
    **options: Unpack[_CalculationOptions],
) -> BoundedCalculationResult:
    """Calculate one allowlisted result under the current authority and report."""
    with authority._lock:
        if not is_eligible(authority, policy, qualification=qualification) or qualification is None:
            raise CalculatorUnavailableError("The bounded calculator is unavailable")
        if type(operation) is not str or operation not in _OPERATIONS:
            raise CalculatorInputError("Unknown calculation operation")
        if options.keys() - {"cagr_exponent"}:
            raise CalculatorInputError("Unknown calculation option")
        try:
            value = calc_table.calculate_table(operation, rows, **options)
        except ValueError as error:
            raise CalculatorInputError(str(error)) from error
        return BoundedCalculationResult(operation, value, str(value), qualification.digest)

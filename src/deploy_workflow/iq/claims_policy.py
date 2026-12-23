"""Legacy draft claims policy and the version 2 policy contract.

No owner has approved the list or the operations and their output rules.
"""

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Final, Literal

from deploy_workflow.iq.claims import CLAIM_DIGEST_VERSION_V2, Operand, Operation, Output, Policy

RATIO_UNIT = "multiple of the earlier value"
_FISCAL_YEAR = re.compile(r"FY[0-9]{4}")

DRAFT_QUANTITY_WORDS: tuple[str, ...] = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
    "hundred",
    "thousand",
    "million",
    "billion",
    "trillion",
    "half",
    "halves",
    "halved",
    "third",
    "thirds",
    "quarter",
    "quarters",
    "fifth",
    "fifths",
    "sixth",
    "sixths",
    "seventh",
    "sevenths",
    "eighth",
    "eighths",
    "ninth",
    "ninths",
    "tenth",
    "tenths",
    "double",
    "doubled",
    "doubles",
    "doubling",
    "twice",
    "triple",
    "tripled",
    "treble",
    "trebled",
    "quadruple",
    "quadrupled",
    "dozen",
)


def _paired_output(operands: Sequence[Operand]) -> Output | str:
    if len(operands) != 2:
        return "operand_count"
    first, second = operands
    for left, right, reason in (
        (first.issuer, second.issuer, "operands_not_one_issuer"),
        (first.metric, second.metric, "operands_not_one_metric"),
        (first.unit, second.unit, "operands_not_one_unit"),
    ):
        if left != right:
            return reason
    if len(first.periods) != 1 or len(second.periods) != 1 or first.periods == second.periods:
        return "operand_periods"
    return Output(first.issuer, first.metric, (first.periods[0], second.periods[0]), first.unit)


def _ratio_output(operands: Sequence[Operand]) -> Output | str:
    output = _paired_output(operands)
    if isinstance(output, str):
        return output
    earlier, later = output.periods
    if not (_FISCAL_YEAR.fullmatch(earlier) and _FISCAL_YEAR.fullmatch(later) and earlier < later):
        return "period_unordered"
    return Output(output.issuer, output.metric, output.periods, RATIO_UNIT)


def _ratio(values: Sequence[Decimal]) -> Decimal:
    earlier, later = values
    if earlier == 0:
        raise ZeroDivisionError
    return later / earlier


def _difference(values: Sequence[Decimal]) -> Decimal:
    first, second = values
    return first - second


DRAFT_OPERATIONS: Mapping[str, Operation] = MappingProxyType(
    {
        "ratio": Operation(_ratio, _ratio_output),
        "difference": Operation(_difference, _paired_output),
    }
)
SHIPPED = Policy(DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS, approved=False)


@dataclass(frozen=True)
class PolicyV2:
    version: Literal["2"]
    operations: Mapping[str, Operation]
    allow_prose_figures: Literal[True]
    unchecked_prose_label: Literal["Analyst prose — unchecked"]
    policy_digest: str
    approved: bool = False


# V2 operation implementations and signed approval belong to P2-14a.
_V2_OPERATIONS: Mapping[str, Operation] = MappingProxyType({})
_UNCHECKED_PROSE_LABEL: Final = "Analyst prose — unchecked"
_V2_POLICY_JSON = json.dumps(
    {
        "version": CLAIM_DIGEST_VERSION_V2,
        "operations": sorted(_V2_OPERATIONS),
        "allow_prose_figures": True,
        "unchecked_prose_label": _UNCHECKED_PROSE_LABEL,
    },
    sort_keys=True,
    separators=(",", ":"),
)
SHIPPED_V2 = PolicyV2(
    version=CLAIM_DIGEST_VERSION_V2,
    operations=_V2_OPERATIONS,
    allow_prose_figures=True,
    unchecked_prose_label=_UNCHECKED_PROSE_LABEL,
    policy_digest=hashlib.sha256(_V2_POLICY_JSON.encode("utf-8")).hexdigest(),
    approved=False,
)

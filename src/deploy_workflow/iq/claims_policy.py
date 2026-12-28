"""Legacy sign-off and the version 2 publication policy."""

import decimal
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Final, Literal

from deploy_workflow.iq import claims
from deploy_workflow.iq.claims import CLAIM_DIGEST_VERSION_V2, Operand, Operation, Output, Policy

RATIO_UNIT = claims.RATIO_UNIT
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


_RATIO_ROLES: tuple[claims.OperandRole, ...] = ("numerator", "denominator")
_DIFFERENCE_ROLES: tuple[claims.OperandRole, ...] = ("minuend", "subtrahend")
_RATIO_ARITHMETIC = decimal.Context(prec=claims.CLAIM_PRECISION, rounding=decimal.ROUND_HALF_EVEN)


def _v2_output(operands: Sequence[Operand], *, ratio: bool) -> Output | str:
    if len(operands) != 2:
        return "operand_count"
    ordered = claims.order_operands(operands, _RATIO_ROLES if ratio else _DIFFERENCE_ROLES)
    if isinstance(ordered, str):
        return ordered
    first, second = ordered
    if ratio and second.value == 0:
        return claims.ZERO_DENOMINATOR
    for left, right, reason in (
        (first.currency, second.currency, claims.CURRENCY_MISMATCH),
        (first.period_kind, second.period_kind, claims.PERIOD_KIND_MISMATCH),
        (first.metric, second.metric, "operands_not_one_metric"),
        (first.unit, second.unit, "operands_not_one_unit"),
        (first.periods, second.periods, "operand_periods"),
    ):
        if left != right:
            return reason
    return Output(
        first.issuer,
        first.metric,
        first.periods,
        RATIO_UNIT if ratio else first.unit,
        issuers=tuple(dict.fromkeys((first.issuer, second.issuer))),
    )


def _v2_ratio(values: Sequence[Decimal]) -> Decimal:
    numerator, denominator = values
    with decimal.localcontext(_RATIO_ARITHMETIC):
        return numerator / denominator


def _v2_difference(values: Sequence[Decimal]) -> Decimal:
    with decimal.localcontext(_RATIO_ARITHMETIC) as context:
        context.traps[decimal.Inexact] = True
        return _difference(values)


_V2_OPERATIONS: Mapping[str, Operation] = MappingProxyType(
    {
        "ratio": Operation(
            _v2_ratio,
            lambda operands: _v2_output(operands, ratio=True),
            _RATIO_ROLES,
        ),
        "difference": Operation(
            _v2_difference,
            lambda operands: _v2_output(operands, ratio=False),
            _DIFFERENCE_ROLES,
        ),
    }
)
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


@dataclass(frozen=True)
class PublishPassage:
    text: str
    badge: str | None


@dataclass(frozen=True)
class PublishVerdict:
    passages: tuple[PublishPassage, ...]
    advisories: tuple[tuple[str, str], ...]
    digest: str


def _publish_reasons(inventory: Sequence[claims.Evaluated]) -> tuple[tuple[str, str], ...]:
    reasons = []
    for item in inventory:
        if item.reason is None:
            continue
        reason = (
            item.reason if isinstance(item.claim, claims.Accepted) else claims.PROVENANCE_MISMATCH
        )
        reasons.append((reason, item.claim.id))
    return tuple(reasons)


def _prose_passages(
    sheet: claims.Sheet, label: str
) -> tuple[list[PublishPassage], list[tuple[str, str]]]:
    lines = (*sheet.wording, sheet.judgement) if sheet.judgement else sheet.wording
    passages = []
    advisories: list[tuple[str, str]] = []
    for line in lines:
        quantities = claims.quantities_in(line, DRAFT_QUANTITY_WORDS)
        passages.append(PublishPassage(line, label if quantities else None))
        advisories.extend(("unchecked_prose_figure", quantity.text) for quantity in quantities)
    return passages, advisories


def check_publish(
    sheet: claims.Sheet, policy: PolicyV2, signer_id: int, resolver: claims.RowResolver
) -> PublishVerdict | claims.Refused:
    """Verify provenance and label analyst prose for a publication.

    The caller supplies the authorized policy and restricts the resolver to rows the
    intended audience may read.
    """
    if policy.approved is not True or policy.version != CLAIM_DIGEST_VERSION_V2:
        return claims.Refused((("owner_decisions_pending", ""),), ())
    if type(signer_id) is not int or signer_id < 1:
        return claims.Refused((("invalid_signer", ""),), ())
    inventory = claims.evaluate_v2(sheet, policy.operations, signer_id, resolver)
    reasons = _publish_reasons(inventory)
    if reasons:
        return claims.Refused(reasons, inventory)
    passages, advisories = _prose_passages(sheet, policy.unchecked_prose_label)
    if advisories and not policy.allow_prose_figures:
        return claims.Refused(tuple(advisories), inventory)
    for item in inventory:
        claim = item.claim
        if isinstance(claim, claims.Accepted):
            passages.append(PublishPassage(claim.statement, policy.unchecked_prose_label))
            advisories.append(("analyst_override", claim.id))
        elif isinstance(claim, claims.Sourced):
            passages.append(PublishPassage(claim.display_text or claim.value, None))
        else:
            passages.append(PublishPassage(claim.display_text or claim.result, None))
    digest = claims.content_digest_v2(
        sheet, inventory, policy_digest=policy.policy_digest, signer_id=signer_id
    )
    return PublishVerdict(tuple(passages), tuple(advisories), digest)

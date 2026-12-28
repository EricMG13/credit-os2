"""Evaluate sheet claims and bind the inventory to the sheet's content."""

import decimal
import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final, Literal, Protocol

Status = Literal["sourced", "recomputed", "accepted", "unresolved"]
PeriodKind = Literal["FY", "LTM", "Q", "YTD", "MRQ"]
OperandRole = Literal["value", "numerator", "denominator", "minuend", "subtrahend"]
PillKind = Literal["Cited", "Derived", "Analyst"]

CLAIM_DIGEST_VERSION_V2: Final = "2"
CLAIM_PRECISION: Final = 38
RATIO_UNIT: Final = "multiple of the earlier value"
ZERO_DENOMINATOR: Final = "zero_denominator"
CURRENCY_MISMATCH: Final = "currency_mismatch"
PERIOD_KIND_MISMATCH: Final = "period_kind_mismatch"
PROVENANCE_MISMATCH: Final = "provenance_mismatch"
MNPI_BREACH: Final = "mnpi_breach"

_EDGE_PUNCTUATION = ".,;:!?()[]\"'"
_NUMBER = re.compile(r"-?[0-9]{1,15}(\.[0-9]{1,12})?")
_V2_NUMBER = re.compile(r"-?[0-9]{1,38}(?:\.[0-9]{1,38})?")
_V2_DISPLAY = re.compile(
    r"(?P<sign>-?)(?P<currency>[$€£]|USD|EUR|GBP)? *"
    r"(?P<number>-?(?:[0-9]{1,38}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,12})(?:\.[0-9]{1,38})?)"
    r" *(?P<suffix>bn|bps|[mkx%])?",
    re.IGNORECASE | re.ASCII,
)
_CURRENCY_CODES = {"$": "usd", "€": "eur", "£": "gbp", "usd": "usd", "eur": "eur", "gbp": "gbp"}
_SCALE_EXPONENTS = {
    "units": 0,
    "k": 3,
    "thousand": 3,
    "thousands": 3,
    "m": 6,
    "million": 6,
    "millions": 6,
    "bn": 9,
    "billion": 9,
    "billions": 9,
}
_V2_ROUNDING = decimal.Context(prec=CLAIM_PRECISION, rounding=decimal.ROUND_HALF_EVEN)
_OUTPUT_RULE_FAILURES = frozenset(
    (
        "operand_count",
        "operands_not_one_issuer",
        "operands_not_one_metric",
        "operands_not_one_unit",
        "operand_periods",
        "operand_roles",
        "period_unordered",
        ZERO_DENOMINATOR,
        CURRENCY_MISMATCH,
        PERIOD_KIND_MISMATCH,
    )
)


class DestinationsTypeError(TypeError, ValueError):
    """A TypeError for bare-string destinations that stays a ValueError for PD-16 callers."""


@dataclass(frozen=True)
class PinnedRun:
    run_id: str
    digest: str


@dataclass(frozen=True)
class SourceRow:
    run_id: str
    digest: str
    issuer: str
    metric: str
    period: str
    unit: str
    value: str
    currency: str | None = None
    period_kind: PeriodKind | None = None
    run_folder: str | None = None
    display_text: str | None = None


class RowResolver(Protocol):
    def row(self, run: PinnedRun, address: str) -> SourceRow | None: ...


@dataclass(frozen=True)
class Sourced:
    id: str
    run: PinnedRun
    address: str
    issuer: str
    metric: str
    period: str
    unit: str
    value: str
    currency: str | None = None
    period_kind: PeriodKind | None = None
    run_folder: str | None = None
    display_text: str | None = None


@dataclass(frozen=True)
class Derived:
    id: str
    operation: str
    operands: tuple[str, ...]
    issuer: str
    metric: str
    periods: tuple[str, ...]
    unit: str
    result: str
    currency: str | None = None
    period_kind: PeriodKind | None = None
    run_folder: str | None = None
    display_text: str | None = None
    operand_roles: tuple[OperandRole, ...] = ()


@dataclass(frozen=True)
class Accepted:
    id: str
    statement: str
    accepted_by: int | None


Claim = Sourced | Derived | Accepted


@dataclass(frozen=True)
class Operand:
    issuer: str
    metric: str
    periods: tuple[str, ...]
    unit: str
    value: Decimal
    currency: str | None = None
    period_kind: PeriodKind | None = None
    run_folder: str | None = None
    display_text: str | None = None
    role: OperandRole = "value"


@dataclass(frozen=True)
class Output:
    issuer: str
    metric: str
    periods: tuple[str, ...]
    unit: str
    issuers: tuple[str, ...] = ()


@dataclass(frozen=True)
class Operation:
    compute: Callable[[Sequence[Decimal]], Decimal]
    output_rule: Callable[[Sequence[Operand]], Output | str] | None
    operand_roles: tuple[OperandRole, ...] = ()


@dataclass(frozen=True)
class Policy:
    operations: Mapping[str, Operation]
    quantity_words: tuple[str, ...]
    approved: bool


@dataclass(frozen=True)
class Evaluated:
    claim: Claim
    status: Status
    reason: str | None


@dataclass(frozen=True)
class Sheet:
    pinned: PinnedRun | None
    wording: tuple[str, ...]
    claims: tuple[Claim, ...]
    judgement: str
    pinned_runs: tuple[PinnedRun, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.wording, tuple):
            raise TypeError("Sheet wording must be a tuple")
        if len({claim.id for claim in self.claims}) != len(self.claims):
            raise ValueError("Duplicate claim id")


@dataclass(frozen=True)
class Quantity:
    kind: Literal["digit", "word"]
    text: str
    start: int


@dataclass(frozen=True)
class Ready:
    content_digest: str
    inventory: tuple[Evaluated, ...]


@dataclass(frozen=True)
class Refused:
    reasons: tuple[tuple[str, str], ...]
    inventory: tuple[Evaluated, ...]


def _resolve_source(
    claim: Sourced, pins: Collection[PinnedRun], resolver: RowResolver
) -> SourceRow | str:
    if not pins:
        return "no_pinned_run"
    identity = (claim.run.run_id, claim.run.digest)
    pinned = next((run for run in pins if (run.run_id, run.digest) == identity), None)
    if pinned is None:
        return "not_pinned_run"
    row = resolver.row(pinned, claim.address)
    if row is None:
        return "row_not_found"
    if (row.run_id, row.digest) != identity:
        return "row_not_in_pinned_run"
    for actual, expected, reason in (
        (row.issuer, claim.issuer, "issuer_mismatch"),
        (row.metric, claim.metric, "metric_mismatch"),
        (row.period, claim.period, "period_mismatch"),
        (row.unit, claim.unit, "unit_mismatch"),
    ):
        if actual != expected:
            return reason
    return row


def _v2_decimal(value: str) -> Decimal | None:
    if _V2_NUMBER.fullmatch(value) is None:
        return None
    number = Decimal(value)
    return number if len(number.as_tuple().digits) <= CLAIM_PRECISION else None


def _display_shift(prefix: str, suffix: str, unit: str, currency: str | None) -> int | None:
    unit = unit.lower()
    if not prefix and not suffix:
        return 0
    if suffix in ("x", "%", "bps"):
        expected = "x" if unit == RATIO_UNIT else unit
        return 0 if not prefix and suffix == expected else None

    first, _, scale = unit.partition(" ")
    if first in _CURRENCY_CODES:
        unit_currency = _CURRENCY_CODES[first]
        if currency is not None and currency.lower() != unit_currency:
            return None
        currency = unit_currency
        scale = scale or "units"
    else:
        scale = unit
    exponent = _SCALE_EXPONENTS.get(scale)
    if exponent is None or (prefix and _CURRENCY_CODES[prefix] != (currency or "").lower()):
        return None
    # A currency prefix without a scale denotes base currency units.
    return exponent - (_SCALE_EXPONENTS[suffix] if suffix else 0)


def _display_matches(text: str, value: Decimal, unit: str, currency: str | None) -> bool:
    match = _V2_DISPLAY.fullmatch(text)
    if match is None or (match["sign"] and match["number"].startswith("-")):
        return False
    number_text = match["sign"] + match["number"].replace(",", "")
    displayed = _v2_decimal(number_text)
    prefix = (match["currency"] or "").lower()
    suffix = (match["suffix"] or "").lower()
    shift = _display_shift(prefix, suffix, unit, currency)
    if displayed is None or shift is None:
        return False
    places = len(number_text.partition(".")[2])
    with decimal.localcontext(_V2_ROUNDING):
        try:
            if shift:
                value = value.scaleb(shift)
            if places < 2:
                return displayed == value
            return displayed == value.quantize(displayed)
        except decimal.InvalidOperation:
            return False


def _cited_v2_failure(claim: Sourced, row: SourceRow) -> str | None:
    value = _v2_decimal(row.value)
    if value is None or _v2_decimal(claim.value) != value:
        return PROVENANCE_MISMATCH
    if (claim.currency, claim.period_kind, claim.run_folder) != (
        row.currency,
        row.period_kind,
        row.run_folder,
    ):
        return PROVENANCE_MISMATCH
    text = claim.display_text
    if text is None:
        return None
    if row.display_text is not None and text != row.display_text:
        return PROVENANCE_MISMATCH
    return None if _display_matches(text, value, row.unit, row.currency) else PROVENANCE_MISMATCH


def _source_failure(claim: Sourced, sheet: Sheet, resolver: RowResolver, *, v2: bool) -> str | None:
    main_pin = (sheet.pinned,) if sheet.pinned is not None else ()
    pins = main_pin + sheet.pinned_runs if v2 else main_pin
    row = _resolve_source(claim, pins, resolver)
    if isinstance(row, str):
        return row
    if v2:
        return _cited_v2_failure(claim, row)
    return None if row.value == claim.value else "value_mismatch"


def _dependency_order(graph: Mapping[str, tuple[str, ...]]) -> list[str]:
    """List vertices by depth-first finish time, with prerequisites first outside cycles."""
    seen: set[str] = set()
    order: list[str] = []
    for root in graph:
        pending = [(root, False)]
        while pending:
            node, finished = pending.pop()
            if finished:
                order.append(node)
            elif node not in seen:
                seen.add(node)
                pending.append((node, True))
                pending.extend((operand, False) for operand in graph[node])
    return order


def _cycle_members(graph: Mapping[str, tuple[str, ...]], order: Sequence[str]) -> set[str]:
    """Find strongly connected components by visiting reversed edges in reverse finish order."""
    dependents: dict[str, list[str]] = {node: [] for node in graph}
    for node, operands in graph.items():
        for operand in operands:
            dependents[operand].append(node)

    seen: set[str] = set()
    cycles: set[str] = set()
    for root in reversed(order):
        if root in seen:
            continue
        component: set[str] = set()
        pending = [root]
        while pending:
            node = pending.pop()
            if node not in seen:
                seen.add(node)
                component.add(node)
                pending.extend(dependents[node])
        if len(component) > 1 or root in graph[root]:
            cycles.update(component)
    return cycles


def _operand_reference_failure(
    claim: Derived, claim_ids: Collection[str], cycles: set[str]
) -> str | None:
    if not claim.operands:
        return "no_operands"
    if any(operand not in claim_ids for operand in claim.operands):
        return "operand_missing"
    if claim.id in cycles:
        return "operand_cycle"
    return None


def _as_operand(claim: Claim, *, role: OperandRole = "value", v2: bool = False) -> Operand | None:
    periods: tuple[str, ...]
    if isinstance(claim, Sourced):
        value, periods = claim.value, (claim.period,)
    elif isinstance(claim, Derived):
        value, periods = claim.result, claim.periods
    else:
        raise TypeError("An unchecked claim cannot be an operand")
    if not v2:
        if _NUMBER.fullmatch(value) is None:
            return None
        return Operand(claim.issuer, claim.metric, periods, claim.unit, Decimal(value))
    number = _v2_decimal(value)
    if number is None:
        return None
    return Operand(
        claim.issuer,
        claim.metric,
        periods,
        claim.unit,
        number,
        currency=claim.currency,
        period_kind=claim.period_kind,
        run_folder=claim.run_folder,
        display_text=claim.display_text,
        role=role,
    )


def order_operands(
    operands: Sequence[Operand], roles: tuple[OperandRole, ...]
) -> tuple[Operand, ...] | str:
    """Use positional order unless the claim supplies a complete set of operand roles."""
    if all(operand.role == "value" for operand in operands):
        return tuple(operands)
    by_role = {operand.role: operand for operand in operands}
    if len(operands) != len(roles) or by_role.keys() != set(roles):
        return "operand_roles"
    return tuple(by_role[role] for role in roles)


def _output_failure(claim: Derived, output: Output | str) -> str | None:
    if isinstance(output, str):
        if output not in _OUTPUT_RULE_FAILURES:
            raise ValueError("Unknown output rule failure code")
        return output
    for actual, expected, reason in (
        (claim.issuer, output.issuer, "output_issuer"),
        (claim.metric, output.metric, "output_metric"),
        (claim.periods, output.periods, "period_relation"),
        (claim.unit, output.unit, "output_unit"),
    ):
        if actual != expected:
            return reason
    return None


def _comparison_failure(
    compute: Callable[[Sequence[Decimal]], Decimal],
    values: Sequence[Decimal],
    result: str,
    context: decimal.Context,
) -> str | None:
    """Apply the draft comparison in OD-3 and D1247. No owner has approved it."""
    if _NUMBER.fullmatch(result) is None:
        return "not_numeric"
    written = Decimal(result)
    places = len(result.partition(".")[2])
    try:
        context.clear_flags()
        computed = compute(values)
        exact = not context.flags[decimal.Inexact]
        if exact and computed == computed.quantize(Decimal("0.01")):
            matches = written == computed
        else:
            matches = places >= 2 and written == computed.quantize(written)
    except ZeroDivisionError:
        return "division_by_zero"
    except (decimal.InvalidOperation, decimal.Overflow):
        return "not_computable"
    return None if matches else "recomputed_differs"


def _recompute(
    claim: Derived,
    operands: Sequence[Evaluated],
    compute: Callable[[Sequence[Decimal]], Decimal],
    output_rule: Callable[[Sequence[Operand]], Output | str],
) -> str | None:
    if any(item.status == "unresolved" for item in operands):
        return "operand_unresolved"
    if any(item.status == "accepted" for item in operands):
        return "operand_not_checked"
    arithmetic = decimal.Context(
        prec=50,
        rounding=decimal.ROUND_HALF_EVEN,
        Emin=decimal.MIN_EMIN,
        Emax=decimal.MAX_EMAX,
        traps=[decimal.InvalidOperation, decimal.DivisionByZero, decimal.Overflow],
        flags=[],
    )
    with decimal.localcontext(arithmetic) as context:
        checked = []
        for item in operands:
            operand = _as_operand(item.claim)
            if operand is None:
                return "not_numeric"
            checked.append(operand)
        reason = _output_failure(claim, output_rule(tuple(checked)))
        if reason is not None:
            return reason
        return _comparison_failure(compute, [item.value for item in checked], claim.result, context)


def _v2_operands(
    claim: Derived,
    operands: Sequence[Evaluated],
    computed: Mapping[str, Operand],
    expected_roles: tuple[OperandRole, ...],
) -> tuple[Operand, ...] | str:
    if any(item.status == "unresolved" for item in operands):
        return "operand_unresolved"
    if any(item.status == "accepted" for item in operands):
        return "operand_not_checked"
    default: OperandRole = "value"
    roles = claim.operand_roles or (default,) * len(operands)
    if len(roles) != len(operands):
        return "operand_roles"
    checked = []
    for item, role in zip(operands, roles, strict=True):
        cached = computed.get(item.claim.id)
        operand = (
            replace(cached, role=role) if cached else _as_operand(item.claim, role=role, v2=True)
        )
        if operand is None:
            return "not_numeric"
        checked.append(operand)
    return order_operands(checked, expected_roles)


def _v2_result_matches(claim: Derived, computed: Decimal, currency: str | None) -> bool:
    written = _v2_decimal(claim.result)
    if written is None or not computed.is_finite():
        return False
    # A ratio may be recorded at its displayed precision. Downstream operands still use
    # the recomputed 38-digit value. A difference must retain its exact result.
    text = claim.display_text
    if text is not None and not _display_matches(text, computed, claim.unit, currency):
        return False
    if written == computed:
        return True
    return (
        claim.operation == "ratio"
        and len(claim.result.partition(".")[2]) >= 2
        and _display_matches(claim.result, computed, claim.unit, currency)
    )


def _v2_result_operand(
    claim: Derived, checked: tuple[Operand, ...], computed: Decimal
) -> Operand | str:
    first = checked[0]
    folder = first.run_folder
    if any(item.run_folder != folder for item in checked):
        folder = None
    for asserted, verified in (
        (claim.currency, first.currency),
        (claim.period_kind, first.period_kind),
        (claim.run_folder, folder),
    ):
        if asserted is not None and asserted != verified:
            return PROVENANCE_MISMATCH
    return Operand(
        claim.issuer,
        claim.metric,
        claim.periods,
        claim.unit,
        computed,
        currency=first.currency,
        period_kind=first.period_kind,
        run_folder=folder,
        display_text=claim.display_text,
    )


def _recompute_v2(
    claim: Derived,
    operands: Sequence[Evaluated],
    operation: Operation,
    output_rule: Callable[[Sequence[Operand]], Output | str],
    computed: dict[str, Operand],
) -> str | None:
    checked = _v2_operands(claim, operands, computed, operation.operand_roles)
    if isinstance(checked, str):
        return checked
    reason = _output_failure(claim, output_rule(checked))
    if reason is not None:
        return reason
    try:
        value = operation.compute(tuple(item.value for item in checked))
    except (decimal.DecimalException, ZeroDivisionError):
        return "not_computable"
    operand = _v2_result_operand(claim, checked, value)
    if isinstance(operand, str):
        return operand
    if not _v2_result_matches(claim, value, operand.currency):
        return PROVENANCE_MISMATCH
    computed[claim.id] = operand
    return None


@dataclass
class _Inventory:
    items: dict[str, Evaluated]
    claim_ids: Collection[str]
    cycles: set[str]
    computed: dict[str, Operand] | None


def _derived_failure(
    claim: Derived, operations: Mapping[str, Operation], inventory: _Inventory
) -> str | None:
    operation = operations.get(claim.operation)
    if operation is None:
        return "unsupported_operation"
    output_rule = operation.output_rule
    if output_rule is None:
        return "no_output_rule"
    reason = _operand_reference_failure(claim, inventory.claim_ids, inventory.cycles)
    if reason is not None:
        return reason
    operands = tuple(inventory.items[operand] for operand in claim.operands)
    if inventory.computed is not None:
        return _recompute_v2(claim, operands, operation, output_rule, inventory.computed)
    return _recompute(claim, operands, operation.compute, output_rule)


def evaluate(
    sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver
) -> tuple[Evaluated, ...]:
    """Evaluate dependencies first and return claims in sheet order."""
    return _evaluate(sheet, policy.operations, signer_id, resolver, v2=False)


def evaluate_v2(
    sheet: Sheet, operations: Mapping[str, Operation], signer_id: int, resolver: RowResolver
) -> tuple[Evaluated, ...]:
    """Evaluate v2 claims against their pinned sources and registered operations."""
    return _evaluate(sheet, operations, signer_id, resolver, v2=True)


def _evaluate(
    sheet: Sheet,
    operations: Mapping[str, Operation],
    signer_id: int,
    resolver: RowResolver,
    *,
    v2: bool,
) -> tuple[Evaluated, ...]:
    claim_ids = {claim.id for claim in sheet.claims}
    derived = {claim.id: claim for claim in sheet.claims if isinstance(claim, Derived)}
    # Failed operations and missing operands do not remove a claim's other edges.
    graph = {
        node: tuple(operand for operand in claim.operands if operand in derived)
        for node, claim in derived.items()
    }
    order = _dependency_order(graph)
    cycles = _cycle_members(graph, order)

    inventory = _Inventory({}, claim_ids, cycles, {} if v2 else None)
    for claim in sheet.claims:
        if isinstance(claim, Sourced):
            reason = _source_failure(claim, sheet, resolver, v2=v2)
            item = Evaluated(claim, "sourced" if reason is None else "unresolved", reason)
        elif isinstance(claim, Accepted):
            if (
                type(claim.accepted_by) is int
                and type(signer_id) is int
                and claim.accepted_by == signer_id
            ):
                item = Evaluated(claim, "accepted", None)
            else:
                item = Evaluated(claim, "unresolved", "not_accepted")
        elif isinstance(claim, Derived):
            continue
        else:
            raise TypeError("Unsupported claim type")
        inventory.items[claim.id] = item

    for node in order:
        derived_claim = derived[node]
        reason = _derived_failure(derived_claim, operations, inventory)
        status: Status = "recomputed" if reason is None else "unresolved"
        inventory.items[node] = Evaluated(derived_claim, status, reason)
    return tuple(inventory.items[claim.id] for claim in sheet.claims)


def _word_quantities(token: str, offset: int, words: set[str]) -> Iterator[Quantity]:
    start = None
    # The space closes a letter run that reaches the end of the token.
    for end, character in enumerate(token + " "):
        if character.isalpha():
            if start is None:
                start = end
        elif start is not None:
            word = token[start:end]
            if word.lower() in words:
                yield Quantity("word", word, offset + start)
            start = None


def quantities_in(text: str, words: Sequence[str]) -> tuple[Quantity, ...]:
    """Find digit-bearing tokens and listed words with offsets in the input text."""
    listed = set(words)
    quantities = []
    for match in re.finditer(r"\S+", text):
        token = match[0]
        # Intentionally wider than ASCII `_NUMBER`: `str.isdigit()` catches non-ASCII numeral
        # scripts (e.g. Arabic-Indic digits) in prose so unpinned figures cannot slip past sign-off.
        if any(character.isdigit() for character in token):
            left_trimmed = token.lstrip(_EDGE_PUNCTUATION)
            start = match.start() + len(token) - len(left_trimmed)
            quantities.append(Quantity("digit", left_trimmed.rstrip(_EDGE_PUNCTUATION), start))
        else:
            quantities.extend(_word_quantities(token, match.start(), listed))
    return tuple(quantities)


def _run_body(run: PinnedRun) -> dict[str, str]:
    return {"run_id": run.run_id, "digest": run.digest}


def _claim_body(claim: Claim) -> dict[str, object]:
    body: dict[str, object]
    if isinstance(claim, Sourced):
        body = {
            "kind": "sourced",
            "run": _run_body(claim.run),
            "address": claim.address,
            "issuer": claim.issuer,
            "metric": claim.metric,
            "period": claim.period,
            "unit": claim.unit,
            "value": claim.value,
        }
    elif isinstance(claim, Derived):
        body = {
            "kind": "derived",
            "operation": claim.operation,
            "operands": claim.operands,
            "issuer": claim.issuer,
            "metric": claim.metric,
            "periods": claim.periods,
            "unit": claim.unit,
            "result": claim.result,
        }
    elif isinstance(claim, Accepted):
        body = {"kind": "accepted", "statement": claim.statement, "accepted_by": claim.accepted_by}
    else:
        raise TypeError("Unsupported claim type")
    return {**body, "id": claim.id}


def _canonical_json(body: dict[str, object]) -> str:
    return json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _inventory_body(
    sheet: Sheet,
    inventory: Sequence[Evaluated],
    claim_body: Callable[[Claim], dict[str, object]],
) -> list[dict[str, object]]:
    items = tuple(inventory)
    if tuple(item.claim for item in items) != sheet.claims or any(
        item.claim is not claim
        and _canonical_json(claim_body(item.claim)) != _canonical_json(claim_body(claim))
        for item, claim in zip(items, sheet.claims, strict=True)
    ):
        raise ValueError("Inventory does not match the sheet")
    return [
        {**claim_body(item.claim), "status": item.status, "reason": item.reason} for item in items
    ]


def content_digest(sheet: Sheet, inventory: Sequence[Evaluated]) -> str:
    """Hash the versioned canonical JSON of an inventory for this exact sheet."""
    body: dict[str, object] = {
        "v": 1,
        "pinned": None if sheet.pinned is None else _run_body(sheet.pinned),
        "wording": sheet.wording,
        "judgement": sheet.judgement,
        "inventory": _inventory_body(sheet, inventory, _claim_body),
    }
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _claim_body_v2(claim: Claim) -> dict[str, object]:
    body = _claim_body(claim)
    if isinstance(claim, Sourced | Derived):
        body.update(
            currency=claim.currency,
            period_kind=claim.period_kind,
            run_folder=claim.run_folder,
            display_text=claim.display_text,
        )
    if isinstance(claim, Derived):
        body["operand_roles"] = claim.operand_roles
    return body


def content_digest_v2(
    sheet: Sheet, inventory: Sequence[Evaluated], *, policy_digest: str, signer_id: int
) -> str:
    """Bind the verified sheet to its source pins, policy and signer."""
    body: dict[str, object] = {
        "v": CLAIM_DIGEST_VERSION_V2,
        "policy": policy_digest,
        "signer": signer_id,
        "pinned": None if sheet.pinned is None else _run_body(sheet.pinned),
        "pinned_runs": [_run_body(run) for run in sheet.pinned_runs],
        "wording": sheet.wording,
        "judgement": sheet.judgement,
        "inventory": _inventory_body(sheet, inventory, _claim_body_v2),
    }
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _binding_audience(label: str, audience: str | Sequence[int]) -> str | list[int]:
    if label == "public" and isinstance(audience, str) and audience == "public":
        return "public"
    if (
        label != "private"
        or not isinstance(audience, Sequence)
        or isinstance(audience, (str, bytes, bytearray))
        or not audience
    ):
        raise ValueError("Audience does not match the sheet label")
    if any(type(account_id) is not int or account_id < 1 for account_id in audience):
        raise ValueError("Audience account ids must be positive integers")
    return sorted(set(audience))


def binding_digest(  # noqa: PLR0913 - signature fixed by plan Task 3
    content: str,
    signer_id: int,
    kind: str,
    label: str,
    audience: str | Sequence[int],
    destinations: Iterable[str],
) -> str:
    """Hash the versioned binding of sheet content to its signer and distribution."""
    if type(content) is not str or not content:
        raise ValueError("Content digest must be non-empty text")
    if not isinstance(kind, str) or not kind:
        raise ValueError("Sheet kind must be non-empty text")
    if type(signer_id) is not int or signer_id < 1:
        raise ValueError("Signer must be a positive account id")
    readers = _binding_audience(label, audience)
    if isinstance(destinations, str):
        raise DestinationsTypeError("Destinations cannot be a single string")
    names = tuple(destinations)
    if any(not isinstance(name, str) for name in names):
        raise ValueError("Destinations must be text")
    body: dict[str, object] = {
        "v": 1,
        "content": content,
        "signer": signer_id,
        "kind": kind,
        "label": label,
        "audience": readers,
        "destinations": sorted(set(names)),
    }
    return hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()


def _quantity_reasons(
    text: str, words: Sequence[str], digit_code: str, word_code: str
) -> Iterator[tuple[str, str]]:
    for quantity in quantities_in(text, words):
        yield (digit_code if quantity.kind == "digit" else word_code, quantity.text)


def check_sign_off(
    sheet: Sheet, policy: Policy, signer_id: int, resolver: RowResolver
) -> Ready | Refused:
    """Check approval before resolving claims, then report every refusal in order."""
    if policy.approved is not True:
        return Refused((("owner_decisions_pending", ""),), ())

    inventory = evaluate(sheet, policy, signer_id, resolver)
    reasons = [(item.reason, item.claim.id) for item in inventory if item.reason is not None]
    words = policy.quantity_words
    for text in sheet.wording:
        reasons.extend(
            _quantity_reasons(text, words, "digit_outside_claim", "quantity_outside_claim")
        )
    reasons.extend(
        _quantity_reasons(sheet.judgement, words, "judgement_digit", "judgement_quantity_word")
    )
    if reasons:
        return Refused(tuple(reasons), inventory)
    return Ready(content_digest(sheet, inventory), inventory)

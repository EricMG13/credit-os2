"""Assemble theme sheet evidence and preserve the analyst's issuer order."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, NamedTuple, Protocol

CHECKED = ("sourced", "recomputed")
STATUSES = (*CHECKED, "accepted", "unresolved")
PERIOD_KINDS = ("FY", "LTM", "quarter")
TWO_PERIODS = "two periods"
REASONS = (
    "no_checked_figure",
    "accepted_not_checked",
    "unresolved",
    "unit_differs",
    "period_kind_differs",
    "period_not_in_quarter",
)


class Claim(Protocol):
    @property
    def issuer(self) -> str: ...

    @property
    def metric(self) -> str: ...

    @property
    def period(self) -> str: ...

    @property
    def unit(self) -> str: ...

    @property
    def value(self) -> str: ...

    @property
    def status(self) -> str: ...


@dataclass(frozen=True)
class Evidence:
    claim_id: str
    claim: Claim
    period_kind: str
    period_end: date | None


@dataclass(frozen=True)
class Criterion:
    metric: str
    unit: str
    period_kind: str
    direction: Literal["higher_first", "lower_first"]


@dataclass(frozen=True)
class Quarter:
    year: int
    quarter: int

    def __post_init__(self) -> None:
        if (
            type(self.year) is not int
            or type(self.quarter) is not int
            or not 1 <= self.quarter <= 4
        ):
            raise ValueError("invalid quarter")


@dataclass(frozen=True)
class Name:
    key: str
    name: str


class Reason(NamedTuple):
    criterion: int
    code: str


@dataclass(frozen=True)
class Ranked:
    name: Name
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Unranked:
    name: Name
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Sheet:
    criteria: tuple[Criterion, ...]
    quarter: Quarter
    ranked: tuple[Ranked, ...]
    unranked: tuple[Unranked, ...]
    inventory: tuple[Evidence, ...]


class Refused(Exception):
    def __init__(self, code: str, keys: tuple[str, ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.keys = keys


def _validate_integrity(
    criteria: Sequence[Criterion], evidence: Sequence[Evidence], inventory: Sequence[Evidence]
) -> None:
    if any(item.claim.status not in STATUSES for item in inventory):
        raise ValueError("invalid claim status")
    if any(criterion.period_kind not in PERIOD_KINDS for criterion in criteria):
        raise ValueError("invalid criterion period kind")
    if any(criterion.direction not in ("higher_first", "lower_first") for criterion in criteria):
        raise ValueError("invalid criterion direction")
    if len({item.claim_id for item in evidence}) != len(evidence):
        raise ValueError("duplicate claim id")


def _repeated(keys: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(key for key, count in Counter(keys).items() if count > 1))


def _in_quarter(end: date | None, quarter: Quarter) -> bool:
    if end is None:
        return False
    end_quarter = (end.month - 1) // 3 + 1
    return (end.year, end_quarter) == (quarter.year, quarter.quarter)


def _qualifying_evidence(
    candidates: Sequence[Evidence], criterion: Criterion, quarter: Quarter
) -> list[Evidence] | str:
    checked = [item for item in candidates if item.claim.status in CHECKED]
    if not checked:
        if any(item.claim.status == "accepted" for item in candidates):
            return "accepted_not_checked"
        return "unresolved" if candidates else "no_checked_figure"

    matching_unit = [item for item in checked if item.claim.unit == criterion.unit]
    if not matching_unit:
        return "unit_differs"
    matching_kind = [item for item in matching_unit if item.period_kind == criterion.period_kind]
    if not matching_kind:
        return "period_kind_differs"
    in_quarter = [item for item in matching_kind if _in_quarter(item.period_end, quarter)]
    return in_quarter or "period_not_in_quarter"


def _inventory(
    criteria: Sequence[Criterion], issuer_keys: set[str], evidence: Sequence[Evidence]
) -> tuple[Evidence, ...]:
    metric_order: dict[str, int] = {}
    for index, criterion in enumerate(criteria):
        metric_order.setdefault(criterion.metric, index)
    included = (
        item
        for item in evidence
        if item.claim.issuer in issuer_keys and item.claim.metric in metric_order
    )
    return tuple(
        sorted(
            included,
            key=lambda item: (metric_order[item.claim.metric], item.claim.issuer, item.claim_id),
        )
    )


def _assess_issuer(
    name: Name,
    criteria: Sequence[Criterion],
    quarter: Quarter,
    by_issuer_metric: dict[tuple[str, str], list[Evidence]],
) -> Ranked | Unranked | None:
    """Return no row when a criterion has ambiguous evidence."""
    selected: list[Evidence] = []
    reasons: list[Reason] = []
    for index, criterion in enumerate(criteria):
        candidates = by_issuer_metric.get((name.key, criterion.metric), [])
        qualified = _qualifying_evidence(candidates, criterion, quarter)
        if isinstance(qualified, str):
            reasons.append(Reason(index, qualified))
        elif len(qualified) > 1:
            return None
        else:
            selected.append(qualified[0])
    if reasons:
        return Unranked(name, tuple(reasons))
    return Ranked(name, tuple(selected))


def _validate_order(order: Sequence[str], known: set[str], comparable: set[str]) -> None:
    repeats = _repeated(order)
    if repeats:
        raise Refused("order_repeats", repeats)
    ordered_keys = set(order)
    unknown = ordered_keys - known
    if unknown:
        raise Refused("unknown_in_order", tuple(sorted(unknown)))
    unranked = ordered_keys - comparable
    if unranked:
        raise Refused("order_has_unranked", tuple(sorted(unranked)))
    missing = comparable - ordered_keys
    if missing:
        raise Refused("order_missing_comparable", tuple(sorted(missing)))


def build(
    criteria: Sequence[Criterion],
    quarter: Quarter,
    names: Sequence[Name],
    evidence: Sequence[Evidence],
    order: Sequence[str],
) -> Sheet:
    """Build the content to be signed from the saved names, claims and analyst order."""
    issuer_keys = [name.key for name in names]
    known = set(issuer_keys)
    inventory = _inventory(criteria, known, evidence)
    _validate_integrity(criteria, evidence, inventory)
    if not criteria:
        raise Refused("no_criteria")
    if len({(item.metric, item.unit, item.period_kind) for item in criteria}) != len(criteria):
        raise Refused("repeated_criterion")
    repeats = _repeated(issuer_keys)
    if repeats:
        raise Refused("repeated_issuer", repeats)

    by_issuer_metric: dict[tuple[str, str], list[Evidence]] = defaultdict(list)
    for item in inventory:
        by_issuer_metric[item.claim.issuer, item.claim.metric].append(item)

    ranked: dict[str, Ranked] = {}
    unranked: list[Unranked] = []
    ambiguous: list[str] = []
    for name in names:
        row = _assess_issuer(name, criteria, quarter, by_issuer_metric)
        if row is None:
            ambiguous.append(name.key)
        elif isinstance(row, Ranked):
            ranked[name.key] = row
        else:
            unranked.append(row)
    if ambiguous:
        raise Refused("ambiguous_evidence", tuple(sorted(ambiguous)))

    _validate_order(order, known, set(ranked))
    return Sheet(
        tuple(criteria),
        quarter,
        tuple(ranked[key] for key in order),
        tuple(sorted(unranked, key=lambda row: (row.name.name.casefold(), row.name.key))),
        inventory,
    )

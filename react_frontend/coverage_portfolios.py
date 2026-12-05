"""Read-only Coverage views of stored reference portfolios."""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from deploy_vii.inputs.portfolio_export import folded, is_breach_status
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.recommendation import BREACH_STATUS, PASS_STATUS
from deploy_workflow.rv_book import is_error

ComplianceState = Literal["breached", "watch", "compliant", "unknown"]
WeightLabel = Literal["% Stated Weight", "% Priced MV", "% NAV (template stated)"]
_Issuer = tuple[str, Sequence[str], Sequence[str]]
_MATCH_ORDER: tuple[rp.MatchedBy, ...] = ("name", "name_without_legal_form", "identifier")
_STATES: tuple[ComplianceState, ...] = ("unknown", "compliant", "watch", "breached")
_MONITOR, _EXPOSURE = "compliance_monitor", "sector_exposure"


@dataclass(frozen=True)
class PortfolioRef:
    scope: Literal["standing", "run"]
    key: str
    run_folder: str | None = None
    as_of: date | None = None
    stored_at: datetime | None = None
    content_sha256: str | None = None


@dataclass(frozen=True)
class CanonicalLimit:
    category: str
    parameter: str
    limit: str
    current_exposure: str
    headroom: str
    observed_status: str
    state: ComplianceState
    sources: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class IssuerHolding:
    issuer_key: str
    positions: tuple[rp.Position, ...]
    weight: Decimal | None
    weight_label: WeightLabel | None
    matched_by: tuple[rp.MatchedBy, ...]
    unweighted_positions: int
    partial_weight: bool


@dataclass(frozen=True)
class AmbiguousPosition:
    row: int
    borrower: str | None
    claimed_by: tuple[str, ...]


@dataclass(frozen=True)
class PortfolioSummary:
    ref: PortfolioRef
    held_positions: int
    matched_positions: int
    priced_positions: int
    weighted_positions: int
    partial_weight: bool
    mixed_currency: bool
    weight_label: WeightLabel | None
    holdings: Mapping[str, IssuerHolding]
    uncovered_positions: tuple[rp.Position, ...]
    ambiguous_positions: tuple[AmbiguousPosition, ...]
    limits: tuple[CanonicalLimit, ...]
    compliance_counts: Mapping[ComplianceState, int]


def classify_compliance_status(observed_status: str, current_exposure: str = "") -> ComplianceState:
    """Interpret the written status. Exposure alone cannot establish compliance."""
    status = folded(observed_status)
    if status in BREACH_STATUS or is_breach_status(observed_status):
        return "breached"
    if "watch" in status or status in {"warning", "near limit", "caution"}:
        return "watch"
    if (status in PASS_STATUS or status == "not in breach") and not is_error(current_exposure):
        return "compliant"
    return "unknown"


_SECTOR_PREFIX = re.compile(
    r"^(?:(?=(?:(?:max(?:imum)?|single|limit)[\s–—-]++)*+(?:sector|concentration|exposure)\b)"
    r"(?:(?:max(?:imum)?|single|sector|concentration|exposure|limit|\(%\s*+nav\))"
    r"(?=[\s:–—(\-]|$)[\s–—-]*+)*+)?:?\s*+(?:\(\s*+candidate['’]s sector\s*+:\s*+)?"
)
# Begin only at the start of a delimiter run so an unanchored search scans each run once.
_SECTOR_SUFFIX = re.compile(
    r"(?<![\s:–—(-])[\s:–—(-]++(?:%\s*+nav|concentration|exposure|sector(?:\s++limit)?)[\s)]*+\Z"
)


def _limit_sheet(limit: rp.Limit) -> str:
    source = limit.source.strip()
    _, separator, sheet = source.rpartition(" [")
    return folded(sheet[:-1] if separator and source.endswith("]") else source)


def _sector_key(limit: rp.Limit, sheet: str) -> str:
    if not (sheet == _EXPOSURE or sheet == _MONITOR and "sector" in folded(limit.category)):
        return ""
    text = _SECTOR_PREFIX.sub("", folded(limit.parameter).strip(" :–—-[]"), count=1)
    for _ in range(4):
        text, removed = _SECTOR_SUFFIX.subn("", text)
        if not removed:
            break
    return text.strip(" :–—-()[]")


def _canonical_limit(rows: Sequence[rp.Limit]) -> CanonicalLimit:
    def priority(row: rp.Limit) -> tuple[int, bool]:
        state = classify_compliance_status(row.observed_status, row.current_exposure)
        return _STATES.index(state), _limit_sheet(row) == _MONITOR

    row = max(rows, key=priority)
    description = (row.category, row.parameter, row.limit)
    observation = (row.current_exposure, row.headroom, row.observed_status)
    state = classify_compliance_status(row.observed_status, row.current_exposure)
    return CanonicalLimit(*description, *observation, state, tuple((r.source, r.row) for r in rows))


def deduplicate_limits(limits: Sequence[rp.Limit]) -> tuple[CanonicalLimit, ...]:
    sheets = [_limit_sheet(limit) for limit in limits]
    keys = [_sector_key(limit, sheet) for limit, sheet in zip(limits, sheets, strict=True)]
    pairs = set(zip(sheets, keys, strict=True))
    monitor = {key for sheet, key in pairs if sheet == _MONITOR}
    exposure = {key for sheet, key in pairs if sheet == _EXPOSURE}
    mirrored = (monitor & exposure) - {""}
    groups: dict[str | int, list[rp.Limit]] = {}
    for index, (key, limit) in enumerate(zip(keys, limits, strict=True)):
        groups.setdefault(key if key in mirrored else index, []).append(limit)
    return tuple(_canonical_limit(rows) for rows in groups.values())


def _position_claims(
    positions: tuple[rp.Position, ...], issuers: Sequence[_Issuer]
) -> dict[int, dict[str, set[rp.MatchedBy]]]:
    by_name_key: dict[str, list[int]] = {}
    by_name_words: dict[tuple[str, ...], list[int]] = {}
    by_code: dict[str, list[int]] = {}
    for index, position in enumerate(positions):
        if name_key := rp._name_key(position.borrower or ""):
            by_name_key.setdefault(name_key, []).append(index)
        if position.borrower and (words := rp._name_words(position.borrower)):
            by_name_words.setdefault(words, []).append(index)
        for code in filter(None, position.identifiers):
            by_code.setdefault(code.upper(), []).append(index)
    claims: dict[int, dict[str, set[rp.MatchedBy]]] = {}
    for key, names, identifiers in issuers:
        for name in names:
            if not (name_key := rp._name_key(name)):
                continue
            exact = by_name_key.get(name_key)
            for index in exact or by_name_words.get(rp._name_words(name), []):
                method: rp.MatchedBy = "name" if exact else "name_without_legal_form"
                claims.setdefault(index, {}).setdefault(key, set()).add(method)
        for identifier in identifiers:
            for index in by_code.get(identifier.strip().upper(), []):
                claims.setdefault(index, {}).setdefault(key, set()).add("identifier")
    return claims


def _figure(position: rp.Position, basis: rp.Basis | None) -> Decimal | None:
    if basis == "stated_weight":
        return position.weight
    return position.market_value if basis == "market_value" else None


def _issuer_holding(
    key: str,
    matched: Sequence[tuple[rp.Position, set[rp.MatchedBy]]],
    basis: rp.Basis | None,
    total: Decimal,
    label: WeightLabel | None,
) -> IssuerHolding:
    positions = tuple(position for position, _ in matched)
    figures = [value for p in positions if (value := _figure(p, basis)) is not None]
    missing = len(matched) - len(figures) if basis is not None else 0
    weight = sum(figures, Decimal(0)) if figures else None
    if weight is not None and basis == "market_value":
        weight = rp._DIVISION.divide(weight * 100, total)
    methods = {method for _, by in matched for method in by}
    matched_by = tuple(method for method in _MATCH_ORDER if method in methods)
    partial = label is not None and missing > 0
    return IssuerHolding(key, positions, weight, label, matched_by, missing, partial)


def summarize_portfolio(
    portfolio: rp.Portfolio,
    issuers: Sequence[_Issuer],
    *,
    scope: Literal["standing", "run"] = "standing",
    run_folder: str | None = None,
    template_stated_nav: bool = False,
) -> PortfolioSummary:
    positions = portfolio.positions
    claims = _position_claims(positions, issuers)
    matched: dict[str, list[tuple[rp.Position, set[rp.MatchedBy]]]] = {}
    uncovered: list[rp.Position] = []
    ambiguous: list[AmbiguousPosition] = []
    for index, position in enumerate(positions):
        claimants = claims.get(index, {})
        if len(claimants) > 1:
            ambiguous.append(AmbiguousPosition(position.row, position.borrower, tuple(claimants)))
        elif claimants:
            key, methods = next(iter(claimants.items()))
            matched.setdefault(key, []).append((position, methods))
        else:
            uncovered.append(position)

    basis, total = rp._basis(portfolio)
    label: WeightLabel | None = "% Priced MV" if basis == "market_value" else None
    if basis == "stated_weight":
        stated_nav = template_stated_nav or any(
            field == "weight" and folded(header) in {"pct nav", "pct_nav", "% nav"}
            for field, header in portfolio.columns_found
        )
        label = "% NAV (template stated)" if stated_nav else "% Stated Weight"
    priced = [p for p in positions if p.mid_price is not None or p.market_value is not None]
    currencies = {p.market_value_currency or p.currency for p in priced} - {None, ""}
    weighted = sum(_figure(p, basis) is not None for p in positions)
    limits = deduplicate_limits(portfolio.limits)
    counts = Counter(limit.state for limit in limits)
    return PortfolioSummary(
        ref=_hydrate_ref(portfolio, PortfolioRef(scope, portfolio.key, run_folder)),
        held_positions=len(positions),
        matched_positions=len(positions) - len(uncovered) - len(ambiguous),
        priced_positions=len(priced),
        weighted_positions=weighted,
        partial_weight=label is not None and weighted < len(positions),
        mixed_currency=len(currencies) > 1,
        weight_label=label,
        holdings={
            key: _issuer_holding(key, rows, basis, total, label) for key, rows in matched.items()
        },
        uncovered_positions=tuple(uncovered),
        ambiguous_positions=tuple(ambiguous),
        limits=limits,
        compliance_counts={state: counts[state] for state in _STATES},
    )


def portfolio_content_sha256(portfolio: rp.Portfolio) -> str:
    content: object
    if portfolio.sources:
        content = sorted((source.name, source.sha256) for source in portfolio.sources)
    else:
        key, as_of, positions = portfolio.key, portfolio.as_of, portfolio.positions
        content = rp._plain((key, as_of, positions, portfolio.limits, portfolio.mandate))
    serialized = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _hydrate_ref(portfolio: rp.Portfolio, ref: PortfolioRef) -> PortfolioRef:
    digest = portfolio_content_sha256(portfolio)
    return replace(ref, as_of=portfolio.as_of, stored_at=portfolio.stored_at, content_sha256=digest)


def load_portfolio_ref(
    standing_store: rp.Store, ref: PortfolioRef, *, run_store: rp.Store | None = None
) -> tuple[rp.Portfolio, PortfolioRef]:
    if ref.scope == "standing":
        store = standing_store
    elif ref.scope == "run":
        if not (ref.run_folder or "").strip():
            raise ValueError("a run folder is required to load a run portfolio")
        if run_store is None:
            raise ValueError("a run store is required to load a run portfolio")
        store = run_store
    else:
        raise ValueError(f"unsupported portfolio scope: {ref.scope!r}")
    portfolio = store.load(ref.key)
    hydrated = _hydrate_ref(portfolio, ref)
    if ref.content_sha256 is not None and hydrated.content_sha256 != ref.content_sha256:
        raise ValueError("portfolio content hash mismatch")
    return portfolio, hydrated

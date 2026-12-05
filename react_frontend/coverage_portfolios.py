"""Read-only Coverage views of stored reference portfolios."""

from __future__ import annotations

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

ComplianceState = Literal["breached", "watch", "compliant", "unknown"]
WeightLabel = Literal["% Stated Weight", "% Priced MV", "% NAV (template stated)"]
_Issuer = tuple[str, Sequence[str], Sequence[str]]
_MATCH_ORDER: tuple[rp.MatchedBy, ...] = ("name", "name_without_legal_form", "identifier")
_STATE_RANK: Mapping[ComplianceState, int] = {
    "unknown": 0,
    "compliant": 1,
    "watch": 2,
    "breached": 3,
}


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
    if is_breach_status(observed_status):
        return "breached"
    status = folded(observed_status)
    if "watch" in status or status in {"warning", "near limit", "caution"}:
        return "watch"
    if status in {
        "no breach",
        "not in breach",
        "compliant",
        "in compliance",
        "ok",
        "pass",
        "passed",
        "within limit",
    }:
        return "compliant"
    return "unknown"


_SECTOR_PREFIX = re.compile(
    r"^(?:(?:max(?:imum)? (?:single )?)?sector(?: limit| concentration| exposure)?"
    r"|concentration|exposure)"
    r"(?=[\s:–—(\-]|$)[\s:–—-]*"
)
_CANDIDATE_SECTOR = re.compile(r"^\(\s*candidate['’]s sector\s*:\s*")
_SECTOR_SUFFIX = re.compile(r"(?:[\s:–—(]+(?:%\s*nav|concentration|exposure)[\s)]*)+$")


def _limit_sheet(limit: rp.Limit) -> str:
    # Store also uses the exporter's "workbook.xlsx [Sheet]" source label.
    source = limit.source.strip()
    if source.endswith("]") and " [" in source:
        source = source.rsplit(" [", 1)[1][:-1]
    return folded(source)


def _sector_key(limit: rp.Limit, sheet: str) -> str:
    if sheet != "sector_exposure" and folded(limit.category) != "sector":
        return ""
    text = folded(limit.parameter).strip(" :–—-()[]")
    text = _SECTOR_PREFIX.sub("", text)
    text = _CANDIDATE_SECTOR.sub("", text)
    return _SECTOR_SUFFIX.sub("", text).strip(" :–—-()[]")


def _canonical_limit(rows: Sequence[rp.Limit]) -> CanonicalLimit:
    def priority(row: rp.Limit) -> tuple[int, bool]:
        state = classify_compliance_status(row.observed_status, row.current_exposure)
        return _STATE_RANK[state], _limit_sheet(row) == "compliance_monitor"

    selected = max(rows, key=priority)
    return CanonicalLimit(
        category=selected.category,
        parameter=selected.parameter,
        limit=selected.limit,
        current_exposure=selected.current_exposure,
        headroom=selected.headroom,
        observed_status=selected.observed_status,
        state=classify_compliance_status(selected.observed_status, selected.current_exposure),
        sources=tuple((row.source, row.row) for row in rows),
    )


def deduplicate_limits(limits: Sequence[rp.Limit]) -> tuple[CanonicalLimit, ...]:
    monitor, exposure = "compliance_monitor", "sector_exposure"
    sectors: dict[str, set[str]] = {}
    row_keys: list[str] = []
    for limit in limits:
        sheet = _limit_sheet(limit)
        key = _sector_key(limit, sheet) if sheet in (monitor, exposure) else ""
        row_keys.append(key)
        if key:
            sectors.setdefault(key, set()).add(sheet)

    mirrored = {key for key, sheets in sectors.items() if len(sheets) == 2}
    groups: dict[str | int, list[rp.Limit]] = {}
    for index, (key, limit) in enumerate(zip(row_keys, limits, strict=True)):
        groups.setdefault(key if key in mirrored else index, []).append(limit)
    return tuple(_canonical_limit(rows) for rows in groups.values())


def _position_claims(
    positions: tuple[rp.Position, ...], issuers: Sequence[_Issuer]
) -> dict[int, dict[str, set[rp.MatchedBy]]]:
    claims: dict[int, dict[str, set[rp.MatchedBy]]] = {}
    for key, names, identifiers in issuers:
        terms = [(name, "") for name in names] + [("", code) for code in identifiers]
        for name, code in terms:
            matched, methods = rp._matches(positions, name, code)
            for position in matched:
                claims.setdefault(id(position), {}).setdefault(key, set()).update(methods)
    return claims


def _figure(position: rp.Position, basis: rp.Basis | None) -> Decimal | None:
    if basis == "stated_weight":
        return position.weight
    return position.market_value if basis == "market_value" else None


def _weight_label(
    portfolio: rp.Portfolio, basis: rp.Basis | None, template_stated_nav: bool
) -> WeightLabel | None:
    if basis == "market_value":
        return "% Priced MV"
    if basis == "stated_weight":
        if template_stated_nav or any(
            field == "weight" and folded(header) in {"pct nav", "pct_nav", "% nav"}
            for field, header in portfolio.columns_found
        ):
            return "% NAV (template stated)"
        return "% Stated Weight"
    return None


def _issuer_holding(
    key: str,
    matched: Sequence[tuple[rp.Position, set[rp.MatchedBy]]],
    basis: rp.Basis | None,
    total: Decimal,
    label: WeightLabel | None,
) -> IssuerHolding:
    figures = [
        figure for position, _ in matched if (figure := _figure(position, basis)) is not None
    ]
    missing = len(matched) - len(figures) if basis is not None else 0
    weight = sum(figures, Decimal(0)) if figures else None
    if weight is not None and basis == "market_value":
        weight = rp._DIVISION.divide(weight * 100, total)
    methods = {method for _, by in matched for method in by}
    return IssuerHolding(
        issuer_key=key,
        positions=tuple(position for position, _ in matched),
        weight=weight,
        weight_label=label,
        matched_by=tuple(method for method in _MATCH_ORDER if method in methods),
        unweighted_positions=missing,
        partial_weight=label is not None and missing > 0,
    )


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
    for position in positions:
        claimants = claims.get(id(position), {})
        if len(claimants) > 1:
            ambiguous.append(AmbiguousPosition(position.row, position.borrower, tuple(claimants)))
        elif claimants:
            key, methods = next(iter(claimants.items()))
            matched.setdefault(key, []).append((position, methods))
        else:
            uncovered.append(position)

    basis, total = rp._basis(portfolio)
    label = _weight_label(portfolio, basis, template_stated_nav)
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
        compliance_counts={state: counts[state] for state in _STATE_RANK},
    )


def portfolio_content_sha256(portfolio: rp.Portfolio) -> str:
    content: object
    if portfolio.sources:
        content = sorted((source.name, source.sha256) for source in portfolio.sources)
    else:
        content = rp._plain((portfolio.key, portfolio.as_of, portfolio.positions))
    serialized = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _hydrate_ref(portfolio: rp.Portfolio, ref: PortfolioRef) -> PortfolioRef:
    return replace(
        ref,
        as_of=portfolio.as_of,
        stored_at=portfolio.stored_at,
        content_sha256=portfolio_content_sha256(portfolio),
    )


def load_portfolio_ref(
    standing_store: rp.Store, ref: PortfolioRef, *, run_store: rp.Store | None = None
) -> tuple[rp.Portfolio, PortfolioRef]:
    if ref.scope == "standing":
        store = standing_store
    elif ref.scope == "run":
        if run_store is None:
            raise ValueError("a run store is required to load a run portfolio")
        store = run_store
    else:
        raise ValueError(f"unsupported portfolio scope: {ref.scope!r}")
    portfolio = store.load(ref.key)
    return portfolio, _hydrate_ref(portfolio, ref)

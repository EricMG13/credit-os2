"""Versioned contracts shared by trust, valuation, and forecast consumers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import MISSING, dataclass, fields
from datetime import date
from decimal import Decimal, DecimalException, Inexact, InvalidOperation, localcontext
from types import UnionType
from typing import Final, Literal, Self, Union, get_args, get_origin, get_type_hints

from deploy_vii.model._cells import CONTEXT

SCHEMA_VERSION: Final = "1"
_FIELD_TYPES: dict[type[_Dto], dict[str, object]] = {}

DealStage = Literal["pre_launch", "marketed", "priced", "executed", "secondary"]
LegalDocumentsKind = Literal["executed", "draft", "summary_terms", "none"]
EvidenceBand = Literal["Full", "Working", "Preliminary", "Sparse"]
GroundingBand = Literal["Strong", "Moderate", "Weak", "Unusable", "Not Assessed"]
ReadinessBand = Literal["Ready", "Conditional", "Not Decidable"]
BlockerSeverity = Literal["blocking", "conditional"]

RatingBucket = Literal["IG", "BB", "B", "CCC"]
AssetClass = Literal["loan", "bond"]
SpreadMeasure = Literal["oas", "z_spread", "loan_margin", "discount_margin"]
ValuationBand = Literal["Very Cheap", "Cheap", "Fair", "Rich", "Very Rich", "Withheld"]
ScoreStatus = Literal["Full", "Provisional", "Not Scored"]
ActionBias = Literal[
    "Overweight",
    "Modest OW",
    "Marketweight",
    "Modest UW",
    "Underweight",
    "Avoid",
    "Buy",
    "Hold",
    "Sell",
    "Unclassified",
]


@dataclass(frozen=True, slots=True)
class _Dto:
    """Validate the declared field types and use the same names on the JSON wire."""

    def __post_init__(self) -> None:
        for name, annotation in _field_types(type(self)).items():
            value: object = getattr(self, name)
            _validate(value, annotation, name)
            if annotation is str and name != "locator" and type(value) is str and not value.strip():
                raise ValueError(f"{name} must be non-blank")

    def to_dict(self) -> dict[str, object]:
        """Encode nested DTOs as objects, tuples as arrays, and Decimals as strings."""
        return {name: _encode(getattr(self, name)) for name in _field_types(type(self))}

    @classmethod
    def from_dict(cls, data: object) -> Self:
        """Decode JSON data, applying declared defaults for absent optional keys."""
        if not isinstance(data, Mapping):
            raise TypeError(f"{cls.__name__} must be a JSON object")
        annotations = _field_types(cls)
        required = {
            field.name
            for field in fields(cls)
            if field.default is MISSING and field.default_factory is MISSING
        }
        if required.difference(data) or data.keys() - annotations.keys():
            raise ValueError(f"{cls.__name__} has missing required keys or unknown keys")
        values = {name: _decode(value, annotations[name], name) for name, value in data.items()}
        constructor: Callable[..., Self] = cls
        return constructor(**values)


def _field_types(dto: type[_Dto]) -> dict[str, object]:
    if dto not in _FIELD_TYPES:
        hints = get_type_hints(dto)
        _FIELD_TYPES[dto] = {field.name: hints[field.name] for field in fields(dto)}
    return _FIELD_TYPES[dto]


def _validate(value: object, annotation: object, name: str) -> None:
    origin = get_origin(annotation)
    if origin in (Union, UnionType):  # The contracts use unions only for T | None.
        if value is not None:
            _validate(value, get_args(annotation)[0], name)
    elif origin is tuple:
        if type(value) is not tuple:
            raise ValueError(f"{name} must be a tuple")
        item_type = get_args(annotation)[0]
        for index, item in enumerate(value):
            _validate(item, item_type, f"{name}[{index}]")
    else:
        _validate_scalar(value, annotation, name)


def _validate_scalar(value: object, annotation: object, name: str) -> None:
    if get_origin(annotation) is Literal:
        choices = get_args(annotation)
        if type(value) is not str or value not in choices:
            raise ValueError(f"{name} must be one of {choices}")
    elif type(value) is not annotation:
        raise ValueError(f"{name} must have type {annotation}")
    elif type(value) is Decimal and not value.is_finite():
        raise ValueError(f"{name} must be finite")
    elif type(value) is int and value < 0:
        raise ValueError(f"{name} must be non-negative")


def _encode(value: object) -> object:
    if isinstance(value, _Dto):
        return value.to_dict()
    if isinstance(value, tuple):
        return [_encode(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    return value


def _decode(value: object, annotation: object, name: str) -> object:
    origin = get_origin(annotation)
    if origin in (Union, UnionType) and value is not None:
        return _decode(value, get_args(annotation)[0], name)
    if origin is tuple:
        if isinstance(value, list):
            item_type = get_args(annotation)[0]
            return tuple(
                _decode(item, item_type, f"{name}[{index}]") for index, item in enumerate(value)
            )
        raise ValueError(f"{name} must be a JSON array")
    if isinstance(annotation, type) and issubclass(annotation, _Dto):
        return annotation.from_dict(value)
    if annotation is Decimal:
        if isinstance(value, str):
            try:
                return Decimal(value, context=CONTEXT.copy())
            except InvalidOperation as exc:
                raise ValueError(f"{name} must be a decimal string") from exc
        raise ValueError(f"{name} must be a decimal string")
    return value


def _require_iso_date(value: str, name: str) -> None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a calendar date in YYYY-MM-DD form") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{name} must be a calendar date in YYYY-MM-DD form")


@dataclass(frozen=True, slots=True)
class ReadinessBlocker(_Dto):
    id: str
    item: str
    severity: BlockerSeverity
    module: str
    locator: str


@dataclass(frozen=True, slots=True)
class EvidenceAxisDto(_Dto):
    deal_stage: DealStage
    band: EvidenceBand
    core_present: int
    core_due: int
    supp_present: int
    supp_due: int
    solvency_core_ok: bool
    not_yet_due: tuple[str, ...] = ()
    missing_due: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.core_present > self.core_due or self.supp_present > self.supp_due:
            raise ValueError("Evidence present counts must not exceed their due counts")


@dataclass(frozen=True, slots=True)
class GroundingAxisDto(_Dto):
    band: GroundingBand
    assessable: int
    verified_assessable: int
    critical_errors: int
    material_errors: int
    minor_errors: int
    expected_absences: int = 0
    insufficient_info_disclosures: int = 0

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.verified_assessable > self.assessable:
            raise ValueError("verified_assessable must not exceed assessable")


@dataclass(frozen=True, slots=True)
class ReadinessAxisDto(_Dto):
    band: ReadinessBand
    blocking_count: int
    conditional_count: int
    blockers: tuple[ReadinessBlocker, ...] = ()


@dataclass(frozen=True, slots=True)
class TrustStripDto(_Dto):
    schema_version: Literal["1"]
    evidence: EvidenceAxisDto | None
    grounding: GroundingAxisDto
    readiness: ReadinessAxisDto
    legacy_archive: bool = False


@dataclass(frozen=True, slots=True)
class InstrumentDto(_Dto):
    issuer_id: str
    instrument_id: str
    currency: str
    rating_bucket: RatingBucket
    seniority_bucket: str
    asset_class: AssetClass
    spread_measure: SpreadMeasure
    spread_bps: Decimal | None
    price: Decimal | None
    tenor_years: Decimal | None
    outstanding_face_usd: Decimal | None
    tenor_band: str
    isin: str | None = None
    figi: str | None = None

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.tenor_years is not None and self.tenor_years <= 0:
            raise ValueError("tenor_years must be positive when supplied")


@dataclass(frozen=True, slots=True)
class PrimaryTalkRangeDto(_Dto):
    tight_spread_bps: Decimal
    wide_spread_bps: Decimal
    price_high: Decimal
    price_low: Decimal
    tenor_years: Decimal

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.tenor_years <= 0:
            raise ValueError("tenor_years must be positive")


@dataclass(frozen=True, slots=True)
class PeerCohortDto(_Dto):
    currency: str
    rating_bucket: RatingBucket
    seniority_bucket: str
    asset_class: AssetClass
    spread_measure: SpreadMeasure
    tenor_band: str
    representatives: tuple[InstrumentDto, ...]
    median_spread_bps: Decimal | None
    peer_issuer_count: int


@dataclass(frozen=True, slots=True, kw_only=True)
class CreditScoreSummaryDto(_Dto):
    status: ScoreStatus
    scored_count: int
    total_factors: int = 17
    composite_score: Decimal | None
    liquidity_scored: bool
    maturity_scored: bool
    missing_core_factors: tuple[str, ...] = ()
    risk_floor_applied: bool = False

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.scored_count > self.total_factors:
            raise ValueError("scored_count must not exceed total_factors")


@dataclass(frozen=True, slots=True)
class ValuationResultDto(_Dto):
    instrument_id: str
    valuation_band: ValuationBand
    wide_band: ValuationBand | None = None
    spread_diff_bps: Decimal | None = None
    wide_diff_bps: Decimal | None = None
    indicative_badge: str | None = None
    withheld_reason: str | None = None
    peer_issuer_count: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class CohortProposalDto(_Dto):
    instrument_id: str
    uncapped_call: str
    mandate_adjusted_call: str | None = None
    mandate_cap_reason: str | None = None
    valuation: ValuationResultDto
    credit_score: CreditScoreSummaryDto
    action_bias: ActionBias = "Unclassified"
    provisional: bool = False
    indicative_badge: str | None = None


@dataclass(frozen=True, slots=True)
class ForecastPeriodDto(_Dto):
    period_label: str
    period_end_date: str
    ebitda: Decimal | None
    cash_interest: Decimal | None
    cash_tax: Decimal | None
    working_capital: Decimal | None
    tax_wc_legacy: Decimal | None
    capex: Decimal | None
    fcf: Decimal | None
    ending_cash: Decimal | None
    revolver_drawn: Decimal | None
    revolver_available: Decimal | None
    total_liquidity: Decimal | None
    net_leverage: Decimal | None

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        _require_iso_date(self.period_end_date, "period_end_date")
        if self.cash_tax is None or self.working_capital is None or self.tax_wc_legacy is None:
            return
        with localcontext(CONTEXT) as exact:
            exact.traps[Inexact] = True
            try:
                combined = exact.add(self.cash_tax, self.working_capital)
            except DecimalException as exc:
                raise ValueError("cash_tax + working_capital must be exact at 38 digits") from exc
        if self.tax_wc_legacy != combined:
            raise ValueError("tax_wc_legacy must equal cash_tax + working_capital")


@dataclass(frozen=True, slots=True)
class IntraperiodLiquidityEventDto(_Dto):
    event_date: str
    quarter_end_date: str
    description: str
    draw_amount: Decimal
    projected_available_liquidity: Decimal
    breaches_minimum: bool
    minimum_liquidity_threshold: Decimal | None = None

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        _require_iso_date(self.event_date, "event_date")
        _require_iso_date(self.quarter_end_date, "quarter_end_date")

    @property
    def cash_before_draw(self) -> Decimal | None:
        if self.minimum_liquidity_threshold is None:
            return None
        with localcontext(CONTEXT):
            return self.minimum_liquidity_threshold - self.draw_amount


@dataclass(frozen=True, slots=True)
class ForecastRunwayDto(_Dto):
    schema_version: Literal["1"]
    issuer_id: str
    run_folder: str
    currency: str
    unit: str
    case_name: str
    periods: tuple[ForecastPeriodDto, ...]
    intraperiod_events: tuple[IntraperiodLiquidityEventDto, ...] = ()
    minimum_liquidity: Decimal | None = None
    first_breach_date: str | None = None
    sandbox_recalculated: bool = False

    def __post_init__(self) -> None:
        _Dto.__post_init__(self)
        if self.first_breach_date is not None:
            _require_iso_date(self.first_breach_date, "first_breach_date")

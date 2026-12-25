"""Dated, issuer-bound market input for deterministic delivery valuation."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, NoReturn, Self

from pydantic import BeforeValidator, Field, StringConstraints, ValidationError, model_validator

from deploy_vii.context import DealTerm, RunContext, amount, effective_deal_stage
from deploy_vii.contracts import Contract
from deploy_vii.inputs.portfolio_export import FIGI
from deploy_workflow.coverage_vocabulary import DURABLE_TRANCHE_PREFIXES
from deploy_workflow.cp2_scorecard import ScorecardError, parse_scorecard
from deploy_workflow.prose_checks import ISO_4217
from deploy_workflow.recommendation import cohort_instrument_proposal, credit_score_summary
from deploy_workflow.valuation_engine import (
    AssetClass,
    CohortProposalDto,
    InstrumentDto,
    PrimaryTalkRangeDto,
    RatingBucket,
    SpreadMeasure,
    ValuationResultDto,
    build_peer_cohort,
    value_instrument,
)

VALUATION_MARKET_FILENAME = "valuation-market.json"
_MAX_BYTES = 1 << 20
_PLAIN_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
_MEASURES = {"loan": {"loan_margin", "discount_margin"}, "bond": {"oas", "z_spread"}}
_LOG = logging.getLogger(__name__)


def _decimal(value: object) -> Decimal:
    if not isinstance(value, str) or len(value) > 40 or not _PLAIN_DECIMAL.fullmatch(value):
        raise ValueError("expected a plain decimal string")
    number = Decimal(value)
    if len(number.as_tuple().digits) > 38:
        raise ValueError("more than 38 decimal digits")
    return number


def _observation_date(value: object) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("expected an observation date in YYYY-MM-DD form")
    return date.fromisoformat(value)


_Amount = Annotated[Decimal, BeforeValidator(_decimal)]
_Positive = Annotated[_Amount, Field(gt=0)]
_IssuerId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]*$", max_length=128)]
_InstrumentId = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$", max_length=128)
]
_SecurityId = Annotated[
    str,
    StringConstraints(
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$",
        max_length=128,
        strip_whitespace=True,
        to_upper=True,
    ),
]
_SubjectId = Annotated[
    str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9 ._:/-]*$", max_length=128)
]
_Seniority = Literal["first_lien", "second_lien", "senior_secured", "senior_unsecured"]
_TenorBand = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]?y$")]

_BLOOMBERG_LOAN_ID = re.compile(r"(BL[0-9]+)(?: CORP)?")
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_FIGI_PREFIX = DURABLE_TRANCHE_PREFIXES["figi"]
_BBG_PREFIX = DURABLE_TRANCHE_PREFIXES["bloomberg_id"]


def _bloomberg_loan_code(identifier: str) -> str | None:
    match = _BLOOMBERG_LOAN_ID.fullmatch(" ".join(identifier.upper().split()))
    return match[1] if match else None


def _instrument_keys(instrument_id: str) -> set[tuple[str, str]]:
    """Read typed durable keys and the recognized bare security identifiers."""
    prefix, colon, value = instrument_id.strip().upper().partition(":")
    if colon:
        if prefix.casefold() == _FIGI_PREFIX and FIGI.fullmatch(value):
            return {(_FIGI_PREFIX, value)}
        if prefix.casefold() == _BBG_PREFIX and value:
            return {(_BBG_PREFIX, _bloomberg_loan_code(value) or value)}
        return set()
    if code := _bloomberg_loan_code(prefix):
        return {(_BBG_PREFIX, code)}
    return {
        (kind, prefix)
        for kind, pattern in ((_FIGI_PREFIX, FIGI), ("isin", _ISIN))
        if pattern.fullmatch(prefix)
    }


class _Talk(Contract):
    tight_spread_bps: _Amount
    wide_spread_bps: _Amount
    price_high: _Positive
    price_low: _Positive
    tenor_years: _Positive

    @model_validator(mode="after")
    def ordered_endpoints(self) -> Self:
        if self.tight_spread_bps > self.wide_spread_bps or self.price_low > self.price_high:
            raise ValueError("price talk endpoints are out of order")
        return self


class _Tranche(Contract):
    issuer_id: _IssuerId
    instrument_id: _InstrumentId
    currency: str
    rating_bucket: RatingBucket
    seniority_bucket: _Seniority
    asset_class: AssetClass
    spread_measure: SpreadMeasure
    tenor_band: _TenorBand
    spread_bps: _Amount | None = None
    price: _Positive | None = None
    tenor_years: _Positive | None = None
    outstanding_face_usd: _Positive | None = None
    isin: _SecurityId | None = None
    figi: _SecurityId | None = None

    @model_validator(mode="after")
    def comparable_dimensions(self) -> Self:
        if self.currency not in ISO_4217 or self.spread_measure not in _MEASURES[self.asset_class]:
            raise ValueError("invalid currency or asset-class spread measure")
        return self

    def instrument(self) -> InstrumentDto:
        # Contract parsing has already converted the wire's exact strings to Decimals.
        return InstrumentDto(**self.model_dump(exclude={"primary_talk", "facility_id"}))

    def security_keys(self) -> set[tuple[str, str]]:
        return _instrument_keys(self.instrument_id) | {
            (kind, value)
            for kind, value in ((_FIGI_PREFIX, self.figi), ("isin", self.isin))
            if value is not None
        }

    def tenor_matches_band(self) -> bool:
        # The Ny wire supplies neither a rounding rule nor a maturity date for R15-9.
        return self.tenor_years == Decimal(self.tenor_band[:-1])


class _Subject(_Tranche):
    instrument_id: _SubjectId
    facility_id: _SubjectId | None = None
    primary_talk: _Talk | None = None

    @property
    def binding_id(self) -> str:
        return self.facility_id if self.facility_id is not None else self.instrument_id

    @model_validator(mode="after")
    def talk_basis(self) -> Self:
        if self.instrument_id != self.instrument_id.rstrip():
            raise ValueError("subject instrument ID must not end with whitespace")
        if self.facility_id is not None and self.facility_id != self.facility_id.rstrip():
            raise ValueError("subject facility ID must not end with whitespace")
        talk = self.primary_talk
        if talk is not None and (
            talk.tenor_years != self.tenor_years or self.spread_measure == "loan_margin"
        ):
            raise ValueError("price talk must match the tranche tenor and use DM or a bond measure")
        return self


class ValuationMarket(Contract):
    """One explicitly sourced observation date applies to every row in the extract."""

    schema_version: Literal["valuation-market/1"] = Field(alias="schema")
    issuer_id: _IssuerId
    observation_date: Annotated[date, BeforeValidator(_observation_date)]
    source: str = Field(min_length=1, max_length=240)
    subjects: list[_Subject] = Field(min_length=1, max_length=50)
    peers: list[_Tranche] = Field(max_length=500)

    @model_validator(mode="after")
    def identity_and_provenance(self) -> Self:
        if not self.source.isprintable() or self.source.strip() != self.source:
            raise ValueError("expected explicit, single-line observation provenance")
        if any(row.issuer_id != self.issuer_id for row in self.subjects) or any(
            row.issuer_id == self.issuer_id for row in self.peers
        ):
            raise ValueError("subject and peer issuer identities overlap or do not match")
        rows = (*self.subjects, *self.peers)
        for field, ids in (
            ("instrument ID", [row.instrument_id for row in rows]),
            ("subject facility ID", [row.binding_id for row in self.subjects]),
            ("ISIN", [row.isin for row in rows if row.isin is not None]),
            ("FIGI", [row.figi for row in rows if row.figi is not None]),
        ):
            if len(set(ids)) != len(ids):
                raise ValueError(f"duplicate {field}")
        seen: set[tuple[str, str]] = set()
        for peer in self.peers:
            keys = peer.security_keys()
            if not seen.isdisjoint(keys):
                raise ValueError("duplicate canonical peer identity")
            seen.update(keys)
        return self


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON key")
    return fields


def _invalid_constant(_: str) -> NoReturn:
    raise ValueError("non-finite JSON constant")


def load_valuation_market(raw: bytes, context: RunContext) -> ValuationMarket:
    """Read the selected extract using the verified issuer and the run's earliest date ceiling."""
    if len(raw) > _MAX_BYTES:
        raise ValueError("valuation-market.json exceeds 1 MiB")
    try:
        data: object = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_keys, parse_constant=_invalid_constant
        )
    except (ValueError, RecursionError) as error:
        raise ValueError("valuation-market.json is not strict UTF-8 JSON") from error
    try:
        market = ValuationMarket.model_validate(data)
    except ValidationError as error:
        raise ValueError("valuation-market.json does not match valuation-market/1") from error
    if market.issuer_id != context.identity.issuer_id:
        raise ValueError("valuation-market.json belongs to a different issuer")
    cutoff = context.run.cutoff or context.run.as_of
    ceiling = min(date.fromisoformat(context.run.as_of), date.fromisoformat(cutoff))
    if market.observation_date > ceiling:
        raise ValueError("valuation-market.json is later than the run as-of date or cutoff")
    return market


def _terms_conflict(row: _Subject, term: DealTerm) -> bool:
    asset_class, rank = term.instrument_dimensions()
    if (
        (asset_class is not None and asset_class != row.asset_class)
        or (rank is not None and rank != row.seniority_bucket)
        or (term.currency and term.currency != row.currency)
    ):
        return True
    tenor = amount(term.tenor_years)
    if tenor is not None and row.tenor_years is not None and tenor != row.tenor_years:
        return True
    talk = row.primary_talk
    return talk is not None and any(
        approved != "" and amount(approved) != observed
        for approved, observed in (
            (term.talk_spread_bps_low, talk.tight_spread_bps),
            (term.talk_spread_bps_high, talk.wide_spread_bps),
            (term.talk_oid_high, talk.price_high),
            (term.talk_oid_low, talk.price_low),
        )
    )


def _subject_hold(row: _Subject, context: RunContext) -> str | None:
    key = row.binding_id
    terms = [term for term in context.deal_terms if term.facility_id == key]
    if len(terms) > 1:
        return "Ambiguous Facility"
    if terms and _terms_conflict(row, terms[0]):
        return "Conflicting Facility Terms"
    # Quote rows bind the facility ID. Their prices and untyped spreads are separate observations.
    if not terms and not any(quote.facility_id == key for quote in context.quotes):
        return "Unmatched Facility"
    if row.tenor_years is None:
        return "Missing Tenor"
    return None if row.tenor_matches_band() else "Conflicting Tenor Band"


def _value_subject(
    row: _Subject, peers: list[InstrumentDto], context: RunContext, *, on_talk: bool
) -> ValuationResultDto:
    if reason := _subject_hold(row, context):
        return ValuationResultDto(row.instrument_id, "Withheld", withheld_reason=reason)
    subject = row.instrument()
    raw_talk = row.primary_talk if on_talk else None
    talk = PrimaryTalkRangeDto(**raw_talk.model_dump()) if raw_talk is not None else None
    return value_instrument(subject, build_peer_cohort(subject, peers), talk)


def _peer_instruments(market: ValuationMarket, context: RunContext) -> list[InstrumentDto]:
    loans = context.identity.loan_ids
    subject_keys = {key for row in market.subjects for key in row.security_keys()}
    subject_keys.update(
        (_FIGI_PREFIX, key.upper())
        for loan in loans
        if (key := loan.figi.strip()).isascii() and FIGI.fullmatch(key.upper())
    )
    subject_keys.update(
        (_BBG_PREFIX, code)
        for loan in loans
        if (code := _bloomberg_loan_code(loan.bloomberg_id)) is not None
    )
    return [
        row.instrument()
        for row in market.peers
        if subject_keys.isdisjoint(row.security_keys())
        and row.tenor_matches_band()
        and row.outstanding_face_usd is not None
    ]


def valuation_projection(
    context: RunContext, handoffs: Mapping[str, bytes], market_raw: bytes | None
) -> list[CohortProposalDto] | None:
    """Use sealed inputs after the caller applies the CP-3 instrument hold, if any."""
    cp2 = handoffs.get("CP-2")
    if market_raw is None or cp2 is None:
        return None
    try:
        market = load_valuation_market(market_raw, context)
    except ValueError as error:
        # A malformed authority withholds the projection while other delivery remains valid.
        _LOG.warning("Valuation projection withheld for %s: %s", context.identity.issuer_id, error)
        return None
    try:
        scorecard = parse_scorecard(cp2.decode("utf-8"))
    except (ScorecardError, UnicodeDecodeError):
        _LOG.warning(
            "Valuation projection withheld for %s: invalid CP-2 scorecard",
            context.identity.issuer_id,
        )
        return None
    if scorecard is None:
        return None
    credit = credit_score_summary(scorecard)
    peers = _peer_instruments(market, context)
    on_talk = context.run.run_type == "primary" and effective_deal_stage(context.run) in {
        "pre_launch",
        "marketed",
    }
    return [
        cohort_instrument_proposal(credit, _value_subject(row, peers, context, on_talk=on_talk))
        for row in market.subjects
    ]

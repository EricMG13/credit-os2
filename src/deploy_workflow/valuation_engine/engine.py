"""Issuer-balanced valuation using supplied, comparable market observations."""

from collections.abc import Sequence
from decimal import Context, Decimal, Inexact
from fractions import Fraction

from deploy_vii.model._cells import CONTEXT

from .dtos import (
    AssetClass,
    InstrumentDto,
    PeerCohortDto,
    PrimaryTalkRangeDto,
    RatingBucket,
    SpreadMeasure,
    ValuationBand,
    ValuationResultDto,
)

type _CohortKey = tuple[str, RatingBucket, str, AssetClass, SpreadMeasure, str]

_MISSING_RANK = Decimal("Infinity")


def _cohort_key(tranche: InstrumentDto) -> _CohortKey:
    return (
        tranche.currency,
        tranche.rating_bucket,
        tranche.seniority_bucket,
        tranche.asset_class,
        tranche.spread_measure,
        tranche.tenor_band,
    )


def _additive_context(left: Decimal, right: Decimal) -> Context:
    """Allow every decimal place, a carry and the extra place for a midpoint."""
    highest = max(left.adjusted(), right.adjusted())
    lowest = min(int(left.as_tuple().exponent), int(right.as_tuple().exponent))
    context = CONTEXT.copy()
    context.prec = max(context.prec, highest - lowest + 3)
    return context


def _difference(left: Decimal, right: Decimal) -> Decimal:
    return _additive_context(left, right).subtract(left, right)


def _representative_key(
    tranche: InstrumentDto, subject_tenor: Decimal | None
) -> tuple[Decimal, Decimal, str, str, str]:
    face, tenor = tranche.outstanding_face_usd, tranche.tenor_years
    size_rank = face.copy_negate() if face is not None else _MISSING_RANK
    distance = (
        _difference(tenor, subject_tenor).copy_abs()
        if tenor is not None and subject_tenor is not None
        else _MISSING_RANK
    )
    return size_rank, distance, tranche.isin or "", tranche.figi or "", tranche.instrument_id


def _median(levels: Sequence[Decimal]) -> Decimal | None:
    if not levels:
        return None
    ordered = sorted(levels)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    lower, upper = ordered[middle - 1], ordered[middle]
    context = _additive_context(lower, upper)
    return context.divide(context.add(lower, upper), Decimal(2))


def build_peer_cohort(subject: InstrumentDto, universe: Sequence[InstrumentDto]) -> PeerCohortDto:
    """Take one priced tranche per comparable peer issuer, in issuer ID order."""
    key = _cohort_key(subject)
    eligible = (
        peer
        for peer in universe
        if peer.issuer_id != subject.issuer_id
        and peer.spread_bps is not None
        and _cohort_key(peer) == key
    )
    by_issuer: dict[str, InstrumentDto] = {}
    for peer in sorted(eligible, key=lambda peer: _representative_key(peer, subject.tenor_years)):
        by_issuer.setdefault(peer.issuer_id, peer)
    representatives = tuple(by_issuer[issuer] for issuer in sorted(by_issuer))
    levels = [peer.spread_bps for peer in representatives if peer.spread_bps is not None]
    return PeerCohortDto(
        *key,
        representatives=representatives,
        median_spread_bps=_median(levels),
        peer_issuer_count=len(representatives),
    )


def _band(difference: Decimal | Fraction) -> ValuationBand:
    if difference > 100:
        return "Very Cheap"
    if difference > 40:
        return "Cheap"
    if difference >= -40:
        return "Fair"
    return "Rich" if difference >= -100 else "Very Rich"


def _decimal_difference(value: Fraction) -> Decimal:
    numerator, denominator = Decimal(value.numerator), Decimal(value.denominator)
    exact = CONTEXT.copy()
    # If the quotient terminates, the denominator's bit length bounds its decimal scale.
    digits = len(numerator.as_tuple().digits) + value.denominator.bit_length()
    exact.prec = max(exact.prec, digits)
    exact.traps[Inexact] = True
    try:
        return exact.divide(numerator, denominator)
    except Inexact:
        return CONTEXT.copy().divide(numerator, denominator)


def _endpoint(
    spread: Decimal, median: Decimal, *, price: Decimal | None = None, life: Decimal | None = None
) -> tuple[Decimal, ValuationBand]:
    if price is None or life is None:
        difference = _difference(spread, median)
        return difference, _band(difference)
    # Keep the OID quotient exact for the band test, including nonterminating decimals.
    oid = (100 - Fraction(price)) * 100 / Fraction(life)
    net = Fraction(spread) - Fraction(median) + oid
    return _decimal_difference(net), _band(net)


def _indicative(count: int, *, talk: bool) -> str | None:
    if count in (3, 4):
        suffix = ", Talk" if talk else ""
        return f"Indicative (n={count}{suffix})"
    return "Indicative (Talk)" if talk else None


def _withheld(subject: InstrumentDto, count: int, reason: str) -> ValuationResultDto:
    return ValuationResultDto(
        subject.instrument_id, "Withheld", withheld_reason=reason, peer_issuer_count=count
    )


def value_instrument(
    subject: InstrumentDto, cohort: PeerCohortDto, talk: PrimaryTalkRangeDto | None = None
) -> ValuationResultDto:
    """Value the observed spread or both talk endpoints against the comparable median."""
    measure = subject.spread_measure
    if cohort.spread_measure != measure or any(
        peer.spread_measure != measure for peer in cohort.representatives
    ):
        raise ValueError("Cohort spread_measure must match the subject's spread_measure")
    count, median = cohort.peer_issuer_count, cohort.median_spread_bps
    if (subject.tenor_years is not None and subject.tenor_years <= 0) or (
        talk is not None and talk.tenor_years <= 0
    ):
        return _withheld(subject, count, "Invalid Tenor")
    if count < 3 or median is None:
        return _withheld(subject, count, "Sparse Cohort")
    spread = talk.tight_spread_bps if talk is not None else subject.spread_bps
    if spread is None:
        return _withheld(subject, count, "Missing Spread")

    life = None
    if talk is not None and subject.asset_class == "loan" and measure == "discount_margin":
        life = min(talk.tenor_years, Decimal(3))
    tight_diff, tight_band = _endpoint(
        spread, median, price=talk.price_high if talk is not None else None, life=life
    )
    wide_diff, wide_band = (
        _endpoint(talk.wide_spread_bps, median, price=talk.price_low, life=life)
        if talk is not None
        else (None, None)
    )
    return ValuationResultDto(
        subject.instrument_id,
        tight_band,
        wide_band=wide_band,
        spread_diff_bps=tight_diff,
        wide_diff_bps=wide_diff,
        indicative_badge=_indicative(count, talk=talk is not None),
        peer_issuer_count=count,
    )

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, localcontext

import pytest

from deploy_workflow.rv_book import RvBookRead, RvRow, RvValue, TabRead
from deploy_workflow.valuation_engine import (
    InstrumentDto,
    PrimaryTalkRangeDto,
    SpreadMeasure,
    build_peer_cohort,
    value_instrument,
)
from react_frontend.coverage_engine import analytics, live_market, query_engine


@pytest.fixture
def subject() -> InstrumentDto:
    return InstrumentDto(
        issuer_id="subject",
        instrument_id="subject-1",
        currency="USD",
        rating_bucket="B",
        seniority_bucket="1L",
        asset_class="loan",
        spread_measure="discount_margin",
        spread_bps=Decimal(300),
        price=None,
        tenor_years=Decimal(5),
        outstanding_face_usd=Decimal(500_000_000),
        tenor_band="5y",
    )


def _peers(subject: InstrumentDto, count: int) -> tuple[InstrumentDto, ...]:
    return tuple(
        replace(
            subject, issuer_id=f"peer-{i}", instrument_id=f"peer-{i}-1", spread_bps=Decimal(300)
        )
        for i in range(count)
    )


def test_cohort_filters_every_dimension_and_missing_spreads(subject: InstrumentDto) -> None:
    (peer,) = _peers(subject, 1)
    other = replace(peer, issuer_id="other")
    cohort = build_peer_cohort(
        subject,
        [
            replace(subject, instrument_id="subject-2"),
            replace(other, currency="EUR"),
            replace(other, rating_bucket="BB"),
            replace(other, seniority_bucket="2L"),
            replace(other, asset_class="bond"),
            replace(other, spread_measure="loan_margin"),
            replace(other, tenor_band="3y"),
            replace(other, spread_bps=None),
            replace(peer, outstanding_face_usd=Decimal(600_000_000), spread_bps=None),
            peer,
        ],
    )
    assert cohort.representatives == (peer,)
    assert cohort.median_spread_bps == Decimal(300)
    assert cohort.peer_issuer_count == 1


def test_cohort_ranks_size_then_tenor_then_identifiers(subject: InstrumentDto) -> None:
    peer, other = _peers(subject, 2)
    winner = replace(peer, instrument_id="leg-b", tenor_years=Decimal("5.5"), isin="a", figi="a")
    candidates = [
        replace(
            winner,
            instrument_id="smaller",
            outstanding_face_usd=Decimal(1),
            tenor_years=Decimal(5),
        ),
        replace(winner, instrument_id="farther", tenor_years=Decimal(6), isin=""),
        replace(winner, instrument_id="unknown-tenor", tenor_years=None, isin=""),
        replace(winner, instrument_id="unknown-size", outstanding_face_usd=None),
        replace(winner, instrument_id="later-isin", isin="b"),
        replace(winner, instrument_id="later-figi", figi="b"),
        replace(winner, instrument_id="leg-c"),
        replace(winner, instrument_id="leg-d", tenor_years=Decimal("4.5")),
        winner,
        replace(other, spread_bps=Decimal(0)),
    ]
    for universe in (candidates, candidates[::-1]):
        cohort = build_peer_cohort(subject, universe)
        assert tuple(peer.instrument_id for peer in cohort.representatives) == ("leg-b", "peer-1-1")
        assert cohort.median_spread_bps == Decimal(150)


def test_cohort_midpoint_is_exact_and_ignores_ambient_precision(subject: InstrumentDto) -> None:
    first, second = _peers(subject, 2)
    with localcontext(prec=6):
        cohort = build_peer_cohort(
            subject,
            [
                replace(first, spread_bps=Decimal("300.00000000000000000000000000000000001")),
                replace(second, spread_bps=Decimal("300.00000000000000000000000000000000002")),
            ],
        )
    assert cohort.median_spread_bps == Decimal("300.000000000000000000000000000000000015")


@pytest.mark.parametrize(
    ("spread", "band"),
    [
        ("400.0000001", "Very Cheap"),
        ("400", "Cheap"),
        ("340.0000001", "Cheap"),
        ("340", "Fair"),
        ("260", "Fair"),
        ("259.9999999", "Rich"),
        ("200", "Rich"),
        ("199.9999999", "Very Rich"),
    ],
)
def test_direct_valuation_uses_unrounded_bands(
    subject: InstrumentDto, spread: str, band: str
) -> None:
    subject = replace(subject, spread_bps=Decimal(spread))
    cohort, result = analytics.cohort_valuation(subject, _peers(subject, 5))
    assert cohort.peer_issuer_count == 5
    assert result.valuation_band == band
    assert result.wide_band is None
    assert result.indicative_badge is None


@pytest.mark.parametrize(("count", "badge"), [(0, None), (2, None), (3, "Indicative (n=3)")])
def test_sparse_cohorts_withhold_below_three(
    subject: InstrumentDto, count: int, badge: str | None
) -> None:
    cohort = build_peer_cohort(subject, _peers(subject, count))
    result = value_instrument(subject, cohort)
    assert result.peer_issuer_count == count
    assert result.indicative_badge == badge
    if badge is None:
        assert result.valuation_band == "Withheld"
        assert result.withheld_reason == "Sparse Cohort"
        assert result.spread_diff_bps is None
    else:
        assert result.valuation_band == "Fair"
        assert result.spread_diff_bps == Decimal(0)


def test_missing_subject_spread_stays_missing(subject: InstrumentDto) -> None:
    cohort = build_peer_cohort(subject, _peers(subject, 3))
    result = value_instrument(replace(subject, spread_bps=None), cohort)
    assert result.valuation_band == "Withheld"
    assert result.withheld_reason == "Missing Spread"
    assert result.spread_diff_bps is None


def test_loan_talk_uses_the_shorter_life_and_preserves_both_endpoints(
    subject: InstrumentDto,
) -> None:
    talk = PrimaryTalkRangeDto(Decimal(315), Decimal(320), Decimal(99), Decimal(98), Decimal(2))
    cohort = build_peer_cohort(subject, _peers(subject, 3))
    result = value_instrument(replace(subject, spread_bps=None, tenor_years=None), cohort, talk)
    assert (result.spread_diff_bps, result.wide_diff_bps) == (Decimal(65), Decimal(120))
    assert (result.valuation_band, result.wide_band) == ("Cheap", "Very Cheap")
    assert result.indicative_badge == "Indicative (n=3, Talk)"


def test_repeating_loan_talk_differential_is_banded_before_rounding(subject: InstrumentDto) -> None:
    # The exact tight difference is just above 40 bps, even at a 38-digit output precision.
    talk = PrimaryTalkRangeDto(
        Decimal(340),
        Decimal(345),
        Decimal("99.9999999999999999999999999999999999999999"),
        Decimal(99),
        Decimal(3),
    )
    cohort = build_peer_cohort(subject, _peers(subject, 5))
    with localcontext(prec=6):
        result = value_instrument(subject, cohort, talk)
    assert result.valuation_band == "Cheap"
    assert result.wide_diff_bps == Decimal("78.333333333333333333333333333333333333")


def test_terminating_loan_talk_keeps_all_exact_digits(subject: InstrumentDto) -> None:
    talk = PrimaryTalkRangeDto(
        Decimal(340), Decimal(345), Decimal(f"99.{'9' * 36}"), Decimal(99), Decimal("2.56")
    )
    cohort = build_peer_cohort(subject, _peers(subject, 5))
    result = value_instrument(subject, cohort, talk)
    assert result.spread_diff_bps == Decimal(f"40.{'0' * 34}390625")
    assert result.valuation_band == "Cheap"


@pytest.mark.parametrize("invalid_on", ["subject", "talk"])
def test_either_supplied_tenor_can_withhold_talk(subject: InstrumentDto, invalid_on: str) -> None:
    talk = PrimaryTalkRangeDto(Decimal(315), Decimal(320), Decimal(99), Decimal(98), Decimal(3))
    cohort = build_peer_cohort(subject, _peers(subject, 3))
    object.__setattr__(subject if invalid_on == "subject" else talk, "tenor_years", Decimal(0))
    result = value_instrument(subject, cohort, talk)
    assert result.valuation_band == "Withheld"
    assert result.withheld_reason == "Invalid Tenor"
    assert (result.spread_diff_bps, result.wide_diff_bps, result.wide_band) == (None, None, None)


@pytest.mark.parametrize("measure", ["oas", "z_spread", "loan_margin"])
def test_other_talk_measures_do_not_get_an_oid_adjustment(
    subject: InstrumentDto, measure: SpreadMeasure
) -> None:
    subject = replace(
        subject, asset_class="loan" if measure == "loan_margin" else "bond", spread_measure=measure
    )
    talk = PrimaryTalkRangeDto(Decimal(340), Decimal(345), Decimal(99), Decimal(98), Decimal(2))
    cohort = build_peer_cohort(subject, _peers(subject, 4))
    result = value_instrument(subject, cohort, talk)
    assert (result.spread_diff_bps, result.wide_diff_bps) == (Decimal(40), Decimal(45))
    assert (result.valuation_band, result.wide_band) == ("Fair", "Cheap")


@pytest.mark.parametrize(
    ("oas", "z_spread", "expected"),
    [
        (Decimal(0), Decimal(424), Decimal(0)),
        (None, Decimal(424), Decimal(424)),
        (None, None, None),
    ],
)
def test_live_market_reads_direct_bond_spreads(
    oas: Decimal | None, z_spread: Decimal | None, expected: Decimal | None
) -> None:
    row = RvRow(
        "Desk",
        2,
        {
            "Asset Class": RvValue("Bond"),
            "OAS": RvValue(oas),
            "Z-Spread": RvValue(z_spread),
            "Mid": RvValue(Decimal(97)),
        },
    )
    now = datetime(2026, 12, 23, tzinfo=UTC)
    book = RvBookRead(now, (TabRead("Desk", "rows", (row,), {}, False, now, (), ()),))
    (leg,) = query_engine.rv_book_instruments(book)
    leg.update(key="bond-1", ratingBucket="B")
    instrument = live_market._recommendation_instrument(leg)
    assert instrument is not None
    assert instrument.level_bp == expected and instrument.price == Decimal(97)
    legacy = live_market._recommendation_instrument(leg, allow_direct_bond_spread=False)
    assert legacy is not None and legacy.level_bp is None

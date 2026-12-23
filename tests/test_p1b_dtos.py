"""C5 wire and validation contracts for trust, valuation, and liquidity forecasts."""

from __future__ import annotations

import ast
import json
import sys
from collections.abc import Iterator
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext
from importlib.util import resolve_name
from pathlib import Path

import pytest

from deploy_workflow import valuation_engine
from deploy_workflow.valuation_engine import (
    SCHEMA_VERSION,
    CohortProposalDto,
    CreditScoreSummaryDto,
    EvidenceAxisDto,
    ForecastPeriodDto,
    ForecastRunwayDto,
    GroundingAxisDto,
    InstrumentDto,
    IntraperiodLiquidityEventDto,
    PeerCohortDto,
    PrimaryTalkRangeDto,
    ReadinessAxisDto,
    ReadinessBlocker,
    TrustStripDto,
    ValuationBand,
    ValuationResultDto,
)


@pytest.fixture
def instrument() -> InstrumentDto:
    return InstrumentDto(
        issuer_id="peer-3",
        instrument_id="loan-3a",
        currency="USD",
        rating_bucket="B",
        seniority_bucket="first_lien",
        asset_class="loan",
        spread_measure="discount_margin",
        spread_bps=Decimal("341.66666666666666666666666666666666667"),
        price=None,
        tenor_years=Decimal("5.00"),
        outstanding_face_usd=Decimal("600000000.00"),
        tenor_band="5y",
        figi="BBG000000001",
    )


@pytest.fixture
def period() -> ForecastPeriodDto:
    return ForecastPeriodDto(
        period_label="FY2028 Q1",
        period_end_date="2027-09-30",
        ebitda=None,
        cash_interest=Decimal("0.0863"),
        cash_tax=Decimal("1000000000000000000000000000000000.01"),
        working_capital=Decimal("-1000000000000000000000000000000000.00"),
        tax_wc_legacy=Decimal("0.01"),
        capex=Decimal("-0.0000"),
        fcf=Decimal("5.0000"),
        ending_cash=Decimal("30.0000"),
        revolver_drawn=Decimal("30.0863"),
        revolver_available=None,
        total_liquidity=Decimal("49.9137"),
        net_leverage=Decimal("1.2344501"),
    )


def _json_object(payload: dict[str, object]) -> dict[str, object]:
    return json.loads(json.dumps(payload, allow_nan=False))


def test_trust_strip_round_trip() -> None:
    blocker = ReadinessBlocker(
        "executed-terms", "Executed credit agreement pending", "conditional", "CP-4", "L41"
    )
    trust = TrustStripDto(
        SCHEMA_VERSION,
        EvidenceAxisDto("marketed", "Preliminary", 4, 4, 0, 4, True, ("Final pricing",)),
        GroundingAxisDto("Strong", 16, 15, 0, 0, 0, 2, 2),
        ReadinessAxisDto("Conditional", 0, 1, (blocker,)),
        legacy_archive=True,
    )
    wire = _json_object(trust.to_dict())
    assert wire["schema_version"] == "1"
    assert wire["readiness"] == {
        "band": "Conditional",
        "blocking_count": 0,
        "conditional_count": 1,
        "blockers": [
            {
                "id": "executed-terms",
                "item": "Executed credit agreement pending",
                "severity": "conditional",
                "module": "CP-4",
                "locator": "L41",
            }
        ],
    }
    assert TrustStripDto.from_dict(wire) == trust
    with pytest.raises(ValueError, match="schema_version"):
        TrustStripDto.from_dict({**wire, "schema_version": "2"})


def test_instrument_and_cohort_round_trip(instrument: InstrumentDto) -> None:
    wire = _json_object(instrument.to_dict())
    assert wire["spread_bps"] == "341.66666666666666666666666666666666667"
    assert wire["tenor_years"] == "5.00"
    assert wire["price"] is None
    decoded = InstrumentDto.from_dict(wire)
    assert decoded == instrument
    assert decoded.tenor_years is not None
    assert decoded.tenor_years.as_tuple() == Decimal("5.00").as_tuple()

    cohort = PeerCohortDto(
        "USD",
        "B",
        "first_lien",
        "loan",
        "discount_margin",
        "5y",
        (instrument,),
        instrument.spread_bps,
        1,
    )
    cohort_wire = _json_object(cohort.to_dict())
    assert cohort_wire["representatives"] == [wire]
    assert PeerCohortDto.from_dict(cohort_wire) == cohort


@pytest.mark.parametrize("wide_band", [None, "Cheap"])
def test_valuation_result_round_trip(wide_band: ValuationBand | None) -> None:
    valuation = ValuationResultDto("loan-a", "Fair", wide_band=wide_band)
    wire = _json_object(valuation.to_dict())
    assert wire["wide_band"] == wide_band
    assert ValuationResultDto.from_dict(wire) == valuation


def test_valuation_result_wire_requires_json_object() -> None:
    with pytest.raises(TypeError, match="ValuationResultDto must be a JSON object"):
        ValuationResultDto.from_dict([])


@pytest.mark.parametrize("wide_band", [None, "Cheap"])
def test_proposal_round_trip(wide_band: ValuationBand | None) -> None:
    proposal = CohortProposalDto(
        instrument_id="loan-a",
        uncapped_call="Hold to Buy" if wide_band else "Hold",
        mandate_adjusted_call="Hold",
        mandate_cap_reason="Issuer limit",
        valuation=ValuationResultDto(
            "loan-a",
            "Fair",
            wide_band=wide_band,
            spread_diff_bps=Decimal("0.00"),
            wide_diff_bps=Decimal("43.333333333333333333333333333333333333") if wide_band else None,
            indicative_badge="Indicative (Talk)",
            peer_issuer_count=5,
        ),
        credit_score=CreditScoreSummaryDto(
            status="Provisional",
            scored_count=9,
            composite_score=Decimal("3.00"),
            liquidity_scored=True,
            maturity_scored=True,
        ),
        action_bias="Hold",
        provisional=True,
    )
    decoded = CohortProposalDto.from_dict(_json_object(proposal.to_dict()))
    assert decoded == proposal
    assert decoded.credit_score.total_factors == 17
    assert decoded.valuation.spread_diff_bps is not None
    assert decoded.valuation.spread_diff_bps.as_tuple() == Decimal("0.00").as_tuple()
    assert decoded.valuation.withheld_reason is None


def test_forecast_round_trip_distinguishes_missing_from_zero(period: ForecastPeriodDto) -> None:
    event = IntraperiodLiquidityEventDto(
        event_date="2027-09-15",
        quarter_end_date="2027-09-30",
        description="Contractual maturity",
        draw_amount=Decimal("35.0000"),
        projected_available_liquidity=Decimal("15.00"),
        breaches_minimum=False,
    )
    runway = ForecastRunwayDto(
        schema_version=SCHEMA_VERSION,
        issuer_id="subject",
        run_folder="synthetic-run",
        currency="USD",
        unit="millions",
        case_name="Baseline",
        periods=(period,),
        intraperiod_events=(event,),
    )
    wire = _json_object(runway.to_dict())
    assert wire["schema_version"] == "1"
    assert wire["periods"] == [
        {
            "period_label": "FY2028 Q1",
            "period_end_date": "2027-09-30",
            "ebitda": None,
            "cash_interest": "0.0863",
            "cash_tax": "1000000000000000000000000000000000.01",
            "working_capital": "-1000000000000000000000000000000000.00",
            "tax_wc_legacy": "0.01",
            "capex": "-0.0000",
            "fcf": "5.0000",
            "ending_cash": "30.0000",
            "revolver_drawn": "30.0863",
            "revolver_available": None,
            "total_liquidity": "49.9137",
            "net_leverage": "1.2344501",
        }
    ]
    decoded = ForecastRunwayDto.from_dict(wire)
    assert decoded == runway
    assert decoded.periods[0].revolver_available is None
    assert decoded.periods[0].capex is not None
    assert decoded.periods[0].capex.as_tuple() == Decimal("-0.0000").as_tuple()
    assert decoded.intraperiod_events[0].draw_amount.as_tuple() == Decimal("35.0000").as_tuple()


def test_forecast_round_trip_preserves_zero_availability(period: ForecastPeriodDto) -> None:
    reported = replace(period, revolver_available=Decimal("0.0000"))
    wire = _json_object(reported.to_dict())
    assert wire["revolver_available"] == "0.0000"
    assert ForecastPeriodDto.from_dict(wire).revolver_available == Decimal("0")


@pytest.mark.parametrize("bad", [Decimal("NaN"), Decimal("sNaN"), Decimal("Infinity"), 3.5])
def test_instrument_rejects_non_finite_or_non_decimal_spread(
    instrument: InstrumentDto, bad: object
) -> None:
    with pytest.raises(ValueError, match="spread_bps"):
        replace(instrument, spread_bps=bad)


@pytest.mark.parametrize("bad", ["NaN", "-Infinity", "invalid", 340, 340.0, True])
def test_instrument_wire_rejects_invalid_or_untyped_decimal(
    instrument: InstrumentDto, bad: object
) -> None:
    with pytest.raises(ValueError, match="spread_bps"):
        InstrumentDto.from_dict({**instrument.to_dict(), "spread_bps": bad})


def test_instrument_wire_refuses_unknown_fields_and_defaults_optional_ids(
    instrument: InstrumentDto,
) -> None:
    wire = instrument.to_dict()
    del wire["isin"]
    assert InstrumentDto.from_dict(wire).isin is None
    with pytest.raises(ValueError, match="unknown keys"):
        InstrumentDto.from_dict({**wire, "unrecognized": "value"})
    del wire["spread_bps"]
    with pytest.raises(ValueError, match="missing required keys"):
        InstrumentDto.from_dict(wire)


def test_instrument_refuses_invalid_enum_and_blank_issuer(instrument: InstrumentDto) -> None:
    with pytest.raises(ValueError, match="spread_measure"):
        replace(instrument, spread_measure="margin")
    with pytest.raises(ValueError, match="issuer_id"):
        replace(instrument, issuer_id=" \t")


def test_instrument_and_price_talk_reject_nonpositive_tenor(instrument: InstrumentDto) -> None:
    with pytest.raises(ValueError, match="tenor_years"):
        replace(instrument, tenor_years=Decimal("0"))
    with pytest.raises(ValueError, match="tenor_years"):
        PrimaryTalkRangeDto(
            Decimal("325"), Decimal("350"), Decimal("99.5"), Decimal("99"), Decimal("-1")
        )
    assert replace(instrument, tenor_years=None).tenor_years is None


@pytest.mark.parametrize("count", [-1, True])
def test_counts_are_nonnegative_integers(count: int) -> None:
    with pytest.raises(ValueError, match="blocking_count"):
        ReadinessAxisDto("Conditional", count, 1)


def test_nested_collections_are_immutable() -> None:
    blocker = ReadinessBlocker("terms", "Final terms pending", "conditional", "CP-4", "")
    with pytest.raises(FrozenInstanceError):
        blocker.item = "Changed"
    with pytest.raises(ValueError, match="blockers must be a tuple"):
        ReadinessAxisDto("Conditional", 0, 1, [blocker])
    with pytest.raises(ValueError, match=r"blockers\[0\]"):
        ReadinessAxisDto("Conditional", 0, 1, ({"id": "terms"},))


def test_tax_and_working_capital_reconcile_exactly(period: ForecastPeriodDto) -> None:
    with localcontext() as ambient:
        ambient.prec = 5
        assert replace(period, tax_wc_legacy=Decimal("0.0100")).tax_wc_legacy == Decimal("0.01")
        with pytest.raises(ValueError, match="tax_wc_legacy"):
            replace(period, tax_wc_legacy=Decimal("0.00"))
    assert replace(period, tax_wc_legacy=None).tax_wc_legacy is None


def test_tax_wc_rejects_a_total_that_requires_rounding(period: ForecastPeriodDto) -> None:
    with pytest.raises(ValueError, match="must be exact at 38 digits"):
        replace(
            period,
            cash_tax=Decimal("9" * 38),
            working_capital=Decimal("0.01"),
            tax_wc_legacy=Decimal("9" * 38),
        )


def test_legacy_tax_wc_keeps_separate_values_missing(period: ForecastPeriodDto) -> None:
    legacy = replace(period, cash_tax=None, working_capital=None, tax_wc_legacy=Decimal("0.00"))
    actual = ForecastPeriodDto.from_dict(_json_object(legacy.to_dict()))
    assert (actual.cash_tax, actual.working_capital) == (None, None)
    assert actual.tax_wc_legacy is not None
    assert actual.tax_wc_legacy.as_tuple() == Decimal("0.00").as_tuple()


@pytest.mark.parametrize("bad", ["20270930", "2027-W39-4", "2027-02-29", "2027-09-30T00:00:00"])
def test_forecast_date_requires_canonical_calendar_date(
    period: ForecastPeriodDto, bad: str
) -> None:
    with pytest.raises(ValueError, match="period_end_date"):
        replace(period, period_end_date=bad)


def _direct_imports(path: Path, package: Path) -> Iterator[tuple[int, str]]:
    package_name = ".".join((valuation_engine.__name__, *path.relative_to(package).parts[:-1]))
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom):
            name = "." * node.level + (node.module or "")
            yield node.lineno, resolve_name(name, package_name)


def test_valuation_engine_layer_five_direct_imports() -> None:
    allowed_layer_five = (
        "deploy_workflow.confidence",
        "deploy_workflow.cp2_scorecard",
        "deploy_workflow.handoff_contract",
        "deploy_workflow.recommendation",
        "deploy_workflow.storage_core",
        "deploy_workflow.valuation_engine",
    )
    package = Path(valuation_engine.__file__).parent
    for path in package.rglob("*.py"):
        for lineno, name in _direct_imports(path, package):
            root = name.split(".")[0]
            allowed = root in sys.stdlib_module_names or root == "deploy_vii"
            assert allowed or any(
                name == module or name.startswith(f"{module}.") for module in allowed_layer_five
            ), (path, lineno, name)

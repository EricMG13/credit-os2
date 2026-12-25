from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from deploy_workflow.iq.feeds import SeriesId
    from deploy_workflow.iq.offers import SignedSheet


@pytest.fixture
def recorded_series() -> SeriesId:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    from deploy_workflow.iq.feeds import SeriesId

    return SeriesId("recorded_feed", "recorded_instrument", "spread", "bp", "USD")


def recorded_sheet() -> SignedSheet:
    """Recorded-form fixture: synthetic values written by hand, not read from any live feed.
    Scope: unit test only.
    """
    from deploy_workflow.iq.offers import AcceptedLine, DerivedLine, SignedSheet, SourcedLine

    return SignedSheet(
        sheet_id=1,
        signer_id=2,
        idea_id=3,
        version_n=1,
        state="signed",
        issuers=("id:p", "id:q"),
        lines=(
            SourcedLine("s1", "id:p", "spread", "bp"),
            AcceptedLine("a1"),
            DerivedLine("d1", "id:p", "spread", "bp", "difference", ("prior", "current")),
        ),
    )


def test_k11_offer_reasons(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.offers import (
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        offer_at_signing,
    )

    sheet = recorded_sheet()
    catalogue = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    no_live_feed = Offer(
        (
            NameOffer(
                "id:p",
                (LineOffer("s1", (), "no_live_feed"), LineOffer("d1", (), "derived")),
                None,
            ),
            NameOffer("id:q", (), "no_claim"),
        ),
        (LineOffer("a1", (), "not_checked"),),
    )
    assert offer_at_signing(sheet, ()) == no_live_feed
    assert offer_at_signing(sheet, catalogue, frozenset()) == no_live_feed

    live = frozenset({"recorded_feed"})
    assert offer_at_signing(replace(sheet, state="superseded"), catalogue, live) == Offer(
        (
            NameOffer(
                "id:p",
                (LineOffer("s1", (), "not_signed"), LineOffer("d1", (), "not_signed")),
                "not_signed",
            ),
            NameOffer("id:q", (), "not_signed"),
        ),
        (LineOffer("a1", (), "not_signed"),),
    )
    assert offer_at_signing(sheet, catalogue, live) == Offer(
        (
            NameOffer(
                "id:p",
                (LineOffer("s1", (recorded_series,), None), LineOffer("d1", (), "derived")),
                None,
            ),
            NameOffer("id:q", (), "no_claim"),
        ),
        (LineOffer("a1", (), "not_checked"),),
    )


def test_live_series_is_offered_for_its_claim_only(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.offers import (
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        SourcedLine,
        offer_at_signing,
    )

    sheet = replace(
        recorded_sheet(),
        issuers=("id:q", "id:p"),
        lines=(
            SourcedLine("s1", "id:p", "spread", "bp"),
            SourcedLine("s4", "id:q", "spread", "bp"),
            SourcedLine("s2", "id:p", "yield", "bp"),
            SourcedLine("s3", "id:p", "spread", "percent"),
        ),
    )
    catalogue = (
        CatalogueRow(
            "id:p", "spread", "bp", replace(recorded_series, feed_id="recorded_unwitnessed")
        ),
        CatalogueRow("id:p", "spread", "bp", recorded_series),
    )

    offer = offer_at_signing(sheet, catalogue, frozenset({"recorded_feed"}))

    assert offer.names == (
        NameOffer("id:q", (LineOffer("s4", (), "no_live_feed"),), None),
        NameOffer(
            "id:p",
            (
                LineOffer("s1", (recorded_series,), None),
                LineOffer("s2", (), "no_live_feed"),
                LineOffer("s3", (), "no_live_feed"),
            ),
            None,
        ),
    )
    assert offer.accepted == ()

    q_series = replace(recorded_series, instrument="recorded_instrument_q")
    catalogue_for_q = (CatalogueRow("id:q", "spread", "bp", q_series),)
    assert offer_at_signing(sheet, catalogue_for_q, frozenset({"recorded_feed"})) == Offer(
        (
            NameOffer("id:q", (LineOffer("s4", (q_series,), None),), None),
            NameOffer(
                "id:p",
                (
                    LineOffer("s1", (), "no_live_feed"),
                    LineOffer("s2", (), "no_live_feed"),
                    LineOffer("s3", (), "no_live_feed"),
                ),
                None,
            ),
        ),
        (),
    )


def test_derived_line_with_the_same_metric_and_unit_is_not_offered(
    recorded_series: SeriesId,
) -> None:
    from deploy_workflow.iq.feeds import Unmonitorable
    from deploy_workflow.iq.offers import (
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        SourcedLine,
        check_monitor,
        offer_at_signing,
    )

    sheet = recorded_sheet()
    catalogue = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    live = frozenset({"recorded_feed"})

    offer = offer_at_signing(sheet, catalogue, live)

    assert offer.names[0].lines == (
        LineOffer("s1", (recorded_series,), None),
        LineOffer("d1", (), "derived"),
    )
    with pytest.raises(Unmonitorable) as refused:
        check_monitor(sheet, 2, "id:p", "d1", recorded_series, catalogue, live)
    assert refused.value.code == "not_offered"

    sourced = replace(sheet, lines=(*sheet.lines[:2], SourcedLine("d1", "id:p", "spread", "bp")))
    assert offer_at_signing(sourced, catalogue, live) == Offer(
        (
            NameOffer(
                "id:p",
                (
                    LineOffer("s1", (recorded_series,), None),
                    LineOffer("d1", (recorded_series,), None),
                ),
                None,
            ),
            NameOffer("id:q", (), "no_claim"),
        ),
        (LineOffer("a1", (), "not_checked"),),
    )


def test_accepted_claim_is_not_checked_and_names_no_issuer(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.feeds import Unmonitorable
    from deploy_workflow.iq.offers import (
        AcceptedLine,
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        SourcedLine,
        check_monitor,
        offer_at_signing,
    )

    sheet = replace(
        recorded_sheet(),
        lines=(AcceptedLine("a2"), SourcedLine("s1", "id:p", "spread", "bp"), AcceptedLine("a1")),
    )
    catalogue = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    live = frozenset({"recorded_feed"})

    offer = offer_at_signing(sheet, catalogue, live)

    assert offer.names == (
        NameOffer("id:p", (LineOffer("s1", (recorded_series,), None),), None),
        NameOffer("id:q", (), "no_claim"),
    )
    assert offer.accepted == (
        LineOffer("a2", (), "not_checked"),
        LineOffer("a1", (), "not_checked"),
    )
    with pytest.raises(Unmonitorable) as refused:
        check_monitor(sheet, 2, "id:p", "a1", recorded_series, catalogue, live)
    assert refused.value.code == "not_offered"

    sourced = replace(sheet, lines=(*sheet.lines[:2], SourcedLine("a1", "id:q", "spread", "bp")))
    assert offer_at_signing(sourced, catalogue, live) == Offer(
        (
            NameOffer("id:p", (LineOffer("s1", (recorded_series,), None),), None),
            NameOffer("id:q", (LineOffer("a1", (), "no_live_feed"),), None),
        ),
        (LineOffer("a2", (), "not_checked"),),
    )


def test_sheet_not_signed_offers_nothing(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.offers import (
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        offer_at_signing,
    )

    sheet = recorded_sheet()
    catalogue = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    live = frozenset({"recorded_feed"})
    expected = Offer(
        (
            NameOffer(
                "id:p",
                (LineOffer("s1", (), "not_signed"), LineOffer("d1", (), "not_signed")),
                "not_signed",
            ),
            NameOffer("id:q", (), "not_signed"),
        ),
        (LineOffer("a1", (), "not_signed"),),
    )

    assert offer_at_signing(replace(sheet, state="superseded"), catalogue, live) == expected
    assert offer_at_signing(replace(sheet, state="withdrawn"), catalogue, live) == expected
    assert offer_at_signing(sheet, catalogue, live).names[0].lines[0] == LineOffer(
        "s1", (recorded_series,), None
    )


def test_two_measures_on_one_instrument_are_two_series(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.feeds import Unmonitorable
    from deploy_workflow.iq.offers import (
        CatalogueRow,
        LineOffer,
        NameOffer,
        Offer,
        check_monitor,
        offer_at_signing,
    )

    sheet = recorded_sheet()
    other_measure = replace(recorded_series, measure="discount_margin")
    catalogue = (
        CatalogueRow("id:p", "spread", "bp", other_measure),
        CatalogueRow("id:p", "spread", "bp", recorded_series),
    )
    live = frozenset({"recorded_feed"})

    offer = offer_at_signing(sheet, catalogue, live)

    line = offer.names[0].lines[0]
    assert line.claim_id == "s1"
    assert line.reason is None
    assert len(line.series) == 2
    assert set(line.series) == {other_measure, recorded_series}
    assert check_monitor(sheet, 2, "id:p", "s1", other_measure, catalogue, live) is None
    assert check_monitor(sheet, 2, "id:p", "s1", recorded_series, catalogue, live) is None

    one_measure = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    assert offer_at_signing(sheet, one_measure, live) == Offer(
        (
            NameOffer(
                "id:p",
                (LineOffer("s1", (recorded_series,), None), LineOffer("d1", (), "derived")),
                None,
            ),
            NameOffer("id:q", (), "no_claim"),
        ),
        (LineOffer("a1", (), "not_checked"),),
    )
    assert check_monitor(sheet, 2, "id:p", "s1", recorded_series, one_measure, live) is None
    with pytest.raises(Unmonitorable) as refused:
        check_monitor(sheet, 2, "id:p", "s1", other_measure, one_measure, live)
    assert refused.value.code == "not_offered"


def test_check_monitor_refusals(recorded_series: SeriesId) -> None:
    from deploy_workflow.iq.feeds import Unmonitorable
    from deploy_workflow.iq.offers import CatalogueRow, check_monitor

    signed = recorded_sheet()
    catalogue = (CatalogueRow("id:p", "spread", "bp", recorded_series),)
    live = frozenset({"recorded_feed"})
    withdrawn = replace(signed, state="withdrawn")
    unlisted = replace(signed, issuers=("id:q",))
    other_currency = replace(recorded_series, currency="EUR")

    for sheet, actor, issuer, claim, series, feeds, code in (
        (withdrawn, 4, "id:q", "missing", other_currency, live, "not_signer"),
        (withdrawn, 2, "id:q", "missing", other_currency, live, "not_signed"),
        (signed, 2, "id:q", "missing", other_currency, live, "unknown_claim"),
        (signed, 2, "id:q", "s1", recorded_series, live, "not_offered"),
        (unlisted, 2, "id:p", "s1", recorded_series, live, "not_offered"),
        (signed, 2, "id:p", "s1", other_currency, live, "not_offered"),
        (signed, 2, "id:p", "s1", recorded_series, frozenset(), "not_offered"),
    ):
        with pytest.raises(Unmonitorable) as refused:
            check_monitor(sheet, actor, issuer, claim, series, catalogue, feeds)
        assert refused.value.code == code

    assert check_monitor(signed, 2, "id:p", "s1", recorded_series, catalogue, live) is None

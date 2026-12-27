"""Frozen 30A comparison, valuation, and result visibility examples."""

import json
from dataclasses import asdict, replace
from decimal import Decimal
from fractions import Fraction

import pytest
from test_iq_20a_readiness import _update_run
from test_iq_20c_events_http import (
    A,
    B,
    C,
    D,
    E,
    F,
    _continue,
    _finish,
    _path,
    _set_authority,
    _start,
)
from test_iq_chat_v2_http import NOW, _j, _poll

from deploy_workflow.iq import chat, chat_store, event_serializer, typed_results
from deploy_workflow.iq import cohort_compare as cc
from deploy_workflow.recommendation import LimitReading
from deploy_workflow.reference_portfolios import Limit
from deploy_workflow.valuation_engine.dtos import (
    CreditScoreSummaryDto,
    InstrumentDto,
    PrimaryTalkRangeDto,
)
from proof import iq_seed

pytest_plugins = ["test_iq_20c_events_http"]

MEMBERS = (A, B, C, D, E, F)
IDS = ("syn-0417", "syn-0102", "syn-0233", "syn-0288", "syn-0351", "syn-0529")
INSTRUMENTS = dict(
    zip(
        IDS,
        ("syn-0417-tla", "syn-0102-tl", "syn-0233-tl", "syn-0288-tl", "syn-0351-tl", "syn-0529-tl"),
        strict=True,
    )
)
VALUES = ("4.2", "3.8", "4.5", "5.1", None, "3.6")
PERIOD = "LTM 2026-09-30"
SCOPE = "first_lien_term_loan"
DESK_TOKENS = (
    "Peer 3Y DM",
    "Peer Basis",
    "DM vs Peer",
    "RV Signal",
    "402.61",
    "398.27",
    "+61.53",
    "CHEAP",
    "WL-1",
)
UNAVAILABLE = {"error": "unavailable", "message": "Unavailable."}
DESK_REDACTION_CASES = (
    ('"Peer Basis": 137.46', "[redacted]"),
    ('"peer_basis": 120', "[redacted]"),
    ("4.2,+61.53", "[redacted]"),
    ("4.2,402.61", "[redacted]"),
    ("4.23,402.61", "[redacted]"),
    ("A,402.61", "[redacted]"),
    ("DM vs Peer (bp): +72.84", "[redacted]"),
    ("DM vs. Peer: +72.84", "[redacted]"),
    ("Peer 3Y DM | 417.25", "[redacted]"),
    (
        "| Issuer | Peer Basis | Net Leverage |\n|---|---|---|\n| A | 120 | 4.2x |",
        "| Issuer | [redacted] | Net Leverage |\n|---|---|---|\n| A | [redacted] | 4.2x |",
    ),
    ("Peer Basis is 120 bps", "[redacted]"),
    ("Peer Basis (bps): 120", "[redacted]"),
    ("peer_basis_bps: 120", "[redacted]"),
    ("host order:\nD, A, F", "[redacted]"),
    ("Desk watchlist:\n- ISS-A\n- ISS-B", "[redacted]"),
    ("Peer 3Y DM: 417.25, net leverage: 4.2x.", "[redacted]."),
    ("host order: D, A, F, B, E, C; net leverage: 4.2x.", "[redacted]; net leverage: 4.2x."),
    ("host_order: D, A, F, net leverage: 4.2x.", "[redacted]."),
    ("host order: id:ISS-A, id:ISS-B; net leverage: 4.2x.", "[redacted]; net leverage: 4.2x."),
    ("desk_rank are 120; rv_signal at 8", "[redacted]; [redacted]"),
    ("402.61 398.27 +61.53", "[redacted]"),
    ("_CHEAP_ RV_CHEAP CHEAP_1 WL-1", "[redacted]"),
    *(
        (token, "[redacted]")
        for token in (
            "402.61",
            "398.27",
            "+61.53",
            "CHEAP",
            "_CHEAP_",
            "RV_CHEAP",
            "CHEAP_1",
            "WL-1",
        )
    ),
    ("cheaper", "cheaper"),
    ("cheapest", "cheapest"),
    ("1402.61", "1402.61"),
    ("A is cheaper than B. Cheapest at 1402.61.", "A is cheaper than B. Cheapest at 1402.61."),
    ("1398.27 +61.530", "1398.27 +61.530"),
    ("12,398.27", "12,398.27"),
    ("123,402.61", "123,402.61"),
    ("swl-10", "swl-10"),
    ("DM vs Peer bps: +83.19", "[redacted]"),
    ("**Peer Basis** (bps): 137.46", "[redacted]"),
    ("*Peer Basis* (bps): 137.46", "[redacted]"),
    ("__Peer Basis__ (bps): 137.46", "[redacted]"),
    ("`Peer Basis` (bps): 137.46", "[redacted]"),
    ("DM vs Peer +72.84", "[redacted]"),
    ("Peer Basis of 120 bps", "[redacted]"),
    ("Peer Basis was 120 bps", "[redacted]"),
    ("**Peer Basis** – 120 bps", "[redacted]"),
    ("Peer Basis bps: 120", "[redacted]"),
    ("| Peer Basis | 120 | 135 |", "| [redacted] | [redacted] | [redacted] |"),
    (
        "| Issuer | Peer Basis bps | Net Leverage |\n|---|---|---|\n| A | 120 | 4.2x |",
        "| Issuer | [redacted] | Net Leverage |\n|---|---|---|\n| A | [redacted] | 4.2x |",
    ),
    ("| 1 | Peer Basis | 120 | 135 |", "| [redacted] | [redacted] | [redacted] | [redacted] |"),
    ("Peer 3Y DM | 463.19", "[redacted]"),
    ("Peer 3Y DM | 463.19, net leverage: 5.6x.", "[redacted]"),
    ("Desk watchlist:\n\n- ISS-A\n- ISS-B", "[redacted]"),
    ("Desk watchlist:\n\n- ISS-Z", "[redacted]"),
    ("**Host order**\n1. D\n2. A", "[redacted]"),
    ("Host order:\n\n1. D\n\n2. A\n\n3. F", "[redacted]"),
    ("Desk watchlist:\n• ISS-A\n• ISS-B", "[redacted]"),
    ("Desk-derived watchlist metadata:\n• ISS-A\n• ISS-B", "[redacted]"),
    ("Desk watchlist:\n- ISS-A\nISS-B\n\nEvidence remains.", "[redacted]\n\nEvidence remains."),
    ("**Host order**\n\n| Rank | Issuer |\n|---|---|\n| 1 | D |\n| 2 | A |", "[redacted]"),
    ("Host order:\n| Rank | Issuer |\n|---|---|\n| 1 | D |", "[redacted]"),
    ("### Host order\nD, A, F, B, E, C", "### [redacted]"),
    ("### Host order ###\nD, A, F, B, E, C", "### [redacted]"),
    (
        "- Peer Basis:\n  - 120 bps\n- Net leverage: 4.2x\n- Liquidity: USD 120m",
        "- [redacted]\n- Net leverage: 4.2x\n- Liquidity: USD 120m",
    ),
    (
        "- Cohort Peer Basis:\n  - 120 bps\n- Net leverage: 4.2x\n- Liquidity: USD 120m",
        "- [redacted]\n- Net leverage: 4.2x\n- Liquidity: USD 120m",
    ),
    (
        (
            "- Cohort Peer Basis:\n  - 120 bps\n\n  - 135 bps\n- Net leverage: 4.2x\n"
            "- Liquidity: USD 120m"
        ),
        "- [redacted]\n- Net leverage: 4.2x\n- Liquidity: USD 120m",
    ),
    ("Desk list: ISS-D, ISS-A, ISS-F", "[redacted]"),
    ("host order: 1: D, 2: A, 3: F", "[redacted]"),
    ("Host order: 1. D, 2. A, 3. F", "[redacted]"),
    ("Host order was 1. D; 2. A; 3. F", "[redacted]"),
    ("1,402.61", "1,402.61"),
    ("Peer Basis is 120 bps and net leverage is 4.2x.", "[redacted]."),
    ("host order: D, A, F, with net leverage of 4.2x.", "[redacted]."),
    ("**Peer Basis:** 137.46", "[redacted]"),
    ("Peer Basis is 120 bps and 135 bps.", "[redacted]."),
    ("Peer Basis is 120 bps for ISS-A and 135 bps at ISS-B.", "[redacted]."),
    ("host order: D, A, and F", "[redacted]"),
    (
        "Peer Basis: 120 | net leverage: 4.2x | liquidity: 100",
        "[redacted] | net leverage: 4.2x | liquidity: 100",
    ),
    (
        "Peer Basis is 120 bps | net leverage: 4.2x | liquidity: 100",
        "[redacted] | net leverage: 4.2x | liquidity: 100",
    ),
    ("Verified leverage 4.2x. Peer 3Y DM: 402.61", "Verified leverage 4.2x. [redacted]"),
    ("Peer 3Y DM: 417.25; net leverage: 4.2x.", "[redacted]; net leverage: 4.2x."),
    ("Peer Basis: '120; 135' | 137.46; Liquidity: USD 120m", "[redacted]; Liquidity: USD 120m"),
    ("Peer Basis: **120; 135**. Net leverage: 4.2x.", "[redacted]. Net leverage: 4.2x."),
    ("Peer Basis: ``120 `; 135``. Net leverage: 4.2x.", "[redacted]. Net leverage: 4.2x."),
    ("Peer Basis: (120; 135). Net leverage: 4.2x.", "[redacted]. Net leverage: 4.2x."),
    ("Peer Basis: (120; 135)\nEvidence remains.", "[redacted]\nEvidence remains."),
    ("Peer Basis: 120. Net leverage: 4.2x.", "[redacted]. Net leverage: 4.2x."),
    (
        "Desk watchlist:\n\nUnrelated evidence remains.",
        "[redacted]\n\nUnrelated evidence remains.",
    ),
    ("12,398.27 A,402.61", "[redacted]"),
    (
        "| Metric | Value | Desk Rank |\n|---|---|---|\n| Peer Basis | 120 | 1 |",
        "| Metric | Value | [redacted] |\n|---|---|---|\n| [redacted] | [redacted] | [redacted] |",
    ),
    (
        "| Rank | Metric | A | B |\n|---|---|---|---|\n| 1 | Peer Basis | 120 | 135 |",
        (
            "| Rank | Metric | A | B |\n|---|---|---|---|\n"
            "| [redacted] | [redacted] | [redacted] | [redacted] |"
        ),
    ),
    ("Peer Basis:\nNet leverage: 4.2x", "[redacted]\nNet leverage: 4.2x"),
    ("**Peer Basis**\nNet leverage is 4.2x.", "[redacted]\nNet leverage is 4.2x."),
    ("Peer\nBasis: 137.46\nNet leverage: 4.2x", "[redacted]\nNet leverage: 4.2x"),
    ("Peer Basis:\n  120 bps\n  135 bps", "[redacted]"),
    ("deskDerivedWatchlistMetadata: ISS-D, ISS-A, ISS-F", "[redacted]"),
    ("Peer Basis: 120 | net leverage: 4.2x", "[redacted] | net leverage: 4.2x"),
    ("Peer Basis: 120 | 4.2x net leverage", "[redacted] | 4.2x net leverage"),
    ("Peer Basis | 120 | 135", "[redacted]"),
    ("ISS-A | Peer Basis | 120", "[redacted]"),
    ("Desk watchlist:\nISS-A\nISS-B", "[redacted]"),
    ("The host order is:\n1. D\n2. A\n3. F", "[redacted]"),
    ("## 2. Host order\n1. D\n2. A", "## [redacted]"),
    ("### Host order\n\nD, A, F, B, E, C", "### [redacted]"),
    ("### Host order\n\nNet leverage is 4.2x.", "### [redacted]\n\nNet leverage is 4.2x."),
    ("Desk watchlist:\nISS-A\nISS-B\nNet leverage: 4.2x", "[redacted]\nNet leverage: 4.2x"),
    ("> Desk watchlist:\n> - ISS-A\n> - ISS-B", "> [redacted]"),
    ("Peer Basis for Acme Inc. is 120 bps.", "[redacted]."),
    ("Peer Basis for Acme Inc. Was 120 bps.", "[redacted]."),
    ("Peer Basis is approx. 120 bps.", "[redacted]."),
    ("Peer Basis: 120. **Net leverage:** 4.2x.", "[redacted]. **Net leverage:** 4.2x."),
    ("Host order: 1. D 2. A 3. F", "[redacted]"),
    ("desk rank: 1. Keep this evidence.", "[redacted]. Keep this evidence."),
    (
        "| Issuer | WL-1 | Net Leverage |\n|---|---|---|\n| A | 100 | 4.2x |",
        "| Issuer | [redacted] | Net Leverage |\n|---|---|---|\n| A | [redacted] | 4.2x |",
    ),
    (
        "> | Issuer | WL-1 | Net Leverage |\n> |---|---|---|\n> | A | 100 | 4.2x |",
        "> | Issuer | [redacted] | Net Leverage |\n> |---|---|---|\n> | A | [redacted] | 4.2x |",
    ),
    (
        "- Ranked against each peer\n- Basis: net debt / EBITDA",
        "- Ranked against each peer\n- Basis: net debt / EBITDA",
    ),
    ("Peer\u2011Basis: 120", "[redacted]"),
    ("WL\u20111", "[redacted]"),
)


@pytest.mark.parametrize("raw,expected", DESK_REDACTION_CASES)
def test_desk_redaction_preserves_adjacent_financial_evidence(raw, expected):
    assert cc.contains_desk_text(raw) is (raw != expected)
    assert cc.scrub_desk_text(raw) == expected
    assert not cc.contains_desk_text(expected)
    assert cc.scrub_desk_text(expected) == expected


def test_desk_item_without_children_preserves_the_next_sibling():
    raw = "- Peer Basis:\n- Net leverage: 4.2x"
    assert cc.scrub_desk_text(raw) == "- [redacted]\n- Net leverage: 4.2x"


def test_desk_fields_reject_watchlist_metadata_key():
    assert cc.contains_desk_fields({"deskDerivedWatchlistMetadata": "ISS-D"}) is True


def test_desk_table_preserves_other_columns_across_rows():
    raw = (
        "Issuer | DM vs. Peer (bp) | Net Leverage | desk_rank\r\n"
        "--- | ---: | --- | ---\r\n"
        "A | +72.84 | 4.2x | 1\r\n"
        "B | +21.15 | 3.5x | 2\r\n"
        "\r\nUnrelated evidence remains."
    )
    expected = (
        "Issuer | [redacted] | Net Leverage | [redacted]\r\n"
        "--- | ---: | --- | ---\r\n"
        "A | [redacted] | 4.2x | [redacted]\r\n"
        "B | [redacted] | 3.5x | [redacted]\r\n"
        "\r\nUnrelated evidence remains."
    )
    assert cc.scrub_desk_text(raw) == expected


def _cohort(ids=IDS):
    instruments = dict(zip(ids, INSTRUMENTS.values(), strict=True))
    target = cc.CohortTarget(
        "Net Leverage",
        PERIOD,
        "x",
        "ratio",
        ids[0],
        definition="net",
        currency="USD",
        instrument_scope=SCOPE,
        expected_instruments=instruments,
    )
    rows = [
        cc.CohortObservation(
            key,
            name,
            value,
            "Net Leverage",
            PERIOD,
            "x",
            definition="gross" if name == "F" else "net",
            currency="EUR" if name == "C" else "USD",
            instrument_id=instruments[key],
            instrument_scope=SCOPE,
            source_ref=f"source-{name}",
        )
        for key, name, value in zip(ids, "ABCDEF", VALUES, strict=True)
    ]
    return target, rows


def _compare(target, rows):
    return cc.build_cohort_comparison(target, [rows[i] for i in (3, 0, 5, 1, 4, 2)] + rows[6:])


def _assert_views(result, inclusive, peers):
    for actual, (value, count) in zip(
        (result.subject_included, result.peers_only), (inclusive, peers), strict=True
    ):
        assert (actual.median, actual.included_count) == (
            Decimal(value) if value is not None else None,
            count,
        )
        assert actual.withheld is (value is None)
        if value is None:
            assert (
                actual.withheld_reason
                == f"Withheld: fewer than three eligible rows ({count} eligible)."
            )


def test_k1_base_and_neutral_order():
    target, rows = _cohort()
    result = _compare(target, rows)
    assert [r.observation.issuer_name for r in result.rows] == list("ABCDEF")
    assert [(r.display, r.flag, r.eligible) for r in result.rows] == [
        ("4.2x", None, True),
        ("3.8x", None, True),
        ("4.5x", None, True),
        ("5.1x", None, True),
        ("Not recorded", None, False),
        ("3.6x", "Definition mismatch", False),
    ]
    assert result.rows[2].observation.currency == "EUR"
    assert result.to_payload()["rows"][4]["sourceRef"] == "source-E"
    assert result.to_payload()["order"] == "neutral"
    _assert_views(result, ("4.35", 4), ("4.5", 3))
    with pytest.raises(cc.CohortUnavailableError):
        cc.build_cohort_comparison(target, rows, entitled_issuers=set(IDS) - {IDS[4]})


@pytest.mark.parametrize(
    "index,changes,reason,median",
    [
        (1, {"period": "LTM 2026-06-30"}, "period", "4.5"),
        (
            2,
            {"instrument_id": "syn-0233-2l", "instrument_scope": "second_lien_loan"},
            "instrument",
            "4.2",
        ),
        (2, {"instrument_id": "syn-0233-2l"}, "instrument", "4.2"),
        (2, {"instrument_scope": "second_lien_loan"}, "instrument", "4.2"),
        (3, {"value": "510", "unit": "%"}, "unit", "4.2"),
        (1, {"definition": "covenant"}, "Definition mismatch", "4.5"),
        (1, {"metric": "Gross Leverage"}, "Definition mismatch", "4.5"),
    ],
)
def test_k1_independent_eligibility(index, changes, reason, median):
    target, rows = _cohort()
    rows[index] = replace(rows[index], **changes)
    result = _compare(target, rows)
    assert reason in result.rows[index].exclusion_reason
    assert [r.eligible for r in result.rows] == [i != index and i < 4 for i in range(6)]
    _assert_views(result, (median, 3), (None, 2))


@pytest.mark.parametrize("index,key,value", [(2, "currency", "EUR"), (3, "scale", "thousands")])
def test_k1_monetary_mismatch(index, key, value):
    target, rows = _cohort()
    target = replace(
        target, metric="Debt", quantity_family="monetary", unit="amount", scale="millions"
    )
    rows = [
        replace(row, metric="Debt", value=amount, unit="amount", currency="USD", scale="millions")
        for row, amount in zip(rows, ("420", "380", "450", "510", None, "360"), strict=True)
    ]
    more = {"value": "510000"} if key == "scale" else {}
    rows[index] = replace(rows[index], **{key: value}, **more)
    result = _compare(target, rows)
    assert key in result.rows[index].exclusion_reason
    assert result.rows[index].value == Decimal("510000" if key == "scale" else "450")
    _assert_views(result, ("420", 3), (None, 2))


@pytest.mark.parametrize(
    "changes,included,peers",
    [
        ({2: None}, ("4.2", 3), (None, 2)),
        ({1: None, 2: None}, (None, 2), (None, 1)),
        ({0: None}, ("4.5", 3), ("4.5", 3)),
        ({4: "0.0"}, ("4.2", 5), ("4.15", 4)),
    ],
)
def test_k1_thresholds_and_zero(changes, included, peers):
    target, rows = _cohort()
    for index, value in changes.items():
        rows[index] = replace(rows[index], value=value)
    result = _compare(target, rows)
    assert len(result.rows) == 6
    _assert_views(result, included, peers)


def test_k1_duplicates_and_conflicting_observations():
    target, rows = _cohort()
    base = _compare(target, rows)
    assert _compare(target, [*rows, rows[1]]) == base
    conflict = _compare(target, [*rows, replace(rows[1], value="4.9")])
    assert len(conflict.rows) == 6
    assert conflict.rows[1].exclusion_reason == "Conflicting issuer observations"
    _assert_views(conflict, ("4.5", 3), (None, 2))
    rows[0] = replace(rows[0], value=4.2)
    with pytest.raises(TypeError, match="exact decimals"):
        _compare(target, rows)


def _instrument(issuer, level, **overrides):
    return replace(
        InstrumentDto(
            issuer,
            f"instrument-{issuer}",
            "USD",
            "B",
            "first_lien",
            "loan",
            "discount_margin",
            Decimal(level),
            None,
            Decimal(5),
            Decimal(500),
            "5y",
        ),
        **overrides,
    )


def _valuation_inputs():
    subject = _instrument("syn-0417", "360")
    peers = [
        _instrument(f"syn-{n}", level) for n, level in enumerate((310, 325, 340, 360, 405), 1001)
    ]
    return subject, peers


def test_k2_one_representative_per_comparable_peer():
    subject, peers = _valuation_inputs()
    first = replace(peers[2], isin="SYNISIN0001")
    under = replace(
        first, instrument_id="smaller", spread_bps=Decimal(250), outstanding_face_usd=Decimal(499)
    )
    near = replace(first, instrument_id="farther", spread_bps=Decimal(280), tenor_years=Decimal(4))
    isin = replace(first, instrument_id="higher-isin", spread_bps=Decimal(280), isin="SYNISIN0002")
    same_issuer = replace(
        subject, instrument_id="INS-A2", spread_bps=Decimal(250), outstanding_face_usd=Decimal(900)
    )
    extra = [
        _instrument("syn-1006", 900, spread_measure="oas"),
        _instrument("syn-1007", 900, currency="EUR"),
    ]
    other_peers = [peers[0], peers[1], first, *peers[3:]]
    for universe in (peers, [*other_peers, under, near, isin, same_issuer], [*other_peers, *extra]):
        result = cc.value_cohort_instrument(subject, universe)
        assert tuple(r.spread_bps for r in result.cohort.representatives) == (
            310,
            325,
            340,
            360,
            405,
        )
        assert result.cohort.median_spread_bps == Decimal(340)
        assert result.valuation.peer_issuer_count == 5
        assert (result.valuation.valuation_band, result.valuation.spread_diff_bps) == (
            "Fair",
            Decimal(20),
        )
        assert result.valuation.indicative_badge is None


@pytest.mark.parametrize(
    "indices,band,badge,diff",
    [
        ((0, 4), "Withheld", None, None),
        ((0, 2, 4), "Fair", "Indicative (n=3)", Decimal(20)),
        ((0, 1, 3, 4), "Fair", "Indicative (n=4)", Decimal("17.5")),
    ],
)
def test_k2_sparse_counts(indices, band, badge, diff):
    subject, peers = _valuation_inputs()
    result = cc.value_cohort_instrument(subject, [peers[i] for i in indices])
    if len(indices) == 2:
        assert result.cohort.median_spread_bps is None
    assert result.valuation.peer_issuer_count == len(indices)
    assert (
        result.valuation.valuation_band,
        result.valuation.indicative_badge,
        result.valuation.spread_diff_bps,
    ) == (band, badge, diff)


@pytest.mark.parametrize(
    "spread,band,diff",
    [
        ("380", "Fair", "40"),
        ("380.01", "Cheap", "40.01"),
        ("300", "Fair", "-40"),
        ("299.99", "Rich", "-40.01"),
        ("440", "Cheap", "100"),
        ("440.01", "Very Cheap", "100.01"),
        ("240", "Rich", "-100"),
        ("239.99", "Very Rich", "-100.01"),
    ],
)
def test_k2_unrounded_bands(spread, band, diff):
    subject, peers = _valuation_inputs()
    result = cc.value_cohort_instrument(replace(subject, spread_bps=Decimal(spread)), peers)
    assert (result.valuation.valuation_band, result.valuation.spread_diff_bps) == (
        band,
        Decimal(diff),
    )


@pytest.mark.parametrize(
    "margin,price,band,exact",
    [
        ((375, 400), ("99.85", "99"), "Fair", (Fraction(40), Fraction(280, 3))),
        ((375, 400), ("99.8499", "99"), "Cheap", (Fraction(12001, 300), Fraction(280, 3))),
        ((325, 350), ("99.5", "99"), "Fair", (Fraction(5, 3), Fraction(130, 3))),
    ],
)
def test_k2_rational_talk(margin, price, band, exact):
    subject, peers = _valuation_inputs()
    talk = PrimaryTalkRangeDto(*map(Decimal, (*margin, *price, 5)))
    result = cc.value_cohort_instrument(subject, peers, talk)
    assert result.valuation.valuation_band == band
    assert (result.tight_diff_exact, result.wide_diff_exact) == exact


@pytest.mark.parametrize(
    "breach,outcome,adjusted",
    [
        ("Hard", "breached", "Hold"),
        ("Hard", "within", None),
        ("Soft", "breached", None),
    ],
)
def test_k2_hard_only_mandate_cap(breach, outcome, adjusted):
    subject, peers = _valuation_inputs()
    score = CreditScoreSummaryDto(
        status="Full",
        scored_count=17,
        composite_score=Decimal(2),
        liquidity_scored=True,
        maturity_scored=True,
    )
    talk = PrimaryTalkRangeDto(*map(Decimal, (325, 350, "99.5", 99, 5)))
    limit = Limit("source", 1, "concentration", "single issuer", "5%", breach, "6%", "-1%", "", "")
    result = cc.value_cohort_instrument(
        subject,
        peers,
        talk,
        proposal_inputs=cc.CohortProposalInputs(
            score, [LimitReading(limit, outcome, "Single issuer cap.")]
        ),
        readiness="Conditional",
    )
    assert result.proposal.uncapped_call == "Hold to Buy"
    assert result.proposal.mandate_adjusted_call == adjusted
    assert (result.call_status, result.readiness) == ("proposed", "conditional")


def test_k1_adapter_refuses_desk_metadata():
    target, rows = _cohort()
    with pytest.raises(ValueError, match="Desk fields"):
        cc.build_cohort_comparison(target, rows, raw_fields={"hostRank": 1})
    contaminated = [replace(rows[0], source_ref="Peer\N{THIN SPACE}Basis"), *rows[1:]]
    with pytest.raises(ValueError, match="Desk fields"):
        cc.build_cohort_comparison(target, contaminated)


def _body():
    target, rows = _cohort(MEMBERS)
    return {"target": asdict(target), "observations": [asdict(rows[i]) for i in (3, 0, 5, 1, 4, 2)]}


@pytest.mark.parametrize("missing", ["currency", "scale", "definition"])
def test_k1_requires_unambiguous_basis(service, missing):
    target, rows = _cohort(MEMBERS)
    if missing == "definition":
        reason = "Ambiguous metric definitions require an explicit target definition."
    else:
        reason = "Monetary comparison requires explicit currency and scale."
        target = replace(target, quantity_family="monetary", currency="USD", scale="millions")
    with pytest.raises(ValueError, match=reason):
        cc.build_cohort_comparison(replace(target, **{missing: None}), rows)
    body = {"target": asdict(target), "observations": [asdict(row) for row in rows]}
    del body["target"][missing]
    assert _j(service, f"POST {_path(service)}/compare", body, 400)["error"] == "invalid_request"


def test_k1_definition_check_includes_undefined_values_but_ignores_missing_rows():
    target, rows = _cohort()
    target = replace(target, definition=None)
    rows[-1] = replace(rows[-1], definition=None)
    with pytest.raises(ValueError, match="Ambiguous metric definitions"):
        cc.build_cohort_comparison(target, rows)
    rows[-1] = replace(rows[-1], value=None)
    assert cc.build_cohort_comparison(target, rows).subject_included.included_count == 4


def test_k1_requires_target_scope_for_mixed_recorded_instruments():
    target, rows = _cohort()
    target = replace(target, instrument_scope=None)
    rows[2] = replace(rows[2], instrument_scope="second_lien_loan")
    with pytest.raises(ValueError, match="Ambiguous instrument scopes"):
        cc.build_cohort_comparison(target, rows)
    rows[2] = replace(rows[2], instrument_scope="")
    rows[4] = replace(rows[4], instrument_scope="second_lien_loan")
    result = cc.build_cohort_comparison(target, rows)
    assert next(row for row in result.rows if row.observation.issuer_id == IDS[2]).eligible
    assert result.subject_included.included_count == 4


def test_k1_scope_check_ignores_definition_mismatch():
    target, rows = _cohort()
    rows[-1] = replace(rows[-1], instrument_scope="second_lien_loan")
    result = _compare(replace(target, instrument_scope=None), rows)
    assert [row.observation.issuer_name for row in result.rows] == list("ABCDEF")
    assert result.rows[-1].exclusion_reason == "Definition mismatch"
    _assert_views(result, ("4.35", 4), ("4.5", 3))


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("period", "LTM 2026-06-30", "period mismatch"),
        ("unit", "%", "unit mismatch"),
        ("instrument_id", "syn-0529-2l", "instrument ID mismatch"),
        ("currency", "EUR", "currency mismatch"),
        ("scale", "thousands", "scale mismatch"),
    ],
)
def test_k1_basis_ignores_observations_excluded_on_other_dimensions(field, value, reason):
    target, rows = _cohort()
    if field in {"currency", "scale"}:
        target = replace(
            target, metric="Debt", quantity_family="monetary", unit="amount", scale="millions"
        )
        rows = [
            replace(row, metric="Debt", unit="amount", currency="USD", scale="millions")
            for row in rows
        ]
    rows[-1] = replace(rows[-1], instrument_scope="second_lien_loan", **{field: value})
    result = _compare(replace(target, definition=None, instrument_scope=None), rows)
    assert [row.observation.issuer_name for row in result.rows] == list("ABCDEF")
    assert result.rows[-1].exclusion_reason == reason
    _assert_views(result, ("4.35", 4), ("4.5", 3))


def test_compare_http_shares_readiness_run_fingerprint_and_tracks_real_drift(service):
    path = _path(service)
    digest = "a" * 64
    _update_run(service, "A1", digest, terms_version="ORIGINAL")
    target, rows = _cohort(MEMBERS)
    target = replace(
        target, expected_instruments={key: target.expected_instruments[key] for key in (A, B, C)}
    )
    body = {"target": asdict(target), "observations": [asdict(row) for row in rows[:3]]}
    rid = _j(service, f"POST {path}/compare", body, 201)["resultId"]
    chain = _start(service, path, [A])
    _j(
        service,
        f"POST {path}/view-first",
        {"chainId": chain["id"], "point": "direction", "text": "Review the downside."},
        201,
    )
    assert _continue(service, path, chain)["status"] == "running"
    _poll(service, path, 2)
    listed = _j(service, f"GET {path}/chains")["chains"]
    chain = next(ch for ch in listed if ch["id"] == chain["id"])
    current = _j(service, f"GET {path}/results/{rid}")
    assert (current["reviewState"], current["resultVersion"], current["requiresFreshDecision"]) == (
        "current",
        1,
        False,
    )
    with chat_store.ChatStore(service.folder).read() as db:
        versions = db.execute(
            "SELECT DISTINCT pinned_version FROM result_source_edges WHERE depends_on_key = ?",
            (f"run:{A}:A1",),
        ).fetchall()
        assert len(versions) == 1
        assert not typed_results.observation_moved(db, "run", f"run:{A}:A1", versions[0][0])
    _update_run(service, "A1", digest, terms_version="REVISED")
    assert _continue(service, path, chain, status=409)["error"] == "readiness_stale"
    stale = _j(service, f"GET {path}/results/{rid}")
    assert (stale["reviewState"], stale["resultVersion"], stale["requiresFreshDecision"]) == (
        "needs_review",
        2,
        True,
    )


@pytest.mark.parametrize("quoted", [True, False])
def test_compare_http_exact_decimal_and_desk_field_stripping(service, quoted):
    path = _path(service)
    req = _body()
    req["observations"][0].update(dict(zip(DESK_TOKENS[:4], DESK_TOKENS[4:], strict=False)))
    req["observations"][0].update(host_order="D,A,F,B,E,C", desk_watchlist="WL-1")
    precision = dict(
        zip(
            MEMBERS[:4],
            (
                "4.10000000000000000001",
                "4.10000000000000000003",
                "4.10000000000000000005",
                "4.10000000000000000007",
            ),
            strict=True,
        )
    )
    for row in req["observations"]:
        row["value"] = precision.get(row["issuer_id"], row["value"])
    wire = json.dumps(req)
    if not quoted:
        for number in (*precision.values(), "3.6"):
            wire = wire.replace(json.dumps(number), number)
    status, raw, _ = service.raw("POST", f"{path}/compare", wire.encode(), who="admin")
    assert status == 201, raw
    created = json.loads(raw)
    opened = _j(service, f"GET {path}/results/{created['resultId']}")
    assert opened["resultVersion"] == created["resultVersion"] == 1
    assert opened["comparison"] == created["comparison"]
    result = opened["comparison"]
    assert result["subjectIncluded"]["median"] == "4.10000000000000000004"
    assert result["peersOnly"]["median"] == "4.10000000000000000005"
    assert [row["issuerId"] for row in result["rows"]] == list(MEMBERS)
    assert [row["issuerName"] for row in result["rows"]] == [
        "Ash",
        "Birch",
        "Cedar",
        "Dogwood Tiles",
        "Elm",
        "Fir",
    ]
    assert {pin["issuerKey"] for pin in opened["sourcePins"]} == set(MEMBERS)
    assert not any(token in json.dumps(opened) for token in DESK_TOKENS)


@pytest.mark.parametrize("issuer", ["ISS-E", "ISS-F"])
def test_compare_http_refuses_revoked_missing_or_excluded_member(
    service, tmp_path, monkeypatch, issuer
):
    path = _path(service)
    created = _j(service, f"POST {path}/compare", _body(), 201)
    rid = created["resultId"]
    assert _j(service, f"GET {_path(service)}/results/{rid}", want=404) == UNAVAILABLE
    _set_authority(service, tmp_path, monkeypatch, issuer)
    assert _j(service, f"GET {path}/results/{rid}", want=404) == UNAVAILABLE
    assert _j(service, f"GET {path}/results/absent", want=404) == UNAVAILABLE
    assert _j(service, f"POST {path}/compare", _body(), 404) == UNAVAILABLE
    detail = _j(service, f"GET {path}")
    assert detail["pendingResults"] == [
        {
            "schemaVersion": 1,
            "resultId": rid,
            "resultVersion": 1,
            "available": False,
            "status": "unavailable",
        }
    ]


@pytest.mark.parametrize("issuer", ["id:absent", "name:Unlinked Example"])
def test_compare_http_refuses_unresolved_rows(service, issuer):
    req = _body()
    req["observations"][0]["issuer_id"] = issuer
    assert _j(service, f"POST {_path(service)}/compare", req, 404) == UNAVAILABLE


def test_compare_name_lookup_ignores_revoked_namesake(service, tmp_path, monkeypatch):
    lookalike = iq_seed._Run("N1", "ISS-NAMESAKE", "Ash")
    monkeypatch.setitem(iq_seed._SCENARIOS, "namesake", (*iq_seed._SCENARIOS["20c"], lookalike))
    iq_seed.publish(service.layout, "namesake")
    _set_authority(service, tmp_path, monkeypatch, "ISS-NAMESAKE")
    body = _body()
    body["target"]["subject_issuer_id"] = "name:Ash"
    for row in body["observations"]:
        if row["issuer_id"] == A:
            row["issuer_id"] = "name:Ash"
            row["issuer_name"] = "Client-supplied label"
    result = _j(service, f"POST {_path(service)}/compare", body, 201)["comparison"]
    assert (result["rows"][0]["issuerId"], result["rows"][0]["issuerName"]) == (A, "Ash")


@pytest.mark.parametrize("reference", ["missing", "foreign", "omitted_pin"])
def test_notice_refuses_body_and_delta_when_result_is_unavailable(service, reference):
    path, foreign_path = _path(service), _path(service)
    sid, other = path.rsplit("/", 1)[-1], foreign_path.rsplit("/", 1)[-1]
    chain = _finish(service, path, _start(service, path, [A], ["frame-question"]), 1)
    mid = chain["steps"][0]["messageId"]
    with chat_store.ChatStore(service.folder).write() as db:
        if reference == "omitted_pin":
            payload = cc.build_cohort_comparison(*_cohort(MEMBERS)).to_payload()
            payload["cohortMembers"] = list(MEMBERS)
            rid = typed_results.record_result(
                db,
                typed_results.ResultInput(sid, "comparison", payload, [{"issuerKey": A}], mid),
                now=NOW,
                edges=[],
            )
        else:
            rid = "missing"
            if reference == "foreign":
                rid = typed_results.record_result(
                    db,
                    typed_results.ResultInput(other, "analysis", {"body": "foreign"}),
                    now=NOW,
                    edges=[],
                )
            chat._append_event(
                db,
                sid,
                (
                    mid,
                    "notice",
                    json.dumps(
                        {
                            "type": "typed_result_ref",
                            "resultId": rid,
                            "resultVersion": 1,
                        }
                    ),
                ),
                NOW.isoformat(),
            )
        view = event_serializer.session_entitlement_view(
            db,
            sid,
            entitled_issuers=set(MEMBERS),
            admitted_issuers=set(MEMBERS),
        )
        assert mid in view.withheld_assistant_ids
    events = _j(service, f"GET {path}/events?after=0")["events"]
    matching = [json.loads(e["body"]) for e in events if e["kind"] == "typed_result"]
    assert any(entry["resultId"] == rid and not entry["available"] for entry in matching)
    deltas = [e["body"] for e in events if e["kind"] == "delta" and e["messageId"] == mid]
    assert deltas and set(deltas) == {""}
    message = next(row for row in _j(service, f"GET {path}")["messages"] if row["id"] == mid)
    assert "4.35x" not in json.dumps(message)
    assert _j(service, f"GET {path}/results/{rid}", want=404) == UNAVAILABLE

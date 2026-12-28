"""Synthetic regressions for the IQ slice 3 theme sheet, from key A."""

from dataclasses import dataclass, fields, replace
from datetime import date

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.theme_sheet import (
    Claim,
    Criterion,
    Evidence,
    Name,
    Quarter,
    Ranked,
    Reason,
    Refused,
    Sheet,
    Unranked,
    build,
)


@dataclass(frozen=True)
class ClaimRecord:
    issuer: str
    value: str
    metric: str = "net leverage"
    period: str = "recorded period"
    unit: str = "x"
    status: str = "sourced"


P = Name("id:p", "Example P")
Q = Name("id:q", "Example Q")
R = Name("id:r", "Example R")
S = Name("id:s", "example S")
T = Name("id:t", "Example T")
U1 = Name("id:u1", "Example U")
U2 = Name("id:u2", "Example U")
REFERENCE = Quarter(2026, 3)
SEPTEMBER = date(2026, 9, 30)
JUNE = date(2026, 6, 30)
C1 = Criterion("net leverage", "x", "LTM", "lower_first")
C2 = Criterion("interest cover", "x", "LTM", "higher_first")
Q_LEVERAGE = ClaimRecord("id:q", "5.0x")


def evidence(
    claim_id: str,
    claim: Claim,
    *,
    kind: str = "LTM",
    end: date | None = SEPTEMBER,
) -> Evidence:
    return Evidence(claim_id, claim, kind, end)


C01 = evidence("c01", ClaimRecord("id:p", "5.1x"))
C02 = evidence("c02", ClaimRecord("id:r", "4.0x", status="recomputed"))
C03 = evidence("c03", ClaimRecord("id:p", "2.3x", metric="interest cover"))


def test_t2_01_d683_one_issuer_unranked_synthetic_regression():
    """T2-1 synthetic regression for D683 with one missing claim."""
    sheet = build([C1], REFERENCE, [P, Q], [C01], ["id:p"])
    assert sheet == Sheet(
        (C1,),
        REFERENCE,
        (Ranked(P, (C01,)),),
        (Unranked(Q, (Reason(0, "no_checked_figure"),)),),
        (C01,),
    )
    assert sheet.ranked[0].evidence[0].claim.value == "5.1x"
    assert sheet.inventory[0].claim.status == "sourced"


def test_t2_02_order_must_be_the_comparable_set_synthetic_regression():
    """T2-2 synthetic regression for unranked and missing keys in the order."""
    with pytest.raises(Refused) as unranked:
        build([C1], REFERENCE, [P, Q], [C01], ["id:p", "id:q"])
    assert (unranked.value.code, unranked.value.keys) == ("order_has_unranked", ("id:q",))
    with pytest.raises(Refused) as missing:
        build([C1], REFERENCE, [P, Q], [C01], [])
    assert (missing.value.code, missing.value.keys) == ("order_missing_comparable", ("id:p",))


def test_t2_03_accepted_not_checked_synthetic_regression():
    """T2-3 synthetic regression for a claim the analyst accepted."""
    c11 = evidence("c11", replace(Q_LEVERAGE, status="accepted"))
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.ranked == (Ranked(P, (C01,)),)
    assert sheet.unranked == (Unranked(Q, (Reason(0, "accepted_not_checked"),)),)
    assert sheet.inventory == (C01, c11)
    assert tuple(item.claim.status for item in sheet.inventory) == ("sourced", "accepted")


def test_t2_04_unresolved_is_in_inventory_and_not_drawn_synthetic_regression():
    """T2-4 synthetic regression for an unresolved claim recorded in the inventory."""
    c11 = evidence("c11", replace(Q_LEVERAGE, status="unresolved"))
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.ranked == (Ranked(P, (C01,)),)
    assert sheet.unranked == (Unranked(Q, (Reason(0, "unresolved"),)),)
    assert tuple(field.name for field in fields(sheet.unranked[0])) == ("name", "reasons")
    assert sheet.inventory == (C01, c11)
    assert tuple(item.claim.status for item in sheet.inventory) == ("sourced", "unresolved")


def test_t2_05_period_not_in_quarter_synthetic_regression():
    """T2-5 synthetic regression for a checked claim outside the reference quarter."""
    c11 = evidence("c11", Q_LEVERAGE, end=JUNE)
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "period_not_in_quarter"),)),)


def test_t2_06_unit_differs_synthetic_regression():
    """T2-6 synthetic regression for a checked claim in a different unit."""
    c11 = evidence("c11", replace(Q_LEVERAGE, value="5.0", unit="%"))
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "unit_differs"),)),)


def test_t2_07_period_kind_differs_synthetic_regression():
    """T2-7 synthetic regression for FY, two periods and quarter against LTM."""
    for kind in ("FY", "two periods", "quarter"):
        c11 = evidence("c11", Q_LEVERAGE, kind=kind)
        sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
        assert sheet.unranked == (Unranked(Q, (Reason(0, "period_kind_differs"),)),)


def test_t2_08_fy_criterion_synthetic_regression():
    """T2-8 synthetic regression for FY evidence against an FY criterion."""
    criterion = replace(C1, period_kind="FY")
    claim = replace(C01, period_kind="FY")
    sheet = build([criterion], REFERENCE, [P], [claim], ["id:p"])
    assert sheet.ranked == (Ranked(P, (claim,)),)
    assert sheet.unranked == ()


def test_t2_09_quarter_bounds_synthetic_regression():
    """T2-9 synthetic regression for the inclusive quarter and its neighbours."""
    for end in (date(2026, 7, 1), SEPTEMBER):
        c11 = evidence("c11", Q_LEVERAGE, end=end)
        sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p", "id:q"])
        assert sheet.ranked == (Ranked(P, (C01,)), Ranked(Q, (c11,)))
        assert tuple(row.evidence[0].claim.value for row in sheet.ranked) == ("5.1x", "5.0x")
        assert sheet.unranked == ()
        assert sheet.inventory == (C01, c11)
    for end in (date(2026, 10, 1), JUNE):
        c11 = evidence("c11", Q_LEVERAGE, end=end)
        sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
        assert sheet.ranked == (Ranked(P, (C01,)),)
        assert sheet.ranked[0].evidence[0].claim.value == "5.1x"
        assert sheet.unranked == (Unranked(Q, (Reason(0, "period_not_in_quarter"),)),)
        assert sheet.inventory == (C01, c11)


def test_t2_10_end_not_stated_synthetic_regression():
    """T2-10 synthetic regression for a run that omits the period end."""
    c11 = evidence("c11", Q_LEVERAGE, end=None)
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "period_not_in_quarter"),)),)


def test_t2_11_two_criteria_one_reason_synthetic_regression():
    """T2-11 synthetic regression for one failure across two criteria."""
    c12 = evidence("c12", replace(Q_LEVERAGE, value="5.4x"))
    sheet = build([C1, C2], REFERENCE, [P, Q], [C01, C03, c12], ["id:p"])
    assert sheet.criteria == (C1, C2)
    assert sheet.ranked == (Ranked(P, (C01, C03)),)
    assert sheet.unranked == (Unranked(Q, (Reason(1, "no_checked_figure"),)),)
    assert sheet.inventory == (C01, c12, C03)


def test_t2_12_one_qualifying_claim_is_enough_synthetic_regression():
    """T2-12 synthetic regression for an eligible claim alongside an accepted claim."""
    c11 = evidence("c11", replace(Q_LEVERAGE, status="accepted"))
    c13 = evidence("c13", replace(Q_LEVERAGE, value="5.4x"))
    sheet = build([C1], REFERENCE, [P, Q], [c13, c11, C01], ["id:p", "id:q"])
    assert sheet.ranked == (Ranked(P, (C01,)), Ranked(Q, (c13,)))
    assert sheet.ranked[1].evidence[0].claim.value == "5.4x"
    assert sheet.unranked == ()
    assert sheet.inventory == (C01, c11, c13)
    assert tuple(item.claim.status for item in sheet.inventory) == (
        "sourced",
        "accepted",
        "sourced",
    )


def test_t2_13_order_is_never_computed_synthetic_regression():
    """T2-13 synthetic regression for analyst order and verbatim claim values."""
    first = build([C1], REFERENCE, [P, R], [C01, C02], ["id:p", "id:r"])
    second = build([C1], REFERENCE, [P, R], [C01, C02], ["id:r", "id:p"])
    assert first.ranked == (Ranked(P, (C01,)), Ranked(R, (C02,)))
    assert second.ranked == (Ranked(R, (C02,)), Ranked(P, (C01,)))
    for sheet in (first, second):
        assert tuple(field.name for field in fields(sheet)) == (
            "criteria",
            "quarter",
            "ranked",
            "unranked",
            "inventory",
        )
        for row in sheet.ranked:
            assert tuple(field.name for field in fields(row)) == ("name", "evidence")
        assert sheet.criteria[0].direction == "lower_first"
        assert sheet.unranked == ()
        assert sheet.inventory == (C01, C02)

    precise = evidence("c01", ClaimRecord("id:p", "5.10x"))
    words = evidence("c02", ClaimRecord("id:r", "as reported", status="recomputed"))
    sheet = build([C1], REFERENCE, [P, R], [precise, words], ["id:p", "id:r"])
    assert tuple(row.evidence[0].claim.value for row in sheet.ranked) == ("5.10x", "as reported")


def test_t2_14_order_repeats_synthetic_regression():
    """T2-14 synthetic regression for a repeated comparable issuer in the order."""
    with pytest.raises(Refused) as refused:
        build([C1], REFERENCE, [P, R], [C01, C02], ["id:p", "id:r", "id:p"])
    assert (refused.value.code, refused.value.keys) == ("order_repeats", ("id:p",))


def test_t2_15_reason_precedence_synthetic_regression():
    """T2-15 synthetic regression for every step of the reason cascade."""
    q1 = evidence("q1", replace(Q_LEVERAGE, status="unresolved"))
    q2 = evidence("q2", replace(Q_LEVERAGE, status="accepted"))
    q3 = evidence("q3", Q_LEVERAGE, kind="FY")
    q4 = evidence("q4", Q_LEVERAGE, end=JUNE)
    q5 = evidence("q5", replace(Q_LEVERAGE, value="5.0", status="recomputed", unit="%"))
    cases = (
        ([q1, q2, q3, q4, q5], "period_not_in_quarter"),
        ([q1, q2, q3, q5], "period_kind_differs"),
        ([q1, q2, q5], "unit_differs"),
        ([q1, q2], "accepted_not_checked"),
        ([q1], "unresolved"),
        ([], "no_checked_figure"),
    )
    for remaining, reason in cases:
        sheet = build([C1], REFERENCE, [P, Q], [C01, *remaining], ["id:p"])
        assert sheet.unranked == (Unranked(Q, (Reason(0, reason),)),)


def test_t2_16_ambiguous_evidence_synthetic_regression():
    """T2-16 synthetic regression for ambiguous evidence before order checks."""
    c04 = evidence("c04", ClaimRecord("id:p", "5.0x", status="recomputed"), end=date(2026, 8, 31))
    with pytest.raises(Refused) as refused:
        build([C1], REFERENCE, [P, Q], [C01, c04], ["id:q"])
    assert (refused.value.code, refused.value.keys) == ("ambiguous_evidence", ("id:p",))


def test_t2_17_other_issuers_claim_not_read_synthetic_regression():
    """T2-17 synthetic regression for a claim belonging to an unnamed issuer."""
    sheet = build([C1], REFERENCE, [Q, R], [C02, C01], ["id:r"])
    assert sheet.ranked == (Ranked(R, (C02,)),)
    assert sheet.unranked == (Unranked(Q, (Reason(0, "no_checked_figure"),)),)
    assert sheet.inventory == (C02,)


def test_t2_18_metric_must_be_exact_synthetic_regression():
    """T2-18 synthetic regression for a differently capitalised metric."""
    c11 = evidence("c11", replace(Q_LEVERAGE, metric="Net leverage"))
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "no_checked_figure"),)),)
    assert sheet.inventory == (C01,)


@pytest.mark.parametrize(
    ("claim_issuer", "claim_metric"), [("id:p", "net leverage"), ("id:q", "Net leverage")]
)
@pytest.mark.parametrize("claim_status", ["sourced", "checked"])
def test_fix1_out_of_scope_claim_status_is_not_read_synthetic_regression(
    claim_issuer: str, claim_metric: str, claim_status: str
):
    """Cover both out-of-scope cases (fix round 1, synthetic regression)."""
    status_reads: list[str] = []

    class ObservedClaim:
        issuer = claim_issuer
        metric = claim_metric
        period = "recorded period"
        unit = "x"
        value = "5.0x"

        @property
        def status(self) -> str:
            status_reads.append(claim_status)
            return claim_status

    excluded = evidence("c11", ObservedClaim())
    sheet = build([C1], REFERENCE, [Q, R], [C02, excluded], ["id:r"])
    assert sheet.inventory == (C02,)
    assert status_reads == []


def test_t2_19_unranked_by_name_then_key_synthetic_regression():
    """T2-19 synthetic regression for case-folded names and key tie breaks."""
    names = [P, S, T, U2, U1, Q]
    sheet = build([C1], REFERENCE, names, [C01], ["id:p"])
    assert tuple(row.name for row in sheet.unranked) == (Q, S, T, U1, U2)
    assert build([C1], REFERENCE, names[::-1], [C01], ["id:p"]) == sheet


def test_t2_20_repeated_issuer_synthetic_regression():
    """T2-20 synthetic regression for duplicate issuer keys and shared names."""
    with pytest.raises(Refused) as refused:
        build([C1], REFERENCE, [P, Q, P], [C01], ["id:p"])
    assert (refused.value.code, refused.value.keys) == ("repeated_issuer", ("id:p",))
    sheet = build([C1], REFERENCE, [U2, U1], [], [])
    assert tuple(row.name for row in sheet.unranked) == (U1, U2)


def test_t2_21_order_checks_in_order_synthetic_regression():
    """T2-21 synthetic regression for order repeats and unknown issuer keys."""
    with pytest.raises(Refused) as repeats:
        build([C1], REFERENCE, [P, Q], [C01], ["id:q", "id:q"])
    assert (repeats.value.code, repeats.value.keys) == ("order_repeats", ("id:q",))
    with pytest.raises(Refused) as unknown:
        build([C1], REFERENCE, [P, Q], [C01], ["id:zz"])
    assert (unknown.value.code, unknown.value.keys) == ("unknown_in_order", ("id:zz",))


def test_t2_22_no_criteria_first_synthetic_regression():
    """T2-22 synthetic regression for missing criteria before order checks."""
    with pytest.raises(Refused) as refused:
        build([], REFERENCE, [P, Q], [C01], ["id:zz"])
    assert (refused.value.code, refused.value.keys) == ("no_criteria", ())


def test_t2_23_repeated_criterion_synthetic_regression():
    """T2-23 synthetic regression for the metric, unit and period-kind identity."""
    with pytest.raises(Refused) as refused:
        build([C1, replace(C1, direction="higher_first")], REFERENCE, [P], [C01], ["id:p"])
    assert (refused.value.code, refused.value.keys) == ("repeated_criterion", ())

    percent = evidence("c21", ClaimRecord("id:p", "5.0", unit="%"))
    fy = evidence("c22", ClaimRecord("id:p", "5.0x"), kind="FY")
    for criterion, claim in ((replace(C1, unit="%"), percent), (replace(C1, period_kind="FY"), fy)):
        sheet = build([C1, criterion], REFERENCE, [P], [claim, C01], ["id:p"])
        assert sheet.ranked == (Ranked(P, (C01, claim)),)
        assert sheet.inventory == (C01, claim)


def test_t2_24_integrity_faults_are_not_refusals_synthetic_regression():
    """T2-24 synthetic regression for invalid status, quarter and criterion kind."""
    bad_claim = evidence("c11", ClaimRecord("id:p", "5.0x", status="checked"))
    with pytest.raises(ValueError) as status:
        build([C1], REFERENCE, [P, P], [bad_claim], ["id:zz"])
    with pytest.raises(ValueError) as quarter:
        build([], Quarter(2026, 5), [P, Q], [], ["id:zz"])
    with pytest.raises(ValueError) as period_kind:
        build([replace(C1, period_kind="H1")], REFERENCE, [P, P], [C01], ["id:zz"])
    assert all(not isinstance(error.value, Refused) for error in (status, quarter, period_kind))


def test_t2_25_only_keys_holds_issuer_keys_synthetic_regression():
    """T2-25 synthetic regression for safe messages across all refusal codes."""
    p = Name("name:Example P", "Example P")
    q = Name("name:Example Q", "Example Q")
    claim = evidence("c01", ClaimRecord(p.key, "5.1x"))
    another = evidence(
        "c04", ClaimRecord(p.key, "5.0x", status="recomputed"), end=date(2026, 8, 31)
    )
    unknown = "name:Example R"
    cases = (
        ([], [p, q], [claim], [p.key], "no_criteria", ()),
        ([C1, C1], [p, q], [claim], [p.key], "repeated_criterion", ()),
        ([C1], [p, q, p], [claim], [p.key], "repeated_issuer", (p.key,)),
        ([C1], [p, q], [claim, another], [q.key], "ambiguous_evidence", (p.key,)),
        ([C1], [p, q], [claim], [p.key, p.key], "order_repeats", (p.key,)),
        ([C1], [p, q], [claim], [unknown], "unknown_in_order", (unknown,)),
        ([C1], [p, q], [claim], [p.key, q.key], "order_has_unranked", (q.key,)),
        ([C1], [p, q], [claim], [], "order_missing_comparable", (p.key,)),
    )
    sensitive_data = ("Example P", "Example Q", "Example R", p.key, q.key, unknown, "5.1x", "5.0x")
    for criteria, names, claims, order, code, keys in cases:
        with pytest.raises(Refused) as refused:
            build(criteria, REFERENCE, names, claims, order)
        error = refused.value
        assert error.keys == keys
        assert str(error) == error.code == code
        assert error.args == (code,)
        public_attributes = {name: value for name, value in vars(error).items() if name != "keys"}
        public_text = repr((error, public_attributes))
        for sensitive in sensitive_data:
            assert sensitive not in public_text


@settings(max_examples=100)
@given(data=st.data(), include_q=st.booleans(), include_r=st.booleans())
def test_r1_partitions_names_and_preserves_order_synthetic_regression(data, include_q, include_r):
    """R-1 synthetic regression for permutation, partition and inventory invariants."""
    names = [P, Q, R, S]
    claims = [C01, evidence("s1", ClaimRecord("id:s", "5.0x", status="unresolved"))]
    comparable = ["id:p"]
    if include_q:
        claims.append(evidence("c11", Q_LEVERAGE))
        comparable.append("id:q")
    if include_r:
        claims.append(C02)
        comparable.append("id:r")
    order = data.draw(st.permutations(comparable))
    baseline = build([C1], REFERENCE, names, claims, order)
    shuffled_names = data.draw(st.permutations(names))
    shuffled_claims = data.draw(st.permutations(claims))
    sheet = build([C1], REFERENCE, shuffled_names, shuffled_claims, order)
    assert sheet == baseline
    ranked = tuple(row.name.key for row in sheet.ranked)
    unranked = tuple(row.name.key for row in sheet.unranked)
    assert set(ranked).isdisjoint(unranked)
    assert set(ranked + unranked) == {"id:p", "id:q", "id:r", "id:s"}
    assert len(ranked + unranked) == len(names)
    assert ranked == tuple(order)
    assert all(item in sheet.inventory for row in sheet.ranked for item in row.evidence)


def test_r2_duplicate_claim_id_raises_synthetic_regression():
    """R-2 synthetic regression for duplicate claim ids before refusals."""
    duplicate = evidence("c01", Q_LEVERAGE)
    with pytest.raises(ValueError) as error:
        build([], REFERENCE, [P, Q], [C01, duplicate], ["id:zz"])
    assert not isinstance(error.value, Refused)


def test_r3_unknown_evidence_period_kind_synthetic_regression():
    """R-3 synthetic regression for YTD evidence against an LTM criterion."""
    c11 = evidence("c11", Q_LEVERAGE, kind="YTD")
    sheet = build([C1], REFERENCE, [P, Q], [C01, c11], ["id:p"])
    assert sheet.unranked == (Unranked(Q, (Reason(0, "period_kind_differs"),)),)


def test_cr_direction_and_year_are_integrity_faults_synthetic_regression():
    """code-review nits, synthetic regression"""
    criterion = Criterion("net leverage", "x", "LTM", "lower")
    with pytest.raises(ValueError, match="^invalid criterion direction$"):
        build([criterion], REFERENCE, [P, P], [C01], ["id:p"])
    with pytest.raises(ValueError, match="^invalid quarter$"):
        Quarter("2026", 3)
    with pytest.raises(ValueError, match="^invalid quarter$"):
        Quarter(True, 3)

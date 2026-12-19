from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.iq.claims import (
    Accepted,
    Derived,
    Evaluated,
    Policy,
    Ready,
    Refused,
    Sheet,
    check_sign_off,
    content_digest,
    evaluate,
)
from deploy_workflow.iq.claims_policy import (
    DRAFT_OPERATIONS,
    DRAFT_QUANTITY_WORDS,
    RATIO_UNIT,
    SHIPPED,
)
from tests.iq_claims_case import J1, PIN, SIGNER, C, Resolver

POLICY = Policy(DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS, approved=True)
D9 = Derived(
    "d9",
    "ratio",
    ("c3", "c1"),
    "Example P",
    "gross leverage",
    ("FY2024", "FY2025"),
    RATIO_UNIT,
    "2",
)
_F5 = Derived(
    "d5",
    "difference",
    ("c6", "c7"),
    "Example P",
    "revenue",
    ("FY2025", "FY2024"),
    "USD millions",
    "70",
)
_LEVERAGE_DIFFERENCE = replace(
    D9,
    id="dd",
    operation="difference",
    operands=("c1", "c3"),
    periods=("FY2025", "FY2024"),
    unit="x",
    result="3.1",
)
_UNRESOLVED_REASONS = {
    "no_pinned_run",
    "not_pinned_run",
    "row_not_found",
    "row_not_in_pinned_run",
    "issuer_mismatch",
    "metric_mismatch",
    "period_mismatch",
    "unit_mismatch",
    "value_mismatch",
    "not_accepted",
    "unsupported_operation",
    "no_output_rule",
    "no_operands",
    "operand_missing",
    "operand_cycle",
    "operand_unresolved",
    "operand_not_checked",
    "not_numeric",
    "output_issuer",
    "output_metric",
    "period_relation",
    "output_unit",
    "division_by_zero",
    "not_computable",
    "recomputed_differs",
    "operand_count",
    "operands_not_one_issuer",
    "operands_not_one_metric",
    "operands_not_one_unit",
    "operand_periods",
    "period_unordered",
}


def _check(sheet, reasons=()):
    inventory = evaluate(sheet, POLICY, SIGNER, Resolver())
    result = check_sign_off(sheet, POLICY, SIGNER, Resolver())
    if reasons:
        assert result == Refused(reasons, inventory)
    else:
        assert result == Ready(content_digest(sheet, inventory), inventory)
    return inventory


def _claim(claim, status, reason=None, *, others=(), judgement=J1):
    prerequisites = tuple(C[key] for key in dict.fromkeys(claim.operands) if key in C)
    sheet = Sheet(PIN, ("Leverage",), (*prerequisites, *others, claim), judgement)
    reasons = ((reason, claim.id),) if reason is not None else ()
    inventory = _check(sheet, reasons)
    assert inventory[-1] == Evaluated(claim, status, reason)
    return inventory


def _revenue_ratio(earlier, period, result):
    return replace(
        D9, operands=(earlier, "c6"), metric="revenue", periods=(period, "FY2025"), result=result
    )


def test_f5_wrong_difference():
    # d5 = Derived("d5", "difference", ("c6", "c7"), "Example P", "revenue", ("FY2025", "FY2024"),
    # "USD millions", "70") with c6, c7: "recomputed_differs" (100 - 40 = 60); reasons
    # (("recomputed_differs", "d5"),). With result "60": "recomputed"; Ready
    _claim(_F5, "unresolved", "recomputed_differs")
    _claim(replace(_F5, result="60"), "recomputed")


def test_f9_ratio_is_recomputed():
    # [c3, c1, d9]: d9 "recomputed" (6.2 / 3.1 = 2); Ready. Operands ("c3", "c2"):
    # "operands_not_one_metric"; reasons (("operands_not_one_metric", "d9"),). Operands ():
    # "no_operands"; reasons (("no_operands", "d9"),). As Accepted("a9", "Gross leverage doubled",
    # 7) in d9's place: "accepted"; Ready
    assert RATIO_UNIT == "multiple of the earlier value"
    _claim(D9, "recomputed")
    _claim(replace(D9, operands=("c3", "c2")), "unresolved", "operands_not_one_metric")
    _claim(replace(D9, operands=()), "unresolved", "no_operands")
    accepted = Accepted("a9", "Gross leverage doubled", 7)
    inventory = _check(Sheet(PIN, ("Leverage",), (C["c3"], C["c1"], accepted), J1))
    assert inventory[-1] == Evaluated(accepted, "accepted", None)


def test_f10_output_metric():
    # d9 asserting "net leverage": "output_metric"; refused. d9 itself: "recomputed"
    _claim(replace(D9, metric="net leverage"), "unresolved", "output_metric")
    _claim(D9, "recomputed")


def test_f11_issuer_unit_and_period_relation():
    # operands ("c4", "c1") asserting Example P: "operands_not_one_issuer"; d9 with unit "times of
    # EBITDA": "output_unit"; d9 with unit "x": "output_unit"; d9 with periods ("FY2025", "FY2024"):
    # "period_relation"; each refused
    _claim(replace(D9, operands=("c4", "c1")), "unresolved", "operands_not_one_issuer")
    for unit in ("times of EBITDA", "x"):
        _claim(replace(D9, unit=unit), "unresolved", "output_unit")
    _claim(replace(D9, periods=("FY2025", "FY2024")), "unresolved", "period_relation")


def test_output_issuer():
    # d9 (operands of one issuer) asserting "Example Q": "output_issuer"
    _claim(replace(D9, issuer="Example Q"), "unresolved", "output_issuer")


def test_j1_with_a_derived_claim():
    # J1 with [c3, c1, d9]: Ready
    _claim(D9, "recomputed", judgement=J1)


def test_j2_cleared_by_the_f9_claim():
    # [c3, c1, d9] with "We are less comfortable with leverage.": Ready
    _claim(D9, "recomputed", judgement="We are less comfortable with leverage.")


def test_operand_count_unit_and_periods():
    # ratio of ("c1",) and of ("c3", "c1", "c2"): "operand_count"; of ("c12", "c1"):
    # "operands_not_one_unit"; of ("c1", "c1"): "operand_periods"; of ("dd", "c1") where dd is the
    # recomputed difference of ("c1", "c3"), "Example P", "gross leverage", ("FY2025", "FY2024"),
    # "x", "3.1": "operand_periods" (an operand with two periods)
    for operands in (("c1",), ("c3", "c1", "c2")):
        _claim(replace(D9, operands=operands), "unresolved", "operand_count")
    _claim(replace(D9, operands=("c12", "c1")), "unresolved", "operands_not_one_unit")
    _claim(replace(D9, operands=("c1", "c1")), "unresolved", "operand_periods")
    difference = _LEVERAGE_DIFFERENCE
    inventory = _claim(
        replace(D9, operands=("dd", "c1")),
        "unresolved",
        "operand_periods",
        others=(C["c3"], difference),
    )
    assert inventory[-2] == Evaluated(difference, "recomputed", None)


def test_derived_checks_run_in_one_order():
    # operation "cagr" with no operands: "unsupported_operation"; operands ("c4", "c1") asserting
    # "net leverage": "operands_not_one_issuer"; d9 with metric "net leverage" and unit "x":
    # "output_metric"; d9 with periods reversed and result "3": "period_relation"
    _claim(replace(D9, operation="cagr", operands=()), "unresolved", "unsupported_operation")
    _claim(
        replace(D9, operands=("c4", "c1"), metric="net leverage"),
        "unresolved",
        "operands_not_one_issuer",
    )
    _claim(replace(D9, metric="net leverage", unit="x"), "unresolved", "output_metric")
    _claim(replace(D9, periods=("FY2025", "FY2024"), result="3"), "unresolved", "period_relation")


def test_ratio_needs_the_earlier_period_first():
    # ratio of ("c1", "c3") asserting ("FY2025", "FY2024"), result "0.5" (operands and asserted
    # periods both reversed): "period_unordered"; of ("c14", "c1") asserting ("1H25", "FY2025") and
    # of ("c1", "c14") asserting ("FY2025", "1H25"): "period_unordered" each. The difference of
    # ("c1", "c14"), "x", ("FY2025", "1H25"), result "2.2": "recomputed" (no order rule)
    for operands, periods in (
        (("c1", "c3"), ("FY2025", "FY2024")),
        (("c14", "c1"), ("1H25", "FY2025")),
        (("c1", "c14"), ("FY2025", "1H25")),
    ):
        claim = replace(D9, operands=operands, periods=periods, result="0.5")
        _claim(claim, "unresolved", "period_unordered")
    difference = replace(
        _LEVERAGE_DIFFERENCE, operands=("c1", "c14"), periods=("FY2025", "1H25"), result="2.2"
    )
    _claim(difference, "recomputed")


def test_ratio_and_difference_use_the_comparison_rule():
    # ratio of ("c7", "c6"), revenue, ("FY2024", "FY2025") (100 / 40): "2.5" recomputed, "2"
    # "recomputed_differs". ratio of ("c13", "c6"), ("FY2023", "FY2025") (100 / 30): "3.33"
    # recomputed, "3.3" "recomputed_differs". difference of ("c16", "c17"), ("FY2019", "FY2018"),
    # result "999999999999999.999999999998": "recomputed"
    _claim(_revenue_ratio("c7", "FY2024", "2.5"), "recomputed")
    _claim(_revenue_ratio("c7", "FY2024", "2"), "unresolved", "recomputed_differs")
    _claim(_revenue_ratio("c13", "FY2023", "3.33"), "recomputed")
    _claim(_revenue_ratio("c13", "FY2023", "3.3"), "unresolved", "recomputed_differs")
    difference = replace(
        _F5,
        operands=("c16", "c17"),
        periods=("FY2019", "FY2018"),
        result="999999999999999.999999999998",
    )
    _claim(difference, "recomputed")


def test_division_by_zero():
    # ratio of ("c9", "c1"), ("FY2023", "FY2025") (6.2 / 0) and of ("c10", "c9"), ("FY2022",
    # "FY2023") (0 / 0): "division_by_zero" each
    for operands, periods in (
        (("c9", "c1"), ("FY2023", "FY2025")),
        (("c10", "c9"), ("FY2022", "FY2023")),
    ):
        _claim(replace(D9, operands=operands, periods=periods), "unresolved", "division_by_zero")


def test_shipped_policy_refuses_everything():
    # check_sign_off(the F1 sheet and the J1 sheet, claims_policy.SHIPPED, 7, a resolver that
    # raises): Refused((("owner_decisions_pending", ""),), ()) each; the resolver never called;
    # SHIPPED.approved is False
    class UnexpectedResolver(Resolver):
        def row(self, run, address):
            self.calls.append((run, address))
            pytest.fail("The shipped policy must not resolve a claim")

    resolver = UnexpectedResolver()
    assert SHIPPED.approved is False
    for claims in ((C["c1"],), (C["c1"], C["c2"])):
        sheet = Sheet(PIN, ("Leverage",), claims, J1)
        assert check_sign_off(sheet, SHIPPED, SIGNER, resolver) == Refused(
            (("owner_decisions_pending", ""),), ()
        )
    assert resolver.calls == []


@st.composite
def _sheets(draw):
    sourced = draw(
        st.lists(st.sampled_from(tuple(C.values())), max_size=5, unique_by=lambda claim: claim.id),
    )
    changed_sources = [
        replace(
            claim,
            issuer=draw(st.sampled_from((claim.issuer, claim.issuer.lower()))),
            metric=draw(st.sampled_from((claim.metric, "EBITDA"))),
            period=draw(st.sampled_from((claim.period, "FY2017"))),
            unit=draw(st.sampled_from((claim.unit, "%"))),
            value=draw(st.sampled_from((claim.value, "6.20", "n/a"))),
        )
        for claim in sourced
    ]
    templates = draw(
        st.lists(st.sampled_from((D9, _F5)), max_size=2, unique_by=lambda claim: claim.id),
    )
    refs = ("zz", "a1", *(claim.id for claim in (*changed_sources, *templates)))
    operand_ids = st.lists(st.sampled_from(refs), max_size=3).map(tuple)
    derived = [
        replace(
            claim,
            operation=draw(st.sampled_from((claim.operation, "ratio", "difference", "cagr"))),
            operands=draw(st.one_of(st.just(claim.operands), operand_ids)),
            issuer=draw(st.sampled_from((claim.issuer, "Example Q"))),
            metric=draw(st.sampled_from((claim.metric, "net leverage"))),
            periods=draw(st.sampled_from((claim.periods, claim.periods[::-1], ("1H25",)))),
            unit=draw(st.sampled_from((claim.unit, "x"))),
            result=draw(st.sampled_from((claim.result, "60", "n/a"))),
        )
        for claim in templates
    ]
    accepted = draw(
        st.sampled_from(
            (
                (),
                (Accepted("a1", "Sponsor support is firm", 7),),
                (Accepted("a1", "Sponsor support is firm", 8),),
            )
        )
    )
    claims = (*changed_sources, *derived, *accepted)
    pinned = draw(st.sampled_from((PIN, None)))
    wording = draw(st.sampled_from((("Leverage",), ("Top 5 risks",), ("Twice yearly",))))
    judgement = draw(st.sampled_from((J1, "Leverage doubled.", "Cover is 6 times.")))
    return Sheet(pinned, wording, claims, judgement), tuple(draw(st.permutations(claims)))


@settings(max_examples=200)
@given(_sheets())
def test_every_claim_has_exactly_one_status(case):
    # hypothesis, <= 200 examples, over sheets of at most 8 claims built from the case's claims with
    # fields, operations ("ratio", "difference", "cagr") and operand ids ("zz" and cycles included)
    # varied, pinned PIN or None: evaluate returns one Evaluated per claim in sheet order; status is
    # one of the four; reason is None exactly when status is not "unresolved", and is otherwise in
    # the closed set; one generated permutation of the sheet, and that permutation reversed, each
    # give the same status and reason for every claim id (two orderings per example, never every
    # ordering, S2R-7); check_sign_off is Ready exactly when no claim is unresolved and wording and
    # judgement hold no quantity, and then Ready.inventory == evaluate(...) and Ready.content_digest
    # == content_digest(sheet, inventory)
    sheet, permutation = case
    inventory = evaluate(sheet, POLICY, SIGNER, Resolver())
    assert tuple(item.claim for item in inventory) == sheet.claims
    outcome = {item.claim.id: (item.status, item.reason) for item in inventory}
    for status, reason in outcome.values():
        assert status in {"sourced", "recomputed", "accepted", "unresolved"}
        if status == "unresolved":
            assert reason in _UNRESOLVED_REASONS
        else:
            assert reason is None
    for order in (permutation, permutation[::-1]):
        reordered = evaluate(replace(sheet, claims=order), POLICY, SIGNER, Resolver())
        assert tuple(item.claim for item in reordered) == order
        assert {item.claim.id: (item.status, item.reason) for item in reordered} == outcome

    result = check_sign_off(sheet, POLICY, SIGNER, Resolver())
    # The generator's sole quantity-free wording and judgement are known independently.
    should_sign = (
        all(status != "unresolved" for status, _ in outcome.values())
        and sheet.wording == ("Leverage",)
        and sheet.judgement == J1
    )
    assert isinstance(result, Ready) == should_sign
    assert result.inventory == inventory
    if isinstance(result, Ready):
        assert result.content_digest == content_digest(sheet, inventory)

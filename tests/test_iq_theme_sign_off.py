"""Synthetic regressions for IQ slice 3 theme sign-off (plan Task 15, PD-24). The policy and
resolver come from test_iq_theme_evidence.py; nothing in src stands in for slice 2's own."""

import logging
from dataclasses import replace
from unittest import mock

import pytest
from test_iq_theme_evidence import (
    BANNED,
    BASE,
    CRITERIA,
    LEV,
    ORDER,
    PIN_P,
    PIN_Q,
    PINS,
    POLICY,
    QUARTER,
    ROWS,
    SIGNER,
    UNAPPROVED,
    P,
    Q,
    Resolver,
    _no_banned_text_in_any_log,  # noqa: F401 - autouse, R-45
    accepted,
    pipeline,
    sourced,
    tc,
)

from deploy_workflow.iq import claims, theme_evidence, theme_sheet
from deploy_workflow.iq.theme_evidence import (
    ClaimSetRefused,
    ThemeDraft,
    ThemeReady,
    check_theme_sign_off,
    evaluate_theme,
    validate,
)


class DrawnRecord:
    """The recorded draft a route would read; the tests take every field from it."""

    def __init__(self, criteria=CRITERIA, order=ORDER, drawn=(), digest="d1"):
        self.criteria, self.quarter, self.order, self.drawn, self.digest = (
            criteria,
            QUARTER,
            order,
            drawn,
            digest,
        )


def draft(  # noqa: PLR0913 - test helper with keyword overrides
    rows=BASE, names=(P, Q), record=None, signed="d1", recorded="d1", pins=PINS
):
    record = record or DrawnRecord()
    return ThemeDraft(
        record.criteria,
        record.quarter,
        names,
        tuple(rows),
        record.order,
        pins,
        record.drawn,
        signed,
        recorded,
    )


def sign(d, resolver=None, policy=POLICY):
    resolver = resolver or Resolver()
    return check_theme_sign_off(d, policy, SIGNER, resolver), resolver


def test_r44_unapproved_is_slice_twos_result_and_resolver_untouched():
    sheet = claims.Sheet(PIN_P, (), tuple(r.claim for r in BASE), "")
    result, resolver = sign(draft(signed="x", recorded=None), policy=UNAPPROVED)
    assert (
        result
        == claims.check_sign_off(sheet, UNAPPROVED, SIGNER, Resolver())
        == claims.Refused((("owner_decisions_pending", ""),), ())
    )
    assert resolver.calls == []


def test_r44_unranked_issuer_outside_the_order_is_ready():
    rows = (*BASE, tc(sourced("r1", "p-lev"), "id:r"))
    names = (P, Q, theme_sheet.Name("id:r", "Example P"))
    result, _ = sign(draft(rows, names, pins={**PINS, "id:r": PIN_Q}))
    assert isinstance(result, ThemeReady)
    entry = next(e for e in result.sheet.inventory if e.claim_id == "r1")
    assert (entry.claim.status, entry.period_kind) == ("unresolved", "FY")
    again, _ = sign(draft(rows, names, pins={**PINS, "id:r": PIN_P}))
    assert again.content_digest != result.content_digest
    assert [u.name.key for u in result.sheet.unranked] == ["id:r"]
    assert result.evaluated.parts[2].inventory[0].reason == "not_pinned_run"


def _unresolved_issuer(extra=()):
    rows = (*BASE[2:], tc(sourced("x", "p-lev"), "id:p"), BASE[1], *extra)
    return rows


def test_r44_drawn_unresolved_claim_is_refused_with_slice_twos_reason():
    rows = _unresolved_issuer()
    resolver = Resolver({k: v for k, v in ROWS.items() if k != "p-lev"})
    record = DrawnRecord(order=ORDER, drawn=("x",))
    result, _ = sign(draft(rows, record=record), resolver)
    assert isinstance(result, claims.Refused) and result.reasons == (("row_not_found", "x"),)
    assert [i.claim.id for i in result.inventory] == ["x", "a2", "b1", "b2"]
    empty = DrawnRecord(order=ORDER, drawn=())
    with pytest.raises(theme_sheet.Refused) as caught:
        sign(draft(rows, record=empty), resolver)
    assert caught.value.code == "order_has_unranked"


def test_r44_order_with_other_unranked_reason_and_criterion_without_claim():
    rows = (*BASE[:3], tc(replace(sourced("b2", "q-cov"), unit="y"), "id:q"))
    unit = {**ROWS, "q-cov": replace(ROWS["q-cov"], unit="y")}
    with pytest.raises(theme_sheet.Refused) as caught:
        sign(draft(rows), Resolver(unit))
    assert caught.value.code == "order_has_unranked"
    revenue = theme_sheet.Criterion("revenue", "USD millions", "FY", "higher_first")
    record = DrawnRecord(criteria=(LEV, revenue), order=())
    result, _ = sign(draft(record=record))
    assert isinstance(result, claims.Refused)
    assert result.reasons == (("criterion_without_claim", "1"),)
    named = DrawnRecord(criteria=(LEV, revenue), order=ORDER)
    with pytest.raises(theme_sheet.Refused):
        sign(draft(record=named))


def _same_metric_with_accepted():
    return (
        *BASE[2:],
        tc(sourced("x", "p-lev"), "id:p"),
        accepted("k", "id:p", "net leverage"),
        BASE[1],
    )


def test_r55_drawn_claim_behind_accepted_claim_still_refuses():
    rows = _same_metric_with_accepted()
    resolver = Resolver({k: v for k, v in ROWS.items() if k != "p-lev"})
    with mock.patch.object(theme_sheet, "build", wraps=theme_sheet.build) as build:
        result, _ = sign(draft(rows, record=DrawnRecord(drawn=("x",))), resolver)
        assert isinstance(result, claims.Refused)
        assert result.reasons == (("row_not_found", "x"),)
        build.assert_not_called()
        left_out = DrawnRecord(order=("id:q",), drawn=("x",))
        ready, _ = sign(draft(rows, record=left_out), resolver)
    assert isinstance(ready, ThemeReady) and build.call_count == 1
    entry = next(e for e in ready.sheet.inventory if e.claim_id == "x")
    assert entry.claim.status == "unresolved"
    assert ready.evaluated.parts[0].inventory[0].reason == "row_not_found"
    assert [u.name.key for u in ready.sheet.unranked] == ["id:p"]
    assert ready.sheet.unranked[0].reasons[0] == theme_sheet.Reason(0, "accepted_not_checked")
    with pytest.raises(ValueError):
        sign(draft(rows, record=DrawnRecord(drawn=("nobody",))))


def test_r58_draft_identity_comes_before_any_evaluation():
    with (
        mock.patch.object(theme_evidence, "evaluate_theme", wraps=evaluate_theme) as evaluate,
        mock.patch.object(theme_sheet, "build", wraps=theme_sheet.build) as build,
    ):
        for signed, recorded in (("d1", None), ("d2", "d1")):
            result, resolver = sign(draft(signed=signed, recorded=recorded))
            assert result == claims.Refused((("draft_not_current", ""),), ())
            assert resolver.calls == []
        first, resolver = sign(draft(signed="d2", recorded=None), policy=UNAPPROVED)
        assert first.reasons == (("owner_decisions_pending", ""),)
        evaluate.assert_not_called()
        build.assert_not_called()
    ready, _ = sign(draft())
    assert isinstance(ready, ThemeReady)


def test_r45_no_value_name_or_key_in_refusals_or_logs(caplog):
    secrets = BANNED
    texts = []
    with caplog.at_level(logging.DEBUG):
        pipeline()
        for case in (
            lambda: validate([*BASE, tc(sourced("z", "p-lev"), "id:nobody")], (P, Q)),
            lambda: sign(draft(record=DrawnRecord(drawn=("nobody",)))),
            lambda: sign(draft(), Resolver({}))[0],
            lambda: sign(draft(names=(replace(P, name="Example P2"), Q)))[0],
        ):
            try:
                result = case()
            except (ClaimSetRefused, ValueError, theme_sheet.Refused) as error:
                texts.append(str(error))
            else:
                texts.append(repr(getattr(result, "reasons", "")))
    texts.append(caplog.text)
    assert not [s for s in secrets if any(s in text for text in texts)]


def test_r58_both_absent_and_equal_non_text_are_not_current():
    for signed, recorded in ((None, None), (b"d1", b"d1"), ("", "")):
        result, resolver = sign(draft(signed=signed, recorded=recorded))
        assert result == claims.Refused((("draft_not_current", ""),), ())
        assert resolver.calls == []


@pytest.mark.parametrize("approved", [1, "True"])
def test_r44_approved_must_be_true_itself(approved):
    result, resolver = sign(draft(), policy=replace(POLICY, approved=approved))
    assert result == claims.Refused((("owner_decisions_pending", ""),), ())
    assert resolver.calls == []


def test_sign_off_with_set_no_longer_valid_is_an_integrity_fault():
    renamed = (replace(P, name="Example P2"), Q)
    resolver = Resolver()
    with pytest.raises(ValueError) as caught:
        sign(draft(names=renamed), resolver)
    assert not isinstance(caught.value, ClaimSetRefused)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert resolver.calls == []
    assert "claim_issuer_differs" not in str(caught.value)

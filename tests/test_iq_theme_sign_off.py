"""Synthetic regressions for IQ slice 3 theme sign-off (plan Task 15, PD-24). The policy and
resolver come from test_iq_theme_evidence.py; nothing in src stands in for slice 2's own."""

import logging
from dataclasses import replace
from datetime import date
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
    _row,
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
    theme_content_digest,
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


def seen_digest(  # noqa: PLR0913 - test helper with keyword overrides
    rows=BASE, names=(P, Q), record=None, pins=PINS, resolver_rows=ROWS, signer=SIGNER
):
    """The digest the analyst saw: made as the draft route makes it, on the state as drafted."""
    record = record or DrawnRecord()
    evaluated = evaluate_theme(rows, names, pins, POLICY, signer, Resolver(resolver_rows))
    sheet = theme_sheet.build(
        record.criteria, record.quarter, names, evaluated.evidence, record.order
    )
    return theme_content_digest(sheet, record.order, evaluated)


def seen_draft(  # noqa: PLR0913 - test helper with keyword overrides
    rows=BASE, names=(P, Q), record=None, pins=PINS, resolver_rows=ROWS, signing_pins=None
):
    """A draft whose request names the digest of its own state; `signing_pins`, when given,
    are the pins the sign-off sees."""
    seen = seen_digest(rows, names, record, pins, resolver_rows)
    at_signing = pins if signing_pins is None else signing_pins
    return draft(rows, names, record, signed=seen, recorded=seen, pins=at_signing)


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
    pins_q = {**PINS, "id:r": PIN_Q}
    result, _ = sign(seen_draft(rows, names, pins=pins_q))
    assert isinstance(result, ThemeReady)
    entry = next(e for e in result.sheet.inventory if e.claim_id == "r1")
    assert (entry.claim.status, entry.period_kind) == ("unresolved", "FY")
    pins_p = {**PINS, "id:r": PIN_P}
    again, _ = sign(seen_draft(rows, names, pins=pins_p))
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
    left_out = DrawnRecord(order=("id:q",), drawn=("x",))
    request = seen_draft(rows, record=left_out, resolver_rows=resolver.rows)
    with mock.patch.object(theme_sheet, "build", wraps=theme_sheet.build) as build:
        result, _ = sign(draft(rows, record=DrawnRecord(drawn=("x",))), resolver)
        assert isinstance(result, claims.Refused)
        assert result.reasons == (("row_not_found", "x"),)
        build.assert_not_called()
        ready, _ = sign(request, resolver)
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
    ready, _ = sign(seen_draft())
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


# Task 15c (PD-27): key A's theme {P, Q}, criteria [C1], order [id:p]; the policy is approved, the
# request names the recorded draft and the drawn claims are the ranked claim c01.
SEEN_RECORD = DrawnRecord(criteria=(LEV,), order=("id:p",), drawn=("c01",))
C01 = tc(sourced("c01", "p-lev"), "id:p")
C11_JUNE = tc(sourced("c11", "q-lev"), "id:q", end=date(2025, 6, 30))
NO_Q_LEV = {k: v for k, v in ROWS.items() if k != "q-lev"}
ROWS_REV = {**ROWS, "p-rev": _row(PIN_P, "Example P", "revenue", "USD millions", "900")}
C20 = tc(
    claims.Sourced("c20", PIN_P, "p-rev", "Example P", "revenue", "FY2025", "USD millions", "900"),
    "id:p",
)
REFUSED_SHEET_CHANGED = claims.Refused((("sheet_changed", ""),), ())
OTHER_Q_RUN = claims.PinnedRun("run-q2", "e" * 64)


def _sheet_of(rows, resolver_rows, pins=PINS):
    evaluated = evaluate_theme(rows, (P, Q), pins, POLICY, SIGNER, Resolver(resolver_rows))
    return theme_sheet.build(
        SEEN_RECORD.criteria, QUARTER, (P, Q), evaluated.evidence, SEEN_RECORD.order
    )


def test_t13c_1_claim_behind_unranked_reason_changes_status_synthetic_regression(caplog):
    rows = (C01, C11_JUNE)
    seen = _sheet_of(rows, ROWS)
    assert [u.reasons[0].code for u in seen.unranked] == ["period_not_in_quarter"]
    changed = _sheet_of(rows, NO_Q_LEV)
    assert [u.reasons[0].code for u in changed.unranked] == ["unresolved"]
    request = seen_draft(rows, record=SEEN_RECORD)
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    result, _ = sign(request, Resolver(NO_Q_LEV))
    assert result == REFUSED_SHEET_CHANGED
    assert caplog.records == []  # nothing is logged at any level on this path


class _AlwaysEqual(str):
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return other == ""  # True only for step 1a's non-empty test; otherwise "equal"

    __hash__ = str.__hash__


def test_t13c_1_permissive_str_subclass_cannot_pass_step_6a_synthetic_regression():
    rows = (C01, C11_JUNE)
    seen = seen_digest(rows, record=SEEN_RECORD)
    forged = _AlwaysEqual(seen)
    request = draft(rows, record=SEEN_RECORD, signed=forged, recorded=forged)
    result, _ = sign(request, Resolver(NO_Q_LEV))
    assert result == REFUSED_SHEET_CHANGED


def test_t13c_2_claim_of_unnamed_metric_changes_status_synthetic_regression():
    rows = (C01, C20)
    seen, changed = _sheet_of(rows, ROWS_REV), _sheet_of(rows, ROWS)
    assert (seen.ranked, seen.unranked, seen.inventory) == (
        changed.ranked,
        changed.unranked,
        changed.inventory,
    )
    result, _ = sign(seen_draft(rows, record=SEEN_RECORD, resolver_rows=ROWS_REV), Resolver(ROWS))
    assert result == REFUSED_SHEET_CHANGED


@pytest.mark.parametrize("pins_at_signing", [{**PINS, "id:q": OTHER_Q_RUN}, {"id:p": PIN_P}])
def test_t13c_3_unranked_issuer_is_repinned_synthetic_regression(pins_at_signing):
    rows = (C01,)
    seen, at_signing = _sheet_of(rows, ROWS), _sheet_of(rows, ROWS, pins_at_signing)
    assert (seen.ranked, seen.unranked, seen.inventory) == (
        at_signing.ranked,
        at_signing.unranked,
        at_signing.inventory,
    )
    result, _ = sign(seen_draft(rows, record=SEEN_RECORD, signing_pins=pins_at_signing))
    assert result == REFUSED_SHEET_CHANGED


def test_t13c_4_nothing_changes_between_draft_and_sign_off_synthetic_regression():
    states = {
        "t13c-1": ((C01, C11_JUNE), ROWS),
        "t13c-2": ((C01, C20), ROWS_REV),
        "t13c-3": ((C01,), ROWS),
        "t2-4": ((C01, tc(sourced("c11", "q-lev"), "id:q")), NO_Q_LEV),
    }
    for rows, resolver_rows in states.values():
        named = seen_digest(rows, record=SEEN_RECORD, resolver_rows=resolver_rows)
        result, _ = sign(
            draft(rows, record=SEEN_RECORD, signed=named, recorded=named),
            Resolver(resolver_rows),
        )
        assert isinstance(result, ThemeReady)
        assert result.content_digest == named
        seen = _sheet_of(rows, resolver_rows)
        assert (result.sheet.ranked, result.sheet.unranked, result.sheet.inventory) == (
            seen.ranked,
            seen.unranked,
            seen.inventory,
        )


def test_r67_earlier_steps_still_come_first_synthetic_regression():
    rows = (C01, C11_JUNE)
    named = seen_digest(rows, record=SEEN_RECORD)
    recorded = {"signed": named, "recorded": named}
    unapproved, _ = sign(draft(rows, record=SEEN_RECORD, **recorded), policy=UNAPPROVED)
    assert unapproved == claims.Refused((("owner_decisions_pending", ""),), ())
    stale, _ = sign(draft(rows, record=SEEN_RECORD, signed="other", recorded=named))
    assert stale == claims.Refused((("draft_not_current", ""),), ())
    gone = {k: v for k, v in ROWS.items() if k != "p-lev"}
    drawn, _ = sign(draft(rows, record=SEEN_RECORD, **recorded), Resolver(gone))
    assert isinstance(drawn, claims.Refused)
    assert drawn.reasons == (("row_not_found", "c01"),)
    revenue = theme_sheet.Criterion("revenue", "USD millions", "FY", "higher_first")
    no_claim = DrawnRecord(criteria=(LEV, revenue), order=())
    other_state = seen_digest(rows, record=no_claim, resolver_rows=NO_Q_LEV)
    assert other_state != seen_digest(rows, record=no_claim)
    missing, _ = sign(  # a digest that differs from the one at signing: step 5 must come first
        draft(rows, record=no_claim, signed=other_state, recorded=other_state)
    )
    assert isinstance(missing, claims.Refused)
    assert missing.reasons == (("criterion_without_claim", "1"),)
    unranked = DrawnRecord(criteria=(LEV,), order=("id:p", "id:q"))
    with pytest.raises(theme_sheet.Refused) as caught:
        sign(draft((C01,), record=unranked, signed=named, recorded=named))
    assert caught.value.code == "order_has_unranked"


def test_r68_sheet_changed_result_is_exact_and_calls_stop_at_the_digest_synthetic_regression():
    rows = (C01, C11_JUNE)
    request = seen_draft(rows, record=SEEN_RECORD)
    calls = []
    resolver = Resolver(NO_Q_LEV)
    real_row = resolver.row

    def row(run, address):
        calls.append("resolver")
        return real_row(run, address)

    resolver.row = row

    def recording(name, real):
        def wrapper(*args, **kwargs):
            result = real(*args, **kwargs)
            calls.append(name)
            return result

        return wrapper

    with (
        mock.patch.object(theme_evidence, "evaluate_theme", recording("evaluate", evaluate_theme)),
        mock.patch.object(theme_sheet, "build", recording("build", theme_sheet.build)),
        mock.patch.object(
            theme_evidence, "theme_content_digest", recording("digest", theme_content_digest)
        ),
    ):
        result = check_theme_sign_off(request, POLICY, SIGNER, resolver)
    assert result == REFUSED_SHEET_CHANGED
    for name in ("evaluate", "build", "digest"):
        assert calls.count(name) == 1
    assert calls.index("evaluate") < calls.index("build") < calls.index("digest")
    assert "resolver" not in calls[calls.index("digest") :]
    assert calls[-1] == "digest"


def test_r69_unpinned_issuer_and_changed_signer_are_refused_synthetic_regression():
    rows = (C01, C11_JUNE)
    unpinned, _ = sign(seen_draft(rows, record=SEEN_RECORD, signing_pins={"id:p": PIN_P}))
    assert unpinned == REFUSED_SHEET_CHANGED
    accepted_rows = (C01, accepted("k", "id:q", "net leverage"))
    request = seen_draft(accepted_rows, record=SEEN_RECORD)
    other_signer = check_theme_sign_off(request, POLICY, SIGNER + 1, Resolver())
    assert other_signer == REFUSED_SHEET_CHANGED
    same_signer = check_theme_sign_off(request, POLICY, SIGNER, Resolver())
    assert isinstance(same_signer, ThemeReady)

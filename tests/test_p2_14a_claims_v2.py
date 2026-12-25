from dataclasses import replace
from decimal import ROUND_DOWN, Context, Decimal, localcontext

import pytest

from deploy_workflow.iq import claims, claims_policy

_PRIMARY = claims.PinnedRun("primary", "a" * 64)
_PEER = claims.PinnedRun("peer", "b" * 64)
_SIGNER = 7
_POLICY = replace(claims_policy.SHIPPED_V2, approved=True)
_ROWS = {
    _PRIMARY: claims.SourceRow(
        _PRIMARY.run_id,
        _PRIMARY.digest,
        "Primary",
        "leverage",
        "FY2026",
        "x",
        "4.2",
        "USD",
        "FY",
        "primary/fy26",
        "4.2x",
    ),
    _PEER: claims.SourceRow(
        _PEER.run_id,
        _PEER.digest,
        "Peer",
        "leverage",
        "FY2026",
        "x",
        "3.8",
        "USD",
        "FY",
        "peer/fy26",
        "3.8x",
    ),
}


class _Rows:
    def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        assert address == "leverage"
        return _ROWS.get(run)


def _cited(claim_id: str, run: claims.PinnedRun) -> claims.Sourced:
    row = _ROWS[run]
    return claims.Sourced(
        claim_id,
        run,
        "leverage",
        row.issuer,
        row.metric,
        row.period,
        row.unit,
        row.value,
        row.currency,
        row.period_kind,
        row.run_folder,
        row.display_text,
    )


def _publish(*pills: claims.Claim) -> claims_policy.PublishVerdict | claims.Refused:
    sheet = claims.Sheet(_PRIMARY, (), pills, "", pinned_runs=(_PEER,))
    return claims_policy.check_publish(sheet, _POLICY, _SIGNER, _Rows())


def test_approval_is_required_before_resolution() -> None:
    cited = replace(_cited("a", _PRIMARY), address="must not be looked up")
    sheet = claims.Sheet(_PRIMARY, (), (cited,), "")
    refusal = claims_policy.check_publish(sheet, claims_policy.SHIPPED_V2, _SIGNER, _Rows())
    assert refusal == claims.Refused((("owner_decisions_pending", ""),), ())


def test_legacy_value_mismatch_keeps_its_reason() -> None:
    altered = replace(_cited("a", _PRIMARY), value="3.1")
    sheet = claims.Sheet(_PRIMARY, (), (altered,), "")
    (item,) = claims.evaluate(sheet, claims_policy.SHIPPED, _SIGNER, _Rows())
    assert item.reason == "value_mismatch"
    refusal = _publish(altered)
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("provenance_mismatch", "a"),)


def test_cited_value_can_have_equivalent_decimal_representation() -> None:
    cited = replace(_cited("a", _PRIMARY), value="4.200")
    verdict = _publish(cited)
    assert isinstance(verdict, claims_policy.PublishVerdict)
    assert verdict.passages == (claims_policy.PublishPassage("4.2x", None),)


def test_cited_source_display_cannot_round_leverage_to_a_whole_multiple(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(_ROWS, _PRIMARY, replace(_ROWS[_PRIMARY], display_text="4x"))
    refusal = _publish(_cited("a", _PRIMARY))
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("provenance_mismatch", "a"),)


@pytest.mark.parametrize(
    ("result", "display", "valid"),
    [
        ("1.1052631578947368421052631578947368421", "1.1053x", True),
        ("1.1053", "1x", False),
        ("1.105", "1.11x", True),
        ("1.105", "1.10x", False),
    ],
)
def test_cross_issuer_ratio_checks_display_against_exact_value(
    result: str, display: str, valid: bool
) -> None:
    ratio = claims.Derived(
        "r",
        "ratio",
        ("b", "a"),
        "Primary",
        "leverage",
        ("FY2026",),
        claims_policy.RATIO_UNIT,
        result,
        display_text=display,
        operand_roles=("denominator", "numerator"),
    )
    with localcontext(Context(prec=3, rounding=ROUND_DOWN)):
        verdict = _publish(ratio, _cited("a", _PRIMARY), _cited("b", _PEER))
    if valid:
        assert isinstance(verdict, claims_policy.PublishVerdict)
        assert verdict.passages[0] == claims_policy.PublishPassage(display, None)
    else:
        assert isinstance(verdict, claims.Refused)
        assert verdict.reasons == (("provenance_mismatch", "r"),)


@pytest.mark.parametrize("display", ["3.1x", "0x", "0.4%", "0.4x (was 5.1x)"])
def test_exact_difference_with_contradicted_display_is_refused(display: str) -> None:
    difference = claims.Derived(
        "d",
        "difference",
        ("a", "b"),
        "Primary",
        "leverage",
        ("FY2026",),
        "x",
        "0.4",
        display_text=display,
    )
    refusal = _publish(difference, _cited("a", _PRIMARY), _cited("b", _PEER))
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("provenance_mismatch", "d"),)


def test_published_digest_covers_display_text() -> None:
    plain = _cited("a", _PRIMARY)
    verdict = _publish(plain)
    textless = _publish(replace(plain, display_text=None))
    assert isinstance(verdict, claims_policy.PublishVerdict)
    assert isinstance(textless, claims_policy.PublishVerdict)
    assert verdict.digest != textless.digest
    assert len(verdict.digest) == 64


def test_ratio_has_38_significant_digits_with_half_even_rounding() -> None:
    ratio = _POLICY.operations["ratio"]
    with localcontext(Context(prec=3, rounding=ROUND_DOWN)):
        result = ratio.compute((Decimal(7), Decimal(6)))
    assert result == Decimal("1.1666666666666666666666666666666666667")


def test_chained_difference_uses_recomputed_values_at_both_display_precisions() -> None:
    coarse = claims.Derived(
        "coarse",
        "ratio",
        ("a", "b"),
        "Primary",
        "leverage",
        ("FY2026",),
        claims_policy.RATIO_UNIT,
        "1.11",
        display_text="1.11x",
    )
    fine = replace(coarse, id="fine", result="1.1053", display_text="1.1053x")
    difference = replace(
        coarse,
        id="difference",
        operation="difference",
        operands=("coarse", "fine"),
        result="0",
        display_text="0x",
    )
    verdict = _publish(difference, coarse, fine, _cited("a", _PRIMARY), _cited("b", _PEER))
    assert isinstance(verdict, claims_policy.PublishVerdict)
    assert verdict.passages[0] == claims_policy.PublishPassage("0x", None)


def test_partial_roles_do_not_invert_a_ratio_silently() -> None:
    ratio = claims.Derived(
        "r",
        "ratio",
        ("a", "b"),
        "Primary",
        "leverage",
        ("FY2026",),
        claims_policy.RATIO_UNIT,
        "1.1053",
        operand_roles=("numerator", "value"),
    )
    refusal = _publish(ratio, _cited("a", _PRIMARY), _cited("b", _PEER))
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("provenance_mismatch", "r"),)
    assert refusal.inventory[0].reason == "operand_roles"


def test_unpinned_peer_is_rejected_even_if_resolver_could_return_it() -> None:
    peer = _cited("b", _PEER)
    sheet = claims.Sheet(_PRIMARY, (), (peer,), "")
    refusal = claims_policy.check_publish(sheet, _POLICY, _SIGNER, _Rows())
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("provenance_mismatch", "b"),)
    assert refusal.inventory[0].reason == "not_pinned_run"


def test_override_from_another_signer_is_refused() -> None:
    refusal = _publish(claims.Accepted("override", "Net leverage 3.9x", _SIGNER + 1))
    assert isinstance(refusal, claims.Refused)
    assert refusal.reasons == (("not_accepted", "override"),)


@pytest.mark.parametrize(
    ("unit", "value", "display", "valid"),
    [
        ("USD millions", "60", "$60m", True),
        ("USD millions", "60", "€60m", False),
        ("USD millions", "60", "$60", False),
        ("USD millions", "0.00006", "$60", True),
        ("USD millions", "1250", "1,250", True),
        ("USD millions", "1250.50", "USD 1,250.50m", True),
        ("USD millions", "1250", "12,50", False),
        ("USD millions", "60", "UſD 60m", False),
        ("USD billions", "3.2", "$3.2bn", True),
        ("USD millions", "3200", "$3.2bn", True),
        ("USD millions", "3.2", "$3.2bn", False),
        ("EUR thousands", "-12.5", "-€12.5k", True),
        ("GBP", "60", "GBP 60", True),
    ],
)
def test_cited_amount_checks_currency_grouping_and_scale(
    monkeypatch: pytest.MonkeyPatch, unit: str, value: str, display: str, valid: bool
) -> None:
    source = replace(
        _ROWS[_PRIMARY],
        metric="revenue",
        unit=unit,
        value=value,
        currency=unit.split()[0],
        display_text=None,
    )
    monkeypatch.setitem(_ROWS, _PRIMARY, source)
    verdict = _publish(replace(_cited("amount", _PRIMARY), display_text=display))
    if valid:
        assert isinstance(verdict, claims_policy.PublishVerdict)
        assert verdict.passages == (claims_policy.PublishPassage(display, None),)
    else:
        assert isinstance(verdict, claims.Refused)
        assert verdict.reasons == (("provenance_mismatch", "amount"),)
        monkeypatch.setitem(_ROWS, _PRIMARY, replace(source, display_text=display))
        assert _publish(_cited("amount", _PRIMARY)) == verdict

import ast
from dataclasses import fields, replace
from pathlib import Path

import pytest

from deploy_workflow import calc_checks
from deploy_workflow.iq.claims import (
    Accepted,
    Evaluated,
    PinnedRun,
    Policy,
    Quantity,
    Ready,
    Refused,
    Sheet,
    check_sign_off,
    content_digest,
    evaluate,
    quantities_in,
)
from deploy_workflow.iq.claims_policy import DRAFT_QUANTITY_WORDS
from tests.iq_claims_case import A1, C, J1, OTHER, PIN, ROWS, SIGNER, Resolver

SRC = Path(__file__).resolve().parents[1] / "src"
C1, C2, C3 = (C[key] for key in ("c1", "c2", "c3"))
C1_DIGEST = "7201bfa9b1650c942f36d479550d5eff447b40da36da3e5564b915bdce2ac9c2"
TEST_POLICY = Policy(DRAFT_QUANTITY_WORDS, approved=True)


def _unexpected(*args):
    raise AssertionError("Unexpected call")


def _sheet(*claims, pinned=PIN, wording=("Leverage",), judgement=J1):
    return Sheet(pinned, wording, claims, judgement)


def _check(sheet, *, reasons=(), resolver=None):
    resolver = Resolver() if resolver is None else resolver
    inventory = evaluate(sheet, TEST_POLICY, SIGNER, resolver)
    result = check_sign_off(sheet, TEST_POLICY, SIGNER, resolver)
    if reasons:
        assert result == Refused(reasons, inventory)
    else:
        assert isinstance(result, Ready)
        assert result.inventory == inventory
    return inventory


def _claim(claim, status, reason=None, *, resolver=None):
    reasons = ((reason, claim.id),) if reason else ()
    inventory = _check(_sheet(claim), reasons=reasons, resolver=resolver)
    assert inventory[-1] == Evaluated(claim, status, reason)
    return inventory


def _wrong_row(**changes):
    return Resolver(ROWS | {"r1": replace(ROWS["r1"], **changes)})


def test_f1_sourced_claim_passes_and_calc_issues_is_not_called(monkeypatch):
    monkeypatch.setattr(calc_checks, "calc_issues", _unexpected)
    resolver = Resolver()
    assert _claim(C1, "sourced", resolver=resolver) == (Evaluated(C1, "sourced", None),)
    assert resolver.calls == [(PIN, "r1"), (PIN, "r1")]


def test_claims_imports_nothing_from_deploy_workflow_outside_iq():
    for name in ("claims", "claims_policy"):
        source = SRC / "deploy_workflow" / "iq" / f"{name}.py"
        for node in ast.walk(ast.parse(source.read_bytes())):
            if isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                assert node.level < 2
                imports = [node.module or ""]
            else:
                continue
            for module in imports:
                parts = module.split(".")
                if parts[0] == "deploy_workflow":
                    assert parts[:2] == ["deploy_workflow", "iq"]


def test_f2_value_mismatch_is_refused():
    _claim(C1, "unresolved", "value_mismatch", resolver=_wrong_row(value="6.1"))


def test_f3_unsupported_statement():
    claim = Accepted("a3", "We expect margin of 31%", None)
    _claim(claim, "unresolved", "not_accepted")
    margin = replace(C1, address="none", metric="margin", unit="%", value="31")
    _claim(margin, "unresolved", "row_not_found")
    _claim(replace(claim, accepted_by=7), "accepted")


def test_f6_metric_mismatch():
    _claim(replace(C1, metric="net leverage"), "unresolved", "metric_mismatch")


def test_f7_net_leverage_is_sourced():
    _claim(C2, "sourced")


def test_f8_free_text_has_no_field():
    assert [field.name for field in fields(Sheet)] == ["pinned", "wording", "claims", "judgement"]
    types = {field.name: field.type for field in fields(Sheet)}
    assert {name for name, annotation in types.items() if annotation in (str, tuple[str, ...])} == {
        "wording",
        "judgement",
    }
    assert types["pinned"] == PinnedRun | None
    wording = _sheet(C1, wording=("Leverage doubled",))
    _check(wording, reasons=(("quantity_outside_claim", "doubled"),))
    judgement = _sheet(C1, judgement="Leverage doubled")
    _check(judgement, reasons=(("judgement_quantity_word", "doubled"),))


def test_j1_judgement_with_no_quantity_passes():
    _check(_sheet(C1, C2))


def test_j2_doubled_is_named():
    sheet = _sheet(C3, C1, judgement="Leverage doubled and we are less comfortable.")
    _check(sheet, reasons=(("judgement_quantity_word", "doubled"),))


def test_j3_six_and_the_digit():
    for quantity, reason in (("six", "judgement_quantity_word"), ("6", "judgement_digit")):
        sheet = _sheet(judgement=f"Interest is covered {quantity} times.")
        _check(sheet, reasons=((reason, quantity),))
    _check(_sheet(C["c8"], judgement="Interest is well covered."))


def test_sheet_with_no_pinned_run():
    resolver = Resolver()
    sheet = _sheet(C1, A1, pinned=None)
    missing = (("no_pinned_run", "c1"),)
    assert _check(sheet, resolver=resolver, reasons=missing) == (
        Evaluated(C1, "unresolved", "no_pinned_run"),
        Evaluated(A1, "accepted", None),
    )
    _check(_sheet(A1, pinned=None), resolver=resolver)
    assert resolver.calls == []


def test_claim_accepted_by_another_account():
    _claim(replace(A1, accepted_by=8), "unresolved", "not_accepted")


def test_boolean_signer_accepts_nothing():
    claim = replace(A1, accepted_by=1)
    assert evaluate(_sheet(claim), TEST_POLICY, True, Resolver()) == (
        Evaluated(claim, "unresolved", "not_accepted"),
    )


def test_row_of_another_run():
    _claim(C["c5"], "unresolved", "row_not_in_pinned_run")
    _claim(C1, "unresolved", "row_not_in_pinned_run", resolver=_wrong_row(digest=OTHER.digest))


def test_claim_naming_another_run():
    resolver = Resolver()
    _claim(replace(C1, run=OTHER), "unresolved", "not_pinned_run", resolver=resolver)
    assert resolver.calls == []


def test_sourced_field_mismatches():
    for field, value in (
        ("issuer", "Example Q"),
        ("issuer", "example p"),
        ("period", "FY2024"),
        ("unit", "times"),
        ("value", "6.20"),
        ("value", " 6.2"),
    ):
        _claim(replace(C1, **{field: value}), "unresolved", f"{field}_mismatch")


def test_sourced_checks_run_in_one_order():
    for changes, reason in (
        ({"issuer": "Example Q", "value": "7"}, "issuer_mismatch"),
        ({"metric": "net leverage", "unit": "times"}, "metric_mismatch"),
        ({"period": "FY2024", "value": "7"}, "period_mismatch"),
    ):
        _claim(replace(C1, **changes), "unresolved", reason)


def test_no_call_under_src_builds_an_approved_policy():
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_bytes())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            approved = [kw.value for kw in node.keywords if kw.arg == "approved"]
            if name == "replace":
                assert not approved, path
            if name == "Policy":
                assert all(kw.arg is not None for kw in node.keywords), path
                assert not any(isinstance(arg, ast.Starred) for arg in node.args), path
                values = approved + list(node.args[2:3])
                assert len(values) == 1, path
                assert isinstance(values[0], ast.Constant) and values[0].value is False, path


def test_wording_is_refused_for_digits_and_words():
    sheet = _sheet(C1, wording=("Top 5 risks", "Twice yearly"))
    _check(sheet, reasons=(("digit_outside_claim", "5"), ("quantity_outside_claim", "Twice")))


def test_duplicate_claim_ids():
    with pytest.raises(ValueError):
        _sheet(C1, replace(C1))


def test_refusal_lists_every_cause_in_order():
    sheet = _sheet(
        C1,
        Accepted("a3", "We expect margin of 31%", None),
        wording=("Top 5 risks",),
        judgement="Leverage doubled, cover is 6 times, half of peers.",
    )
    reasons = (
        ("value_mismatch", "c1"),
        ("not_accepted", "a3"),
        ("digit_outside_claim", "5"),
        ("judgement_quantity_word", "doubled"),
        ("judgement_digit", "6"),
        ("judgement_quantity_word", "half"),
    )
    _check(sheet, resolver=_wrong_row(value="6.1"), reasons=reasons)


def test_quantities_in():
    for text, expected in (
        ("sixteen", [("word", "sixteen", 0)]),
        ("Sixty-six", [("word", "Sixty", 0), ("word", "six", 6)]),
        ("Doubled.", [("word", "Doubled", 0)]),
        ("covered 6 times.", [("digit", "6", 8)]),
        ("(6.2x)", [("digit", "6.2x", 1)]),
        ("FY2025, twice", [("digit", "FY2025", 0), ("word", "twice", 8)]),
        ("6-six", [("digit", "6-six", 0)]),
        ("six and six", [("word", "six", 0), ("word", "six", 8)]),
        (
            "half, third; quarter!",
            [("word", "half", 0), ("word", "third", 6), ("word", "quarter", 13)],
        ),
        ("covered \u0666 times", [("digit", "\u0666", 8)]),
        ("sixfold", []),
        ("", []),
    ):
        quantities = tuple(Quantity(*item) for item in expected)
        assert quantities_in(text, DRAFT_QUANTITY_WORDS) == quantities


def test_draft_list_is_the_literal_list():
    expected = (
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy "
        "eighty ninety hundred thousand million billion trillion half halves halved third thirds "
        "quarter quarters fifth fifths sixth sixths seventh sevenths eighth eighths ninth ninths "
        "tenth tenths double doubled doubles doubling twice triple tripled treble trebled "
        "quadruple quadrupled dozen"
    ).split()
    assert DRAFT_QUANTITY_WORDS == tuple(expected)
    assert len(set(expected)) == len(expected) == 64
    assert all(word.islower() for word in expected)


def test_content_digest_vectors():
    sheet = _sheet(C1)
    inventory = (Evaluated(C1, "sourced", None),)
    assert content_digest(sheet, inventory) == C1_DIGEST
    unicode_sheet = replace(sheet, judgement="The communiqué to lenders was candid.")
    digest = content_digest(unicode_sheet, inventory)
    assert digest == "a28c58df098e5fe83c25c63153cf709b006c33187f827bb9f94076cf57f00449"
    assert digest != "f7c9505bdbe2266861597e0b18e644800fc88914fa7646c2f1b7a1056e8adc22"
    assert content_digest(_sheet(A1, pinned=None), (Evaluated(A1, "accepted", None),)) == (
        "d431825e83435b910d720632f07c3578c1748ed01536951e62e3eb11bdf6c0cb"
    )


def test_content_digest_moves_with_every_part():
    sheet = _sheet(C3, C1, A1, wording=("Leverage", "Outlook"))
    inventory = (
        Evaluated(C3, "sourced", None),
        Evaluated(C1, "sourced", None),
        Evaluated(A1, "accepted", None),
    )
    original = content_digest(sheet, inventory)
    assert len(original) == 64 and set(original) <= set("0123456789abcdef")
    clone = tuple(replace(item, claim=replace(item.claim)) for item in inventory)
    cloned_sheet = replace(sheet, claims=tuple(item.claim for item in clone))
    assert content_digest(cloned_sheet, clone) == original
    compared = {original}

    def add(draft, rows):
        digest = content_digest(draft, rows)
        assert digest not in compared
        compared.add(digest)

    def vary(index, **fields):
        for name, value in fields.items():
            updated = list(inventory)
            item = inventory[index]
            updated[index] = replace(item, claim=replace(item.claim, **{name: value}))
            add(replace(sheet, claims=tuple(row.claim for row in updated)), updated)

    vary(
        1,
        id="new-c",
        run=replace(PIN, run_id="other"),
        address="r20",
        issuer="Example Q",
        metric="net leverage",
        period="FY2024",
        unit="times",
        value="6.20",
    )
    vary(1, run=replace(PIN, digest=OTHER.digest))
    vary(2, id="new-a", statement="Sponsor support is uncertain", accepted_by=8)
    for reason in ("value_mismatch", "row_not_found"):
        add(sheet, (inventory[0], Evaluated(C1, "unresolved", reason), *inventory[2:]))
    add(replace(sheet, claims=(C1, C3, A1)), (inventory[1], inventory[0], inventory[2]))
    for changes in (
        {"judgement": J1[:-1] + "!"},
        {"wording": ("Credit", "Outlook")},
        {"wording": ("Outlook", "Leverage")},
        {"pinned": replace(PIN, digest=OTHER.digest)},
        {"pinned": replace(PIN, run_id=OTHER.run_id)},
        {"pinned": None},
    ):
        add(replace(sheet, **changes), inventory)


def test_content_digest_refuses_a_foreign_inventory():
    sheet = _sheet(C1, C2)
    first, second = Evaluated(C1, "sourced", None), Evaluated(C2, "sourced", None)
    for inventory in (
        (first,),
        (first, second, first),
        (second, first),
        (first, replace(second, claim=replace(C2, value="5.10"))),
    ):
        with pytest.raises(ValueError):
            content_digest(sheet, inventory)


# Fix round 1
def test_content_digest_refuses_equal_claims_with_different_serializations():
    claim = Accepted("a1", "Sponsor support is firm", 1)
    sheet = Sheet(None, ("Outlook",), (claim,), "")
    inventory = (Evaluated(replace(claim, accepted_by=True), "accepted", None),)
    with pytest.raises(ValueError, match="^Inventory does not match the sheet$"):
        content_digest(sheet, inventory)


def test_ready_carries_the_content_digest():
    assert check_sign_off(_sheet(C1), TEST_POLICY, SIGNER, Resolver()) == Ready(
        C1_DIGEST, (Evaluated(C1, "sourced", None),)
    )


def test_unapproved_policy_refuses_before_resolving_claims():
    policy = Policy(DRAFT_QUANTITY_WORDS, approved=False)
    resolver = Resolver()
    assert check_sign_off(_sheet(C1, A1), policy, SIGNER, resolver) == Refused(
        (("owner_decisions_pending", ""),), ()
    )
    assert resolver.calls == []


def test_claim_and_row_must_match_both_run_identity_fields():
    resolver = Resolver()
    for run in (replace(PIN, digest=OTHER.digest), replace(PIN, run_id=OTHER.run_id)):
        _claim(replace(C1, run=run), "unresolved", "not_pinned_run", resolver=resolver)
    assert resolver.calls == []
    _claim(C1, "unresolved", "row_not_in_pinned_run", resolver=_wrong_row(run_id=OTHER.run_id))


def test_truthy_approval_other_than_true_is_refused():
    policy = Policy(DRAFT_QUANTITY_WORDS, approved="false")
    resolver = Resolver()
    assert check_sign_off(_sheet(C1), policy, SIGNER, resolver) == Refused(
        (("owner_decisions_pending", ""),), ()
    )
    assert resolver.calls == []


def test_boolean_acceptance_cannot_sign():
    claim = replace(A1, accepted_by=True)
    assert check_sign_off(_sheet(claim), TEST_POLICY, 1, Resolver()) == Refused(
        (("not_accepted", claim.id),), (Evaluated(claim, "unresolved", "not_accepted"),)
    )


def test_wording_must_be_a_tuple():
    with pytest.raises(TypeError, match="^Sheet wording must be a tuple$"):
        _sheet(C1, wording="Leverage doubled")

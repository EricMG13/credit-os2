import ast
import decimal
import threading
from dataclasses import fields, replace
from decimal import Decimal, localcontext
from itertools import permutations
from pathlib import Path

import pytest

from deploy_workflow import calc_checks
from deploy_workflow.iq.claims import (
    Accepted,
    Derived,
    Evaluated,
    Operation,
    Output,
    PinnedRun,
    Policy,
    Quantity,
    Ready,
    Refused,
    Sheet,
    binding_digest,
    check_sign_off,
    content_digest,
    evaluate,
    quantities_in,
)
from deploy_workflow.iq.claims_policy import DRAFT_QUANTITY_WORDS
from tests.iq_claims_case import A1, J1, OTHER, PIN, ROWS, SIGNER, C, Resolver

SRC = Path(__file__).resolve().parents[1] / "src"
C1, C2, C3 = (C[key] for key in ("c1", "c2", "c3"))
P1 = Derived("p1", "pick", ("c1",), "Example P", "gross leverage", ("FY2025",), "x", "6.2")
DX = Derived(
    "dx",
    "quotient",
    ("c3", "c1"),
    "Example P",
    "gross leverage",
    ("FY2024", "FY2025"),
    "test multiple",
    "2",
)
C1_DIGEST = "7201bfa9b1650c942f36d479550d5eff447b40da36da3e5564b915bdce2ac9c2"


def _unexpected(*args):
    raise AssertionError("Unexpected call")


def _pick_output(operands):
    first = operands[0]
    return Output(first.issuer, first.metric, first.periods, first.unit)


def _pair_output(operands, unit):
    first, second = operands
    return Output(first.issuer, first.metric, (first.periods[0], second.periods[0]), unit)


def _zero(values):
    raise ZeroDivisionError


def _quotient(values):
    if values[0] == 0:
        raise ZeroDivisionError
    return values[1] / values[0]


TEST_POLICY = Policy(
    {
        "pick": Operation(lambda values: values[0], _pick_output),
        "no_rule": Operation(lambda values: values[0], None),
        "zero": Operation(_zero, _pick_output),
        "too_fine": Operation(lambda values: values[0].quantize(Decimal("1E-60")), _pick_output),
        "quotient": Operation(_quotient, lambda ops: _pair_output(ops, "test multiple")),
        "minus": Operation(
            lambda values: values[0] - values[1], lambda ops: _pair_output(ops, ops[0].unit)
        ),
    },
    DRAFT_QUANTITY_WORDS,
    approved=True,
)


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


def _claim(claim, status, reason=None, *, others=(), resolver=None):
    reasons = ((reason, claim.id),) if reason else ()
    inventory = _check(_sheet(*others, claim), reasons=reasons, resolver=resolver)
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


def test_f4_unsupported_operation(monkeypatch):
    monkeypatch.setattr(calc_checks, "calc_issues", _unexpected)
    derived = replace(DX, id="d4", operation="cagr")
    _claim(derived, "unresolved", "unsupported_operation", others=(C3, C1))


def test_f6_metric_mismatch():
    _claim(replace(C1, metric="net leverage"), "unresolved", "metric_mismatch")


def test_f7_net_leverage_is_sourced():
    _claim(C2, "sourced")


def test_f8_free_text_has_no_field():
    assert [field.name for field in fields(Sheet)] == [
        "pinned",
        "wording",
        "claims",
        "judgement",
        "pinned_runs",
    ]
    types = {field.name: field.type for field in fields(Sheet)}
    assert {name for name, annotation in types.items() if annotation in (str, tuple[str, ...])} == {
        "wording",
        "judgement",
    }
    assert types["pinned"] == PinnedRun | None
    assert types["pinned_runs"] == tuple[PinnedRun, ...]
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
    sheet = _sheet(C1, A1, P1, pinned=None)
    inventory = _check(sheet, resolver=resolver, reasons=(*missing, ("operand_unresolved", "p1")))
    assert inventory[-1] == Evaluated(P1, "unresolved", "operand_unresolved")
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
        ("value", "\u0666.\u0662"),
    ):
        _claim(replace(C1, **{field: value}), "unresolved", f"{field}_mismatch")


def test_sourced_checks_run_in_one_order():
    for changes, reason in (
        ({"issuer": "Example Q", "value": "7"}, "issuer_mismatch"),
        ({"metric": "net leverage", "unit": "times"}, "metric_mismatch"),
        ({"period": "FY2024", "value": "7"}, "period_mismatch"),
    ):
        _claim(replace(C1, **changes), "unresolved", reason)


def test_pick_is_recomputed():
    _claim(P1, "recomputed", others=(C1,))
    _claim(replace(P1, result="6.20"), "recomputed", others=(C1,))
    _claim(replace(P1, result="6.3"), "unresolved", "recomputed_differs", others=(C1,))
    _claim(replace(P1, id="nested", operands=("p1",)), "recomputed", others=(C1, P1))


def test_engine_output_checks():
    for changes, reason in (
        ({"issuer": "Example Q"}, "output_issuer"),
        ({"metric": "net leverage"}, "output_metric"),
        ({"periods": ("FY2024",)}, "period_relation"),
        ({"unit": "times"}, "output_unit"),
        ({"issuer": "Example Q", "unit": "times"}, "output_issuer"),
    ):
        _claim(replace(P1, **changes), "unresolved", reason, others=(C1,))


def test_operand_checks():
    a9 = replace(A1, id="a9")
    for operands, other, reason in (
        (("zz",), (), "operand_missing"),
        ((), (), "no_operands"),
        (("a9",), (a9,), "operand_not_checked"),
        (("c11",), (C["c11"],), "not_numeric"),
    ):
        inventory = _claim(replace(P1, operands=operands), "unresolved", reason, others=other)
        if operands == ("c11",):
            assert inventory[0] == Evaluated(C["c11"], "sourced", None)
    for operands in (("c1",), ("a9", "c1")):
        sheet = _sheet(C1, a9, replace(P1, operands=operands))
        reasons = (("value_mismatch", "c1"), ("operand_unresolved", "p1"))
        _check(sheet, resolver=_wrong_row(value="6.1"), reasons=reasons)
    other_digits = "\u0666.\u0662"
    inventory = _claim(
        replace(P1, operands=("c1",)),
        "unresolved",
        "not_numeric",
        others=(replace(C1, value=other_digits),),
        resolver=_wrong_row(value=other_digits),
    )
    assert inventory[0] == Evaluated(replace(C1, value=other_digits), "sourced", None)


def test_operation_with_no_output_rule():
    _claim(replace(P1, operation="no_rule"), "unresolved", "no_output_rule", others=(C1,))


def test_unknown_output_rule_code_raises():
    operation = Operation(lambda values: values[0], lambda operands: "bogus")
    policy = replace(TEST_POLICY, operations={"bad": operation})
    sheet = _sheet(C1, replace(P1, operation="bad"))
    with pytest.raises(ValueError, match="^Unknown output rule failure code$"):
        evaluate(sheet, policy, SIGNER, Resolver())


def test_computation_failures():
    for operation, reason in (("zero", "division_by_zero"), ("too_fine", "not_computable")):
        _claim(replace(P1, operation=operation), "unresolved", reason, others=(C1,))


def test_default_context_traps_change_no_status():
    sheet = _sheet(C1, replace(P1, operation="too_fine"))
    reasons = []

    def evaluate_in_thread():
        reasons.append(evaluate(sheet, TEST_POLICY, SIGNER, Resolver())[-1].reason)

    traps = decimal.DefaultContext.traps
    previous = traps[decimal.InvalidOperation]
    try:
        traps[decimal.InvalidOperation] = False
        thread = threading.Thread(target=evaluate_in_thread)
        thread.start()
        thread.join()
    finally:
        traps[decimal.InvalidOperation] = previous

    assert reasons == ["not_computable"]


def test_result_must_read_as_a_number():
    for result in (
        "two",
        "2x",
        "2.",
        ".5",
        "+2",
        "6.2\n",
        "1234567890123456",
        "6.2000000000000",
        "\u0666.\u0662",
        "\uff16.\uff12",
        "\u09ea",
        "6.\u0662",
    ):
        _claim(replace(P1, result=result), "unresolved", "not_numeric", others=(C1,))


def _q(operands, periods, result):
    return Derived(
        "q", "quotient", operands, "Example P", "revenue", periods, "test multiple", result
    )


def _comparison(operands, periods, passing, failing):
    claims = tuple(C[key] for key in operands)
    for result in passing:
        _claim(_q(operands, periods, result), "recomputed", others=claims)
    for result in failing:
        _claim(_q(operands, periods, result), "unresolved", "recomputed_differs", others=claims)


def test_result_must_be_exact():
    _comparison(("c7", "c6"), ("FY2024", "FY2025"), ("2.5", "2.50"), ("2", "3", "2.6"))


def test_rounding_needs_two_places():
    _comparison(("c13", "c6"), ("FY2023", "FY2025"), ("3.33", "3.333"), ("3.3", "3", "3.34"))
    _comparison(("c6", "c15"), ("FY2025", "FY2026"), ("0.125", "0.12"), ("0.13", "0.1"))


def test_values_at_the_length_limit():
    operands, periods = ("c16", "c17"), ("FY2019", "FY2018")
    claims = (C["c16"], C["c17"])
    minus = Derived(
        "m",
        "minus",
        operands,
        "Example P",
        "revenue",
        periods,
        "USD millions",
        "999999999999999.999999999998",
    )
    _claim(minus, "recomputed", others=claims)
    quotient = _q(operands[::-1], periods[::-1], "999999999999999999999999999")
    _claim(quotient, "unresolved", "not_numeric", others=claims)


def test_ambient_decimal_context_changes_nothing():
    with localcontext() as ctx:
        ctx.prec = 3
        test_result_must_be_exact()
        test_rounding_needs_two_places()
        test_values_at_the_length_limit()


def _policy_imports(nodes: list[ast.AST], module: str) -> set[str]:
    package = "deploy_workflow.iq"
    qualified = f"{package}.{module}"
    names = {f"{qualified}.Policy"}
    for node in nodes:
        if isinstance(node, ast.Import):
            names.update(
                f"{alias.asname or alias.name}.Policy"
                for alias in node.names
                if alias.name == qualified
            )
        elif isinstance(node, ast.ImportFrom):
            source = node.module
            if node.level and source is not None and (source == "iq" or source.startswith("iq.")):
                source = f"deploy_workflow.{source}"
            if source in (package, None):
                names.update(
                    f"{alias.asname or alias.name}.Policy"
                    for alias in node.names
                    if alias.name == module
                )
            elif source in (qualified, module):
                names.update(
                    alias.asname or alias.name for alias in node.names if alias.name == "Policy"
                )
    return names


def _assert_unapproved_policies(source: str | bytes, path: Path) -> None:
    nodes = list(ast.walk(ast.parse(source, filename=str(path))))
    claims = _policy_imports(nodes, "claims") | _policy_imports(nodes, "claims_policy")
    outbound = _policy_imports(nodes, "outbound")
    policy_names = claims | outbound
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "id", getattr(node.func, "attr", None))
        approved = [kw.value for kw in node.keywords if kw.arg == "approved"]
        if name == "replace":
            assert not approved, path
        if name != "Policy" and name not in policy_names:
            continue
        target = ast.unparse(node.func)
        assert all(kw.arg is not None for kw in node.keywords), path
        assert not any(isinstance(arg, ast.Starred) for arg in node.args), path
        values = approved + list(node.args[2:3])
        if target in outbound and target not in claims and not values:
            continue
        assert len(values) == 1, path
        assert isinstance(values[0], ast.Constant) and values[0].value is False, path


def test_no_call_under_src_builds_an_approved_policy():
    for path in SRC.rglob("*.py"):
        _assert_unapproved_policies(path.read_bytes(), path)


@pytest.mark.parametrize("package", ["deploy_workflow.iq", "..iq"])
@pytest.mark.parametrize("claims_module", ["claims", "claims_policy"])
def test_policy_guard_checks_claims_in_a_module_that_uses_outbound_policy(
    package: str, claims_module: str
) -> None:
    path = Path("mixed_policies.py")
    source = f"""\
from {package} import claims_policy, outbound
from {package}.{claims_module} import Policy as ClaimsPolicy
from {package}.outbound import Policy as OutboundPolicy

outbound.Policy(guard, notify)
OutboundPolicy(guard, notify)
ClaimsPolicy(operations, words, approved=False)
"""
    _assert_unapproved_policies(source, path)
    for call in (
        "outbound.Policy(guard, notify, approved=True)",
        "OutboundPolicy(guard, notify, approved=True)",
        "ClaimsPolicy(operations, words)",
        "ClaimsPolicy(operations, words, approved=True)",
        "claims_policy.Policy(operations, words, True)",
        "claims_policy.Policy(*args, approved=False)",
        "claims_policy.Policy(operations, words, **kwargs)",
        "replace(policy, approved=True)",
    ):
        with pytest.raises(AssertionError, match=path.stem):
            _assert_unapproved_policies(source + call, path)


PA = replace(P1, id="pA", operands=("pB",))
PB = replace(P1, id="pB", operands=("pA",))
PC = replace(P1, id="pC", operands=("pA",))


def test_cycles():
    for first, reason in (
        (PA, "operand_cycle"),
        (replace(PA, operation="cagr"), "unsupported_operation"),
        (replace(PA, operands=("pB", "zz")), "operand_missing"),
    ):
        reasons = ((reason, "pA"), ("operand_cycle", "pB"), ("operand_unresolved", "pC"))
        _check(_sheet(first, PB, PC), reasons=reasons)
    _claim(replace(PA, operands=("pA",)), "unresolved", "operand_cycle")


def test_sheet_order_changes_no_status():
    expected = {
        "c1": ("sourced", None),
        "a1": ("accepted", None),
        "p1": ("recomputed", None),
        "pA": ("unresolved", "operand_cycle"),
        "pB": ("unresolved", "operand_cycle"),
        "pC": ("unresolved", "operand_unresolved"),
    }
    for ordering in permutations((C1, A1, PA, PB, PC, P1)):
        inventory = evaluate(_sheet(*ordering), TEST_POLICY, SIGNER, Resolver())
        assert {item.claim.id: (item.status, item.reason) for item in inventory} == expected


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
    expected = [
        "zero",
        "one",
        "two",
        "three",
        "four",
        "five",
        "six",
        "seven",
        "eight",
        "nine",
        "ten",
        "eleven",
        "twelve",
        "thirteen",
        "fourteen",
        "fifteen",
        "sixteen",
        "seventeen",
        "eighteen",
        "nineteen",
        "twenty",
        "thirty",
        "forty",
        "fifty",
        "sixty",
        "seventy",
        "eighty",
        "ninety",
        "hundred",
        "thousand",
        "million",
        "billion",
        "trillion",
        "half",
        "halves",
        "halved",
        "third",
        "thirds",
        "quarter",
        "quarters",
        "fifth",
        "fifths",
        "sixth",
        "sixths",
        "seventh",
        "sevenths",
        "eighth",
        "eighths",
        "ninth",
        "ninths",
        "tenth",
        "tenths",
        "double",
        "doubled",
        "doubles",
        "doubling",
        "twice",
        "triple",
        "tripled",
        "treble",
        "trebled",
        "quadruple",
        "quadrupled",
        "dozen",
    ]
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
    sheet = _sheet(C3, C1, DX, A1, wording=("Leverage", "Outlook"))
    inventory = (
        Evaluated(C3, "sourced", None),
        Evaluated(C1, "sourced", None),
        Evaluated(DX, "recomputed", None),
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
    vary(
        2,
        id="new-d",
        operation="minus",
        operands=("c2", "c1"),
        issuer="Example Q",
        metric="net leverage",
        periods=DX.periods[::-1],
        unit="x",
        result="2.0",
    )
    vary(2, operands=("c1", "c3"))
    vary(3, id="new-a", statement="Sponsor support is uncertain", accepted_by=8)
    for reason in ("value_mismatch", "row_not_found"):
        add(sheet, (inventory[0], Evaluated(C1, "unresolved", reason), *inventory[2:]))
    add(replace(sheet, claims=(C1, C3, DX, A1)), (inventory[1], inventory[0], *inventory[2:]))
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


BINDING = {
    "content": C1_DIGEST,
    "signer_id": 7,
    "kind": "tear_sheet",
    "label": "private",
    "audience": (9, 12),
    "destinations": ("signed-sheets",),
}
PUBLIC = {
    "label": "public",
    "audience": "public",
    "destinations": ("signed-sheets", "deliverables-tile"),
}


def test_binding_digest_vectors():
    assert binding_digest(**(BINDING | {"audience": (12, 9, 9)})) == (
        "94409c78b4e580c99d07a32867e963258826629bf380462ffb02d641a5494b56"
    )
    assert binding_digest(**(BINDING | PUBLIC)) == (
        "174f0d4e86cdd4c8c7532cb14cfbb593eabe4d91bfb3c11ea6776d872b0b08a1"
    )


def test_binding_digest_moves_with_every_field():
    variants = (
        {},
        {"content": "a" * 64},
        {"signer_id": 8},
        {"kind": "theme_sheet"},
        {"audience": (9, 13)},
        {"audience": (9, 12, 13)},
        {"destinations": ("deliverables-tile",)},
        {"destinations": ("deliverables-tile", "signed-sheets")},
        PUBLIC,
    )
    assert len({binding_digest(**(BINDING | change)) for change in variants}) == len(variants)
    reordered = {"audience": (12, 9, 9), "destinations": ("signed-sheets", "signed-sheets")}
    assert binding_digest(**(BINDING | reordered)) == (
        "94409c78b4e580c99d07a32867e963258826629bf380462ffb02d641a5494b56"
    )


def test_binding_digest_refuses_a_label_and_audience_that_disagree():
    for label, audience in (
        ("public", (9,)),
        ("public", ()),
        ("private", "public"),
        ("private", ()),
        ("private", (0,)),
        ("private", (True,)),
        ("private", ("9",)),
        ("Public", "public"),
    ):
        with pytest.raises(ValueError):
            binding_digest(**(BINDING | {"label": label, "audience": audience}))
    with pytest.raises(ValueError):
        binding_digest(**(BINDING | {"kind": ""}))


def test_binding_digest_refuses_bare_text_destinations():
    with pytest.raises(ValueError):
        binding_digest(**(BINDING | {"destinations": "signed-sheets"}))


@pytest.mark.parametrize("audience", (b"\x09\x0c", bytearray(b"\x09")))
def test_binding_digest_refuses_a_bytes_audience(audience):
    with pytest.raises(ValueError):
        binding_digest(**(BINDING | {"audience": audience}))


@pytest.mark.parametrize("content", (None, 7, "", ["x"]))
def test_binding_digest_refuses_content_that_is_not_text(content):
    with pytest.raises(ValueError):
        binding_digest(**(BINDING | {"content": content}))


def test_binding_digest_refuses_a_bad_signer_id():
    public_binding = BINDING | PUBLIC | {"destinations": ("signed-sheets",)}
    for signer in (0, -1, True, 7.0):
        with pytest.raises(ValueError):
            binding_digest(**(public_binding | {"signer_id": signer}))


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
    policy = Policy({}, DRAFT_QUANTITY_WORDS, approved=False)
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
    policy = Policy({}, DRAFT_QUANTITY_WORDS, approved="false")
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

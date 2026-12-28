"""Synthetic regressions for IQ slice 3 theme evidence (plan Task 15). The policy and
resolver here are built in the test; nothing in src stands in for slice 2's own."""

import json
import logging
import types
from dataclasses import dataclass, replace
from datetime import date
from unittest import mock

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deploy_workflow.iq import claims, theme_evidence, theme_sheet
from deploy_workflow.iq.claims_policy import DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS
from deploy_workflow.iq.theme_evidence import (
    KIND_NOT_STATED,
    ClaimSetRefused,
    ThemeClaim,
    evaluate_theme,
    theme_content_digest,
    validate,
)

SIGNER = 7
BANNED = (
    "Example",
    "id:p",
    "id:q",
    "id:r",
    "id:u1",
    "id:u2",
    "id:nobody",
    "5.1",
    "2.3",
    "4.0",
    "3.1",
)


def _leaked_words(caplog) -> list[str]:
    """Banned words in the setup and call records: after `yield`, `caplog.records` holds
    only the teardown phase, so the phases are read by name (R-45)."""
    texts = [r.getMessage() for when in ("setup", "call") for r in caplog.get_records(when)]
    return [word for word in BANNED if any(word in text for text in texts)]


@pytest.fixture(autouse=True)
def _no_banned_text_in_any_log(caplog):
    """R-45: no test in this file leaves a key, name or claim value in a log record."""
    with caplog.at_level(logging.DEBUG):
        yield
    assert not _leaked_words(caplog)


def test_log_fixture_check_reads_the_call_phase_not_the_teardown_phase():
    leak = logging.LogRecord("probe", logging.WARNING, "", 0, "leaked id:p", None, None)
    stub = types.SimpleNamespace(
        records=[],  # what the fixture saw after `yield` before this fix
        get_records=lambda when: [leak] if when == "call" else [],
    )
    assert _leaked_words(stub) == ["id:p"]


POLICY = claims.Policy(DRAFT_OPERATIONS, DRAFT_QUANTITY_WORDS, approved=True)
UNAPPROVED = replace(POLICY, approved=False)
PIN_P = claims.PinnedRun("run-p", "a" * 64)
PIN_Q = claims.PinnedRun("run-q", "b" * 64)
PIN_U = claims.PinnedRun("run-u", "c" * 64)
P, Q = theme_sheet.Name("id:p", "Example P"), theme_sheet.Name("id:q", "Example Q")
U1, U2 = theme_sheet.Name("id:u1", "Example U"), theme_sheet.Name("id:u2", "Example U")
END = date(2025, 12, 31)
QUARTER = theme_sheet.Quarter(2025, 4)
LEV = theme_sheet.Criterion("net leverage", "x", "FY", "lower_first")
COV = theme_sheet.Criterion("interest cover", "x", "FY", "higher_first")
CRITERIA = (LEV, COV)
ORDER = ("id:p", "id:q")
PINS = {"id:p": PIN_P, "id:q": PIN_Q, "id:u1": PIN_U, "id:u2": PIN_U}


def _row(pin: claims.PinnedRun, issuer: str, metric: str, unit: str, value: str):
    return claims.SourceRow(pin.run_id, pin.digest, issuer, metric, "FY2025", unit, value)


ROWS = {
    "p-lev": _row(PIN_P, "Example P", "net leverage", "x", "5.1"),
    "p-cov": _row(PIN_P, "Example P", "interest cover", "x", "2.3"),
    "q-lev": _row(PIN_Q, "Example Q", "net leverage", "x", "4.0"),
    "q-cov": _row(PIN_Q, "Example Q", "interest cover", "x", "3.1"),
    "u-rev": _row(PIN_U, "Example U", "revenue", "USD millions", "10"),
}


class Resolver:
    """Synthetic regression resolver over rows written in this file."""

    def __init__(self, rows=ROWS):
        self.rows = rows
        self.calls = []

    def row(self, run, address):
        self.calls.append((run, address))
        return self.rows.get(address)


def sourced(claim_id, address, pin=None):
    row = ROWS[address]
    pin = pin or claims.PinnedRun(row.run_id, row.digest)
    return claims.Sourced(
        claim_id, pin, address, row.issuer, row.metric, row.period, row.unit, row.value
    )


def tc(claim, key, *, kind="FY", end=END, metric=None):
    return ThemeClaim(claim, key, metric, kind, end)


def accepted(claim_id, key, metric, accepted_by=SIGNER):
    return ThemeClaim(claims.Accepted(claim_id, "stated", accepted_by), key, metric, None, None)


BASE = (
    tc(sourced("a1", "p-lev"), "id:p"),
    tc(sourced("a2", "p-cov"), "id:p"),
    tc(sourced("b1", "q-lev"), "id:q"),
    tc(sourced("b2", "q-cov"), "id:q"),
)
X = tc(sourced("x", "u-rev"), "id:u1")
NAMES4 = (P, Q, U1, U2)


def pipeline(  # noqa: PLR0913 - test helper with keyword overrides
    rows=BASE, names=(P, Q), pins=PINS, criteria=CRITERIA, order=ORDER, rows_by_address=ROWS
):
    resolver = Resolver(rows_by_address)
    evaluated = evaluate_theme(rows, names, pins, POLICY, SIGNER, resolver)
    sheet = theme_sheet.build(criteria, QUARTER, names, evaluated.evidence, order)
    return sheet, evaluated, theme_content_digest(sheet, order, evaluated)


def statuses(evaluated):
    return {
        item.claim.id: (item.status, item.reason) for p in evaluated.parts for item in p.inventory
    }


def test_r39_claims_are_evaluated_per_issuer():
    _, evaluated, _ = pipeline()
    assert {k: v[0] for k, v in statuses(evaluated).items()} == dict.fromkeys(
        ("a1", "a2", "b1", "b2"), "sourced"
    )
    one_sheet = claims.Sheet(PIN_P, (), tuple(row.claim for row in BASE), "")
    joined = {i.claim.id: i.reason for i in claims.evaluate(one_sheet, POLICY, SIGNER, Resolver())}
    assert joined == {"a1": None, "a2": None, "b1": "not_pinned_run", "b2": "not_pinned_run"}
    no_pin = evaluate_theme(BASE, (P, Q), {"id:q": PIN_Q}, POLICY, SIGNER, Resolver())
    assert statuses(no_pin)["a1"] == ("unresolved", "no_pinned_run")
    assert statuses(no_pin)["b1"] == ("sourced", None)


def test_r39_wrong_key_and_operand_under_other_issuer():
    other = claims.PinnedRun("run-u2", "d" * 64)
    pins = {"id:u1": PIN_U, "id:u2": other}
    wrong = evaluate_theme(
        [tc(sourced("x", "u-rev"), "id:u2")], (U1, U2), pins, POLICY, SIGNER, Resolver()
    )
    assert statuses(wrong)["x"] == ("unresolved", "not_pinned_run")
    derived = claims.Derived(
        "d1", "ratio", ("a1", "b1"), "Example P", "net leverage", ("FY2025", "FY2024"), "x", "1"
    )
    rows = (*BASE[:1], BASE[2], tc(derived, "id:p", kind=None, end=None))
    got = statuses(evaluate_theme(rows, (P, Q), PINS, POLICY, SIGNER, Resolver()))
    assert got["d1"] == ("unresolved", "operand_missing")


VARIANTS = {
    "status": {"rows_by_address": {k: v for k, v in ROWS.items() if k != "u-rev"}},
    "pin": {"pins": {**PINS, "id:u2": claims.PinnedRun("run-u2", "d" * 64)}},
    "order": {"order": ("id:q", "id:p")},
    "criterion": {"criteria": (replace(LEV, direction="higher_first"), COV)},
    "name": {"names": (P, Q, U1, theme_sheet.Name("id:u2", "Example U2"))},
    "issuer_key": {"rows": (*BASE, tc(X.claim, "id:u2"))},
    "stated_kind": {"rows": (*BASE, tc(X.claim, "id:u1", kind="LTM"))},
    "stated_end": {"rows": (*BASE, tc(X.claim, "id:u1", end=date(2025, 9, 30)))},
}


def _digest(**over):
    args = {"rows": (*BASE, X), "names": NAMES4, **over}
    return pipeline(**args)[2]


@pytest.mark.parametrize("name", sorted(VARIANTS))
def test_r40_digest_changes_with_each_field(name):
    assert _digest() == _digest()
    assert _digest(**VARIANTS[name]) != _digest()


def test_r40_reason_alone_and_quarter_change_the_digest():
    gone = {k: v for k, v in ROWS.items() if k != "u-rev"}
    off = {**ROWS, "u-rev": replace(ROWS["u-rev"], value="11")}
    assert _digest(rows_by_address=gone) != _digest(rows_by_address=off)
    base = _digest()
    evaluated = pipeline(rows=(*BASE, X), names=NAMES4)[1]
    later = theme_sheet.Quarter(2026, 1)
    sheet = theme_sheet.build(CRITERIA, later, NAMES4, evaluated.evidence, ())
    assert theme_content_digest(sheet, (), evaluated) != base


def test_r40_stated_metric_moves_only_the_theme_digest():
    def run(metric):
        rows = (
            tc(sourced("a", "p-lev"), "id:p"),
            accepted("b", "id:p", metric),
            tc(sourced("c", "p-cov"), "id:p"),
        )
        names = (P,)
        return pipeline(rows=rows, names=names, order=("id:p",))

    sheet1, ev1, d1 = run("net leverage")
    sheet2, ev2, d2 = run("interest cover")
    assert [e.claim_id for e in sheet1.inventory] == [e.claim_id for e in sheet2.inventory]
    assert (sheet1.ranked, sheet1.unranked) == (sheet2.ranked, sheet2.unranked)
    assert [p.inventory for p in ev1.parts] == [p.inventory for p in ev2.parts]
    digests = lambda ev: [claims.content_digest(p.sheet, p.inventory) for p in ev.parts]
    assert digests(ev1) == digests(ev2)
    assert d1 != d2


def test_r40_part_digest_and_call_counts():
    with (
        mock.patch.object(claims, "evaluate", wraps=claims.evaluate) as evaluate,
        mock.patch.object(claims, "content_digest", wraps=claims.content_digest) as digest,
    ):
        _, evaluated, _ = pipeline()
    assert evaluate.call_count == 2 and digest.call_count == 2
    assert evaluated.parts[0].sheet.pinned == PIN_P and evaluated.parts[1].sheet.pinned == PIN_Q


def _refused(rows, names=(P, Q)):
    with pytest.raises(ClaimSetRefused) as caught:
        validate(rows, names)
    return caught.value


def test_r41_validate_refusals():
    error = _refused([*BASE, tc(sourced("z", "p-lev"), "id:nobody")])
    assert (error.code, error.keys, str(error)) == ("claim_issuer_unknown", ("z",), error.code)
    assert not isinstance(error, ValueError)
    cased = replace(sourced("z", "p-lev"), issuer="example P")
    spaced = replace(sourced("y", "p-lev"), issuer="Example  P")
    error = _refused([*BASE, tc(cased, "id:p"), tc(spaced, "id:p")])
    assert (error.code, error.keys) == ("claim_issuer_differs", ("y", "z"))
    error = _refused([*BASE, BASE[0], BASE[0]])
    assert (error.code, error.keys) == ("claim_repeated", ("a1",))
    validate(BASE, (P, Q))


def test_r41_shared_name_keeps_each_claim():
    rows = [tc(sourced("x", "u-rev"), "id:u1"), tc(sourced("w", "u-rev"), "id:u2")]
    validate(rows, (U1, U2))
    parts = evaluate_theme(rows, (U1, U2), PINS, POLICY, SIGNER, Resolver()).parts
    assert [(p.key, [s.claim.id for s in p.stated]) for p in parts] == [
        ("id:u1", ["x"]),
        ("id:u2", ["w"]),
    ]


@dataclass(frozen=True)
class Raw:
    issuer: str
    metric: str
    period: str
    unit: str
    value: str
    status: str


def test_r42_evidence_uses_stated_key():
    _, evaluated, _ = pipeline()
    assert [e.claim.issuer for e in evaluated.evidence] == ["id:p", "id:p", "id:q", "id:q"]
    raw = [
        theme_sheet.Evidence(
            r.claim.id, Raw(r.claim.issuer, r.claim.metric, "", "x", "1", "sourced"), "FY", END
        )
        for r in BASE
    ]
    unmapped = theme_sheet.build(CRITERIA, QUARTER, (P, Q), raw, ())
    assert [(u.name.key, {r.code for r in u.reasons}) for u in unmapped.unranked] == [
        ("id:p", {"no_checked_figure"}),
        ("id:q", {"no_checked_figure"}),
    ]
    assert [
        r.name.key
        for r in theme_sheet.build(CRITERIA, QUARTER, (P, Q), evaluated.evidence, ORDER).ranked
    ] == list(ORDER)


def test_r42_accepted_claim_with_stated_metric():
    rows = (accepted("k", "id:p", "net leverage"), BASE[1])
    sheet, evaluated, _ = pipeline(rows=rows, names=(P,), order=())
    assert evaluated.evidence[0].claim == theme_evidence.Keyed(
        "id:p", "net leverage", "", "", "", "accepted"
    )
    assert sheet.ranked == () and sheet.unranked[0].reasons == (
        theme_sheet.Reason(0, "accepted_not_checked"),
    )


def _kind_end(rows):
    evaluated = evaluate_theme(rows, (P,), PINS, POLICY, SIGNER, Resolver())
    return [(e.period_kind, e.period_end) for e in evaluated.evidence]


def _one(row, order=("id:p",), criteria=(LEV,)):
    evaluated = evaluate_theme([row], (P,), PINS, POLICY, SIGNER, Resolver())
    return theme_sheet.build(criteria, QUARTER, (P,), evaluated.evidence, order)


def test_r43_stated_kind_and_end_qualify_or_not():
    assert [r.name.key for r in _one(BASE[0]).ranked] == ["id:p"]
    no_kind = _one(tc(BASE[0].claim, "id:p", kind=None), order=())
    assert no_kind.unranked[0].reasons == (theme_sheet.Reason(0, "period_kind_differs"),)
    no_end = _one(tc(BASE[0].claim, "id:p", end=None), order=())
    assert no_end.unranked[0].reasons == (theme_sheet.Reason(0, "period_not_in_quarter"),)


@pytest.mark.parametrize("text", ["FY", "LTM", "quarter"])
def test_r43_period_text_is_never_a_kind(text):
    claim = replace(sourced("a1", "p-lev"), period=text)
    row = tc(claim, "id:p", kind=None)
    assert _kind_end([row]) == [(KIND_NOT_STATED, END)]
    resolver = Resolver({"p-lev": replace(ROWS["p-lev"], period=text)})
    evaluated = evaluate_theme([row], (P,), PINS, POLICY, SIGNER, resolver)
    sheet = theme_sheet.build((LEV,), QUARTER, (P,), evaluated.evidence, ())
    assert sheet.ranked == ()
    assert sheet.unranked[0].reasons == (theme_sheet.Reason(0, "period_kind_differs"),)


def test_r43_not_stated_criterion_and_two_periods_and_invalid_fields():
    with pytest.raises(ValueError):
        theme_sheet.build((replace(LEV, period_kind=KIND_NOT_STATED),), QUARTER, (P,), (), ())
    derived = claims.Derived(
        "d1", "ratio", ("a1",), "Example P", "net leverage", ("FY2025", "FY2024"), "x", "1"
    )
    assert _kind_end([tc(derived, "id:p", kind=None, end=None)]) == [
        (theme_sheet.TWO_PERIODS, None)
    ]
    for bad in (
        tc(BASE[0].claim, "id:p", kind="H1"),
        tc(BASE[0].claim, "id:p", end="2025-12-31"),
        replace(accepted("k", "id:p", "net leverage"), period_kind="FY"),
        tc(derived, "id:p", kind="FY", end=None),
        replace(BASE[0], metric="net leverage"),
        accepted("k", "id:p", None),
    ):
        assert _refused([bad], (P,)).code == "claim_field_invalid"


@given(st.text(max_size=20))
@settings(
    max_examples=200, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
def test_r43_period_text_changes_no_kind_or_end(text):
    base = tc(sourced("a1", "p-lev"), "id:p")
    changed = tc(replace(base.claim, period=text), "id:p")
    assert _kind_end([base]) == _kind_end([changed]) == [("FY", END)]


def test_r40_quarter_alone_changes_the_digest():
    criteria = (replace(LEV, unit="y"),)

    def run(quarter):
        evaluated = evaluate_theme(BASE, (P, Q), PINS, POLICY, SIGNER, Resolver())
        sheet = theme_sheet.build(criteria, quarter, (P, Q), evaluated.evidence, ())
        return sheet, theme_content_digest(sheet, (), evaluated)

    first, d1 = run(QUARTER)
    second, d2 = run(theme_sheet.Quarter(2026, 1))
    assert (first.ranked, first.unranked, first.inventory) == (
        second.ranked,
        second.unranked,
        second.inventory,
    )
    assert d1 != d2


def test_r40_part_digest_is_called_with_each_part_in_names_order():
    with mock.patch.object(claims, "content_digest", wraps=claims.content_digest) as digest:
        _, evaluated, _ = pipeline()
    assert digest.call_args_list == [mock.call(p.sheet, p.inventory) for p in evaluated.parts]
    assert [p.key for p in evaluated.parts] == ["id:p", "id:q"]


def _two_faults(first, second, names=(P, Q)):
    return _refused([*first, *second], names).code


def test_validate_order_between_adjacent_codes():
    repeated = [BASE[0], BASE[0]]
    unknown = tc(sourced("z", "p-lev"), "id:nobody")
    bad_field = tc(sourced("f", "p-lev"), "id:p", kind="H1")
    differs = tc(replace(sourced("y", "p-lev"), issuer="Other"), "id:p")
    assert _two_faults(repeated, [unknown]) == "claim_repeated"
    assert _two_faults([unknown], [bad_field]) == "claim_issuer_unknown"
    assert _two_faults([bad_field], [differs]) == "claim_field_invalid"
    assert _two_faults([differs], []) == "claim_issuer_differs"


@pytest.mark.parametrize("metric", [None, ""])
def test_accepted_claim_needs_a_stated_metric(metric):
    assert _refused([accepted("k", "id:p", metric)], (P,)).code == "claim_field_invalid"


def _inventory_body(row, order=()):
    evaluated = evaluate_theme([row], (P,), PINS, POLICY, SIGNER, Resolver())
    sheet = theme_sheet.build((LEV,), QUARTER, (P,), evaluated.evidence, order)
    with mock.patch.object(theme_evidence.json, "dumps", wraps=json.dumps) as dumps:
        digest = theme_content_digest(sheet, order, evaluated)
    return dumps.call_args.args[0]["inventory"], digest


def test_digest_inventory_holds_the_stated_kind_and_end():
    unstated, d0 = _inventory_body(tc(BASE[0].claim, "id:p", kind=None, end=None))
    assert unstated == [["a1", "id:p", None, None, "sourced"]]
    stated, d1 = _inventory_body(tc(BASE[0].claim, "id:p"), ("id:p",))
    assert stated == [["a1", "id:p", "FY", "2025-12-31", "sourced"]]
    _, d2 = _inventory_body(tc(BASE[0].claim, "id:p", kind="LTM"))
    assert len({d0, d1, d2}) == 3


def test_unsupported_claim_type_is_refused_before_any_slice_two_call():
    alien = tc(types.SimpleNamespace(id="w", issuer="Example P"), "id:p")
    assert _refused([alien], (P,)).code == "claim_field_invalid"
    resolver = Resolver()
    with (
        mock.patch.object(claims, "evaluate", wraps=claims.evaluate) as evaluate,
        pytest.raises(ClaimSetRefused),
    ):
        evaluate_theme([alien], (P,), PINS, POLICY, SIGNER, resolver)
    evaluate.assert_not_called()


@pytest.mark.parametrize(
    "alien", [types.SimpleNamespace(id="w"), types.SimpleNamespace(id="w", issuer="x")]
)
def test_alien_claim_is_field_invalid_without_a_slice_two_call(alien):
    row = tc(alien, "id:p")
    assert _refused([row], (P,)).code == "claim_field_invalid"
    with (
        mock.patch.object(claims, "evaluate", wraps=claims.evaluate) as evaluate,
        pytest.raises(ClaimSetRefused) as caught,
    ):
        evaluate_theme([row], (P,), PINS, POLICY, SIGNER, Resolver())
    assert caught.value.code == "claim_field_invalid"
    evaluate.assert_not_called()


def test_alien_claim_without_an_id_is_field_invalid():
    assert _refused([tc(types.SimpleNamespace(), "id:p")], (P,)).code == "claim_field_invalid"

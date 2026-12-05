"""D-MOD3-003 / T-MOD3-023-E11: one CP-3 case with no enterprise value leaves the others checked."""

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import FUNDING, cp3, cp3c, edited, replaced, statuses


def test_ev_null_word_per_case() -> None:
    # SYNTHETIC waterfall of tests/test_method_scripts.py: Base Senior Notes recover 25%, here
    # stated 30.0%. Low's enterprise value is written as one of the ruled null words.
    failed = []
    for word in ("Not meaningful (negative EBITDA)", "Not calculable: negative EBITDA"):
        rows = edited(
            "Enterprise value", rows=edited("Claim: Senior Notes", base="30.0%"), low=word
        )
        outcomes = ms.run("CP-3", cp3(rows))
        low = {o.status for o in outcomes if o.figure.endswith("(Low)")}
        wrong = [o.figure for o in outcomes if o.status == "disagreed"]
        if wrong != ["Recovery: Senior Notes (Base)"] or low != {"not checked"}:
            failed.append((word, [(o.figure, o.status, o.reason) for o in outcomes]))
    assert not failed, failed


def test_ev_cell_that_is_no_null_word_still_stops_the_table() -> None:
    outcomes = ms.run("CP-3", cp3(edited("Enterprise value", low="about six hundred")))
    assert {o.status for o in outcomes} == {"not checked"}


def test_unread_row_with_a_null_word_for_its_amount_is_named_and_the_rest_checked() -> None:
    row = ("Pension deficit", "Not calculable: no valuation", "—", "—", "—", "—", "—")
    outcomes = ms.run("CP-3", cp3([*edited("Claim: Senior Notes", base="30.0%"), row]))
    assert outcomes[0].figure == "Row: Pension deficit", outcomes[0].reason
    assert [o.figure for o in outcomes if o.status == "disagreed"] == [
        "Recovery: Senior Notes (Base)"
    ]


def test_cp3c_null_word_forecast_adds_nothing_and_a_wrong_gap_still_disagrees() -> None:
    # SYNTHETIC funding gap of tests/test_method_scripts.py. Hand: 750 due - 470 liquidity = 280.
    # The null-word row states no unit (`—`), which must not break the table's one unit either.
    word = "Not calculable: no forecast"
    for gap, status in (("280", "agreed"), ("200", "disagreed")):
        funding = replaced(
            replaced(FUNDING, "Forecast free cash flow", amount=word), "Funding gap", amount=gap
        )
        text = cp3c(funding=funding).replace(
            f"| {word} | — | — | — | EUR | m |", f"| {word} | — | — | — | — | — |"
        )
        assert f"| {word} | — | — | — | — | — |" in text
        assert statuses(ms.run("CP-3C", text))["Funding gap"] == status

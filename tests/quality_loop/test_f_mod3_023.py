"""D-MOD3-003 / T-MOD3-023-E11: one CP-3 case with no enterprise value leaves the others checked."""

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import cp3, edited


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

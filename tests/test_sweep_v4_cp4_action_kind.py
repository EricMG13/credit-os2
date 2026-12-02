"""V4-R-22: CP-4 must not refuse instrument-action words that CP-1A's default screen accepts."""

import pytest

from deploy_vii.cp4_legal import prohibited_issues_cp4

ACCEPTED = [
    "Restricted payments permit a share buy-back up to the basket.",
    "Holders may not sell or transfer the notes without consent.",
    "Net proceeds of assets sold must be applied to prepay the term loan.",
    "The indenture was amended as recommended by the trustee.",
]
REFUSED = [
    ("We recommend the notes.", "instrument recommendation"),
    ("Holders will recover 80 cents in a default.", "recovery conclusion"),
    ("The issuer is best-in-class.", "peer ranking"),
]


@pytest.mark.parametrize("text", ACCEPTED)
def test_action_words_in_covenant_prose_accepted(text: str) -> None:
    assert prohibited_issues_cp4("p", text) == ()


@pytest.mark.parametrize(("text", "kind"), REFUSED)
def test_default_kinds_still_refused(text: str, kind: str) -> None:
    issues = prohibited_issues_cp4("p", text)
    assert issues
    assert any(kind in issue for issue in issues)

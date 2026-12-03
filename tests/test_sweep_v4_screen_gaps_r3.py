"""V4-R-25/27 round 3: auxiliaries and adverbs between subject and "recommend"."""

import pytest

from deploy_vii.business_context import prohibited_issues
from deploy_vii.cp4_legal import prohibited_issues_cp4

REFUSED = (
    "We have recommended the notes to holders.",
    "We strongly recommended the notes.",
    "We are recommending the bonds.",
    "We have also recommended the notes.",
    "I have been recommending the notes.",
    "The desk is recommending the bonds.",
    "Weㅤhaveㅤrecommended the notes.",
)
CLEAN = (
    "The trustee recommended an amendment to the indenture.",
    "Management recommends shareholders approve the merger.",
    "As recommended by the rating agency, the notes were upgraded.",
    "We recommended to the trustee that the covenant be waived.",
    "We have recommended to the trustee that the covenant be waived.",
)


@pytest.mark.parametrize("text", REFUSED)
def test_refused(text: str) -> None:
    issues = prohibited_issues("p", text)
    assert issues
    assert "instrument recommendation" in issues[0]
    assert prohibited_issues_cp4("p", text)


@pytest.mark.parametrize("text", CLEAN)
def test_clean(text: str) -> None:
    assert prohibited_issues("p", text) == ()
    assert prohibited_issues_cp4("p", text) == ()

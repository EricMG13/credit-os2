import pytest

from deploy_vii.cp4_legal import python_owned_issues

_T = "is not in compliance|was not in compliance|has not complied|had not complied"
_T += "|is not in breach|is not compliant|has not breached|isn't in compliance|hasn't complied"


@pytest.mark.parametrize("verb", _T.split("|"))
def test_negated_status_refused(verb: str) -> None:
    assert python_owned_issues("p", f"The Issuer {verb} with it.")

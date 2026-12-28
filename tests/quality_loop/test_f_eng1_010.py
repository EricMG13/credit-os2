"""D-ENG1-002 / T-ENG1-010-I02: `No breach` and `Not in breach` are not breach statuses."""

from datetime import date

import pytest

from deploy_vii.inputs.portfolio_export import is_breach_status, validate_export
from tools import synthetic_portfolio_exports as synth

RUN_DATE = date(2025, 3, 31)


def _problems(limit: str, headroom: str, status: str) -> list[str]:
    spec = synth.clean()
    # SYNTHETIC export; C-04 is "2nd largest sector: Healthcare", current 35.10% of NAV.
    row = next(row for row in spec.constraints if row[0] == "C-04")
    row[3], row[7], row[8] = limit, headroom, status
    return [i.problem for i in validate_export(synth.files(spec), run_date=RUN_DATE).issues]


def test_no_breach_status() -> None:
    under = _problems("≤ 40.0% NAV", "4.90%", "No breach")
    assert not any(p.startswith("C-04") and "status No breach" in p for p in under), under
    over = _problems("≤ 30.0% NAV", "-5.10%", "Not in breach")
    assert any(
        p.startswith("C-04") and "is breached; the status says Not in breach" in p for p in over
    ), over


# Owner decision D168: only the whole statuses are compliant.
@pytest.mark.parametrize(
    ("status", "breach"),
    [
        ("No breach", False),
        ("  not IN   breach ", False),
        ("Not in breach", False),
        ("No breach.", True),
        ("No breach; cure pending after breach", True),
        ("In breach", True),
        ("Not cured in hard breach", True),
    ],
)
def test_only_the_whole_status_is_compliant(status: str, breach: bool) -> None:
    assert is_breach_status(status) is breach

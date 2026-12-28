"""Quality loop F-ENG1-011: a capital-structure total that cannot be read is reported. The synthetic
portfolio export of `tools/synthetic_portfolio_exports.py`; only the total's value changes.
"""

from __future__ import annotations

from datetime import date

from deploy_vii.inputs.portfolio_export import validate_export
from tools import synthetic_portfolio_exports as synth

RUN_DATE = date(2025, 3, 31)


def test_unreadable_total_reported() -> None:
    assert validate_export(synth.files(synth.clean()), run_date=RUN_DATE).ok
    spec = synth.clean()
    place = next(i for i, row in enumerate(spec.mandate) if row[1] == "Total Liabilities + Equity")
    spec.mandate[place][2] = "n/a"
    report = validate_export(synth.files(spec), run_date=RUN_DATE)
    found = [
        (i.sheet, i.cell, i.problem)
        for i in report.issues
        if (i.sheet, i.cell) == ("Mandate", f"row {place + 1}")
    ]
    assert found, f"no Mandate finding names row {place + 1}; ok={report.ok} {report.issues}"

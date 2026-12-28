"""ANALYTICAL-Q-010: only the `Not supplied` placeholder is refused as a scored Basis."""

from __future__ import annotations

import pytest

from deploy_workflow import cp2_scorecard as s


def _doc(first_basis: str) -> str:
    rows = "\n".join(
        f"| {f} | 3 | {first_basis if i == 0 else 'Supported by S1 evidence'} |"
        for i, f in enumerate(s.FACTORS)
    )
    arows = "\n".join(f"| {a} | {v[0]} | Evidence in S2 |" for a, v in s.ASSESSMENTS.items())
    return (
        "## Findings\n### Limitations\nx\n### T2.13 - Credit scorecard\n"
        f"| Factor | Level | Basis |\n|---|---|---|\n{rows}\n\n"
        f"### T2.14 - Credit assessment\n| Assessment | View | Basis |\n|---|---|---|\n{arows}\n"
    )


@pytest.mark.parametrize(
    "basis",
    [
        "Not supplied by the issuer; scored from the agency report S3",
        "Not supplied covenant package, so inferred from the S4 prospectus",
    ],
)
def test_evidence_that_starts_with_the_words_is_a_basis(basis):
    assert s.scorecard_faults(_doc(basis)) == s.scorecard_faults(_doc("Revenue USD 8bn, S1"))


@pytest.mark.parametrize("basis", ["Not supplied", "Not supplied: reason", "not supplied:"])
def test_the_placeholder_is_still_refused(basis):
    assert s.scorecard_faults(_doc(basis)) != s.scorecard_faults(_doc("Revenue USD 8bn, S1"))

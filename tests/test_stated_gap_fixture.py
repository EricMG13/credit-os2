"""READER_STATED_GAP against the case list the web's STATED_GAP_CELL also reads."""

import json
from pathlib import Path

import pytest

from deploy_workflow.credit_os.handoff_fields import READER_STATED_GAP

_CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "stated-gap" / "cases.json").read_text("utf-8")
)["cases"]


@pytest.mark.parametrize("case", _CASES, ids=[c["text"] or "empty" for c in _CASES])
def test_reader_stated_gap_matches_the_shared_cases(case: dict[str, object]) -> None:
    assert bool(READER_STATED_GAP.match(str(case["text"]))) is case["gap"]


@pytest.mark.parametrize("case", [c for c in _CASES if c["gap"]], ids=lambda c: c["text"])
def test_gap_reason_reads_as_the_shared_cases_state(case: dict[str, object]) -> None:
    # The reading `_gap_reasons` gives a gap cell.
    assert str(case["text"]).partition(":")[2].strip() == case["reason"]

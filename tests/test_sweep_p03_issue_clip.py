"""P03-R-001: CP-2D issue lines quoting caller text are clipped like CP-2A's."""

from deploy_workflow.owners import cp2d
from deploy_workflow.owners.period_basis import PeriodRefused

LIMIT = 600  # deploy_vii/execution.py MAX_ISSUE_CHARS, per the row brief


def _stale(text: str) -> str:
    upstream = cp2d.Upstream(bound=(), current=text, cp1=None, inherited=())
    return cp2d._stale_issues(upstream)[0]


def test_short_stale_text_is_unchanged() -> None:
    short = "y" * 40
    assert _stale(short) == "Stale inputs: " + short


def test_short_period_text_is_unchanged() -> None:
    assert cp2d._period_issue(PeriodRefused("bad basis")) == "Period basis refused: bad basis"


def test_long_stale_text_is_clipped() -> None:
    line = _stale("x" * 1800)
    assert line.startswith("Stale inputs: xxx")
    assert len(line) <= LIMIT


def test_long_period_text_is_clipped() -> None:
    line = cp2d._period_issue(PeriodRefused("x" * 1800))
    assert line.startswith("Period basis refused: xxx")
    assert len(line) <= LIMIT

"""coverage_periods returns () for an inputs block nested past json_object's refusal depth."""

from deploy_workflow.owners.cpos_forecast import coverage_periods

DEPTH = 10000


def _handoff(body: str) -> str:
    return f"### Forecast inputs (machine-readable)\n\n```json\n{body}\n```\n"


def test_deeply_nested_block_gives_no_periods() -> None:
    # Expected () from the pre-9f323d7e2 behaviour: json_object refuses deep nesting.
    assert coverage_periods(_handoff('{"a":' + "[" * DEPTH + "]" * DEPTH + "}")) == ()


def test_shallow_block_still_gives_periods() -> None:
    body = '{"years":[{"year":2025},{"year":2026}]}'
    assert coverage_periods(_handoff(body)) == ("FY2025E", "FY2026E")

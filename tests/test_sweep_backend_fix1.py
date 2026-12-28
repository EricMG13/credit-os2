"""Fix round 1: shadowed import, exact peer Mid, covenant rows with figures."""

from __future__ import annotations

from decimal import Decimal

from deploy_workflow import credit_snapshot_payload as payload
from deploy_workflow import update_library
from react_frontend import sources
from react_frontend.coverage_engine.risk_extractors import extract_covenants

COV = """### Chart data: covenant headroom
| Test | Threshold | Current | Headroom | Direction | Unit | Test date | Waiver | Applies |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def test_history_details_returns_dict_when_an_output_matches() -> None:
    workspace = {"outputs": {"o": {"module": "CP-1", "sha256": "s"}}, "handoffs": {"s": []}}
    run = {"modules": {"CP-1": {"outputs": ["o"]}}}
    result = sources._history_details(workspace, "k", run)
    assert isinstance(result["earlierFormat"], bool)


def test_history_details_flags_earlier_format_for_a_structured_handoff() -> None:
    sections = [{"level": 2, "heading": "Findings"}, {"level": 3, "heading": "Leverage"}]
    assert update_library.earlier_format(sections) is True
    workspace = {"outputs": {"o": {"module": "CP-1", "sha256": "s"}}, "handoffs": {"s": sections}}
    run = {"modules": {"CP-1": {"outputs": ["o"]}}}
    assert sources._history_details(workspace, "k", run)["earlierFormat"] is True


def test_peer_mid_keeps_leading_fractional_zeros() -> None:
    assert payload._exact_mean(Decimal("0.0005"), Decimal(100)) == "50.00025"


def test_peer_mid_simple_pair_unchanged() -> None:
    assert payload._exact_mean(Decimal(99), Decimal(101)) == "100"


def test_covenant_row_with_blank_test_but_figures_is_kept_as_gap() -> None:
    md = COV + "| | 5 | 4.2 | 0.8x | max | x | 2025-03-31 | None | Yes |\n"
    (row,) = extract_covenants(markdown=md).tests
    assert row.name == "Not supplied"
    assert (row.threshold, row.current, row.headroom) == (
        Decimal(5),
        Decimal("4.2"),
        Decimal("0.8"),
    )


def test_covenant_row_of_all_placeholders_is_still_left_out() -> None:
    md = COV + "| - | - | - | - | - | - | - | - | - |\n"
    assert extract_covenants(markdown=md).tests == ()

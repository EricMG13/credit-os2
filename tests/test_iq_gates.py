"""Registration gates for IQ features awaiting approval or a runtime witness."""

import pytest

from deploy_workflow.iq import gates, signal_carry


def test_nothing_is_on():
    assert gates.PARTS == ("fork", "sandbox", "web_search", "outside_mcp")
    assert gates.ON == frozenset()
    assert isinstance(gates.ON, frozenset)
    assert gates.PART_TOOLS["sandbox"] == frozenset({"run_code", "calculate_table"})
    for part in gates.PARTS:
        assert gates.enabled(part) is False
        with pytest.raises(gates.Off) as refused:
            gates.require(part)
        assert refused.value.part == part
    with pytest.raises(KeyError):
        gates.enabled("x")
    for name in (
        "web_search",
        "run_code",
        "calculate_table",
        "mcp_tools",
        "mcp_call",
        *signal_carry.WITHHELD_TOOLS,
    ):
        assert gates.registrable(name) is False
    assert gates.registrable("find_issuer") is True


def test_enabled_part_offers_only_its_tools(monkeypatch):
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))

    assert gates.enabled("outside_mcp") is True
    gates.require("outside_mcp")
    assert gates.registrable("mcp_tools") is True
    assert gates.registrable("mcp_call") is True
    for name in ("web_search", "run_code", "signal_search", "signal_item", "rv_book_rows"):
        assert gates.registrable(name) is False

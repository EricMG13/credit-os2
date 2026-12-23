"""Keep IQ parts off until their runtime witness or owner ruling is recorded."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from deploy_workflow.iq import signal_carry

PARTS = ("fork", "sandbox", "web_search", "outside_mcp")
ON: Final[frozenset[str]] = frozenset()
PART_TOOLS: Mapping[str, frozenset[str]] = MappingProxyType(
    {
        "fork": frozenset(),
        "sandbox": frozenset({"run_code", "calculate_table"}),
        "web_search": frozenset({"web_search"}),
        "outside_mcp": frozenset({"mcp_tools", "mcp_call"}),
    }
)


class Off(Exception):
    def __init__(self, part: str) -> None:
        super().__init__(part)
        self.part = part


def enabled(part: str) -> bool:
    if type(part) is not str or part not in PARTS:
        raise KeyError("unknown IQ part")
    return part in ON


def is_capability_active(part: str, admin_toggle: bool | None) -> bool:
    """A capability requires both a reviewed witness and an enabled Admin toggle."""
    return enabled(part) and admin_toggle is True


def require(part: str) -> None:
    if not enabled(part):
        raise Off(part)


def registrable(name: str) -> bool:
    if type(name) is not str or not signal_carry.registrable(name):
        return False
    return all(part in ON or name not in names for part, names in PART_TOOLS.items())

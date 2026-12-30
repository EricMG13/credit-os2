"""Read-only dependencies and registration for the IQ evidence tools."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from sqlite3 import Connection
from typing import Final, Protocol

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq.runner import Tool

from ..admission import AdmissionFilter

EVIDENCE_TOOL_NAMES: Final[tuple[str, ...]] = (
    "compare_figures",
    "get_facts",
    "list_runs",
    "search_passages",
)


class _OpenLibraryReadOnly(Protocol):
    def __call__(self, layout: Layout, /) -> Connection: ...


class _ReadAdmission(Protocol):
    def __call__(self, layout: Layout, /) -> AdmissionFilter: ...


@dataclass(frozen=True)
class EvidenceToolDeps:
    layout: Layout
    open_library_ro: _OpenLibraryReadOnly
    admitted_filter: _ReadAdmission
    shared_catalog_dir: Path | None = None
    host_private_dir: Path | None = None
    authority_outside: tuple[Path, ...] | None = None


@dataclass(frozen=True)
class EvidenceToolSpec:
    name: str
    description: str
    parameters: Mapping[str, object]
    requires_cos: bool = True
    inbound: bool = True


@dataclass(frozen=True, init=False)
class EvidenceToolRegistry:
    """Snapshot of the tools supplied by the host, in registration order."""

    _tools: tuple[Tool, ...]

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        registered = tuple(tools)
        names: set[str] = set()
        for tool in registered:
            if tool.name not in EVIDENCE_TOOL_NAMES:
                raise ValueError(f"Unknown evidence tool: {tool.name}")
            if tool.name in names:
                raise ValueError(f"Duplicate evidence tool: {tool.name}")
            names.add(tool.name)
        object.__setattr__(self, "_tools", registered)

    def tools(self) -> tuple[Tool, ...]:
        return self._tools

    def names(self) -> tuple[str, ...]:
        return tuple(tool.name for tool in self._tools)

    def get(self, name: str) -> Tool | None:
        return next((tool for tool in self._tools if tool.name == name), None)

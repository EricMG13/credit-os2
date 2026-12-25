"""Build the host-side IQ evidence registry for the current runner."""

from .compare_figures import build_tool as build_compare_figures
from .compare_figures import compare_rv_figures as compare_rv_figures
from .get_facts import build_tool as build_get_facts
from .list_runs import build_tool as build_list_runs
from .registry import EVIDENCE_TOOL_NAMES as EVIDENCE_TOOL_NAMES
from .registry import EvidenceToolDeps as EvidenceToolDeps
from .registry import EvidenceToolRegistry as EvidenceToolRegistry
from .registry import EvidenceToolSpec as EvidenceToolSpec
from .search_passages import build_tool as build_search_passages
from .search_passages import search_signal_passages as search_signal_passages


def build_registry(deps: EvidenceToolDeps) -> EvidenceToolRegistry:
    builders = (build_compare_figures, build_get_facts, build_list_runs, build_search_passages)
    return EvidenceToolRegistry(build(deps) for build in builders)

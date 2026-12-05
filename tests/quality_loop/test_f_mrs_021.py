"""D-MRS-004 / T-MRS-021-E05: a refused, unconfigured web search is not a bear-case search."""

from pathlib import Path

from test_cpdr_two_pass import _cpdr_base_task, _handoff_doc, _plan_payload
from test_cpdr_websearch import _runtime
from test_weblookup import CUTOFF, UA_ENV, UA_VALUE, FakeNet

from deploy_workflow.model.handoff import ModuleTools
from deploy_workflow.research.plan import DepthTracker
from deploy_workflow.research.weblookup import RunScope, WebLookup
from deploy_workflow.research.websearch import WebSearchClient


def test_unconfigured_search_is_not_a_bear_search(tmp_path: Path) -> None:
    # SYNTHETIC run of tests/test_cpdr_two_pass.py with no search key in the environment.
    net = FakeNet()
    rt = _runtime(net, env={UA_ENV: UA_VALUE})
    attempt = tmp_path / "attempt"
    attempt.mkdir()
    tracker = DepthTracker.load(attempt, require_peers=False)
    tools = ModuleTools(
        _cpdr_base_task(),
        attempt,
        lambda _t, _r: (),
        tmp_path / "events",
        lookup=WebLookup(RunScope(tmp_path / "run", CUTOFF, "CP-DR"), rt),
        lookup_dir=tmp_path / "run",
        search_client=WebSearchClient(rt, CUTOFF),
        depth_tracker=tracker,
    )
    assert "locked" in tools.call("write_research_plan", _plan_payload())
    reply = tools.call("web_search", {"query": "Northbridge covenant breach"})
    assert "search_api_unconfigured" in reply
    issues = tracker.check_handoff(
        _handoff_doc(source_rows="", findings="ok", gaps="Q1, Q2, Q3, Q4: searched, none found.")
    )
    bear = [issue for issue in issues if "bear-case search" in issue]
    assert (tracker.bear_case_searched, len(bear)) == (False, 1), (tracker.search_queries, issues)

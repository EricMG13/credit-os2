"""D-MRS-003 / T-MRS-020-B04: the issuer's CIK is not blocked when a source states it."""

from pathlib import Path

from deploy_workflow.model.handoff import check_outgoing_query
from tests.test_cpdr_websearch import _leak_tools


def test_registry_cik_allowed(tmp_path: Path) -> None:
    files = {"cover.txt": "Central Index Key: 0000123456"}
    assert check_outgoing_query("0000123456", files) is None
    tools, _net = _leak_tools(tmp_path)
    tools.sources["lender-pack.txt"]["pages"] = ["Central Index Key: 0000123456"]
    assert not tools.sec_filing_list("0000123456").startswith("ERROR: QUERY_BLOCKED_LEAK:")
    # A cash figure sent as a CIK stays blocked (tests/test_cpdr_websearch.py:647).
    cash = {"lender-pack.txt": "Cash 37,481,926."}
    assert check_outgoing_query("37481926", cash) == (
        "source_figure",
        "matched source figure 37481926",
    )

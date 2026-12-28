"""The same partner text bytes can legitimately be served with different charset headers."""

from decimal import Decimal
from pathlib import Path

from test_cpdr_two_pass import CopilotFakeAdapter, _handoff_doc
from test_handoff_cpnews_web_budget import _cpnews_task
from test_weblookup import FakeNet, ok
from test_weblookup_s2_2a import _make_lookup

from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.research.weblookup import Retained, RunWebBudget, known_pages
from deploy_workflow.run_start.submissions import _verify_module_web_citations


def test_recheck_uses_same_decoding_as_modules_retained_page(tmp_path: Path) -> None:
    quote = "La société maintient ses engagements financiers."
    served = ("Published: 2025-05-10\n" + quote).encode("cp1252")
    dr_url = "https://www.fca.org.uk/filings/archive"
    news_url = "https://www.fca.org.uk/news/latest"

    def answer(_host: str, path: str):
        charset = "windows-1251" if path.endswith("archive") else "windows-1252"
        return ok(served, "text/plain; charset=" + charset)

    net = FakeNet(handler=answer)
    budget = RunWebBudget(tmp_path / "web")
    dr = _make_lookup(tmp_path, net, module="CP-DR", budget=budget)
    news = _make_lookup(tmp_path, net, module="CP-NEWS", budget=budget)
    dr_item = dr.fetch_page(dr_url)
    news_item = news.fetch_page(news_url)
    assert isinstance(dr_item, Retained)
    assert isinstance(news_item, Retained)
    assert dr_item.source_id == news_item.source_id
    sid = news_item.source_id
    assert quote not in known_pages(tmp_path, module="CP-DR")[sid][1]
    assert quote in known_pages(tmp_path, module="CP-NEWS")[sid][1]
    response = _handoff_doc(
        source_rows=f"| {sid} | {news_url} | FCA | 2025-05-10 | Regulator or official |",
        findings=f'"{quote}"\nBasis: {sid}, page 1.',
    ).encode()
    assert _verify_module_web_citations(tmp_path, "CP-NEWS", response, hosted_search=False)
    executor = HandoffExecutor(
        tmp_path,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _task, _reply: (),
        web_lookup="on",
    )
    assert executor.web_issues(_cpnews_task(), response) == ()

"""Per-root log (ORCHESTRATION-Q-017)."""

from pathlib import Path

from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.startup import close_log, open_log


def test_a_dotted_root_does_not_leak_into_another_roots_log(tmp_path: Path) -> None:
    a = ensure_layout(tmp_path / "root.a")
    b = ensure_layout(tmp_path / "rootb")
    log_a = open_log(a, "deploy_workflow.inbox.scheduler")
    log_b = open_log(b, "deploy_workflow.inbox.scheduler")
    log_b.info("ONLY-FOR-B")
    log_a.info("ONLY-FOR-A")
    close_log(a)
    close_log(b)
    text_a = (a.logs / "watcher.log").read_text()
    text_b = (b.logs / "watcher.log").read_text()
    assert "ONLY-FOR-A" in text_a
    assert "ONLY-FOR-B" not in text_a
    assert "ONLY-FOR-B" in text_b
    assert "ONLY-FOR-A" not in text_b

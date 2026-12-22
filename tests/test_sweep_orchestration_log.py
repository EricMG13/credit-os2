"""Per-root log (ORCHESTRATION-Q-017)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from web_serving import short_root

from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.startup import close_log, open_log


@pytest.fixture
def root() -> Iterator[Path]:
    yield from short_root()


def test_a_dotted_root_does_not_leak_into_another_roots_log(root: Path) -> None:
    a = ensure_layout(root / "root.a")
    b = ensure_layout(root / "rootb")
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

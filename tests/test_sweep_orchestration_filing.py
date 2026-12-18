"""Filing never follows a link (ORCHESTRATION-Q-018)."""

from pathlib import Path

import pytest

from deploy_workflow.inbox import filing
from deploy_workflow.inbox.layout import ensure_layout


def test_a_symlinked_issuer_folder_is_refused(tmp_path: Path) -> None:
    layout = ensure_layout(tmp_path / "root")
    outside = tmp_path / "outside"
    outside.mkdir()
    folder, _ = filing.issuer_folder(layout, "X", "N")
    folder.symlink_to(outside)
    report = tmp_path / "r.html"
    report.write_text("<html>1</html>")
    with pytest.raises(ValueError):
        filing.file_report(
            layout, report, issuer_id="X", issuer_name="N", as_of="2026-01-01", pathway="p"
        )
    assert not list(outside.iterdir())

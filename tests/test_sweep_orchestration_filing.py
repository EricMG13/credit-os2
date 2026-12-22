"""Filing never follows a link or escapes layout.issuers (ORCHESTRATION-Q-018)."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from web_serving import short_root

from deploy_workflow.inbox import filing
from deploy_workflow.inbox.layout import ensure_layout


@pytest.fixture
def root() -> Iterator[Path]:
    yield from short_root()


def test_a_symlinked_issuer_folder_is_refused(root: Path) -> None:
    layout = ensure_layout(root / "root")
    outside = root / "outside"
    outside.mkdir()
    folder, _ = filing.issuer_folder(layout, "X", "N")
    folder.symlink_to(outside)
    report = root / "r.html"
    report.write_text("<html>1</html>")
    with pytest.raises(ValueError):
        filing.file_report(
            layout, report, issuer_id="X", issuer_name="N", as_of="2026-01-01", pathway="p"
        )
    assert not list(outside.iterdir())


@pytest.mark.parametrize("fixed_entry", ["../escaped", "sub/nested", "sym/sub", ".."])
def test_escaping_registry_entry_creates_nothing_outside_issuers(
    root: Path, fixed_entry: str
) -> None:
    layout = ensure_layout(root / "root")
    outside = root / "outside"
    outside.mkdir()
    (layout.issuers / "sym").symlink_to(outside)
    (layout.state / filing.REGISTRY_NAME).write_text(
        json.dumps({"X": fixed_entry}), encoding="utf-8"
    )
    report = root / "r.html"
    report.write_text("<html>1</html>", encoding="utf-8")
    with pytest.raises(ValueError):
        filing.issuer_folder(layout, "X", "N")
    with pytest.raises(ValueError):
        filing.file_report(
            layout, report, issuer_id="X", issuer_name="N", as_of="2026-01-01", pathway="p"
        )
    assert not (root / "root" / "escaped").exists()
    assert not (layout.issuers / "sub").exists()
    assert not list(outside.iterdir())


def test_symlinked_registry_entry_folder_is_refused_before_mkdir(root: Path) -> None:
    layout = ensure_layout(root / "root")
    outside = root / "outside_new"
    (layout.issuers / "linked").symlink_to(outside)
    (layout.state / filing.REGISTRY_NAME).write_text(json.dumps({"X": "linked"}), encoding="utf-8")
    report = root / "r.html"
    report.write_text("<html>1</html>", encoding="utf-8")
    with pytest.raises(ValueError):
        filing.file_report(
            layout, report, issuer_id="X", issuer_name="N", as_of="2026-01-01", pathway="p"
        )
    assert not outside.exists()

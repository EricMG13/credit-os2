"""Exercise the offline summary and live admission guards on real files."""

import json
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.run_start import submissions

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "web/src/pages/connected/start/requests.golden/northbridge-synthetic.golden"


@pytest.fixture
def workspace() -> Iterator[Path]:
    with TemporaryDirectory(prefix="credit os ") as directory:
        assert len(directory) <= 80
        yield Path(directory)


def _tree(root: Path) -> dict[Path, bytes | None]:
    lock = Path("_engine/watcher.lock")
    tree: dict[Path, bytes | None] = {}
    for path in root.rglob("*"):
        name = path.relative_to(root)
        tree[name] = path.read_bytes() if name != lock and path.is_file() else None
    return tree


def test_northbridge_review_and_offline_submit_refusal(workspace: Path) -> None:
    requests = json.loads(GOLDEN.read_text(encoding="utf-8"))
    answers = json.loads(next(row["body"] for row in requests if row["path"].endswith("/summary")))
    answers["submitted_by"] = "Ana L"
    with closing(Scheduler(Settings(workspace, publish_on_start=False))) as scheduler:
        layout = scheduler.layout
        sid = submissions.new(layout)
        for filename in ("filing.txt", "portfolio.xlsx", "credit-agreement.txt"):
            path = ROOT / "proof" / f"northbridge-{filename}"
            with path.open("rb") as source:
                submissions.add_file(layout, sid, path.name, source, path.stat().st_size)
        summary = submissions.summary(layout, sid, answers)
        assert summary.get("digest"), summary
        before = _tree(workspace)
        with pytest.raises(submissions.Refused, match="unavailable on the Copilot seat"):
            scheduler.submit(sid, answers, summary["digest"])
        assert _tree(workspace) == before
        assert not runs.load_all(layout)


def test_direct_resume_refuses_with_retained_approval(workspace: Path) -> None:
    layout = ensure_layout(workspace)
    record = runs.Record(
        "stopped-run",
        "lite_credit_assessment",
        "stopped-run",
        "failed",
        "2025-03-31T12:00:00Z",
        config=runs.config_for("gpt", "fast"),
    )
    runs.save(layout, record)
    digest = "a" * 64
    approval = submissions.IssuedApproval(digest, "none", "20", None)
    submissions._resume_issued_path(layout, record.id, None).write_text(
        submissions._issued_text(approval, None), encoding="ascii"
    )
    with closing(Scheduler(Settings(workspace, publish_on_start=False))) as scheduler:
        before = _tree(workspace)
        with pytest.raises(submissions.Refused, match="unavailable on the Copilot seat"):
            scheduler.resume(record.id, digest, submitted_by="Ana L")
        assert _tree(workspace) == before
        assert runs.load_all(layout) == [record]

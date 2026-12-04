import json
from pathlib import Path

import pytest

from deploy_workflow.library_index import Refused, workflow_run


def test_workflow_run_returns_bytes_and_run(tmp_path: Path) -> None:
    raw = b'{"run": {"id": "r"}}'
    (tmp_path / "workflow.json").write_bytes(raw)
    assert workflow_run(tmp_path) == (raw, {"run": {"id": "r"}}, {"id": "r"})


@pytest.mark.parametrize("body", [{"x": 1}, {"run": "r"}])
def test_workflow_run_refuses_missing_run(tmp_path: Path, body: dict[str, object]) -> None:
    (tmp_path / "workflow.json").write_text(json.dumps(body))
    with pytest.raises(Refused, match="^workflow.json names no run$"):
        workflow_run(tmp_path)

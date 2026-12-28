"""P10 Q-06: a FIFO named like a script-check record is refused and named, never read blocking."""

import os
import threading
from pathlib import Path
from typing import Any

from deploy_workflow.credit_os import evidence


def test_fifo_check_record_is_named_not_blocked_on(tmp_path: Path) -> None:
    request = tmp_path / "run-1" / "requests" / "CP-1" / "r1"
    request.mkdir(parents=True)
    fifo = request / "1.method-checks.json"
    os.mkfifo(fifo)
    issues: list[str] = []
    result: list[Any] = []
    worker = threading.Thread(
        target=lambda: result.append(
            evidence.run_script_checks(
                tmp_path / "run-1",
                {"modules": {"CP-1": {"outputs": []}}, "folder": "run-1"},
                {},
                issues,
            )
        ),
        daemon=True,
    )
    worker.start()
    worker.join(10)
    if worker.is_alive():  # unblock the stuck reader so the test process can end
        fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        os.close(fd)
        worker.join(5)
        raise AssertionError("read blocked on a FIFO")
    assert result == [[]]
    assert len(issues) == 1
    assert "1.method-checks.json could not be read" in issues[0]
    assert "not a regular file" in issues[0]

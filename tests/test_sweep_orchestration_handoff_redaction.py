"""ORCHESTRATION-Q-001: adapter errors raised by release and drain must be redacted in the log."""

import logging
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.model.redact import REPLACEMENT, Redactor
from tests.test_handoff_loop import GOOD, Draining, check, task, turn, write_call

FAKE_KEY = "sk-ant-TESTFAKE0123456789abcdef"


class FailingRelease(Draining):
    def release(self, digest: str) -> None:
        raise OSError(f"release refused, credential {FAKE_KEY}")


class FailingDrain(Draining):
    def drain_compactions(self, digest: str) -> tuple:
        raise OSError(f"drain refused, credential {FAKE_KEY}")


def _warnings_of_run(
    adapter: Draining, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> list[str]:
    loop = HandoffExecutor(
        tmp_path / "live",
        adapter=adapter,
        cap_usd=Decimal(10),
        check=check,
        events=tmp_path,
        redactor=Redactor(),
    )
    with caplog.at_level(logging.WARNING):
        assert loop(task()) == GOOD
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


@pytest.mark.parametrize(
    ("adapter_class", "phrase"),
    [(FailingRelease, "could not release"), (FailingDrain, "could not drain")],
)
def test_adapter_errors_are_redacted_in_the_warning(
    adapter_class: type[Draining],
    phrase: str,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    messages = _warnings_of_run(adapter_class((), turn(write_call())), tmp_path, caplog)
    ours = [m for m in messages if phrase in m]
    assert ours, messages
    assert all(FAKE_KEY not in m for m in messages)
    assert all(REPLACEMENT in m for m in ours)

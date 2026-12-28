"""E-DL-08b: the words a delivered module carries follow the run-kind rule.

A run whose call log shows adapter calls only made no provider call, so its delivered limitation
line reads "Synthetic test content, not issuer analysis." (the one rule, `library_index.
synthetic_run`, shared with the app, the Library and the workbook). The completion record keeps
what the run recorded (``live-provider``). A real-provider log, a retained module and an unreadable
log read as before.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from test_cpos_launch import (
    LITE_MODULES,
    RULING,
    answer,
    launch,
    main,
    prepare,
    provider,
)

from deploy_workflow.markdown_delivery import EXECUTION_WORDS
from deploy_workflow.model.adapter import LiveAdapter

LIVE = EXECUTION_WORDS["live-provider"]
SYNTHETIC = EXECUTION_WORDS["synthetic"]
REPLAY = EXECUTION_WORDS["retained-response-replay"]


@pytest.fixture
def fake(request):
    """The historical fake-provider fixture of test_cpos_launch (wiring proof, no real model)."""
    return request.getfixturevalue(provider.__name__)


@pytest.fixture
def synthetic_marks(monkeypatch, fake):
    """The adapter-only proof run: its calls report ``synthetic`` as model and request id."""
    unmarked = LiveAdapter.complete

    def marked(self, request, **kwargs):
        reply = unmarked(self, request, **kwargs)
        turn = reply.turn.__class__(
            **{**reply.turn.__dict__, "reported_model": "synthetic", "request_id": "synthetic"}
        )
        return reply.__class__(**{**reply.__dict__, "turn": turn})

    monkeypatch.setattr(LiveAdapter, "complete", marked)
    return fake


def launch_lite(tmp_path: Path, fake) -> Path:
    argv = launch(tmp_path, "--live", "--ruling", str(RULING), pathway="lite_credit_assessment")
    routes = list(
        prepare(
            tmp_path / "context.json",
            tmp_path / "issuer",
            tmp_path / "preview",
            config="sol-medium",
            cap="15",
        ).plan.layout.routes
    )
    fake.answer = lambda context: answer(context, routes)
    assert main(argv) == 0
    return tmp_path / "out"


def delivered_text(out: Path) -> str:
    (delivery,) = (out / "deliveries").iterdir()
    return "".join(
        p.read_text() for p in sorted(delivery.rglob("*")) if p.suffix in {".md", ".json"}
    )


def test_a_synthetic_run_delivers_the_synthetic_words(tmp_path, synthetic_marks):
    out = launch_lite(tmp_path, synthetic_marks)
    text = delivered_text(out)
    assert SYNTHETIC in text
    assert LIVE not in text
    completed = json.loads(next(out.glob("completed-*.json")).read_text())
    assert set(completed["module_execution"]) == set(LITE_MODULES)
    assert set(completed["module_execution"].values()) == {"live-provider"}  # not rewritten


def test_a_run_with_real_provider_calls_keeps_the_live_words(tmp_path, fake):
    out = launch_lite(tmp_path, fake)
    text = delivered_text(out)
    assert LIVE in text
    assert SYNTHETIC not in text


def test_an_unreadable_call_log_keeps_the_recorded_words_and_is_logged(
    tmp_path, fake, monkeypatch, caplog
):
    from deploy_workflow.owners import cpos

    real = cpos._module_execution
    spoiled = []

    def spoil(ordered, retained, request, *args, **kwargs):
        log = Path(request_directory[0]) / "live" / "calls.jsonl"
        if log.exists() and not spoiled:
            log.write_text("{not json\n")
            spoiled.append(True)
        return real(ordered, retained, request, *args, **kwargs)

    request_directory = [tmp_path / "out"]
    monkeypatch.setattr(cpos, "_module_execution", spoil)
    with caplog.at_level(logging.WARNING, logger="deploy_workflow.library_index"):
        out = launch_lite(tmp_path, fake)
    text = delivered_text(out)
    assert LIVE in text
    assert SYNTHETIC not in text
    assert any("call log not read as synthetic" in r.getMessage() for r in caplog.records)


def test_a_retained_module_of_a_synthetic_run_keeps_the_replay_words(tmp_path, synthetic_marks):
    from deploy_workflow.owners.cpos import HandoffPlan, _delivered_execution

    out = launch_lite(tmp_path, synthetic_marks)
    request = HandoffPlan.model_validate_json((out / "workflow.json").read_bytes())
    shown = _delivered_execution(
        out, request, {"CP-0": "retained-response-replay", "CP-1": "live-provider"}
    )
    assert shown == {"CP-0": "retained-response-replay", "CP-1": "synthetic"}
    assert REPLAY == EXECUTION_WORDS[shown["CP-0"]]

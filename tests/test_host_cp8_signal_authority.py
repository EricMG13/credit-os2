"""S2-T0 answer key for Signal authority on the offline host CLI and its CP-8 priors."""

from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path

import pytest
from test_cpos_launch_host import Ask, asked_of, canned, deliver, host_argv, launch, offline

from deploy_workflow.handoff_contract import AdmittedSignalSet, HandoffTask, SignalAuthorityRevoked
from deploy_workflow.library_index import report_completion
from deploy_workflow.owners import cpos, cpos_history, cpos_launch

__all__ = ["offline"]  # The host harness's autouse network and provider guard.

MODULES = ("CP-0", "CP-1")
BAD_ANSWER = "## Request\n\nNot a handoff."
EMPTY_AUTHORITY_BYTES = b'{"items": [], "schema": "signal_authority/1", "signal_store_id": null}'


def _response(run: Path, module: str) -> Path:
    relative = report_completion(run)["modules"][module]
    assert isinstance(relative, str)
    return run / relative


def _sidecar(response: Path, kind: str) -> Path:
    return response.with_name(response.name.removesuffix(".response.md") + f".{kind}.json")


def _assert_sealed(response: Path) -> Path:
    assert response.is_file(), response
    authority = _sidecar(response, "signal_authority")
    assert authority.is_file(), f"Missing Signal authority for {response}"
    assert not authority.is_symlink(), authority
    review = json.loads(_sidecar(response, "review").read_bytes())
    assert review["issues"] == []
    assert review["signal_authority_sha256"] == sha256(authority.read_bytes()).hexdigest()
    return authority


@pytest.fixture
def completed_host_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> Path:
    run = tmp_path / "runs" / "first"
    # CP-8 admits a frozen preset. An explicit subset is ineligible for this pathway.
    ran, _ = deliver(
        tmp_path,
        capsys,
        "--approved-preset-modules",
        *MODULES,
        "--no-library",
        "--out",
        str(run),
        out=run,
    )
    assert ran.last.code == 0, ran.last.err
    assert [(ask.module, ask.attempt) for ask in ran.asks] == [("CP-0", 1), ("CP-1", 1)]
    return run


def test_completed_host_run_seals_signal_authority_for_every_delivered_module(
    completed_host_run: Path, tmp_path: Path
) -> None:
    run = completed_host_run
    completion = report_completion(run)
    assert completion["module_execution"] == dict.fromkeys(MODULES, "host-session")
    assert set(completion["modules"]) == set(MODULES)
    for module in completion["modules"]:
        _assert_sealed(_response(run, module))
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()

    current_context = tmp_path / "current-context.json"
    context = json.loads((tmp_path / "context.json").read_bytes())
    context["run"]["as_of"] = "2025-05-31"
    current_context.write_text(json.dumps(context), encoding="utf-8")
    current = cpos_launch.prepare(
        current_context,
        tmp_path / "drop",
        run.with_name("second"),
        config="host",
        cap=None,
        approved_preset_modules=MODULES,
    )
    assert current.prior is not None, current.changes
    assert current.prior.folder == run.name
    assert current.prior.manifest_sha256 == completion["delivery_manifest_sha256"]
    assert current.ordered == (*MODULES, "CP-8")


def test_host_retry_attempt_two_seals_signal_authority_for_accepted_attempt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def answer(ask: Ask) -> str:
        return BAD_ANSWER if (ask.module, ask.attempt) == ("CP-0", 1) else canned(ask)

    ran, _ = deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    assert ran.last.code == 0, ran.last.err
    attempts = [(ask.module, ask.attempt) for ask in ran.asks]
    assert attempts == [("CP-0", 1), ("CP-0", 2), ("CP-1", 1)]
    assert ran.asks[1].feedback
    run = tmp_path / "out"
    accepted = _response(run, "CP-0")
    assert accepted.name == "2.response.md"
    _assert_sealed(accepted)
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()


def test_tampered_or_missing_host_signal_authority_fails_closed(completed_host_run: Path) -> None:
    run = completed_host_run
    authority = _assert_sealed(_response(run, "CP-0"))
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()
    # The JSON remains valid and semantically unchanged, so only its pinned bytes distinguish it.
    authority.write_bytes(authority.read_bytes() + b"\n")
    with pytest.raises(SignalAuthorityRevoked, match="^signal_authority_manifest_invalid$"):
        cpos_history.run_signal_authority(run)
    authority.unlink()
    with pytest.raises(SignalAuthorityRevoked, match="^signal_authority_missing$"):
        cpos_history.run_signal_authority(run)


def _assert_unsealed_host_answer_can_resume(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    argv = host_argv(root, "--modules", "CP-1", "--no-library")
    run = root / "out"
    first = launch(argv, capsys)
    assert first.code == 3, first.err
    ask = asked_of(first, run)
    assert (ask.module, ask.attempt) == ("CP-0", 1)
    _sidecar(ask.answer, "signal_authority").unlink(missing_ok=True)
    ask.answer.write_text(canned(ask), encoding="utf-8")

    resumed = launch(argv, capsys)
    assert resumed.code == 3, resumed.err
    assert "Accepted: CP-0" in resumed.out.splitlines()
    assert asked_of(resumed, run).module == "CP-1"
    review = json.loads(_sidecar(ask.answer, "review").read_bytes())
    assert review["issues"] == []


def _assert_synthetic_seals_after_executor_returns(host_run: Path, run: Path) -> None:
    host_plan = cpos.HandoffPlan.model_validate_json((host_run / "workflow.json").read_bytes())
    plan = host_plan.model_copy(update={"execution": "synthetic", "max_attempts": 1})
    manifest = host_run / "synthetic.json"
    manifest.write_text(plan.model_dump_json(), encoding="utf-8")

    def execute(task: HandoffTask) -> bytes:
        requests = run / "requests" / task.module_id
        assert not list(requests.glob("*/*.signal_authority.json"))
        return _response(host_run, task.module_id).read_bytes()

    assert plan.layout is not None
    cpos.run_handoffs(manifest, run, execute=execute, check=cpos_launch.checker(plan.layout))
    assert report_completion(run)["module_execution"] == dict.fromkeys(MODULES, "synthetic")
    for module in MODULES:
        assert _assert_sealed(_response(run, module)).read_bytes() == EMPTY_AUTHORITY_BYTES
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()


def test_prefix_unsealed_host_run_stays_refused_and_non_host_unaffected(
    completed_host_run: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = completed_host_run
    completion = report_completion(run)
    manifest = run / f"delivery-{completion['delivery_manifest_sha256']}.json"
    assert json.loads(manifest.read_bytes())["signal_authority_schema"] == "signal_authority/1"

    response = _response(run, "CP-0")
    _sidecar(response, "signal_authority").unlink(missing_ok=True)
    review_path = _sidecar(response, "review")
    review = json.loads(review_path.read_bytes())
    review.pop("signal_authority_sha256", None)
    review_path.write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(SignalAuthorityRevoked, match="^signal_authority_missing$"):
        cpos_history.run_signal_authority(run)

    _assert_unsealed_host_answer_can_resume(tmp_path / "pending", capsys)
    _assert_synthetic_seals_after_executor_returns(run, tmp_path / "synthetic")

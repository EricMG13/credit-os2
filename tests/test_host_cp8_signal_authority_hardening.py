"""S2 review regressions for host attempt ordering and retained authority validation."""

from pathlib import Path

import pytest
from test_cpos_launch_host import Ask, asked_of, canned, host_argv, launch, offline, waiting_blocks
from test_host_cp8_signal_authority import (
    EMPTY_AUTHORITY_BYTES,
    _assert_sealed,
    _response,
    _sidecar,
)

from deploy_workflow import workflow
from deploy_workflow.handoff_contract import AdmittedSignalSet, SignalAuthorityRevoked
from deploy_workflow.library_index import report_completion
from deploy_workflow.owners import cpos, cpos_history

__all__ = ["offline"]

FORGED_AUTHORITY = b'{"items": [], "schema": "signal_authority/1", "signal_store_id": "forged"}'


@pytest.fixture
def pending_host_answer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[list[str], Ask]:
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    step = launch(argv, capsys)
    assert step.code == 3, step.err
    ask = asked_of(step, tmp_path / "out")
    assert (ask.module, ask.attempt) == ("CP-0", 1)
    return argv, ask


def _assert_stopped(argv: list[str], capsys: pytest.CaptureFixture[str], reason: str) -> None:
    step = launch(argv, capsys)
    assert step.code == 1, step.err
    assert step.err.splitlines()[0] == f"Stopped: {reason}"


def test_host_seal_precedes_request_and_resumes_after_interruption(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    run = tmp_path / "out"

    def interrupt(path: Path, _raw: bytes, module_id: str) -> bool:
        assert module_id == "CP-0"
        assert path.name == "1.request.json"
        assert path.with_name("1.signal_authority.json").read_bytes() == EMPTY_AUTHORITY_BYTES
        assert not path.exists()
        raise RuntimeError("interrupted before retaining the request")

    with monkeypatch.context() as patch:
        patch.setattr(cpos, "_retain_request", interrupt)
        _assert_stopped(argv, capsys, "interrupted before retaining the request")
    assert not list((run / "requests").glob("*/*/*.request.json"))

    for module in ("CP-0", "CP-1"):
        step = launch(argv, capsys)
        assert step.code == 3, step.err
        ask = asked_of(step, run)
        assert (ask.module, ask.attempt) == (module, 1)
        ask.answer.write_text(canned(ask), encoding="utf-8")
    finished = launch(argv, capsys)
    assert finished.code == 0, finished.err
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()


@pytest.mark.parametrize(
    ("replacement", "reason"),
    [("forged", "signal_authority_tampered"), ("directory", "signal_authority_manifest_invalid")],
)
def test_host_refuses_invalid_authority_before_review(
    pending_host_answer: tuple[list[str], Ask],
    capsys: pytest.CaptureFixture[str],
    replacement: str,
    reason: str,
) -> None:
    argv, ask = pending_host_answer
    authority = _sidecar(ask.answer, "signal_authority")
    authority.unlink()
    if replacement == "forged":
        authority.write_bytes(FORGED_AUTHORITY)
    else:
        authority.mkdir()
    ask.answer.write_text(canned(ask), encoding="utf-8")
    review = _sidecar(ask.answer, "review")
    assert not review.exists()
    _assert_stopped(argv, capsys, reason)
    assert not review.exists()


def test_fresh_seal_and_put_refuse_authority_symlink(
    pending_host_answer: tuple[list[str], Ask], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    argv, ask = pending_host_answer
    ask.request_path.unlink()
    authority = _sidecar(ask.answer, "signal_authority")
    authority.unlink()
    target = tmp_path / "outside-run.json"
    target.write_bytes(EMPTY_AUTHORITY_BYTES)
    authority.symlink_to(target)

    _assert_stopped(argv, capsys, "signal_authority_symlink")
    assert not ask.request_path.exists()
    with pytest.raises(workflow.WorkflowError, match="^identity_mismatch$"):
        workflow._put(authority, EMPTY_AUTHORITY_BYTES)
    assert authority.is_symlink()
    assert target.read_bytes() == EMPTY_AUTHORITY_BYTES


@pytest.mark.parametrize("raw", [b"null", b'["signal_authority_sha256"]'])
def test_host_refuses_non_object_review(
    pending_host_answer: tuple[list[str], Ask], capsys: pytest.CaptureFixture[str], raw: bytes
) -> None:
    argv, ask = pending_host_answer
    ask.answer.write_text(canned(ask), encoding="utf-8")
    _sidecar(ask.answer, "review").write_bytes(raw)
    _assert_stopped(argv, capsys, "signal_authority_manifest_invalid")


def test_attempt_reader_refuses_linked_parent_with_missing_sidecars(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (run / "requests").symlink_to(outside, target_is_directory=True)
    folder = run / "requests" / "CP-0" / "fingerprint"
    with pytest.raises(SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._existing_attempt_authority(
            folder / "1.signal_authority.json", folder / "1.review.json", cpos._AttemptCtx()
        )


def test_parallel_host_delivery_seals_every_module(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = host_argv(
        tmp_path, "--modules", "CP-1", "CP-1A", "--parallel-modules", "2", "--no-library"
    )
    run = tmp_path / "out"
    for batch in (("CP-0",), ("CP-1", "CP-1A")):
        for ask in waiting_blocks(launch(argv, capsys), run, batch):
            ask.answer.write_text(canned(ask), encoding="utf-8")
    finished = launch(argv, capsys)
    assert finished.code == 0, finished.err
    modules = ("CP-0", "CP-1", "CP-1A")
    assert report_completion(run)["module_execution"] == dict.fromkeys(modules, "host-session")
    for module in modules:
        _assert_sealed(_response(run, module))
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()

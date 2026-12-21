"""S2 review regressions for host attempt ordering and retained authority validation."""

import errno
import json
import os
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_cpos_launch_host import (
    Ask,
    asked_of,
    canned,
    deliver,
    host_argv,
    launch,
    offline,
    waiting_blocks,
)
from test_host_cp8_signal_authority import (
    BAD_ANSWER,
    EMPTY_AUTHORITY_BYTES,
    _assert_sealed,
    _response,
    _sidecar,
)

from deploy_workflow import workflow
from deploy_workflow.handoff_contract import (
    AdmittedSignalItem,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)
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


def test_put_idempotent_readback_and_closes_fd_when_fdopen_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "retained.json"
    workflow._put(path, b"retained")
    workflow._put(path, b"retained")
    refuse_reader = Mock(side_effect=OSError("could not wrap the descriptor"))
    with monkeypatch.context() as patch:
        patch.setattr(os, "fdopen", refuse_reader)
        with pytest.raises(workflow.WorkflowError, match="^identity_mismatch$"):
            workflow._put(path, b"retained")
    fd, mode = refuse_reader.call_args.args
    assert (refuse_reader.call_count, mode) == (1, "rb")
    with pytest.raises(OSError) as closed:
        os.fstat(fd)
    assert closed.value.errno == errno.EBADF
    assert path.read_bytes() == b"retained"


def test_retained_handoff_with_seeded_signal_resumes_without_tamper(tmp_path: Path) -> None:
    folder = tmp_path / "requests" / "CP-8" / "fingerprint"
    folder.mkdir(parents=True)
    authority = folder / "1.signal_authority.json"
    review = folder / "1.review.json"
    response = b"Retained comparison"
    pinned_review = {
        "response_sha256": sha256(response).hexdigest(),
        "signal_authority_sha256": sha256(EMPTY_AUTHORITY_BYTES).hexdigest(),
        "issues": [],
    }
    authority.write_bytes(EMPTY_AUTHORITY_BYTES)
    review.write_text(json.dumps(pinned_review), encoding="utf-8")
    item = AdmittedSignalItem(1, "filing", "https://example.test/filing", False, 1, 1)
    seeded = AdmittedSignalSet("store", (item,))
    verified: list[AdmittedSignalSet] = []
    ctx = cpos._AttemptCtx(
        retained=response,
        module_id="CP-8",
        upstream_admitted=seeded,
        seeded_admitted=seeded,
        verifier=verified.append,
        execution="host-session",
    )
    result = cpos._existing_attempt_authority(authority, review, ctx)
    assert result == (AdmittedSignalSet(), EMPTY_AUTHORITY_BYTES, pinned_review)
    assert verified == [seeded]


@pytest.mark.parametrize("rejected_first", [False, True])
def test_unsealed_pending_host_attempt_resumes_but_refuses_delivery(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], rejected_first: bool
) -> None:
    def answer(ask: Ask) -> str:
        if (ask.module, ask.attempt) == ("CP-0", 1):
            _sidecar(ask.answer, "signal_authority").unlink()
            return BAD_ANSWER if rejected_first else canned(ask)
        return canned(ask)

    ran, _ = deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    run = tmp_path / "out"
    expected = [("CP-0", 1), ("CP-0", 2)] if rejected_first else [("CP-0", 1)]
    assert [(ask.module, ask.attempt) for ask in ran.asks] == [*expected, ("CP-1", 1)]
    assert "Accepted: CP-0" in ran.asks[-1].out.splitlines()
    if rejected_first:
        assert ran.last.code == 0, ran.last.err
        assert _response(run, "CP-0").name == "2.response.md"
        assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()
    else:
        assert ran.last.code == 1, ran.last.err
        assert ran.last.err.splitlines()[0] == "Stopped: signal_authority_missing"
        assert not (run / "deliveries").exists()
        assert not list(run.glob("delivery-*.json"))
        assert not list(run.glob("completed-*.json"))


@pytest.mark.parametrize("relative", ["requests", "requests/CP-0"])
def test_fresh_host_seal_refuses_linked_ancestor_without_outside_writes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], relative: str
) -> None:
    argv = host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "out" / relative
    link.parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)

    _assert_stopped(argv, capsys, "signal_authority_symlink")
    assert not list(outside.iterdir())


def test_resume_judge_uses_validated_review_without_rereading_path(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read_bytes = Path.read_bytes

    def answer(ask: Ask) -> str:
        if ask.module == "CP-0":
            review_path = _sidecar(ask.answer, "review")

            def read(path: Path) -> bytes:
                assert path != review_path, "read the CP-0 review through its run directory"
                return read_bytes(path)

            monkeypatch.setattr(Path, "read_bytes", read)
        return canned(ask)

    ran, _ = deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    assert ran.last.code == 0, ran.last.err

"""S2 review regressions for host attempt ordering and retained authority validation."""

import errno
import json
import os
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from unittest.mock import Mock

import pytest
import test_cpos_launch_host as host
import test_host_cp8_signal_authority as key
from pytest import MonkeyPatch

from deploy_workflow import workflow
from deploy_workflow.handoff_contract import (
    AdmittedSignalItem,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)
from deploy_workflow.library_index import report_completion
from deploy_workflow.owners import cpos, cpos_history

offline = host.offline
Capture = pytest.CaptureFixture[str]
PendingAnswer = tuple[list[str], host.Ask]
FORGED_AUTHORITY = b'{"items": [], "schema": "signal_authority/1", "signal_store_id": "forged"}'


@pytest.fixture
def pending(tmp_path: Path, capsys: Capture) -> PendingAnswer:
    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    (ask,) = host.waiting_blocks(host.launch(argv, capsys), tmp_path / "out", ("CP-0",))
    return argv, ask


def _assert_stopped(step: host.Step, reason: str) -> None:
    assert step.code == 1, step.err
    assert step.err.splitlines()[0] == f"Stopped: {reason}"


def test_seal_precedes_request(tmp_path: Path, capsys: Capture, monkeypatch: MonkeyPatch) -> None:
    def interrupt(path: Path, _raw: bytes, module_id: str) -> bool:
        assert module_id == "CP-0"
        assert path.name == "1.request.json"
        assert path.with_name("1.signal_authority.json").read_bytes() == key.EMPTY_AUTHORITY_BYTES
        assert not path.exists()
        raise RuntimeError("interrupted before retaining the request")

    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    with monkeypatch.context() as patch:
        patch.setattr(cpos, "_retain_request", interrupt)
        _assert_stopped(host.launch(argv, capsys), "interrupted before retaining the request")
    run = tmp_path / "out"
    assert not list(run.glob("requests/*/*/*.request.json"))
    for module in ("CP-0", "CP-1"):
        (ask,) = host.waiting_blocks(host.launch(argv, capsys), run, (module,))
        ask.answer.write_text(host.canned(ask), encoding="utf-8")
    finished = host.launch(argv, capsys)
    assert finished.code == 0, finished.err
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()


@pytest.mark.parametrize(
    ("kind", "reason"),
    [("forged", "signal_authority_tampered"), ("directory", "signal_authority_manifest_invalid")],
)
def test_invalid_authority(pending: PendingAnswer, capsys: Capture, kind: str, reason: str) -> None:
    argv, ask = pending
    authority = key._sidecar(ask.answer, "signal_authority")
    authority.unlink()
    if kind == "forged":
        authority.write_bytes(FORGED_AUTHORITY)
    else:
        authority.mkdir()
    ask.answer.write_text(host.canned(ask), encoding="utf-8")
    review = key._sidecar(ask.answer, "review")
    assert not review.exists()
    _assert_stopped(host.launch(argv, capsys), reason)
    assert not review.exists()


def test_seal_refuses_link(pending: PendingAnswer, capsys: Capture, tmp_path: Path) -> None:
    argv, ask = pending
    ask.request_path.unlink()
    authority = key._sidecar(ask.answer, "signal_authority")
    authority.unlink()
    target = tmp_path / "outside-run.json"
    target.write_bytes(key.EMPTY_AUTHORITY_BYTES)
    authority.symlink_to(target)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_symlink")
    assert not ask.request_path.exists()
    with pytest.raises(workflow.WorkflowError, match="^identity_mismatch$"):
        workflow._put(authority, key.EMPTY_AUTHORITY_BYTES)
    assert authority.is_symlink()
    assert target.read_bytes() == key.EMPTY_AUTHORITY_BYTES


@pytest.mark.parametrize("raw", [b"null", b'["signal_authority_sha256"]'])
def test_invalid_review(pending: PendingAnswer, capsys: Capture, raw: bytes) -> None:
    argv, ask = pending
    ask.answer.write_text(host.canned(ask), encoding="utf-8")
    key._sidecar(ask.answer, "review").write_bytes(raw)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_manifest_invalid")


def test_attempt_reader_refuses_linked_parent(tmp_path: Path) -> None:
    run, outside = tmp_path / "run", tmp_path / "outside"
    run.mkdir()
    outside.mkdir()
    (run / "requests").symlink_to(outside, target_is_directory=True)
    folder = run / "requests" / "CP-0" / "fingerprint"
    with pytest.raises(SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._existing_attempt_authority(
            folder / "1.signal_authority.json", folder / "1.review.json", cpos._AttemptCtx()
        )


def test_parallel_delivery_seals_all(tmp_path: Path, capsys: Capture) -> None:
    argv = host.host_argv(
        tmp_path, "--modules", "CP-1", "CP-1A", "--parallel-modules", "2", "--no-library"
    )
    run = tmp_path / "out"
    for batch in (("CP-0",), ("CP-1", "CP-1A")):
        for ask in host.waiting_blocks(host.launch(argv, capsys), run, batch):
            ask.answer.write_text(host.canned(ask), encoding="utf-8")
    finished = host.launch(argv, capsys)
    assert finished.code == 0, finished.err
    modules = ("CP-0", "CP-1", "CP-1A")
    assert report_completion(run)["module_execution"] == dict.fromkeys(modules, "host-session")
    for module in modules:
        key._assert_sealed(key._response(run, module))
    assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()


def test_put_closes_fd_when_readback_fails(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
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
        "signal_authority_sha256": sha256(key.EMPTY_AUTHORITY_BYTES).hexdigest(),
        "issues": [],
    }
    authority.write_bytes(key.EMPTY_AUTHORITY_BYTES)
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
    assert result == (AdmittedSignalSet(), key.EMPTY_AUTHORITY_BYTES, pinned_review)
    assert verified == [seeded]


@pytest.mark.parametrize("rejected_first", [False, True])
def test_unsealed_attempt(tmp_path: Path, capsys: Capture, rejected_first: bool) -> None:
    def answer(ask: host.Ask) -> str:
        if (ask.module, ask.attempt) == ("CP-0", 1):
            key._sidecar(ask.answer, "signal_authority").unlink()
            return key.BAD_ANSWER if rejected_first else host.canned(ask)
        return host.canned(ask)

    ran, _ = host.deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    run = tmp_path / "out"
    expected = [("CP-0", 1), ("CP-0", 2)] if rejected_first else [("CP-0", 1)]
    assert [(ask.module, ask.attempt) for ask in ran.asks] == [*expected, ("CP-1", 1)]
    assert "Accepted: CP-0" in ran.asks[-1].out.splitlines()
    if rejected_first:
        assert ran.last.code == 0, ran.last.err
        assert key._response(run, "CP-0").name == "2.response.md"
        assert cpos_history.run_signal_authority(run) == AdmittedSignalSet()
    else:
        _assert_unpublished(run, ran.last)


def _assert_unpublished(run: Path, step: host.Step) -> None:
    _assert_stopped(step, "signal_authority_missing")
    for pattern in ("deliveries", "delivery-*.json", "completed-*.json", "pending-deliveries/*"):
        assert not list(run.glob(pattern)), pattern


@pytest.mark.parametrize("case", ["windows-path", "late-deletion"])
def test_seal_check(tmp_path: Path, capsys: Capture, monkeypatch: MonkeyPatch, case: str) -> None:
    if case == "windows-path":
        origin = cpos.LegacySignalOrigin.model_construct(response_sha256="a" * 64)
        path = r"requests\CP-0\fingerprint\1.response.md"
        request = cpos.DeliveryRequest.model_construct(
            handoffs={"CP-0": cpos.HandoffInput(path=path, sha256=origin.response_sha256)},
            legacy_signal_origins={"CP-0": origin},
        )
        verify = Mock()
        monkeypatch.setattr(cpos, "Path", PureWindowsPath)
        monkeypatch.setattr(cpos_history, "verify_legacy_attempt", verify)
        cpos._verify_delivery_signal_seals(tmp_path, request, AdmittedSignalSet())
        verify.assert_called_once_with(tmp_path, "CP-0", path.replace("\\", "/"), origin)
        return

    run, render = tmp_path / "out", cpos.deliver

    def remove_seal(manifest: Path, staging: Path) -> Path:
        receipt = render(manifest, staging)
        (seal,) = run.glob("requests/CP-0/*/1.signal_authority.json")
        seal.unlink()
        return receipt

    monkeypatch.setattr(cpos, "deliver", remove_seal)
    ran, _ = host.deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library")
    _assert_unpublished(run, ran.last)


@pytest.mark.parametrize("relative", ["requests", "requests/CP-0"])
def test_seal_refuses_linked_ancestor(tmp_path: Path, capsys: Capture, relative: str) -> None:
    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "out" / relative
    link.parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_symlink")
    assert not list(outside.iterdir())


def test_judge_uses_review(tmp_path: Path, capsys: Capture, monkeypatch: MonkeyPatch) -> None:
    read_bytes = Path.read_bytes

    def answer(ask: host.Ask) -> str:
        if ask.module == "CP-0":
            review_path = key._sidecar(ask.answer, "review")

            def read(path: Path) -> bytes:
                assert path != review_path, "read the CP-0 review through its run directory"
                return read_bytes(path)

            monkeypatch.setattr(Path, "read_bytes", read)
        return host.canned(ask)

    ran, _ = host.deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    assert ran.last.code == 0, ran.last.err

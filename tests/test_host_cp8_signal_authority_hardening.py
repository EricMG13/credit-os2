"""S2 review regressions for host attempt ordering and retained authority validation."""

import errno
import json
import os
from datetime import date
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from unittest.mock import Mock

import pytest
import test_cpos_launch_host as host
import test_host_cp8_signal_authority as key
from pytest import MonkeyPatch

from deploy_vii.contracts import Run
from deploy_workflow import handoff_contract as hc
from deploy_workflow.library_index import report_completion
from deploy_workflow.owners import cpos, cpos_history
from deploy_workflow.workflow import WorkflowError, _put

offline = host.offline
Capture = pytest.CaptureFixture[str]
PendingAnswer = tuple[list[str], host.Ask]
FORGED_AUTHORITY = b'{"items": [], "schema": "signal_authority/1", "signal_store_id": "forged"}'
INVALID_MANIFEST = "signal_authority_manifest_invalid"


@pytest.fixture
def pending(tmp_path: Path, capsys: Capture) -> PendingAnswer:
    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    (ask,) = host.waiting_blocks(host.launch(argv, capsys), tmp_path / "out", ("CP-0",))
    return argv, ask


def _assert_stopped(step: host.Step, reason: str) -> None:
    assert step.code == 1, step.err
    assert step.err.splitlines()[0] == f"Stopped: {reason}"


@pytest.mark.parametrize("mode", ["interrupted", "parallel", "confined-review"])
def test_host_seals(tmp_path: Path, capsys: Capture, monkeypatch: MonkeyPatch, mode: str) -> None:
    def interrupt(path: Path, _raw: bytes, module_id: str) -> bool:
        assert (module_id, path.name) == ("CP-0", "1.request.json")
        assert path.with_name("1.signal_authority.json").read_bytes() == key.EMPTY_AUTHORITY_BYTES
        assert not path.exists()
        raise RuntimeError("interrupted before retaining the request")

    def read(path: Path) -> bytes:
        assert path != review_path, "read the CP-0 review through its run directory"
        return read_bytes(path)

    extra = ("CP-1A", "--parallel-modules", "2") if mode == "parallel" else ()
    argv = host.host_argv(tmp_path, "--modules", "CP-1", *extra, "--no-library")
    run, read_bytes = tmp_path / "out", Path.read_bytes
    if mode == "interrupted":
        with monkeypatch.context() as patch:
            patch.setattr(cpos, "_retain_request", interrupt)
            _assert_stopped(host.launch(argv, capsys), "interrupted before retaining the request")
        assert not list(run.glob("requests/*/*/*.request.json"))
    modules = ("CP-0", "CP-1", "CP-1A") if extra else key.MODULES
    with monkeypatch.context() as patch:
        for batch in (modules[:1], modules[1:]):
            for ask in host.waiting_blocks(host.launch(argv, capsys), run, batch):
                if mode == "confined-review" and ask.module == "CP-0":
                    review_path = key._sidecar(ask.answer, "review")
                    patch.setattr(Path, "read_bytes", read)
                ask.answer.write_text(host.canned(ask), encoding="utf-8")
        finished = host.launch(argv, capsys)
    assert finished.code == 0, finished.err
    assert report_completion(run)["module_execution"] == dict.fromkeys(modules, "host-session")
    for module in modules:
        key._assert_sealed(key._response(run, module))
    assert cpos_history.run_signal_authority(run) == hc.AdmittedSignalSet()


@pytest.mark.parametrize("raw", [FORGED_AUTHORITY, None, b"null", b'["signal_authority_sha256"]'])
def test_invalid_attempt(pending: PendingAnswer, capsys: Capture, raw: bytes | None) -> None:
    argv, ask = pending
    review, bad_seal = key._sidecar(ask.answer, "review"), raw in (None, FORGED_AUTHORITY)
    path = key._sidecar(ask.answer, "signal_authority") if bad_seal else review
    if bad_seal:
        path.unlink()
        assert not review.exists()
    if raw is None:
        path.mkdir()
    else:
        path.write_bytes(raw)
    ask.answer.write_text(host.canned(ask), encoding="utf-8")
    reason = "signal_authority_tampered" if raw == FORGED_AUTHORITY else INVALID_MANIFEST
    _assert_stopped(host.launch(argv, capsys), reason)
    if bad_seal:
        assert not review.exists()


def test_seal_refuses_link(pending: PendingAnswer, capsys: Capture, tmp_path: Path) -> None:
    argv, ask = pending
    ask.request_path.unlink()
    (authority := key._sidecar(ask.answer, "signal_authority")).unlink()
    (target := tmp_path / "outside-run.json").write_bytes(key.EMPTY_AUTHORITY_BYTES)
    authority.symlink_to(target)
    with pytest.raises(hc.SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._check_attempt_ancestors(ask.answer.parents[3], authority)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_symlink")
    assert not ask.request_path.exists()
    with pytest.raises(WorkflowError, match="^identity_mismatch$"):
        _put(authority, key.EMPTY_AUTHORITY_BYTES)
    assert authority.is_symlink() and target.read_bytes() == key.EMPTY_AUTHORITY_BYTES


def _task(module_id: str) -> hc.HandoffTask:
    run = Run(
        run_id="r1",
        issuer_id="NBH",
        issuer_name="N",
        as_of=date(2025, 6, 30),
        case_kind="public",
        pathway="credit_snapshot",
    )
    return hc.HandoffTask(run, module_id, b"", {}, {}, 1, ())


def test_attempt_reader_refuses_linked_parent(tmp_path: Path) -> None:
    (run := tmp_path / "run").mkdir()
    (outside := tmp_path / "outside").mkdir()
    (run / "requests").symlink_to(outside, target_is_directory=True)
    seal = run / "requests/CP-0/fingerprint/1.signal_authority.json"
    with pytest.raises(hc.SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._existing_attempt_authority(
            seal, seal.with_name("1.review.json"), cpos._AttemptCtx(), _task("CP-0")
        )


def test_put_closes_fd_when_readback_fails(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    _put(path := tmp_path / "retained.json", b"retained")
    _put(path, b"retained")
    refuse_reader = Mock(side_effect=OSError("could not wrap the descriptor"))
    with monkeypatch.context() as patch, pytest.raises(WorkflowError, match="^identity_mismatch$"):
        patch.setattr(os, "fdopen", refuse_reader)
        _put(path, b"retained")
    fd, mode = refuse_reader.call_args.args
    assert (refuse_reader.call_count, mode) == (1, "rb")
    with pytest.raises(OSError) as closed:
        os.fstat(fd)
    assert closed.value.errno == errno.EBADF
    assert path.read_bytes() == b"retained"


def test_retained_handoff_with_seeded_signal_resumes_without_tamper(tmp_path: Path) -> None:
    (folder := tmp_path / "requests" / "CP-8" / "fingerprint").mkdir(parents=True)
    response = b"Retained comparison"
    pinned_review = {
        "response_sha256": sha256(response).hexdigest(),
        "signal_authority_sha256": sha256(key.EMPTY_AUTHORITY_BYTES).hexdigest(),
        "issues": [],
    }
    (authority := folder / "1.signal_authority.json").write_bytes(key.EMPTY_AUTHORITY_BYTES)
    (review := folder / "1.review.json").write_bytes(json.dumps(pinned_review).encode())
    item = hc.AdmittedSignalItem(1, "filing", "https://example.test/filing", False, 1, 1)
    seeded = hc.AdmittedSignalSet("store", (item,))
    verified: list[hc.AdmittedSignalSet] = []
    ctx = cpos._AttemptCtx(
        retained=response,
        module_id="CP-8",
        upstream_admitted=seeded,
        seeded_admitted=seeded,
        verifier=verified.append,
        execution="host-session",
    )
    result = cpos._existing_attempt_authority(authority, review, ctx, _task("CP-8"))
    assert result == (hc.AdmittedSignalSet(), key.EMPTY_AUTHORITY_BYTES, pinned_review)
    assert verified == [seeded]


@pytest.mark.parametrize(
    "fault",
    ["unsealed", "unsealed-retry", "deleted", "deleted-retry", "wrong-response", "scan-oserror"],
)
def test_seal_check(tmp_path: Path, capsys: Capture, monkeypatch: MonkeyPatch, fault: str) -> None:
    run, render = tmp_path / "out", cpos.deliver
    view = run / "inputs" / "news_pack_view.json"
    rejected_first, unsealed = fault.endswith("-retry"), fault.startswith("unsealed")

    def answer(ask: host.Ask) -> str:
        if (ask.module, ask.attempt) == ("CP-0", 1):
            if unsealed:
                key._sidecar(ask.answer, "signal_authority").unlink()
            return key.BAD_ANSWER if rejected_first else host.canned(ask)
        if fault in ("unsealed", "scan-oserror") and ask.module == "CP-1":
            view.write_bytes(b"{}")
        return host.canned(ask)

    def change_seal(manifest: Path, staging: Path) -> Path:
        assert fault != "unsealed", "an unsealed selected attempt must stop before rendering"
        receipt = render(manifest, staging)
        if fault == "scan-oserror":
            assert manifest.is_file() and receipt.is_file() and view.is_file()
            scan = Mock(side_effect=OSError("io failure"))
            monkeypatch.setattr(cpos_history, "requests_signal_authority", scan)
            return receipt
        if unsealed:
            return receipt
        (seal,) = run.glob("requests/CP-0/*/1.signal_authority.json")
        verdict = json.loads((review := seal.with_name("1.review.json")).read_bytes())
        assert verdict["signal_authority_sha256"] == sha256(seal.read_bytes()).hexdigest()
        if rejected_first:
            assert verdict["issues"]
            key._assert_sealed(seal.with_name("2.response.md"))
        if fault.startswith("deleted"):
            seal.unlink()
        else:
            verdict["response_sha256"] = "0" * 64
            review.write_text(json.dumps(verdict), encoding="utf-8")
        return receipt

    monkeypatch.setattr(cpos, "deliver", change_seal)
    ran, _ = host.deliver(tmp_path, capsys, "--modules", "CP-1", "--no-library", answer=answer)
    attempts = [("CP-0", 1), ("CP-0", 2)] if rejected_first else [("CP-0", 1)]
    assert [(ask.module, ask.attempt) for ask in ran.asks] == [*attempts, ("CP-1", 1)]
    assert "Accepted: CP-0" in ran.asks[-1].out.splitlines()
    if unsealed and rejected_first:
        assert ran.last.code == 0, ran.last.err
        assert key._response(run, "CP-0").name == "2.response.md"
        assert cpos_history.run_signal_authority(run) == hc.AdmittedSignalSet()
        return
    missing = fault not in ("wrong-response", "scan-oserror")
    _assert_stopped(ran.last, "signal_authority_missing" if missing else INVALID_MANIFEST)
    for pattern in ("deliveries", "delivery-*.json", "completed-*.json", "pending-deliveries/*"):
        assert not list(run.glob(pattern)), pattern
    assert not view.exists()


def test_windows_legacy_path(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    origin = cpos.LegacySignalOrigin.model_construct(response_sha256="a" * 64)
    path = r"requests\CP-0\fingerprint\1.response.md"
    request = cpos.DeliveryRequest.model_construct(
        handoffs={"CP-0": cpos.HandoffInput(path=path, sha256=origin.response_sha256)},
        legacy_signal_origins={"CP-0": origin},
    )
    verify = Mock()
    monkeypatch.setattr(cpos, "Path", PureWindowsPath)
    monkeypatch.setattr(cpos_history, "verify_legacy_attempt", verify)
    (old := tmp_path / "requests" / "CP-0" / "old-fp").mkdir(parents=True)
    digest = sha256(key.EMPTY_AUTHORITY_BYTES).hexdigest()
    (old / "1.review.json").write_bytes(json.dumps({"signal_authority_sha256": digest}).encode())
    admitted = hc.AdmittedSignalSet()
    cpos._verify_delivery_signal_seals(tmp_path, request, admitted, "live-provider")
    verify.assert_called_once_with(tmp_path, "CP-0", path.replace("\\", "/"), origin)
    with pytest.raises(hc.SignalAuthorityRevoked, match="^signal_authority_missing$"):
        cpos._verify_delivery_signal_seals(tmp_path, request, admitted, "host-session")


def _link_directory(tmp_path: Path, relative: str) -> Path:
    (outside := tmp_path / "outside").mkdir()
    (link := tmp_path / "out" / relative).parent.mkdir(parents=True)
    link.symlink_to(outside, target_is_directory=True)
    return outside


@pytest.mark.parametrize(
    ("relative", "message"),
    [
        ("requests", "requests is a linked request folder"),
        ("requests/CP-0", "CP-0 is a linked request folder"),
    ],
)
def test_launch_refuses_linked_request_folder(
    tmp_path: Path, capsys: Capture, relative: str, message: str
) -> None:
    argv = host.host_argv(tmp_path, "--modules", "CP-1", "--no-library")
    outside = _link_directory(tmp_path, relative)
    step = host.launch(argv, capsys)
    assert step.code == 2
    assert step.err.strip() == message
    assert not list(outside.iterdir())


@pytest.mark.parametrize("relative", ["requests", "requests/CP-0", "requests/CP-0/fingerprint"])
def test_seal_check_attempt_ancestors_refuses_all_linked_ancestors(
    tmp_path: Path, relative: str
) -> None:
    outside = _link_directory(tmp_path, relative)
    run = tmp_path / "out"
    seal = run / "requests/CP-0/fingerprint/1.signal_authority.json"
    with pytest.raises(hc.SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._check_attempt_ancestors(run, seal)
    assert not list(outside.iterdir())


def test_launch_refuses_linked_attempt_dir(
    pending: PendingAnswer, capsys: Capture, tmp_path: Path
) -> None:
    argv, ask = pending
    folder = ask.request_path.parent
    folder.rename(tmp_path / "saved")
    outside = tmp_path / "outside"
    outside.mkdir()
    folder.symlink_to(outside, target_is_directory=True)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_symlink")
    assert not list(outside.iterdir())


def test_seal_writer_refuses_linked_attempt_dir(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    run = tmp_path / "run"
    attempt = run / "requests" / "CP-0" / "fingerprint"
    attempt.parent.mkdir(parents=True)
    (outside := tmp_path / "outside").mkdir()
    attempt.symlink_to(outside, target_is_directory=True)
    put_inside = Mock(wraps=cpos._put_inside)
    monkeypatch.setattr(cpos, "_put_inside", put_inside)

    with pytest.raises(hc.SignalAuthorityRevoked, match="^signal_authority_symlink$"):
        cpos._put_attempt_authority(
            run, attempt / "1.signal_authority.json", key.EMPTY_AUTHORITY_BYTES
        )
    put_inside.assert_not_called()
    assert not list(outside.iterdir())


def test_launch_seal_refuses_linked_seal_file(
    pending: PendingAnswer, capsys: Capture, tmp_path: Path
) -> None:
    # _request_records checks every directory through the fingerprint. Link the
    # seal itself at the real attempt path to reach the fresh seal write.
    argv, ask = pending
    ask.request_path.unlink()
    seal = key._sidecar(ask.answer, "signal_authority")
    seal.unlink()
    (outside := tmp_path / "outside").mkdir()
    seal.symlink_to(outside / seal.name)
    _assert_stopped(host.launch(argv, capsys), "signal_authority_symlink")
    assert not ask.request_path.exists()
    assert not list(outside.iterdir())

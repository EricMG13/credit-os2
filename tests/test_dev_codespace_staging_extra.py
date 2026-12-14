import os
import runpy
import signal
import subprocess
import sys
import time
from contextlib import suppress
from functools import partial
from pathlib import Path
from tarfile import REGTYPE
from unittest.mock import Mock

import pytest
import test_dev_codespace_staging as frozen
from test_dev_codespace_staging import BRANCH, REF, REFUSAL, archive, commit, git

from tools import dev_codespace as cloud

repos = frozen.repos


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    proof = tmp_path.resolve() / "repo/.worktrees/r1-a1/proof/nested"
    proof.mkdir(parents=True)
    return proof.parents[1]


@pytest.mark.parametrize("case", ["valid", "symlink", "hardlink", "ext", "escape", "size", "scope"])
def test_pull_remote_artifacts(tmp_path: Path, tree: Path, case: str) -> None:
    proof, outside = tree / "proof/nested", tmp_path / "private.txt"
    (proof / "progress.json").write_bytes(b"{}")
    outside.write_bytes(b"outside")
    if case in {"symlink", "hardlink"}:
        (os.link if case == "hardlink" else os.symlink)(outside, proof / "leak.txt")
    elif case == "ext":
        (proof / "command.exe").touch()
    elif case == "size":
        (proof / "large.txt").write_bytes(bytes(10 * 1024 * 1024 + 1))

    def ssh(argv: list[str], *, check: bool, **kwargs: object) -> subprocess.CompletedProcess:
        assert argv[:-1] == ["gh", "codespace", "ssh", "-c", "test-cs", "--"]
        assert case != "escape"
        if case == "scope":
            data = archive([(n, REGTYPE, b"x") for n in ("proof/in.txt", "other/out.txt")])
            return subprocess.CompletedProcess(argv, 0, data, b"")
        result = subprocess.run(["/bin/sh", "-c", argv[-1]], check=check, **kwargs)
        if case != "valid":
            assert (result.returncode, result.stdout) == (1, b"")
            assert b'"ok": false' in result.stderr
        return result

    paths = ["../private.txt" if case == "escape" else "proof"]
    staging = tree.parents[1] / "staging"
    staging.mkdir()
    pull = partial(cloud.pull_remote_artifacts, "test-cs", tree.parents[1], tree, paths, staging)
    if case == "valid":
        assert (pull(runner=ssh) / "proof/nested/progress.json").read_bytes() == b"{}"
        return
    with pytest.raises(ValueError, match="outside requested subpaths" if case == "scope" else None):
        pull(runner=ssh)
    assert not list(staging.iterdir())


@pytest.mark.parametrize("case", ["large", "over-cap", "descendant", "timeout", "nonzero"])
def test_default_ssh(tree: Path, monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    root = tree.parents[1]
    gh, pid = root / "gh", root / "ssh.pid"
    data = b"\x00\xff" * 110_000
    (tree / "proof/large.txt").write_bytes(data)
    overflow = "head -c 400000 /dev/zero; exec sleep 15"
    commands = {
        "large": 'shift 5; exec /bin/sh -c "$1"',
        "over-cap": f'echo $$ > "{pid}"; {overflow}',
        "descendant": f'(sleep .3; {overflow}) & echo $! > "{pid}"',
        "timeout": f'echo $$ > "{pid}"; exec sleep 15',
        "nonzero": f'(exec sleep 15 >/dev/null 2>&1) & echo $! > "{pid}"; echo boom >&2; exit 17',
    }
    monkeypatch.setattr(cloud, "MAX_TAR_STREAM_BYTES", 300_000)
    gh.write_text(f"#!/bin/sh\n{commands[case]}\n")
    gh.chmod(0o700)
    monkeypatch.setenv("PATH", str(root), prepend=os.pathsep)
    pull = partial(cloud.pull_remote_artifacts, "test-cs", root, tree, ["proof"], root)
    if case == "large":
        assert (pull(timeout=3) / "proof/large.txt").read_bytes() == data
        return
    error = subprocess.TimeoutExpired if case == "timeout" else ValueError
    with pytest.raises(error, match={"nonzero": "boom", "timeout": None}.get(case, "wire limit")):
        pull(timeout=1 if case == "timeout" else 3)
    child = int(pid.read_text())
    for _ in range(50):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        # Linux init can leave an orphaned zombie; the process may also exit mid-read.
        with suppress(FileNotFoundError, ProcessLookupError):
            if Path(f"/proc/{child}/stat").read_text().rpartition(") ")[2].startswith("Z"):
                return
        time.sleep(0.02)
    with suppress(ProcessLookupError):
        os.kill(child, 9)
    pytest.fail("SSH process survived cleanup")


@pytest.mark.parametrize("mode", ["bundle", "fetch", "tag", "symref", "lock-ok", "lock-error"])
def test_candidate_refs(repos, mode: str, monkeypatch: pytest.MonkeyPatch) -> None:
    upstream, coordinator, base = repos
    candidate, source = commit(upstream, "candidate.txt", "Candidate"), f"refs/heads/{BRANCH}"
    fetch_head = coordinator / ".git/FETCH_HEAD"
    fetch_head.write_text("preserve me\n")
    publish = partial(cloud.fetch_pushed_candidate, coordinator)
    git(upstream, "update-ref", source, candidate)
    if mode == "tag":
        git(upstream, "tag", "-am", "Annotated", "annotated", candidate)
        git(upstream, "symbolic-ref", source, "refs/tags/annotated")
    existing = base if mode in {"bundle", "fetch"} else ""
    if existing:
        git(coordinator, "update-ref", REF, existing)
    if mode == "symref":
        git(coordinator, "symbolic-ref", REF, "refs/heads/hijacked")
    if mode == "bundle":
        bundle = coordinator.parent / "candidate.bundle"
        git(upstream, "bundle", "create", str(bundle), source)
        publish = partial(cloud.import_staged_bundle, coordinator, bundle)

    def lock_delete(cwd: Path, *args: str, git_local=cloud._git_local) -> str:
        if args[:2] == ("update-ref", "-d"):
            (cwd / ".git" / f"{args[-1]}.lock").touch()
        return git_local(cwd, *args)

    locked = mode.startswith("lock-")
    if locked:
        monkeypatch.setattr(cloud, "_git_local", lock_delete)
    temporary = "refs/dev-candidates-tmp/"
    approved = {"run": "r1", "attempt": "a1", "branch": BRANCH, "approved_base": base}
    for expected in {"lock-ok": (candidate,), "lock-error": (base,)}.get(mode, (base, candidate)):
        match = "symbolic ref" if mode == "symref" and expected == candidate else None
        error = {"lock-ok": (subprocess.CalledProcessError,), "lock-error": (ValueError,)}
        if mode == "lock-error":
            match = f"(?s)differs.*failed to delete {temporary}"
        with pytest.raises(error.get(mode, REFUSAL), match=match):
            publish(expected_candidate=expected, **approved)
        current = git(coordinator, "for-each-ref", "--format=%(objectname)", REF)
        assert current == (candidate if mode == "lock-ok" else existing)
        assert bool(git(coordinator, "for-each-ref", temporary)) == locked
        assert fetch_head.read_text() == "preserve me\n"
    if mode == "symref":
        assert git(coordinator, "symbolic-ref", REF) == "refs/heads/hijacked"
        assert not git(coordinator, "for-each-ref", "refs/heads/hijacked")


def test_staging_and_path_limits(tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    staging = tree.parents[1] / "alias/nested"
    staging.parent.symlink_to(tree / "proof", target_is_directory=True)

    def refuse(*args: object, **kwargs: object) -> None:
        pytest.fail("SSH and staging allocation must follow ancestor validation")

    monkeypatch.setattr(cloud.tempfile, "mkdtemp", refuse)
    with pytest.raises(ValueError, match="symlinked ancestors"):
        cloud.pull_remote_artifacts("cs", tree.parents[1], tree, ["proof"], staging, runner=refuse)
    with pytest.raises(ValueError, match="symlinked ancestors"):
        cloud.extract_bounded_tar_bytes(archive([]), staging)
    assert not list(staging.iterdir())
    helper = tree.parents[1] / "helper.py"
    helper.write_text(cloud.REMOTE_HELPER_SOURCE.split("\naction = None", 1)[0])
    for validate in (cloud._artifact_path, runpy.run_path(str(helper))["artifact_path"]):
        for name in ("d/" * 64 + "f.txt", ("d" * 205 + "/") * 5 + "f.txt"):
            with pytest.raises(ValueError, match="invalid relative artifact path"):
                validate(name)


def test_bounded_ssh_reply_kills_group_before_reaping_nonzero_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[tuple[str, int]] = []
    real_killpg, real_wait = os.killpg, subprocess.Popen.wait

    def spy_killpg(pgid: int, sig: int) -> None:
        events.append(("killpg", pgid))
        real_killpg(pgid, sig)

    def spy_wait(self: subprocess.Popen[bytes], timeout: float | None = None) -> int:
        events.append(("wait", self.pid))
        return real_wait(self, timeout=timeout)

    monkeypatch.setattr(os, "killpg", spy_killpg)
    monkeypatch.setattr(subprocess.Popen, "wait", spy_wait)
    script = "(exec sleep 15 >/dev/null 2>&1) & echo $!; echo boom >&2; exit 17"
    out, code, err = cloud._bounded_ssh_reply(["/bin/sh", "-c", script], "", 10_000, 3)
    assert code == 17
    assert err == b"boom\n"
    assert [name for name, _ in events] == ["killpg", "wait"]
    assert events[0][1] == events[1][1]

    desc_pid = int(out)
    for _ in range(50):
        try:
            os.kill(desc_pid, 0)
        except ProcessLookupError:
            return
        # Linux init can leave an orphaned zombie; the process may also exit mid-read.
        with suppress(FileNotFoundError, ProcessLookupError):
            if Path(f"/proc/{desc_pid}/stat").read_text().rpartition(") ")[2].startswith("Z"):
                return
        time.sleep(0.02)
    pytest.fail("SSH descendant survived cleanup")


def test_ssh_refuses_ignored_sigchld_before_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(signal, "getsignal", lambda _: signal.SIG_IGN)
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("spawned child"))
    with pytest.raises(RuntimeError, match="SIGCHLD ignored"):
        cloud._bounded_ssh_reply(["true"], "", 1, 1)


def test_ssh_does_not_signal_a_lost_leader_after_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    def lose_child(_idtype: int, pid: int, _options: int) -> None:
        os.waitpid(pid, 0)
        raise ChildProcessError

    monkeypatch.setattr(os, "waitid", lose_child)
    killpg = Mock()
    monkeypatch.setattr(os, "killpg", killpg)
    with pytest.raises(ValueError, match="wire limit") as raised:
        cloud._bounded_ssh_reply(["/bin/sh", "-c", "printf ab"], "", 1, 1)
    killpg.assert_not_called()
    assert any("lost Codespace SSH process group leader" in note for note in raised.value.__notes__)


@pytest.mark.parametrize("timed_out", [False, True])
@pytest.mark.parametrize("reap_timeout", [False, True])
def test_ssh_reap_deadline(
    monkeypatch: pytest.MonkeyPatch, timed_out: bool, reap_timeout: bool
) -> None:
    waits: list[float | None] = []
    real_wait = subprocess.Popen.wait

    def wait(child: subprocess.Popen[bytes], timeout: float | None = None) -> int:
        waits.append(timeout)
        code = real_wait(child, timeout=timeout)
        if reap_timeout:
            raise subprocess.TimeoutExpired(child.args, 5)
        return code

    monkeypatch.setattr(subprocess.Popen, "wait", wait)
    argv = ["/bin/sh", "-c", "exec sleep 5" if timed_out else "exit 0"]
    reply = partial(cloud._bounded_ssh_reply, argv, "", 1, 0 if timed_out else 1)
    if timed_out:
        with pytest.raises(subprocess.TimeoutExpired, match="after 0 seconds") as raised:
            reply()
        assert ("cleanup timeout" in str(getattr(raised.value, "__notes__", []))) == reap_timeout
    elif reap_timeout:
        with pytest.raises(RuntimeError, match="cleanup timeout"):
            reply()
    else:
        assert reply() == (b"", 0, b"")
    assert waits == [5]


@pytest.mark.parametrize("deny_signal", [True, False])
def test_ssh_group_after_pipe_eof(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, deny_signal: bool
) -> None:
    pid_file = tmp_path / "descendant.pid"
    script = 'sleep 5 >/dev/null 2>&1 & echo $! > "$1"'
    if not deny_signal:
        script += "; exec 1>&- 2>&-; exec sleep 5"
    elif sys.platform == "darwin":
        monkeypatch.setattr(os, "killpg", killpg := Mock(side_effect=PermissionError))
    else:
        pytest.skip("Darwin can deny killpg for an exited leader")
    try:
        with pytest.raises(PermissionError if deny_signal else subprocess.TimeoutExpired) as raised:
            cloud._bounded_ssh_reply(["/bin/sh", "-c", script, "ssh", str(pid_file)], "", 1, 1)
        if deny_signal:
            with pytest.raises(ChildProcessError):
                os.waitpid(killpg.call_args.args[0], os.WNOHANG)
            assert raised.type is PermissionError
        else:
            pid = int(pid_file.read_text())
            for _ in range(50):
                try:
                    os.kill(pid, 0)
                    if sys.platform == "linux" and ") Z " in Path(f"/proc/{pid}/stat").read_text():
                        return
                except (ProcessLookupError, FileNotFoundError):
                    return
                time.sleep(0.02)
            pytest.fail("SSH descendant survived the post-EOF timeout")
    finally:
        if deny_signal:
            with suppress(ProcessLookupError, FileNotFoundError):
                os.kill(int(pid_file.read_text()), signal.SIGKILL)


def test_ssh_drains_large_stdin_and_stderr() -> None:
    body = "x" * 100_000
    argv = ["/bin/sh", "-c", "head -c 100000 /dev/zero >&2 & cat; wait"]
    assert cloud._bounded_ssh_reply(argv, body, len(body), 3) == (body.encode(), 0, bytes(4096))


@pytest.mark.skipif(sys.platform != "darwin", reason="Darwin sole-leader PermissionError path")
def test_ssh_darwin_sole_exited_leader(monkeypatch: pytest.MonkeyPatch) -> None:
    killpg = Mock(side_effect=PermissionError)
    monkeypatch.setattr(os, "killpg", killpg)
    assert cloud._bounded_ssh_reply(["/bin/sh", "-c", "exit 0"], "", 1, 1) == (b"", 0, b"")
    killpg.assert_called_once()
    assert cloud._darwin_proc_listpids() is cloud._darwin_proc_listpids()
    monkeypatch.setattr(cloud, "_darwin_proc_listpids", lambda: lambda *_a: 0)
    with pytest.raises(PermissionError):
        cloud._bounded_ssh_reply(["/bin/sh", "-c", "exit 0"], "", 1, 1)


def test_fetch_cleanup_runtime_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_git(_cwd: Path, *args: str, timeout: int = 30) -> str:
        if args[:2] == ("update-ref", "-d"):
            raise RuntimeError("cleanup timeout")
        return "0" * 40 if args[0] == "rev-parse" else ""

    monkeypatch.setattr(cloud, "_git_local", fake_git)
    req = {"run": "r1", "attempt": "a1", "branch": BRANCH, "approved_base": "a" * 40}
    with pytest.raises(ValueError, match="(?s)differs.*failed to delete refs/dev-candidates-tmp/"):
        cloud.fetch_pushed_candidate(tmp_path, expected_candidate="b" * 40, **req)

import os
import runpy
import shutil
import signal
import subprocess
import sys
from functools import partial
from pathlib import Path
from time import sleep
from unittest.mock import patch

from pytest import mark, raises
from test_dev_codespace_ops import BRANCH, REF, SCRIPT, commit, git, worktree

from tools import dev_codespace as cloud

pytest_plugins, BUILDER = ("test_dev_codespace_ops",), {"role": "builder", "branch": BRANCH}
BOOT, PRUNE = cloud.bootstrap_remote_worktree, cloud.prune_remote_worktree
FRESH, REVIEW = cloud.check_remote_freshness, cloud.verify_remote_reviewer
HELPER = cloud.REMOTE_HELPER_SOURCE.split("\naction = None", 1)[0]
CASES = ("reviewer", "failing", "symlink", "timeout", "dir")
CASES += ("hook-fail", "hook-timeout", "exists", "forged")


class TestCodespaceOps:
    @mark.parametrize("case", CASES)
    def test_bootstrap_uses_approved_blob_and_rolls_back(self, remote, case):
        root, tree = map(Path, (args := remote[1])[1:3])
        name = f"{SCRIPT}/sub.sh" if case == "dir" else SCRIPT
        (root / name).parent.mkdir(parents=True)
        if case == "reviewer":
            candidate = commit(root, SCRIPT, "touch ran-bootstrap\n")
            git(root, "tag", "-am", "t", "v1", args[3])
            review = partial(BOOT, *args[:3], role=case, candidate=candidate)
            raises(ValueError, review, git(root, "rev-parse", "v1")).match("Git commit")
            review(args[3])
            assert not (tree / "ran-bootstrap").exists()
            return
        timeout, command = (1, "sleep 5\n") if case.endswith("timeout") else (120, "exit 17\n")
        if case == "symlink":
            (root / name).symlink_to("missing"), git(root, "add", SCRIPT)
            git(root, "commit", "-qm", "Symlink bootstrap")
        elif case == "exists":
            git(root, "branch", BRANCH)
        elif case.startswith("hook-"):
            (hook := root / ".git/hooks/post-checkout").write_text("#!/bin/sh\n" + command)
            hook.chmod(0o700)
        else:
            forged = 'mv "$1" "$1-m";mkdir "$1";cp "$1-m/.git" "$1/.git";echo k>"$1/k";exit 17\n'
            commit(root, name, forged if case == "forged" else command)
        build = partial(BOOT, *args[:3], git(root, "rev-parse", "HEAD"), **BUILDER, timeout=timeout)
        error = raises(ValueError, build)
        if case == "forged":
            assert type(error.value) is ValueError and (tree / "k").read_text() == "k\n"
            assert git(root, "branch", "--list", BRANCH)
            return
        error.match("regular Git blob" if case == "dir" else "^")
        assert not tree.exists() and str(tree) not in git(root, "worktree", "list", "--porcelain")
        assert bool(git(root, "branch", "--list", BRANCH)) == (case == "exists")

    def test_prune_refuses_unowned_branch_and_retries(self, remote, tmp_path):
        host, root, leaf, base = args = remote[1]
        tree, other, b2 = worktree(args, "-b", BRANCH), f"{root}/.worktrees/r2-a2", "dev/r2/a2"
        r, prune = partial(git, Path(root)), partial(PRUNE, host, root)
        br, lst, pl = partial(r, "branch", "--list"), partial(r, "worktree", "list"), "--porcelain"
        r("worktree", "add", "-b", b2, other, base)
        for branch, reason in ((b2, "does not own"), (None, "attached")):
            raises(ValueError, prune, leaf, branch=branch).match(reason)
        assert tree.exists() and br(b2)
        r("worktree", "lock", leaf), shutil.rmtree(leaf), shutil.rmtree(other)
        assert raises(ValueError, prune, leaf, branch=BRANCH).match("locked") and leaf in lst()
        assert br(BRANCH)
        r("worktree", "unlock", leaf)
        for _ in range(2):
            assert not (prune(leaf, branch=BRANCH) or leaf in lst(pl) or br(BRANCH))
        assert other in lst(pl)
        assert not (prune(other, branch=b2) or other in lst() or br(b2))
        r("branch", b2)
        assert raises(ValueError, prune, leaf, branch=b2).match("not registered") and br(b2)
        tree, shim = worktree(args, "-b", BRANCH), tmp_path / "bin/git"
        shim.write_text('#!/bin/sh\ncase " $* " in *" $FAIL "*)exit 1;;esac\n' + shim.read_text())
        for command, keep_branch in (("update-ref", True), ("worktree remove", False)):
            with patch.dict(os.environ, FAIL=command):
                raises(cloud.RemoteHelperError, prune, leaf, branch=BRANCH)
            assert leaf in lst() and bool(br(BRANCH)) is keep_branch
        assert not (prune(leaf, branch=BRANCH) or tree.exists() or leaf in lst(pl) or br(BRANCH))

    @mark.parametrize("case", ["moved", "renamed", "metadata"])
    def test_rollback_ownership_and_metadata_errors(self, remote, tmp_path, case, request):
        tree, root = worktree(args := remote[1], "-b", BRANCH), Path(args[1])
        (script := tmp_path / "helper.py").write_text(HELPER)
        helper, fd = runpy.run_path(str(script)), os.open(root, os.O_RDONLY)
        request.addfinalizer(partial(os.close, fd))
        if case != "metadata":
            move = os.rename if case == "renamed" else partial(git, root, "worktree", "move")
            move(tree, moved := root / ".worktrees/r2-a2")
            tree.mkdir(), (keep := tree / "keep.txt").write_text("keep\n")
            if case == "renamed":
                raises(ValueError, PRUNE, *args[:3], branch=BRANCH).match("missing worktree")
            rollback = helper["rollback_worktree"]
            for switch in (False,) if case == "renamed" else (False, True):
                if switch:
                    git(moved, "switch", "-qc", "dev/other/b1")
                raises(RuntimeError, rollback, tree, fd, REF, args[3], created=True)
                assert keep.read_text() == "keep\n" and git(root, "branch", "--list", BRANCH)
            return

        def fail(name, *, dir_fd):
            os.unlink(f"{name}/gitdir", dir_fd=dir_fd)
            raise PermissionError("metadata deletion failed")

        with patch.object(shutil, "rmtree", fail):
            raises(PermissionError, helper["drop_metadata"], fd, tree)

    @mark.parametrize("spoof", [".venv/fakegit", "/.git", None, "symref"])
    def test_checkout_refuses_spoofed_gitdir_or_hidden_changes(self, remote, spoof):
        _, args, docs = remote
        if spoof == "symref":
            git(worktree(args, "-b", BRANCH), "symbolic-ref", REF, "refs/heads/main")
            raises(ValueError, FRESH, *args, **BUILDER, tracked_docs=docs)
            return
        candidate = commit(tree := worktree(args, "--detach"), "review.txt", "candidate\n")
        if spoof is None:
            git(tree, "update-index", "--assume-unchanged", name := "review.txt")
            (tree / name).write_text("hidden change\n")
        else:
            checkout = Path(args[1]) if spoof.startswith("/") else tree
            (tree / ".git").write_text(f"gitdir: {checkout / spoof.lstrip('/')}\n")
        raises(ValueError, REVIEW, *args, candidate, tracked_docs=docs)

    def test_process_runner_reaps_groups_and_masks_signals(self, tmp_path, remote):
        (helper := tmp_path / "helper.py").write_text(HELPER)
        signals, marker = (signal.SIGHUP, signal.SIGTERM), tmp_path / "descendant-finished"
        before, run = list(map(signal.getsignal, signals)), runpy.run_path(str(helper))["run"]
        assert list(map(signal.getsignal, signals)) == before
        shell = f'(sleep 1; touch "{marker}") >/dev/null 2>&1 &'
        waits, real_wait = [], subprocess.Popen.wait

        def spy_wait(child, timeout=None):
            _, result = waits.append(timeout), real_wait(child, timeout=timeout)
            if len(waits) > 1:
                raise subprocess.TimeoutExpired(child.args, timeout or 0)
            return result

        with patch.object(subprocess.Popen, "wait", spy_wait):
            assert run(["/bin/sh", "-c", shell + " exit 0"], {}, 5).returncode == 0
            raises(RuntimeError, run, ["/bin/sh", "-c", "exit 0"], {}, 5).match("cleanup timeout")
        assert waits == [5, 5]
        probe = f"""{HELPER}\npopen, real_kill = subprocess.Popen, kill_group
def spawn(*a, **kw): c = popen(*a, **kw); signal.raise_signal(signal.SIGHUP); return c
def kill(pid): signal.raise_signal(signal.SIGTERM); real_kill(pid)
subprocess.Popen, kill_group = spawn, kill\nfor signum in SIGNALS: signal.signal(signum, interrupt)
try: run(["/bin/sh","-c",{shell + " exit 0"!r}],GIT_ENV,5)\nexcept HelperInterrupted:sys.exit(42)"""
        result = subprocess.run([sys.executable, "-c", probe], check=False, capture_output=True)
        assert result.returncode == 42 and result.stdout == b"", result.stderr
        root, tree = map(Path, (args := remote[1])[1:3])
        (root / SCRIPT).parent.mkdir()
        base = commit(root, SCRIPT, f"touch ready\n{shell}\nsleep 5\n")
        (tmp_path / "bin/gh").write_text(f"""#!/bin/sh\nexec 3<&0\n/bin/sh -c "exec $6" <&3 &\np=$!
while test ! -f "{tree}/ready" && kill -0 "$p" 2>/dev/null; do sleep 0.02; done
kill -TERM "$p" && printf "sent SIGTERM\\n" >&2\nwait "$p"\n""")
        error, _ = raises(ValueError, BOOT, *args[:3], base, **BUILDER, timeout=5), sleep(1.1)
        assert error.match("sent SIGTERM") and type(error.value) is ValueError
        assert not (marker.exists() or tree.exists() or git(root, "branch", "--list", BRANCH))

    def test_helper_error_disconnect_and_checkout_validation(self, monkeypatch):
        operation = partial(cloud._operation, "host", {"action": "verify_reviewer"}, 1)
        set_reply = partial(monkeypatch.setattr, cloud, "_helper_reply")
        for reply, kind, detail in (
            ((b'{"ok":false,"error":"failed"}', 1, b""), cloud.RemoteHelperError, "failed"),
            ((b'{"ok":false,"error":"bad"}', 0, b""), ValueError, "invalid helper reply"),
            ((b"", 255, b"SSH disconnected"), ValueError, "SSH disconnected"),
        ):
            set_reply(lambda *_, reply=reply: reply)
            assert type((error := raises(kind, operation)).value) is kind and error.match(detail)
        args = ("host", "/workspaces/repo", "/workspaces/repo/.worktrees/r1-a1", "a" * 40)
        set_reply(lambda *_: (b'{"ok":true,"head":"wrong"}', 0, b""))
        raises(ValueError, FRESH, *args, **BUILDER, tracked_docs={}).match("HEAD")
        raises(ValueError, REVIEW, *args, args[3], tracked_docs={}).match("HEAD")
        monkeypatch.setattr(cloud, "_operation", lambda *_: {"head": args[3]})
        for fn, kw in ((BOOT, {"time_out": 5}), (BOOT, {"tracked_docs": {}}), (FRESH, {})):
            raises(TypeError, fn, *args, **BUILDER, **kw)
        raises(ValueError, REVIEW, *args, **BUILDER, tracked_docs={})

    @mark.parametrize(
        "jump", [11, 9, 0], ids=["lock-timeout", "shared-deadline", "creation-unlock"]
    )
    def test_bootstrap_rollback_lock_and_deadline(self, remote, tmp_path, monkeypatch, jump):
        root, tree = map(Path, (args := remote[1])[1:3])
        _, base = (root / SCRIPT).parent.mkdir(), commit(root, SCRIPT, "exit 17\n")
        (tmp_path / "sitecustomize.py").write_text(f"""import fcntl as f, os, time as t
flock, clock, sleep, holder, offset = f.flock, t.monotonic, t.sleep, None, 0
def lock(fd, op):\n    global holder, offset\n    try: flock(fd, op)
    except BlockingIOError:\n        assert holder is not None; offset = {jump}
        if offset == 9: os.close(holder)\n        raise
    if op == f.LOCK_UN and holder is None:
        if {jump} == 0: holder = fd; raise OSError(5, "unlock")
        flock(holder := os.open(".", os.O_RDONLY), f.LOCK_EX)
    elif op == f.LOCK_EX | f.LOCK_NB and offset == 9: offset += 2
f.flock, t.monotonic, t.sleep = lock, lambda: clock() + offset, lambda s: sleep(min(s, .001))\n""")
        monkeypatch.setenv("PYTHONPATH", str(tmp_path))
        error = raises(ValueError, BOOT, *args[:3], base, **BUILDER)
        msg = "release remote worktree lock" if jump == 0 else "remote bootstrap rollback failed"
        assert type(error.value) is ValueError and error.match(msg)
        assert (tree.is_dir(), bool(git(root, "branch", "--list", BRANCH))) == ((jump > 0,) * 2)

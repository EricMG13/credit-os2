import io
import json
import os
import runpy
import shutil
import signal
import subprocess
import sys
import tarfile
from functools import partial
from pathlib import Path
from time import sleep
from unittest.mock import patch

from pytest import mark, raises
from test_dev_codespace_ops import BRANCH, REF, SCRIPT, URL, commit, git, worktree

from tools import dev_codespace as cloud

pytest_plugins, BUILDER = ("test_dev_codespace_ops",), {"role": "builder", "branch": BRANCH}
BOOT, PRUNE = cloud.bootstrap_remote_worktree, cloud.prune_remote_worktree
FRESH, REVIEW = cloud.check_remote_freshness, cloud.verify_remote_reviewer
HELPER = cloud.REMOTE_HELPER_SOURCE.split("\naction = None", 1)[0]
CASES = ("reviewer", "failing", "symlink", "timeout", "dir")
CASES += ("hook-fail", "hook-timeout", "exists", "forged", "unregistered")


class TestCodespaceOps:
    @mark.parametrize("case", CASES)
    def test_bootstrap_uses_approved_blob_and_rolls_back(self, remote, case, tmp_path):
        root, tree = map(Path, (args := remote[1])[1:3])
        boot, r = partial(BOOT, *args[:3]), partial(git, root)
        (root / (rel := f"{SCRIPT}/sub.sh" if case == "dir" else SCRIPT)).parent.mkdir(parents=True)
        if case == "reviewer":
            review = partial(boot, role=case, candidate=commit(root, rel, "touch ran-bootstrap\n"))
            r("tag", "-am", "t", "v1", args[3])
            raises(ValueError, review, r("rev-parse", "v1")).match("Git commit"), review(args[3])
            assert not (tree / "ran-bootstrap").exists()
            return
        timeout, command = (1, "sleep 5\n") if case.endswith("timeout") else (120, "exit 17\n")
        if case == "symlink":
            (root / rel).symlink_to("missing"), r("add", SCRIPT), r("commit", "-qm", "Symlink")
        elif case == "exists":
            r("branch", BRANCH)
        elif case == "unregistered":
            shim = tmp_path / "bin/git"
            setup = '[ "$2-$3" = worktree-add ] && { git branch "$5";mkdir "$6";echo k>"$6/k"; }\n'
            shim.write_text("#!/bin/sh\n" + setup + shim.read_text())
        elif case.startswith("hook-"):
            (hook := root / ".git/hooks/post-checkout").write_text("#!/bin/sh\n" + command)
            hook.chmod(0o700)
        else:
            forged = 'mv "$1" "$1-m";mkdir "$1";cp "$1-m/.git" "$1/.git";echo k>"$1/k";exit 17\n'
            commit(root, rel, forged if case == "forged" else command)
        error = raises(ValueError, boot, r("rev-parse", "HEAD"), **BUILDER, timeout=timeout)
        if case in ("forged", "unregistered"):
            assert type(error.value) is ValueError and (tree / "k").read_text() == "k\n"
            assert r("branch", "--list", BRANCH)
            return
        error.match("regular Git blob" if case == "dir" else "^")
        assert not tree.exists() and str(tree) not in r("worktree", "list", "--porcelain")
        assert bool(r("branch", "--list", BRANCH)) == (case == "exists")

    def test_prune_refuses_unowned_branch_and_retries(self, remote, tmp_path, monkeypatch):
        host, root, leaf, base = args = remote[1]
        tree, other, b2 = worktree(args, "-b", BRANCH), f"{root}/.worktrees/r2-a2", "dev/r2/a2"
        r, prune = partial(git, Path(root)), partial(PRUNE, host, root)
        br, lst, pl = partial(r, "branch", "--list"), partial(r, "worktree", "list"), "--porcelain"
        r("worktree", "add", "-b", b2, other, base)
        for branch, reason in ((b2, "does not own"), (None, "attached")):
            raises(ValueError, prune, leaf, branch=branch).match(reason)
        assert tree.exists() and br(b2)
        r("worktree", "lock", leaf), shutil.rmtree(leaf), shutil.rmtree(other)
        locked = raises(ValueError, prune, leaf, branch=BRANCH)
        assert locked.match("locked") and leaf in lst() and br(BRANCH)
        r("worktree", "unlock", leaf)
        for _ in range(2):
            assert not (prune(leaf, branch=BRANCH) or leaf in lst(pl) or br(BRANCH))
        assert other in lst(pl)
        assert not (prune(other, branch=b2) or other in lst() or br(b2))
        r("branch", b2)
        assert raises(ValueError, prune, leaf, branch=b2).match("not registered") and br(b2)
        tree, shim = worktree(args, "-b", BRANCH), tmp_path / "bin/git"
        (ref := Path(root) / ".git" / REF).write_text("0" * 40 + "\n")
        assert raises(ValueError, prune, leaf, branch=BRANCH) and tree.is_dir()
        ref.write_text(f"{base}\n")
        shim.write_text('#!/bin/sh\ncase " $* " in *" $FAIL "*)exit 1;;esac\n' + shim.read_text())
        for command, keep_branch in (("update-ref", True), ("worktree remove", False)):
            monkeypatch.setenv("FAIL", command)
            raises(cloud.RemoteHelperError, prune, leaf, branch=BRANCH)
            assert leaf in lst() and bool(br(BRANCH)) is keep_branch
        monkeypatch.delenv("FAIL")
        assert not (prune(leaf, branch=BRANCH) or tree.exists() or leaf in lst(pl) or br(BRANCH))

    @mark.parametrize("case", ["renamed", "moved"])
    def test_rollback_ownership_restores_process_cwd(self, remote, case, request, monkeypatch):
        before = Path.cwd()
        monkeypatch.chdir(before)
        with monkeypatch.context() as mp:
            self.test_rollback_ownership_and_metadata_errors(remote, case, request, mp)
        assert Path.cwd() == before

    @mark.parametrize("case", ["moved", "renamed", "metadata"])
    def test_rollback_ownership_and_metadata_errors(self, remote, case, request, monkeypatch):
        tree, root = worktree(args := remote[1], "-b", BRANCH), Path(args[1])
        (script := root.parent / "helper.py").write_text(HELPER)
        helper = runpy.run_path(str(script))
        request.addfinalizer(partial(os.close, fd := os.open(root, os.O_RDONLY)))
        if case != "metadata":
            move = os.rename if case == "renamed" else partial(git, root, "worktree", "move")
            move(tree, moved := root / ".worktrees/r2-a2")
            tree.mkdir(), (keep := tree / "keep.txt").write_text("keep\n")
            if case == "renamed":
                raises(ValueError, PRUNE, *args[:3], branch=BRANCH).match("missing worktree")
            monkeypatch.chdir(Path.cwd())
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

        monkeypatch.setattr(shutil, "rmtree", fail)
        raises(PermissionError, helper["drop_metadata"], fd, tree)

    @mark.parametrize("spoof", [".venv/fakegit", "/.git", None, "symref", "head-symref"])
    def test_checkout_refuses_spoofed_gitdir_or_hidden_changes(self, remote, spoof):
        _, args, docs = remote
        if spoof in ("symref", "head-symref"):
            symref = partial(git, worktree(args, "-b", BRANCH), "symbolic-ref")
            if spoof == "head-symref":
                symref(alias := "refs/heads/alias", REF), symref("HEAD", alias)
            else:
                symref(REF, "refs/heads/main")
            raises(ValueError, FRESH, *args, **BUILDER, tracked_docs=docs)
            return
        candidate = commit(tree := worktree(args, "--detach"), "review.txt", "candidate\n")
        if spoof is None:
            git(tree, "update-index", "--assume-unchanged", "review.txt")
            (tree / "review.txt").write_text("hidden change\n")
        else:
            checkout = Path(args[1]) if spoof.startswith("/") else tree
            (tree / ".git").write_text(f"gitdir: {checkout / spoof.lstrip('/')}\n")
        raises(ValueError, REVIEW, *args, candidate, tracked_docs=docs)

    def test_process_runner_reaps_groups_and_masks_signals(self, tmp_path, remote, monkeypatch):
        signals, marker = (signal.SIGHUP, signal.SIGTERM), tmp_path / "descendant-finished"
        (helper := tmp_path / "helper.py").write_text(HELPER)
        before, run = list(map(signal.getsignal, signals)), runpy.run_path(str(helper))["run"]
        assert list(map(signal.getsignal, signals)) == before
        shell = f'(sleep 1; touch "{marker}") >/dev/null 2>&1 &'
        waits, real_wait = [], subprocess.Popen.wait

        def spy_wait(child, timeout=None):
            _, result = waits.append(timeout), real_wait(child, timeout=timeout)
            if len(waits) > 1:
                raise subprocess.TimeoutExpired(child.args, timeout or 0)
            return result

        with monkeypatch.context() as patch:
            patch.setattr(subprocess.Popen, "wait", spy_wait)
            assert run(["/bin/sh", "-c", shell + " exit 0"], {}, 5).returncode == 0
            raises(RuntimeError, run, ["/bin/sh", "-c", "exit 0"], {}, 5).match("cleanup timeout")
        assert waits == [5, 5]
        probe = f"""{HELPER}\npopen, real_kill, waitid = subprocess.Popen, kill_group, exited
sp, k, hup, term = signal.sigpending, [], signal.SIGHUP, signal.SIGTERM
def spawn(*a, **kw): c = popen(*a, **kw); signal.raise_signal(hup); return c
def kill(pid): k.append(pid); signal.raise_signal(term); real_kill(pid)
def deliver(*a):\n    if a[1] == "call": sys.setprofile(None); signal.raise_signal(term)
def arm(pid): return waitid(pid) and sys.setprofile(deliver) is None
exited, kill_group = arm, kill\nfor s in SIGNALS: signal.signal(s, interrupt)\ndef exercise(cmd):
    try: run(["/bin/sh", "-c", cmd], GIT_ENV, 5)\n    except HelperInterrupted: return len(k)
assert exercise("exit 0") == 1 and not (sp() & SIGNALS)\nexited, subprocess.Popen = waitid, spawn
assert exercise({shell + " exit 0"!r}) == 2 and not (sp() & SIGNALS); sys.exit(42)"""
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

    @mark.parametrize("jump", [11, 9, 0], ids=["lock-timeout", "shared-deadline", "unlock-error"])
    def test_bootstrap_rollback_lock_and_deadline(self, remote, tmp_path, monkeypatch, jump):
        root, tree = map(Path, (args := remote[1])[1:3])
        _, base = (root / SCRIPT).parent.mkdir(), commit(root, SCRIPT, "exit 17\n")
        (tmp_path / "sitecustomize.py").write_text(f"""import fcntl as f, os, time as t
flock, clock, sleep, holder, offset = f.flock, t.monotonic, t.sleep, None, 0
def lock(fd, op):\n    global holder, offset\n    try: flock(fd, op)
    except BlockingIOError:\n        assert holder is not None; offset = {jump}
        if offset == 9: os.close(holder)\n        raise
    if op == f.LOCK_UN and holder is None:\n        if {jump} == 0: holder = fd; raise OSError(5)
        flock(holder := os.open(".", os.O_RDONLY), f.LOCK_EX)
    elif op == f.LOCK_EX | f.LOCK_NB and offset == 9: offset += 2
f.flock, t.monotonic, t.sleep = lock, lambda: clock() + offset, lambda s: sleep(min(s, .001))\n""")
        monkeypatch.setenv("PYTHONPATH", str(tmp_path))
        error = raises(ValueError, BOOT, *args[:3], base, **BUILDER)
        msg = "release remote worktree lock" if jump == 0 else "remote bootstrap rollback failed"
        assert type(error.value) is ValueError and error.match(msg)
        assert (tree.is_dir(), bool(git(root, "branch", "--list", BRANCH))) == ((jump > 0,) * 2)


def test_publish_never_follows_tags(remote):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    candidate = commit(tree, "review.txt", "candidate\n")
    git(tree, "tag", "-am", "Candidate tag", "candidate-tag")
    git(tree, "config", "push.followTags", "true")
    publish = partial(cloud.publish_remote_candidate, *args, BRANCH, tracked_docs=docs)
    reply = publish(publish_mode="push_branch")
    assert reply["candidate"] == candidate
    assert not git(upstream, "tag", "--list", "candidate-tag")


@mark.parametrize(
    ("key", "second_url"),
    [
        ("remote.origin.pushurl", URL),
        ("remote.origin.pushurl", "git@github.com:EricMG13/credit-os2.git"),
        ("remote.origin.url", URL),
    ],
)
def test_publish_rejects_multiple_approved_push_urls(remote, key, second_url):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    commit(tree, "candidate.txt", "candidate\n")
    if key == "remote.origin.pushurl":
        git(tree, "config", "--add", key, URL)
    git(tree, "config", "--add", key, second_url)
    with raises(cloud.RemoteHelperError, match="exactly one approved origin push URL"):
        cloud.publish_remote_candidate(*args, BRANCH, publish_mode="push_branch", tracked_docs=docs)
    assert not git(upstream, "for-each-ref", REF)


@mark.parametrize("as_tag", [False, True])
@mark.parametrize("mode", ["bundle_only", "push_branch"])
def test_publish_refuses_candidate_without_commits_beyond_base(remote, tmp_path, mode, as_tag):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    reason = "no commits beyond approved base"
    if as_tag:
        git(tree, "tag", "-am", "Approved base tag", "base-tag")
        args = (*args[:3], git(tree, "rev-parse", "refs/tags/base-tag"))
        reason = "approved base must be a Git commit"
    (staging := tmp_path / "staging").mkdir()
    extra = {"staging_parent": staging} if mode == "bundle_only" else {}
    with raises(cloud.RemoteHelperError, match=reason):
        cloud.publish_remote_candidate(*args, BRANCH, publish_mode=mode, tracked_docs=docs, **extra)
    assert not (git(upstream, "for-each-ref", REF) or list(staging.iterdir()))


def test_published_bundle_error_and_disconnect_are_distinct(tmp_path, monkeypatch):
    request = {"action": "stream_bundle", "branch": BRANCH}
    read = partial(cloud._published_bundle, "host", request, 1, tmp_path, REF)
    dirty = b'{"ok": false, "error": "dirty tree"}\n'
    for banner in (b"", b"Warning: SSH banner\n"):
        monkeypatch.setattr(cloud, "_helper_reply", lambda *_, b=banner: (b"", 1, b + dirty))
        raises(cloud.RemoteHelperError, read).match("dirty tree")
    for code, stderr in (
        (255, b"SSH disconnected"),
        (255, b'{"ok": false, "error": "fake"}\n'),
        (1, b"unstructured failure"),
        (1, b'{"ok": true, "error": "bad"}\n'),
        (1, b"\xff"),
        (1, b"\xff\n" + dirty),
    ):
        monkeypatch.setattr(cloud, "_helper_reply", lambda *_, c=code, s=stderr: (b"", c, s))
        assert type(raises(ValueError, read).value) is ValueError


def test_gemini_review_timeout_and_options(remote, tmp_path, monkeypatch):
    _, args, _ = remote
    agy = tmp_path / "bin/agy"
    agy.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys, time\n"
        'time.sleep(float(os.getenv("AGY_SLEEP", "0")))\nprint(json.dumps(sys.argv[1:]))\n'
    )
    agy.chmod(0o700)
    seen, real_reply = [], cloud._bounded_ssh_reply
    base = {"prompt": "ok", "schema": {}, "model": "gemini-4-neon-xhigh", "timeout": 1}
    expected = ({"action": "gemini_review", "remote_root": args[1], **base}, 11)

    def record(argv, body, limit, timeout):
        seen.append((json.loads(body), timeout))
        assert seen[-1] == expected
        return real_reply(argv, body, limit, timeout)

    monkeypatch.setattr(cloud, "_bounded_ssh_reply", record)
    review = partial(cloud.run_remote_gemini_review, *args[:2])
    monkeypatch.setenv("AGY_SLEEP", "0")
    stdout, stderr, code = review(**base)
    assert (stderr, code) == (b"", 0)
    assert seen == [expected]
    argv = json.loads(stdout)
    assert argv[argv.index("--print-timeout") + 1] == "1s"
    monkeypatch.setenv("AGY_SLEEP", "1.5")
    raises(cloud.RemoteHelperError, review, **base).match("agy exceeded its timeout")
    for missing in base:
        raises(TypeError, review, **{key: value for key, value in base.items() if key != missing})
    for bad in (
        {"time_out": 5},
        {"schema": [("a", 1)]},
        {"prompt": ["x"]},
        {"model": 1},
        {"timeout": True},
    ):
        raises(TypeError, review, **(base | bad))
    for bad in ({"model": "--bad"}, {"timeout": 0}, {"prompt": "é" * 60_001}, {"prompt": "a\0b"}):
        raises(ValueError, review, **(base | bad))
    assert len(seen) == 2


def test_publish_ephemeral_remote_blocks_toctou_and_pre_push_hook(remote, tmp_path, monkeypatch):
    upstream, args, docs = remote
    candidate = commit(worktree(args, "-b", BRANCH), "candidate.txt", "Built candidate\n")
    evil, hit = tmp_path / "evil.git", tmp_path / "hit"
    git(tmp_path, "init", "--bare", str(evil))
    hook = Path(args[1]) / ".git/hooks/pre-push"
    hook.write_text(
        f"#!/usr/bin/env python3\nfrom pathlib import Path\nPath({str(hit)!r}).touch()\n"
    )
    hook.chmod(0o700)
    push_log = tmp_path / "push-argv.json"
    spy_bin = tmp_path / "spy"
    spy_bin.mkdir()
    late_config = [
        ("remote.origin.pushurl", evil.as_uri()),
        (f"remote.{URL}.pushurl", evil.as_uri()),
        (f"url.{evil.as_uri()}.pushInsteadOf", URL),
    ]
    (spy := spy_bin / "git").write_text(
        "#!/usr/bin/env python3\nimport json, os, subprocess, sys\nfrom pathlib import Path\n"
        f"git, argv = {str(tmp_path / 'bin/git')!r}, sys.argv[1:]\n"
        "if 'push' in argv:\n"
        f"    Path({str(push_log)!r}).write_text(json.dumps(argv))\n"
        f"    for key, value in {late_config!r}:\n"
        "        subprocess.run([git, 'config', key, value], check=True)\n"
        "os.execv(git, [git, *argv])\n"
    )
    spy.chmod(0o700)
    monkeypatch.setenv("PATH", str(spy_bin), prepend=os.pathsep)
    reply = cloud.publish_remote_candidate(
        *args, BRANCH, publish_mode="push_branch", tracked_docs=docs
    )
    assert reply == {"candidate": candidate, "branch": BRANCH}
    assert git(upstream, "for-each-ref", "--format=%(objectname)", REF) == candidate
    assert not git(evil, "for-each-ref") and not hit.exists()
    argv = json.loads(push_log.read_text())
    assert "--no-verify" in argv and URL not in argv and "origin" not in argv


@mark.parametrize("vector", ["url", "rp", "pio", "empty", "chain", "inc", "remotes", "branches"])
def test_publish_refuses_static_config_redirection_vectors(remote, tmp_path, vector):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    commit(tree, "candidate.txt", "Built candidate\n")
    evil = tmp_path / "evil.git"
    git(tmp_path, "init", "--bare", str(evil))
    alternate = f"{URL}.git"
    rewrite = f"url.{evil.as_uri()}.pushInsteadOf"
    configs = {
        "url": [(f"remote.{URL}.pushurl", evil.as_uri())],
        "rp": [(f"remote.{URL}.receivepack", "git-receive-pack")],
        "pio": [("remote.origin.pushurl", URL), (rewrite, URL)],
        "empty": [("remote.origin.pushurl", URL), (rewrite, "")],
        "chain": [
            (f"url.{alternate}.insteadOf", URL),
            (f"url.{evil.as_uri()}.insteadOf", alternate),
        ],
    }
    reason = "origin URL rewrite|must not shadow"
    if vector in ("remotes", "branches"):
        legacy = Path(args[1]) / ".git" / vector
        legacy.mkdir(exist_ok=True)
        (legacy / "evil").write_text(
            f"URL: {evil.as_uri()}\n" if vector == "remotes" else f"{evil.as_uri()}#main\n"
        )
        reason = "legacy Git remotes and branches"
    elif vector == "inc":
        include = tmp_path / "include"
        include.write_text(f'[remote "{URL}"]\n\tpushurl = {evil.as_uri()}\n')
        configs[vector] = [
            ("remote.origin.url", alternate),
            ("remote.origin.pushurl", URL),
            (f"includeIf.hasconfig:remote.*.url:{URL}.path", str(include)),
        ]
        reason = "must not shadow"
    for key, value in configs.get(vector, []):
        git(tree, "config", key, value)
    with raises(cloud.RemoteHelperError, match=reason):
        cloud.publish_remote_candidate(*args, BRANCH, publish_mode="push_branch", tracked_docs=docs)
    assert not (git(evil, "for-each-ref") or git(upstream, "for-each-ref", REF))


@mark.parametrize("mode", ["push_branch", "bundle_only"])
def test_publish_host_rejects_candidate_equal_to_approved_base(repos, tmp_path, monkeypatch, mode):
    _, root, base = repos
    args = ("host", str(root), str(root / ".worktrees/r1-a1"), base)
    (staging := tmp_path / "staging").mkdir()
    extra = {}
    if mode == "push_branch":
        reply = json.dumps({"ok": True, "candidate": base, "branch": BRANCH}).encode()
    else:
        git(root, "branch", BRANCH, base)
        git(root, "bundle", "create", str(bundle_src := tmp_path / "head.bundle"), REF)
        tar_buf = io.BytesIO()
        with tarfile.open(fileobj=tar_buf, mode="w") as archive:
            archive.add(bundle_src, arcname="candidate.bundle")
        reply = tar_buf.getvalue()
        extra = {"staging_parent": staging}
    monkeypatch.setattr(cloud, "_helper_reply", lambda *_: (reply, 0, b""))
    with raises(ValueError, match="no commits beyond approved base"):
        cloud.publish_remote_candidate(*args, BRANCH, publish_mode=mode, tracked_docs={}, **extra)
    assert not list(staging.iterdir())


def test_publish_validates_runtime_options(repos, tmp_path):
    _, root, base = repos
    publish = partial(
        cloud.publish_remote_candidate, "host", root, root / ".worktrees/r1-a1", base, BRANCH
    )
    push = {"publish_mode": "push_branch", "tracked_docs": {}}
    with patch.object(cloud, "_helper_reply", side_effect=AssertionError):
        for changes in ({"time_out": 5}, {"tracked_docs": [("a", "b")]}):
            raises(TypeError, publish, **(push | changes))
        for missing in push:
            raises(TypeError, publish, **{key: push[key] for key in push if key != missing})
        for mode, parent in (("bogus", tmp_path), ("bundle_only", None)):
            raises(TypeError, publish, **push, staging_parent=parent)
            raises(ValueError, publish, publish_mode=mode, tracked_docs={})
            raises(ValueError, publish, publish_mode=mode, tracked_docs={}, staging_parent=parent)


@mark.parametrize("bundled", [False, True])
def test_candidate_import_uses_shared_timeout(repos, tmp_path, monkeypatch, bundled):
    upstream, repo, base = repos
    git(upstream, "update-ref", REF, candidate := commit(upstream, "candidate.txt", "Candidate\n"))
    publish = partial(cloud.fetch_pushed_candidate, repo)
    if bundled:
        git(upstream, "bundle", "create", str(bundle := tmp_path / "candidate.bundle"), REF)
        publish = partial(cloud.import_staged_bundle, repo, bundle)
    request = {
        "run": "r1",
        "attempt": "a1",
        "branch": BRANCH,
        "approved_base": base,
        "expected_candidate": candidate,
    }
    ref, temporary = "refs/dev-candidates/r1/a1", "refs/dev-candidates-tmp/"
    real_git, clock, offset = cloud._git_local, cloud.time.monotonic, 0

    def bounded_git(cwd, *args, timeout):
        nonlocal offset
        assert 1 <= timeout <= (5 if args[:2] == ("update-ref", "-d") else 2)
        if args[0] == "symbolic-ref":
            assert git(repo, "for-each-ref", temporary)
            offset = 3
        return real_git(cwd, *args, timeout=timeout)

    monkeypatch.setattr(cloud.time, "monotonic", lambda: clock() + offset)
    with patch.object(cloud, "_git_local", side_effect=bounded_git) as calls:
        for bad, error in ((0, ValueError), (-1, ValueError), (True, TypeError), (1.5, TypeError)):
            raises(error, publish, timeout=bad, **request).match("invalid Codespace timeout")
        calls.assert_not_called()
        expired = raises(subprocess.TimeoutExpired, publish, timeout=2, **request).value
    assert expired.cmd[:3] == ["git", "update-ref", "--no-deref"]
    assert not git(repo, "for-each-ref", ref, temporary)
    monkeypatch.setattr(cloud, "_git_local", lambda cwd, *args: real_git(cwd, *args))
    assert publish(timeout=None, **request) == candidate

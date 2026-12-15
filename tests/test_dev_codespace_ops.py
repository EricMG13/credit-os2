"""S2b-1 answer key using a local SSH boundary and disposable Git repositories."""

import hashlib
import json
import os
import shlex
import shutil
from pathlib import Path

import pytest
from test_dev_codespace import BRANCH, DOC, HOST, URL, commit, git
from test_dev_codespace import repos as seed_repos

from tools import dev_codespace as cloud

repos = seed_repos
REF = f"refs/heads/{BRANCH}"
SCRIPT = ".devcontainer/bootstrap-worktree.sh"
PROMPT = "$(id); `id` $HOME 'single' \"double\"\nsecond line"


@pytest.fixture
def remote(repos, tmp_path, monkeypatch):
    upstream, root, base = repos
    git(root, "remote", "set-url", "origin", URL)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    monkeypatch.setenv("PATH", str(bin_dir), prepend=os.pathsep)
    rewrite = shlex.quote(f"url.{upstream.as_uri()}.insteadOf={URL}")
    actual_git = shlex.quote(shutil.which("git"))
    (bin_dir / "git").write_text(
        '#!/bin/sh\nfor arg do case "$arg" in\n'
        f'ls-remote) exec {actual_git} -c {rewrite} "$@";;\n'
        'push) case " $* " in *" --atomic "*) ;; *) exit 96;; esac\n'
        f'  case " $* " in *" --force-with-lease={REF}: "*) ;; *) exit 96;; esac\n'
        f'  exec {actual_git} -c {rewrite} "$@";; esac; done\nexec {actual_git} "$@"\n'
    )
    (bin_dir / "gh").write_text(
        "#!/bin/sh\n"
        f'test "$#" -eq 6 && test "$1 $2 $3 $4 $5" = "codespace ssh -c {HOST} --" || exit 97\n'
        f'test "$6" = {shlex.quote(cloud.REMOTE_HELPER_CMD)} || exit 98\n'
        'exec /bin/sh -c "$6"\n'
    )
    for executable in bin_dir.iterdir():
        executable.chmod(0o700)
    docs = {DOC: hashlib.sha256((root / DOC).read_bytes()).hexdigest()}
    return upstream, (HOST, str(root), str(root / ".worktrees/r1-a1"), base), docs


def worktree(args, *checkout):
    _, root, tree, base = args
    git(Path(root), "worktree", "add", *checkout, tree, base)
    return Path(tree)


@pytest.mark.parametrize("kind", ["builder", "reviewer", "symlink"])
def test_bootstrap_creates_expected_checkout_or_refuses_symlink(remote, kind):
    upstream, args, _ = remote
    root, tree, base = Path(args[1]), Path(args[2]), args[3]
    call = cloud.bootstrap_remote_worktree
    role = "reviewer" if kind == "reviewer" else "builder"
    if role == "builder":
        script = upstream / SCRIPT
        script.parent.mkdir()
        if kind == "symlink":
            script.symlink_to(f"../{DOC}")
            git(upstream, "add", SCRIPT)
            git(upstream, "commit", "-qm", "Symlink fixture")
            base = git(upstream, "rev-parse", "HEAD")
        else:
            base = commit(upstream, SCRIPT, 'printf "%s\\n" "$1" > bootstrap.txt\n')
        git(root, "fetch", str(upstream), "refs/heads/main:refs/remotes/origin/main")
    if kind == "symlink":
        with pytest.raises(ValueError):
            call(*args[:3], base, role=role, branch=BRANCH)
        return
    head = base if role == "builder" else commit(root, "review.txt", "Review candidate\n")
    options = {"branch": BRANCH} if role == "builder" else {"candidate": head}
    assert isinstance(call(*args[:3], base, role=role, **options), dict)
    assert git(tree, "rev-parse", "HEAD") == head
    assert git(tree, "branch", "--show-current") == (BRANCH if role == "builder" else "")
    if role == "builder":
        assert (tree / "bootstrap.txt").read_text() == f"{tree}\n"
    with pytest.raises(ValueError):
        call(*args[:3], base, role=role, **options)


@pytest.mark.parametrize("drift", ["upstream", "untracked", "head"])
def test_freshness_refuses_drift(remote, drift):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    call = cloud.check_remote_freshness
    options = {"role": "builder", "branch": BRANCH, "tracked_docs": docs}
    assert isinstance(call(*args, **options), dict)
    if drift == "upstream":
        assert commit(upstream, "advanced.txt", "Upstream advanced\n") != args[3]
        assert git(tree, "rev-parse", "origin/main") == args[3]
    elif drift == "untracked":
        (tree / "untracked.txt").touch()
    else:
        commit(tree, "advanced.txt", "Builder advanced early\n")
    with pytest.raises(ValueError):
        call(*args, **options)


@pytest.mark.parametrize("drift", ["attached", "unrelated", "document"])
def test_reviewer_verification_refuses_drift(remote, drift):
    _, args, docs = remote
    tree = worktree(args, "--detach")
    candidate = commit(tree, "review.txt", "Candidate under review\n")
    call = cloud.verify_remote_reviewer
    assert isinstance(call(*args, candidate, tracked_docs=docs), dict)
    if drift == "attached":
        git(tree, "switch", "-qc", "attached")
    elif drift == "unrelated":
        candidate = git(tree, "commit-tree", "HEAD^{tree}", "-m", "Unrelated root")
        git(tree, "switch", "--detach", candidate)
    else:
        git(tree, "update-index", "--assume-unchanged", DOC)
        (tree / DOC).write_text("Hidden alteration\n")
        assert git(tree, "status", "--porcelain", "--untracked-files=all") == ""
    with pytest.raises(ValueError):
        call(*args, candidate, tracked_docs=docs)


@pytest.mark.parametrize("existing", ["absent", "different", "same", "extra-push-url"])
def test_push_only_publishes_by_creating_branch(remote, existing):
    upstream, args, docs = remote
    tree = worktree(args, "-b", BRANCH)
    candidate = commit(tree, "candidate.txt", "Built candidate\n")
    call = cloud.publish_remote_candidate
    options = {"publish_mode": "push_branch", "tracked_docs": docs}
    old = {"same": candidate, "different": args[3]}.get(existing, "")
    if existing == "same":
        git(upstream, "fetch", str(tree), REF)
    if old:
        git(upstream, "update-ref", REF, old)
    if existing == "extra-push-url":
        git(tree, "config", "--add", "remote.origin.pushurl", URL)
        git(tree, "config", "--add", "remote.origin.pushurl", "https://github.com/other/repo")
    if existing == "absent":
        assert call(*args, BRANCH, **options) == {"candidate": candidate, "branch": BRANCH}
    else:
        with pytest.raises(ValueError):
            call(*args, BRANCH, **options)
    assert git(upstream, "for-each-ref", "--format=%(objectname)", REF) == (
        candidate if existing == "absent" else old
    )


def test_bundle_publication_stages_only_a_real_candidate_bundle(remote, tmp_path):
    upstream, args, docs = remote
    candidate = commit(worktree(args, "-b", BRANCH), "candidate.txt", "Built candidate\n")
    call = cloud.publish_remote_candidate
    options = {"publish_mode": "bundle_only", "tracked_docs": docs}
    with pytest.raises(ValueError):
        call(*args, BRANCH, **options)
    result = call(*args, BRANCH, staging_parent=tmp_path, **options)
    bundle = result["bundle"]
    assert result == {"candidate": candidate, "branch": BRANCH, "bundle": bundle}
    assert isinstance(bundle, Path) and bundle.parent.parent == tmp_path.resolve()
    assert {path.name for path in bundle.parent.iterdir()} == {"candidate.bundle"}
    assert args[3] in git(upstream, "bundle", "verify", str(bundle))
    assert git(upstream, "bundle", "list-heads", str(bundle)) == f"{candidate} {REF}"


def test_prune_propagates_git_failure_then_removes_worktree_and_branch(remote):
    _, args, _ = remote
    tree = worktree(args, "-b", BRANCH)
    root = Path(args[1])
    git(root, "worktree", "lock", str(tree))
    call = cloud.prune_remote_worktree
    with pytest.raises(ValueError):
        call(*args[:3], branch=BRANCH)
    assert tree.is_dir()
    git(root, "worktree", "unlock", str(tree))
    assert call(*args[:3], branch=BRANCH) is None
    assert not tree.exists() and str(tree) not in git(root, "worktree", "list", "--porcelain")
    assert git(root, "branch", "--list", BRANCH) == ""


@pytest.mark.parametrize("action", ["usage", "review"])
def test_gemini_executes_literal_arguments_in_isolated_directory(remote, tmp_path, action):
    upstream, args, _ = remote
    agy = tmp_path / "bin/agy"
    agy.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\nfrom pathlib import Path\n"
        "argv = sys.argv[1:]\n"
        "if '-p' in argv:\n    i = argv.index('--json-schema') + 1\n"
        "    argv[i] = json.loads(Path(argv[i]).read_text())\n"
        "print(json.dumps(dict(argv=argv, cwd=os.getcwd(), xloop=os.getenv('XLOOP_CHILD'), "
        "git=sorted(k for k in os.environ if k.startswith('GIT_')))))\n"
        "if '-p' in argv:\n    print('review exit', file=sys.stderr)\n    sys.exit(7)\n"
    )
    agy.chmod(0o700)
    if action == "usage":
        reply = cloud.run_remote_gemini_usage(*args[:2])
        assert reply["argv"] == ["usage", "--json"]
    else:
        schema, model = {"type": "object"}, "gemini-4-neon-xhigh"
        stdout, stderr, code = cloud.run_remote_gemini_review(
            *args[:2], prompt=PROMPT, schema=schema, model=model, timeout=20
        )
        assert (stderr, code) == (b"review exit\n", 7)
        reply = json.loads(stdout)
        expected = ["-p", PROMPT, "--output-format", "json", "--json-schema", schema]
        expected.extend(f"--mode plan --sandbox --print-timeout 20s --model {model}".split())
        assert reply["argv"] == expected
    assert reply["xloop"] == "1" and reply["git"] == []
    assert all(not Path(reply["cwd"]).is_relative_to(root) for root in (upstream, args[1]))

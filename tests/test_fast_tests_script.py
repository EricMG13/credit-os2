"""``tools/fast_tests.sh`` runs every shard of the fast tests, or the one the caller names."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent

# Stands in for uv: records which shard it was asked to run and whether it started with SIGINT
# ignored, and fails the one named in FAIL. With HANG set it records its pid and stays up.
FAKE_UV = """#!/bin/sh
[ "$1" = sync ] && exit 0
if [ -n "${ARGS:-}" ]; then
  for arg in "$@"; do echo "$arg"; done >> "$ARGS"
fi
echo "$PYTEST_SHARD_INDEX/$PYTEST_SHARD_TOTAL" >> "$SEEN"
"$PYTHON" -c 'import signal; print(signal.getsignal(signal.SIGINT) == signal.SIG_IGN)' >> "$IGNORED"
if [ -n "$HANG" ]; then
  echo $$ >> "$PIDS"
  exec sleep 30
fi
[ "$PYTEST_SHARD_INDEX" != "$FAIL" ] || exit 5
"""


def prepare(tmp_path, extra_env, known_failures=""):
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "tests").mkdir()
    shutil.copy(ROOT / "tools" / "fast_tests.sh", repo / "tools")
    (repo / "tests" / "known-failures.txt").write_text(known_failures)
    script_tmp = tmp_path / "script-tmp"
    script_tmp.mkdir()
    fake = tmp_path / "bin" / "uv"
    fake.parent.mkdir()
    fake.write_text(FAKE_UV)
    fake.chmod(0o755)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    git += ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "fixture"]):
        subprocess.run([*git, *args], cwd=repo, check=True)
    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
    # The caller's shard settings must not choose the script's mode here.
    for name in ("PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL", "FAST_TESTS_SHARDS"):
        env.pop(name, None)
    env |= {
        "SEEN": str(tmp_path / "seen"),
        "IGNORED": str(tmp_path / "ignored"),
        "PIDS": str(tmp_path / "pids"),
        "PYTHON": sys.executable,
        "HANG": "",
        "TMPDIR": str(script_tmp),
        **extra_env,
    }
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    return repo, env, head


def run_script(tmp_path, extra_env):
    repo, env, head = prepare(tmp_path, extra_env)
    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, sorted((tmp_path / "seen").read_text().split()), head


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 1)])
def test_every_shard_runs_and_any_failure_fails_the_run(tmp_path, fail, code):
    result, seen, _ = run_script(tmp_path, {"FAST_TESTS_SHARDS": "3", "FAIL": fail})

    assert result.returncode == code, result.stdout + result.stderr
    assert seen == ["0/3", "1/3", "2/3"]
    assert ("fast_tests: passed at" in result.stdout) == (code == 0)


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 5)])
def test_a_caller_named_shard_runs_alone_and_returns_its_status(tmp_path, fail, code):
    env = {"PYTEST_SHARD_INDEX": "1", "PYTEST_SHARD_TOTAL": "3", "FAIL": fail}
    result, seen, head = run_script(tmp_path, env)

    assert result.returncode == code, result.stdout + result.stderr
    assert seen == ["1/3"]
    passed = f"fast_tests: passed at {head} (shard 1 of 3)"
    assert (passed in result.stdout.splitlines()) == (code == 0)


@pytest.mark.parametrize(
    ("env", "shards"),
    [({"FAST_TESTS_SHARDS": "3"}, 3), ({"PYTEST_SHARD_INDEX": "1", "PYTEST_SHARD_TOTAL": "3"}, 1)],
)
def test_no_shard_starts_with_sigint_ignored(tmp_path, env, shards):
    # A handled signal is reset to default in a child, whatever this run of pytest inherited.
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        result, _, _ = run_script(tmp_path, env)
    finally:
        signal.signal(signal.SIGINT, previous)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "ignored").read_text().split() == ["False"] * shards


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("stop", [signal.SIGINT, signal.SIGTERM])
def test_stopping_the_script_stops_every_shard(tmp_path, stop):
    repo, env, _ = prepare(tmp_path, {"FAST_TESTS_SHARDS": "3", "HANG": "1"})
    record = tmp_path / "pids"
    pids: list[int] = []
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        script = subprocess.Popen(["bash", "tools/fast_tests.sh"], cwd=repo, env=env)
    finally:
        signal.signal(signal.SIGINT, previous)
    try:
        deadline = time.monotonic() + 20
        while len(pids) < 3 and script.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
            pids = [int(pid) for pid in record.read_text().split()] if record.exists() else []
        assert len(pids) == 3, "not every shard started"
        script.send_signal(stop)
        assert script.wait(timeout=10) == 128 + stop
        deadline = time.monotonic() + 10
        while any(map(_alive, pids)) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not [pid for pid in pids if _alive(pid)], "a shard survived the stop"
        assert list((tmp_path / "script-tmp").iterdir()) == []
    finally:
        if script.poll() is None:
            script.kill()
            script.wait(timeout=10)
        for pid in filter(_alive, pids):
            os.kill(pid, signal.SIGKILL)


@pytest.mark.parametrize(
    "extra_env",
    [
        {"FAST_TESTS_SHARDS": "0"},
        {"FAST_TESTS_SHARDS": "-1"},
        {"FAST_TESTS_SHARDS": "abc"},
        {"FAST_TESTS_SHARDS": "a[0]"},
        {"PYTEST_SHARD_INDEX": "3", "PYTEST_SHARD_TOTAL": "3"},
        {"PYTEST_SHARD_INDEX": "-1", "PYTEST_SHARD_TOTAL": "3"},
        {"PYTEST_SHARD_INDEX": "abc", "PYTEST_SHARD_TOTAL": "3"},
        {"PYTEST_SHARD_INDEX": "0", "PYTEST_SHARD_TOTAL": "0"},
        {"PYTEST_SHARD_INDEX": "0", "PYTEST_SHARD_TOTAL": "abc"},
    ],
)
def test_invalid_shard_counts_and_indices_fail_without_running_tests(tmp_path, extra_env):
    repo, env, _ = prepare(tmp_path, extra_env)
    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode != 0
    assert not (tmp_path / "seen").exists()


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 1)])
def test_multi_shard_cleans_up_temp_logs(tmp_path, fail, code):
    result, _, _ = run_script(tmp_path, {"FAST_TESTS_SHARDS": "3", "FAIL": fail})

    assert result.returncode == code, result.stdout + result.stderr
    assert list((tmp_path / "script-tmp").iterdir()) == []


def test_known_failures_strips_comments_and_posix_whitespace(tmp_path):
    known = "# header\n   # indented\n   \t  \ntests/test_a.py::test_b[1] # flaky\n"
    args_file = tmp_path / "args"
    repo, env, _ = prepare(
        tmp_path,
        {"PYTEST_SHARD_INDEX": "0", "PYTEST_SHARD_TOTAL": "1", "ARGS": str(args_file)},
        known_failures=known,
    )
    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    deselects = [a for a in args_file.read_text().splitlines() if a.startswith("--deselect=")]
    assert deselects == ["--deselect=tests/test_a.py::test_b[1]"]


def test_untracked_python_file_is_rejected(tmp_path):
    repo, env, _ = prepare(tmp_path, {"FAST_TESTS_SHARDS": "1"})
    (repo / "tests" / "test_untracked.py").write_text("def test_x():\n    pass\n")
    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "commit or discard changes first" in result.stderr
    assert not (tmp_path / "seen").exists()


def test_fast_tests_workflow_runs_trusted_inline_pytest_with_concurrency():
    workflow = (ROOT / ".github" / "workflows" / "fast-tests.yml").read_text(encoding="utf-8")

    assert "fast_tests.sh" not in workflow
    assert "concurrency:" in workflow
    assert "group: ${{ github.workflow }}-${{ inputs.sha }}" in workflow
    assert "cancel-in-progress: true" in workflow
    assert 'CI: "true"' in workflow
    assert "PYTEST_SHARD_INDEX: ${{ matrix.shard }}" in workflow
    assert "PYTEST_SHARD_TOTAL: 10" in workflow
    assert '-o addopts="-ra --strict-markers"' in workflow
    assert '-m "not live and not browser and not slow"' in workflow
    assert "[[:space:]]" in workflow
    assert r"\s" not in workflow
    assert "tests proof/test_launcher.py" in workflow


def test_fast_tests_workflow_replaces_only_original_shard_one() -> None:
    text = (ROOT / ".github" / "workflows" / "fast-tests.yml").read_text(encoding="utf-8")
    shard = yaml.safe_load(text)["jobs"]["shard"]
    assert shard["timeout-minutes"] == 30
    assert shard["strategy"]["fail-fast"] is False

    matrix = shard["strategy"]["matrix"]
    assert set(matrix) == {"shard", "include"}
    default_total = shard["env"]["PYTEST_SHARD_TOTAL"]
    ordinary = [(index, default_total) for index in matrix["shard"]]
    assert ordinary == [(index, 10) for index in (0, 2, 3, 4, 5, 6, 7, 8, 9)]
    replacements = [(row["shard"], row["total"]) for row in matrix["include"]]
    assert replacements == [(1, 40), (11, 40), (21, 40), (31, 120), (71, 120), (111, 120)]
    pytest_env = shard["steps"][-1]["env"]
    assert pytest_env["PYTEST_SHARD_INDEX"] == "${{ matrix.shard }}"
    assert pytest_env["PYTEST_SHARD_TOTAL"] == "${{ matrix.total || env.PYTEST_SHARD_TOTAL }}"

    partitions = ordinary + replacements
    assert all(type(value) is int for partition in partitions for value in partition)
    # Every shard total divides 120, so these residues cover every CRC32 outcome.
    for residue in range(120):
        assert sum(residue % total == index for index, total in partitions) == 1, residue
        in_replacements = any(residue % total == index for index, total in replacements)
        assert in_replacements == (residue % 10 == 1), residue


def test_fast_tests_workflow_gates_shards_on_ubuntu_preflight() -> None:
    text = (ROOT / ".github" / "workflows" / "fast-tests.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)

    assert workflow["permissions"] == {"contents": "read"}
    jobs = workflow["jobs"]
    preflight = jobs["preflight"]
    shard = jobs["shard"]
    aggregator = jobs["fast-tests"]

    assert preflight["runs-on"] == "ubuntu-latest"
    assert preflight["permissions"] == {"contents": "read", "pull-requests": "read"}
    assert "preflight" in shard["needs"]
    assert "permissions" not in shard
    assert aggregator["runs-on"] == "ubuntu-latest"
    assert "preflight" in aggregator["needs"]
    assert "shard" in aggregator["needs"]
    assert "permissions" not in aggregator

    gate_step = aggregator["steps"][-1]
    assert gate_step["env"]["PREFLIGHT"] == "${{ needs.preflight.result }}"
    assert '[[ "$PREFLIGHT" == "success" && "$SHARDS" == "success" ]]' in gate_step["run"]


_FAKE_GIT_PREFLIGHT = """#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "-C" ]]; then
  shift 2
fi
case "${1:-}" in
  ls-remote)
    if [[ "${FAKE_LS_REMOTE_MATCH:-0}" == "1" ]]; then
      printf '%s\\trefs/heads/main\\n' "$TARGET_SHA"
    fi
    awk -v n="${FAKE_LS_REMOTE_COUNT:-1}" '
      BEGIN {
        p = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        for (i = 1; i <= n; i++) printf "%s%08x\\trefs/heads/b%d\\n", p, i, i
      }
    '
    ;;
  init)
    exit 0
    ;;
  fetch)
    if [[ -n "${FAKE_FETCH_ARGS:-}" ]]; then
      printf '%s\\n' "$@" > "$FAKE_FETCH_ARGS"
    fi
    exit 0
    ;;
  rev-list)
    if [[ "${FAKE_REV_LIST_MATCH:-0}" == "1" ]]; then
      printf '%s\\n' "$TARGET_SHA"
    fi
    awk -v n="${FAKE_REV_LIST_COUNT:-1}" '
      BEGIN {
        p = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
        for (i = 1; i <= n; i++) printf "%s%08x\\n", p, i
      }
    '
    ;;
  *)
    echo "unexpected git invocation: $*" >&2
    exit 99
    ;;
esac
"""


_FAKE_GH_PREFLIGHT = """#!/usr/bin/env bash
set -euo pipefail
[[ -z "${FAKE_GH_ARGS:-}" ]] || printf '%s\\n' "$@" > "$FAKE_GH_ARGS"
if [[ -n "${FAKE_GH_PR_JSON:-}" ]]; then
  jq_expr=""
  while [[ $# -gt 0 ]]; do
    if [[ "$1" == "--jq" && $# -ge 2 ]]; then
      jq_expr="$2"; shift 2
    else
      shift
    fi
  done
  exec "$PYTHON_BIN" -c "$FAKE_GH_FILTER" "$jq_expr" "$FAKE_GH_PR_JSON"
fi
printf '%s' "${FAKE_GH_PRS:-}"
"""

_FAKE_GH_FILTER = """
import json, os, sys
expr, raw = sys.argv[1], sys.argv[2]
repo = os.environ["GITHUB_REPOSITORY"]
assert expr.strip() == f'.[] | select(.head.repo.full_name == "{repo}") | .number', expr
for pr in json.loads(raw):
    hr = (pr.get("head") or {}).get("repo")
    if isinstance(hr, dict) and hr.get("full_name") == repo:
        print(pr["number"])
"""


def _run_preflight(tmp_path: Path, extra_env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    text = (ROOT / ".github" / "workflows" / "fast-tests.yml").read_text(encoding="utf-8")
    preflight_run = yaml.safe_load(text)["jobs"]["preflight"]["steps"][0]["run"]
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_git = fake_bin / "git"
    fake_git.write_text(_FAKE_GIT_PREFLIGHT, encoding="utf-8")
    fake_git.chmod(0o755)
    fake_gh = fake_bin / "gh"
    fake_gh.write_text(_FAKE_GH_PREFLIGHT, encoding="utf-8")
    fake_gh.chmod(0o755)
    script_tmp = tmp_path / "tmp"
    script_tmp.mkdir()
    target_sha = "c" * 40
    env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "SHA": target_sha,
        "TARGET_SHA": target_sha,
        "GH_TOKEN": "fake-token",
        "GITHUB_REPOSITORY": "owner/repo",
        "PYTHON_BIN": sys.executable,
        "TMPDIR": str(script_tmp),
        **extra_env,
    }
    return subprocess.run(
        ["bash", "-c", preflight_run],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )


@pytest.mark.parametrize(
    ("extra_env", "expected_rc", "expected_msg"),
    [
        (
            {"FAKE_LS_REMOTE_MATCH": "1", "FAKE_LS_REMOTE_COUNT": "2500"},
            0,
            "same-repo branch head",
        ),
        (
            {
                "FAKE_LS_REMOTE_MATCH": "0",
                "FAKE_LS_REMOTE_COUNT": "1",
                "FAKE_GH_PRS": "",
                "FAKE_REV_LIST_MATCH": "1",
                "FAKE_REV_LIST_COUNT": "2500",
            },
            0,
            "reachable from same-repo",
        ),
        (
            {
                "FAKE_LS_REMOTE_MATCH": "0",
                "FAKE_LS_REMOTE_COUNT": "1",
                "FAKE_GH_PRS": "12\n34\n",
                "FAKE_REV_LIST_MATCH": "0",
                "FAKE_REV_LIST_COUNT": "2500",
            },
            1,
            "Refusing SHA",
        ),
    ],
    ids=("head-large-stream", "reachable-large-stream", "unreachable-large-stream"),
)
def test_fast_tests_preflight_handles_large_git_streams_without_sigpipe(
    tmp_path: Path, extra_env: dict[str, str], expected_rc: int, expected_msg: str
) -> None:
    result = _run_preflight(tmp_path, extra_env)
    assert result.returncode == expected_rc, result.stdout + result.stderr
    assert expected_msg in (result.stdout + result.stderr)


def test_fast_tests_preflight_filters_same_repo_prs_and_builds_refspecs(tmp_path: Path) -> None:
    gh_args_file = tmp_path / "gh_args.txt"
    fetch_args_file = tmp_path / "fetch_args.txt"
    prs = [
        {"number": 12, "head": {"repo": {"full_name": "owner/repo"}}},
        {"number": 34, "head": {"repo": {"full_name": "fork/repo"}}},
        {"number": 56, "head": {"repo": None}},
        {"number": 78, "head": {"repo": {"full_name": "owner/repo"}}},
    ]
    result = _run_preflight(
        tmp_path,
        {
            "FAKE_LS_REMOTE_MATCH": "0",
            "FAKE_REV_LIST_MATCH": "1",
            "FAKE_GH_PR_JSON": json.dumps(prs),
            "FAKE_GH_FILTER": _FAKE_GH_FILTER,
            "FAKE_GH_ARGS": str(gh_args_file),
            "FAKE_FETCH_ARGS": str(fetch_args_file),
        },
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "reachable from same-repo" in (result.stdout + result.stderr)
    gh_args = gh_args_file.read_text(encoding="utf-8").splitlines()
    assert gh_args == [
        "api",
        "--paginate",
        "repos/owner/repo/pulls?state=open&per_page=100",
        "--jq",
        '.[] | select(.head.repo.full_name == "owner/repo") | .number',
    ]
    fetch_args = fetch_args_file.read_text(encoding="utf-8").splitlines()
    assert "+refs/heads/*:refs/remotes/origin/heads/*" in fetch_args
    assert "+refs/pull/12/head:refs/remotes/origin/pr/12" in fetch_args
    assert "+refs/pull/78/head:refs/remotes/origin/pr/78" in fetch_args
    assert not any("pull/34" in arg or "pull/56" in arg for arg in fetch_args)

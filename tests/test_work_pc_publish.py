"""Publisher-specific checks alongside the frozen end-to-end Git probes."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import work_pc_publish as publisher

REPO = "EricMG13/credit-os2"
COMMIT = "a" * 40
OFF_CHAIN = "f" * 40
WORKFLOW = ".github/workflows/work-pc-pack.yml"
REF = "refs/heads/work-pc-packs"
MANIFEST = "docs/work-pc/manifest.json"
BOT = ["github-actions[bot]", "41898282+github-actions[bot]@users.noreply.github.com"]
TOOL = Path(publisher.__file__).resolve()


def state(commit: str, *, start: bool = False) -> dict[str, str | bool]:
    return {"commit": commit, "start": start}


@pytest.mark.parametrize(
    "invalid",
    [
        '{"base": null, "next": {"commit": "' + COMMIT + '", "start": false, "start": true}}',
        json.dumps({"base": None, "next": state(COMMIT, start=True), "extra": 0}),
        json.dumps({"base": None, "next": state(COMMIT.upper(), start=True)}),
        json.dumps({"base": None, "next": state(COMMIT)}),
        '{"base": null, "next": ' + "9" * 4500 + "}",
    ],
    ids=["duplicate", "extra-key", "uppercase-sha", "null-base-without-start", "oversized-int"],
)
def test_tip_record_rejects_invalid_schema(invalid: str) -> None:
    assert publisher.parse_record(invalid.encode()) is None


def artifact(
    identifier: int, run_id: int, *, sha: str = COMMIT, repo_id: int = 91, expired: bool = False
) -> dict[str, object]:
    return {
        "id": identifier,
        "name": "work-pc-pack-tip",
        "expired": expired,
        "created_at": f"2026-12-01T00:00:{identifier:02}Z",
        "workflow_run": {
            "id": run_id,
            "repository_id": 91,
            "head_repository_id": repo_id,
            "head_branch": "main",
            "head_sha": sha,
        },
    }


def workflow_run(**overrides: object) -> dict[str, object]:
    return {
        "path": WORKFLOW,
        "event": "push",
        "head_branch": "main",
        "head_sha": COMMIT,
        "head_repository": {"full_name": REPO},
    } | overrides


def test_selection_filters_listing_and_runs_before_choosing_newest() -> None:
    pages = [
        {"artifacts": [artifact(1, 1), artifact(9, 9), artifact(10, 9), artifact(4, 4)]},
        {
            "artifacts": [
                artifact(8, 8),
                artifact(3, 3),
                artifact(6, 6),
                artifact(7, 7),
                artifact(13, 13, expired=True),
                artifact(12, 12, repo_id=92),
                artifact(11, 11, sha=OFF_CHAIN),
            ]
        },
    ]
    runs = {
        1: workflow_run(),
        3: workflow_run(event="workflow_dispatch"),
        4: workflow_run(path=".github/workflows/checks.yml"),
        6: workflow_run(head_sha=OFF_CHAIN),
        7: workflow_run(head_branch="feature"),
        8: workflow_run(head_repository={"full_name": "fork/credit-os2"}),
        9: workflow_run(event="pull_request"),
        11: workflow_run(head_sha=OFF_CHAIN),
        12: workflow_run(event="pull_request", head_repository={"full_name": "fork/credit-os2"}),
    }
    looked_up = []

    def lookup(run_id: int) -> dict[str, object]:
        looked_up.append(run_id)
        return runs[run_id]

    chosen = publisher.select_artifact(pages, REPO, lookup, {COMMIT})
    assert (chosen, looked_up) == (3, [9, 8, 7, 6, 4, 3])


def test_selection_rejects_page_101_before_run_lookups() -> None:
    def lookup(run_id: int) -> dict[str, object]:
        pytest.fail(f"looked up run {run_id} before bounding the listing")

    listing = ({"artifacts": [artifact(1, 1)]} for _ in range(101))
    with pytest.raises(RuntimeError, match="100-page limit"):
        publisher.select_artifact(listing, REPO, lookup, {COMMIT})


@pytest.mark.parametrize("field", ["workflow_run", "artifact id", "run id"])
def test_selection_skips_malformed_artifact_coordinates(field: str) -> None:
    invalid = artifact(2, 20)
    if field == "workflow_run":
        invalid["workflow_run"] = None
    elif field == "artifact id":
        invalid["id"] = True
    else:
        run = invalid["workflow_run"]
        assert isinstance(run, dict)
        run["id"] = "20"

    pages = [{"artifacts": [invalid, artifact(1, 10)]}]
    assert publisher.select_artifact(pages, REPO, {10: workflow_run()}.__getitem__, {COMMIT}) == 1


@pytest.mark.parametrize("repo", ["owner/..", "./repo"])
def test_github_rejects_dot_segments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: str
) -> None:
    def unexpected_request(*args: object) -> bytes:
        pytest.fail(f"sent a request for invalid repository {repo}")

    monkeypatch.setattr(publisher, "run", unexpected_request)
    with pytest.raises(RuntimeError, match="expected --repo owner/name"):
        publisher.github_record(tmp_path, repo, {COMMIT})


@pytest.mark.parametrize("archive_member", ["tip.json", "nested/tip.json"])
def test_github_reads_selected_artifact_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, archive_member: str
) -> None:
    calls: list[str] = []

    prefix = f"repos/{REPO}/actions"
    page_one = f"{prefix}/artifacts?name=work-pc-pack-tip&per_page=1&page=1"
    page_two = page_one[:-1] + "2"
    run_endpoint = f"{prefix}/runs/21"
    archive_endpoint = f"{prefix}/artifacts/2/zip"
    responses = {
        page_one: {"artifacts": [artifact(1, 20)], "total_count": 2},
        page_two: {"artifacts": [artifact(2, 21)], "total_count": 2},
        run_endpoint: workflow_run(event="workflow_dispatch", conclusion="failure"),
    }
    record = {"base": None, "next": {"commit": COMMIT, "start": True}}
    archive_bytes = io.BytesIO()
    with ZipFile(archive_bytes, "w") as archive:
        archive.writestr(archive_member, json.dumps(record))

    def run(root: Path, tool: str, command: str, endpoint: str) -> bytes:
        assert root == tmp_path
        assert (tool, command) == ("gh", "api")
        calls.append(endpoint)
        if endpoint == archive_endpoint:
            return archive_bytes.getvalue()
        return json.dumps(responses[endpoint]).encode()

    monkeypatch.setattr(publisher, "PAGE_SIZE", 1)
    monkeypatch.setattr(publisher, "run", run)
    observed = publisher.github_record(tmp_path, REPO, {COMMIT})
    assert calls == [page_one, page_two, run_endpoint, archive_endpoint]
    if archive_member == "tip.json":
        assert observed == publisher.TipRecord(None, publisher.State(COMMIT, True))
    else:
        assert observed == "invalid record: tip.json"


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, check=True, text=True, timeout=15
    )
    return result.stdout.strip()


@pytest.fixture
def local_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    hook = origin / "hooks/update"
    hook.write_text('#!/bin/sh\nprintf "%s %s %s\\n" "$1" "$2" "$3" >> updates\n')
    hook.chmod(0o755)
    checkout = tmp_path / "checkout"
    git(tmp_path, "clone", str(origin), str(checkout))
    git(checkout, "config", "user.name", "Fixture Author")
    git(checkout, "config", "user.email", "fixture@example.test")
    (checkout / "data.txt").write_text("baseline\n")
    anchor = commit(checkout, "baseline")
    manifest = checkout / MANIFEST
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "head": anchor,
                "head_date": "2026-12-01T00:00:00Z",
                "last_pack": 40,
                "files": {"data.txt": git(checkout, "rev-parse", f"{anchor}:data.txt")},
            }
        )
    )
    commit(checkout, "anchor manifest")
    git(checkout, "push", "origin", "main")
    (origin / "updates").unlink()
    monkeypatch.chdir(checkout)
    return origin, anchor


def commit(root: Path, message: str) -> str:
    git(root, "add", "-A")
    git(root, "commit", "-m", message)
    return git(root, "rev-parse", "HEAD")


@dataclass(frozen=True)
class RunFiles:
    folder: Path

    @property
    def plan(self) -> Path:
        return self.folder / "plan.json"

    @property
    def record(self) -> Path:
        return self.folder / "tip.json"

    @property
    def summary(self) -> Path:
        return self.folder / "summary"

    def prepare(self, *args: str) -> list[str]:
        self.folder.mkdir()
        self.summary.write_text("prior summary\n")
        return [
            "prepare",
            "--remote",
            "origin",
            "--plan-out",
            str(self.plan),
            "--record-out",
            str(self.record),
            "--summary-out",
            str(self.summary),
            *args,
        ]

    def push(self) -> list[str]:
        return [
            "push",
            "--remote",
            "origin",
            "--plan",
            str(self.plan),
            "--summary-out",
            str(self.summary),
        ]

    def refused(self, reason: str) -> None:
        assert list(self.folder.iterdir()) == [self.summary]
        assert self.summary.read_text() == f"prior summary\nrefused: {reason}\ndownload: no\n"

    def published(self, commit: str, pack: int, head: str, main: str, download: str) -> None:
        assert self.summary.read_text() == (
            f"prior summary\ncommit: {commit}\npack: {pack}\nhead: {head}\n"
            f"main: {main}\ndownload: {download}\n"
        )


def test_lookup_error_is_exit_one(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    origin, _ = local_checkout
    head = git(Path.cwd(), "rev-parse", "HEAD")
    prefix = f"repos/{REPO}/actions"

    def gh(root: Path, tool: str, *args: str) -> bytes:
        if tool == "git":
            return original_run(root, tool, *args)
        endpoint = args[-1]
        if endpoint == f"{prefix}/runs/1":
            raise subprocess.CalledProcessError(1, [tool, *args], stderr=b"lookup failed\n")
        assert endpoint == f"{prefix}/artifacts?name=work-pc-pack-tip&per_page=100&page=1"
        return json.dumps({"total_count": 1, "artifacts": [artifact(1, 1, sha=head)]}).encode()

    original_run = publisher.run
    monkeypatch.setattr(publisher, "run", gh)
    files = RunFiles(tmp_path / "failed-lookup")
    assert publisher.main(files.prepare("--repo", REPO)) == 1
    assert capsys.readouterr().err == "lookup failed\n"
    assert not (origin / "updates").exists()
    assert list(files.folder.iterdir()) == [files.summary]
    assert files.summary.read_text() == "prior summary\n"


@pytest.mark.parametrize("actor, owner", [(None, "owner"), ("owner", None), ("other", "owner")])
def test_start_checks_owner_before_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, actor: str | None, owner: str | None
) -> None:
    for name, value in (("PUBLISH_ACTOR", actor), ("PUBLISH_OWNER", owner)):
        if value is None:
            monkeypatch.delenv(name, raising=False)
        else:
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(tmp_path)
    files = RunFiles(tmp_path / "unauthorized")
    assert publisher.main(files.prepare("--record", "missing.json", "--start", "from-main")) == 2
    files.refused("start is owner-only")


@pytest.mark.parametrize("missing_parent", [True, False], ids=["stage", "publish"])
def test_prepare_leaves_no_partial_outputs(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    missing_parent: bool,
) -> None:
    origin, _ = local_checkout
    files = RunFiles(tmp_path / "output-failure")
    args = files.prepare("--record", "none", "--start", "from-main")
    if missing_parent:
        args[args.index("--record-out") + 1] = str(files.folder / "missing" / "tip.json")
    else:
        files.record.mkdir()
    result = subprocess.run(
        [sys.executable, str(TOOL), *args],
        capture_output=True,
        text=True,
        check=False,
        env=os.environ | {"PUBLISH_ACTOR": "owner", "PUBLISH_OWNER": "owner"},
        timeout=20,
    )
    assert result.returncode == 1, result.stderr
    remaining = {files.summary} if missing_parent else {files.summary, files.record}
    assert set(files.folder.iterdir()) == remaining
    assert files.summary.read_text() == "prior summary\n"
    assert not (origin / "updates").exists()


def test_remote_tip_ignores_suffix_matches(local_checkout: tuple[Path, str]) -> None:
    _, anchor = local_checkout
    root = Path.cwd()
    git(root, "push", "origin", f"{anchor}:refs/heads/x/{REF}")
    assert publisher.remote_tip(root, "origin") is None
    head = git(root, "rev-parse", "HEAD")
    git(root, "push", "origin", f"{head}:{REF}")
    assert publisher.remote_tip(root, "origin") == head


def test_remote_tip_splits_only_on_git_line_delimiters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def listing(root: Path, *args: str) -> str:
        return f"{COMMIT}\t{REF}\u2028suffix\n{OFF_CHAIN}\t{REF}\n"

    monkeypatch.setattr(publisher, "git", listing)
    assert publisher.remote_tip(tmp_path, "origin") == OFF_CHAIN


def prepare_and_publish_first_pack(tmp_path: Path, origin: Path, anchor: str) -> tuple[Path, str]:
    root = Path.cwd()
    start_main = git(root, "rev-parse", "HEAD")
    start = RunFiles(tmp_path / "start")
    assert publisher.main(start.prepare("--record", "none", "--start", "from-main")) == 0
    start_record = json.loads(start.record.read_text())
    previous = start_record["next"]["commit"]
    assert start_record == {"base": None, "next": state(previous, start=True)}
    assert git(root, "show", "-s", "--format=%P", previous) == start_main
    assert git(root, "rev-parse", f"{previous}^{{tree}}") == git(root, "write-tree")
    assert not (origin / "updates").exists()
    assert publisher.main(start.push()) == 0
    start.published(previous, 40, anchor, start_main, "no")
    first_update = f"{REF} {'0' * 40} {previous}\n"
    assert (origin / "updates").read_text() == first_update

    (root / "data.txt").write_text("new data\n")
    head = commit(root, "change covered data")
    pack = RunFiles(tmp_path / "first-pack")
    assert publisher.main(pack.prepare("--record", str(start.record))) == 0
    published_record = json.loads(pack.record.read_text())
    candidate = published_record["next"]["commit"]
    assert published_record == {"base": state(previous, start=True), "next": state(candidate)}
    assert git(root, "show", "-s", "--format=%P", candidate) == f"{previous} {head}"
    for commit_id in (previous, candidate):
        assert (
            git(root, "show", "-s", "--format=%an%n%ae%n%cn%n%ce", commit_id).splitlines()
            == BOT * 2
        )
    assert (origin / "updates").read_text() == first_update
    assert publisher.main(pack.push()) == 0
    pack.published(candidate, 42, head, head, "yes")
    assert (origin / "updates").read_text() == first_update + f"{REF} {previous} {candidate}\n"
    assert git(origin, "rev-parse", REF) == candidate
    return pack.record, candidate


def assert_local_refusal(
    folder: Path,
    origin: Path,
    reason: str,
    *args: str,
) -> None:
    before = git(origin, "show-ref")
    log = origin / "updates"
    updates = log.read_text()
    files = RunFiles(folder)
    assert publisher.main(files.prepare(*args)) == 2
    files.refused(reason)
    assert git(origin, "show-ref") == before
    assert log.read_text() == updates


def test_bare_origin_publication_lifecycle(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin, anchor = local_checkout
    root = Path.cwd()
    monkeypatch.setenv("PUBLISH_ACTOR", "owner")
    monkeypatch.setenv("PUBLISH_OWNER", "owner")
    ordinary = RunFiles(tmp_path / "ordinary-without-record")
    assert publisher.main(ordinary.prepare("--record", "none")) == 2
    ordinary.refused("no record")
    assert git(origin, "for-each-ref", REF) == ""

    record, candidate = prepare_and_publish_first_pack(tmp_path, origin, anchor)
    attributes = root / ".gitattributes"
    for reason, line in (
        ("attribute", "*.cmd text eol=crlf"),
        ("report", "data.txt export-ignore"),
    ):
        attributes.write_text(line + "\n")
        bad = commit(root, reason)
        assert_local_refusal(
            tmp_path / reason, origin, "candidate rejected: archive", "--record", str(record)
        )
        git(root, "revert", "--no-edit", bad)

    unchanged = RunFiles(tmp_path / "unchanged")
    updates = origin / "updates"
    before = updates.read_bytes()
    assert publisher.main(unchanged.prepare("--record", str(record))) == 0
    unchanged_record = unchanged.record.read_bytes()
    assert json.loads(unchanged_record) == {"base": state(candidate), "next": state(candidate)}
    assert updates.read_bytes() == before
    git(root, "push", "origin", f":{REF}")
    after_delete = updates.read_bytes()
    assert publisher.main(unchanged.push()) == 1
    assert git(origin, "for-each-ref", REF) == ""
    assert updates.read_bytes() == after_delete
    assert unchanged.summary.read_text() == "prior summary\n"
    assert unchanged.record.read_bytes() == unchanged_record

    git(root, "switch", "--detach", candidate)
    pack_file = root / f"docs/work-pc/syncs/900_2026-12-01_{anchor[:7]}-{candidate[:7]}/CHANGES.md"
    pack_file.parent.mkdir()
    pack_file.write_text("foreign pack\n")
    foreign = commit(root, "foreign fast-forward")
    git(root, "push", "origin", f"{foreign}:{REF}")
    git(root, "switch", "main")
    assert_local_refusal(
        tmp_path / "foreign-tip", origin, "unrecorded tip", "--record", str(record)
    )
    assert_local_refusal(
        tmp_path / "below-floor",
        origin,
        "anchor below published packs",
        "--record",
        "none",
        "--start",
        "from-main",
    )


def test_recovery_start_adds_replacement_warning_to_summary(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin, anchor = local_checkout
    monkeypatch.setenv("PUBLISH_ACTOR", "owner")
    monkeypatch.setenv("PUBLISH_OWNER", "owner")
    _, previous = prepare_and_publish_first_pack(tmp_path, origin, anchor)
    recovery = RunFiles(tmp_path / "recovery")
    assert publisher.main(recovery.prepare("--record", "none", "--start", "from-main")) == 0
    assert recovery.summary.read_text() == "prior summary\n"
    assert publisher.main(recovery.push()) == 0

    warning = f"warning: start replaces the packs of {previous}"
    summary = recovery.summary.read_text().splitlines()
    assert summary.count(warning) == 1
    assert summary[-1] == "download: no"


def test_duplicate_folder_numbers_in_record_fail_v5(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin, anchor = local_checkout
    root = Path.cwd()
    monkeypatch.setenv("PUBLISH_ACTOR", "owner")
    monkeypatch.setenv("PUBLISH_OWNER", "owner")
    _, previous = prepare_and_publish_first_pack(tmp_path, origin, anchor)
    main = git(root, "rev-parse", "HEAD")
    syncs = "docs/work-pc/syncs"
    folder = git(root, "ls-tree", "--name-only", f"{previous}:{syncs}")
    number, _, bounds = folder.split("_")
    duplicate = f"{syncs}/{number}_9999-12-31_{bounds}"
    git(root, "read-tree", previous)
    git(root, "read-tree", f"--prefix={duplicate}/", f"{previous}:{syncs}/{folder}")
    tree = git(root, "write-tree")
    recorded = git(root, "commit-tree", tree, "-p", previous, "-p", main, "-m", "duplicate folder")
    git(root, "push", "origin", f"{recorded}:{REF}")
    record = tmp_path / "duplicate-record.json"
    record.write_text(json.dumps({"base": state(previous), "next": state(recorded)}))

    assert_local_refusal(
        tmp_path / "duplicate", origin, "invalid record: V5", "--record", str(record)
    )


def test_publication_number_must_follow_main_folders_after_start(
    tmp_path: Path,
    local_checkout: tuple[Path, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    origin, anchor = local_checkout
    root = Path.cwd()
    anchor_pack = json.loads((root / MANIFEST).read_text())["last_pack"]
    commits_before_start = int(
        git(root, "rev-list", "--first-parent", "--count", f"{anchor}..HEAD")
    )
    number = anchor_pack + commits_before_start + 2
    carried = root / f"docs/work-pc/syncs/{number:03}_9999-12-31_{anchor[:7]}-{anchor[:7]}"
    carried.mkdir(parents=True)
    (carried / "CHANGES.md").write_text("Earlier pack\n")
    (carried / "changes.patch").write_text("")
    (carried / "SYNC.json").write_text(
        json.dumps({"base": anchor, "head": anchor, "patch": "changes.patch"})
    )
    commit(root, "main carries earlier pack")
    monkeypatch.setenv("PUBLISH_ACTOR", "owner")
    monkeypatch.setenv("PUBLISH_OWNER", "owner")
    start = RunFiles(tmp_path / "start")
    assert publisher.main(start.prepare("--record", "none", "--start", "from-main")) == 0
    assert publisher.main(start.push()) == 0
    (root / "data.txt").write_text("new data\n")
    commit(root, "change covered data")

    assert_local_refusal(
        tmp_path / "collision", origin, "candidate rejected: number", "--record", str(start.record)
    )

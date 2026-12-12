"""Prepare and publish the CI-owned work-pc-packs branch from a checkout of main."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

import work_pc_delta as delta

BRANCH = "work-pc-packs"
REF = f"refs/heads/{BRANCH}"
WORKFLOW = ".github/workflows/work-pc-pack.yml"
ARTIFACT = "work-pc-pack-tip"
MANIFEST = f"{delta.PACK_DIR}/manifest.json"
SYNCS = f"{delta.PACK_DIR}/syncs"
PACK_PATHS = ("--", MANIFEST, SYNCS)
OUTSIDE_PACKS = ("--", ".", f":(exclude){MANIFEST}", f":(exclude){SYNCS}")
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
SHA = re.compile(r"[0-9a-f]{40}")
PACK_NAME = re.compile(r"([0-9]{3,})_[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9a-f]{7}-[0-9a-f]{7}")
PAGE_LIMIT = 100
PAGE_SIZE = 100
INVALID_RECORD = "invalid record: tip.json"


class Refusal(Exception):
    """The state table calls for exit 2 before any record or ref update."""


@dataclass(frozen=True)
class State:
    commit: str
    start: bool


@dataclass(frozen=True)
class TipRecord:
    base: State | None
    next: State


@dataclass(frozen=True)
class Plan:
    state: State
    update: bool
    main: str
    head: str
    pack: int
    message: str
    replaced_tip: str | None = None


@dataclass(frozen=True)
class Entry:
    mode: str
    kind: str
    oid: str


@dataclass(frozen=True)
class Manifest:
    head: str
    last_pack: int
    files: dict[str, object]


def command(
    root: Path,
    executable: str,
    args: tuple[str, ...],
    *,
    data: bytes | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    program = shutil.which(executable)
    if program is None:
        raise RuntimeError(f"{executable} is not on PATH")
    # Commands are argv lists; git remote arguments are guarded with '--'.
    return subprocess.run(
        [program, *args], cwd=root, env=env, input=data, capture_output=True, check=False
    )


def run(root: Path, executable: str, *args: str) -> bytes:
    result = command(root, executable, args)
    result.check_returncode()
    return result.stdout


def git(root: Path, *args: str) -> str:
    return run(root, "git", *args).decode("utf-8", "surrogateescape")


class DuplicateKey(ValueError):
    """An ambiguous JSON object cannot serve as a publication record."""


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise DuplicateKey
    return result


def json_object(data: bytes) -> dict[str, object] | None:
    try:
        value = json.loads(data, object_pairs_hook=unique_keys)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def tree_entries(
    root: Path, commit: str, paths: tuple[str, ...] = (), *, recursive: bool = False
) -> dict[str, Entry]:
    flags = ("-r", "-z") if recursive else ("-z",)
    raw = git(root, "ls-tree", *flags, commit, *paths)
    entries = {}
    for row in raw.split("\0")[:-1]:
        meta, path = row.split("\t", 1)
        entries[path] = Entry(*meta.split())
    return entries


def pack_entries(root: Path, commit: str) -> dict[str, Entry]:
    return tree_entries(root, commit, PACK_PATHS)


def read_manifest(root: Path, commit: str) -> Manifest | None:
    entry = pack_entries(root, commit).get(MANIFEST)
    if entry is None or entry.mode not in {"100644", "100755"}:
        return None
    value = json_object(run(root, "git", "cat-file", "blob", entry.oid))
    if value is None or value.keys() != {"head", "head_date", "last_pack", "files"}:
        return None
    head, number, files = value["head"], value["last_pack"], value["files"]
    if (
        not isinstance(head, str)
        or not SHA.fullmatch(head)
        or not isinstance(value["head_date"], str)
    ):
        return None
    if type(number) is not int or number < 0 or not isinstance(files, dict):
        return None
    if any(not isinstance(oid, str) or not SHA.fullmatch(oid) for oid in files.values()):
        return None
    return Manifest(head, number, files)


def first_parents(root: Path, commit: str) -> list[str]:
    return git(root, "rev-list", "--first-parent", commit).splitlines()


def pack_number(root: Path, anchor: Mapping[str, object], commit: str) -> int:
    count = git(root, "rev-list", "--first-parent", "--count", f"{anchor['head']}..{commit}")
    return cast(int, anchor["last_pack"]) + int(count)


def differs(root: Path, base: str, head: str, scope: tuple[str, ...] = ()) -> bool:
    args = ("diff", "--quiet", "--no-ext-diff", "--ignore-submodules=none", base, head, *scope)
    result = command(root, "git", args)
    if result.returncode == 1 and not result.stderr:
        return True
    result.check_returncode()
    return False


def parse_state(value: object) -> State | None:
    if not isinstance(value, dict) or value.keys() != {"commit", "start"}:
        return None
    commit, start = value["commit"], value["start"]
    if not isinstance(commit, str) or not SHA.fullmatch(commit) or not isinstance(start, bool):
        return None
    return State(commit, start)


def parse_record(data: bytes) -> TipRecord | None:
    value = json_object(data)
    if value is None or value.keys() != {"base", "next"}:
        return None
    base, next_state = parse_state(value["base"]), parse_state(value["next"])
    if next_state is None or (base is None and (value["base"] is not None or not next_state.start)):
        return None
    return TipRecord(base, next_state)


def eligible_run(run: Mapping[str, object], repo: str, chain: set[str]) -> bool:
    head_repo = run["head_repository"]
    return (
        run["path"] == WORKFLOW
        and run["event"] in ("push", "workflow_dispatch")
        and run["head_branch"] == "main"
        and run.get("head_sha") in chain
        and isinstance(head_repo, dict)
        and head_repo.get("full_name") == repo
    )


def select_artifact(
    pages: Iterable[Mapping[str, object]],
    repo: str,
    run_lookup: Callable[[int], Mapping[str, object]],
    chain: set[str],
) -> int | None:
    """Read the bounded listing before looking up any run."""
    artifacts = []
    for number, page in enumerate(pages, 1):
        if number > PAGE_LIMIT:
            raise RuntimeError(f"record listing exceeds the {PAGE_LIMIT}-page limit")
        for entry in cast("list[dict[str, object]]", page["artifacts"]):
            if entry["name"] != ARTIFACT or entry["expired"] is not False:
                continue
            run = entry.get("workflow_run")
            identifier = entry.get("id")
            if not isinstance(run, dict) or type(identifier) is not int:
                continue
            run_id = run.get("id")
            repo_id = run.get("repository_id")
            if (
                type(run_id) is not int
                or run.get("head_sha") not in chain
                or repo_id is None
                or run.get("head_repository_id") != repo_id
            ):
                continue
            when = datetime.fromisoformat(cast(str, entry["created_at"]))
            artifacts.append((when, identifier, run_id))
    seen = set()
    for _, identifier, run_id in sorted(artifacts, reverse=True):
        if run_id in seen:
            continue
        seen.add(run_id)
        if eligible_run(run_lookup(run_id), repo, chain):
            return identifier
    return None


def github_record(root: Path, repo: str, chain: set[str]) -> TipRecord | str | None:
    """List repository records and fetch the selected artifact by exact ID."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or {".", ".."}.intersection(
        repo.split("/")
    ):
        raise RuntimeError("expected --repo owner/name")
    prefix = f"repos/{repo}/actions"

    def api(endpoint: str) -> dict[str, object]:
        page = json_object(run(root, "gh", "api", endpoint))
        if page is None:
            raise RuntimeError(f"GitHub returned invalid JSON for {endpoint}")
        return page

    def pages() -> Iterator[dict[str, object]]:
        for number in range(1, PAGE_LIMIT + 1):
            page = api(f"{prefix}/artifacts?name={ARTIFACT}&per_page={PAGE_SIZE}&page={number}")
            yield page
            if number * PAGE_SIZE >= cast(int, page["total_count"]):
                return
        raise RuntimeError(f"record listing exceeds the {PAGE_LIMIT}-page limit")

    identifier = select_artifact(
        pages(), repo, lambda run_id: api(f"{prefix}/runs/{run_id}"), chain
    )
    if identifier is None:
        return None
    data = run(root, "gh", "api", f"{prefix}/artifacts/{identifier}/zip")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.namelist() == ["tip.json"]:
                return parse_record(archive.read("tip.json")) or INVALID_RECORD
    except zipfile.BadZipFile:
        return INVALID_RECORD
    return INVALID_RECORD


def remote_tip(root: Path, remote: str) -> str | None:
    listing = git(root, "ls-remote", "--refs", "--", remote, REF)
    tip = None
    for line in listing.split("\n"):
        oid, _, ref = line.partition("\t")
        if ref != REF:
            continue
        if tip is not None or not SHA.fullmatch(oid):
            raise RuntimeError("git ls-remote returned an invalid pack branch ref")
        tip = oid
    return tip


def fetch_commit(root: Path, remote: str, commit: str, *, allow_missing: bool = False) -> bool:
    # A normal fetch can succeed using a local object the remote no longer serves.
    refetch = ("--refetch",) if allow_missing else ()
    args = (
        "fetch",
        *refetch,
        "--no-tags",
        "--no-write-fetch-head",
        "--no-recurse-submodules",
        "--refmap=",
        "--",
        remote,
        commit,
    )
    result = command(root, "git", args, env=os.environ.copy() | {"LC_ALL": "C"})
    unavailable = (
        f"not our ref {commit}",
        f"couldn't find remote ref {commit}",
        f"unadvertised object {commit}",
    )
    if (
        result.returncode
        and allow_missing
        and any(text.encode() in result.stderr for text in unavailable)
    ):
        return False
    result.check_returncode()
    return True


def resolve_record(root: Path, remote: str, tip: str | None, record: TipRecord) -> State | str:
    if tip is None:
        if fetch_commit(root, remote, record.next.commit, allow_missing=True):
            return record.next
        return "invalid record: next not served"
    for state in (record.next, record.base):
        if state is not None and tip == state.commit:
            fetch_commit(root, remote, tip)
            return state
    return "unrecorded tip"


def split_files(value: dict[str, object] | None) -> set[str]:
    if value is None or not isinstance(parts := value.get("parts"), list) or not parts:
        return set()
    files = set()
    for part in parts:
        name = part.get("file") if isinstance(part, dict) else None
        if (
            not isinstance(name, str)
            or "/" in name
            or name
            in {"", ".", "..", "CHANGES.md", "SYNC.json", "changes.patch", "changes.patch.json"}
        ):
            return set()
        files.add(name)
    return files if len(files) == len(parts) else set()


def folder_problem(root: Path, folder: Entry) -> str | None:
    files = tree_entries(root, folder.oid)
    if any(entry.mode != "100644" for entry in files.values()):
        return "non-regular pack file"
    if not {"CHANGES.md", "SYNC.json"} <= files.keys():
        return "missing pack metadata"
    sync = json_object(run(root, "git", "cat-file", "blob", files["SYNC.json"].oid))
    expected = {"CHANGES.md", "SYNC.json"}
    patch = sync.get("patch") if sync else None
    if patch == "changes.patch":
        expected.add(patch)
    elif patch == "changes.patch.json" and patch in files:
        parts = split_files(json_object(run(root, "git", "cat-file", "blob", files[patch].oid)))
        if not parts:
            return "invalid split pack index"
        expected.update({patch, *parts})
    else:
        return "invalid patch form"
    return None if files.keys() == expected else "pack files do not match metadata"


def validate_pack_paths(root: Path, commit: str) -> str | None:
    entries = pack_entries(root, commit)
    manifest = entries.get(MANIFEST)
    syncs = entries.get(SYNCS)
    if manifest is None or manifest.mode != "100644" or syncs is None or syncs.kind != "tree":
        return "invalid manifest or syncs entry"
    numbers = set()
    for name, folder in tree_entries(root, syncs.oid).items():
        number = folder_number(name)
        if number < 0 or folder.kind != "tree":
            return f"invalid pack folder {name}"
        if number in numbers:
            return f"duplicate pack number {number}"
        numbers.add(number)
        if problem := folder_problem(root, folder):
            return f"{name}: {problem}"
    return None


def folders_at(root: Path, commit: str) -> dict[str, Entry]:
    syncs = pack_entries(root, commit).get(SYNCS)
    return tree_entries(root, syncs.oid) if syncs is not None else {}


def newest_folder(folders: Mapping[str, Entry]) -> str | None:
    return max(folders, key=folder_number, default=None)


def folder_number(name: str) -> int:
    match = PACK_NAME.fullmatch(name)
    return int(match[1]) if match else -1


def last_parent(root: Path, commit: str) -> str:
    if git(root, "cat-file", "-t", commit).strip() != "commit":
        return ""
    return git(root, "show", "-s", "--format=%P", commit).split(" ")[-1].strip()


def validate_manifest(root: Path, parent: str, manifest: Manifest | None) -> bool:
    if manifest is None or manifest.head not in (chain := first_parents(root, parent)):
        return False
    anchor = read_manifest(root, parent)
    if anchor is None or anchor.head not in chain[chain.index(manifest.head) :]:
        return False
    if differs(root, manifest.head, parent, delta.SCOPE):
        return False
    if manifest.files != delta.manifest(root, manifest.head):
        return False
    try:
        return manifest.last_pack == pack_number(root, asdict(anchor), manifest.head)
    except subprocess.CalledProcessError:
        return False


def validate_state(root: Path, state: State, chain: list[str]) -> str | None:
    commit = state.commit
    parent = last_parent(root, commit)
    if parent not in chain:
        return "V1"
    if state.start:
        return None if tree_id(root, commit) == tree_id(root, parent) else "V2"
    return validate_publication(root, commit, parent)


def validate_publication(root: Path, commit: str, parent: str) -> str | None:
    if differs(root, commit, parent, OUTSIDE_PACKS):
        return "V3"
    manifest = read_manifest(root, commit)
    if not validate_manifest(root, parent, manifest) or manifest is None:
        return "V4"
    if validate_pack_paths(root, commit) is not None:
        return "V5"
    folder = newest_folder(folders_at(root, commit))
    if folder is None or folder_number(folder) != manifest.last_pack:
        return "V6"
    sync = json_object(run(root, "git", "show", f"{commit}:{SYNCS}/{folder}/SYNC.json"))
    return "V6" if sync is None or sync.get("head") != manifest.head else None


def historical_floor(root: Path, tip: str) -> int | float:
    paths = git(
        root,
        "log",
        tip,
        "--full-history",
        "-m",
        "--no-renames",
        "--name-only",
        "-z",
        "--format=",
        "--",
        f"{SYNCS}/",
    )
    prefix = f"{SYNCS}/"
    relative = (path.removeprefix(prefix) for path in paths.split("\0") if path.startswith(prefix))
    folders = (path.split("/", 1)[0] for path in relative if "/" in path)
    floor = -1
    for folder in folders:
        if match := PACK_NAME.fullmatch(folder):
            if len(match[1]) > 9:
                return float("inf")
            floor = max(floor, int(match[1]))
    return floor


def tree_id(root: Path, commit: str) -> str:
    return git(root, "rev-parse", f"{commit}^{{tree}}").strip()


def write_tree(root: Path, entries: Mapping[str, Entry]) -> Entry:
    index = "".join(
        f"{entry.mode} {entry.kind} {entry.oid}\t{name}\0" for name, entry in entries.items()
    ).encode("utf-8", "surrogateescape")
    result = command(root, "git", ("mktree", "-z"), data=index)
    result.check_returncode()
    oid = result.stdout.decode().strip()
    return Entry("040000", "tree", oid)


def commit_tree(root: Path, tree: str, parents: list[str], message: str) -> str:
    env = os.environ.copy() | {
        "GIT_AUTHOR_NAME": BOT_NAME,
        "GIT_COMMITTER_NAME": BOT_NAME,
        "GIT_AUTHOR_EMAIL": BOT_EMAIL,
        "GIT_COMMITTER_EMAIL": BOT_EMAIL,
    }
    args = [flag for parent in parents for flag in ("-p", parent)]
    result = command(root, "git", ("commit-tree", tree, *args, "-m", message), env=env)
    result.check_returncode()
    return result.stdout.decode().strip()


def with_pack_paths(root: Path, main: str, paths: Mapping[str, Entry]) -> str:
    """Replace two entries in main's tree, keeping the original objects everywhere else."""
    work_pc = tree_entries(root, f"{main}:{delta.PACK_DIR}")
    for name in ("manifest.json", "syncs"):
        work_pc.pop(name, None)
        if entry := paths.get(f"{delta.PACK_DIR}/{name}"):
            work_pc[name] = entry
    docs = tree_entries(root, f"{main}:docs")
    docs["work-pc"] = write_tree(root, work_pc)
    top = tree_entries(root, main)
    top["docs"] = write_tree(root, docs)
    return write_tree(root, top).oid


def store_file(root: Path, path: Path) -> Entry:
    oid = git(root, "hash-object", "-w", "--no-filters", "--", str(path)).strip()
    return Entry("100644", "blob", oid)


def expired_folders(folders: Iterable[str], new: str) -> set[str]:
    names = set(folders)
    keep = max(names, key=folder_number, default=None)
    dated = []
    for name in sorted(names | {new}):
        parsed = delta.parse_pack_name(name)
        if parsed is None or not PACK_NAME.fullmatch(name):
            raise Refusal("candidate rejected: V5")
        dated.append((*parsed, Path(name)))
    return {
        path.name
        for path in delta.expired(dated, delta.KEEP_DAYS, datetime.now(UTC).date())
        if path.name != keep
    }


def generate_paths(
    root: Path, main: str, trusted: str, number: int
) -> tuple[dict[str, Entry], set[str]]:
    """Generate into a scratch work tree and store only the two declared outputs."""
    carried = folders_at(root, trusted)
    with tempfile.TemporaryDirectory(prefix="work-pc-generate-") as temporary:
        scratch = Path(temporary)
        git_dir = git(root, "rev-parse", "--absolute-git-dir").strip()
        (scratch / ".git").write_text(f"gitdir: {git_dir}\n", encoding="utf-8")
        record = scratch / MANIFEST
        record.parent.mkdir(parents=True)
        record.write_bytes(run(root, "git", "show", f"{trusted}:{MANIFEST}"))
        message = delta.generate(scratch, None, main, number=number)
        prefix = f"wrote {SYNCS}/"
        name = message.removeprefix(prefix)
        if not message.startswith(prefix) or not PACK_NAME.fullmatch(name):
            raise RuntimeError(f"unexpected pack generator output: {message}")
        if any(
            number <= folder_number(name) for name in carried.keys() | folders_at(root, main).keys()
        ):
            raise Refusal("candidate rejected: number")
        new = scratch / SYNCS / name
        files = {file.name: store_file(root, file) for file in new.iterdir()}
        manifest = store_file(root, record)
    dropped = expired_folders(carried, name)
    syncs = {path: entry for path, entry in carried.items() if path not in dropped}
    syncs[name] = write_tree(root, files)
    return {MANIFEST: manifest, SYNCS: write_tree(root, syncs)}, dropped


def extract_archive(root: Path, commit: str, target: Path) -> None:
    archive = target / "tree.tar"
    git(root, "archive", "--format=tar", f"--output={archive}", commit)
    with tarfile.open(archive) as contents:
        contents.extractall(target / "tree", filter="data")


def archive_pack_matches(root: Path, commit: str, folder: Path) -> bool:
    expected = {
        path: entry.oid
        for path, entry in tree_entries(root, commit, PACK_PATHS, recursive=True).items()
    }
    syncs = folder / SYNCS
    found = {}
    for file in (folder / MANIFEST, syncs, *syncs.rglob("*")):
        if file.is_symlink():
            return False
        if file.is_file():
            found[file.relative_to(folder).as_posix()] = delta.blob_hash(file.read_bytes())
    return found == expected


def validate_archive(root: Path, commit: str) -> None:
    with tempfile.TemporaryDirectory(prefix="work-pc-archive-") as temporary:
        target = Path(temporary)
        try:
            extract_archive(root, commit, target)
        except tarfile.FilterError as error:
            raise Refusal("candidate rejected: archive") from error
        folder = target / "tree"
        if not archive_pack_matches(root, commit, folder):
            raise Refusal("candidate rejected: archive")
        try:
            report = delta.check(folder, folder / MANIFEST)
        except delta.UnsupportedArchiveAttributes as error:
            raise Refusal("candidate rejected: archive") from error
        if report:
            raise Refusal("candidate rejected: archive")


def candidate_paths(
    root: Path, candidate: str, trusted: State, dropped: set[str], number: int | None
) -> None:
    old = folders_at(root, trusted.commit)
    new = folders_at(root, candidate)
    retained = {name: entry for name, entry in old.items() if name not in dropped}
    if (
        newest_folder(old) in dropped
        or {name: new.get(name) for name in old if name in new} != retained
    ):
        raise Refusal("candidate rejected: carried packs")
    added = set(new) - set(old)
    if number is None:
        if added or pack_entries(root, candidate) != pack_entries(root, trusted.commit):
            raise Refusal("candidate rejected: sync paths")
    elif len(added) != 1 or folder_number(next(iter(added))) != number:
        raise Refusal("candidate rejected: new pack")


def validate_new_pack(root: Path, state: State, previous: Manifest, plan: Plan) -> None:
    files = folders_at(root, plan.state.commit)
    added = files.keys() - folders_at(root, state.commit).keys()
    sync = json_object(
        run(root, "git", "show", f"{plan.state.commit}:{SYNCS}/{next(iter(added))}/SYNC.json")
    )
    current = read_manifest(root, plan.state.commit)
    if sync is None or sync.get("base") != previous.head:
        raise Refusal("candidate rejected: base")
    if (
        current is None
        or current.head != plan.main
        or current.last_pack != plan.pack
        or sync.get("head") != plan.main
    ):
        raise Refusal("candidate rejected: head")


def start_plan(root: Path, tip: str | None, main: str, anchor: Manifest) -> Plan:
    if tip is not None and pack_number(root, asdict(anchor), main) < historical_floor(root, tip):
        raise Refusal("anchor below published packs")
    tree = tree_id(root, main)
    parents = [tip, main] if tip is not None else [main]
    commit = commit_tree(root, tree, parents, "docs(work-pc): start pack branch from main")
    if tree_id(root, commit) != tree:
        raise Refusal("candidate rejected: V2")
    return Plan(
        State(commit, True),
        True,
        main,
        anchor.head,
        anchor.last_pack,
        f"started {commit}",
        replaced_tip=tip,
    )


def ordinary_plan(
    root: Path, tip: str | None, chain: list[str], anchor: Manifest, trusted: State
) -> Plan:
    main = chain[0]
    parent = last_parent(root, trusted.commit)
    if differs(root, parent, main, PACK_PATHS):
        raise Refusal("anchor changed")
    previous = read_manifest(root, trusted.commit)
    if previous is None:
        raise RuntimeError("trusted state has no manifest")
    watermark = trusted.start and main == parent
    changed = not watermark and differs(root, previous.head, main, delta.SCOPE)
    if watermark or (not changed and not differs(root, trusted.commit, main, OUTSIDE_PACKS)):
        verb = "recreated" if tip is None else "branch unchanged"
        return Plan(
            trusted,
            tip is None,
            main,
            previous.head,
            previous.last_pack,
            f"{verb} {trusted.commit}",
        )

    number = pack_number(root, asdict(anchor), main) if changed else None
    dropped: set[str]
    if number is None:
        paths, dropped = pack_entries(root, trusted.commit), set()
    else:
        paths, dropped = generate_paths(root, main, trusted.commit, number)
    tree = with_pack_paths(root, main, paths)
    commit = commit_tree(root, tree, [trusted.commit, main], "docs(work-pc): update pack branch")
    state = State(commit, trusted.start and not changed)
    clause = validate_state(root, state, chain)
    if clause:
        raise Refusal(f"candidate rejected: {clause}")
    if differs(root, commit, main, OUTSIDE_PACKS):
        raise Refusal("candidate rejected: main tree")
    candidate_paths(root, commit, trusted, dropped, number)
    if number is None:
        plan = Plan(state, True, main, previous.head, previous.last_pack, f"synced {commit}")
    else:
        plan = Plan(state, True, main, main, number, f"published {commit} pack {number}")
        validate_new_pack(root, trusted, previous, plan)
    validate_archive(root, commit)
    return plan


def owner_start() -> bool:
    actor = os.environ.get("PUBLISH_ACTOR")
    return bool(actor and actor == os.environ.get("PUBLISH_OWNER"))


def read_record(root: Path, args: argparse.Namespace, chain: list[str]) -> TipRecord | str | None:
    if args.repo:
        return github_record(root, args.repo, set(chain))
    if args.record == "none":
        return None
    return parse_record(Path(args.record).read_bytes()) or INVALID_RECORD


def trusted_state(
    root: Path, args: argparse.Namespace, chain: list[str], tip: str | None
) -> State | str:
    record = read_record(root, args, chain)
    if record is None:
        return "no record"
    if isinstance(record, str):
        return record
    trusted = resolve_record(root, args.remote, tip, record)
    if isinstance(trusted, str):
        return trusted
    if clause := validate_state(root, trusted, chain):
        return f"invalid record: {clause}"
    return trusted


def write_outputs(plan: Plan, record: TipRecord, plan_out: Path, record_out: Path) -> None:
    with (
        tempfile.TemporaryDirectory(prefix=".work-pc-", dir=plan_out.parent) as plan_dir,
        tempfile.TemporaryDirectory(prefix=".work-pc-", dir=record_out.parent) as record_dir,
    ):
        staged_plan = Path(plan_dir) / "plan"
        staged_record = Path(record_dir) / "record"
        staged_plan.write_text(json.dumps(asdict(plan)) + "\n", encoding="utf-8")
        staged_record.write_text(json.dumps(asdict(record)) + "\n", encoding="utf-8")
        # Link only complete files and preserve an existing destination on failure.
        os.link(staged_plan, plan_out)
        try:
            os.link(staged_record, record_out)
        except OSError:
            plan_out.unlink()
            raise


def prepare(root: Path, args: argparse.Namespace) -> None:
    if args.start and not owner_start():
        raise Refusal("start is owner-only")
    chain = first_parents(root, "HEAD")
    main = chain[0]
    anchor = read_manifest(root, main)
    if anchor is None or anchor.head not in chain:
        raise Refusal("anchor")
    tip = remote_tip(root, args.remote)
    observed = trusted_state(root, args, chain, tip)
    if isinstance(observed, str):
        if not args.start:
            raise Refusal(observed)
        if tip is not None:
            fetch_commit(root, args.remote, tip)
        trusted = None
        plan = start_plan(root, tip, main, anchor)
    else:
        if args.start:
            raise Refusal("record is valid")
        trusted = observed
        plan = ordinary_plan(root, tip, chain, anchor, trusted)
    write_outputs(plan, TipRecord(trusted, plan.state), args.plan_out, args.record_out)


def append_summary(path: Path, *lines: str) -> None:
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


def push(root: Path, args: argparse.Namespace) -> None:
    value = json.loads(args.plan.read_text(encoding="utf-8"))
    state = parse_state(value.pop("state"))
    if state is None:
        raise RuntimeError("invalid prepared state")
    plan = Plan(state=state, **value)
    if plan.update:
        git(
            root,
            "push",
            "--no-force",
            "--no-follow-tags",
            "--recurse-submodules=no",
            "--",
            args.remote,
            f"{state.commit}:{REF}",
        )
    elif remote_tip(root, args.remote) != state.commit:
        raise RuntimeError("pack branch moved or disappeared after prepare")
    warning = (
        (f"warning: start replaces the packs of {plan.replaced_tip}",)
        if plan.replaced_tip is not None
        else ()
    )
    append_summary(
        args.summary_out,
        *warning,
        f"commit: {state.commit}",
        f"pack: {plan.pack}",
        f"head: {plan.head}",
        f"main: {plan.main}",
        f"download: {'no' if state.start else 'yes'}",
    )
    print(plan.message)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    stage = subcommands.add_parser("prepare")
    stage.add_argument("--remote", required=True)
    source = stage.add_mutually_exclusive_group(required=True)
    source.add_argument("--record")
    source.add_argument("--repo")
    stage.add_argument("--start", choices=["from-main"])
    stage.add_argument("--record-out", required=True, type=Path)
    stage.add_argument("--plan-out", required=True, type=Path)
    stage.add_argument("--summary-out", required=True, type=Path)
    publish = subcommands.add_parser("push")
    publish.add_argument("--remote", required=True)
    publish.add_argument("--plan", required=True, type=Path)
    publish.add_argument("--summary-out", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        (prepare if args.command == "prepare" else push)(Path.cwd(), args)
    except Refusal as error:
        line = f"refused: {error}"
        print(line, file=sys.stderr)
        append_summary(args.summary_out, line, "download: no")
        return 2
    except subprocess.CalledProcessError as error:
        print(error.stderr.decode("utf-8", "replace").strip() or error, file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Offline integration for the Windows release updater."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest
from test_verify_react_windows import _build_release_web, _release_runtime

from deploy_vii.runtime import release_archive as archives
from deploy_vii.runtime.release_archive import VerifiedRelease, _sha, verify_archive, verify_staged
from deploy_workflow.accounts import store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import MAX_ROOT, ensure_layout
from tools import package_react_windows as packager
from windows import bootstrap
from windows.ownership import locked
from windows.update import _ENTRY, Request, _pair, _publish

_TIMEOUT = 120
_CMD = "Start Credit OS.cmd"
_FRONT = "web/dist/front.html"
_TITLE = b"<title>Credit OS"
_PROMPT = "prompts/CP-1.md"
_WIN = pytest.mark.skipif(sys.platform != "win32", reason="requires real Windows preflight")
_BARRIER = """
import runpy, sys, time
from pathlib import Path

script, phase, ready, *args = sys.argv[1:]
gate, count = Path(ready), 0
target = ("call", 1) if phase == "before" else ("return", 2 if phase == "after" else 1)
function = "_promote" if phase == "promote" else "_publish"

def pause(frame, event, result):
    global count
    if frame.f_code.co_filename != script or frame.f_code.co_name != function:
        return
    count += event == "call"
    if (event, count) != target or (phase == "promote" and result is None):
        return
    sys.setprofile(None)
    gate.touch()
    deadline = time.monotonic() + 45
    while not gate.with_suffix(".go").exists():
        if time.monotonic() >= deadline:
            raise TimeoutError("test barrier")
        time.sleep(0.02)

sys.argv = [script, *args]
sys.setprofile(pause)
runpy.run_path(script, run_name="__main__")
"""

type Releases = tuple[Request, Request, Path]


def _installed_native(name: str) -> dict[str, str]:
    files = distribution(name).files
    assert files, f"missing installed file inventory for {name}"
    hashes = {}
    for file in files:
        if file.suffix.lower() in {".dll", ".pyd"}:
            with Path(str(file.locate())).open("rb") as source:
                hashes[file.as_posix()] = hashlib.file_digest(source, "sha256").hexdigest()
    return hashes


def _build_update_web(root: Path) -> None:
    _build_release_web(root)
    shutil.copyfile(root / "web/connected.html", root / "web/dist/connected.html")
    front = (root / "web/front.html").read_bytes()
    (root / _FRONT).write_bytes(front.replace(b"/src/front/main.tsx", b"/front-assets/front.js"))


@pytest.fixture(scope="module")
def releases(tmp_path_factory: pytest.TempPathFactory) -> Releases:
    out = tmp_path_factory.mktemp("releases")
    clone = out / "git"
    git = packager.git
    git(packager.PROJECT, "clone", "--shared", "--no-checkout", str(packager.PROJECT), str(clone))
    first = git(clone, "rev-parse", "HEAD").decode("ascii").strip()
    git(clone, "read-tree", first)
    git(clone, "checkout", first, "--", "web/front.html", _PROMPT)
    front, prompt = clone / "web/front.html", clone / _PROMPT
    front.write_bytes(front.read_bytes().replace(_TITLE + b"</title>", _TITLE + b" B</title>"))
    prompt.write_bytes(prompt.read_bytes() + b"\nupdate fixture B\n")
    identity = ("-c", "user.name=Update Fixture", "-c", "user.email=fixture@example.invalid")
    git(clone, "add", "--", "web/front.html", _PROMPT)
    git(clone, *identity, "-c", "commit.gpgsign=false", "commit", "-m", "Update fixture B")
    second = git(clone, "rev-parse", "HEAD").decode("ascii").strip()
    runtime = out / "runtime-manifest.json"
    native = _installed_native if sys.platform == "win32" else None
    runtime.write_bytes(_release_runtime(clone, first, native=native).to_json().encode("ascii"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(packager, "build_web", _build_update_web)
        a, b = (
            Request(path, packager.package(clone, rev, path, runtime), rev)
            for path, rev in ((out / "a.zip", first), (out / "b.zip", second))
        )
    runner = out / "runner"
    with ZipFile(a.archive) as archive:
        longest = max(len(name.encode("utf-16-le")) // 2 for name in archive.namelist())
        assert MAX_ROOT - len("/.check/w") + len("/releases/") + 16 + 1 + longest <= 259
        archive.extractall(runner)
    return a, b, runner / "windows/update.py"


@pytest.fixture
def home(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    with TemporaryDirectory(prefix="S5 é ") as temp:
        base = Path(temp).resolve()
        monkeypatch.setenv("LOCALAPPDATA", str(base))
        install = base / "home"
        workspace, accounts = install / "w", install / "a"
        _record(workspace, "finished")
        with closing(store.open_db(accounts)) as db:
            store.ensure_local_admin(db, "Synthetic Analyst", now=datetime.now(UTC))
        settings = {
            "version": bootstrap.BOOTSTRAP_VERSION,
            "workspace_root": str(workspace),
            "accounts_directory": str(accounts),
        }
        (install / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        (install / "python-path.txt").write_text(sys.executable + "\n", encoding="utf-8")
        yield install


def _record(workspace: Path, status: runs.Status) -> None:
    stamp, run_id = "2026-12-21T12:00:00Z", "20261221-120000-01"
    record = runs.Record(run_id, "credit_snapshot", "Synthetic Group", status, stamp, prepared=True)
    runs.save(ensure_layout(workspace), record)


def _seed(home: Path, request: Request) -> VerifiedRelease:
    receipt = verify_archive(request.archive, request.digest, request.revision)
    pair = _pair(receipt)
    tree = home / "releases" / str(pair["release_folder"])
    with ZipFile(request.archive) as bundle:
        bundle.extractall(tree)
    verify_staged(tree, receipt)
    archives = tree.parent / ".archives"
    archives.mkdir()
    shutil.copyfile(request.archive, archives / f"{request.digest}.zip")
    for name in ("bootstrap.py", _CMD):
        shutil.copyfile(tree / "windows" / name, home / name)
    _publish(home, pair)
    return receipt


def _state(home: Path) -> dict[Path, bytes]:
    files = [home / "settings.json", home / "python-path.txt"]
    files.extend(p for folder in ("w", "a") for p in (home / folder).rglob("*") if p.is_file())
    return {path: path.read_bytes() for path in files}


def _args(home: Path, request: Request | None) -> list[str]:
    prefix = ["--home", str(home)]
    if request is None:
        return [*prefix, "rollback"]
    return [*prefix, "apply", str(request.archive), request.digest, request.revision]


def _run(home: Path, request: Request | None, script: Path) -> subprocess.CompletedProcess[bytes]:
    argv = [sys.executable, "-I", "-B", str(script), *_args(home, request)]
    return subprocess.run(argv, capture_output=True, timeout=_TIMEOUT, check=False)


def _active(home: Path, request: Request) -> Path:
    pair = bootstrap.read_pair(home)
    assert pair["archive_sha256"] == request.digest
    return bootstrap._entry(home, str(pair["release_folder"])).parents[1]


def _refused(home: Path, req: Request, script: Path, message: bytes) -> None:
    result = _run(home, req, script)
    assert result.returncode == 2 and message in result.stderr, result.stderr
    assert str(home).encode() not in result.stderr


@pytest.mark.parametrize("fault", ["asset", "missing", "exe", "mixed", "digest", "launcher"])
def test_bad_archive(home: Path, releases: Releases, fault: str) -> None:
    a, b, script = releases
    receipt = _seed(home, a)
    before = _state(home)
    names = {"asset": _FRONT, "mixed": _ENTRY, "launcher": f"windows/{_CMD}"}
    req = Request(b.archive, a.digest, b.revision)
    message = b"failed verification"
    if fault != "digest":
        bad = home / "bad.zip"
        with ZipFile(b.archive) as source, ZipFile(bad, "w") as dest:
            manifests = {archives.RELEASE_MANIFEST, archives.RUNTIME_MANIFEST}
            omitted = {"missing": {_FRONT}, "launcher": manifests}
            for name in sorted(set(source.namelist()) - omitted.get(fault, set())):
                extra = b"\n" if name == names.get(fault) else b""
                dest.writestr(name, source.read(name) + extra)
            if fault == "exe":
                dest.writestr("unexpected.exe", b"MZ")
        if fault == "launcher":
            packager.add_release_metadata(
                bad, script.parents[1] / archives.RUNTIME_MANIFEST, b.revision
            )
            message = b"separate offline provisioning"
        req = Request(bad, _sha(bad.read_bytes()), b.revision)
    _refused(home, req, script, message)
    verify_staged(_active(home, a), receipt)
    assert _state(home) == before


def test_first_refusals_and_busy(home: Path, releases: Releases) -> None:
    a, b, script = releases
    unknown = home / ".check/unknown"
    unknown.parent.mkdir()
    unknown.touch()
    with locked(home / "w/_engine/watcher.lock", "test watcher", create=True):
        _refused(home, a, script, b"Close it first")
    unknown.unlink()
    (home / "bootstrap.py").write_bytes(b"foreign launcher")
    _refused(home, a, script, b"separate offline provisioning")
    assert not unknown.parent.exists() and not (home / "active-pair.json").exists()
    _seed(home, a)
    busy = {"update.lock": b"An update is in progress", "test.lease": b"Let the run finish"}
    for name, message in busy.items():
        with locked(home / ".leases" / name, "test owner", create=True):
            _refused(home, b, script, message)
    slot, check, other = (home / name for name in (".s5-stale", ".check", ".s5-other"))
    for folder in (slot, check, other):
        folder.mkdir()
    for folder in (slot, check):
        (folder / ".owner").write_bytes(b"Credit OS S5 staging\n")
    _record(home / "w", "queued")
    _refused(home, b, script, b"Work is queued")
    assert not slot.exists() and not check.exists() and other.is_dir()
    check.mkdir()
    (check / ".owner").write_bytes(b"Credit OS S5 staging")
    _refused(home, b, script, b"Work is queued")
    assert not check.exists()
    _active(home, a)
    long_home = home / ("x" * max(1, MAX_ROOT - len(str(home / ".check/w"))))
    long_home.mkdir()
    _refused(long_home, a, script, b"installation folder's path is too long")
    assert not list(long_home.iterdir())


def test_interrupted_marker(home: Path, releases: Releases) -> None:
    old, new = (_pair(verify_archive(r.archive, r.digest, r.revision)) for r in releases[:2])
    final = new | {"previous": old}
    states = ((old, old), (final | {"pending": old}, old), (old, old), (final, final))
    for marker, expected in states:
        _publish(home, marker)
        assert bootstrap.read_pair(home) == expected


@contextmanager
def _paused(
    home: Path, req: Request, script: Path, phase: str
) -> Iterator[tuple[subprocess.Popen[bytes], Path]]:
    gate = home / f"ready-{phase}"
    argv = [sys.executable, "-I", "-B", "-c", _BARRIER, str(script), phase, str(gate)]
    with subprocess.Popen([*argv, *_args(home, req)], stdout=subprocess.PIPE) as process:
        try:
            deadline = time.monotonic() + _TIMEOUT
            while not gate.exists():
                assert process.poll() is None and time.monotonic() < deadline, phase
                time.sleep(0.02)
            yield process, gate.with_suffix(".go")
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)


@_WIN
@pytest.mark.parametrize("phase", ["before", "pending", "after", "failed", "promote"])
def test_interruption(home: Path, releases: Releases, phase: str) -> None:
    a, b, script = releases
    if phase != "promote":
        _seed(home, a)
    active = b if phase == "after" else a
    with _paused(home, b, script, "pending" if phase == "failed" else phase) as (process, resume):
        if phase == "promote":
            assert not (home / "active-pair.json").exists()
        else:
            _active(home, active)
        if phase == "pending":
            _refused(home, b, script, b"An update is in progress")
        if phase == "failed":
            page = home / "releases" / b.digest[:16] / _FRONT
            saved = page.rename(home / "saved-front.html")
            resume.touch()
            assert process.wait(timeout=_TIMEOUT) == 2
            saved.rename(page)
            assert b'"pending"' not in (home / "active-pair.json").read_bytes()
    if phase != "promote":
        _active(home, active)
    assert _run(home, b, script).returncode == 0
    _active(home, b)
    assert not (home / ".check").exists()


@_WIN
def test_first_apply_repeat_and_rollback(home: Path, releases: Releases) -> None:
    a, b, script = releases
    before = _state(home)
    assert _run(home, a, script).returncode == 0
    root = _active(home, a)
    shortcut = (home / _CMD).read_bytes()
    assert b"\r\n" in shortcut and shortcut == (root / "windows" / _CMD).read_bytes()
    with _paused(home, b, script, "pending") as (process, resume):
        (slot,) = home.glob(".s5-*")
        with (slot / ".owner").open("rb"):
            resume.touch()
            stdout, _ = process.communicate(timeout=_TIMEOUT)
        assert process.returncode == 0 and b"Temporary files remain" in stdout and slot.is_dir()
    root = _active(home, b)
    assert b"update fixture B" in (root / _PROMPT).read_bytes()
    marker = home / "active-pair.json"
    saved = marker.read_bytes()
    assert _run(home, b, script).stdout.strip() == b"Already active."
    assert not slot.exists() and marker.read_bytes() == saved and _state(home) == before
    assert _TITLE + b" B</title>" in (root / _FRONT).read_bytes()
    assert _run(home, None, script).returncode == 0
    assert _TITLE + b"</title>" in (_active(home, a) / _FRONT).read_bytes()
    assert (home / _CMD).read_bytes() == shortcut
    assert _state(home) == before

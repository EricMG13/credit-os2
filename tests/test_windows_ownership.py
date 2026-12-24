"""Exercise installation ownership with real processes and kernel locks."""

from __future__ import annotations

import json
import os
import runpy
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path

import pytest

from windows.bootstrap import ACTIVE_PAIR_VERSION
from windows.ownership import LeaseRefused, hold_writer, prove_idle, update_owner

_REPO = Path(__file__).resolve().parents[1]
_LAUNCHER = Path("src/deploy_workflow/owners/cpos_launch.py")
_DIGEST = "a" * 64
_TIMEOUT = 30


def _marker(release: Path, digest: str = _DIGEST) -> None:
    pair = {
        "version": ACTIVE_PAIR_VERSION,
        "release_folder": release.name,
        "source_revision": "b" * 40,
        "archive_sha256": digest,
        "runtime_identity": "c" * 64,
        "interpreter": sys.executable,
    }
    (release.parents[1] / "active-pair.json").write_text(json.dumps(pair), encoding="utf-8")


@pytest.fixture
def release(tmp_path: Path) -> Path:
    path = tmp_path.resolve() / "Install home" / "releases" / "Release A"
    path.mkdir(parents=True)
    _marker(path)
    return path


def _environment() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("CREDIT_OS_INSTALL_LEASE_PAIR", None)
    env.pop("DEPLOY_WORKFLOW_PID_FILE", None)
    env["PYTHONPATH"] = os.pathsep.join((str(_REPO / "src"), str(_REPO)))
    return env


def _wait_for(path: Path) -> None:
    deadline = time.monotonic() + _TIMEOUT
    while not path.exists():
        assert time.monotonic() < deadline, f"Timed out waiting for {path}"
        time.sleep(0.05)


def _command(mode: str, release: Path) -> list[str]:
    return [sys.executable, "-B", __file__, mode, str(release)]


@contextmanager
def _worker(mode: str, release: Path) -> Iterator[subprocess.Popen[bytes]]:
    process = subprocess.Popen(_command(mode, release), env=_environment())
    try:
        _wait_for(release / "ready")
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=_TIMEOUT)


def _assert_busy(home: Path) -> None:
    with update_owner(home), pytest.raises(LeaseRefused, match="Credit OS or a run is still open"):
        prove_idle(home)


@pytest.mark.parametrize("mode", ["owner", "writer", "killed"])
def test_ownership_blocks_until_its_process_exits(release: Path, mode: str) -> None:
    home = release.parents[1]
    with _worker("writer" if mode == "killed" else mode, release) as process:
        if mode == "owner":
            with pytest.raises(LeaseRefused, match="An update is in progress"), update_owner(home):
                pytest.fail("a second updater took ownership")
        else:
            _assert_busy(home)
            assert len(list((home / ".leases").glob("*.lease"))) == 1
        if mode == "killed":
            process.kill()
        else:
            (release / "stop").touch()
        assert (process.wait(timeout=_TIMEOUT) != 0) == (mode == "killed")
    with update_owner(home):
        prove_idle(home)
        assert list((home / ".leases").iterdir()) == [home / ".leases/update.lock"]


def test_launcher_child_retains_its_own_lease_after_parent_exits(release: Path) -> None:
    home = release.parents[1]
    launcher = release / _LAUNCHER
    launcher.parent.mkdir(parents=True)
    shutil.copyfile(_REPO / _LAUNCHER, launcher)
    try:
        with _worker("parent", release) as parent:
            assert parent.wait(timeout=_TIMEOUT) == 0
        _assert_busy(home)
    finally:
        (release / "stop").touch()
    deadline = time.monotonic() + _TIMEOUT
    while True:
        with update_owner(home):
            try:
                prove_idle(home)
            except LeaseRefused as error:
                assert str(error).startswith("Credit OS or a run is still open")
            else:
                return
        assert time.monotonic() < deadline, "The child did not release its lease"
        time.sleep(0.05)


@pytest.mark.parametrize(
    ("folder", "digest"),
    [("Release B", _DIGEST), ("Release A", "d" * 64)],
)
def test_changed_active_marker_refuses_writer(release: Path, folder: str, digest: str) -> None:
    _marker(release.with_name(folder), digest)
    with pytest.raises(LeaseRefused, match="The selected release changed"):
        hold_writer(release, _DIGEST)
    with update_owner(release.parents[1]):
        prove_idle(release.parents[1])


def test_launcher_without_context_and_stale_leases(release: Path) -> None:
    home = release.parents[1]
    subprocess.run(
        [sys.executable, "-B", str(_REPO / _LAUNCHER), "--help"],
        cwd=release,
        env=_environment(),
        stdout=subprocess.DEVNULL,
        timeout=_TIMEOUT,
        check=True,
    )
    lock = home / ".leases/update.lock"
    assert not lock.parent.exists()
    with update_owner(home):
        assert lock.is_file()
        prove_idle(home)
    stale = lock.with_name("old.lease")
    stale.touch()
    lock.unlink()
    with update_owner(home):
        assert lock.is_file()
        assert not stale.exists()
        prove_idle(home)


def _run_worker(mode: str, release: Path) -> None:
    if mode == "child":
        launcher = release / _LAUNCHER
        sys.argv = [str(launcher), "--help"]
        with pytest.raises(SystemExit) as result:
            runpy.run_path(str(launcher), run_name="__main__")
        assert result.value.code == 0
    elif mode != "owner":
        hold_writer(release, _DIGEST)
        hold_writer(release, _DIGEST)
        if mode == "parent":
            child = subprocess.Popen(_command("child", release), stdout=subprocess.DEVNULL)
            _wait_for(release / "ready")
            assert child.poll() is None
            return
    owner = update_owner(release.parents[1]) if mode == "owner" else nullcontext()
    with owner:
        (release / "ready").touch()
        _wait_for(release / "stop")


if __name__ == "__main__":
    _run_worker(sys.argv[1], Path(sys.argv[2]))

"""Apply or roll back a routine Windows release from an independently approved archive."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import mkdtemp
from typing import cast
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from deploy_vii import platform_io
from deploy_vii.runtime.manifest import RuntimeContractError, read_manifest
from deploy_vii.runtime.release_archive import (
    MAX_ARCHIVE_BYTES,
    RUNTIME_MANIFEST,
    VerifiedRelease,
    _raise_walk_error,
    _sha,
    verify_archive,
    verify_staged,
)
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import MAX_ROOT, check_root
from react_frontend.market import MarketStoreCorrupt
from windows import bootstrap, update_state
from windows.ownership import LeaseRefused, directory, is_reparse_point, prove_idle, update_owner

_PROVISION = "This installation or release needs separate offline provisioning."
_INVALID_ARCHIVE = "The release archive failed verification. Obtain the approved archive again."
_INVALID_TREE = "A release tree failed verification. Ask the maintainer to restore it."
_EXTRA_FILES = (
    "The release folder holds files that are not part of the release. Move them "
    "out of the releases folder, then run the command again."
)
_CHECK = "The startup check failed. Ask the maintainer to check the release and stopped state."
_PATH_TOO_LONG = "The installation folder's path is too long. Use a shorter path."
_CHECK_FOLDER = ".check"
_OWNED = b"Credit OS S5 staging\n"
_MARKER = "active-pair.json"
_ENTRY = "react_frontend/windows_entry.py"
_LAUNCHERS = ("bootstrap.py", "Start Credit OS.cmd")
_HERE = Path(__file__).resolve().parent


class UpdateRefused(ValueError):
    """An update failure with a path-free operator message."""


@dataclass(frozen=True)
class Request:
    archive: Path
    digest: str
    revision: str


def _verified(request: Request) -> VerifiedRelease:
    try:
        return verify_archive(request.archive, request.digest, request.revision)
    except RuntimeContractError as error:
        raise UpdateRefused(_PROVISION) from error
    except (OSError, ValueError, RecursionError) as error:
        raise UpdateRefused(_INVALID_ARCHIVE) from error


def _verify_tree(root: Path, receipt: VerifiedRelease) -> None:
    try:
        verify_staged(directory(root), receipt)
    except (OSError, ValueError) as error:
        raise UpdateRefused(_INVALID_TREE) from error


def _retained(home: Path, pair: dict[str, object]) -> Request:
    digest = cast(str, pair["archive_sha256"])
    archive = directory(home / "releases" / ".archives") / f"{digest}.zip"
    return Request(archive, digest, cast(str, pair["source_revision"]))


def _same_launchers(left: Path, right: Path, *, partial: bool = False) -> bool:
    for name in _LAUNCHERS:
        path, other = left / name, right / name
        if partial and not os.path.lexists(path):
            continue
        if not path.is_file(follow_symlinks=False) or path.read_bytes() != other.read_bytes():
            return False
    return True


def _installed(home: Path, current: dict[str, object]) -> dict[str, object]:
    bootstrap._interpreter(home, current)
    receipt = _verified(_retained(home, current))
    digests = {name: digest for name, _, digest in receipt.inventory}
    if (
        receipt.runtime_identity != current["runtime_identity"]
        or not _same_launchers(home, _HERE)
        or any(_sha((home / n).read_bytes()) != digests.get(f"windows/{n}") for n in _LAUNCHERS)
    ):
        raise UpdateRefused(_PROVISION)
    return current


def _current(home: Path) -> dict[str, object] | None:
    if os.path.lexists(home / _MARKER):
        return _installed(home, bootstrap.read_pair(home))
    if os.path.lexists(releases := home / "releases"):
        for path in directory(releases).iterdir():
            if not re.fullmatch(r"\.archives|[0-9a-f]{16}", path.name):
                raise UpdateRefused(_PROVISION)
            directory(path)
    if not _same_launchers(home, _HERE, partial=True):
        raise UpdateRefused(_PROVISION)
    return None


def _discard(slot: Path) -> None:
    marker = slot / ".owner"
    for remaining in range(39, -1, -1):
        try:
            for path in slot.iterdir():
                if path == marker:
                    continue
                if path.is_dir(follow_symlinks=False):
                    shutil.rmtree(path)
                else:
                    path.unlink()
            marker.unlink()
            try:
                slot.rmdir()
            except OSError:
                marker.write_bytes(_OWNED)
                raise
            return
        except PermissionError:
            if not remaining:
                raise
            time.sleep(0.05)


def _clean_staging(home: Path) -> None:
    for slot in (*home.glob(".s5-*"), *home.glob(_CHECK_FOLDER)):
        info = slot.lstat()
        if not stat.S_ISDIR(info.st_mode) or is_reparse_point(info):
            continue
        marker = slot / ".owner"
        if not marker.is_file(follow_symlinks=False):
            if slot.name == _CHECK_FOLDER and not any(slot.iterdir()):
                slot.rmdir()
            continue
        info = marker.lstat()
        if not stat.S_ISREG(info.st_mode) or is_reparse_point(info) or info.st_nlink != 1:
            continue
        if slot.name == _CHECK_FOLDER and list(slot.iterdir()) == [marker]:
            marker.unlink()
            slot.rmdir()
        elif info.st_size == len(_OWNED) and marker.read_bytes() == _OWNED:
            _discard(slot)


def _extract(home: Path, request: Request, receipt: VerifiedRelease, launchers: Path) -> Path:
    with request.archive.open("rb") as source:
        data = source.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES or _sha(data) != receipt.archive_sha256:
        raise UpdateRefused(_INVALID_ARCHIVE)
    with ZipFile(BytesIO(data)) as bundle:
        for name in _LAUNCHERS:
            if bundle.read(f"windows/{name}") != (launchers / name).read_bytes():
                raise UpdateRefused(_PROVISION)
        tree = Path(mkdtemp(prefix=".s5-", dir=home)) / "tree"
        (tree.parent / ".owner").write_bytes(_OWNED)
        (tree.parent / "release.zip").write_bytes(data)
        bundle.extractall(tree)
    _verify_tree(tree, receipt)
    return tree


def _promote(home: Path, tree: Path, receipt: VerifiedRelease) -> Path:
    for path in (tree.parent / "release.zip", *(tree / name for name, _, _ in receipt.inventory)):
        with path.open("r+b") as handle:
            os.fsync(handle.fileno())
    releases = home / "releases"
    releases.mkdir(exist_ok=True)
    if os.path.lexists(destination := directory(releases) / receipt.archive_sha256[:16]):
        existing_files = {
            (folder / name).relative_to(destination).as_posix()
            for folder, _, names in directory(destination).walk(on_error=_raise_walk_error)
            for name in names
        }
        if existing_files - {name for name, _, _ in receipt.inventory}:
            raise UpdateRefused(_EXTRA_FILES)
        platform_io.replace(directory(destination), tree.parent / "replaced")
    platform_io.replace(tree, destination)
    archive = releases / ".archives" / f"{receipt.archive_sha256}.zip"
    archive.parent.mkdir(exist_ok=True)
    directory(archive.parent)
    platform_io.replace(tree.parent / "release.zip", archive)
    platform_io.fsync_directory(archive.parent)
    platform_io.fsync_directory(releases)
    return destination


def _probe(root: Path, check: Path, pair: dict[str, object], settings: dict[str, object]) -> None:
    check.mkdir(mode=0o700)
    (check / ".owner").write_bytes(_OWNED)
    copied = update_state.copy_state(check, settings)
    schema = read_manifest(root / RUNTIME_MANIFEST).declaration.data_schema
    try:
        before = update_state.database_shapes(check, schema, prepare=True)
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
        env.update(TEMP=str(check), TMP=str(check), LOCALAPPDATA=str(check))
        payload = json.dumps({"settings": copied, "pair": pair}).encode("ascii")
        argv = [sys.executable, "-I", "-B", str(root / _ENTRY), "--update-check"]
        subprocess.run(
            argv, cwd=check, env=env, input=payload, capture_output=True, timeout=45, check=True
        )
        after = update_state.database_shapes(check, schema)
    except (OSError, subprocess.SubprocessError) as error:
        raise UpdateRefused(_CHECK) from error
    except (MarketStoreCorrupt, sqlite3.Error, update_state.StateRefused) as error:
        raise UpdateRefused(_PROVISION) from error
    if any(after.get(path) != shape for path, shape in before.items()):
        raise UpdateRefused(_PROVISION)


def _publish(home: Path, pair: dict[str, object]) -> None:
    platform_io.write_atomic(home / _MARKER, json.dumps(pair, sort_keys=True) + "\n", sync=True)


def _pair(receipt: VerifiedRelease) -> dict[str, object]:
    return {
        "version": bootstrap.ACTIVE_PAIR_VERSION,
        "interpreter": sys.executable,
        "release_folder": receipt.archive_sha256[:16],
        "source_revision": receipt.revision,
        "archive_sha256": receipt.archive_sha256,
        "runtime_identity": receipt.runtime_identity,
    }


def _activate(
    home: Path,
    request: Request,
    receipt: VerifiedRelease,
    settings: dict[str, object],
    current: dict[str, object] | None,
) -> str:
    pair, check = _pair(receipt), home / _CHECK_FOLDER
    bootstrap._interpreter(home, pair)
    tree = _extract(home, request, receipt, _HERE if current is None else home)
    _probe(tree, check, pair, settings)
    _discard(check)
    root = _promote(home, tree, receipt)
    _verify_tree(root, receipt)
    if current is None:
        for name in _LAUNCHERS:
            with open(shutil.copyfile(root / "windows" / name, tree.parent / name), "r+b") as copy:
                if copy.read() != (root / "windows" / name).read_bytes():
                    raise UpdateRefused(_PROVISION)
                os.fsync(copy.fileno())
            platform_io.replace(tree.parent / name, home / name)
    else:
        pair["previous"] = {key: value for key, value in current.items() if key != "previous"}
        _publish(home, pair | {"pending": current})
    try:
        if current is not None:
            _probe(root, check, pair, settings)
        _verify_tree(root, receipt)
        _publish(home, pair)
    except (OSError, ValueError, BadZipFile):
        if current is not None:
            _publish(home, current)
        raise
    try:
        if current is not None:
            _discard(check)
        _discard(tree.parent)
    except OSError:
        return "Release activated. Temporary files remain. The next update will try to remove them."
    return "Release activated."


def apply(home: Path, request: Request | None) -> str:
    if len(str(home / _CHECK_FOLDER / "w")) > MAX_ROOT:
        raise UpdateRefused(_PATH_TOO_LONG)
    home = directory(home)
    settings = bootstrap._read_settings(home)
    workspace = check_root(update_state._settings_directory(settings, "workspace_root"))
    accounts = update_state._settings_directory(settings, "accounts_directory")
    if sys.platform == "win32":
        account_store._check_windows_folder(accounts)
    if any(home.is_relative_to(path) for path in (workspace, accounts)):
        raise UpdateRefused(_PROVISION)
    with update_owner(home):
        _clean_staging(home)
        prove_idle(home)
        current = _current(home)
        with update_state.watcher_guard(workspace):
            update_state.check_work(workspace)
            if request is None:
                if current is None or "previous" not in current:
                    message = "No previous release is recorded."
                    raise UpdateRefused(f"{message} Select an approved archive to apply.")
                request = _retained(home, cast(dict[str, object], current["previous"]))
            receipt = _verified(request)
            longest = max(len(name.encode("utf-16-le")) // 2 for name, _, _ in receipt.inventory)
            # The final root is longer than the mkdtemp root, including its eight-character suffix.
            root = home / "releases" / receipt.archive_sha256[:16]
            if len(str(root).encode("utf-16-le", "surrogatepass")) // 2 + 1 + longest > 259:
                raise UpdateRefused(_PATH_TOO_LONG)
            scripts = (*_LAUNCHERS, "ownership.py", "update.py", "update_state.py")
            needed = {_ENTRY, *(f"windows/{name}" for name in scripts)}
            if not needed <= {name for name, _, _ in receipt.inventory}:
                raise UpdateRefused(_PROVISION)
            if current is not None:
                if receipt.runtime_identity != current["runtime_identity"]:
                    raise UpdateRefused(_PROVISION)
                if receipt.archive_sha256 == current["archive_sha256"]:
                    _verify_tree(home / "releases" / cast(str, current["release_folder"]), receipt)
                    return "Already active."
                if root == root.with_name(cast(str, current["release_folder"])):
                    raise UpdateRefused(_PROVISION)
            return _activate(home, request, receipt, settings, current)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", required=True, type=Path)
    operations = parser.add_subparsers(dest="operation", required=True)
    install = operations.add_parser("apply")
    install.add_argument("archive", type=Path)
    for name in ("sha256", "revision"):
        install.add_argument(name)
    operations.add_parser("rollback")
    args = parser.parse_args()
    if not (sys.flags.isolated and sys.dont_write_bytecode):
        parser.exit(2, "Run the updater with the managed interpreter and -I -B.\n")
    request = Request(args.archive, args.sha256, args.revision) if "archive" in args else None
    refusals = (UpdateRefused, LeaseRefused, update_state.StateRefused, bootstrap.StartRefused)
    try:
        print(apply(Path(os.path.abspath(args.home)), request))
    except refusals as error:
        parser.exit(2, f"{error}\n")
    except (BadZipFile, OSError, ValueError) as error:
        detail = type(error).__name__
        parser.exit(2, f"Update stopped ({detail}). Check the installation and try again.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

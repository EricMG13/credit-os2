"""Apply or roll back a routine Windows release from an independently approved archive."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from dataclasses import dataclass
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
_CHECK = "The startup check failed. Ask the maintainer to check the release and stopped state."
_PATH_TOO_LONG = "The installation folder's path is too long. Use a shorter path."
_CHECK_FOLDER = ".check"
_OWNED = b"Credit OS S5 staging\n"
_MARKER = "active-pair.json"
_ENTRY = "react_frontend/windows_entry.py"
_LAUNCHERS = ("bootstrap.py", "Start Credit OS.cmd")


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
    archive = home / "releases" / ".archives" / f"{digest}.zip"
    directory(archive.parent)
    return Request(archive, digest, cast(str, pair["source_revision"]))


def _installed(home: Path, current: dict[str, object]) -> None:
    bootstrap._interpreter(home, current)
    root = home / "releases" / cast(str, current["release_folder"])
    receipt = _verified(_retained(home, current))
    _verify_tree(root, receipt)
    paths = (root / "windows/bootstrap.py", home / "bootstrap.py", Path(bootstrap.__file__))
    if (
        receipt.runtime_identity != current["runtime_identity"]
        or not all(path.is_file() for path in paths)
        or len({path.read_bytes() for path in paths}) != 1
    ):
        raise UpdateRefused(_PROVISION)


def _current(home: Path) -> dict[str, object] | None:
    if os.path.lexists(home / _MARKER):
        current = bootstrap.read_pair(home)
        _installed(home, current)
        return current
    releases = home / "releases"
    if any(os.path.lexists(home / name) for name in _LAUNCHERS) or (
        os.path.lexists(releases) and any(directory(releases).iterdir())
    ):
        raise UpdateRefused(_PROVISION)
    return None


def _discard(slot: Path) -> None:
    # Retain the ownership mark if removal fails, so the next operation can retry.
    marker = slot / ".owner"
    for path in slot.iterdir():
        if path == marker:
            continue
        if path.is_dir(follow_symlinks=False):
            shutil.rmtree(path)
        else:
            path.unlink()
    marker.unlink(missing_ok=True)
    slot.rmdir()


def _owned(slot: Path) -> bool:
    info = slot.lstat()
    if not stat.S_ISDIR(info.st_mode) or is_reparse_point(info):
        return False
    marker = slot / ".owner"
    if not marker.is_file(follow_symlinks=False):
        return False
    info = marker.lstat()
    if is_reparse_point(info) or info.st_nlink != 1 or info.st_size != len(_OWNED):
        return False
    return marker.read_bytes() == _OWNED


def _extract(slot: Path, request: Request, receipt: VerifiedRelease) -> Path:
    archive = slot / "release.zip"
    with request.archive.open("rb") as source:
        data = source.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) > MAX_ARCHIVE_BYTES:
        raise UpdateRefused(_INVALID_ARCHIVE)
    archive.write_bytes(data)
    del data
    _verified(Request(archive, request.digest, request.revision))
    tree = slot / "tree"
    with ZipFile(archive) as bundle:
        bundle.extractall(tree)
    _verify_tree(tree, receipt)
    return tree


def _release_folder(receipt: VerifiedRelease) -> str:
    return receipt.archive_sha256[:16]


def _promote(home: Path, tree: Path, receipt: VerifiedRelease) -> Path:
    releases = home / "releases"
    releases.mkdir(exist_ok=True)
    destination = directory(releases) / _release_folder(receipt)
    if not os.path.lexists(destination):
        platform_io.replace(tree, destination)
    archive = releases / ".archives" / f"{receipt.archive_sha256}.zip"
    archive.parent.mkdir(exist_ok=True)
    directory(archive.parent)
    if os.path.lexists(archive):
        _verified(Request(archive, receipt.archive_sha256, receipt.revision))
    else:
        platform_io.replace(tree.parent / "release.zip", archive)
    platform_io.fsync_directory(archive.parent)
    platform_io.fsync_directory(releases)
    return destination


def _probe(root: Path, check: Path, pair: dict[str, object], settings: dict[str, object]) -> None:
    check.mkdir(mode=0o700)
    try:
        (check / ".owner").write_bytes(_OWNED)
        copied = update_state.copy_state(check, settings)
        schema = read_manifest(root / RUNTIME_MANIFEST).declaration.data_schema
        try:
            before = update_state.database_shapes(check, schema, prepare=True)
            env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
            env.update(TEMP=str(check), TMP=str(check), LOCALAPPDATA=str(check))
            payload = json.dumps({"settings": copied, "pair": pair}).encode("ascii")
            subprocess.run(
                [sys.executable, "-I", "-B", str(root / _ENTRY), "--update-check"],
                cwd=check,
                env=env,
                input=payload,
                capture_output=True,
                timeout=45,
                check=True,
            )
            after = update_state.database_shapes(check, schema)
        except (OSError, subprocess.SubprocessError) as error:
            raise UpdateRefused(_CHECK) from error
        except (MarketStoreCorrupt, sqlite3.Error, update_state.StateRefused) as error:
            raise UpdateRefused(_PROVISION) from error
        if any(after.get(path) != shape for path, shape in before.items()):
            raise UpdateRefused(_PROVISION)
    finally:
        _discard(check)


def _publish(home: Path, pair: dict[str, object]) -> None:
    platform_io.write_atomic(home / _MARKER, json.dumps(pair, sort_keys=True) + "\n", sync=True)


def _pair(receipt: VerifiedRelease) -> dict[str, object]:
    return {
        "version": bootstrap.ACTIVE_PAIR_VERSION,
        "interpreter": sys.executable,
        "release_folder": _release_folder(receipt),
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
) -> None:
    pair = _pair(receipt)
    bootstrap._interpreter(home, pair)
    slot, check = Path(mkdtemp(prefix=".s5-", dir=home)), home / _CHECK_FOLDER
    pending = False
    try:
        (slot / ".owner").write_bytes(_OWNED)
        tree = _extract(slot, request, receipt)
        if (tree / "windows/bootstrap.py").read_bytes() != Path(bootstrap.__file__).read_bytes():
            raise UpdateRefused(_PROVISION)
        _probe(tree, check, pair, settings)
        root = _promote(home, tree, receipt)
        _verify_tree(root, receipt)
        if current is None:
            for name in _LAUNCHERS:
                shutil.copyfile(root / "windows" / name, slot / name)
            for name in _LAUNCHERS:
                platform_io.replace(slot / name, home / name)
        else:
            previous = {key: value for key, value in current.items() if key != "previous"}
            pair = pair | {"previous": previous}
            _publish(home, pair | {"pending": current})
            pending = True
            _probe(root, check, pair, settings)
        _discard(slot)
        _verify_tree(root, receipt)
        _publish(home, pair)
    except (OSError, ValueError, BadZipFile):
        if pending and current is not None:
            _publish(home, current)
        raise
    finally:
        if slot.exists():
            _discard(slot)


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
        for slot in (*home.glob(".s5-*"), *home.glob(_CHECK_FOLDER)):
            if _owned(slot):
                _discard(slot)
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
            # mkdtemp adds eight characters to the ".s5-" prefix.
            roots = (home / "releases" / _release_folder(receipt), home / ".s5-xxxxxxxx/tree")
            if any(
                len(str(root).encode("utf-16-le", "surrogatepass")) // 2 + 1 + longest > 259
                for root in roots
            ):
                raise UpdateRefused(_PATH_TOO_LONG)
            names = {name for name, _, _ in receipt.inventory}
            needed = {_ENTRY, "windows/ownership.py", *(f"windows/{name}" for name in _LAUNCHERS)}
            if not needed <= names:
                raise UpdateRefused(_PROVISION)
            if current is not None and receipt.runtime_identity != current["runtime_identity"]:
                raise UpdateRefused(_PROVISION)
            if current is not None and receipt.archive_sha256 == current["archive_sha256"]:
                return "Already active."
            _activate(home, request, receipt, settings, current)
            return "Release activated."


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
    request = (
        Request(args.archive, args.sha256, args.revision) if args.operation == "apply" else None
    )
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

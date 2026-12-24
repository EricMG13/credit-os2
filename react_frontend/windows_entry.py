"""Isolated release entry for the stable Windows bootstrap."""

from __future__ import annotations

import errno
import json
import os
import socket
import sys
import traceback
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

if TYPE_CHECKING:
    from deploy_vii.runtime.manifest import RuntimeManifest
    from deploy_vii.runtime.readiness import PackageReadiness


class _Settings(TypedDict):
    version: int
    workspace_root: str
    accounts_directory: str
    port: NotRequired[int]
    ocr: NotRequired[dict[str, str]]
    copilot_preflight: NotRequired[bool]


class _Pair(TypedDict):
    version: int
    source_revision: str
    runtime_identity: str
    archive_sha256: str


class _Launch(TypedDict):
    settings: _Settings
    pair: _Pair


class StartRefused(ValueError):
    """A path-free reason and one next action."""


def _read_runtime(root: Path, launch: _Launch) -> RuntimeManifest:
    from deploy_vii.runtime.manifest import ACTIVE_PAIR_VERSION, BOOTSTRAP_VERSION, read_manifest
    from deploy_vii.runtime.release_archive import RUNTIME_MANIFEST

    pair = launch["pair"]
    if launch["settings"]["version"] != BOOTSTRAP_VERSION or pair["version"] != ACTIVE_PAIR_VERSION:
        raise StartRefused("The release needs a supported bootstrap. Restore the verified pair.")
    try:
        revision = (root / "SOURCE-COMMIT.txt").read_bytes()
        manifest = read_manifest(root / RUNTIME_MANIFEST)
    except (OSError, ValueError) as error:
        message = "The runtime manifest is unreadable. Restore the verified pair."
        raise StartRefused(message) from error
    if revision != f"{pair['source_revision']}\n".encode("ascii"):
        raise StartRefused("The source revision differs from the active pair. Restore the pair.")
    if manifest.identity != pair["runtime_identity"]:
        raise StartRefused("The runtime manifest identity differs. Restore the verified pair.")
    return manifest


def _package_failure(packages: dict[str, PackageReadiness]) -> str:
    from deploy_vii.runtime.readiness import _package_ready

    for name in sorted(packages, key=lambda name: (name != "pydantic-core", name)):
        package = packages[name]
        if not _package_ready(package):
            return f"{name} ({package.issue})"
    return "SQLite FTS5"


def require_runtime(manifest: RuntimeManifest, root: Path) -> None:
    from deploy_vii.runtime.readiness import preflight

    try:
        report = preflight(manifest, release_root=root)
    except (OSError, ValueError) as error:
        raise StartRefused(
            "The runtime requirements or data schema differ from the release contract. "
            "Restore the verified pair."
        ) from error
    if report.offline_ready:
        return
    capability = _package_failure(report.packages) if report.interpreter_matches else "interpreter"
    raise StartRefused(f"Offline preflight refused {capability}. Restore the verified runtime.")


def require_ui(root: Path) -> None:
    from deploy_vii.runtime.release_archive import REQUIRED

    message = "The compiled UI is incomplete. Restore the verified release."
    try:
        if all((root / name).is_file() for name in REQUIRED if name.startswith("web/dist/")):
            return
    except OSError as error:
        raise StartRefused(message) from error
    raise StartRefused(message)


def set_child_environment(root: Path, ocr: dict[str, str]) -> None:
    from deploy_vii.runtime.ocr_environment import OCR_ENVIRONMENT

    for name in tuple(os.environ):
        if name.upper().startswith("PYTHON"):
            del os.environ[name]
    # runs.child_environment prepends its own selected src folder.
    os.environ["PYTHONPATH"] = str(root)
    os.environ["PYTHONSAFEPATH"] = "1"
    os.environ["PYTHONNOUSERSITE"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    for key, name in OCR_ENVIRONMENT.items():
        if key in ocr:
            os.environ[name] = ocr[key]
        else:
            os.environ.pop(name, None)


def _listen(port: int) -> socket.socket:
    try:
        # Winsock can otherwise let loopback share an existing wildcard listener's port.
        with socket.socket() as probe:
            probe.bind(("", port))
        with ExitStack() as sockets:
            listener = sockets.enter_context(socket.socket())
            if sys.platform == "win32":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind(("127.0.0.1", port))
            listener.listen()
            sockets.pop_all()
            return listener
    except OSError as error:
        if error.errno in (errno.EADDRINUSE, 10048):  # WSAEADDRINUSE
            raise StartRefused(
                "Credit OS may already be open. Use the open window, or close it and start again."
            ) from error
        raise StartRefused(
            "The configured port is not available. Ask the installation maintainer to check it."
        ) from error


def _serve(root: Path, launch: _Launch) -> None:
    from sqlite3 import Error as SqliteError

    settings = launch["settings"]
    port = settings.get("port", 8765)
    listener = _listen(port)
    try:
        set_child_environment(root, settings.get("ocr", {}))
        from react_frontend import _check_accounts_folder, _server_settings, serve
        from react_frontend.__main__ import _seat_models
        from windows.ownership import LeaseRefused, hold_writer

        workspace = Path(settings["workspace_root"])
        accounts = Path(settings["accounts_directory"])
        folder, _ = _server_settings(os.environ, accounts, None, sign_in=True)
        _check_accounts_folder(workspace, folder)
        preflight = settings.get("copilot_preflight", False)
        models = _seat_models() if preflight else {}
        if preflight and not models:
            notice = "Copilot could not be verified. Offline review is available without Submit."
            print(notice, flush=True)
        hold_writer(root, launch["pair"]["archive_sha256"])
        serve(
            workspace,
            web=root / "web/dist",
            port=port,
            copilot_models=models,
            accounts_dir=accounts,
            sign_in=True,
            offline_start=not preflight,
            listener=listener,
        )
    except LeaseRefused as error:
        raise StartRefused(str(error)) from error
    except (OSError, ValueError, SqliteError) as error:
        raise StartRefused(
            "The application could not open its configured service. "
            "Ask the installation maintainer to check the service settings."
        ) from error
    finally:
        listener.close()


def main() -> int:
    try:
        if not (sys.flags.isolated and sys.dont_write_bytecode):
            raise StartRefused(
                "Python isolation is required. Start Credit OS from the installed command."
            )
        root = Path(__file__).resolve().parents[1]
        sys.path[:0] = [str(root / "src"), str(root)]
        try:
            launch = cast(_Launch, json.load(sys.stdin.buffer))
        except (OSError, ValueError, RecursionError) as error:
            reason = "The launch request is unreadable. Start Credit OS from the installed command."
            raise StartRefused(reason) from error
        require_runtime(_read_runtime(root, launch), root)
        require_ui(root)
        _serve(root, launch)
    except StartRefused as error:
        print(error, flush=True)
        traceback.print_exception(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

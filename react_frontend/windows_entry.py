"""Isolated release entry for the stable Windows bootstrap."""

from __future__ import annotations

import errno
import json
import os
import socket
import sys
import threading
import traceback
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

if TYPE_CHECKING:
    from deploy_vii.runtime.manifest import RuntimeManifest
    from deploy_vii.runtime.readiness import PackageReadiness, RuntimeReadiness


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
    previous: NotRequired[_Pair]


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


def require_runtime(manifest: RuntimeManifest, root: Path) -> RuntimeReadiness:
    from deploy_vii.runtime.readiness import preflight

    try:
        report = preflight(manifest, release_root=root)
    except (OSError, ValueError) as error:
        raise StartRefused(
            "The runtime requirements or data schema differ from the release contract. "
            "Restore the verified pair."
        ) from error
    if report.offline_ready:
        return report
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


def _serve(root: Path, launch: _Launch, runtime: RuntimeReadiness | None = None) -> None:
    from sqlite3 import Error as SqliteError

    from windows.ownership import LeaseRefused, hold_writer

    settings = launch["settings"]
    port = settings.get("port", 8765)
    listener = _listen(port)
    try:
        set_child_environment(root, settings.get("ocr", {}))
        # Keep the Copilot homes created by live runs and Signal outside the release.
        os.chdir(root.parents[1])
        from react_frontend import _check_accounts_folder, _server_settings, serve
        from react_frontend.__main__ import _seat_models
        from react_frontend.runtime_diagnostics import Snapshot

        workspace = Path(settings["workspace_root"])
        accounts = Path(settings["accounts_directory"])
        folder, _ = _server_settings(os.environ, accounts, None, sign_in=True)
        _check_accounts_folder(workspace, folder)
        preflight = settings.get("copilot_preflight", False)
        models = _seat_models() if preflight else {}
        if preflight and not models:
            notice = "Copilot could not be verified. Offline review is available without Submit."
            print(notice, flush=True)
        pair = launch["pair"]
        hold_writer(root, pair["archive_sha256"])
        snapshot = None
        if runtime is not None:
            previous = pair.get("previous")
            snapshot = Snapshot(
                runtime,
                pair["source_revision"],
                os.path.isfile(root.parent / ".archives" / f"{previous['archive_sha256']}.zip")
                if previous is not None
                else None,
                bool(models) if preflight else None,
            )
        serve(
            workspace,
            web=root / "web/dist",
            port=port,
            copilot_models=models,
            accounts_dir=accounts,
            sign_in=True,
            offline_start=not preflight,
            listener=listener,
            runtime_snapshot=snapshot,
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


def _get(port: int, path: str) -> bytes:
    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as client:
        client.request("GET", path, headers={"Host": f"localhost:{port}"})
        with client.getresponse() as response:
            if response.status != 200:
                raise StartRefused("The startup check received an error. Verify the release.")
            return response.read()


def _update_check(root: Path, settings: _Settings) -> None:
    from deploy_workflow.accounts import screens
    from deploy_workflow.credit_os import library_store
    from deploy_workflow.inbox import runs
    from deploy_workflow.inbox.layout import Layout
    from deploy_workflow.signal import store
    from react_frontend import make_server, market
    from react_frontend.passcode_routes import front_assets, read_front_page

    workspace, accounts = Path.cwd() / "w", Path.cwd() / "a"
    if (Path(settings["workspace_root"]), Path(settings["accounts_directory"])) != (
        workspace,
        accounts,
    ):
        raise StartRefused("The startup check requires a disposable copy. Run the updater.")
    try:
        runs.load_all(Layout(workspace))
    except ValueError as error:
        message = "This release cannot read the run records. Ask the maintainer."
        raise StartRefused(message) from error
    web = root / "web/dist"
    page, assets = read_front_page(web), front_assets(web)
    if not page or not assets:
        raise StartRefused("The sign-in build is incomplete. Obtain a complete release.")
    with (
        _listen(0) as listener,
        make_server(
            workspace,
            web=web,
            sign_in=True,
            accounts_dir=accounts,
            environ={},
            _front_build=(page, assets),
            listener=listener,
        ) as server,
    ):
        store.open_db(workspace).close()
        market.Desk(workspace)._connect().close()
        with screens.Store(accounts)._db():
            pass
        library = workspace / "_engine/library"
        if (library / "library.db").exists():
            library_store.open_db(library, read_only=True).close()
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            port = server.server_port
            html = _get(port, "/sign-in")
            health = json.loads(_get(port, "/auth/me"))
            if html != page or health != {"account": None}:
                message = "The startup check received an invalid reply. Verify the release."
                raise StartRefused(message)
        finally:
            server.shutdown()
            worker.join()


def main() -> int:
    update_check = sys.argv[1:] == ["--update-check"]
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
        runtime = require_runtime(_read_runtime(root, launch), root)
        require_ui(root)
        if update_check:
            _update_check(root, launch["settings"])
        else:
            _serve(root, launch, runtime)
    except StartRefused as error:
        print(error, flush=True)
        traceback.print_exception(error, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 2 if update_check else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

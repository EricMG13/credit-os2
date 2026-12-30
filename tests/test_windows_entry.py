"""Read-only startup regressions using installations and workspaces with spaces."""

import errno
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import tomllib
from codecs import BOM_UTF8
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from functools import partial
from http.client import HTTPConnection
from pathlib import Path
from subprocess import CompletedProcess as Process
from typing import cast
from unittest.mock import ANY, Mock

import pytest
from test_windows_update import Releases, _active, _seed
from test_windows_update import _run as _run_update

import react_frontend
from deploy_vii.ocr_runtime import OcrReadiness, OcrSettings
from deploy_vii.ocr_selection import check_ocr
from deploy_vii.runtime import manifest
from deploy_vii.runtime.ocr_environment import (
    OCR_ENVIRONMENT,
    configured_ocr_options,
    settings_from_environment,
)
from deploy_workflow.inbox import runs
from react_frontend import __main__ as frontend_main
from react_frontend import windows_entry
from react_frontend.auth_gate import COOKIE
from react_frontend.runtime_diagnostics import PATH as DIAGNOSTICS_PATH
from tests.test_react_frontend_signal import mint_account
from tools.windows_runtime import derive_requirements
from windows import bootstrap, ownership

if sys.platform == "win32":
    import _winapi

pytest_plugins = ("test_windows_update",)
ROOT = Path(__file__).resolve().parents[1]
RELEASE = Path("releases/selected release")
RUNTIME = Path("src/deploy_vii/runtime")
REVISION = "a" * 40
CORE = "pydantic_core/_pydantic_core.cp313-win_amd64.pyd"
DIGEST = "b" * 64
BUSY = "Credit OS may already be open. Use the open window, or close it and start again."
_run = partial(subprocess.run, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def installation(tmp_path: Path) -> Iterator[Path]:
    home = tmp_path / "installed here"
    release = home / RELEASE
    shutil.copytree(ROOT / RUNTIME, release / RUNTIME, ignore=shutil.ignore_patterns("*.pyc"))
    (release / "react_frontend").mkdir()
    for name in ("__init__.py", "ocr_runtime.py"):
        shutil.copyfile(ROOT / RUNTIME.parent / name, release / RUNTIME.parent / name)
    for name in ("react_frontend/windows_entry.py", "pyproject.toml", "uv.lock"):
        shutil.copyfile(ROOT / name, release / name)
    (release / "SOURCE-COMMIT.txt").write_bytes(f"{REVISION}\n".encode("ascii"))
    for name in ("bootstrap.py", "Start Credit OS.cmd"):
        shutil.copyfile(ROOT / "windows" / name, home / name)
    (home / "python-path.txt").write_text(f"{sys.executable}\n", encoding="utf-8")
    paths = {"workspace_root": home / "workspace", "accounts_directory": home / "accounts"}
    _write_json(home / "settings.json", {"version": 1, **{key: str(p) for key, p in paths.items()}})
    yield home
    assert not (home / "workspace").exists()
    assert not (home / "accounts").exists()


def _runtime(release: Path) -> manifest.RuntimeManifest:
    project = tomllib.loads((release / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((release / "uv.lock").read_text(encoding="utf-8"))
    plan = derive_requirements(project, lock)
    packages = plan.packages.copy()
    for name, file in (("pydantic-core", CORE), ("pypdfium2", "pypdfium2_raw/pdfium.dll")):
        packages[name] = replace(packages[name], native_files={file: DIGEST})
    runtime = replace(plan, packages=packages)
    (release / "runtime-manifest.json").write_bytes(runtime.to_json().encode("ascii"))
    return runtime


def _pair(identity: str) -> dict[str, object]:
    return {
        "version": 1,
        "release_folder": RELEASE.name,
        "source_revision": REVISION,
        "archive_sha256": DIGEST,
        "runtime_identity": identity,
        "interpreter": sys.executable,
    }


def _refused(home: Path, capability: str, result: Process[str] | None = None) -> Process[str]:
    result = result or _run([sys.executable, "-I", "-B", str(home / "bootstrap.py")], cwd=home)
    assert (result.returncode, capability in result.stdout) == (2, True), result
    assert str(home) not in result.stdout and sys.executable not in result.stdout
    return result


def test_installed_command_source() -> None:
    cmd = (ROOT / "windows/Start Credit OS.cmd").read_bytes()
    assert cmd.endswith(b"\r\n") and cmd.count(b"\r\n") == cmd.count(b"\n") == cmd.count(b"\r")
    assert b"powershell" not in cmd.lower()


def test_unexpected_entry_exception(installation: Path) -> None:
    entry = installation / RELEASE / "react_frontend/windows_entry.py"
    result = _run([sys.executable, "-I", "-B", str(entry)], input="{}", stdin=None)
    assert (result.returncode, result.stdout) == (1, "")
    assert "Traceback (" in result.stderr and "KeyError: 'pair'" in result.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="requires cmd.exe and NTFS")
@pytest.mark.parametrize("case", ["utf-8", "utf-8-sig", "held", "missing"])
def test_installed_command(installation: Path, case: str) -> None:
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    env = dict(os.environ, TEMP=str(installation), ERRORLEVEL="0")
    path_file, log = (installation / name for name in ("python-path.txt", "credit-os-start.log"))
    interpreter = Path(sys.executable)
    holder = None
    try:
        if case.startswith("utf-"):
            junction = installation / "café"
            _winapi.CreateJunction(sys.prefix, str(junction))
            interpreter = junction / interpreter.relative_to(sys.prefix)
            path_file.write_text(f"{interpreter}\n", encoding=case)
        elif case == "held":
            hold = r'(echo held>&2&echo ready>ready&pause >nul) 2>"%TEMP%\credit-os-start.log"'
            holder = subprocess.Popen(
                f'"{cmd}" /d /q /s /c "{hold}"', cwd=installation, env=env, stdin=subprocess.PIPE
            )
            deadline = time.monotonic() + 5
            while not (installation / "ready").exists() and time.monotonic() < deadline:
                time.sleep(0.01)
            assert (installation / "ready").exists() and holder.poll() is None
        else:
            path_file.unlink()
        reason = {"held": BUSY, "missing": "managed interpreter"}.get(case)
        command = f'"{cmd}" /d /s /c ""Start Credit OS.cmd""'
        result = _run(command, cwd=installation, env=env)
        _refused(installation, reason or "active pair", result)
        assert str(interpreter) not in result.stdout and result.stderr == ""
    finally:
        if holder is not None:
            holder.kill()
            assert holder.stdin is not None
            holder.stdin.close()
            holder.wait(timeout=5)
    logged = log.read_bytes()
    if case == "held":
        assert logged == b"held\r\n"
    elif case.startswith("utf-"):
        assert "credit-os-start.log" in result.stdout
        assert b"StartRefused:" in logged and b"FileNotFoundError:" in logged
    else:
        assert logged == (
            b"The managed interpreter is missing or invalid. "
            b"Restore the interpreter configuration.\r\n"
        )


@pytest.mark.parametrize(
    ("filename", "contents", "capability"),
    [
        ("active-pair.json", {"version": True}, "version"),
        ("active-pair.json", {"version": 9}, "version"),
        ("active-pair.json", {"version": None}, "version"),
        ("active-pair.json", {"release_folder": "../outside release"}, "release folder"),
        ("active-pair.json", {"release_folder": "missing release"}, "release folder"),
        ("active-pair.json", {"archive_sha256": "bad digest"}, "active pair"),
        ("active-pair.json", {"unknown": ""}, "active pair"),
        ("active-pair.json", {"interpreter": "python.exe"}, "interpreter"),
        ("active-pair.json", None, "active pair"),
        ("settings.json", None, "settings"),
        ("settings.json", '{"version":1,"version":1}', "settings"),
        ("settings.json", "{}", "settings version"),
        ("settings.json", '{"version":true}', "settings version"),
        ("settings.json", '{"version":9}', "settings version"),
        ("settings.json", {"port": True}, "settings"),
        ("settings.json", {"port": 65536}, "settings"),
        ("settings.json", {"ocr": {"tesseract": "on PATH"}}, "settings"),
        ("settings.json", {"copilot_preflight": 1}, "settings"),
    ],
)
def test_invalid_configuration_refuses(
    installation: Path, filename: str, contents: str | dict[str, object] | None, capability: str
) -> None:
    path = installation / filename
    if contents is None:
        path.unlink(missing_ok=True)
    elif isinstance(contents, str):
        path.write_text(contents, encoding="utf-8")
    elif filename == "active-pair.json":
        marker = _pair(DIGEST) | contents
        if marker["version"] is None:
            del marker["version"]
        _write_json(path, marker)
    else:
        _write_json(path, bootstrap._read_settings(installation) | contents)
    result = _refused(installation, capability)
    if contents is None:
        assert "Traceback (most recent call last):" in result.stderr
        assert "FileNotFoundError:" in result.stderr and filename in result.stderr


@pytest.mark.parametrize(
    ("preflight", "available"),
    [(None, False), (False, True), (True, True), (True, False), (True, "env"), (True, "folder")],
)
def test_copilot_preflight_handoff(
    installation: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    preflight: bool | None,
    available: bool | str,
) -> None:
    monkeypatch.chdir(ROOT)

    def assert_lease(*_args: object, **_kwargs: object) -> None:
        assert Path.cwd().samefile(installation)
        with pytest.raises(ownership.LeaseRefused, match="still open"):
            ownership.prove_idle(installation)

    config = {"settings": bootstrap._read_settings(installation), "pair": _pair(DIGEST)}
    launch = cast(windows_entry._Launch, config)
    settings = launch["settings"]
    if preflight is not None:
        settings["copilot_preflight"] = preflight
    models = {"gpt": frozenset({"fast"})} if available else {}
    query, serve = Mock(return_value=models), Mock(side_effect=assert_lease)
    monkeypatch.setattr(frontend_main, "_seat_models", query)
    monkeypatch.setattr(react_frontend, "serve", serve)
    monkeypatch.setattr(os, "environ", {})
    monkeypatch.setattr(ownership, "_held", {})
    release = installation / RELEASE
    settings["workspace_root"] = str(release)
    if isinstance(available, str):
        if available == "env":
            monkeypatch.setenv("CREDIT_OS_ENTRA_TENANT", "retired")
        else:
            settings["accounts_directory"] = str(release / "accounts")
        with pytest.raises(windows_entry.StartRefused, match="configured service") as exc:
            windows_entry._serve(release, launch)
        assert ("inside the shared folder" in str(exc.value.__cause__)) == (available == "folder")
        query.assert_not_called()
        serve.assert_not_called()
        return
    marker = installation / "active-pair.json"
    try:
        if preflight is None:
            with monkeypatch.context() as patch, pytest.raises(windows_entry.StartRefused):
                patch.setattr(windows_entry, "set_child_environment", Mock(side_effect=OSError))
                windows_entry._serve(release, launch)
            _write_json(marker, {**launch["pair"], "release_folder": "other release"})
            with pytest.raises(windows_entry.StartRefused, match="selected release changed"):
                windows_entry._serve(release, launch)
            serve.assert_not_called()
        _write_json(marker, launch["pair"])
        windows_entry._serve(release, launch)
    finally:
        for fd in ownership._held.values():
            os.close(fd)
    assert query.call_count == int(preflight is True)
    notice = "Copilot could not be verified. Offline review is available without Submit.\n"
    assert capsys.readouterr().out == (notice if preflight and not available else "")
    serve.assert_called_once_with(
        release,
        web=release / "web/dist",
        port=8765,
        copilot_models=models if preflight else {},
        accounts_dir=installation / "accounts",
        sign_in=True,
        offline_start=not preflight,
        listener=ANY,
        runtime_snapshot=None,
    )


@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_occupied_port(host: str) -> None:
    with (
        socket.create_server((host, 0)) as listener,
        pytest.raises(windows_entry.StartRefused) as exc,
    ):
        windows_entry._listen(listener.getsockname()[1])
    assert str(exc.value) == BUSY


def test_reserved_port(monkeypatch: pytest.MonkeyPatch) -> None:
    error = PermissionError(errno.EACCES, "reserved")
    monkeypatch.setattr(socket.socket, "bind", Mock(side_effect=error))
    with pytest.raises(windows_entry.StartRefused, match="configured port is not available") as exc:
        windows_entry._listen(8765)
    assert exc.value.__cause__ is error


@pytest.mark.parametrize("change", ["revision", "manifest", "requirement", "schema", "interpreter"])
def test_candidate_refusals(installation: Path, change: str) -> None:
    release = installation / RELEASE
    project = release / "pyproject.toml"
    original = project.read_text(encoding="utf-8")
    capability = "runtime requirements or data schema"
    if change == "interpreter":
        patch = "3.13.1" if sys.version_info[:3] == (3, 13, 0) else "3.13.0"
        project.write_text(original.replace('python = "3.13.17"', f'python = "{patch}"'))
        capability = "interpreter"
    sha = _runtime(release).identity
    _write_json(installation / "active-pair.json", _pair(DIGEST if change == "manifest" else sha))
    if change == "revision":
        (release / "SOURCE-COMMIT.txt").write_text("other revision\n", encoding="ascii")
        capability = "source revision"
        for name in ("settings.json", "active-pair.json", "python-path.txt"):
            path = installation / name
            path.write_bytes(BOM_UTF8 + path.read_bytes())
    elif change == "manifest":
        capability = "manifest identity"
    elif change == "requirement":
        project.write_text(original.replace("pypdf==7.2.0", "pypdf==7.2.1"), encoding="utf-8")
    elif change == "schema":
        project.write_text(original.replace("accounts = 4", "accounts = 5"), encoding="utf-8")
    result = _refused(installation, capability)
    assert "StartRefused:" in result.stderr and capability in result.stderr
    if change in {"requirement", "schema"}:
        assert "Traceback (" in result.stderr and "RuntimeContractError:" in result.stderr


def test_missing_compiled_ui_is_refused(installation: Path) -> None:
    with pytest.raises(windows_entry.StartRefused, match="compiled UI"):
        windows_entry.require_ui(installation / RELEASE)


@pytest.mark.parametrize("issue", ["native_file_missing", "native_file_unreadable"])
def test_native_core_refuses(installation: Path, issue: str) -> None:
    release = installation / RELEASE
    runtime = _runtime(release)
    core = runtime.packages["pydantic-core"]
    dist = installation / f"pydantic_core-{core.version}.dist-info"
    dist.mkdir()
    tags = "-".join(core.wheel.removesuffix(".whl").rsplit("-", 3)[-3:])
    (dist / "METADATA").write_text(f"Name: pydantic-core\nVersion: {core.version}\n")
    (dist / "WHEEL").write_text(f"Tag: {tags}\n", encoding="ascii")
    (dist / "RECORD").write_text(f"{dist.name}/METADATA,,\n{CORE},,\n", encoding="ascii")
    if issue == "native_file_unreadable":
        (installation / CORE).mkdir(parents=True)
    with (release / RUNTIME / "readiness.py").open("a", encoding="utf-8") as source:
        source.write(
            "\nmetadata.distributions = lambda **kw: metadata.Distribution.discover("
            f"path=[{str(installation)!r}], **kw)\n_interpreter_matches = lambda *_: True\n"
        )
    _write_json(installation / "active-pair.json", _pair(runtime.identity))
    _refused(installation, f"pydantic-core ({issue})")


def test_child_environment_and_ocr_round_trip(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shadow = installation / "foreign source"
    (shadow / "deploy_vii").mkdir(parents=True)
    (shadow / "deploy_vii/__init__.py").write_text("raise AssertionError('foreign import')\n")
    environment = dict(os.environ, PYTHONWARNINGS="error")
    monkeypatch.setattr(os, "environ", environment)
    environment.update(PYTHONPATH=str(shadow), PYTHONHOME=str(shadow), CREDIT_OS_SIGNAL_AI="1")
    environment[OCR_ENVIRONMENT["tesseract"]] = str(shadow)
    pdftoppm, tessdata = installation / "pdf tools/pdftoppm", installation / "language data"
    ocr = {"pdftoppm": str(pdftoppm), "tessdata_dir": str(tessdata)}
    windows_entry.set_child_environment(ROOT, ocr)
    kept = {"PYTHONPATH", "PYTHONSAFEPATH", "PYTHONNOUSERSITE", "PYTHONDONTWRITEBYTECODE"}
    assert {name for name in environment if name.startswith("PYTHON")} == kept
    env = runs.child_environment()
    assert env["CREDIT_OS_SIGNAL_AI"] == "1"
    assert env["PYTHONPATH"].split(os.pathsep) == [str(ROOT / "src"), str(ROOT)]
    assert not {"PYTHONHOME", OCR_ENVIRONMENT["tesseract"]} & env.keys()
    assert settings_from_environment(env) == OcrSettings(pdftoppm, None, tessdata)
    code = """\
import json
from sys import dont_write_bytecode
from deploy_vii.runtime import ocr_environment as m
print(json.dumps([m.__file__, dont_write_bytecode, str(m.settings_from_environment().pdftoppm)]))
"""
    result = _run([sys.executable, "-c", code], cwd=shadow, env=env, check=True)
    module = ROOT / RUNTIME / "ocr_environment.py"
    assert json.loads(result.stdout) == [str(module), True, str(pdftoppm)]
    assert not list(shadow.rglob("__pycache__"))

    assert settings_from_environment({}) == OcrSettings(None, None, None)
    with pytest.raises(ValueError, match="OCR paths"):
        settings_from_environment({OCR_ENVIRONMENT["tesseract"]: "tesseract.exe"})


def test_installed_release_without_ocr_settings_is_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in (*OCR_ENVIRONMENT.values(), ownership._PAIR_ENV):
        monkeypatch.delenv(name, raising=False)
    assert configured_ocr_options() == {}

    monkeypatch.setenv(ownership._PAIR_ENV, DIGEST)
    options = configured_ocr_options()
    assert options == {"settings": OcrSettings(None, None, None)}
    assert check_ocr(options["settings"]) == OcrReadiness("unconfigured", "pdftoppm")
    assert runs.child_environment()[ownership._PAIR_ENV] == DIGEST


def test_update_check_refuses_records_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path.resolve())
    workspace, accounts = Path.cwd() / "w", Path.cwd() / "a"
    settings: windows_entry._Settings = {
        "version": bootstrap.BOOTSTRAP_VERSION,
        "workspace_root": str(workspace),
        "accounts_directory": str(accounts),
    }
    state = workspace / "_engine/state"
    state.mkdir(parents=True)
    run_id = "20261221-120000-01"
    _write_json(
        state / f"{run_id}.json",
        {
            "id": run_id,
            "pathway": "credit_snapshot",
            "folder": "Synthetic Group",
            "status": "finished",
            "claimed_at": "2026-12-21T12:00:00Z",
            "later": True,
        },
    )
    with pytest.raises(windows_entry.StartRefused, match="run records"):
        windows_entry._update_check(ROOT, settings)


@contextmanager
def _installed_server(
    home: Path, root: Path, ocr: Path
) -> Iterator[tuple[subprocess.Popen[bytes], int]]:
    with closing(windows_entry._listen(0)) as listener:
        port = listener.getsockname()[1]
    settings = bootstrap._read_settings(home)
    settings.update(port=port, copilot_preflight=False, ocr={"pdftoppm": str(ocr)})
    launch = {"settings": settings, "pair": bootstrap.read_pair(home)}
    argv = [sys.executable, "-I", "-B", str(root / "react_frontend/windows_entry.py")]
    env = {key: value for key, value in os.environ.items() if not key.startswith("CREDIT_OS_")}
    with subprocess.Popen(argv, stdin=subprocess.PIPE, cwd=root, env=env) as process:
        try:
            assert process.stdin is not None
            with process.stdin as source:
                source.write(json.dumps(launch).encode("ascii"))
            yield process, port
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            # A Windows venv launcher can exit before its interpreter releases the lease.
            deadline = time.monotonic() + 10
            while True:
                try:
                    with ownership.update_owner(home):
                        ownership.prove_idle(home)
                    break
                except ownership.LeaseRefused:
                    assert time.monotonic() < deadline, "The stopped service kept its lease."
                    time.sleep(0.05)


def _installed_get(port: int, path: str, token: str, timeout: float = 5) -> tuple[int, bytes]:
    with closing(HTTPConnection("127.0.0.1", port, timeout=timeout)) as client:
        headers = {"Host": f"localhost:{port}", "Cookie": f"{COOKIE}={token}"}
        client.request("GET", path, headers=headers)
        with client.getresponse() as response:
            return response.status, response.read()


def _read_diagnostics(
    process: subprocess.Popen[bytes], port: int, token: str
) -> tuple[dict[str, object], bytes]:
    deadline = time.monotonic() + 45
    while process.poll() is None and time.monotonic() < deadline:
        try:
            remaining = max(deadline - time.monotonic(), 0.1)
            status, raw = _installed_get(port, DIAGNOSTICS_PATH, token, timeout=remaining)
        except ConnectionRefusedError:
            time.sleep(0.05)
            continue
        assert status == 200
        report = json.loads(raw)
        assert report["available"]
        if report["ocr"]["state"] != "unchecked":
            return cast(dict[str, object], report), raw
        time.sleep(0.05)
    pytest.fail(f"Diagnostics did not become ready (process status {process.poll()}).")


@pytest.mark.skipif(sys.platform != "win32", reason="requires real Windows preflight")
@pytest.mark.parametrize("previous", [False, True, "missing"])
def test_installed_diagnostics(home: Path, releases: Releases, previous: bool | str) -> None:
    a, b, script = releases
    _seed(home, a)
    if previous:
        assert _run_update(home, b, script).returncode == 0
    if previous == "missing":
        (home / "releases" / ".archives" / f"{a.digest}.zip").unlink()
    active = b if previous else a
    root = _active(home, active)
    accounts = home / "a"
    secret = home / "private-ocr-setting.exe"
    admin = mint_account(accounts, "Review Admin", "admin")
    with _installed_server(home, root, secret) as (process, port):
        report, raw = _read_diagnostics(process, port, admin)
        status, page = _installed_get(port, "/settings", admin)
        assert status == 200 and b'<meta name="credit-os-runtime" content="on">' in page
        assert report["ocr"] == {"state": "unconfigured", "component": "tesseract"}
        assert report["offline"] == "ready" and report["release"] == active.revision
        assert report["cli"] == "not_checked"
        rollback = {False: "none", True: "ready", "missing": "archive_missing"}
        assert report["rollback"] == rollback[previous]
        packages = cast(list[dict[str, object]], report["packages"])
        pdf = next(item for item in packages if item["name"] == "pypdf")
        expected = manifest.read_manifest(root / "runtime-manifest.json").packages["pypdf"]
        assert pdf["load_state"] == "loaded" and pdf["loaded"] == expected.version
        assert any(
            item["load_state"] == "installed_only" and item["installed"] and item["loaded"] is None
            for item in packages
        )
        assert b"/" not in raw and b"\\" not in raw
        private = (secret.name, admin, "Review Admin", OCR_ENVIRONMENT["pdftoppm"])
        assert all(value.encode() not in raw for value in private)
        reader = mint_account(accounts, "Review Reader", "reader")
        assert _installed_get(port, DIAGNOSTICS_PATH, reader)[0] == 403


@pytest.mark.skipif(sys.platform != "win32", reason="requires NTFS and the Windows runtime")
def test_native_escape_is_reported(releases: Releases, tmp_path: Path) -> None:
    from pydantic_core import _pydantic_core

    from deploy_vii.runtime.readiness import _Installed, _native_issue

    _, _, script = releases
    locked = manifest.read_manifest(script.parents[1] / "runtime-manifest.json")
    package = locked.packages["pydantic-core"]
    relative = Path(next(iter(package.native_files)))
    assert _pydantic_core.__file__ is not None
    actual = Path(_pydantic_core.__file__).resolve(strict=True)
    records = frozenset(name.lower() for name in package.native_files)
    assert _native_issue(package, _Installed(actual.parents[1], records)) is None
    link = tmp_path / relative.parent
    _winapi.CreateJunction(str(actual.parent), str(link))
    try:
        assert (tmp_path / relative).resolve(strict=True) == actual
        installed = _Installed(tmp_path.resolve(), records)
        assert _native_issue(package, installed) == "native_file_outside_release"
    finally:
        link.rmdir()

"""Read-only startup regressions using installations and workspaces with spaces."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tomllib
from codecs import BOM_UTF8
from collections.abc import Iterator
from dataclasses import replace
from functools import partial
from pathlib import Path
from subprocess import CompletedProcess as Process
from typing import cast
from unittest.mock import MagicMock, Mock

import pytest

import react_frontend
from deploy_vii.ocr_runtime import OcrSettings
from deploy_vii.runtime import manifest
from deploy_vii.runtime.ocr_environment import OCR_ENVIRONMENT, settings_from_environment
from deploy_workflow.inbox import runs
from react_frontend import __main__ as frontend_main
from react_frontend import windows_entry
from tools.windows_runtime import derive_requirements
from windows import bootstrap

ROOT = Path(__file__).resolve().parents[1]
RELEASE = Path("releases/selected release")
RUNTIME = Path("src/deploy_vii/runtime")
REVISION = "a" * 40
CORE = "pydantic_core/_pydantic_core.cp313-win_amd64.pyd"
DIGEST = "b" * 64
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


@pytest.mark.parametrize("check", ["encoding", "exit"])
def test_cmd_uses_explicit_isolated_interpreter(installation: Path, check: str) -> None:
    command = (installation / "Start Credit OS.cmd").read_text(encoding="utf-8")
    if check == "encoding":
        assert command.index("chcp 65001 >nul") < command.index('< "%~dp0python-path.txt"')
        return
    if sys.platform == "win32":
        cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        env = dict(os.environ, TEMP=str(installation), ERRORLEVEL="0")
        result = _run([str(cmd), "/d", "/c", "Start Credit OS.cmd"], cwd=installation, env=env)
        _refused(installation, "active pair", result)
        assert "credit-os-start.log" in result.stdout
    launch = '"!interpreter!" -I -B "!bootstrap!"'
    assert f'{launch} 2>"!log!"\nif errorlevel' in command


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
    [(None, False), (False, True), (True, True), (True, False), (True, None)],
)
def test_copilot_preflight_handoff(
    installation: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    preflight: bool | None,
    available: bool | None,
) -> None:
    launch = cast(windows_entry._Settings, bootstrap._read_settings(installation))
    if preflight is not None:
        launch["copilot_preflight"] = preflight
    models = {"gpt": frozenset({"fast"})} if available else {}
    query, serve = Mock(return_value=models), Mock()
    monkeypatch.setattr(frontend_main, "_seat_models", query)
    monkeypatch.setattr(react_frontend, "serve", serve)
    monkeypatch.setattr(os, "environ", {})
    monkeypatch.setattr(socket, "socket", MagicMock())
    release = installation / RELEASE
    if available is None:
        monkeypatch.setenv("CREDIT_OS_ENTRA_TENANT", "retired")
        with pytest.raises(windows_entry.StartRefused, match="configured service"):
            windows_entry._serve(release, launch)
        query.assert_not_called()
        serve.assert_not_called()
        return
    windows_entry._serve(release, launch)
    assert query.call_count == int(preflight is True)
    notice = "Copilot could not be verified. Offline review is available without Submit.\n"
    assert capsys.readouterr().out == (notice if preflight and not available else "")
    serve.assert_called_once_with(
        installation / "workspace",
        web=release / "web/dist",
        port=8765,
        copilot_models=models if preflight else {},
        accounts_dir=installation / "accounts",
        sign_in=True,
        offline_start=not preflight,
    )


def test_occupied_port(installation: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "environ", {})
    settings = cast(windows_entry._Settings, bootstrap._read_settings(installation))
    match = r"^Credit OS may already be open\. Use the open window, or close it and start again\.$"
    with socket.create_server(("127.0.0.1", 0)) as listener:
        settings["port"] = listener.getsockname()[1]
        with pytest.raises(windows_entry.StartRefused, match=match):
            windows_entry._serve(installation / RELEASE, settings)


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

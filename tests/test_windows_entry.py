"""Read-only startup regressions using installations and workspaces with spaces."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from dataclasses import replace
from pathlib import Path
from subprocess import CompletedProcess
from typing import cast
from unittest.mock import Mock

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
NATIVE_BYTES = b"File contents for a native inventory read test."
DIGEST = hashlib.sha256(NATIVE_BYTES).hexdigest()


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def installation(tmp_path: Path) -> Path:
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
    settings = {"version": 1, **{key: str(path) for key, path in paths.items()}}
    _write_json(home / "settings.json", settings)
    return home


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


def _run(argv: list[str], cwd: Path, env: dict[str, str] | None = None) -> CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def _refused(home: Path, capability: str, result: CompletedProcess[str] | None = None) -> None:
    if result is None:
        result = _run([sys.executable, "-I", "-B", str(home / "bootstrap.py")], cwd=home)
    assert result.returncode == 2, result
    assert capability in result.stdout
    assert str(home) not in result.stdout + result.stderr
    assert sys.executable not in result.stdout + result.stderr
    assert not (home / "workspace").exists()
    assert not (home / "accounts").exists()


def test_cmd_uses_explicit_isolated_interpreter(installation: Path) -> None:
    result: CompletedProcess[str] | None = None
    if sys.platform == "win32":
        cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
        result = _run([str(cmd), "/d", "/c", "Start Credit OS.cmd"], cwd=installation)
    else:
        command = (installation / "Start Credit OS.cmd").read_text(encoding="ascii")
        assert '< "%~dp0python-path.txt"' in command
        assert '"!interpreter!" -I -B "!bootstrap!"' in command
    _refused(installation, "active pair", result)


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
        path.unlink()
    elif isinstance(contents, str):
        path.write_text(contents, encoding="utf-8")
    elif filename == "active-pair.json":
        (installation / "outside release").mkdir()
        marker = _pair(DIGEST) | contents
        if marker["version"] is None:
            del marker["version"]
        _write_json(path, marker)
    else:
        _write_json(path, bootstrap._read_settings(installation) | contents)
    _refused(installation, capability)


@pytest.mark.parametrize(
    ("preflight", "available"), [(None, False), (False, True), (True, True), (True, False)]
)
def test_copilot_preflight_handoff(
    installation: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    preflight: bool | None,
    available: bool,
) -> None:
    if preflight is not None:
        settings = bootstrap._read_settings(installation) | {"copilot_preflight": preflight}
        _write_json(installation / "settings.json", settings)
    launch = cast(windows_entry._Settings, bootstrap._read_settings(installation))
    models = {"gpt": frozenset({"fast"})} if available else {}
    query, serve = Mock(return_value=models), Mock()
    monkeypatch.setattr(frontend_main, "_seat_models", query)
    monkeypatch.setattr(react_frontend, "serve", serve)
    monkeypatch.setattr(windows_entry, "set_child_environment", Mock())
    release = installation / RELEASE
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
    marker = _pair(_runtime(release).identity)
    if change == "revision":
        (release / "SOURCE-COMMIT.txt").write_text("other revision\n", encoding="ascii")
        capability = "source revision"
    elif change == "manifest":
        marker["runtime_identity"] = DIGEST
        capability = "manifest identity"
    elif change == "requirement":
        project.write_text(original.replace("pypdf==7.2.0", "pypdf==7.2.1"), encoding="utf-8")
    elif change == "schema":
        project.write_text(original.replace("accounts = 4", "accounts = 5"), encoding="utf-8")
    _write_json(installation / "active-pair.json", marker)
    _refused(installation, capability)


_NATIVE_HOOKS = """

from pathlib import Path as _TestPath

_discover = metadata.distributions
metadata.distributions = lambda **kwargs: _discover(path=[{site!r}], **kwargs)
_interpreter_matches = lambda *_: True
_original_open = _TestPath.open

def _open_native(path, *args, **kwargs):
    if str(path) == {denied!r}:
        raise PermissionError(path)
    return _original_open(path, *args, **kwargs)

_TestPath.open = _open_native
"""


@pytest.mark.parametrize("issue", ["native_file_missing", "native_file_unreadable"])
def test_native_core_refuses(installation: Path, issue: str) -> None:
    release = installation / RELEASE
    runtime = _runtime(release)
    core = runtime.packages["pydantic-core"]
    site = installation / "runtime site"
    dist = site / f"pydantic_core-{core.version}.dist-info"
    dist.mkdir(parents=True)
    tags = "-".join(core.wheel.removesuffix(".whl").rsplit("-", 3)[-3:])
    metadata = f"Name: pydantic-core\nVersion: {core.version}\n"
    (dist / "METADATA").write_text(metadata, encoding="ascii")
    (dist / "WHEEL").write_text(f"Tag: {tags}\n", encoding="ascii")
    native = site / CORE
    native.parent.mkdir()
    (native.parent / "__init__.py").touch()
    (dist / "RECORD").write_text(f"pydantic_core/__init__.py,,\n{CORE},,\n", encoding="ascii")
    denied: str | None = None
    if issue == "native_file_unreadable":
        native.write_bytes(NATIVE_BYTES)
        denied = str(native)
    with (release / RUNTIME / "readiness.py").open("a", encoding="utf-8") as source:
        source.write(_NATIVE_HOOKS.format(site=str(site), denied=denied))
    _write_json(installation / "active-pair.json", _pair(runtime.identity))
    _refused(installation, f"pydantic-core ({issue})")


def test_missing_compiled_ui_is_refused(installation: Path) -> None:
    with pytest.raises(windows_entry.StartRefused, match="compiled UI"):
        windows_entry.require_ui(installation / RELEASE)
    assert not (installation / "workspace").exists()
    assert not (installation / "accounts").exists()


def test_child_environment_and_ocr_round_trip(
    installation: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shadow = installation / "foreign source"
    (shadow / "deploy_vii").mkdir(parents=True)
    (shadow / "deploy_vii/__init__.py").write_text("raise AssertionError('foreign import')\n")
    environment = os.environ.copy()
    monkeypatch.setattr(os, "environ", environment)
    environment.update(PYTHONPATH=str(shadow), PYTHONHOME=str(shadow), CREDIT_OS_SIGNAL_AI="1")
    environment[OCR_ENVIRONMENT["tesseract"]] = str(shadow)
    pdftoppm = installation / "pdf tools/pdftoppm"
    tessdata = installation / "language data"
    ocr = {"pdftoppm": str(pdftoppm), "tessdata_dir": str(tessdata)}
    windows_entry.set_child_environment(ROOT, ocr)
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
    result = _run([sys.executable, "-c", code], cwd=shadow, env=env)
    result.check_returncode()
    module = ROOT / RUNTIME / "ocr_environment.py"
    assert json.loads(result.stdout) == [str(module), True, str(pdftoppm)]
    assert not list(shadow.rglob("__pycache__"))


def test_ocr_environment_rejects_relative_paths() -> None:
    assert settings_from_environment({}) == OcrSettings(None, None, None)
    with pytest.raises(ValueError, match="OCR paths"):
        settings_from_environment({OCR_ENVIRONMENT["tesseract"]: "tesseract.exe"})

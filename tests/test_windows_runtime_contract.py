"""Regression checks for the Windows preparation contract."""

import copy
import tomllib
from pathlib import Path

from tools.windows_runtime import derive_requirements

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_identity_excludes_dev_but_includes_transitive_pin() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    baseline = derive_requirements(project, lock)
    project["dependency-groups"]["dev"] = ["pytest==1.0"]
    assert derive_requirements(project, lock).identity == baseline.identity

    changed = copy.deepcopy(lock)
    transitive = next(p for p in changed["package"] if p["name"] == "typing-extensions")
    old_version = transitive["version"]
    transitive["version"] = "99.0.0"
    for wheel in transitive["wheels"]:
        wheel["url"] = wheel["url"].replace(old_version, transitive["version"])
    assert derive_requirements(project, changed).identity != baseline.identity


def test_locked_windows_native_and_optional_versions() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    plan = derive_requirements(project, lock)
    assert plan.declaration.python == "3.13.17"
    assert plan.packages["pydantic-core"].version == "2.50.1"
    assert plan.packages["pydantic-core"].wheel.endswith("cp313-cp313-win_amd64.whl")
    assert plan.packages["pypdfium2"].version == "5.15.2"
    assert not plan.packages["pypdfium2"].required


def test_conditional_runtime_edge_is_refused() -> None:
    import pytest

    from deploy_vii.runtime.manifest import RuntimeContractError

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    root = next(p for p in lock["package"] if p["name"] == project["project"]["name"])
    root["dependencies"][0]["marker"] = "sys_platform == 'win32'"
    with pytest.raises(RuntimeContractError, match="conditional or extra"):
        derive_requirements(project, lock)


def test_wrong_version_preserves_loaded_state(monkeypatch, tmp_path) -> None:
    import sys
    from types import ModuleType, SimpleNamespace

    from deploy_vii.runtime import readiness
    from deploy_vii.runtime.manifest import LockedPackage

    module = ModuleType("s1_fixture_module")
    module.__file__ = str(tmp_path / "fixture.py")
    module.__version__ = "2.14.1"
    dist = SimpleNamespace(version="2.14.1", files=[Path("fixture.py")])
    dist.locate_file = lambda _: tmp_path
    monkeypatch.setattr(readiness.metadata, "distributions", lambda **_: [dist])
    monkeypatch.setitem(sys.modules, module.__name__, module)
    package = LockedPackage("0.0.0", "fixture-0.0.0-py3-none-any.whl", "0" * 64, True, {})
    report, located = readiness._inventory("fixture", package)
    assert located is not None
    result = readiness._loaded({"fixture": report}, {"fixture": located})["fixture"]
    assert (result.issue, result.load_state, result.loaded_version) == (
        "wrong_version",
        "loaded",
        "2.14.1",
    )


def test_cli_rejects_nonisolated_python(monkeypatch, capsys) -> None:
    import sys
    from types import SimpleNamespace

    import pytest

    from deploy_vii.runtime import readiness

    monkeypatch.setattr(sys, "argv", ["preflight", "missing.json"])
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "flags", SimpleNamespace(isolated=0))
    with pytest.raises(SystemExit) as error:
        readiness.main()
    assert error.value.code == 2
    assert "Python -I -B" in capsys.readouterr().err

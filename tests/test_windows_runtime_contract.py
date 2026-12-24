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
    from types import ModuleType

    from deploy_vii.runtime import readiness

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    package = derive_requirements(project, lock).packages["pydantic"]
    dist_info = tmp_path / "pydantic-0.0.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text("Name: pydantic\nVersion: 0.0.0\n")
    (dist_info / "RECORD").write_text("fixture.py,,\n")
    (tmp_path / "fixture.py").write_text("", encoding="utf-8")
    dist = readiness.metadata.PathDistribution(dist_info)

    module = ModuleType("s1_fixture_module")
    module.__file__ = str(tmp_path / "fixture.py")
    module.__version__ = "0.0.0"
    for name in list(sys.modules):
        if name == "pydantic" or name.startswith("pydantic."):
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(readiness.metadata, "distributions", lambda **_: [dist])
    monkeypatch.setitem(sys.modules, module.__name__, module)
    report, located = readiness._inventory("pydantic", package)
    assert located is not None
    result = readiness._loaded({"pydantic": report}, {"pydantic": located})["pydantic"]
    assert (result.issue, result.load_state, result.loaded_version) == (
        "wrong_version",
        "loaded",
        "0.0.0",
    )


def test_trusted_lock_rejects_incomplete_and_foreign_wheel() -> None:
    from dataclasses import replace

    import pytest

    from deploy_vii.runtime.lock_validation import validate_locked_manifest
    from deploy_vii.runtime.manifest import RuntimeContractError

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    plan = derive_requirements(project, lock)
    packages = dict(plan.packages)
    core = packages["pydantic-core"]
    pdfium = packages["pypdfium2"]
    packages["pydantic-core"] = replace(
        core, native_files={"pydantic_core/_pydantic_core.cp313-win_amd64.pyd": "0" * 64}
    )
    packages["pypdfium2"] = replace(pdfium, native_files={"pypdfium2_raw/pdfium.dll": "0" * 64})
    manifest = replace(plan, packages=packages)
    assert validate_locked_manifest(manifest, project, lock) == manifest
    missing = dict(packages)
    del missing["tzdata"]
    with pytest.raises(RuntimeContractError, match="inventory"):
        validate_locked_manifest(replace(manifest, packages=missing), project, lock)
    altered = dict(packages)
    altered["pydantic"] = replace(altered["pydantic"], wheel=packages["pypdf"].wheel)
    with pytest.raises(RuntimeContractError, match="identity"):
        validate_locked_manifest(replace(manifest, packages=altered), project, lock)


def test_callable_requires_isolation_and_trusted_inventory(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace

    import pytest

    from deploy_vii.runtime import readiness
    from deploy_vii.runtime.manifest import RuntimeContractError, RuntimeManifest

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    empty = RuntimeManifest(derive_requirements(project, lock).declaration, {})
    monkeypatch.setattr(sys, "dont_write_bytecode", False)
    with pytest.raises(RuntimeContractError, match="Python -I -B"):
        readiness.preflight(empty, release_root=ROOT)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    monkeypatch.setattr(sys, "flags", SimpleNamespace(isolated=1))
    with pytest.raises(RuntimeContractError, match="trusted verified release root"):
        readiness.preflight(empty)
    with pytest.raises(RuntimeContractError, match="inventory"):
        readiness.preflight(empty, release_root=ROOT)


def test_foreign_loaded_module_and_syntax_error(monkeypatch, tmp_path) -> None:
    import sys
    from types import ModuleType

    from deploy_vii.runtime import readiness
    from deploy_vii.runtime.manifest import LockedPackage

    foreign = ModuleType("pydantic")
    foreign.__file__ = str(tmp_path / "foreign.py")
    foreign.__version__ = "9.0"
    monkeypatch.setitem(sys.modules, "pydantic", foreign)
    installed = readiness._Installed(tmp_path / "installed", frozenset({"pydantic/__init__.py"}))
    report = readiness.PackageReadiness(True, "2.14.1", installed_version="2.14.1")
    observed = readiness._loaded({"pydantic": report}, {"pydantic": installed})["pydantic"]
    assert (observed.load_state, observed.loaded_version, observed.issue) == (
        "loaded",
        "9.0",
        "import_identity_mismatch",
    )

    def syntax_error(_name):
        raise SyntaxError("bad module")

    monkeypatch.setattr(readiness, "import_module", syntax_error)
    package = LockedPackage("2.14.1", "pydantic-2.14.1-py3-none-any.whl", "0" * 64, True, {})
    assert readiness._probe_identity("pydantic", installed, package) == "import_failed"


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


def test_requirements_cli_writes_canonical_bytes(monkeypatch) -> None:
    import io
    import sys

    from tools import windows_runtime

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    plan = derive_requirements(project, lock)
    output = io.BytesIO()
    stdout = io.TextIOWrapper(output, encoding="utf-8", newline="\r\n")
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "argv", ["windows_runtime", "--project", str(ROOT), "--requirements"])
    result = windows_runtime.main()
    stdout.flush()
    assert result == 0
    assert b"\r" not in output.getvalue()
    assert output.getvalue() == windows_runtime._requirements(plan).encode("utf-8")

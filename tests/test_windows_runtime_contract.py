"""Regression checks for the Windows preparation contract."""

import ast
import builtins
import copy
import hashlib
import sys
import tomllib
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from deploy_vii.runtime import readiness
from deploy_vii.runtime.manifest import LockedPackage, RuntimeDeclaration
from react_frontend import runtime_diagnostics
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
    assert runtime_diagnostics._PACKAGES == plan.packages.keys()
    assert plan.declaration.python == "3.13.17"
    assert plan.packages["pydantic-core"].version == "2.50.1"
    assert plan.packages["pydantic-core"].wheel.endswith("cp313-cp313-win_amd64.whl")
    assert plan.packages["pypdfium2"].version == "5.15.2"
    assert not plan.packages["pypdfium2"].required


def test_interpreter_refuses_wrong_architecture(monkeypatch: pytest.MonkeyPatch) -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    target = RuntimeDeclaration.parse(project["tool"]["credit-os"]["windows-runtime"])
    windows_sys = SimpleNamespace(
        platform="win32",
        implementation=SimpleNamespace(name="cpython"),
        version_info=SimpleNamespace(releaselevel="final"),
    )
    monkeypatch.setattr(readiness, "sys", windows_sys)
    monkeypatch.setattr(readiness.platform, "python_version", lambda: target.python)
    config = {"EXT_SUFFIX": f".{target.abi}-{target.platform}.pyd", "Py_GIL_DISABLED": 0}
    monkeypatch.setattr(readiness.sysconfig, "get_config_var", config.get)
    wheel_platform = target.platform
    bits = 64
    assert readiness._interpreter_matches(target, wheel_platform, bits)
    assert not readiness._interpreter_matches(target, wheel_platform, 32)
    assert not readiness._interpreter_matches(target, "win32", bits)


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


@pytest.mark.parametrize("suffix", [".py", "/__init__.py", ".cp313-win_amd64.pyd"])
@pytest.mark.parametrize("owned", [False, True])
def test_loaded_non_probe_uses_its_own_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, suffix: str, owned: bool
) -> None:
    name = "fixture-distribution"
    module = ModuleType("s1_non_probe")
    root = tmp_path.resolve()
    record = module.__name__ + suffix
    module.__file__ = str(root / (record if owned else "foreign.py"))
    vars(module)["__version__"] = "1.0"
    monkeypatch.setitem(sys.modules, module.__name__, module)

    installed = readiness._Installed(root, frozenset({record}))
    report = readiness.PackageReadiness(True, "1.0", installed_version="1.0")
    observed = readiness._loaded({name: report}, {name: installed})[name]
    assert (observed.load_state, observed.loaded_version, observed.issue) == (
        "loaded",
        "1.0",
        None if owned else "import_identity_mismatch",
    )


def test_loaded_optional_package_without_installation_is_mismatched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = ModuleType("pypdfium2")
    module.__file__ = str(tmp_path / "foreign" / "pypdfium2" / "__init__.py")
    monkeypatch.setattr(readiness, "sys", SimpleNamespace(modules={module.__name__: module}))
    report = readiness.PackageReadiness(False, "5.15.2", issue="missing")
    observed = readiness._loaded({module.__name__: report}, {})[module.__name__]
    assert observed.issue == "import_identity_mismatch"
    assert not readiness._package_ready(observed)


@pytest.mark.parametrize("error_type", [SyntaxError, TypeError])
def test_sqlite_import_error_refuses_fts5(
    monkeypatch: pytest.MonkeyPatch, error_type: type[Exception]
) -> None:
    original_import = builtins.__import__

    def broken_import(name: str, *args: Any, **kwargs: Any) -> object:
        if name == "sqlite3":
            raise error_type("broken sqlite3")
        return original_import(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "__import__", broken_import)
        supported = readiness._sqlite_supports_fts5()
    assert supported is False


@pytest.mark.parametrize("name", ["pydantic-core", "github-copilot-sdk"])
@pytest.mark.parametrize("error_type", [TypeError, NameError, KeyError])
def test_probe_import_error_is_reported(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, error_type: type[Exception]
) -> None:
    def broken_import(_module: str) -> ModuleType:
        raise error_type("broken probe")

    monkeypatch.setattr(readiness, "import_module", broken_import)
    installed = readiness._Installed(tmp_path, frozenset())
    package = LockedPackage("1.0", "fixture-1.0-py3-none-any.whl", "0" * 64, True, {})
    assert readiness._probe_identity(name, installed, package) == "import_failed"


@pytest.mark.parametrize(
    ("name", "inventory_issue", "probe_issue", "ready"),
    [
        ("pypdfium2", None, "import_failed", True),
        ("pypdfium2", "native_file_missing", None, True),
        ("pypdfium2", "native_file_unreadable", None, True),
        ("pypdfium2", "native_file_outside_release", None, False),
        ("pypdfium2", "native_hash_mismatch", None, False),
        ("pypdfium2", None, "import_identity_mismatch", False),
        ("pydantic-core", "native_file_unreadable", None, False),
        ("pydantic-core", None, "import_failed", False),
        ("github-copilot-sdk", None, "import_failed", True),
    ],
)
def test_preflight_applies_capability_rule(
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    inventory_issue: readiness.PackageIssue | None,
    probe_issue: readiness.PackageIssue | None,
    ready: bool,
) -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    manifest = derive_requirements(project, lock)
    reports = {
        key: readiness.PackageReadiness(
            package.required,
            package.version,
            package.version,
            issue=inventory_issue if key == name else None,
        )
        for key, package in manifest.packages.items()
    }
    installed = {key: readiness._Installed(ROOT, frozenset()) for key in reports}
    probes: list[str] = []

    def probe(
        key: str, _location: readiness._Installed, _package: LockedPackage
    ) -> readiness.PackageIssue | None:
        probes.append(key)
        return probe_issue if key == name else None

    monkeypatch.setattr(
        readiness,
        "sys",
        SimpleNamespace(dont_write_bytecode=True, flags=SimpleNamespace(isolated=1), modules={}),
    )
    monkeypatch.setattr(readiness, "validate_release_manifest", lambda value, _root: value)
    monkeypatch.setattr(readiness, "_interpreter_matches", lambda *_: True)
    monkeypatch.setattr(readiness, "_package_inventory", lambda _: (reports, installed))
    monkeypatch.setattr(readiness, "_sqlite_supports_fts5", lambda: True)
    monkeypatch.setattr(readiness, "_probe_identity", probe)

    report = readiness.preflight(manifest, release_root=ROOT)
    assert report.offline_ready is ready
    assert report.packages[name].issue == (inventory_issue or probe_issue)
    assert (name in probes) is (inventory_issue is None)
    assert ("github-copilot-sdk" in probes) is ready
    assert report.sdk_import_verified is (ready and name != "github-copilot-sdk")


def test_native_file_linked_outside_installation_is_refused(tmp_path: Path) -> None:
    root = tmp_path.resolve() / "installed"
    root.mkdir()
    outside = root.parent / "outside.dll"
    content = b"fixture native bytes"
    outside.write_bytes(content)
    (root / "pdfium.dll").symlink_to(outside)
    package = LockedPackage(
        "1.0",
        "fixture-1.0-py3-none-any.whl",
        "0" * 64,
        False,
        {"pdfium.dll": hashlib.sha256(content).hexdigest()},
    )
    installed = readiness._Installed(root, frozenset({"pdfium.dll"}))
    assert readiness._native_issue(package, installed) == "native_file_outside_release"


def test_windows_runtime_tool_imports_are_declared() -> None:
    source = (ROOT / "tools/windows_runtime.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        alias.name.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported.update(
        node.module.partition(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module is not None
    )
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    first_party = set(project["tool"]["uv"]["build-backend"]["module-name"])
    third_party = imported - sys.stdlib_module_names - first_party
    dev = project["dependency-groups"]["dev"]
    declared = {
        canonicalize_name(Requirement(spec).name)
        for spec in [*project["project"]["dependencies"], *dev]
    }
    assert {canonicalize_name(name) for name in third_party} <= declared
    assert "packaging==26.3" in dev

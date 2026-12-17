"""The packaged runtime folder after a re-pin; offline fakes stand in for python.org and PyPI.

No download is made: `download` and `urlopen` are replaced, and the source trees the bundle
copies are small hand-made folders. Expected folder listings are written out here.
"""

import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "library_runtime", ROOT / "apps/issuer-library/packaging/runtime.py"
)
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


def fake_zip(folder: Path, name: str, files: dict[str, str]) -> Path:
    path = folder / name
    with zipfile.ZipFile(path, "w") as archive:
        for member, text in files.items():
            archive.writestr(member, text)
    return path


@pytest.fixture
def offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Fake sources and downloads; returns the names of the files 'downloaded'."""
    app, root, cache = tmp_path / "repo/apps/issuer-library", tmp_path / "repo", tmp_path / "cache"
    for name in [
        *("engine/bridge.py", "engine/store.py", "engine/catalog.json", "engine/run_workflow.py"),
        "update_library.py",
    ]:
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        (app / name).write_text("x")
    (app / "packaging").mkdir()
    (app / "packaging/Smoke-test.ps1").write_text("x")
    (root / "cases/context").mkdir(parents=True)
    (root / "cases/context/research-minimal.json").write_text("{}")
    for name in ["src", "docs/reuse/selected-methods", "docs/visualisations", "prompts"]:
        (root / name).mkdir(parents=True)
        (root / name / "keep.txt").write_text("x")
    (root / "src/deploy_workflow/credit_os").mkdir(parents=True)
    (root / "src/deploy_workflow/credit_os/store.py").write_text("STORE = 1")
    (root / "src/deploy_workflow/credit_os/catalog.json").write_text("{}")
    (root / "src/deploy_workflow/update_library.py").write_text("UPDATE = 1")
    (root / "src/deploy_workflow/signal").mkdir(parents=True)
    (root / "src/deploy_workflow/signal/service.py").write_text("SERVICE = 1")
    (root / "src/deploy_workflow/inbox").mkdir(parents=True)
    (root / "src/deploy_workflow/inbox/scheduler.py").write_text("SCHEDULER = 1")
    (root / "docs/visualisations/catalogue.csv").write_text("id\nV1\n")
    (root / runtime.RUBRIC_SOURCE).parent.mkdir(parents=True)
    (root / runtime.RUBRIC_SOURCE).write_text("rubric")
    (root / "docs/rulings").mkdir()
    (root / "docs/rulings/2026-11-09-inbox-automation.md").write_text("old ruling")
    (root / "docs/rulings/2026-11-04-live-module-tests.md").write_text("another ruling")
    cache.mkdir()
    downloaded: list[str] = []

    def download(url: str, sha: str, name: str) -> Path:
        downloaded.append(name)
        if name.startswith("python-"):
            return fake_zip(cache, name, {"python.exe": "x"})
        package, version = name.split("-")[:2]
        files = {f"{package}-{version}.dist-info/METADATA": f"Version: {version}"}
        files[f"{package}/__init__.py"] = version
        if version == "1":
            files[f"{package}/removed_in_2.py"] = "STALE = 1"
        return fake_zip(cache, name, files)

    def urlopen(url: str, timeout: int = 0) -> io.BytesIO:
        name, version = url.split("/pypi/")[1].split("/")[:2]
        wheel = f"{name}-{version}-py3-none-any.whl"
        return io.BytesIO(
            json.dumps(
                {"urls": [{"filename": wheel, "url": "u", "digests": {"sha256": "0"}}]}
            ).encode()
        )

    monkeypatch.setattr(runtime, "APP", app)
    monkeypatch.setattr(runtime, "ROOT", root)
    monkeypatch.setattr(runtime, "download", download)
    monkeypatch.setattr(runtime.urllib.request, "urlopen", urlopen)
    return downloaded


def site_listing(target: Path) -> list[str]:
    site = target / "engine/runtime/Lib/site-packages"
    return sorted(path.relative_to(site).as_posix() for path in site.rglob("*") if path.is_file())


def test_a_re_pinned_runtime_ships_only_the_new_wheels(
    tmp_path: Path, offline: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "windows-amd64"
    target.mkdir()
    monkeypatch.setattr(runtime, "PINS", {"pypdf": "1", "openpyxl": "1"})
    runtime.bundle(target, "amd64")
    # A pin bumped (pypdf 1 -> 2) and a package dropped (openpyxl): nothing of either old one stays.
    monkeypatch.setattr(runtime, "PINS", {"pypdf": "2"})
    runtime.bundle(target, "amd64")
    assert site_listing(target) == ["pypdf-2.dist-info/METADATA", "pypdf/__init__.py"]
    manifest = json.loads((target / "engine/runtime-manifest.json").read_text())
    assert {name: record["version"] for name, record in manifest["wheels"].items()} == {
        "pypdf": "2"
    }
    assert (target / "engine/runtime/python.exe").is_file()
    # The embeddable Python ignores PYTHONPATH and the script's folder: engine/src (deploy_workflow)
    # and engine (top-level launcher shims) must be listed. Paths are relative to the runtime.
    pth = (target / "engine/runtime/python313._pth").read_text().splitlines()
    assert pth == ["python313.zip", ".", "Lib\\site-packages", "..\\src", "..", "import site"]


def test_the_same_pins_reuse_the_runtime_without_a_download(
    tmp_path: Path, offline: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "windows-amd64"
    target.mkdir()
    monkeypatch.setattr(runtime, "PINS", {"pypdf": "1"})
    runtime.bundle(target, "amd64")
    assert offline == ["python-3.13.15-embed-amd64.zip", "pypdf-1-py3-none-any.whl"]
    runtime.bundle(target, "amd64")
    assert len(offline) == 2
    assert "pypdf/removed_in_2.py" in site_listing(target)


def test_a_reused_runtime_gets_the_current_pth_text(
    tmp_path: Path, offline: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "windows-amd64"
    target.mkdir()
    monkeypatch.setattr(runtime, "PINS", {"pypdf": "1"})
    runtime.bundle(target, "amd64")
    pth = target / "engine/runtime/python313._pth"
    pth.write_text("python313.zip\n.\nLib\\site-packages\nimport site\n")  # An older build.
    runtime.bundle(target, "amd64")
    assert len(offline) == 2  # Reused, not downloaded again.
    assert pth.read_text() == "python313.zip\n.\nLib\\site-packages\n..\\src\n..\nimport site\n"


def test_a_linked_runtime_folder_is_refused_and_its_target_kept(
    tmp_path: Path, offline: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    target, outside = tmp_path / "windows-amd64", tmp_path / "elsewhere"
    (target / "engine").mkdir(parents=True)
    outside.mkdir()
    (outside / "precious.txt").write_text("keep")
    (target / "engine/runtime").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(runtime, "PINS", {"pypdf": "1"})
    with pytest.raises(ValueError, match="outside the build"):
        runtime.bundle(target, "amd64")
    assert (outside / "precious.txt").read_text() == "keep"
    assert offline == []


def test_a_mac_build_has_no_runtime_to_clear(tmp_path: Path, offline: list[str]) -> None:
    target = tmp_path / "darwin-arm64"
    target.mkdir()
    runtime.bundle(target, None)
    assert not (target / "engine/runtime").exists()
    assert offline == []


def test_the_package_ships_the_static_library_and_its_windows_wrapper(
    tmp_path: Path, offline: list[str]
) -> None:
    target = tmp_path / "windows-amd64"
    engine = target / "engine"
    (engine / "credit_os").mkdir(parents=True)
    (engine / "credit_os/store.py").write_text("STALE = 1")
    runtime.bundle(target, None)
    assert (engine / "update_library.py").is_file() and (engine / "run_workflow.py").is_file()
    assert not (engine / "credit_os").exists()
    assert (engine / "src/deploy_workflow/credit_os/store.py").is_file()
    assert (engine / "src/deploy_workflow/credit_os/catalog.json").is_file()
    assert (engine / "src/deploy_workflow/update_library.py").is_file()
    # store.REPO is engine/ in the package, so visual_catalogue() reads this exact path.
    assert (engine / "docs/visualisations/catalogue.csv").read_text() == "id\nV1\n"
    # The launcher reads CP-2's Risk Rubric table from this file, relative to engine/.
    assert (engine / runtime.RUBRIC_SOURCE).read_text() == "rubric"
    assert not (engine / "static").exists()
    assert not (engine / "bridge.py").exists()  # The lean package has no server bridge.
    assert (engine / "src/deploy_workflow/inbox/scheduler.py").read_text() == "SCHEDULER = 1"
    assert (engine / "src").is_dir()
    raw = (target / "Run workflow.cmd").read_bytes()
    assert raw.startswith(b"@echo off\r\n") and b"\n" not in raw.replace(b"\r\n", b"")
    run = (target / "Run workflow.cmd").read_text()
    python = '"%~dp0engine\\runtime\\python.exe" -I -B -X utf8'
    assert f'{python} "%~dp0engine\\run_workflow.py" %*' in run
    assert not (target / "Update library.cmd").exists()
    assert not (target / "Start run page.cmd").exists()
    assert not (target / "Start watcher.cmd").exists()
    assert not (target / "Start signal.cmd").exists()  # Signal starts with the application.


def test_the_package_ships_the_signal_code_and_no_signal_page(
    tmp_path: Path, offline: list[str]
) -> None:
    target = tmp_path / "windows-amd64"
    target.mkdir()
    runtime.bundle(target, None)
    # Signal is hosted by the application: the engine ships its code and no page files.
    signal = target / "engine/src/deploy_workflow/signal"
    assert (signal / "service.py").read_text() == "SERVICE = 1"
    assert not (signal / "web").exists()
    assert not (target / "engine/credit_os/web").exists()


def test_the_package_ships_the_iq_third_party_register(
    tmp_path: Path, offline: list[str]
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    shipped = (third_party.FOLDER / third_party.REGISTER).read_bytes()
    relative = Path("src/deploy_workflow/iq/third_party/register.json")
    source = runtime.ROOT / relative
    source.parent.mkdir(parents=True)
    source.write_bytes(shipped)

    target = tmp_path / "bundle"
    target.mkdir()
    runtime.bundle(target, None)

    assert (target / "engine" / relative).read_bytes() == shipped


def test_the_package_purges_its_retired_files(tmp_path: Path, offline: list[str]) -> None:
    target = tmp_path / "windows-amd64"
    engine = target / "engine"
    (engine / "docs/templates").mkdir(parents=True)
    (engine / "docs/rulings").mkdir(parents=True)
    (engine / "credit_os/web").mkdir(parents=True)
    for name in ("Update library.cmd", "Start run page.cmd", "Start signal.cmd"):
        (target / name).write_text("legacy", encoding="utf-8")
    for name in (
        "engine/docs/templates/context-form.html",
        "engine/docs/rulings/2026-11-11-run-start-submit.md",
        "engine/credit_os/web/index.html",
    ):
        (target / name).write_text("legacy", encoding="utf-8")
    runtime.bundle(target, None)
    assert not (target / "Update library.cmd").exists()
    assert not (target / "Start run page.cmd").exists()
    assert not (target / "Start signal.cmd").exists()  # It started the removed `signal serve`.
    assert not (engine / "docs/templates/context-form.html").exists()
    assert not (engine / "docs/rulings/2026-11-11-run-start-submit.md").exists()
    assert not (engine / "credit_os").exists()


def test_bundle_refuses_to_purge_retired_files_through_a_linked_engine(tmp_path: Path) -> None:
    target, outside = tmp_path / "windows-amd64", tmp_path / "outside"
    target.mkdir()
    (outside / "docs/templates").mkdir(parents=True)
    retired = outside / "docs/templates/context-form.html"
    retired.write_text("preserve", encoding="utf-8")
    (target / "engine").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="Refusing"):
        runtime.bundle(target, None)
    assert retired.read_text(encoding="utf-8") == "preserve"


def test_a_linked_engine_folder_is_refused_before_anything_is_deleted(tmp_path: Path) -> None:
    # The engine folder itself leads out of the build: neither its runtime nor manifest is removed.
    target, outside = tmp_path / "windows-amd64", tmp_path / "elsewhere"
    target.mkdir()
    (outside / "runtime").mkdir(parents=True)
    (outside / "runtime/precious.txt").write_text("keep")
    (outside / "runtime-manifest.json").write_text("{}")
    (target / "engine").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="outside the build"):
        runtime.clear_runtime(
            target, target / "engine/runtime", target / "engine/runtime-manifest.json"
        )
    assert (outside / "runtime/precious.txt").read_text() == "keep"
    assert (outside / "runtime-manifest.json").read_text() == "{}"


def test_a_runtime_path_that_climbs_out_of_the_build_is_refused(tmp_path: Path) -> None:
    # Expected by hand: engine/../../elsewhere/runtime resolves to tmp_path/elsewhere/runtime,
    # which is outside tmp_path/build, so nothing is deleted.
    target, outside = tmp_path / "build", tmp_path / "elsewhere"
    (target / "engine").mkdir(parents=True)
    (outside / "runtime").mkdir(parents=True)
    (outside / "runtime/precious.txt").write_text("keep")
    manifest = target / "engine/runtime-manifest.json"
    manifest.write_text("{}")
    with pytest.raises(ValueError, match="outside the build"):
        runtime.clear_runtime(target, target / "engine/../../elsewhere/runtime", manifest)
    assert (outside / "runtime/precious.txt").read_text() == "keep"
    assert manifest.read_text() == "{}"


def test_a_missing_runtime_folder_is_created_empty_and_the_manifest_removed(
    tmp_path: Path,
) -> None:
    target = tmp_path / "build"
    (target / "engine").mkdir(parents=True)
    manifest = target / "engine/runtime-manifest.json"
    manifest.write_text("{}")
    runtime.clear_runtime(target, target / "engine/runtime", manifest)
    assert (target / "engine/runtime").is_dir() and not list((target / "engine/runtime").iterdir())
    assert not manifest.exists()


def test_a_real_bundle_runs_the_signal_service_from_the_bundle_and_ships_no_signal_page(
    tmp_path: Path,
) -> None:
    """The repository's own sources, bundled for a Mac (no runtime, so no download)."""
    target = tmp_path / "bundle"
    target.mkdir()
    runtime.bundle(target, None)
    engine = target / "engine"
    assert not (engine / "credit_os").exists()
    assert (engine / "src/deploy_workflow/credit_os/store.py").is_file()
    assert (engine / "src/deploy_workflow/credit_os/catalog.json").is_file()
    assert (engine / "src/deploy_workflow/update_library.py").is_file()
    # The bundled Python's path file lists engine/src and engine: with those two roots first, the
    # library, the engine and the Signal service (with its snapshot) are the bundle's own.
    probe = (
        "import pathlib, sys; sys.path[:0] = sys.argv[1:3]\n"
        "import deploy_workflow.credit_os.store as c\n"
        "import deploy_workflow.update_library as u\n"
        "import deploy_workflow.signal.service as s\n"
        "import deploy_workflow.signal.snapshot as n\n"
        "assert u.PACKAGED is True\n"
        "assert u.ROOT.resolve() == pathlib.Path(sys.argv[2]).resolve()\n"
        "print(c.__file__, u.__file__, s.__file__, n.__file__, sep='\\n')"
    )
    roots = [str(engine / "src"), str(engine)]
    found = subprocess.run(
        [sys.executable, "-I", "-c", probe, *roots], capture_output=True, text=True, check=True
    ).stdout.split("\n")
    assert all(Path(line).is_relative_to(engine / "src") for line in found[:4]), found
    ws = tmp_path / "ws"
    (ws / "runs").mkdir(parents=True)
    subprocess.run(
        [sys.executable, "-I", str(engine / "update_library.py"), "--workspace", str(ws)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert (ws / "library/library.db").is_file()
    signal = engine / "src/deploy_workflow/signal"
    assert (signal / "service.py").is_file() and not (signal / "web").exists()
    assert not list((engine / "src").rglob("*.test.cjs"))

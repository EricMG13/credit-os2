from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from tools import package_react_windows
from tools.package_react_windows import PROJECT, SOURCE_PATHS, git, validate_source, write_bundle


@pytest.mark.parametrize("entry", ["../outside", "src/.env", "proof/key.pem", "web/dist/data.js"])
def test_refuses_unsafe_or_stale_source_entries(entry):
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr(entry, "not for the package")
        with pytest.raises(ValueError, match="unsupported"):
            validate_source(source)


def test_keeps_runtime_and_compiled_assets_at_the_archive_root(tmp_path):
    dist = tmp_path / "web/dist"
    dist.mkdir(parents=True)
    (tmp_path / "SOURCE-COMMIT.txt").write_bytes(b"candidate\n")
    (tmp_path / "proof-artifacts").mkdir()
    manifest = "proof-artifacts/connected-build-manifest.json"
    (tmp_path / manifest).write_bytes(b"retained")
    (dist / "connected-assets").mkdir()
    (dist / "connected-assets/source-provenance.json").write_bytes(b"served")
    (dist / "index.html").write_text("<title>Credit OS 2</title>")
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr("Run-React-Proof.cmd", "echo proof")
        source.writestr("uv.lock", "")
        source.writestr("web/package-lock.json", "{}")
        source.writestr("proof/northbridge-filing.txt", "synthetic")
        validate_source(source)
        output = tmp_path / "candidate.zip"
        write_bundle(source, tmp_path, output)
    with ZipFile(output) as archive:
        assert set(archive.namelist()) == {
            "Run-React-Proof.cmd",
            "uv.lock",
            "web/package-lock.json",
            "proof/northbridge-filing.txt",
            "web/dist/index.html",
            "web/dist/connected-assets/source-provenance.json",
            manifest,
            "SOURCE-COMMIT.txt",
        }
        assert archive.read(manifest) == b"retained"
        assert archive.read("web/dist/connected-assets/source-provenance.json") == b"served"
        assert archive.read("SOURCE-COMMIT.txt") == b"candidate\n"


def test_selected_sources_include_the_react_design_specs() -> None:
    payload = git(PROJECT, "archive", "--format=zip", "HEAD", "--", *SOURCE_PATHS)
    with ZipFile(BytesIO(payload)) as archive:
        for name in (
            "DESIGN.md",
            "PRODUCT.md",
            "docs/design/design-system.md",
            "docs/design/screen-map.md",
            "tests/fixtures/cp1-instruction-pr/answer-key.json",
        ):
            assert archive.read(name) == (PROJECT / name).read_bytes()
        assert not any(
            name.startswith("apps/issuer-library/credit_os/web/") for name in archive.namelist()
        )
        assert "docs/templates/context-form.html" not in archive.namelist()
        assert "docs/COPILOT.md" in archive.namelist()


def test_build_fingerprints_the_same_source_that_the_zip_delivers(tmp_path, monkeypatch):
    expected = git(PROJECT, "rev-parse", "HEAD")

    def build(workspace):
        assert (workspace / "SOURCE-COMMIT.txt").read_bytes() == expected
        assert not (workspace / "apps/issuer-library/credit_os/web").exists()
        assert not (workspace / "docs/templates/context-form.html").exists()
        (workspace / "web/dist").mkdir()
        (workspace / "proof-artifacts").mkdir()
        (workspace / "proof-artifacts/connected-build-manifest.json").write_bytes(b"retained")

    monkeypatch.setattr(package_react_windows, "build_web", build)
    output = tmp_path / "candidate.zip"
    package_react_windows.package(PROJECT, "HEAD", output)
    with ZipFile(output) as archive:
        assert archive.read("SOURCE-COMMIT.txt") == expected
        assert archive.read("proof-artifacts/connected-build-manifest.json") == b"retained"


def test_source_paths_has_unique_cp1_answer_key():
    assert SOURCE_PATHS.count(package_react_windows.CP1_ANSWER_KEY) == 1


@pytest.mark.parametrize(
    "entry",
    [
        "proof/KEY.PEM",
        "docs/Note.RTF",
        "secret.Key",
        "Web/Dist/app.js",
        "WEB/DIST/data.js",
        ".ENV",
        ".env.local",
        "sub/.ENV.production",
        "src/Node_Modules/pkg.js",
        "app/.VENV/bin",
    ],
)
def test_validate_source_rejects_case_insensitive_unsafe_entries(entry):
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr(entry, "not for the package")
        with pytest.raises(ValueError, match="unsupported"):
            validate_source(source)


def test_validate_source_allows_env_example() -> None:
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr(".env.example", "EXAMPLE=1\n")
        source.writestr("web/.env.example", "EXAMPLE=2\n")
        allowed = (
            "console.txt|com10.txt|nullable.py|Run-React-Proof.cmd|"
            "apps/issuer-library/packaging/Smoke-test.ps1|windows/Start Credit OS.cmd"
        )
        for name in allowed.split("|"):
            source.writestr(name, "payload")
        validate_source(source)


def test_build_web_requires_connected_html(tmp_path, monkeypatch):
    (tmp_path / "web/public").mkdir(parents=True)
    (tmp_path / "web/public/data.js").write_bytes(b"window.DATA = null;\n")

    def fake_run(cmd, cwd, check):
        if cmd[-1] == "build":
            dist = cwd / "dist"
            dist.mkdir(parents=True, exist_ok=True)
            (dist / "index.html").write_text("<html>index</html>")
            (dist / "data.js").write_bytes(b"window.DATA = null;\n")
            (dist / "snapshot-assets").mkdir(exist_ok=True)
            (dist / "snapshot-assets/snapshot.js").write_text("")
            (dist / "snapshot-assets/snapshot.css").write_text("")

    monkeypatch.setattr(package_react_windows.shutil, "which", lambda _name: "npm")
    monkeypatch.setattr(package_react_windows.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match=r"connected\.html"):
        package_react_windows.build_web(tmp_path)

    # Succeeds once connected.html is also produced.
    (tmp_path / "web/dist/connected.html").write_text("<html>connected</html>")
    package_react_windows.build_web(tmp_path)


@pytest.mark.parametrize("missing", ["snapshot.js", "snapshot.css"])
def test_build_web_requires_the_snapshot_assets(tmp_path, monkeypatch, missing):
    (tmp_path / "web/public").mkdir(parents=True)
    (tmp_path / "web/public/data.js").write_bytes(b"window.DATA = null;\n")

    def fake_run(cmd, cwd, check):
        if cmd[-1] == "build":
            assets = cwd / "dist/snapshot-assets"
            assets.mkdir(parents=True, exist_ok=True)
            for name in ("index.html", "connected.html"):
                (cwd / "dist" / name).write_text("<html></html>")
            (cwd / "dist/data.js").write_bytes(b"window.DATA = null;\n")
            for name in {"snapshot.js", "snapshot.css"} - {missing}:
                (assets / name).write_text("")

    monkeypatch.setattr(package_react_windows.shutil, "which", lambda _name: "npm")
    monkeypatch.setattr(package_react_windows.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match=rf"snapshot-assets/{missing}".replace(".", r"\.")):
        package_react_windows.build_web(tmp_path)


def test_write_bundle_rejects_post_build_case_fold_collisions(tmp_path, monkeypatch):
    dist = tmp_path / "web/dist"
    dist.mkdir(parents=True)
    (tmp_path / "SOURCE-COMMIT.txt").write_bytes(b"candidate\n")
    (tmp_path / "proof-artifacts").mkdir()
    (tmp_path / "proof-artifacts/connected-build-manifest.json").write_bytes(b"retained")
    (dist / "index.html").write_text("<html>index</html>")

    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr("source-commit.txt", "collision")
        output = tmp_path / "candidate.zip"
        with pytest.raises(ValueError, match="duplicate Windows archive path"):
            write_bundle(source, tmp_path, output)

    # Rejects case-variant entries inside web/dist (e.g. on case-sensitive filesystems).
    (dist / "app.js").write_text("a")
    other = tmp_path / "App.js"
    other.write_text("b")
    real_rglob = type(dist).rglob
    real_relative_to = type(dist).relative_to

    def fake_rglob(self, pattern):
        if self == dist:
            return [dist / "app.js", other]
        return real_rglob(self, pattern)

    def fake_relative_to(self, base):
        if self == other:
            return package_react_windows.PurePosixPath("App.js")
        return real_relative_to(self, base)

    monkeypatch.setattr(type(dist), "rglob", fake_rglob)
    monkeypatch.setattr(type(dist), "relative_to", fake_relative_to)
    clean_source = BytesIO()
    with ZipFile(clean_source, "w") as source:
        source.writestr("uv.lock", "")
        with pytest.raises(ValueError, match="duplicate Windows archive path"):
            write_bundle(source, tmp_path, tmp_path / "dist-collision.zip")

    # Rejects unsafe build artifacts inside web/dist (e.g. .pem).
    monkeypatch.undo()
    (dist / "secret.PEM").write_text("nope")
    clean_source = BytesIO()
    with ZipFile(clean_source, "w") as source:
        source.writestr("uv.lock", "")
        with pytest.raises(ValueError, match="unsupported build entry"):
            write_bundle(source, tmp_path, tmp_path / "dist-unsafe.zip")


def _build_test_web(workspace: Path) -> None:
    (workspace / "web/dist").mkdir(parents=True)
    (workspace / "web/dist/index.html").write_text("<html></html>")
    (workspace / "proof-artifacts").mkdir()
    (workspace / "proof-artifacts/connected-build-manifest.json").write_bytes(b"retained")


def test_package_keeps_commit_bytes_with_crlf_git_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    settings = (("core.autocrlf", "true"), ("core.eol", "crlf"))
    for index, (key, value) in enumerate(settings):
        monkeypatch.setenv(f"GIT_CONFIG_KEY_{index}", key)
        monkeypatch.setenv(f"GIT_CONFIG_VALUE_{index}", value)
    monkeypatch.setattr(package_react_windows, "build_web", _build_test_web)
    output = tmp_path / "candidate.zip"
    package_react_windows.package(PROJECT, "HEAD", output)
    with ZipFile(output) as archive:
        for name in ("windows/bootstrap.py", "react_frontend/windows_entry.py"):
            assert archive.read(name) == git(PROJECT, "cat-file", "blob", f"HEAD:{name}")
        guide = "docs/windows-release.md"
        assert archive.read(guide) == git(PROJECT, "cat-file", "blob", f"HEAD:{guide}")


def test_package_omits_guide_absent_from_selected_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    git(tmp_path, "init")
    (tmp_path / "README.md").write_bytes(b"Older release\n")
    git(tmp_path, "add", "README.md")
    identity = ("-c", "user.name=Package Fixture", "-c", "user.email=package@example.invalid")
    git(tmp_path, *identity, "-c", "commit.gpgsign=false", "commit", "-m", "Older release")
    guide = "docs/windows-release.md"

    monkeypatch.setattr(package_react_windows, "SOURCE_PATHS", ("README.md",))
    monkeypatch.setattr(package_react_windows, "build_web", _build_test_web)
    output = tmp_path / "candidate.zip"
    package_react_windows.package(tmp_path, "HEAD", output)
    with ZipFile(output) as archive:
        assert archive.read("README.md") == b"Older release\n"
        assert guide not in archive.namelist()


def test_package_rejects_corrupt_zip_before_writing_sha256(tmp_path, monkeypatch):
    monkeypatch.setattr(package_react_windows, "build_web", _build_test_web)
    monkeypatch.setattr(ZipFile, "testzip", lambda _self: "web/dist/index.html")
    output = tmp_path / "candidate.zip"
    with pytest.raises(ValueError, match=r"corrupt package archive entry: web/dist/index\.html"):
        package_react_windows.package(PROJECT, "HEAD", output)
    assert not output.exists()
    assert not output.with_suffix(".zip.sha256").exists()


def test_run_react_proof_cmd_checks_both_html_and_preserves_crlf():
    raw = (PROJECT / "Run-React-Proof.cmd").read_bytes()
    assert b"\r\n" in raw
    assert raw.count(b"\n") == raw.count(b"\r\n")
    text = raw.decode("ascii")
    assert r"web\dist\index.html" in text
    assert r"web\dist\connected.html" in text
    assert r"web\dist\snapshot-assets\snapshot.js" in text
    assert r"web\dist\snapshot-assets\snapshot.css" in text


REFUSED_SUFFIXES = (
    "bat cmd com cpl hta jse lnk msi pif ps1 psm1 reg scr url vbe vbs wsf "
    "wsh msc msp scf appref-ms db-journal sqlite-journal sqlite3-journal"
)


@pytest.mark.parametrize(
    "entry",
    [
        "proof/secret.pem.",
        "proof/secret.key ",
        ".env ",
        "NUL",
        "src/CON.py",
        "web/aux.txt",
        "COM1",
        "lpt9.json",
        *(f"{device}{digit}.txt" for device in ("com", "lpt") for digit in "0123456789¹²³"),
        "conin$",
        "conout$",
        "nul .txt",
        *(f"src/tool.{suffix}" for suffix in REFUSED_SUFFIXES.split()),
        "src/tool-JOURNAL",
        "run-react-proof.cmd",
        "a<b.txt",
        "a?b.txt",
        "",
        ".",
        "SOURCE-COMMIT.txt",
        "source-commit.txt/",
        "proof-artifacts/connected-build-manifest.json/",
    ],
)
def test_validate_source_rejects_windows_hazards_and_reserved_paths(entry: str) -> None:
    buf = BytesIO()
    with ZipFile(buf, "w") as source:
        source.writestr(entry, "" if entry.endswith("/") else "payload")
    buf.seek(0)
    with (
        ZipFile(buf) as source,
        pytest.raises(ValueError, match="unsupported source archive entry"),
    ):
        validate_source(source)


def test_validate_source_accepts_head_archive_and_rejects_dot_space_collision():
    payload = git(PROJECT, "archive", "--format=zip", "HEAD", "--", *SOURCE_PATHS)
    with ZipFile(BytesIO(payload)) as archive:
        validate_source(archive)
    written: set[str] = set()
    package_react_windows._record_archive_path(written, "a.txt")
    with pytest.raises(ValueError, match="duplicate Windows archive path"):
        package_react_windows._record_archive_path(written, "a.txt.")


def test_build_web_and_write_bundle_reject_symlinked_web_dist(tmp_path, monkeypatch):
    (tmp_path / "web").mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "web/dist").symlink_to(outside)

    monkeypatch.setattr(package_react_windows.shutil, "which", lambda _name: "npm")
    monkeypatch.setattr(package_react_windows.subprocess, "run", lambda *_a, **_kw: None)
    with pytest.raises(ValueError, match="unsupported build entry: web/dist"):
        package_react_windows.build_web(tmp_path)

    buf = BytesIO()
    with ZipFile(buf, "w") as source:
        source.writestr("uv.lock", "")
        with pytest.raises(ValueError, match="unsupported build entry: web/dist"):
            write_bundle(source, tmp_path, tmp_path / "out.zip")

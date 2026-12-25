"""Harness-ops sweep: the Windows packager data.js, index.html and credential-path checks."""

from io import BytesIO
from zipfile import ZipFile

import pytest

from deploy_vii.runtime import release_archive
from tests import test_repo_rules
from tests.test_package_react_windows import package_react_windows, validate_source
from tests.test_repo_rules import is_credential_file

_PLACEHOLDER = b"window.DATA = null;\n"
_OUTPUTS = (
    "index.html",
    "connected.html",
    "snapshot-assets/snapshot.js",
    "snapshot-assets/snapshot.css",
)


def _fake_build(tmp_path, monkeypatch, *, built_data: bytes, skip: str | None = None) -> None:
    (tmp_path / "web/public").mkdir(parents=True)
    (tmp_path / "web/public/data.js").write_bytes(_PLACEHOLDER)

    def fake_run(cmd, cwd, check):
        if cmd[-1] != "build":
            return
        dist = cwd / "dist"
        (dist / "snapshot-assets").mkdir(parents=True, exist_ok=True)
        for name in _OUTPUTS:
            if name != skip:
                (dist / name).write_text("x")
        (dist / "data.js").write_bytes(built_data)

    monkeypatch.setattr(package_react_windows.shutil, "which", lambda _name: "npm")
    monkeypatch.setattr(package_react_windows.subprocess, "run", fake_run)


def test_build_web_refuses_a_data_js_that_differs_from_the_placeholder(tmp_path, monkeypatch):
    _fake_build(tmp_path, monkeypatch, built_data=b"window.DATA = {issuer: 'real'};\n")
    with pytest.raises(ValueError, match="empty connected data placeholder"):
        package_react_windows.build_web(tmp_path)


def test_build_web_accepts_the_placeholder_data_js(tmp_path, monkeypatch):
    _fake_build(tmp_path, monkeypatch, built_data=_PLACEHOLDER)
    package_react_windows.build_web(tmp_path)


def test_build_web_requires_index_html(tmp_path, monkeypatch):
    _fake_build(tmp_path, monkeypatch, built_data=_PLACEHOLDER, skip="index.html")
    with pytest.raises(ValueError, match=r"web/dist/index\.html"):
        package_react_windows.build_web(tmp_path)


@pytest.mark.parametrize(
    "entry",
    [
        "src/secret.p12",
        "keys/id_rsa",
        "keys/id_rsa.pub",
        "src/credentials.json",
        "a/credentials.prod.json",
        "private/a.txt",
        "a/Private/a.txt",
        ".copilot-home/t",
        "x/.COPILOT-HOME/t",
        "src/SECRET.P12",
    ],
)
def test_validate_source_refuses_credential_paths(entry):
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr(entry, "not for the package")
        with pytest.raises(ValueError, match="unsupported source archive entry"):
            validate_source(source)


@pytest.mark.parametrize(
    "entry", ["tests/fixtures/credentials_schema.json", "src/x/id_rsa_test.py", "src/private.py"]
)
def test_validate_source_keeps_non_credential_lookalikes(entry):
    payload = BytesIO()
    with ZipFile(payload, "w") as source:
        source.writestr(entry, "fine")
        validate_source(source)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/secret.pfx", True),
        ("keys/truststore.jks", True),
        ("keys/id_ed25519", True),
        ("keys/id_ed25519.pub", True),
        ("keys/id_ecdsa", True),
        ("keys/id_ecdsa.pub", True),
        ("keys/id_dsa", True),
        ("keys/id_dsa.pub", True),
        (".netrc", True),
        ("sub/.npmrc", True),
        ("sub/.pypirc", True),
        ("ID_ED25519", True),
        ("deploy/CERT.PFX", True),
        ("src/secret.p12", True),
        ("keys/id_rsa", True),
        ("keys/id_rsa.pub", True),
        ("src/credentials.json", True),
        ("a/credentials.prod.json", True),
        ("private/a.txt", True),
        (".copilot-home/t", True),
        (".env", True),
        (".ENV", True),
        ("web/.env.local", True),
        ("sub/.env.prod", True),
        (".env.example", False),
        ("web/.env.example", False),
        ("sub/.ENV.EXAMPLE", False),
        ("tests/fixtures/credentials_schema.json", False),
        ("src/x/id_rsa_test.py", False),
        ("src/x/id_ed25519_test.py", False),
        ("src/private.py", False),
        ("docs/env.md", False),
    ],
)
def test_credential_archive_filter_matches_repo_rules(path: str, expected: bool) -> None:
    archive_unsafe = package_react_windows._is_unsafe_archive_path(
        path, is_symlink=False, reject_web_dist=True
    )
    assert is_credential_file(path) is expected
    assert archive_unsafe is expected


def test_credential_constants_match_repo_rules() -> None:
    assert set(release_archive.CREDENTIAL_SUFFIXES) == set(test_repo_rules._CREDENTIAL_SUFFIXES)
    assert release_archive.CREDENTIAL_SUFFIXES == test_repo_rules._CREDENTIAL_SUFFIXES
    assert release_archive.CREDENTIAL_DIRS == test_repo_rules._CREDENTIAL_DIRS
    assert release_archive.CREDENTIAL_SSH_KEYS == test_repo_rules._CREDENTIAL_SSH_KEYS
    assert release_archive.CREDENTIAL_NAMES == test_repo_rules._CREDENTIAL_FILENAMES

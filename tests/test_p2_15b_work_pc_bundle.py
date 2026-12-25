"""Focused checks for Work PC release members, diagnostics, and shape redaction."""

from __future__ import annotations

import ctypes
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from deploy_workflow.sector_rv_refresh import REFRESH_CMD_ENV
from tools import build_work_pc_bundle as bundle
from tools import capture_work_pc_shape as shape
from tools import work_pc_doctor as doctor


@pytest.mark.parametrize(
    "case",
    [
        (3, json.dumps([sys.executable]), True, True),
        (4, json.dumps([sys.executable]), False, True),
        (0, json.dumps([sys.executable]), False, True),
        (1, json.dumps([sys.executable]), False, True),
        (3, '["unterminated', True, False),
        (3, "[]", True, False),
        (3, "", True, False),
        (3, "no-such-work-pc-refresher-178a39", True, False),
    ],
)
def test_doctor_prints_json_and_uses_windows_drive_type(
    case: tuple[int, str, bool, bool],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    drive, command, drive_ok, refresh_ok = case
    seen = []

    def drive_type(root: str) -> int:
        seen.append(root)
        return drive

    loader = SimpleNamespace(kernel32=SimpleNamespace(GetDriveTypeW=drive_type))
    monkeypatch.setattr(ctypes, "windll", loader, raising=False)
    monkeypatch.setenv(REFRESH_CMD_ENV, command)
    monkeypatch.setattr(sys, "argv", ["work_pc_doctor.py", "--json", "--root", str(tmp_path)])

    status = doctor.main()
    checks = json.loads(capsys.readouterr().out)["checks"]
    by_name = {check["name"]: check for check in checks}

    assert seen == [tmp_path.resolve().anchor]
    assert set(by_name) == {"drive", "refresh", "fts5", "pdf", "ocr", "iq"}
    assert by_name["drive"]["status"] == ("pass" if drive_ok else "fail")
    assert by_name["refresh"]["status"] == ("pass" if refresh_ok else "fail")
    assert {check["status"] for check in checks} <= {"pass", "fail"}
    failures = [check for check in checks if check["status"] == "fail"]
    assert all(check["detail"] for check in failures)
    assert status == int(bool(failures))


def test_shape_prints_and_saves_only_allowed_profile_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    confidential_path = str(tmp_path / "Confidential Issuer")
    profile = tmp_path / "profile.json"
    profile.write_text(
        json.dumps(
            {
                "WebSearchProvider": {"provider": "command", "command": confidential_path},
                "ModelConfigOverlay": {"enabled": True, "token": "secret-token"},
                "SectorRvRefresher": {"provider": confidential_path},
                "UnknownSection": {"enabled": True, "api_key": "secret-api-key"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(shape, "PROFILE", profile)
    monkeypatch.setenv(REFRESH_CMD_ENV, confidential_path)
    monkeypatch.setattr(sys, "argv", ["capture_work_pc_shape.py", "--root", confidential_path])
    shape.main()
    stdout = capsys.readouterr().out
    report = json.loads(stdout)
    assert report["deployment_profile"] == {
        "WebSearchProvider": "command",
        "ModelConfigOverlay": True,
        "SectorRvRefresher": None,
    }
    for text in ("Confidential Issuer", "secret-token", "secret-api-key", "UnknownSection"):
        assert text not in stdout
    assert isinstance(report["fts5"], bool)
    assert set(report["tools"]) == {"pdftoppm", "tesseract"}
    assert "github-copilot-sdk" in report["packages"]

    output = tmp_path / "shape.json"
    monkeypatch.setattr(sys, "argv", [*sys.argv, "--output", str(output)])
    shape.main()
    assert output.read_text(encoding="utf-8") == stdout
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "name",
    [
        "src/../escape.py",
        "/absolute.py",
        "C:/windows.py",
        r"src\file.py",
        "src/NUL.txt",
        "src/.env",
        "src/file.py ",
        "Docs/readme.md",
        "web/dist/Proof/item.js",
        "src/Run-React-Proof.cmd",
        "proof-artifacts/receipt.json",
    ],
)
def test_windows_archive_rejects_invalid_release_paths(name: str) -> None:
    with pytest.raises(ValueError, match="unsupported Work PC archive entry"):
        bundle._validate_release_path(name)


def test_windows_archive_rejects_dist_link(tmp_path: Path) -> None:
    target = tmp_path / "outside.js"
    target.write_bytes(b"outside the release")
    dist = tmp_path / "web/dist"
    dist.mkdir(parents=True)
    (dist / "linked.js").symlink_to(target)

    with pytest.raises(ValueError, match="unsupported Work PC archive entry"):
        list(bundle._dist_files(tmp_path))


def test_bundle_emits_only_release_members_and_hashes_exact_bytes(tmp_path: Path) -> None:
    inputs = {
        "docs/reuse/selected-methods/manifest.json": b"{ }\n",
        "src/deploy_workflow/example.py": b"# release source\n",
        "src/proof/notes.txt": b"proof",
        "web/public/symbol.svg": b"<svg/>",
        "web/src/app.ts": b"// build input",
    }
    build = "web/dist/snapshot-assets/snapshot.js"
    commit = "a" * 40
    previous = {"name": "prior.zip", "sha256": "b" * 64}
    root = tmp_path / "staged"
    output = tmp_path / "release.zip"
    source_path = tmp_path / "source.zip"
    with ZipFile(source_path, "w") as source:
        for name, data in inputs.items():
            source.writestr(name, data)
    with ZipFile(source_path) as source:
        source.extractall(root)
        path = root / build
        path.parent.mkdir(parents=True)
        path.write_bytes(b"snapshot bytes")
        bundle._write_bundle(source, root, output, commit, previous)

    shipped = {
        "src/deploy_workflow/example.py": inputs["src/deploy_workflow/example.py"],
        "web/public/symbol.svg": inputs["web/public/symbol.svg"],
        "_runtime_assets/web/public/symbol.svg": inputs["web/public/symbol.svg"],
        "_runtime_assets/docs/reuse/selected-methods/manifest.json": inputs[
            "docs/reuse/selected-methods/manifest.json"
        ],
        "web/dist/snapshot-assets/snapshot.js": b"snapshot bytes",
        "_runtime_assets/web/dist/snapshot-assets/snapshot.js": b"snapshot bytes",
        "SOURCE-COMMIT.txt": (commit + "\n").encode("ascii"),
    }
    with ZipFile(output) as release:
        assert release.testzip() is None
        assert set(release.namelist()) == {*shipped, "bundle-manifest.json", "rollback.json"}
        assert {name: release.read(name) for name in shipped} == shipped
        rollback = release.read("rollback.json")
        assert json.loads(rollback)["previous_bundle"] == previous
        assert json.loads(release.read("bundle-manifest.json")) == {
            "source_commit": commit,
            "files": {
                name: hashlib.sha256(data).hexdigest()
                for name, data in {**shipped, "rollback.json": rollback}.items()
            },
        }

"""Small local contract checks; independent release acceptance remains separate."""

from pathlib import Path

import pytest

from deploy_vii.runtime import release_archive
from deploy_vii.runtime.release_archive import (
    VerifiedRelease,
    _safe_names,
    inventory,
    verify_archive,
    verify_staged,
)


def test_wrong_digest_is_refused_before_reading_zip(tmp_path: Path) -> None:
    archive = tmp_path / "release.zip"
    archive.write_bytes(b"not a zip")
    archive.with_suffix(".zip.sha256").write_text("forged receipt")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_archive(archive, "0" * 64, "0" * 40)


def test_compressed_archive_limit_precedes_digest_and_zip_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "release.zip"
    archive.write_bytes(b"12345")
    monkeypatch.setattr(release_archive, "MAX_ARCHIVE_BYTES", 4)
    with pytest.raises(ValueError, match="compressed archive limit"):
        verify_archive(archive, "0" * 64, "0" * 40)


def test_staging_root_junction_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "is_junction", lambda self: self == tmp_path, raising=False)
    receipt = VerifiedRelease("0" * 64, "0" * 40, "0" * 64, ())
    with pytest.raises(ValueError, match="staging root"):
        verify_staged(tmp_path, receipt)


def test_staged_inventory_refuses_changed_and_unexpected_files(tmp_path: Path) -> None:
    (tmp_path / "asset").write_bytes(b"original")
    receipt = VerifiedRelease("0" * 64, "0" * 40, "0" * 64, inventory({"asset": b"original"}))
    verify_staged(tmp_path, receipt)
    (tmp_path / "asset").write_bytes(b"changed")
    with pytest.raises(ValueError, match="differs"):
        verify_staged(tmp_path, receipt)
    (tmp_path / "asset").write_bytes(b"original")
    (tmp_path / "extra.exe").write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        verify_staged(tmp_path, receipt)


def test_windows_directory_case_collisions_are_refused() -> None:
    with pytest.raises(ValueError, match="case-colliding"):
        _safe_names(["App/one", "app/two"])

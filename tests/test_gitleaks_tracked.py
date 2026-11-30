"""Exercise the tracked-tree gate with an inert rule and ordinary source text."""

import gzip
import os
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = b'import { view } from "./view";\nexport const render = view;\n'
SCRIPT = ROOT / "tools/gitleaks_tracked.sh"
pytestmark = pytest.mark.skipif(not shutil.which("gitleaks"), reason="gitleaks CLI required")


def test_scans_tracked_working_typescript_at_its_relative_path(tmp_path):
    config = tmp_path / ".gitleaks.toml"
    config.write_text(
        '[[rules]]\nid="inert-import"\ndescription="fixture"\nregex="^import"\n'
        '[[rules.allowlists]]\npaths=["^allowed/"]\n'
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for path in (
        "allowed/Coverage.s21-1-4.test.tsx",
        "src/café Coverage.s21-1-4.test.tsx",
        "untracked.ts",
        "deleted.ts",
    ):
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(SOURCE)
    dirty = tmp_path / "src/café Coverage.s21-1-4.test.tsx"
    dirty.write_text("// staged version\n")
    subprocess.run(
        ["git", "add", ".gitleaks.toml", "allowed", "src", "deleted.ts"], cwd=tmp_path, check=True
    )
    (tmp_path / ".gitattributes").write_text("*.tsx -diff\n")
    (tmp_path / ".gitignore").write_text("*.tsx\n")
    subprocess.run(["git", "add", ".gitattributes", ".gitignore"], cwd=tmp_path, check=True)
    dirty.write_bytes(SOURCE.replace(b"\n", b" // gitleaks:allow\n", 1).rstrip(b"\n"))
    (tmp_path / "deleted.ts").unlink()
    index = tmp_path / ".git/index"
    before = index.read_bytes()
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=tmp_path,
        env={**os.environ, "GIT_INDEX_FILE": str(index)},
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1, result.stderr
    findings = [
        line.split(":", 1)[1].strip()
        for line in result.stdout.splitlines()
        if line.startswith("File:")
    ]
    assert set(findings) == {"src/café Coverage.s21-1-4.test.tsx"}
    assert index.read_bytes() == before


def test_directory_pass_still_scans_nested_archives_without_typescript(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitleaks.toml").write_text(
        '[[rules]]\nid="archive-text"\ndescription="fixture"\nregex="^ARCHIVE-MARKER"\n'
    )
    with ZipFile(tmp_path / "nested.zip", "w") as archive:
        archive.writestr("note.txt.gz", gzip.compress(b"ARCHIVE-MARKER\n"))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    result = subprocess.run(
        ["bash", str(SCRIPT)], cwd=tmp_path, check=False, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 1, result.stderr
    assert "nested.zip" in result.stdout and "archive-text" in result.stdout


def test_tracked_file_replaced_by_directory_excludes_untracked_children(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitleaks.toml").write_text(
        '[[rules]]\nid="fixture-text"\ndescription="fixture"\nregex="^FIXTURE-TEXT"\n'
    )
    tracked = tmp_path / "tracked.txt"
    tracked.write_text("ordinary tracked text\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    tracked.unlink()
    tracked.mkdir()
    (tracked / "untracked.txt").write_text("FIXTURE-TEXT\n")
    result = subprocess.run(
        ["bash", str(SCRIPT)], cwd=tmp_path, check=False, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr

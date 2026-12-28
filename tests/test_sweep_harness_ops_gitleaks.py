"""The empty-scan refusal in tools/gitleaks_tracked.sh runs without the gitleaks binary."""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools/gitleaks_tracked.sh"


def test_a_repository_with_nothing_to_scan_is_refused(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True, timeout=30)
    ghost = tmp_path / "ghost.txt"
    ghost.write_text("tracked then deleted\n")
    subprocess.run(["git", "add", "ghost.txt"], cwd=tmp_path, check=True, timeout=30)
    ghost.unlink()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    marker = tmp_path / "gitleaks-was-called"
    stub = bin_dir / "gitleaks"
    stub.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 0\n')
    stub.chmod(0o755)
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=tmp_path,
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"},
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1, result.stderr
    assert "no tracked files to scan; refusing to pass an empty scan" in result.stderr
    assert not marker.exists()

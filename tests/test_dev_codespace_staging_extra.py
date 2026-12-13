"""Artifact transport checks using the real remote helper behind a local SSH double."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from tools import dev_codespace as cloud


@pytest.mark.parametrize("case", ["valid", "symlink", "extension", "escape", "oversize"])
def test_pull_remote_artifacts(tmp_path: Path, case: str) -> None:
    root = tmp_path / "repo"
    tree = root / ".worktrees" / "run-attempt"
    nested = tree / "proof" / "nested"
    nested.mkdir(parents=True)
    (nested / "progress.json").write_bytes(b'{"done":true}')
    outside = tmp_path / "private.txt"
    outside.write_bytes(b"outside")
    subpath = "proof"
    if case == "symlink":
        (nested / "leak.txt").symlink_to(outside)
    elif case == "extension":
        (nested / "command.exe").touch()
    elif case == "escape":
        subpath = "../private.txt"
    elif case == "oversize":
        with (nested / "large.txt").open("wb") as target:
            target.truncate(10 * 1024 * 1024 + 1)

    responses: list[subprocess.CompletedProcess[str]] = []

    def ssh(argv: list[str], *, check: bool, **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert argv[:6] == ["gh", "codespace", "ssh", "-c", "test-cs", "--"]
        assert len(argv) == 7
        result = subprocess.run(["/bin/sh", "-c", argv[-1]], check=check, **kwargs)
        responses.append(result)
        return result

    staging = tmp_path / "staging"
    staging.mkdir()
    if case == "valid":
        result = cloud.pull_remote_artifacts(
            "test-cs", str(root), str(tree), [subpath], staging, runner=ssh
        )
        assert (result / "proof/nested/progress.json").read_bytes() == b'{"done":true}'
        return
    with pytest.raises(ValueError):
        cloud.pull_remote_artifacts("test-cs", str(root), str(tree), [subpath], staging, runner=ssh)
    assert list(staging.iterdir()) == []
    if case == "escape":
        assert not responses
    else:
        assert responses[0].returncode == 1
        assert '"tar_b64"' not in responses[0].stdout


def test_default_ssh_transport_kills_oversized_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/sh\nhead -c 131072 /dev/zero\nexec sleep 15\n")
    gh.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(cloud, "MAX_TAR_STREAM_BYTES", 1)
    with pytest.raises(ValueError, match="wire limit"):
        cloud.pull_remote_artifacts(
            "test-cs",
            "/workspaces/credit-os2",
            "/workspaces/credit-os2/.worktrees/r-a",
            ["proof"],
            tmp_path,
            timeout=3,
        )

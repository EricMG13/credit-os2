"""Shared git helpers for the Codespace trust-boundary tests."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True, timeout=5).strip()


def commit(repo: Path, name: str, text: str) -> str:
    (repo / name).write_text(text)
    git(repo, "add", "--", name)
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD")


def seed_upstream_and_clone(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    doc: str,
    *,
    clone_identity: bool,
    resolve_checkout: bool,
) -> tuple[Path, Path, str]:
    """Hermetic git env, an upstream with one commit of ``doc``, and a clone of it."""
    for key, value in {
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CEILING_DIRECTORIES": str(tmp_path.parent.resolve()),
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }.items():
        monkeypatch.setenv(key, value)
    upstream, checkout = tmp_path / "upstream", tmp_path / "credit-os2"
    git(tmp_path, "init", "-qb", "main", str(upstream))
    base = commit(upstream, doc, "Approved document\n")
    git(tmp_path, "clone", "-q", str(upstream), str(checkout))
    if clone_identity:
        git(checkout, "config", "user.name", "Fixture")
        git(checkout, "config", "user.email", "fixture@example.invalid")
    return upstream, checkout.resolve() if resolve_checkout else checkout, base

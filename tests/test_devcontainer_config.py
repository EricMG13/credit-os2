"""Answer-key checks for the Codespaces development container."""

from __future__ import annotations

import json
import re
import shutil
import subprocess  # nosec B404
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
DEVCONTAINER = REPO / ".devcontainer"
CONFIG = DEVCONTAINER / "devcontainer.json"
POST_CREATE = DEVCONTAINER / "post-create.sh"
BOOTSTRAP = DEVCONTAINER / "bootstrap-worktree.sh"


def _read(path: Path) -> str:
    assert path.is_file(), f"required repository file is missing: {path.relative_to(REPO)}"
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    parsed = json.loads(_read(CONFIG))
    assert isinstance(parsed, dict)
    return parsed


def _container_config(config: dict[str, Any]) -> dict[str, Any]:
    container = config.get("containerEnv", config.get("remoteEnv"))
    assert isinstance(container, dict), "containerEnv or remoteEnv must be an object"
    return container


def _workflow_versions(workflow: str) -> tuple[str, str, str, str, str]:
    uv = re.search(r'(?m)^\s*version:\s*["\']?(\d+\.\d+\.\d+)', workflow)
    node = re.search(r"(?m)^\s*node-version:\s*(\d+)", workflow)
    fallow = re.search(r'FALLOW_VERSION:\s*["\'](\d+\.\d+\.\d+)', workflow)
    gitleaks = re.search(r"install gitleaks (\d+\.\d+\.\d+)", workflow)
    checksum = re.search(r"([0-9a-f]{64})\s+\$dir/gitleaks\.tar\.gz", workflow)
    assert uv and node and fallow and gitleaks and checksum, "CI tool pins must remain discoverable"
    return uv[1], node[1], fallow[1], gitleaks[1], checksum[1]


def _setting(config: dict[str, Any], *keys: str) -> str:
    value: Any = config
    for key in keys:
        assert isinstance(value, dict) and key in value, (
            f"missing devcontainer setting: {'.'.join(keys)}"
        )
        value = value[key]
    assert isinstance(value, str)
    return value


def test_devcontainer_json_enables_sshd_and_shared_caches(config: dict[str, Any]) -> None:
    features = config.get("features")
    assert isinstance(features, dict)
    sshd = features.get("ghcr.io/devcontainers/features/sshd:1")
    assert isinstance(sshd, dict), "sshd feature options must be an object"

    env = _container_config(config)
    for key in ("UV_CACHE_DIR", "npm_config_cache", "PLAYWRIGHT_BROWSERS_PATH"):
        value = env.get(key)
        assert isinstance(value, str) and value.startswith("/var/cache/")

    update_command = config.get("updateContentCommand")
    assert isinstance(update_command, (str, list))
    assert ".devcontainer/post-create.sh" in str(update_command)
    post_create_command = config.get("postCreateCommand")
    if post_create_command is not None:
        assert isinstance(post_create_command, (str, list)) and post_create_command


def test_devcontainer_tool_versions_match_repo_and_ci(config: dict[str, Any]) -> None:
    py_version = _read(REPO / ".python-version").strip()
    project = tomllib.loads(_read(REPO / "pyproject.toml"))
    requires_python = project["project"]["requires-python"]
    uv_required = project["tool"]["uv"]["required-version"]
    uv_ci, node_ci, fallow_ci, gitleaks_ci, checksum_ci = _workflow_versions(
        _read(REPO / ".github/workflows/checks.yml")
    )

    features = config.get("features")
    assert isinstance(features, dict)
    python_feature = features.get("ghcr.io/devcontainers/features/python:1")
    assert isinstance(python_feature, dict)
    assert python_feature.get("version") == py_version
    node_feature = features.get("ghcr.io/devcontainers/features/node:1")
    assert isinstance(node_feature, dict)
    assert node_feature.get("version") == node_ci
    assert requires_python == ">=3.13,<3.14"
    assert (3, 13) <= tuple(map(int, py_version.split(".")[:2])) < (3, 14)

    post_create = _read(POST_CREATE)
    bootstrap = _read(BOOTSTRAP)
    config_text = _read(CONFIG)
    combined = f"{config_text}\n{post_create}\n{bootstrap}"
    assert uv_required == f"=={uv_ci}"
    assert re.search(rf"(?<!\d){re.escape(uv_ci)}(?!\d)", combined)
    assert re.search(rf"(?<!\d){re.escape(node_ci)}(?!\d)", combined)
    assert re.search(rf"fallow(?:@|\s+|['\"]){re.escape(fallow_ci)}", combined)
    assert re.search(rf"gitleaks(?:@|\s+|['\"]){re.escape(gitleaks_ci)}", combined)
    assert re.search(rf"(?<!\d){re.escape(gitleaks_ci)}(?!\d)", combined)
    assert checksum_ci in combined


def test_scripts_are_strict_and_complete() -> None:
    post = _read(POST_CREATE)
    bootstrap = _read(BOOTSTRAP)
    for path in (POST_CREATE, BOOTSTRAP):
        result = subprocess.run(  # nosec B603
            [shutil.which("bash") or "bash", "-n", str(path)],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
    assert re.search(r"(?m)^set -euo pipefail$", post)
    assert re.search(r"(?m)^set -euo pipefail$", bootstrap)

    assert "uv sync --locked --group dev --extra work-pc" in post
    assert "npm --prefix web ci" in post
    assert "playwright install --with-deps chrome msedge" in post
    assert "@openai/codex" in post
    assert "@anthropic-ai/claude-code" in post
    assert re.search(r"agy|ANTIGRAVITY.*INSTALL", post, re.IGNORECASE)
    assert re.search(
        r"agy.*(\|\| true|if|non-fatal)|([|][|].*agy)", post, re.IGNORECASE | re.DOTALL
    )

    assert re.search(r"\$1|\$\{1|\$#", bootstrap), (
        "bootstrap must validate a positional worktree path"
    )
    assert "uv sync --frozen --offline --group dev --extra work-pc" in bootstrap
    assert "uv sync --frozen --group dev --extra work-pc" in bootstrap
    assert "npm --prefix web ci --prefer-offline" in bootstrap
    assert re.search(r"\|\|\s*uv sync --frozen --group dev --extra work-pc", bootstrap)
    assert re.search(r"\.venv|uv sync", bootstrap) and "web" in bootstrap


def test_devcontainer_has_no_credential_or_secret_patterns(config: dict[str, Any]) -> None:
    contents = "\n".join((json.dumps(config), _read(POST_CREATE), _read(BOOTSTRAP)))
    assert not re.search(
        r"(?i)(gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})", contents
    )
    assert not re.search(
        r"(?i)(api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*[\"'][^\"']+[\"']", contents
    )
    assert not re.search(
        r"(?i)(curl|wget)\b[^\n]*(\$[A-Z_]*(TOKEN|SECRET|KEY)|Authorization:)", contents
    )
    for path in (CONFIG, POST_CREATE, BOOTSTRAP):
        assert path.is_file()

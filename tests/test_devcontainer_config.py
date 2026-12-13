"""Answer-key checks for the Codespaces development container."""

from __future__ import annotations

import json
import os
import re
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


def _bash(
    args: list[str], cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # nosec B603
        ["bash", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )


@pytest.fixture(scope="module")
def config() -> dict[str, Any]:
    parsed = json.loads(_read(CONFIG))
    assert isinstance(parsed, dict)
    return parsed


def _workflow_versions(workflow: str) -> tuple[str, str, str, str, str]:
    uv = re.search(
        r"(?m)^(?P<indent> +)- uses: astral-sh/setup-uv@[^\n]+\n"
        r"(?:(?P=indent)  [^\n]+\n)*?"
        r'(?P=indent)  with: *\n(?P=indent)    version: *["\']?(?P<version>\d+\.\d+\.\d+)',
        workflow,
    )
    node = re.search(r"(?m)^\s*node-version:\s*(\d+)", workflow)
    fallow = re.search(r'FALLOW_VERSION:\s*["\'](\d+\.\d+\.\d+)', workflow)
    gitleaks = re.search(r"install gitleaks (\d+\.\d+\.\d+)", workflow)
    checksum = re.search(r"([0-9a-f]{64})\s+\$dir/gitleaks\.tar\.gz", workflow)
    assert uv and node and fallow and gitleaks and checksum, "CI tool pins must remain discoverable"
    return uv["version"], node[1], fallow[1], gitleaks[1], checksum[1]


def test_devcontainer_json_enables_sshd_and_shared_caches(config: dict[str, Any]) -> None:
    features = config.get("features")
    assert isinstance(features, dict)
    sshd = features.get("ghcr.io/devcontainers/features/sshd:1")
    assert isinstance(sshd, dict), "sshd feature options must be an object"
    assert isinstance(features.get("ghcr.io/devcontainers/features/github-cli:1"), dict)

    env = config.get("containerEnv")
    assert isinstance(env, dict), "sshd needs containerEnv"
    assert env["UV_CACHE_DIR"] == "/var/cache/credit-os2/uv"
    assert env["npm_config_cache"] == "/var/cache/credit-os2/npm"
    assert env["PLAYWRIGHT_BROWSERS_PATH"] == "/var/cache/credit-os2/ms-playwright"

    assert config["updateContentCommand"] == "bash .devcontainer/post-create.sh"
    assert config["postCreateCommand"] == "bash .devcontainer/post-create.sh --post-create"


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

    post_create = _read(POST_CREATE).splitlines()
    assert uv_required == f"=={uv_ci}"
    assert f'readonly UV_VERSION="{uv_ci}"' in post_create
    assert f'readonly GITLEAKS_VERSION="{gitleaks_ci}"' in post_create
    assert f'readonly GITLEAKS_SHA256="{checksum_ci}"' in post_create
    assert f"npm install --global fallow@{fallow_ci} @openai/codex @anthropic-ai/claude-code" in [
        line.strip() for line in post_create
    ]


def test_scripts_are_strict_and_complete() -> None:
    post = _read(POST_CREATE)
    bootstrap = _read(BOOTSTRAP)
    for path in (POST_CREATE, BOOTSTRAP):
        result = _bash(["-n", str(path)], REPO)
        assert result.returncode == 0, result.stderr
    assert re.search(r"(?m)^set -euo pipefail$", post)
    assert re.search(r"(?m)^set -euo pipefail$", bootstrap)

    assert "uv sync --locked --group dev --extra work-pc" in post
    assert "npm --prefix web ci" in post
    assert re.search(
        r"(?m)^ +run_root env DEBIAN_FRONTEND=noninteractive apt-get install .*\bjq\b", post
    )
    checksum = re.search(
        r'(?m)^ +echo "\$GITLEAKS_SHA256  \$dir/gitleaks\.tar\.gz" \| sha256sum -c -$', post
    )
    extract = re.search(r"(?m)^ +tar -xzf ", post)
    assert checksum and extract and checksum.start() < extract.start()
    for executable, channel in (("google-chrome", "chrome"), ("microsoft-edge", "msedge")):
        assert f"if ! command -v {executable} >/dev/null 2>&1; then" in post
        assert re.search(
            rf"(?m)^ +\(cd web && node_modules/\.bin/playwright install --with-deps {channel}\)$",
            post,
        )
    assert re.search(r"(?m)^command -v google-chrome >/dev/null 2>&1$", post)
    assert re.search(r"(?m)^command -v microsoft-edge >/dev/null 2>&1$", post)
    assert re.search(r'(?m)^ +if \[\[ "\$ANTIGRAVITY_INSTALL_URL" != https://\* \]\]; then$', post)
    assert re.search(r"(?m)^ +install_agy \|\| printf .* >&2$", post)

    assert re.search(r"\$1|\$\{1|\$#", bootstrap), (
        "bootstrap must validate a positional worktree path"
    )
    assert "uv sync --frozen --offline --group dev --extra work-pc" in bootstrap
    assert "uv sync --frozen --group dev --extra work-pc" in bootstrap
    assert "npm --prefix web ci --prefer-offline" in bootstrap
    assert re.search(r"\|\|\s*uv sync --frozen --group dev --extra work-pc", bootstrap)


@pytest.mark.parametrize("relative", [True, False], ids=["relative", "absolute"])
def test_bootstrap_creates_worktree_dependencies(tmp_path: Path, relative: bool) -> None:
    worktree = tmp_path / "secondary worktree"
    web = worktree / "web"
    web.mkdir(parents=True)
    (web / "package-lock.json").write_text("{}", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, destination in (("uv", ".venv"), ("npm", "web/node_modules")):
        executable = bin_dir / name
        executable.write_text(f"#!/bin/bash\nmkdir -p {destination}\n", encoding="utf-8")
        executable.chmod(0o700)

    result = _bash(
        [str(BOOTSTRAP), worktree.name if relative else str(worktree)],
        tmp_path,
        {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
    )
    assert result.returncode == 0, result.stderr
    assert (worktree / ".venv").is_dir()
    assert (web / "node_modules").is_dir()


@pytest.fixture
def post_create_env(tmp_path: Path) -> dict[str, str]:
    shell_env = tmp_path / "shell-env"
    # Bash functions keep the test isolated even when the script prepends /usr/local/bin.
    shell_env.write_text(
        """id() { printf '1000\\n'; }
sudo() { printf '%s\\n' "$*" >> root-calls; }
command() {
    case "$*" in
        '-v uv') printf '%s\\n' "$TEST_UV_LOCATION" ;;
        '-v agy') return 1 ;;
        '-v microsoft-edge') [[ -f edge-installed ]] ;;
        *) builtin command "$@" ;;
    esac
}
jq() { :; }
dpkg-query() { printf 'install ok installed\\n'; }
uv() {
    if [[ "$1" == --version ]]; then
        printf 'uv 0.12.5 (abcdef 2026-12-13)\\n'
    else
        printf '%s\\n' "$*" >> heavy-calls
    fi
}
npm() { printf '%s\\n' "$*" >> heavy-calls; }
google-chrome() { :; }
gitleaks() { printf '%s\\n' "$TEST_GITLEAKS_VERSION"; }
curl() {
    printf '%s\\n' "$*" >> downloads
    while [[ "$1" != -o ]]; do shift; done
    printf 'touch installer-ran\\n' > "$2"
}
tar() { touch extraction-attempted; return 97; }
""",
        encoding="utf-8",
    )
    return {
        **os.environ,
        "BASH_ENV": str(shell_env),
        "TMPDIR": str(tmp_path),
        "HOME": str(tmp_path),
        "TEST_GITLEAKS_VERSION": "gitleaks version v8.30.1",
        "TEST_UV_LOCATION": "/usr/local/bin/uv",
    }


def test_gitleaks_checksum_mismatch_aborts_before_extraction(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_GITLEAKS_VERSION"] = "8.30.0"
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "gitleaks.tar.gz: FAILED" in result.stdout
    assert not (tmp_path / "extraction-attempted").exists()


def test_prebuild_installs_missing_edge_with_chrome_present(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    playwright = tmp_path / "web/node_modules/.bin/playwright"
    playwright.parent.mkdir(parents=True)
    playwright.write_text(
        '#!/bin/bash\nprintf "%s\\n" "$*" >> ../browser-calls\n'
        '[[ "$*" == "install --with-deps msedge" ]] && touch ../edge-installed\n',
        encoding="utf-8",
    )
    playwright.chmod(0o700)

    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 0, result
    assert (tmp_path / "browser-calls").read_text() == "install --with-deps msedge\n"
    assert (tmp_path / "heavy-calls").read_text().splitlines() == [
        "install --global fallow@3.51.0 @openai/codex @anthropic-ai/claude-code",
        "sync --locked --group dev --extra work-pc",
        "--prefix web ci",
    ]
    assert not (tmp_path / "downloads").exists()
    assert "pip install" not in (tmp_path / "root-calls").read_text()


def test_prebuild_requires_pinned_uv_on_system_path(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_UV_LOCATION"] = str(tmp_path / ".local/bin/uv")
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "expected uv 0.12.5 on PATH" in result.stderr
    root_calls = (tmp_path / "root-calls").read_text()
    assert (
        "-m pip install --no-cache-dir --upgrade --target /opt/credit-os2-uv uv==0.12.5"
        in root_calls
    )
    assert "ln -sf /opt/credit-os2-uv/bin/uv /usr/local/bin/uv" in root_calls
    assert not (tmp_path / "heavy-calls").exists()


@pytest.mark.parametrize(
    ("url", "warning", "attempted"),
    [
        ("http://example.invalid/install", "must use https://", False),
        ("https://example.invalid/install", "optional agy installation failed", True),
    ],
)
def test_post_create_stays_lightweight_when_agy_is_rejected(
    tmp_path: Path, post_create_env: dict[str, str], url: str, warning: str, attempted: bool
) -> None:
    post_create_env["ANTIGRAVITY_INSTALL_URL"] = url
    post_create_env["ANTIGRAVITY_INSTALL_SHA256"] = "0" * 64
    result = _bash([str(POST_CREATE), "--post-create"], tmp_path, post_create_env)
    assert result.returncode == 0, result
    assert warning in result.stderr
    assert (tmp_path / "downloads").exists() is attempted
    assert not (tmp_path / "installer-ran").exists()
    assert not (tmp_path / "heavy-calls").exists()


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

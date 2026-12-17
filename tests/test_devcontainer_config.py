"""Answer-key checks for the Codespaces development container."""

from __future__ import annotations

import ast
import errno
import hashlib
import importlib.util
import json
import os
import re
import subprocess  # nosec B404
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
DEVCONTAINER = REPO / ".devcontainer"
CONFIG = DEVCONTAINER / "devcontainer.json"
POST_CREATE = DEVCONTAINER / "post-create.sh"
BOOTSTRAP = DEVCONTAINER / "bootstrap-worktree.sh"
CLEAR_TMP_ACL = DEVCONTAINER / "clear-tmp-acl.py"
CACHE_ENV = {
    "UV_CACHE_DIR": "/var/cache/credit-os2/uv",
    "npm_config_cache": "/var/cache/credit-os2/npm",
    "PLAYWRIGHT_BROWSERS_PATH": "/var/cache/credit-os2/ms-playwright",
}
FEATURE_BINS = ("python3.13", "node", "npm", "npx", "fallow", "codex", "claude")
UV_SHA256 = "68a509da24b06b4223a1c0175fb5eb5bc79342b76cbeff0cfe51ac3f5b17b6b2"
UV_ARCHIVE_URL = (
    "https://github.com/astral-sh/uv/releases/download/0.12.5/uv-x86_64-unknown-linux-gnu.tar.gz"
)
CURL_TLS_FLAGS = "--proto =https --tlsv1.2 --connect-timeout 15 --max-time 120"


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
    assert f'readonly UV_SHA256="{UV_SHA256}"' in post_create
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
    for var_name, archive in (("UV_SHA256", "uv.tar.gz"), ("GITLEAKS_SHA256", "gitleaks.tar.gz")):
        checksum = re.search(
            rf'(?m)^ +echo "\${var_name}  \$dir/{re.escape(archive)}" \| sha256sum -c -$', post
        )
        extract = re.search(rf'(?m)^ +tar -xzf "\$dir/{re.escape(archive)}"', post)
        assert checksum and extract and checksum.start() < extract.start()
    for executable, channel in (
        ("/opt/google/chrome/chrome", "chrome"),
        ("/opt/microsoft/msedge/msedge", "msedge"),
    ):
        assert f"if ! test -x {executable}; then" in post
        assert re.search(
            rf"(?m)^ +\(cd web && node_modules/\.bin/playwright install --with-deps {channel}\)$",
            post,
        )
        assert re.search(rf"(?m)^test -x {executable}$", post)
    assert "expose_system_bins python3.13 node npm npx fallow codex claude" in post
    assert 'type -P "$bin"' in post
    assert re.search(r'(?m)^ +if \[\[ "\$ANTIGRAVITY_INSTALL_URL" != https://\* \]\]; then$', post)
    assert re.search(r"(?m)^ +install_agy \|\| printf .* >&2$", post)

    assert re.search(r"\$1|\$\{1|\$#", bootstrap), (
        "bootstrap must validate a positional worktree path"
    )
    assert "uv sync --frozen --offline --group dev --extra work-pc" in bootstrap
    assert "uv sync --frozen --group dev --extra work-pc" in bootstrap
    assert "npm --prefix web ci --prefer-offline" in bootstrap
    assert re.search(r"\|\|\s*uv sync --frozen --group dev --extra work-pc", bootstrap)


def test_scripts_export_shared_cache_defaults() -> None:
    post = _read(POST_CREATE)
    bootstrap = _read(BOOTSTRAP)
    for name, path in CACHE_ENV.items():
        suffix = Path(path).name
        assert f'export {name}="${{{name}:-$CACHE_ROOT/{suffix}}}"' in post
        assert f'export {name}="${{{name}:-{path}}}"' in bootstrap


@pytest.fixture
def bootstrap_worktree(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    worktree = tmp_path / "secondary worktree"
    web = worktree / "web"
    web.mkdir(parents=True)
    (web / "package-lock.json").write_text("{}", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, destination in (("uv", ".venv"), ("npm", "web/node_modules")):
        executable = bin_dir / name
        executable.write_text(
            "#!/bin/bash\n"
            'printf "%s\\n" "${UV_CACHE_DIR-}" "${npm_config_cache-}" '
            '"${PLAYWRIGHT_BROWSERS_PATH-}" >> cache-env\n'
            f"mkdir -p {destination}\n",
            encoding="utf-8",
        )
        executable.chmod(0o700)
    env = {key: value for key, value in os.environ.items() if key not in CACHE_ENV}
    env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"
    return worktree, env


@pytest.mark.parametrize("relative", [True, False], ids=["relative", "absolute"])
def test_bootstrap_creates_worktree_dependencies(
    tmp_path: Path, bootstrap_worktree: tuple[Path, dict[str, str]], relative: bool
) -> None:
    worktree, env = bootstrap_worktree
    result = _bash(
        [str(BOOTSTRAP), worktree.name if relative else str(worktree)],
        tmp_path,
        env,
    )
    assert result.returncode == 0, result.stderr
    assert (worktree / ".venv").is_dir()
    assert (worktree / "web/node_modules").is_dir()
    assert (worktree / "cache-env").read_text().splitlines() == list(CACHE_ENV.values()) * 2


def test_bootstrap_preserves_caller_cache_env(
    tmp_path: Path, bootstrap_worktree: tuple[Path, dict[str, str]]
) -> None:
    worktree, env = bootstrap_worktree
    overrides = {name: str(tmp_path / "custom caches" / name) for name in CACHE_ENV}
    result = _bash([str(BOOTSTRAP), str(worktree)], tmp_path, {**env, **overrides})
    assert result.returncode == 0, result.stderr
    assert (worktree / "cache-env").read_text().splitlines() == list(overrides.values()) * 2


def test_bootstrap_requires_web_lockfile(
    tmp_path: Path, bootstrap_worktree: tuple[Path, dict[str, str]]
) -> None:
    worktree, env = bootstrap_worktree
    (worktree / "web/package-lock.json").unlink()
    result = _bash([str(BOOTSTRAP), str(worktree)], tmp_path, env)
    assert result.returncode != 0, result
    assert not (worktree / "web/node_modules").exists()


@pytest.fixture
def post_create_env(tmp_path: Path) -> dict[str, str]:
    feature_bin = tmp_path / "feature-bin"
    feature_bin.mkdir()
    for name in (*FEATURE_BINS, "python3"):
        executable = feature_bin / name
        executable.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        executable.chmod(0o700)
    shell_env = tmp_path / "shell-env"
    # Bash functions keep the test isolated even when the script prepends /usr/local/bin.
    shell_env.write_text(
        """id() { printf '1000\\n'; }
uname() { printf '%s\\n' "${TEST_UNAME_M:-x86_64}"; }
sudo() {
    printf '%s\\n' "$*" >> root-calls
    if [[ "$1" == install && "${@: -1}" == /usr/local/bin/uv ]] \
        && [[ "${TEST_UV_INSTALL_OK:-1}" == 1 && -f "${@: -2:1}" ]]; then
        touch uv-installed
    fi
    [[ "${TEST_FAIL_AGY_SYMLINK:-0}:$1:${@: -1}" != '1:ln:/usr/local/bin/agy' ]]
}
command() {
    case "$*" in
        '-v uv')
            if [[ -f uv-installed && "${TEST_UV_INSTALL_VISIBLE:-1}" == 1 ]]; then
                printf '/usr/local/bin/uv\\n'
            elif [[ -n "$TEST_UV_LOCATION" ]]; then
                printf '%s\\n' "$TEST_UV_LOCATION"
            else
                return 1
            fi
            ;;
        '-v agy'|'-v python3.13'|'-v python3')
            PATH="$TEST_FEATURE_BIN" builtin command -v "$2" ;;
        '-v microsoft-edge') [[ -f edge-installed ]] ;;
        *) builtin command "$@" ;;
    esac
}
type() {
    if [[ "$1" != -P ]]; then
        builtin type "$@"
    elif [[ " $TEST_SYSTEM_BINS " == *" $2 "* ]]; then
        printf '/usr/local/bin/%s\\n' "$2"
    else
        PATH="$TEST_FEATURE_BIN" builtin type -P "$2"
    fi
}
test() {
    case "$*" in
        '-x /opt/google/chrome/chrome') [[ -f chrome-installed ]] ;;
        '-x /opt/microsoft/msedge/msedge') [[ -f edge-installed ]] ;;
        *) builtin test "$@" ;;
    esac
}
jq() { :; }
dpkg-query() { printf 'install ok installed\\n'; }
uv() {
    if [[ "$1" == --version ]]; then
        if [[ -f uv-installed && "${TEST_UV_INSTALL_VISIBLE:-1}" == 1 ]]; then
            printf '%s\\n' "${TEST_UV_INSTALLED_VERSION:-uv 0.12.5 (abcdef 2026-12-13)}"
        elif [[ -n "${TEST_UV_VERSION:-}" ]]; then
            printf '%s\\n' "$TEST_UV_VERSION"
        elif [[ -z "$TEST_UV_LOCATION" ]]; then
            printf 'uv: command not found\\n' >&2
            return 127
        else
            printf 'uv 0.12.5 (abcdef 2026-12-13)\\n'
        fi
    else
        printf '%s\\n' "$*" >> heavy-calls
        printf '%s\\n' "${UV_CACHE_DIR-}" "${npm_config_cache-}" "${PLAYWRIGHT_BROWSERS_PATH-}" \\
            >> cache-env
    fi
}
npm() { printf '%s\\n' "$*" >> heavy-calls; }
google-chrome() { :; }
gitleaks() { touch path-gitleaks-ran; printf '%s\\n' "$TEST_GITLEAKS_VERSION"; }
curl() {
    printf '%s\\n' "$*" >> downloads
    while [[ "$1" != -o ]]; do shift; done
    printf '%s\\n' "${TEST_AGY_SCRIPT:-touch installer-ran}" > "$2"
}
sha256sum() {
    local input ok_flag
    input="$(cat)"
    if [[ "$input" == *"/uv.tar.gz" ]]; then
        ok_flag="${TEST_UV_SHA256_OK:-1}"
    else
        ok_flag="${TEST_GITLEAKS_SHA256_OK:-1}"
    fi
    if [[ "$ok_flag" == 1 ]]; then
        return 0
    fi
    printf '%s\\n' "$input" | command sha256sum "$@"
}
tar() {
    local archive="$2" dest="$4" member ok_flag
    shift 4
    if [[ "$archive" == */uv.tar.gz ]]; then
        ok_flag="${TEST_UV_SHA256_OK:-1}"
    else
        ok_flag="${TEST_GITLEAKS_SHA256_OK:-1}"
    fi
    if [[ "$ok_flag" != 1 ]]; then
        touch extraction-attempted
        return 97
    fi
    for member in "$@"; do
        mkdir -p "$dest/$(dirname "$member")"
        touch "$dest/$member"
    done
}
""",
        encoding="utf-8",
    )
    return {
        **{
            key: value
            for key, value in os.environ.items()
            if key not in CACHE_ENV
            and key not in {"ANTIGRAVITY_INSTALL_URL", "ANTIGRAVITY_INSTALL_SHA256"}
        },
        "BASH_ENV": str(shell_env),
        "TMPDIR": str(tmp_path),
        "HOME": str(tmp_path),
        "PATH": f"{feature_bin}{os.pathsep}{os.environ['PATH']}",
        "TEST_FEATURE_BIN": str(feature_bin),
        "TEST_GITLEAKS_VERSION": "gitleaks version v8.30.1",
        "TEST_SYSTEM_BINS": "",
        "TEST_UV_LOCATION": "/usr/local/bin/uv",
    }


def test_uv_checksum_mismatch_aborts_before_extraction(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_UV_LOCATION"] = ""
    post_create_env["TEST_UV_SHA256_OK"] = "0"
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "uv.tar.gz: FAILED" in result.stdout
    assert not (tmp_path / "extraction-attempted").exists()
    assert "/usr/local/bin/uv" not in (tmp_path / "root-calls").read_text()
    assert not (tmp_path / "heavy-calls").exists()


def test_uv_rejects_non_x86_64_before_download(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_UV_LOCATION"] = ""
    post_create_env["TEST_UNAME_M"] = "aarch64"
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "uv" in result.stderr and "x86_64" in result.stderr
    assert not (tmp_path / "downloads").exists()
    assert not (tmp_path / "heavy-calls").exists()


def test_gitleaks_checksum_mismatch_aborts_before_extraction(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_GITLEAKS_VERSION"] = "8.30.0"
    post_create_env["TEST_GITLEAKS_SHA256_OK"] = "0"
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "gitleaks.tar.gz: FAILED" in result.stdout
    assert not (tmp_path / "extraction-attempted").exists()
    assert "/usr/local/bin/gitleaks" not in (tmp_path / "root-calls").read_text()


def test_gitleaks_rejects_non_x86_64_before_download(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    post_create_env["TEST_UNAME_M"] = "aarch64"
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "gitleaks" in result.stderr and "x86_64" in result.stderr
    assert not (tmp_path / "downloads").exists()
    assert not (tmp_path / "path-gitleaks-ran").exists()


@pytest.fixture
def playwright_stub(tmp_path: Path) -> None:
    playwright = tmp_path / "web/node_modules/.bin/playwright"
    playwright.parent.mkdir(parents=True)
    playwright.write_text(
        '#!/bin/bash\nprintf "%s\\n" "$*" >> ../browser-calls\n'
        'case "$*" in\n'
        '    "install --with-deps chrome")\n'
        '        if [[ "${TEST_SKIP_CHROME_INSTALL:-}" != 1 ]]; then\n'
        "            touch ../chrome-installed\n"
        "        fi ;;\n"
        '    "install --with-deps msedge") touch ../edge-installed ;;\n'
        "    *) exit 2 ;;\n"
        "esac\n",
        encoding="utf-8",
    )
    playwright.chmod(0o700)


@pytest.mark.usefixtures("playwright_stub")
def test_prebuild_installs_missing_edge_with_chrome_present(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    (tmp_path / "chrome-installed").touch()
    post_create_env["ANTIGRAVITY_INSTALL_URL"] = "https://example.invalid/install"
    post_create_env["ANTIGRAVITY_INSTALL_SHA256"] = "0" * 64
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 0, result
    assert (tmp_path / "browser-calls").read_text() == "install --with-deps msedge\n"
    assert (tmp_path / "heavy-calls").read_text().splitlines() == [
        "install --global fallow@3.51.0 @openai/codex @anthropic-ai/claude-code",
        "sync --locked --group dev --extra work-pc",
        "--prefix web ci",
    ]
    assert (tmp_path / "cache-env").read_text().splitlines() == list(CACHE_ENV.values())
    (download,) = (tmp_path / "downloads").read_text().splitlines()
    assert download.split()[-1] == (
        "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/"
        "gitleaks_8.30.1_linux_x64.tar.gz"
    )
    assert "--proto =https --tlsv1.2 --connect-timeout 15 --max-time 120" in download
    assert not (tmp_path / "path-gitleaks-ran").exists()
    assert " /usr/local/bin/gitleaks\n" in (tmp_path / "root-calls").read_text()
    assert "pip install" not in (tmp_path / "root-calls").read_text()


@pytest.mark.usefixtures("playwright_stub")
@pytest.mark.parametrize("expected_exit", [0, 1], ids=["installed", "binary-missing"])
def test_prebuild_installs_stable_chrome_when_only_beta_is_on_path(
    tmp_path: Path, post_create_env: dict[str, str], expected_exit: int
) -> None:
    (tmp_path / "edge-installed").touch()
    post_create_env["TEST_SKIP_CHROME_INSTALL"] = str(expected_exit)
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    browser_calls = tmp_path / "browser-calls"
    assert browser_calls.is_file(), "Playwright did not attempt to install stable Chrome"
    assert browser_calls.read_text() == "install --with-deps chrome\n"
    assert result.returncode == expected_exit, result
    assert (tmp_path / "chrome-installed").is_file() is (expected_exit == 0)


@pytest.mark.parametrize("system_bins", [(), ("node", "npm")], ids=["all-feature", "mixed-path"])
def test_prebuild_exposes_feature_and_global_bins_in_usr_local_bin(
    tmp_path: Path, post_create_env: dict[str, str], system_bins: tuple[str, ...]
) -> None:
    (tmp_path / "chrome-installed").touch()
    (tmp_path / "edge-installed").touch()
    post_create_env["TEST_SYSTEM_BINS"] = " ".join(system_bins)
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 0, result
    feature_bin = Path(post_create_env["TEST_FEATURE_BIN"])
    symlinks = [
        call
        for call in (tmp_path / "root-calls").read_text().splitlines()
        if call.startswith("ln -sf ")
    ]
    assert symlinks == [
        f"ln -sf {feature_bin / name} /usr/local/bin/{name}"
        for name in FEATURE_BINS
        if name not in system_bins
    ]


def test_prebuild_rejects_missing_feature_bin_before_dependency_sync(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    (tmp_path / "chrome-installed").touch()
    (tmp_path / "edge-installed").touch()
    (Path(post_create_env["TEST_FEATURE_BIN"]) / "codex").unlink()
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "expected codex on PATH before exposing in /usr/local/bin" in result.stderr
    assert "sync --locked" not in (tmp_path / "heavy-calls").read_text()


def _assert_verified_uv_tarball_install(root_calls: str, download: str) -> None:
    assert CURL_TLS_FLAGS in download
    assert download.split()[-1] == UV_ARCHIVE_URL
    assert re.search(
        r"(?m)^install -T -m 0755 .+/uv-x86_64-unknown-linux-gnu/uv /usr/local/bin/uv$",
        root_calls,
    )
    assert re.search(
        r"(?m)^install -T -m 0755 .+/uv-x86_64-unknown-linux-gnu/uvx /usr/local/bin/uvx$",
        root_calls,
    )
    assert "pip install" not in root_calls
    assert "/opt/credit-os2-uv" not in root_calls


@pytest.mark.parametrize(
    ("extra_env", "expected_diag"),
    [
        ({"TEST_UV_LOCATION": "", "TEST_UV_INSTALL_OK": "0"}, "resolved=<missing>"),
        ({"TEST_UV_INSTALL_VISIBLE": "0"}, ".local/bin/uv"),
        (
            {"TEST_UV_LOCATION": "", "TEST_UV_INSTALLED_VERSION": "uv 0.11.0 (old)"},
            "uv 0.11.0 (old)",
        ),
    ],
    ids=["missing-after-install", "wrong-path", "wrong-version"],
)
def test_prebuild_requires_pinned_uv_on_system_path(
    tmp_path: Path,
    post_create_env: dict[str, str],
    extra_env: dict[str, str],
    expected_diag: str,
) -> None:
    post_create_env["TEST_UV_LOCATION"] = str(tmp_path / ".local/bin/uv")
    post_create_env.update(extra_env)
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 1, result
    assert "expected uv 0.12.5 on PATH after installation" in result.stderr
    assert expected_diag in result.stderr
    (download,) = (tmp_path / "downloads").read_text().splitlines()
    root_calls = (tmp_path / "root-calls").read_text()
    _assert_verified_uv_tarball_install(root_calls, download)
    assert "/usr/local/bin/gitleaks" not in root_calls
    assert not (tmp_path / "heavy-calls").exists()


@pytest.mark.usefixtures("playwright_stub")
@pytest.mark.parametrize(
    ("initial_location", "initial_version"),
    [("", ""), ("/usr/local/bin/uv", "uv 0.11.0 (old 2026-01-01)")],
    ids=["missing", "wrong-version"],
)
def test_prebuild_installs_verified_uv_tarball_when_unpinned(
    tmp_path: Path,
    post_create_env: dict[str, str],
    initial_location: str,
    initial_version: str,
) -> None:
    (tmp_path / "chrome-installed").touch()
    (tmp_path / "edge-installed").touch()
    post_create_env["TEST_UV_LOCATION"] = initial_location
    if initial_version:
        post_create_env["TEST_UV_VERSION"] = initial_version
    result = _bash([str(POST_CREATE)], tmp_path, post_create_env)
    assert result.returncode == 0, result
    downloads = (tmp_path / "downloads").read_text().splitlines()
    assert len(downloads) == 2
    root_calls = (tmp_path / "root-calls").read_text()
    _assert_verified_uv_tarball_install(root_calls, downloads[0])
    assert downloads[1].split()[-1] == (
        "https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/"
        "gitleaks_8.30.1_linux_x64.tar.gz"
    )
    assert re.search(r"(?m)^install -m 0755 .+/gitleaks /usr/local/bin/gitleaks$", root_calls)
    assert (tmp_path / "heavy-calls").read_text().splitlines() == [
        "install --global fallow@3.51.0 @openai/codex @anthropic-ai/claude-code",
        "sync --locked --group dev --extra work-pc",
        "--prefix web ci",
    ]


@pytest.mark.parametrize(
    ("url", "digest", "expected"),
    [
        (None, None, ("ANTIGRAVITY_INSTALL_URL is unset", False)),
        ("http://example.invalid/install", "0" * 64, ("must use https://", False)),
        ("https://example.invalid/install", None, ("ANTIGRAVITY_INSTALL_SHA256 is unset", False)),
        ("https://example.invalid/install", "invalid", ("optional agy installation failed", False)),
        ("https://example.invalid/install", "0" * 64, ("optional agy installation failed", True)),
    ],
)
def test_post_create_stays_lightweight_when_agy_is_rejected(
    tmp_path: Path,
    post_create_env: dict[str, str],
    url: str | None,
    digest: str | None,
    expected: tuple[str, bool],
) -> None:
    if url is not None:
        post_create_env["ANTIGRAVITY_INSTALL_URL"] = url
    if digest is not None:
        post_create_env["ANTIGRAVITY_INSTALL_SHA256"] = digest
    post_create_env["TEST_GITLEAKS_SHA256_OK"] = "0"
    result = _bash([str(POST_CREATE), "--post-create"], tmp_path, post_create_env)
    warning, attempted = expected
    assert result.returncode == 0, result
    assert warning in result.stderr
    assert (tmp_path / "downloads").exists() is attempted
    assert not (tmp_path / "installer-ran").exists()
    assert not (tmp_path / "heavy-calls").exists()


@pytest.mark.parametrize("symlink_fails", [False, True])
def test_post_create_exposes_existing_agy_on_path(
    tmp_path: Path, post_create_env: dict[str, str], symlink_fails: bool
) -> None:
    agy = Path(post_create_env["TEST_FEATURE_BIN"]) / "agy"
    agy.touch(mode=0o700)
    post_create_env["TEST_FAIL_AGY_SYMLINK"] = str(int(symlink_fails))
    result = _bash([str(POST_CREATE), "--post-create"], tmp_path, post_create_env)
    assert result.returncode == 0, result
    assert f"ln -sf {agy} /usr/local/bin/agy" in (tmp_path / "root-calls").read_text()
    assert ("optional agy installation failed" in result.stderr) is symlink_fails
    assert not (tmp_path / "downloads").exists()


def test_post_create_exposes_agy_after_verified_install(
    tmp_path: Path, post_create_env: dict[str, str]
) -> None:
    script = 'touch installer-ran\ntouch "$TEST_FEATURE_BIN/agy"\nchmod +x "$TEST_FEATURE_BIN/agy"'
    post_create_env.update(
        ANTIGRAVITY_INSTALL_URL="https://example.invalid/install",
        ANTIGRAVITY_INSTALL_SHA256=hashlib.sha256(f"{script}\n".encode()).hexdigest(),
        TEST_AGY_SCRIPT=script,
        TEST_GITLEAKS_SHA256_OK="0",
    )
    result = _bash([str(POST_CREATE), "--post-create"], tmp_path, post_create_env)
    assert result.returncode == 0 and not result.stderr, result
    assert (tmp_path / "installer-ran").is_file()
    agy = Path(post_create_env["TEST_FEATURE_BIN"]) / "agy"
    assert f"ln -sf {agy} /usr/local/bin/agy" in (tmp_path / "root-calls").read_text()


def test_devcontainer_has_no_credential_or_secret_patterns(config: dict[str, Any]) -> None:
    parts = (json.dumps(config), _read(POST_CREATE), _read(BOOTSTRAP), _read(CLEAR_TMP_ACL))
    contents = "\n".join(parts)
    assert not re.search(
        r"(?i)(gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})", contents
    )
    assert not re.search(
        r"(?i)(api[_-]?key|client[_-]?secret|access[_-]?token)\s*[:=]\s*[\"'][^\"']+[\"']", contents
    )
    assert not re.search(
        r"(?i)(curl|wget)\b[^\n]*(\$[A-Z_]*(TOKEN|SECRET|KEY)|Authorization:)", contents
    )
    for path in (CONFIG, POST_CREATE, BOOTSTRAP, CLEAR_TMP_ACL):
        assert path.is_file()


def test_every_start_clears_the_default_acl_on_tmp(config):
    assert config["postStartCommand"] == (
        'sudo "$(command -v python3)" .devcontainer/clear-tmp-acl.py'
    )


def _load_clear_tmp_acl() -> Any:
    spec = importlib.util.spec_from_file_location("clear_tmp_acl", CLEAR_TMP_ACL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_clear_tmp_acl_exits_cleanly_off_linux(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_clear_tmp_acl()
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delattr(os, "listxattr", raising=False)
    assert mod.main(str(tmp_path)) == 0


def _track_fd_open_close(
    monkeypatch: pytest.MonkeyPatch,
    on_open: Any = None,
) -> tuple[dict[int, Path], list[int], set[int]]:
    real_open = os.open
    real_close = os.close
    fd_paths: dict[int, Path] = {}
    open_flags_seen: list[int] = []
    closed_fds: set[int] = set()

    def tracking_open(
        path: str | bytes, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        open_flags_seen.append(flags)
        if on_open is not None:
            on_open(os.fsdecode(path), flags, dir_fd)
        fd = real_open(path, flags, mode, dir_fd=dir_fd)
        base = fd_paths[dir_fd] if dir_fd is not None else Path()
        fd_paths[fd] = base / os.fsdecode(path)
        return fd

    def tracking_close(fd: int) -> None:
        closed_fds.add(fd)
        real_close(fd)

    monkeypatch.setattr(os, "open", tracking_open)
    monkeypatch.setattr(os, "close", tracking_close)
    return fd_paths, open_flags_seen, closed_fds


def test_clear_tmp_acl_uses_nofollow_skips_symlinks_and_clears_both_acl_attrs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_clear_tmp_acl()
    root = tmp_path / "root"
    nested = root / "sub" / "nested"
    nested.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x", encoding="utf-8")
    sym_dir = root / "sym"
    sym_dir.symlink_to(outside)
    (root / "sym_file").symlink_to(outside / "secret.txt")

    fd_paths, open_flags_seen, closed_fds = _track_fd_open_close(monkeypatch)
    listed: list[Path] = []
    removed: list[tuple[Path, str]] = []

    def fake_listxattr(fd: int) -> list[str]:
        assert isinstance(fd, int)
        listed.append(fd_paths[fd])
        return ["system.posix_acl_default", "system.posix_acl_access", "user.keep"]

    def fake_removexattr(fd: int, attr: str) -> None:
        assert isinstance(fd, int)
        removed.append((fd_paths[fd], attr))

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)
    monkeypatch.setattr(os, "removexattr", fake_removexattr, raising=False)

    assert mod.main(str(root)) == 0
    assert mod.main(str(sym_dir)) == 0

    required_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    assert open_flags_seen
    assert all((flags & required_flags) == required_flags for flags in open_flags_seen)
    assert set(fd_paths) == closed_fds

    expected_paths = {root, root / "sub", nested}
    assert set(listed) == expected_paths
    assert set(removed) == {
        (path, attr)
        for path in expected_paths
        for attr in ("system.posix_acl_default", "system.posix_acl_access")
    }


def test_clear_tmp_acl_rejects_symlink_target_even_with_trailing_slash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_clear_tmp_acl()
    outside = tmp_path / "outside"
    (outside / "inner").mkdir(parents=True)
    sym_target = tmp_path / "sym_target"
    sym_target.symlink_to(outside)

    open_calls: list[tuple[str, int]] = []
    listed: list[int] = []
    removed: list[tuple[int, str]] = []
    real_open = os.open

    def recording_open(
        path: str | bytes, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        open_calls.append((os.fsdecode(path), flags))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    def fake_listxattr(fd: int) -> list[str]:
        listed.append(fd)
        return ["system.posix_acl_default"]

    def fake_removexattr(fd: int, attr: str) -> None:
        removed.append((fd, attr))

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "open", recording_open)
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)
    monkeypatch.setattr(os, "removexattr", fake_removexattr, raising=False)

    assert mod.main(f"{sym_target}{os.sep}") == 0
    assert f"clear-tmp-acl: cannot open {sym_target}:" in capsys.readouterr().err
    required_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    assert len(open_calls) == 1
    assert open_calls[0][0] == str(sym_target)
    assert (open_calls[0][1] & required_flags) == required_flags
    assert listed == []
    assert removed == []

    def eloop_open(
        path: str | bytes, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        raise OSError(errno.ELOOP, "Too many levels of symbolic links", os.fsdecode(path))

    monkeypatch.setattr(os, "open", eloop_open)
    assert mod.main(str(outside)) == 0
    assert f"clear-tmp-acl: cannot open {outside}:" in capsys.readouterr().err
    assert listed == []
    assert removed == []


def test_clear_tmp_acl_rejects_intermediate_symlink_swap_during_traversal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    mod = _load_clear_tmp_acl()
    root = tmp_path / "root"
    safe = root / "safe"
    victim = root / "victim"
    eloop_dir = root / "eloop_dir"
    for folder in (safe, victim, eloop_dir):
        folder.mkdir(parents=True)

    outside = tmp_path / "outside"
    (outside / "secret").mkdir(parents=True)

    def swap_before_open(name: str, flags: int, dir_fd: int | None) -> None:
        assert (flags & os.O_NOFOLLOW) == os.O_NOFOLLOW
        if dir_fd is None:
            return
        if name == "victim" and victim.is_dir() and not victim.is_symlink():
            victim.rmdir()
            victim.symlink_to(outside)
        elif name == "eloop_dir":
            raise OSError(errno.ELOOP, "Too many levels of symbolic links", name)

    fd_paths, _, closed_fds = _track_fd_open_close(monkeypatch, on_open=swap_before_open)
    listed: list[Path] = []
    removed: list[tuple[Path, str]] = []

    def fake_listxattr(fd: int) -> list[str]:
        listed.append(fd_paths[fd])
        return ["system.posix_acl_default"]

    def fake_removexattr(fd: int, attr: str) -> None:
        removed.append((fd_paths[fd], attr))

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)
    monkeypatch.setattr(os, "removexattr", fake_removexattr, raising=False)

    assert mod.main(str(root)) == 0
    err = capsys.readouterr().err
    assert "clear-tmp-acl: skipped victim:" in err
    assert "clear-tmp-acl: skipped eloop_dir:" in err
    assert set(fd_paths) == closed_fds
    assert set(listed) == {root, safe}
    assert set(removed) == {
        (root, "system.posix_acl_default"),
        (safe, "system.posix_acl_default"),
    }


def test_clear_tmp_acl_ignores_transient_and_unsupported_errnos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_clear_tmp_acl()
    root = tmp_path / "root"
    vanished = root / "vanished"
    noxattr = root / "noxattr"
    raced = root / "raced"
    for folder in (vanished, noxattr, raced):
        folder.mkdir(parents=True)

    fd_paths, _, closed_fds = _track_fd_open_close(monkeypatch)

    def fake_listxattr(fd: int) -> list[str]:
        path = fd_paths[fd]
        if path == vanished:
            raise FileNotFoundError(errno.ENOENT, "gone", str(path))
        if path == noxattr:
            raise OSError(errno.EOPNOTSUPP, "unsupported", str(path))
        if path == raced:
            return ["system.posix_acl_default"]
        return []

    def fake_removexattr(fd: int, attr: str) -> None:
        path = fd_paths[fd]
        if path == raced:
            raise FileNotFoundError(errno.ENOENT, "gone", str(path))

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)
    monkeypatch.setattr(os, "removexattr", fake_removexattr, raising=False)

    assert mod.main(str(root)) == 0
    assert set(fd_paths) == closed_fds


def test_clear_tmp_acl_propagates_unexpected_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = _load_clear_tmp_acl()

    def fake_listxattr(fd: int) -> list[str]:
        assert isinstance(fd, int)
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)

    with pytest.raises(PermissionError):
        mod.main(str(tmp_path))


@pytest.mark.parametrize(
    "exc",
    [
        PermissionError(errno.EACCES, "denied"),
        OSError(errno.EIO, "i/o error"),
    ],
    ids=["eacces", "eio"],
)
def test_clear_tmp_acl_logs_and_propagates_unexpected_root_oserror(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    exc: OSError,
) -> None:
    mod = _load_clear_tmp_acl()

    def failing_open(
        path: str | bytes, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        raise exc

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "open", failing_open)

    with pytest.raises(type(exc)):
        mod.main(str(tmp_path))
    assert f"clear-tmp-acl: cannot open {tmp_path}:" in capsys.readouterr().err


def test_clear_tmp_acl_bounds_walk_depth_and_avoids_hardcoded_tmp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _read(CLEAR_TMP_ACL)
    tree = ast.parse(source)
    doc = ast.get_docstring(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value == doc:
                continue
            assert not node.value.startswith("/tmp"), f"hardcoded tmp literal: {node.value!r}"

    mod = _load_clear_tmp_acl()
    current = tmp_path / "d0"
    current.mkdir()
    for i in range(1, mod.MAX_DEPTH + 3):
        current = current / f"d{i}"
        current.mkdir()

    seen: list[int] = []

    def fake_listxattr(fd: int) -> list[str]:
        assert isinstance(fd, int)
        seen.append(fd)
        return []

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(os, "listxattr", fake_listxattr, raising=False)

    assert mod.main(str(tmp_path / "d0")) == 0
    assert len(seen) == mod.MAX_DEPTH + 1
    assert f"clear-tmp-acl: max depth {mod.MAX_DEPTH} reached" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform != "linux", reason="POSIX ACL attributes are Linux")
def test_the_start_script_removes_a_folders_default_acl(tmp_path):
    attribute = "system.posix_acl_default"
    # u::rwx, g::r-x, o::rw-: the list a Codespace's /tmp was found to carry.
    listed = "0200000001000700ffffffff04000500ffffffff20000600ffffffff"
    os.setxattr(tmp_path, attribute, bytes.fromhex(listed))
    earlier = tmp_path / "pytest-of-someone"  # there before the start, list inherited
    earlier.mkdir()
    script = str(DEVCONTAINER / "clear-tmp-acl.py")
    for _ in range(2):  # the second start finds nothing to remove
        subprocess.run([sys.executable, script, str(tmp_path)], check=True)  # nosec B603
    child = tmp_path / "child"
    child.mkdir()
    assert attribute not in os.listxattr(tmp_path)
    assert attribute not in os.listxattr(child)
    (earlier / "new").mkdir()
    assert attribute not in os.listxattr(earlier / "new")

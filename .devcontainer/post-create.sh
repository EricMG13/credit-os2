#!/usr/bin/env bash
set -euo pipefail

readonly UV_VERSION="0.12.5"
readonly UV_SHA256="68a509da24b06b4223a1c0175fb5eb5bc79342b76cbeff0cfe51ac3f5b17b6b2"
readonly GITLEAKS_VERSION="8.30.1"
readonly GITLEAKS_SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
readonly CACHE_ROOT="/var/cache/credit-os2"

run_root() {
  if [[ "$(id -u)" -eq 0 ]]; then
    "$@"
  else
    sudo "$@"
  fi
}

ensure_cache_ownership() {
  local cache_dir
  local cache_dirs=("$CACHE_ROOT/uv" "$CACHE_ROOT/npm" "$CACHE_ROOT/ms-playwright")
  run_root mkdir -p "${cache_dirs[@]}"
  for cache_dir in "$CACHE_ROOT" "${cache_dirs[@]}"; do
    if [[ ! -O "$cache_dir" ]]; then
      run_root chown -R "$(id -u):$(id -g)" "$CACHE_ROOT"
      break
    fi
  done
}

has_pinned_uv() {
  [[ "$(command -v uv 2>/dev/null || true)" == /usr/local/bin/uv ]] &&
    [[ "$(uv --version 2>/dev/null | awk '{print $1, $2}')" == "uv $UV_VERSION" ]]
}

expose_system_bins() {
  local bin bin_path
  hash -r
  for bin in "$@"; do
    if ! bin_path="$(type -P "$bin")" || [[ "$bin_path" != /* ]]; then
      printf 'Error: expected %s on PATH before exposing in /usr/local/bin.\n' "$bin" >&2
      return 1
    fi
    if [[ "$bin_path" != "/usr/local/bin/$bin" ]]; then
      run_root ln -sf "$bin_path" "/usr/local/bin/$bin" || return 1
    fi
  done
  hash -r
}

install_uv() (
  if [[ "$(uname -m)" != x86_64 ]]; then
    printf '%s\n' 'Error: the pinned uv archive requires x86_64.' >&2
    return 1
  fi
  dir="$(mktemp -d)"
  trap 'rm -rf "$dir"' EXIT
  curl --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 120 \
    -fsSL --retry 3 --retry-all-errors -o "$dir/uv.tar.gz" \
    "https://github.com/astral-sh/uv/releases/download/${UV_VERSION}/uv-x86_64-unknown-linux-gnu.tar.gz"
  echo "$UV_SHA256  $dir/uv.tar.gz" | sha256sum -c -
  tar -xzf "$dir/uv.tar.gz" -C "$dir" \
    uv-x86_64-unknown-linux-gnu/uv uv-x86_64-unknown-linux-gnu/uvx
  run_root install -T -m 0755 "$dir/uv-x86_64-unknown-linux-gnu/uv" /usr/local/bin/uv
  run_root install -T -m 0755 "$dir/uv-x86_64-unknown-linux-gnu/uvx" /usr/local/bin/uvx
)

install_gitleaks() (
  if [[ "$(uname -m)" != x86_64 ]]; then
    printf '%s\n' 'Error: the pinned gitleaks archive requires x86_64.' >&2
    return 1
  fi
  dir="$(mktemp -d)"
  trap 'rm -rf "$dir"' EXIT
  curl --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 120 \
    -fsSL --retry 3 --retry-all-errors -o "$dir/gitleaks.tar.gz" \
    "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
  echo "$GITLEAKS_SHA256  $dir/gitleaks.tar.gz" | sha256sum -c -
  tar -xzf "$dir/gitleaks.tar.gz" -C "$dir" gitleaks
  run_root install -m 0755 "$dir/gitleaks" /usr/local/bin/gitleaks
)

install_agy() (
  if ! command -v agy >/dev/null 2>&1; then
    if [[ -z "${ANTIGRAVITY_INSTALL_URL:-}" ]]; then
      printf '%s\n' 'Warning: ANTIGRAVITY_INSTALL_URL is unset; optional agy installation skipped.' >&2
      return 0
    fi
    if [[ "$ANTIGRAVITY_INSTALL_URL" != https://* ]]; then
      printf '%s\n' 'Warning: ANTIGRAVITY_INSTALL_URL must use https://; optional agy installation skipped.' >&2
      return 0
    fi
    if [[ -z "${ANTIGRAVITY_INSTALL_SHA256:-}" ]]; then
      printf '%s\n' 'Warning: ANTIGRAVITY_INSTALL_SHA256 is unset; optional agy installation skipped.' >&2
      return 0
    fi
    [[ "$ANTIGRAVITY_INSTALL_SHA256" =~ ^[[:xdigit:]]{64}$ ]] || return 1
    agy_script="$(mktemp)" || return 1
    trap 'rm -f "$agy_script"' EXIT
    curl --proto '=https' --tlsv1.2 --connect-timeout 15 --max-time 120 \
      -fsSL -o "$agy_script" -- "$ANTIGRAVITY_INSTALL_URL" || return 1
    printf '%s  %s\n' "$ANTIGRAVITY_INSTALL_SHA256" "$agy_script" | sha256sum -c - || return 1
    bash "$agy_script" || return 1
  fi
  expose_system_bins agy || return 1
)

if (( $# > 1 )) || [[ $# -eq 1 && "$1" != --post-create ]]; then
  printf '%s\n' 'Usage: post-create.sh [--post-create]' >&2
  exit 2
fi

export PATH="/usr/local/bin:$HOME/.local/bin:$PATH"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$CACHE_ROOT/uv}"
export npm_config_cache="${npm_config_cache:-$CACHE_ROOT/npm}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$CACHE_ROOT/ms-playwright}"
ensure_cache_ownership
if [[ "${1:-}" == --post-create ]]; then
  install_agy || printf '%s\n' 'Warning: optional agy installation failed; continuing without Antigravity CLI.' >&2
  exit 0
fi

if ! command -v jq >/dev/null 2>&1 || ! command -v curl >/dev/null 2>&1 \
  || ! dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null | grep -q 'install ok installed'; then
  run_root apt-get update
  run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends jq curl ca-certificates
fi

if ! has_pinned_uv; then
  install_uv
  hash -r
  if ! has_pinned_uv; then
    resolved_uv="$(command -v uv 2>/dev/null || true)"
    uv_version_output="$(uv --version 2>&1 || true)"
    printf 'Error: expected uv %s on PATH after installation (resolved=%s, version=%s).\n' \
      "$UV_VERSION" "${resolved_uv:-<missing>}" "${uv_version_output:-<none>}" >&2
    exit 1
  fi
fi

install_gitleaks

npm install --global fallow@3.51.0 @openai/codex @anthropic-ai/claude-code
expose_system_bins python3.13 node npm npx fallow codex claude
uv sync --locked --group dev --extra work-pc
npm --prefix web ci
if ! test -x /opt/google/chrome/chrome; then
  (cd web && node_modules/.bin/playwright install --with-deps chrome)
fi
if ! test -x /opt/microsoft/msedge/msedge; then
  (cd web && node_modules/.bin/playwright install --with-deps msedge)
fi
test -x /opt/google/chrome/chrome
test -x /opt/microsoft/msedge/msedge

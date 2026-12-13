#!/usr/bin/env bash
set -euo pipefail

readonly UV_VERSION="0.12.5"
readonly GITLEAKS_VERSION="8.30.1"
readonly GITLEAKS_SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"
readonly CACHE_ROOT="/var/cache/credit-os2"

if [[ "$(id -u)" -eq 0 ]]; then
  mkdir -p "$CACHE_ROOT/uv" "$CACHE_ROOT/npm" "$CACHE_ROOT/ms-playwright"
else
  sudo mkdir -p "$CACHE_ROOT/uv" "$CACHE_ROOT/npm" "$CACHE_ROOT/ms-playwright"
  sudo chown -R "$(id -u):$(id -g)" "$CACHE_ROOT"
fi

if ! command -v jq >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y --no-install-recommends jq curl ca-certificates
elif ! command -v curl >/dev/null 2>&1 || ! dpkg-query -W -f='${Status}' ca-certificates 2>/dev/null | grep -q 'install ok installed'; then
  sudo apt-get update
  sudo apt-get install -y --no-install-recommends curl ca-certificates
fi

if ! command -v uv >/dev/null 2>&1 || [[ "$(uv --version)" != "uv $UV_VERSION" ]]; then
  python3 -m pip install --user --no-cache-dir "uv==$UV_VERSION" 2>/dev/null || \
    python3 -m pip install --no-cache-dir "uv==$UV_VERSION"
fi
export PATH="$HOME/.local/bin:$PATH"

if ! command -v gitleaks >/dev/null 2>&1 || [[ "$(gitleaks version 2>/dev/null | head -n 1)" != "$GITLEAKS_VERSION" ]]; then
  # Install gitleaks 8.30.1 only after checking the CI-pinned archive digest.
  dir="$(mktemp -d)"
  trap 'rm -rf "$dir"' EXIT
  curl -fsSL --retry 3 --retry-all-errors -o "$dir/gitleaks.tar.gz" \
    "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_x64.tar.gz"
  echo "$GITLEAKS_SHA256  $dir/gitleaks.tar.gz" | sha256sum -c -
  tar -xzf "$dir/gitleaks.tar.gz" -C "$dir" gitleaks
  sudo install -m 0755 "$dir/gitleaks" /usr/local/bin/gitleaks
  rm -rf "$dir"
  trap - EXIT
fi

npm install --global fallow@3.51.0 @openai/codex @anthropic-ai/claude-code

if [[ -n "${ANTIGRAVITY_INSTALL_URL:-}" ]] && ! command -v agy >/dev/null 2>&1; then
  if ! curl -fsSL "$ANTIGRAVITY_INSTALL_URL" | bash; then
    printf '%s\n' 'Warning: optional agy installation failed; continuing without Antigravity CLI.' >&2
  fi
elif [[ -z "${ANTIGRAVITY_INSTALL_URL:-}" ]]; then
  printf '%s\n' 'Warning: ANTIGRAVITY_INSTALL_URL is unset; optional agy installation skipped.' >&2
fi

uv sync --locked --group dev --extra work-pc
npm --prefix web ci
(cd web && node_modules/.bin/playwright install --with-deps chrome msedge)

#!/usr/bin/env bash
set -euo pipefail

worktree="${1:?usage: bootstrap-worktree.sh <worktree_path>}"
if [[ ! -d "$worktree" ]]; then
  printf 'Error: worktree path is not a directory: %s\n' "$worktree" >&2
  exit 1
fi

export UV_CACHE_DIR="${UV_CACHE_DIR:-/var/cache/credit-os2/uv}"
export npm_config_cache="${npm_config_cache:-/var/cache/credit-os2/npm}"
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-/var/cache/credit-os2/ms-playwright}"

worktree="$(CDPATH='' cd -- "$worktree" && pwd -P)"
cd -- "$worktree"
uv sync --frozen --offline --group dev --extra work-pc || uv sync --frozen --group dev --extra work-pc
test -d ".venv"
if [[ -f "web/package-lock.json" ]]; then
  npm --prefix web ci --prefer-offline
  test -d "web/node_modules"
fi

#!/usr/bin/env bash
# gitleaks over the on-disk copy of every tracked file (`git ls-files`). `gitleaks dir`
# walks the disk and ignores .gitignore, so this copies exactly the tracked set into a
# scratch directory and scans it from `.`, where the `^`-anchored path allowlist in
# .gitleaks.toml matches repo-relative paths. A tracked file deleted on disk has
# nothing to scan and is skipped. Zip and gz contents are scanned (depth 2); inline
# `gitleaks:allow` comments are ignored. Adapted from caos-databricks/scripts/gitleaks_tree.sh.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
repo=$PWD
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT

mkdir "$scratch/tree"
sources="$scratch/typescript.paths"
: > "$sources"
shopt -s nocasematch
git ls-files -z --cached |
  while IFS= read -r -d '' path; do
    if [[ -f "$path" || ( -L "$path" && -e "$path" ) ]]; then
      printf '%s\0' "$path"
      case "$path" in
        *.ts|*.tsx|*.cts|*.mts)
          if [[ -f "$path" && ! -L "$path" ]]; then
            printf '%s\0' "$path" >> "$sources"
          fi
          ;;
      esac
    fi
  done |
  tar --no-recursion --null -T - -cf - |
  tar -xf - -C "$scratch/tree"

if [ -z "$(ls -A "$scratch/tree")" ]; then
  echo "gitleaks_tracked: no tracked files to scan; refusing to pass an empty scan" >&2
  exit 1
fi

cd "$scratch/tree"
gitleaks dir --no-banner --redact -v --ignore-gitleaks-allow --max-archive-depth 2 \
  -c "$repo/.gitleaks.toml" .

# Directory mode can misidentify TypeScript sources as archives. A Git additions
# scan sees their text and relative names. Stage only the copied source bytes, in
# a fresh repository without project attributes, clean filters or caller Git state.
if [[ -s "$sources" ]]; then
  mkdir "$scratch/typescript"
  tar --null -T "$sources" -cf - | tar -xf - -C "$scratch/typescript"
  cd "$scratch/typescript"
  isolated=(env -i "PATH=$PATH" "HOME=$scratch" GIT_CONFIG_NOSYSTEM=1
            GIT_CONFIG_GLOBAL=/dev/null GIT_ATTR_NOSYSTEM=1)
  "${isolated[@]}" git init --quiet --template=
  "${isolated[@]}" git add --force -- .
  "${isolated[@]}" gitleaks git --pre-commit --staged --no-banner --redact -v \
    --ignore-gitleaks-allow --gitleaks-ignore-path "$scratch/tree" -c "$repo/.gitleaks.toml" .
fi

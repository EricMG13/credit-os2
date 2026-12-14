#!/usr/bin/env bash
# The step outputs of tools/ci_scope.py for the pull request whose base commit is $1. With no
# base (any event but a pull request), or one git cannot compare with HEAD, the script reads an
# empty diff, under which everything runs.
set -euo pipefail

diff=$(mktemp)
trap 'rm -f "$diff"' EXIT
if [[ -z "${1:-}" ]] || ! git diff --name-status --find-renames -z --end-of-options "$1" HEAD -- >"$diff"; then
  echo "ci_scope: no diff against '${1:-}'; everything runs" >&2
  : >"$diff"
fi
python3 "$(dirname "${BASH_SOURCE[0]}")/ci_scope.py" <"$diff"

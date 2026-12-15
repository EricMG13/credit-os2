#!/usr/bin/env bash
# The step outputs of tools/ci_scope.py for a pull request. $1 is the event's base commit, empty
# on any other event. The diff is not taken against it, since it can be older than the base tip
# the checked-out merge commit was built on, but against that commit's first parent. With no
# base, a HEAD that is not a two-parent merge (a clone too shallow to hold the parents shows
# none) or a diff git cannot compute, the script reads an empty diff, under which everything runs.
set -euo pipefail

diff=$(mktemp)
trap 'rm -f "$diff"' EXIT
# HEAD and its parents, space separated: three names for a two-parent merge.
read -r -a commits <<<"$(git rev-list --parents -n 1 HEAD)"
if [[ -z "${1:-}" ]] || [[ ${#commits[@]} -ne 3 ]] ||
  ! git diff --name-status --find-renames -z "HEAD^1" HEAD -- >"$diff"; then
  echo "ci_scope: not a pull request's merge commit; everything runs" >&2
  : >"$diff"
fi
python3 "$(dirname "${BASH_SOURCE[0]}")/ci_scope.py" <"$diff"

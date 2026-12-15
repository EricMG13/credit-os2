#!/usr/bin/env bash
# The fast tests a PR must pass before merge, run in a cloud worker, never on the owner's Mac (no longer in CI).
# Needs `npm --prefix web ci` (the Signal reader check). Prints the commit it passed on.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "fast_tests: commit or discard changes first; a pass must name a commit" >&2
  exit 2
fi
head=$(git rev-parse HEAD)
deselect=$(sed -e 's/#.*//' -e '/^\s*$/d' tests/known-failures.txt | awk '{print "--deselect=" $1}')
uv sync --locked --group dev --extra work-pc
# CI=true: a missing web reader fails instead of skipping.
# shellcheck disable=SC2086
CI=true uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py
echo "fast_tests: passed at $head"

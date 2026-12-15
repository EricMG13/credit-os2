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
# Ten shards, as CI ran them, all at once (hook in tests/conftest.py).
shards=${FAST_TESTS_SHARDS:-10}
logs=$(mktemp -d)
pids=()
for ((i = 0; i < shards; i++)); do
  # CI=true: a missing web reader fails instead of skipping.
  # shellcheck disable=SC2086
  CI=true PYTEST_SHARD_INDEX=$i PYTEST_SHARD_TOTAL=$shards uv run --no-sync pytest -q -p no:cacheprovider \
    -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py >"$logs/$i.log" 2>&1 &
  pids+=($!)
done
failed=""
for ((i = 0; i < shards; i++)); do
  if wait "${pids[i]}"; then
    echo "--- shard $i of $shards passed"
    tail -n 3 "$logs/$i.log"
  else
    failed="$failed $i"
    echo "--- shard $i of $shards FAILED"
    cat "$logs/$i.log"
  fi
done
if [[ -n "$failed" ]]; then
  echo "fast_tests: FAILED at $head (shards:$failed)" >&2
  exit 1
fi
echo "fast_tests: passed at $head"

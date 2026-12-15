#!/usr/bin/env bash
# The fast tests a PR must pass before merge, run in a cloud worker, never on the owner's Mac (no longer in CI).
# Needs `npm --prefix web ci` (the Signal reader check). Prints the commit it passed on.
# With PYTEST_SHARD_INDEX and PYTEST_SHARD_TOTAL set, runs only that shard (fast-tests.yml's matrix).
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
first=0
end=$shards
only=""
if [[ -n "${PYTEST_SHARD_INDEX:-}" ]]; then
  shards=${PYTEST_SHARD_TOTAL:?fast_tests: PYTEST_SHARD_INDEX is set without PYTEST_SHARD_TOTAL}
  first=$PYTEST_SHARD_INDEX
  end=$((first + 1))
  only=" (shard $first of $shards)"
fi
logs=$(mktemp -d)
pids=()
for ((i = first; i < end; i++)); do
  # CI=true: a missing web reader fails instead of skipping.
  # shellcheck disable=SC2086
  CI=true PYTEST_SHARD_INDEX=$i PYTEST_SHARD_TOTAL=$shards uv run --no-sync pytest -q -p no:cacheprovider \
    -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py >"$logs/$i.log" 2>&1 &
  pids[i]=$!
done
failed=""
for ((i = first; i < end; i++)); do
  if wait "${pids[i]}"; then
    echo "--- shard $i of $shards passed"
    tail -n 3 "$logs/$i.log"
  else
    status=$?
    failed="$failed $i"
    echo "--- shard $i of $shards FAILED"
    cat "$logs/$i.log"
  fi
done
if [[ -n "$failed" ]]; then
  echo "fast_tests: FAILED at $head (shards:$failed)" >&2
  # A single shard exits with pytest's own status.
  [[ -n "$only" ]] || status=1
  exit "$status"
fi
echo "fast_tests: passed at $head$only"

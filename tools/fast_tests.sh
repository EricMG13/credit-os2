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
run_shard() {
  # CI=true: a missing web reader fails instead of skipping.
  # shellcheck disable=SC2086
  CI=true PYTEST_SHARD_INDEX=$1 PYTEST_SHARD_TOTAL=$shards uv run --no-sync pytest -q -p no:cacheprovider \
    -m "not live and not browser and not slow" $deselect tests proof/test_launcher.py
}
# One shard runs in the foreground, so its output streams; it exits with pytest's own status.
if [[ -n "$only" ]]; then
  status=0
  run_shard "$first" || status=$?
  if ((status)); then
    echo "fast_tests: FAILED at $head (shards: $first)" >&2
    exit "$status"
  fi
  echo "fast_tests: passed at $head$only"
  exit 0
fi
logs=$(mktemp -d)
pids=()
# A script's `&` job ignores SIGINT, and every process a test spawns inherits that, so a test that
# stops one with SIGINT times out. Job control (`set -m`) leaves SIGINT alone, but puts each shard in
# its own process group, which Ctrl-C on the script does not reach: the traps below pass a stop on.
stop_shards() {
  local pid
  for pid in ${pids[@]+"${pids[@]}"}; do
    # A shard that already finished has no process group left to signal.
    kill -TERM -- "-$pid" 2>/dev/null || true
  done
}
trap 'stop_shards; exit 129' HUP
trap 'stop_shards; exit 130' INT
trap 'stop_shards; exit 143' TERM
set -m
for ((i = first; i < end; i++)); do
  # A shard outside the terminal's foreground group would be suspended if it read the terminal.
  run_shard "$i" </dev/null >"$logs/$i.log" 2>&1 &
  pids[i]=$!
done
set +m
failed=""
for ((i = first; i < end; i++)); do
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
echo "fast_tests: passed at $head$only"

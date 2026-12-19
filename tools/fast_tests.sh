#!/usr/bin/env bash
# The fast tests, run on demand (no fast-test run is required before merge, docs/rulings/2026-12-15-no-fast-test-gate.md) in a cloud worker, never on the owner's Mac (no longer in CI).
# Needs `npm --prefix web ci` (the Signal reader check). Prints the commit it passed on.
# With PYTEST_SHARD_INDEX and PYTEST_SHARD_TOTAL set, runs only that shard (fast-tests.yml's matrix).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
if [[ -n "$(git status --porcelain --untracked-files=no)" ]] ||
  [[ -n "$(git ls-files --others --exclude-standard -- '*.py')" ]]; then
  echo "fast_tests: commit or discard changes first; a pass must name a commit" >&2
  exit 2
fi
head=$(git rev-parse HEAD)
# Validate shard inputs before any bash arithmetic or dependency sync.
if [[ -n "${PYTEST_SHARD_INDEX:-}" ]]; then
  shards=${PYTEST_SHARD_TOTAL:?fast_tests: PYTEST_SHARD_INDEX is set without PYTEST_SHARD_TOTAL}
  if ! [[ "$shards" =~ ^[0-9]+$ ]] || ((10#$shards < 1)); then
    echo "fast_tests: PYTEST_SHARD_TOTAL must be a positive integer (got: '$shards')" >&2
    exit 2
  fi
  if ! [[ "$PYTEST_SHARD_INDEX" =~ ^[0-9]+$ ]] || ((10#$PYTEST_SHARD_INDEX >= 10#$shards)); then
    echo "fast_tests: PYTEST_SHARD_INDEX must be an integer in 0..$((10#$shards - 1)) (got: '$PYTEST_SHARD_INDEX')" >&2
    exit 2
  fi
  shards=$((10#$shards))
  first=$((10#$PYTEST_SHARD_INDEX))
  end=$((first + 1))
  only=" (shard $first of $shards)"
else
  shards=${FAST_TESTS_SHARDS:-10}
  if ! [[ "$shards" =~ ^[0-9]+$ ]] || ((10#$shards < 1)); then
    echo "fast_tests: FAST_TESTS_SHARDS must be a positive integer (got: '$shards')" >&2
    exit 2
  fi
  shards=$((10#$shards))
  first=0
  end=$shards
  only=""
fi
deselect_raw=$(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' tests/known-failures.txt | awk '{print $1}')
deselect_args=()
while IFS= read -r node || [[ -n "$node" ]]; do
  if [[ -n "$node" ]]; then
    deselect_args+=("--deselect=$node")
  fi
done <<< "$deselect_raw"
uv sync --locked --group dev --extra work-pc
run_shard() {
  # CI=true: a missing web reader fails instead of skipping.
  CI=true PYTEST_SHARD_INDEX=$1 PYTEST_SHARD_TOTAL=$shards uv run --no-sync pytest -q -p no:cacheprovider \
    -m "not live and not browser and not slow" \
    ${deselect_args[@]+"${deselect_args[@]}"} \
    tests proof/test_launcher.py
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
  local i pid
  for i in "${!pids[@]}"; do
    pid="${pids[i]}"
    # A shard that already finished and was reaped has pid="" and is skipped.
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill -TERM -- "-$pid" 2>/dev/null || true
    fi
  done
  for i in "${!pids[@]}"; do
    pid="${pids[i]}"
    if [[ -n "$pid" ]]; then
      wait "$pid" 2>/dev/null || true
      pids[i]=""
    fi
  done
}
cleanup() {
  stop_shards
  rm -rf "$logs"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
set -m
for ((i = first; i < end; i++)); do
  # A shard outside the terminal's foreground group would be suspended if it read the terminal.
  run_shard "$i" </dev/null >"$logs/$i.log" 2>&1 &
  pids[i]=$!
done
set +m
failed=""
for ((i = first; i < end; i++)); do
  pid="${pids[i]}"
  status=0
  wait "$pid" || status=$?
  pids[i]=""
  if ((status == 0)); then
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

# V2-live section report

Section `V2-live`; base `930f567249b07567f03f48ef0c69762736ffe98c`; branch `claude/swarm-v2`.
Recorded start: 2026-12-02T20:36Z (wall-clock cap 8 h: 2026-12-03T04:36Z).
Controller model: Opus 5.5 (session check; not Fable).

## Baseline (untouched base)

| Command | Exit |
| --- | --- |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <own + importer tests>` | 1 (1 failed, 324 passed, 18 deselected, 63 s) |
| same, `--deselect` the known failure | 0 (324 passed, 19 deselected, 59 s) |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 (0 findings, 0 changed files) |
| `uv run python tools/quality_gate.py --checks imports` | 0 |

The one red is `tests/model/test_o5_done_when.py::test_the_live_pause_refuses_and_touches_no_environment`,
already in `tests/known-failures.txt` (ruling file missing); registered as V2-B01 (fixed-at-base: no, known).

Setup notes: uv 0.12.5 installed by pip at `/usr/local/bin/uv`; an older uv stays first on PATH, so every
command runs with `/usr/local/bin` prepended. `uv sync --locked --group dev --extra work-pc` and
`npm --prefix web ci` exit 0.

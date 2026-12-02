# P09-delivery report

Section `P09-delivery`, base `930f567249b07567f03f48ef0c69762736ffe98c`, branch `claude/swarm-p09`.
Recorded start 2026-12-02T20:36:44Z. Toolchain: uv 0.12.5 (image shim 0.11.32 replaced), `uv sync --locked --group dev --extra work-pc`, `npm --prefix web ci`. Container runs as uid 0.

## Baseline (untouched base)

Test batches (markers `not live and not browser and not slow`, `timeout 300`, `-p no:cacheprovider`):

| batch | files | result | exit | seconds |
|---|---|---|---|---|
| A own | 16 own test files | 2 failed, 1607 passed, 2 skipped | 1 | 55 |
| B importers 1-11 | test_calc_checks .. test_credit_snapshot_fidelity | 1762 passed, 1 skipped, 559 deselected | 0 | 258 |
| C importers 12-21 | test_custom_estimate .. test_web_lookup_tools | 562 passed | 0 | 84 |

Batch B runs near the 300 s limit; later runs split it into B1 (files 1-6) and B2 (files 7-11).

Reds: the 2 failures are root-permission tests (register P09-B01, P09-B02, platform-only). Skips: P09-B03 (root), one historical-verification skip in test_cpos_launch.py (needs a retained folder, by design).

Gates:
- `uv run python tools/quality_gate.py --checks code --base 930f567` exit 0 (0 findings, 0 changed files).
- `uv run python tools/quality_gate.py --checks imports` exit 0.

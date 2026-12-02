# P16-signal-core swarm loop report

Section: P16-signal-core. Base: `930f567249b07567f03f48ef0c69762736ffe98c`. Branch: `claude/swarm-p16`.
Recorded start (UTC): 2026-12-02T20:37:56Z. Wall-clock limit: 8 hours from start.
Controller: cloud session; model checked not Fable (Opus). uv 0.12.5 (pip install; `/usr/local/bin/uv` placed first on PATH because `~/.local/bin/uv` is 0.11.32).

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <60 own test files>` | 0 | 1681 passed, 119.8 s |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <23 importer test files>` | 0 | 761 passed, 2 skipped (test_auth_gate.py:451, :540, case-sensitive filesystem), 82.5 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

Baseline reds: none. The two importer skips are platform skips (case-sensitive filesystem), not failures; not registered as defects.

Own tests (60): every `tests/test_signal_*.py` except P15's eight, `test_signal_fetch.py` and `test_signal_identity.py` (listed by the brief as importer, read-only), plus `test_auth_admin_signal.py`, `test_auth_signal_migration.py`.

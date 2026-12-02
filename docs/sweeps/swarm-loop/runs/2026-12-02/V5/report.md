# V5-financial swarm loop sweep: report

Section `V5-financial`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-v5`.
Recorded start: 2026-12-02T20:36:33Z (8-hour wall clock ends 2026-12-03T04:36:33Z).
Environment: cloud container, Linux, Python 3.13.15, uv 0.12.5, runs as root.

## Baseline (untouched base)

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <12 own tests>` | 0 | 376 passed (11 s) |
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_financial_workflow.py tests/test_pdf_headers_and_compose.py` | 0 | 27 passed, 8 deselected (43 s) |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |
| `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

No baseline red; nothing registered at base.

## Kinds

(filled per kind below)

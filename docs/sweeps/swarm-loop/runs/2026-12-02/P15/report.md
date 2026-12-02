# P15 signal-ai — swarm loop sweep report

- Section: `P15-signal-ai`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-p15`.
- Start (recorded): 2026-12-02T20:36:36Z. Wall-clock limit 8 h from start.
- Controller: cloud session (Opus 5.5, not Fable). Writes no code; dispatches `mx-*` agents.
- uv 0.12.5 (copied over the image's 0.11.32 on PATH). `uv sync --locked --group dev --extra work-pc` exit 0; `npm --prefix web ci` exit 0.

## Baseline (untouched base)

| Check | Command | Exit | Result |
|---|---|---|---|
| Own tests | `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" <10 own files>` | 0 | 245 passed, 12.4 s |
| Importer tests | same markers, 43 importer files (own files included where the globs match) | 0 | 1303 passed, 69.7 s |
| Code gate | `uv run python tools/quality_gate.py --checks code --base 930f567…` | 0 | 0 findings, 0 changed files |
| Import gate | `uv run python tools/quality_gate.py --checks imports` | 0 | 0 findings |

No red at baseline; nothing registered as `fixed-at-base` or `platform-only` from the baseline run.
The container runs as root; no section test skipped at baseline.

## Kinds

(filled in per kind)

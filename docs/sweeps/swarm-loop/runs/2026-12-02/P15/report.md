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

## Scope override and plan critique

- OD-1 override: `docs/sweeps/final-audit-sweep/CONTRACT.md` OD-1 excludes Signal from edits. This swarm-loop sweep puts Signal in scope by the owner's ruling quoted in the section brief (owner, 2026-12-02: "launch all 9 now", "as cloud sessions"; brief: "Signal is in scope by the owner's ruling"). Edits stay inside OWNED, new `tests/test_sweep_p15_*.py` and RUN.
- `/advisor` (mx-advisor, once, before first dispatch) adopted: probes run with an offline preamble (socket lookup/connect to non-loopback and building the live Copilot adapter exit 99 = probe defect, provider keys unset, HOME and stores in a temp dir), because `.probe` files run outside pytest get no conftest guard; the answer key gets an mx-precise check before commit; ordering/state-transition fixes get mx-invariants as well as mx-adversary; any change to the AI cap, holds, limits or ruling gate is a decision row, not applied; display-affecting diffs need a browser check or are recorded as an evidence gap; every `tests/test_sweep_p15_*` file reruns after each refactor commit; race probes rerun N times with the pass ratio recorded; finders write only their own probes and use temp stores, and `git status --short` is checked after each round.
- Not adopted: probes stay in `RUN/probes/` (the section brief places them there, overriding the final-audit CONTRACT's gitignored location). The CLAUDE.md finish steps (confidence-review, rewrite-tournament, `/sweep`, mx-architect pre-merge, `/code-review`, `/security-review`) are the coordinator's at PR time; each `pr-body-<kind>.md` names them under `Not verified:`.
- GitHub reuse search (CLAUDE.md) skipped: a sweep fixes existing code and creates no new feature; `gh search` porcelain is unavailable in this cloud session.

## Kinds

(filled in per kind)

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

Row-cap reading: the brief lists "40 register rows" under "ROUND, per kind"; this controller reads it as 40 rows per kind (quality used 36). If the coordinator reads it as a section total, quality alone used 36 of 40.

### Quality — Blocked (round cap)

- Stop state: **Blocked (round cap)**. Round 4 (the last allowed) still produced 4 new valid findings, so only the validated High and Medium rows were fixed and regressed, as the brief requires. No confirm round ran.
- Answer key: `features.csv` (66 features) and `tests.csv` (598 cases), built by mx-feature, checked by mx-precise (20 corrections) before commit 14a748f21; frozen since. Unmapped entry points: 0 (every CLI verb of `cli.main` in the owned files and all 7 HTTP routes map to a feature; none excluded).
- Rounds: 4 (lenses: R1 Execute, Inventory, Journeys, Hostile input; R2 Data and ordering, Operations, Test strength; R3 the R1 lenses; R4 the R2 lenses, each capped at 2 findings for the row budget). Agents: 14 mx-feature finders, 4 mx-precise validators, 1 mx-feature answer-key builder, 1 mx-precise answer-key check.
- Counts: finder findings returned 39; register rows 36 (Q-001..Q-036); valid 27; new valid per round 6 / 11 / 6 / 4; invalid 0; duplicate 3 (merged into rows); cross-section 2 (Q-001 docs, Q-007 P16); needs-decision 7 (Q-011, Q-021, Q-022, Q-023, Q-026, Q-027, Q-031).
- By severity (valid, open or fixed): Medium 2 (Q-002, Q-029, both fixed); Low 18; Info 7. High 0.
- Fixed: 2 (Q-002 f6fdd2f11, Q-029 bf7842c6c). Open (Low/Info, not fixed under the round cap): Q-003, Q-004, Q-005, Q-006, Q-008, Q-009, Q-010, Q-012, Q-013, Q-014..Q-020, Q-024, Q-025, Q-028, Q-030, Q-032, Q-033..Q-036.
- Regression after fixes (tree bf7842c6c): every probe rerun once: Q-002 and Q-029 probes exit 0; all 38 other quality probes still exit 1 (open rows); none exit 99. Own tests + `tests/test_sweep_p15_*` 249 passed (exit 0); importer tests 1303 passed (exit 0); `--checks code --base 930f567` 0 findings (exit 0); `--checks imports` 0 findings (exit 0). Kind diff (excluding RUN, locks): 118 lines (limit 800).
- Cross-section: Q-001 (README `## Signal` lists retired `users`, omits `import`; docs owner); Q-007 (`store.remove_source --with-stories` leaves `market_series.posted`; P16).
- Decisions for the owner:
  - Q-011: start-up and `signal ai pass` recovery expire a hold after 31 min (CALL_BOUND) though `docs/rulings/2026-11-25-signal-ai-pass.md` says "more than an hour" — amend the ruling to name the start-up rule, or move start-up expiry to STALE_AFTER.
  - Q-021: does spec ## 8's `""` (none / takes it off) apply to issuer aliases, or only `[]`?
  - Q-022: is a refused or failed logo fetch an "error" (exit 2) for `signal logos refresh`?
  - Q-023, Q-027: wording of `signal logos status` (state that logos are on; say a paused source's icon is not delivered); `tests/test_signal_logos.py:435-442` pins the current output.
  - Q-026: is an issuer's filing source a "matching rule" whose edit clears issuer-AI verdicts?
  - Q-031: should CLI ids and hours accept only ASCII digits?
- Ledger lines:
  - `Q-002 agent=mx-feature fix-rounds=1 gates-first-pass=y`
  - `Q-029 agent=mx-feature fix-rounds=1 gates-first-pass=n` (the fixer's first gate run flagged E501/I001/format in its own new lines; fixed before handing back)
- Evidence gaps: no real browser or Impeccable check (no fixed row changes a display; Q-029 changes only a stored failure note shown by the CLI); no live or paid call; races simulated in one process; permission behaviour not shown (root container).

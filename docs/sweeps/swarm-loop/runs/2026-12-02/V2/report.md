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

## Kind 1: quality — Blocked (round cap)

Answer key: `features.csv` (63 rows: 59 planned, 4 excluded) and `tests.csv` (535 rows), pinned at f822f1f4c, append-only
addition 20ad3cd74 after an mx-precise key review. Unmapped entry points: 0.
Rounds: 4 (cap). Lenses run: all 7. Round 4 still produced new valid findings, so the loop stopped at the cap.
Per the contract, only the validated High and Medium rows were fixed and regressed. No confirm round was run.

Counts (register rows V2-Q01..V2-Q36):
- valid (including decision rows): 29 — Medium 3 (V2-Q01, Q09, Q20), Low 14, Info 12; plus 1 cross-section (V2-Q02b). Decision rows: V2-Q02, Q04, Q05, Q21, Q22, Q27 (all Low).
- fixed: 3 (V2-Q01, V2-Q09, V2-Q20: all Medium).
- new valid per round (rounds.md counts exclude decision rows): r1 4 (1 + 3 decision), r2 10, r3 5 (3 + 2 decision), r4 10 (9 + 1 decision).
- invalid / not-a-defect: 7 (V2-Q03, V2-Q10, V2-Q14, V2-Q15, V2-Q17, V2-Q26, plus V2-Q03's residue).
- cross-section: 1 (V2-Q02b, `deploy_vii/contracts.py`). V2-Q36 (Medium, from the V2-Q20 adversary review) is pre-existing and mostly cross-section; it is deferred unvalidated.
- open (not fixed, Low/Info after the round cap): V2-Q06, Q07, Q08, Q11, Q12, Q13, Q16, Q18, Q19, Q23, Q24, Q25, Q28, Q29, Q30, Q31–Q35.
- decisions for the owner: V2-Q02, V2-Q04, V2-Q05, V2-Q21, V2-Q22, V2-Q27 (the register column says which choice each needs).

Regress after fixes (tree 24a7fbf45):

| Check | Exit |
| --- | --- |
| all 37 probes | the 15 fixed-row and unpinned probes exit 0; the 22 open, decision and not-a-defect probes exit 1, as expected |
| section tests + `tests/test_sweep_v2_*.py` (known failure deselected) | 0 (348 passed) |
| `quality_gate.py --checks code --base 930f567` | 0 (0 findings, 7 files, 231 lines) |
| `quality_gate.py --checks imports` | 0 |
| size `git diff --numstat 930f567...HEAD` (excluding RUN) | 195 lines (<= 800) |

Reviews: one mx-precise review for each fix, all PASS with Low findings only. The V2-Q20 fix is at the trust boundary (model text), so it also got an mx-adversary review: no High. Its Medium (V2-Q36) is pre-existing, so it was registered rather than reopened. No High or Medium reopened a fix.

Ledger lines:
- V2-Q01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y
- V2-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=n
- V2-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=n

Plain summary (quality): the owned engine code is mostly sound against its oracles. Three real Medium defects were fixed:
- a 2000–2011 ISO date was read as the next fiscal year;
- an out-of-range number in model JSON crashed the payload parser instead of being refused;
- a pro forma period's cash or facility balance stood in for a missing or later reported one.

Everything else is Low or Info. Six owner decisions are listed above.

## Kind 2: refactoring (start)

KIND_START = 4ba33b962 (code identical to 24a7fbf45). Before-measurements on the owned set:
- `node web/node_modules/jscpd/run-jscpd.js --threshold 3 --format python <owned>`: exit 0; 4 clones, 38 duplicated lines (0.34%), 237 tokens, 42 files, 11,117 lines.
- `uv run ruff check --config tools/ruff-gate.toml <owned> --statistics`: exit 1; 18 findings (10 PLC0414, 3 PLR0913, 2 ISC004, 1 PLR0912, 1 PLR0911, 1 I001).
- `uv run python tools/quality_gate.py --checks imports`: exit 0.

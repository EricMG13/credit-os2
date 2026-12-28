# Refactoring sweep contract · changed-update · design grill branch · 3 December 2026

Kind `refactoring`, scope `changed-update`. Step run: **discover** (register only; no repair). Launch is not authorized by this file: the
branch's confirmed High and Medium defects are repaired through the end-of-run fix path (R4 of the lead coordinator's plan), not by this
sweep. The 2 December contract (range `7ec20130b..0a5bc8ffc` on `main`) is superseded; it stays in git history and its register in
`runs/2026-12-02/`. Gate commands, protected assets and owner decisions are reused from the
[final audit sweep contract](../final-audit-sweep/CONTRACT.md) (`OD-1`–`OD-6`, §2, §3).

## Authority

`AGENTS.md`, `CLAUDE.md`, `~/.claude/CLAUDE.md` (§1, §3, §4, §7, §8; the `~/Documents/credit-os` amendments do not apply to this repo),
`docs/QUALITY-GATE.md`, `docs/rulings/*`, `docs/superpowers/design-grill/01`–`03`, `tests/test_repo_rules.py`, `.github/workflows/checks.yml`.
Merges on the owner's instruction only.

## Base and comparison

| Identity | Value |
|---|---|
| Start commit | `d8ed474b74fdb8fdc597011bb28ef0c386246cce` (`design/base`, pushed), tree `7892a058dd681d928c523faefda50c9f4e22f040` |
| Comparison base | `930f567249b07567f03f48ef0c69762736ffe98c` (`origin/main`, fetched 2026-12-03; tree `9dc6de5c2e5562c82c16a7e86057e821b0c0ec42`), the merge base |
| Why | The final PR merges `design/base` into `main`; range = 956 commits of the design-grill redo. |
| Dirty inputs | None tracked (`.claude/launch.json` untracked, not in scope) |
| Changed-file manifest | lead coordinator's `.superpowers/sdd/design-grill/lead/sweep/changed-files.txt` (gitignored), sha256 `ffcd736c761e94db…`, 279 non-test code and CSS files |

## Scope and ownership

- In: the manifest plus callers found by search. Defects come from the seven area reviews of R2 (`mx-precise`, read only, on `d8ed474b7`),
  whose probes are named in the register; structure from the measurements below.
- Out: Signal news (`OD-1`), predecessor repos, historical run dirs, `docs/sweeps/**` and `docs/audit/**`, lockfiles.

## Decisions and permissions

Spend none; no provider calls (`OD-3`); no new dependency or pin (`OD-5`); no behaviour change to figures, periods, units, missing versus
zero or provenance; no removal of routes or controls without the owner (`OD-4`). The final PR is exempt from the 800-line cap (owner, C-P4).

## Targets (measured at the start commit)

| Metric | Command | Base `930f56724` | Start `d8ed474b7` |
|---|---|---|---|
| Python complexity (C901, PLR0911/0912/0913/0915) on changed files | `uv run ruff check --config tools/ruff-gate.toml --select C901,PLR0911,PLR0912,PLR0913,PLR0915 <changed .py>` | n/a | 0 findings |
| Web duplication | `npm --prefix web run duplication` (jscpd, threshold 3) | 2.84 % (799 clones) | 2.97 % (924 clones), exit 0 |
| Source clones touching changed files | jscpd JSON, test pairs excluded | n/a | 18 pairs, 218 lines |
| Unused exports and files | `npm --prefix web run unused`; `npx --yes fallow@3.51.0 dead-code --root web` | n/a | 0, 0 |
| Whole-branch quality gate | `uv run python tools/quality_gate.py --base 930f56724` (and `--checks security`) | n/a | 0 findings (110 files, 27,190 lines), 0 |

## Stop conditions

Max 25 register rows. Discover only; no launch in this PR.

## State and evidence

| File | Path |
|---|---|
| Contract, goal | `docs/sweeps/refactoring/CONTRACT.md`, `goal.txt` |
| Register | `docs/sweeps/refactoring/runs/2026-12-03/register.md` |
| Probes, raw logs, R2 reports | coordinator scratchpad `r2/<area>/` and `.superpowers/sdd/design-grill/lead/` (gitignored) |

## Completion

Every row has a status; open rows are owned by the end-of-run fix path; deferred rows name their destination (the final PR's owner
list, or the next phase sweep). Ends with `Not verified:` in the register.

# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-03 — Swarm loop sweep: #339–#345 land through one merge of #345 (`claude/sweep-integration`)

- Scope: area PRs #339 owners, #340 delivery, #341 research, #342 signal, #343 devtools and #344 engine; #345 merges their fixed heads with 13 integration items and an 11-commit Low batch. Candidate `852c399f2`, base `origin/main` `86ac2e524`. Owner rulings: D93 (#339–#344 land through one merge of #345), D94 (the sweep coordinator writes this entry). The PR manager merges on the owner's word.
- Pre-merge `mx-architect` `adversarial-reviewer` (Opus 5.5 xhigh, Fable limit): #339–#343 PASS, Lows and Infos parked. #344 FAIL (H1, M2): V4-Q-04 removal cherry-picked as `da62425b2` (D77), V4-Q-01 `73da104f5`, V4-R-22 CP-4 screen reverted to main's `defd0d581` (owner D78); `mx-precise` PASS twice. #343 T1-Q01 `dev_ledger charge-held` exit (owner D79, `ce9bc0c0f`, `314d6556b`): `mx-adversary` round 1 one Medium, fixed; round 2 PASS. #345 one Medium (V4-Q-04): owner D80 keeps the removal; main's split-threshold misread is a separate follow-up (#347, recheck after this merge). `/code-review` on all seven PRs: no important finding. `/security-review`: none.
- Gates on `852c399f2`: quality gate code and imports exit 0; the 6 reviewer probes exit 0; 2,032 sweep, dev and CP-4 tests pass. PR manager: CI run 47117473252 green; browser tests 15 pass, 2 fail (GBP/CHF, the same on main, D86).
- Ledger #339 owners (48): `Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-12 agent=mx-feature fix-rounds=3 gates-first-pass=y`; `Q-16a agent=mx-feature fix-rounds=2 gates-first-pass=y`; `R-03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y`; `R-05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-10 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `O-01 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P03-R-001 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-006 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-009 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-018 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-003 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-004 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-005 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-012 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P03-R-011 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-017 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-016 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P03-R-019 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `Q17 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q18 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q19 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q21 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `Q33 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q02 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `Q22 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q23 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q24 agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; `Q02-residue agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F34 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F35 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `F37 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `G39 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `G40 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P05-Q19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P05-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P05-Q21 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P05-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-Q28 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `P05-R01 agent=mx-scaffold fix-rounds=2 gates-first-pass=y`; `P05-R02 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `P05-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P05-R04 agent=mx-feature fix-rounds=1 gates-first-pass=n`.
- Ledger #340 delivery (38): `P09-Q03 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y`; `P09-Q14 agent=mx-scaffold,mx-feature fix-rounds=2 gates-first-pass=y`; `P09-Q13 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=n`; `P09-Q15 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `P09-Q18 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `P09-R01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R03 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R04 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R05 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R07 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R08 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R09 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R11 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R16 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R21 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R22 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R06 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R17 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-R14 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-R15 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O02 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P09-O03 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `P09-O04 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-01 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-06 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-07 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-08 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-10 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-24 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q-25 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-30 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `R-05 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `O-02 agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- Ledger #341 research (24): `P13-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q05 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q06 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q07 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q08 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q10 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q11 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q12 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q14 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q23 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q24 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `P13-Q25 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R01 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R03 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R09 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R04 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R05 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R06 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R07 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R18 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R19 agent=mx-scaffold fix-rounds=0 gates-first-pass=n`; `P13-R17 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `P13-R11 agent=mx-feature fix-rounds=1 gates-first-pass=n`.
- Ledger #342 signal (18): `Q-002 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q-029 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `R-001 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-006 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-008 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `R-004 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-009 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-010 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `R-011 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q30 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `Q31 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q33 agent=mx-scaffold fix-rounds=2 gates-first-pass=n`; `Q35 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `Q37 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `Q39 agent=mx-feature fix-rounds=1 gates-first-pass=y`.
- Ledger #343 devtools (13): `T1-Q01 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q02 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q03 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q26 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q27 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `T1-Q28 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `T1-Q29 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `T1-Q30 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `T1-Q35 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q37 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q01 pre-merge agent=mx-feature fix-rounds=2 gates-first-pass=n`.
- Ledger #344 engine (57): `V2-Q01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-Q20 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `V2-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-R27 agent=mx-scaffold fix-rounds=1 gates-first-pass=n`; `V2-O01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-O02 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V2-O03 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V2-O08 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-O09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V2-O10 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-O11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V4-Q-01 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-Q-02 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-04 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-Q-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-12 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-15 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-17 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-18 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-19 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V4-Q-22 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-R-07 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-21 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-26 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V4-R-22 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-R-25 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-R-27 agent=mx-feature,mx-autonomous fix-rounds=3 gates-first-pass=y`; `V4-O-01 agent=mx-scaffold fix-rounds=1 gates-first-pass=y`; `V5-Q09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q10 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q11 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q12 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q13 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q14 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q17 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q18 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q19 agent=mx-feature,mx-scaffold fix-rounds=2 gates-first-pass=y`; `V5-Q20 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q21 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q22 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V5-R09 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R01 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V5-R02 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `V5-R03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R04 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-Q01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R07 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-R08 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O01 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O03 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V5-O04 agent=mx-feature fix-rounds=2 gates-first-pass=y`; `V5-O05 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `V4-Q-04 pre-merge agent=cherry-pick fix-rounds=0 gates-first-pass=y`; `V4-Q-01 pre-merge agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V4-R-22 pre-merge revert (D78) agent=mx-feature fix-rounds=0 gates-first-pass=y`.
- Ledger #345 integration (13): `V4-Q-04-out agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P04-Q04-Q05 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P09-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P10-R-11 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `P16-Q29 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `T1-Q38 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `T1-Q41 agent=mx-feature fix-rounds=1 gates-first-pass=y`; `T1-Q42 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V2-Q36 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `V2-R22 agent=mx-feature fix-rounds=1 gates-first-pass=n`; `V5-Q04 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `P04-Q29 agent=mx-feature fix-rounds=2 gates-first-pass=n`; `P04-Q27 agent=mx-feature fix-rounds=3 gates-first-pass=n`.
- Ledger Low batch (`35629eecc`..`ab9640816`): `LOW-1 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-3 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-4 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-5 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-6 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-7 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-8 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-9 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-10 agent=mx-feature fix-rounds=0 gates-first-pass=n`; `LOW-11 agent=mx-feature fix-rounds=0 gates-first-pass=y`; `LOW-12 agent=mx-feature fix-rounds=0 gates-first-pass=y`. LOW-2 skipped: folding cp8 `_invisible` and `_without_cf` into `screen_texts` would edit a P04 answer-key test.
- Pre-merge fixes after the PR manager's review (owner D98, D99, D100, D102), on `claude/sweep-integration`:
  - D98 V2-Q01 `dc3893809`: `FY2025/26 - 12M`, `FY2025/26 - 12 months`, `2025-26 / 52 weeks` and `FY2025/26 / 4Q` read 2026 again, as on main; `_TWO_YEARS` now refuses only a directly attached continuation. Test red then green; PR manager probe `fy_probe.py` 1 -> 0; `mx-precise` PASS (one Low parked). Ledger: `V2-Q01 pre-merge (D98) agent=mx-feature fix-rounds=1 gates-first-pass=y`.
  - D99 T1-Q01 `996897f57`: a provider cost reported after `charge-held` raises the booked cost and, for a settled or accepted attempt, its settled total (D100); a settlement at or below an owner charge is treated as settled and the gateway returns the response. Round 3 from an `mx-autonomous` root-cause plan; `mx-adversary` FAIL (M1: accepted attempts not raised); round 4 allowed by the owner (D102); scoped `mx-adversary` re-review PASS (two-thread race, all orderings converge, 5 mutants caught). PR manager probe `p1_charge_held_inflight_overrun.py` 1 -> 0; 283 tests in 22 T1/dev files pass; gate 0. Ledger: `T1-Q01 pre-merge (D99) agent=mx-autonomous,mx-feature fix-rounds=4 gates-first-pass=n`.
- Fix rounds: T1-Q01 reached 4 rounds in all (pre-merge D79 two, D99 two), a process breach the owner allowed (D102). No other line is above 3.
- Display fidelity on the candidate:
  - Candidate: `claude/sweep-integration` at `852c399f2` (holds #339–#344 heads 314d6556b, defd0d581 and the area PRs); base `origin/main` 86ac2e524.
  - Browser proof: `npm --prefix web run proof:connected` exit 0, Google Chrome and Microsoft Edge both pass
    (Northbridge synthetic run, all five views, Forecast run charts against their owning module and Evidence link;
    screenshots in `proof-artifacts/`). A first run lost Chrome to the 15 s service-start timeout; the re-run passed.
  - P10 R-05 and R-11 (carrying values): scratch copy of the retained TDG run (`final-workflow/runs/cpos-tdg-model-001`,
    read only; owner D87), CP-1 register cell `carrying 8,642` changed to `carrying 8,64,2`, forecast binding updated in the
    copy, `derived.debt_register` set to T4.18, delivery re-run at no cost (`python -m deploy_workflow.handoff_delivery`).
    Base copy: Model FY2024 senior secured debt 20,020 and leverage 4.80x; library `secured_debt` 20,020 (they agree).
    Broken copy: both Model cells a GAP, inspector "Missing — A required secured row has no carrying value"; library
    `secured_debt` None (no multiple drawn). Model page browsed at 1280 px in the in-app browser.
  - Impeccable critique (dual agent) of the Model gap state and the proof's Forecast and Evidence screenshots: 21/40.
    Detector: gap and base pages identical at 1280x800 and 1440x900 (36 and 45 findings, all pre-existing); report
    source scan clean. No regression attributable to the change. Pre-existing design findings (gap spelling, unstable
    G ids, reason does not name the row) are parked by the owner (2026-12-03).
  - Not verified in a browser: P09 Q13 and Q15, P10 Q-25 and Q-30 row triggers (the proof covers those pages only on
    ordinary inputs), P16 Q11 (Signal digest rail mark), V4-Q-15 (duplicate facility names), V2-Q09 (pro forma
    stand-in gap), V5 R04 ("-0" text); fast tests and probes are their evidence. The TDG library page itself (the run is a
    retained replay, which the library does not list).
- Parked for the post-phase batch: pre-merge Lows and Infos; D98 Low (`FY2025-26-12M`, `2025/26/4Q`, `FY2025/26-4Q` read 2025, as since the original V2-Q01 change); D99 Lows (`record_overrun` can raise a provider-settled row, unreachable from the gateway; an attempt reconciled before a late cost keeps its old reconciliation; a lower late cost is dropped without a record; the gateway's "reservation retained" warning is wrong for a charged request); no migration for ledgers that already hold a charged-then-overrun row; the Impeccable pre-existing findings (a defect gap drawn like a not-in-period gap, the reason does not name the row, four spellings of a missing value, unstable G ids, ungrouped Evidence lists); `charge-held` charges an in-flight request; an overrun reported after a charge is recorded but `settle` does not enforce it; the `q36r2_rule` compare C exits 1 by design after LOW-8; duplicate keys in the unmetered dispatch policy.
- Not verified: slow, live and Windows tests (weekly and CI); a gitleaks run on the integration branch (not recorded); the browser rows listed above.

## 2026-12-02 — PR manager follow-ups: no `--auto` merges; #327 closed (`claude/pr-manager-no-auto`)

- Scope: one bullet each in `.agents/skills/pr-manager/SKILL.md` and the PR-manager ruling (merge only after every check passes; never `gh pr merge --auto`, which merged #330 at once because the repo has `allow_auto_merge: false` and no required checks), one phrase in `test_pr_manager_role_is_wired`. #327 closed as a duplicate of merged #326. #330's CI finished after its merge: all checks passed except the connected-application build, still running when last read.
- Ledger: `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`. Review: one `mx-feature` PASS (`0H/0M/3L`, parked); coordinator D12 took the docs/config review path. Gates: `tests/test_repo_rules.py` 33 passed; quality gate 0 findings.
- Not verified: `--auto` behaviour re-run (inferred from settings and the #330 incident).

## 2026-12-02 — PR manager role, cross-client (`claude/pr-manager-agent-1d0531`)

- Scope: ruling `docs/rulings/2026-12-02-pr-manager.md` (owner D5–D8, D10; coordinator D9), skill `.agents/skills/pr-manager/SKILL.md`, command `.claude/commands/pr-manager.md`, 5-line `AGENTS.md` section (199/200 lines), `test_pr_manager_role_is_wired`. No runtime code.
- Plan: `mx-architect` ruling and plan; `mx-advisor` 3H/5M/5L, all ruled; scoped re-check 2M fixed. Clean-env pre-flight: `env -i PATH HOME TMPDIR` repo-rules 32 passed, `tsc --version` 0.
- Ledger: Task 1 `agent=mx-scaffold fix-rounds=0 gates-first-pass=n/a` (test red by design until Task 3; ruff 0); Task 2 `agent=mx-feature fix-rounds=3 gates-first-pass=n` (`mx-precise` 1M one-coordinator line → probe 0); Task 3 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`; Task 4 `agent=mx-scaffold fix-rounds=0 gates-first-pass=y` (`mx-feature` PASS, 2L parked).
- Gates: `tests/test_repo_rules.py` 33 passed; advisor drift check 0; `quality_gate.py --base origin/main` 0 findings.
- Finish: `confidence-review` 1 fixed (Task 1 flag); `rewrite-tournament` nothing to compare; `/sweep refactoring discover changed-update` no defects (S1–S3 structural). Pre-merge `mx-architect` (Fable 5.2) `adversarial-reviewer` FAIL (`2M/7L`: merge not bound to SHAs; clean env not covering gates) → Fix Round 2 (Task 2 `fix-rounds=2`) → scoped re-review PASS (`0H/0M/3L`) → Lows batched. `/code-review` (high) 3 important/5 nits (hooks load outside `env -i`; one-coordinator line lost; rule-file docs routed to `mx-adversary`) → Fix Round 3 via `mx-autonomous` plan + fresh `mx-feature` (skill 120→114 lines, points to ruling sections; test guards safety phrases); owner D11 kept PR-manager-only merges. `/security-review`, `mx-adversary` not required (no sensitive code).
- Not verified: Codex and Antigravity loading the skill by name; browser proof under `env -i`; `range-diff --remerge-diff` on a real conflict resolution; file-held logins under `HOME` stay reachable to proofs.

## 2026-12-02 — Free market sources: S0/F0, S2a, S3 (#319, #320, #322) and the BoE User-Agent fix (#328)

- Scope: spec revision 3 (`docs/superpowers/specs/2026-12-02-free-market-sources.md`), owner-approved 2026-12-02 ("approved"); rulings `docs/rulings/2026-12-02-free-market-sources.md` and `2026-12-02-ice-bofa-series-kept.md` (D-02, owner: "Approved - except do not remove ICE BofA"). F0 fixtures: NY Fed, ECB, BoE and GLEIF answers captured 2026-12-02, with hand-written contracts. Offline; no provider run; USD 0.
- S0/F0 (#319, docs/data): `mx-architect` on Opus xhigh (Fable limited) drafted; `mx-feature` docs review 1M (R-1 missing, fixed). CI fix `da55f1f83` (ruff I001 from the merged S3 branch).
- S2a-1 (#320, cloud session): agent=mx-feature fix-rounds=2 gates-first-pass=n.
- S3-1 (#322, then #329 merged `620e093b7`): agent=mx-feature fix-rounds=6 gates-first-pass=n (rounds 4–6 owner-approved beyond the 3-round limit, a process breach for the owner's record; round 3 via `mx-autonomous`, C1 root fix one carry per draft; reviews in #329). S3-2: agent=mx-feature fix-rounds=1 gates-first-pass=n. CI fix `520995e69` (knip unused export).
- BoE fix (#328): live `BOE:IUDSOIA` got HTTP 403 with `Python-urllib`; BoE now gets Signal's feed User-Agent, other hosts unchanged. TDD (2 tests fail on main for the cause); live after the fix BoE/FRED/ECB 200; `mx-precise` PASS (1L). agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Post-merge checks on main `c6f2566e9` (the checklists were not verified before merge): #319 fixture hashes, repo rules, links and attribution constants pass; #320 four Signal test files 281 passed, quality gate 0 findings, lint-imports 5 kept, notices equal the ruling's text, CLI round trip on a temp root, live ECB GETs return CSV; #322 three pytest files 180 passed, Evidence vitest 36 passed, the review sheet's SEC list excludes written records (`tests/test_run_start_public_origins.py:651`); `proof:connected` 2/2 (Chrome, Edge), browser-marked tests 17/17.
- Not verified: browser and Impeccable on the Evidence written-origin lines and the backdrop table at 1440 px (S2b acceptance); `tests/signal_reader_check.py` on ECB/BoE/ICE snapshots; the cloud sessions' pre-merge steps beyond their PR bodies; BoE's own confirmation of the 403 cause; weekly full suite.

## 2026-12-02 — Codex agent labels and drift check (#323, `chore/codex-agent-labels`, merged `b932e3d4f`)

- Scope: docs/config only (six `.codex/agents/mx-*.toml` descriptions, `CLAUDE.md`). Quality gate 0; `tests/test_repo_rules.py` 32 passed; new Codex drift check 0 on the PR head; CI green. One `mx-feature` review PASS. Ledger: `agent=mx-scaffold fix-rounds=0 gates-first-pass=y`. Not verified: no Codex session used these agent files; `~/.agents/RULES.md` is machine-local.

## 2026-12-02 — Decision Maker mod; `mx-*` agents get its tool (`claude/decision-maker-mod-849be3`)

- Scope: the repo change is the eight `.claude/agents/mx-*.md` tool lists (`mcp__decision-maker__LogDecision`), copied from `~/.claude/agents` (drift check exit 0). The mod itself lives outside the repo (`~/.claude/mods/decision-maker`, commit `666185c`).
- Mod gates: `claude plugin validate` 0, `tsc` 0, `claude plugin test` 70 pass / 0 fail; a fresh `claude -p` session listed `mcp__decision-maker__LogDecision`.
- Reviews & Ledger: `mx-precise` PASS (`2L`), `mx-adversary` FAIL (`3M`) → Fix Round 1 → Re-Review PASS; fresh `mx-architect` `adversarial-reviewer` FAIL (`2M`) → Fix Round 2 → Re-Review PASS. Ledger: `agent=mx-feature fix-rounds=2 gates-first-pass=y`.
- Not verified: cards, band and clicks in the desktop app; live auto-answer detection; same-millisecond ID race across sessions; subagent receipt of the prompt section; `confidence-review`, `rewrite-tournament` and the `/sweep` discover step did not run on the mod.

## 2026-12-02 — Refactoring sweep, changed-update since `7ec20130b` (`claude/sweep-prepare-30b072`)

Offline from main `0a5bc8ffc`; no provider ran; USD 0. Owner: "Run discover", then "Launch them" (R-02–R-08). Register: `docs/sweeps/refactoring/runs/2026-12-02/register.md`.

- T1 R-02 gate keeps a ruff finding whose range covers a changed line (I001 missed on #318): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T2 R-03/R-05/R-08 six gate findings, shared `_strip_comments`, dead `_first_failure`: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- T3 R-04 one `_live_binding` for both CP-OS entries (spend-cap binding): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T4 R-06/R-07 shared chart-gap tile and paragraph list in report leads: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T5 R-09 four import blocks the old gate could not see: agent=mx-scaffold fix-rounds=0 gates-first-pass=y. T6 review Lows (accept-path and gap-branch tests): agent=mx-feature fix-rounds=0 gates-first-pass=y. T7 /code-review fixes (R-10 meter `TypeError` now a refusal; gate exits 2 without `end_location`): agent=mx-feature fix-rounds=0 gates-first-pass=y. T8 second-review nits (non-str tool type; ruff row without `location`): agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Fidelity (R-06/R-07, presentation scope: CP-1A, CP-2D, CP-2G, CP-3C, CP-4 leads): 85 test renders byte-identical base vs candidate, every gap branch included; proof:connected Chrome and Edge at `d1508a92c`; Impeccable on the five module pages of one synthetic run, base and candidate builds: identical findings (7, all pre-existing). Gates: quality gate code/imports/security and the whole-range gate exit 0; 2,076 targeted pytest; Vitest 11,291 in 8 shards; lint, format, types, unused, Fallow 3.51.0, duplication, build, scripts, file gates, gitleaks exit 0. Pre-merge `mx-architect` (Fable 5.2, fallback review: skill not loadable) PASS.

Post-merge (#321, `eaf2c7734`): `mx-adversary` security and correctness review PASS, no High or Medium; no refusal or cap path loosened (63,908-body refusal differential, `_live_binding` AST-identical); two Lows parked for the end batch: a tool `type` that is not a string now gets a 403 where it crashed, which the PR body called unchanged, and the `!=` to `>` mutant at `cpos.py:1293` survives (no test of an executor cap below the run cap), contrary to the PR body's "every mutant killed". Checklist tests 211 passed on main `c6f2566e9`.

Not verified: weekly full pytest; Vitest coverage threshold (shards ran without coverage); a live provider run; ruff ranges for codes other than I001 under the real tool; GitNexus re-index (fails on invalid UTF-8). Owner items: R-01 (merge before CI), `run_comparison` live accept path untested at base.

## 2026-12-02 — Screens survive a Signal-store outage and a corrupt market store (`claude/owner-items-ef`)

Offline from main `0d7d1d869`; no provider ran; USD 0. The PR manager's ruling, following the owner's precedent for #317 ("Fix after #316", "Same"); the owner may override: a Signal-store outage and a corrupt market-store row must not halt the screens evaluator; each fix starts with a test that fails for the reported cause. Coordinator rulings OI-17–OI-22 and the /advisor rulings in the plan: a Signal outage also skips market screens (their issuer identities need Signal's links); any malformed part of a stored market read makes the whole read an outage, never a partial read (a dropped row could change a composite rating and invent a notification); a corrupt Signal alias list is a StoreError.

- T-E Signal-store outage: probe and inputs fail open with a stated fingerprint value; Signal-dependent screens skipped with a stated WARNING reason; corrupt alias list raises StoreError: agent=mx-feature fix-rounds=0 gates-first-pass=n (quality gate flagged format and imports first).
- T-F corrupt market store (`MarketStoreCorrupt`): a bad read time, rows, entry or options row is an outage, caught where the store errors are: agent=mx-feature fix-rounds=0 gates-first-pass=n (quality gate flagged TRY004 first).
- Review Lows (Library read outside the Signal guard, newsError copy test, E-K5 recovery assertions, tournament rewrite of probe, inputs docstring): agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Gates at `4ad9de134`: 291 targeted pytest passed, quality gate exit 0; 29 of the 30 new tests fail on main for their cause (the 30th fails on the branch before its fix). Task reviews (mx-precise) PASS; branch confidence review, rewrite tournament and sweep discover: no High/Medium (sweep rows SW-1, SW-2 to the next phase sweep). Pre-merge (mx-architect on opus at xhigh, Fable limited) at `4ad9de134`: PASS, 2 Low, 4 Info. Fidelity: Coverage in Playwright Chromium at 1440 and 1280 on a disposable two-issuer root with the stored read time set to "not a time": main answers `/connected/coverage` with 500 and "Coverage could not be loaded"; the candidate answers 200, draws "market data unavailable" and blanks the market columns; handoff figures unchanged. Owner items: the market refresh thread still ends on a corrupt options row and the Admin market page cannot repair it (OI-21); a missing `signal.db` on a hosted root still reads as "no Signal" (OI-22); Index rtg draws "NR" for every issuer while market data is unavailable (also on main); a locked Signal store can stretch one tick to about two minutes; deeply nested stored JSON (RecursionError) is not caught.

Not verified: a live server with a real locked or failing store over time (outages made on disposable stores); the evaluator's own thread (tests call `tick`); stores written by unmerged branches; 1024 wide; browsers other than Chromium.

## 2026-12-02 — #316 owner items: evaluator survives, one traceback per outage, Signal names, market outage (`claude/owner-items-316`)

Offline from main `f3512ed08`; no provider ran; USD 0. Owner (via the PR manager): fix #316's three owner items, then the market-store outage, in one PR; each fix starts with a test that fails for the reported cause. Coordinator rulings OI-1–OI-16 in the plan: the Signal fix makes the page read names the way the store does (no reply change); a failed pass keeps no fingerprint; one failure streak per screen; skip lines once per screen and reason, WARNING only for an unreadable market store.

- T-A evaluator logs and survives any error; one screen's failure no longer stops the others: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T-B one market and one news store traceback per failure streak, held on the desk: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T-C Signal page normalises issuer names as the Signal store does: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T-D screens keep running through a market-store outage; market screens skipped with a stated reason: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Branch fix round (no false recovery for an unevaluated screen; two tournament rewrites): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Skip-memory tests: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.

Gates: at `d6dff9ac7` lint, typecheck, unused, format, duplication, build, proof:connected and the quality gate exit 0; full Vitest 11,284 of 11,285 (one report-page test failed under load and passes alone; no web file of that page changed). At `bd100dea8` pytest 2,466 passed and the quality gate exit 0. Pre-merge (mx-architect on opus at xhigh, Fable limited) at `893be6d7e`: PASS. Fidelity: Signal in Playwright Chromium at 1440, 1280 and 1024 on a disposable store holding "Acme 2" linked and "Acme ２" unlinked: the linked name shows its Library card on five surfaces, the unlinked one none; main shows the defect on all five; no console errors. Log volume: one persistent market-store failure gives 2 tracebacks per outage against 121 an hour on main. Owner items: a Signal-store outage still halts every screen (mirror of T-D); a market store that breaks between the evaluator's read and its build delays one notification up to an hour (also on main).

Not verified: a live server with a real failing store (outages simulated); browsers other than Chromium; thread interleavings beyond the reviewers' probes.

## 2026-12-02 — Redo batch: post-merge Lows and Infos (`claude/redo-low-batch`)

Offline from main `4b1c2c2e7`, main `44fd6f19b` merged; no provider ran; USD 0. Owner: "Checkpoint done, start"; "Park C8.e.I2, keep D-10 as is". Coordinator rulings in the batch brief: C8.a, q03 and the header's wheel and programmatic-focus paths go to the owner; the empty Trend slot, A4.7, C8.c and C8.e.I4 are WONTFIX; the evaluator's unchanged-set skip was reverted (LOW-2: a transient market error lost the next notification); a Signal name whose Library links disagree stays unlinked (T1-1).

- U1 C8.b unreadable CP-1 period reason: agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- U2a two-period delta in compact periods (L5): agent=mx-scaffold fix-rounds=0 gates-first-pass=y.
- U2b screens evaluator: first baselines on unchanged inputs, ERROR clause, tests (C9.a/b/c/e): agent=mx-feature fix-rounds=0 gates-first-pass=n (quality gate flagged G201 and format first).
- U4 favicon, "Sep", ambiguous Signal names unlinked (D10.a/b, C9.d): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- U3a grid header clear of the top bar on the keyboard path (A2, I-2): agent=mx-feature fix-rounds=0 gates-first-pass=n (first attempt blocked on the programmatic-focus probe; ruled U3a-1).
- U3b Trend labels and titles, text card, edge shade, peers line, rail, placeholder contrast (A4.1–A4.4, A4.6, A4.9, D10.c): agent=mx-feature fix-rounds=1 gates-first-pass=y (title ellipsis, rail focus ring).
- Lows (U1 constant, U2b warning tests, U3a and U4 test gaps): agent=mx-feature fix-rounds=1 gates-first-pass=y (LOW-2 revert).
- T1 Library link when one key has no summary: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Branch fix (rail select clipped at 1024, Trend label halo): agent=mx-feature fix-rounds=1 gates-first-pass=y.

Gates at `a36c11529`: lint, typecheck, unused, format, duplication, build, full Vitest (731 files, 11,281 tests), proof:connected and the quality gate exit 0; pytest 177. Pre-merge (mx-architect on opus at xhigh, Fable limited) at `e1392214d`: PASS; pytest 286, Vitest 195, quality gate 0. Fidelity: Coverage in Playwright Chromium at 1440, 1280 and 1024 against base `4b1c2c2e7`: every batch expectation passes; the header stays clear on the forward keyboard walk (0 of 83 steps hidden, base 52–62); keep-green probes match base; Impeccable 33/40. Rail fix re-checked: no control overflows; focus ring whole. Owner items: log volume while a screen cannot be baselined (an ERROR traceback per 30 s tick); unlinked Signal names matching a linked one by name; evaluator thread ends on exceptions outside its list.

Not verified: Signal ambiguous-name links in a browser (the fixture has none); 1920 wide; browsers other than Chromium.

## 2026-12-01 — Workflow actions pinned to commit SHAs (`claude/jovial-lamarr-13c634`)

Config and test only; no provider ran; USD 0. Every `uses:` in `.github/workflows/*.yml` (15 lines in three files) now names the commit its major tag pointed to on 2026-12-01, with the exact release as a trailing comment (checkout v4.4.0, setup-uv v5.4.2, setup-node v4.4.0, upload-artifact v4.6.2, setup-python v5.6.0), because tags can be force-pushed (the March 2026 `trivy-action` compromise). `tests/test_repo_rules.py::test_workflow_actions_are_pinned_to_a_commit` failed first with 15 offenders, then passed; `tests/test_repo_rules.py` 32 passed and `quality_gate.py --checks code` exit 0. Review: `mx-feature` config review PASS (`H=0/M=0`; SHAs re-resolved with `gh api`). The security gates (bandit, pip-audit, npm audit) follow in a stacked PR.

- T1 SHA pins and repo-rules guard: agent=mx-scaffold fix-rounds=0 gates-first-pass=n (first `--checks code` run flagged `ruff format` on the new test).
- Not verified: Actions running the pinned SHAs (this PR's checks are the evidence); actions pinned transitively inside these actions; flow-style or quoted `uses:` values; that each version comment names the release of its SHA (checked by hand for these five, not by the rule).

## 2026-12-01 — Security gates: bandit, pip-audit, npm audit (`claude/security-gates-t2`, stacked on the SHA-pin PR)

Offline gate logic plus live advisory reads; no issuer provider ran; USD 0. `uv run python tools/quality_gate.py --checks security` (new; `all` still means `code` and `imports`) runs bandit 1.9.4 over the tracked Python of `src`, `react_frontend`, `apps` and `tools` with a scan floor and a committed count baseline (`tools/bandit-baseline.json`, findings and `nosec` may only fall), `pip-audit --strict` over the hashed `uv export` (markers stripped, floor against the export, packaged-runtime `PINS` checked against it) and `npm audit --omit=dev` against `web/package-lock.json`. At the gate's first commit it exits 1 with exactly the 7 `pypdf 6.21.2` CVEs (CVE-2026-119203 to -119209); the second commit bumps pypdf to 6.21.4 (both pins) and it exits 0. Decision record: `docs/rulings/2026-12-01-security-gates.md`. Over the 800-line cap (about 1,391 changed lines excluding `uv.lock`); the owner waived the cap for this PR (2026-12-02). `confidence-review` done (one Low parked: a malformed npm `dependencies` shape raises `AttributeError`, exit 1, fail closed); sweep discover done (6 rows, no new defect; register in the scratch folder); rewrite-tournament: skipped by the owner (2026-12-02, in chat).

- T2 gate, baseline, docs, pypdf bump: agent=mx-feature fix-rounds=4 gates-first-pass=n (round 1: whole-list argv answer key plus Lows; round 2: three Mediums from `mx-adversary` — npm floor counted the root project, a bandit plugin could drop a test silently, packaged-runtime pins unaudited; round 3, from an `mx-autonomous` plan: the round-2 npm floor equation wrongly failed optional and peer dependencies, and npm offline mode skipped the audit; round 4, owner-authorised in chat 2026-12-02 after the cap of three: a committed `.npmrc` with `package-lock=false` made npm audit skip the lockfile, fixed with `--package-lock=true`). Fix-rounds above 3 go to the owner; the owner authorised the fourth.
- Reviews: `mx-precise` spec FAIL (1M) then scoped re-review PASS; `mx-adversary` FAIL (3M) then scoped re-review FAIL (1 new M, the npm floor equation, plus npm offline mode) then fixed in round 3, whose scoped re-check passed N1 and P1 and found one more Medium (`package-lock=false`), fixed in round 4 (`c59bfd74d`, scoped re-review PASS); `/code-review` on the PR: 4 nits and 2 pre-existing items, none High or Medium; `mx-architect` pre-merge review (Opus xhigh, Fable limited) PASS, H=0/M=0, 4 Lows parked (bandit stderr on a SyntaxWarning, "may only fall" wording, `permissions:` block, ledger text).
- Not verified: the `security` job on GitHub Actions; live advisory results change over time; mutation testing of the gate code; Windows and Linux paths for `-P` and the bandit `--help` parse; the pip-audit floor compares with `uv export`, not `uv.lock`, and a stub registry that answers `{}` passes (both listed in docs/QUALITY-GATE.md).

## 2026-12-02 — CI fast tests as six shards (PR #314)

Fast tests run as six crc32(nodeid) shards plus the aggregate "fast tests and page logic" check: 5m20s, against 16–23 min before. 15605 tests = 15601 + 4 new shard tests, with none skipped, moved or deleted. Exposed and fixed a test-isolation leak in tests/test_react_coverage.py. The newest-run key now follows R15-10 (PR manager's ruling after an independent review found an earlier attempt key-fitted).

- ci-fast-tests shards (checks.yml, tests/conftest.py, tests/test_ci_shards.py, QUALITY-GATE.md): agent=mx-feature fix-rounds=1 gates-first-pass=n (inner-pytest re-sharding found in CI; fixed by popping the shard variables).
- test_react_coverage isolation and R15-10 key: agent=mx-feature fix-rounds=1 gates-first-pass=y.

## 2026-12-02 — Redo batch: dead Coverage data exports (`claude/batch-dead-exports`)

Offline on main `4b1c2c2e7`, then main `fabff669a` and `931c3c9ac` merged; no provider ran; USD 0. Part of the redo plan's post-merge Low/Info batch (owner, 2026-12-02: "Checkpoint done, start"), split into its own PR for the 800-line cap.

- L-f dead coverageData exports, `coverage/shared.ts`, and the Fallow guard re-pointed at `coverage/model.ts` (ruling L-f-1): agent=mx-scaffold fix-rounds=0 gates-first-pass=n (the unused-code check failed first on the orphaned `shared.ts`, ruled).
- Review: mx-precise PASS (no production importer of any deleted symbol; live-function assertions kept; Fallow 3.51.0 list and dead-code exit 0). Gates: unused, lint, typecheck, format, duplication, build, 6,510 connected Vitest, quality gate exit 0. Dead-code removal has no failing test; the probe and knip are its evidence.

## 2026-12-02 — Deferred #298 findings fixed on main (`claude/deferred-298-fixes`)

Owner: "fix earlier PRs". The lead coordinator's overlap ruling left the limitation Lead lines, the empty Refinancing grid, notes under charts, Overview tiles and Downside notation, and Overview FCF / debt to design-grill S1–S3. The owner left the net leverage label thinning to the redesign. `_PAST_RATING` was closed as no defect: `register_table` already strips `*` and backticks, and the rest of the difference is ruled (2026-12-01 three-state rule). Ruling: `docs/rulings/2026-12-01-forecast-grid-default-view.md`. Frozen helpers untouched.

- T1 Forecast grid opens on the calculated model when nothing was written; the pick is dropped on a case or run change: agent=mx-feature fix-rounds=1 gates-first-pass=y (mx-precise M1, stale pick on A→B→A; re-review PASS).
- T4 Calendar unplaced dates, funding-gap horizon and figure, rating as-of tooltip in §1.1/§1.2 notation (written 120.5 kept in the trace drawer, probe exit 0): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- #306 GBP currency-proof browser tests follow compact money and the redesign layout (CP-3C gap reason asserted in its trace drawer; bite checks fail as expected): agent=mx-feature fix-rounds=0 gates-first-pass=y. This line is owed from #306's merge (4b3f0e9f1).

## 2026-12-01 — Redo R16 Coverage page ledger (`claude/redo-r16-coverage-page`)

Synthetic and offline on R17 `5379378fc` (main merged); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26). Merge after R17. Fix rounds are counted per review stage; R16 had two stages of three rounds each, both third rounds run from an mx-autonomous root-cause plan (raised to the owner).

- R16a build and task-review stage (grid, panel, Scatter, Trend, computed marks, modal drawer below 1440): agent=mx-feature fix-rounds=3 gates-first-pass=n (unused exports failed first).
- R16b design critique and pre-merge stage (clipping, focus under the pinned column and header, 3Y DM market group over every matched instrument, viewport-bounded scroll box, scroll arithmetic in place of scroll padding): agent=mx-feature fix-rounds=3 gates-first-pass=n (lint failed first on new tests).
- R16c code-review fixes (owner, R16-45: panel stays open under filters, unreadable market time drawn as written, legend bands as the tint, Issuer column kept): agent=mx-feature fix-rounds=1 gates-first-pass=n (lint failed first on a new test). The sticky grid box was tried and reverted (the header probe still failed); it stays parked with R16-44. Scoped review PASS; real-browser filter-focus probe exits 0.
- R17 merges (cases j and k, main): agent=mx-scaffold and coordinator fix-rounds=0 gates-first-pass=y.
- Reviews: mx-precise per task, mx-adversary on computed figures, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge mx-architect on Opus (NOT PASS, fixed), Impeccable critique 25 → 28 → 29 → 33/40, final scoped re-review PASS with Lows parked (header can pass under the top bar when the page scrolls, R16-44).
- Browser (Chromium, disposable fixture copy with the M3 synthetic market file): 48 graded probes exit 0; unmodified check-render at 1440, 1280 and 1024, panel open and closed. Gates at the merged head: lint, types, unused, format, duplication, build, script tests, 6,522 connected Vitest, quality gate and offline `proof:connected` all exit 0. Full pytest and CI were not run at this head.

## 2026-12-01 — Redo R17 saved screens, notifications, Signal linking and News ledger (`claude/redo-r17-screens`)

Synthetic and offline on R15 `b26142f69` (main `c21970951`); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26). Merge after R15; `/coverage?issuer=` links land on the default issuer until R16 merges.

- R17a saved screens store, membership, evaluator and notifications: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- R17b News join, Signal issuer links, notification drawer, Library bridge: agent=mx-feature fix-rounds=1 gates-first-pass=not recorded.
- R15 integration and its Lows (News identity read inside the fail-open): agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Parity round (one shared membership case file run by pytest and the page, direction table by module): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Pre-merge fixes (only an Admin sets a Library link, a CIK conflict blocks name and ticker links, range units): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Design round (bell count, one issuers list, link choices with pathway and date, notification links, following a notification marks it read): agent=mx-feature fix-rounds=2 gates-first-pass=y.
- Main merge and one leading plus read as the same figure in screens (case k): agent=mx-feature fix-rounds=0 gates-first-pass=n (the quality gate first failed on the new test's format).
- Reviews: mx-precise per task, mx-adversary on per-account data and on the Admin-only link, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge `opus55-reviewer` (NOT PASS, fixed, security re-review PASS), Impeccable critique and re-critique, scoped reviews PASS after the design round and after the main merge.
- Browser (Chromium, disposable fixture copy): following a notification posts one read mark and the bell drops by one; Settings Library select text, Unlink focus and Open in Library checked. Gates at the head: quality gate, 145 targeted pytest, 1,400 Signal and shell Vitest, pinned Fallow pass. Full pytest, full Vitest and CI were not run at this head.

## 2026-12-01 — Redo R15 Coverage data service ledger (`claude/redo-r15-coverage-service`)

Synthetic and offline at `556b69196` (main `c21970951`); no issuer provider ran; USD 0. One PR for the slice although it is over the 800-line cap (owner, 2026-12-01: "One"). Reviews ran on Opus in place of Fable (owner, 2026-11-26).

- T1a period groups and typed-table reading: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T1b market reading, composite rating, nearest peers: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- T1c run-start rating source and the older CP-1C peer register form: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- T2 typed reply and exact decimal maths in TypeScript: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Seniority group, watch and market-error types: agent=mx-feature fix-rounds=0 gates-first-pass=y.
- Pre-merge fixes (CP-2 level direction by module, exact fit coefficients, StoreError fail-open): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Fallow duplicate export and format: agent=mx-scaffold fix-rounds=0 gates-first-pass=n.
- Main merge, `Lead:` lines kept out of drawn passages, one leading plus read as the same figure: agent=mx-feature fix-rounds=0 gates-first-pass=n (the quality gate first failed on the new test's line width).
- Reviews: mx-precise per task, mx-adversary on T1a, T1b and T2, branch-level confidence review, rewrite tournament and sweep discovery, pre-merge `opus55-reviewer` (NOT PASS, fixed, then PASS), scoped re-reviews PASS after the Fallow fix and after the main merge.
- Gates at `556b69196`: quality gate, 365 targeted pytest, 357 Coverage Vitest, web lint, types, format, Knip, duplication, build and pinned Fallow pass. Full pytest, full Vitest, browser checks (the page is R16) and CI were not run at this head.

## 2026-12-01 — CP-8 history stack ledger (PRs #300–#303, integrated on `claude/cp8-history-wiring`)

Owner (2026-12-01): merge #300–#303; size over cap approved; confidence-review, rewrite-tournament,
sweep, the separate /code-review and the Impeccable critique waived for this stack only. Integrated
with main c21970951 (merge commit; `.importlinter` keeps `owners.cpos_history` and
`owners.cpos_security_tables`). Rulings: `docs/rulings/2026-12-01-cp8-trajectory-lead-exemption.md`;
the frozen key `tests/test_cp8_history_launch_publish.py` had its inputs (not outcomes) updated to
main's format (diff against 28a851ef0 kept for the reviewer).

- S1 (PR #300): agent=mx-feature fix-rounds=2+root-cause gates-first-pass=y.
- S2 (PR #301): agent=mx-feature fix-rounds=2+root-cause+owner-extra gates-first-pass=n.
- U (PR #302): agent=mx-feature fix-rounds=0 gates-first-pass=n.
- S3 (PR #303): agent=mx-feature fix-rounds=1 gates-first-pass=n.
- Browser and Impeccable check (2026-12-01, `main` edde38199, no-cost synthetic runs on a patched throwaway launcher copy, desktop 1440x900, one issuer; owner asked for it after the waiver): the Changes page draws Run trajectory with 3 rows; the review sheet reads "Compared with 3 earlier runs"; no console error or failed request on the Changes page. Detector: 0 findings on 3 sources; 1 `side-tab` on the Contrary evidence tile (not this stack's). Design review 17/36 scored: 2 P1 (what moved is not stated; a measure with no value looks like an error), 3 P2 (run date read as a trend, orange limitation glyph repeated, the review-sheet row near-duplicates "Changes"), all parked for the end batch. Not verified: real issuer data, other viewports, screen reader, the overflow state live.
- Integration (main merge, `_WORDED_AMOUNT`, trajectory Lead rule): agent=mx-feature fix-rounds=2 gates-first-pass=n (Opus re-review: worded-figure regression and prompt/checker Lead conflict, then an unchecked Lead line; PASS at 7b8ad1bc9; Lows L1 section-keyed Lead exemption and L2 three-capital currency code parked for the end batch).

## 2026-12-01 — Redo batch 1 ledger (PR #298, lands #280–#297)

Owner: "Yes, land as one batch". Reviews ran on Opus (`opus55-reviewer`) in place of Fable (owner, 2026-11-26). Waived for this PR only (owner, 2026-12-01): confidence-review, rewrite-tournament, sweep discovery and /code-review. Builders of the original slices were OpenChamber sessions; the lines below are the review-fix tasks dispatched for this batch.

- R10 Fundamental credit review fixes (ranking, outlook horizons, credit effect): agent=mx-feature fix-rounds=1 gates-first-pass=n (hosted check then failed on a focus-test race, fixed by mx-feature).
- R08 Overview review fixes and lead-less prose ruling: agent=mx-feature fix-rounds=2 gates-first-pass=y.
- R07 CI failures and acceptance fixes (CP-2G ratios, signed headroom): agent=mx-feature fix-rounds=2 gates-first-pass=y.
- R06 `Lead:` lines kept out of the workbook and other readers: agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Batch integration and its gates (D-49 Records placement, connected proof, Fallow): agent=mx-feature fix-rounds=1 gates-first-pass=n.
- Area review fixes, notation (Downside distances, FY26E, yields, short snapshot, rates money): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Area review fixes, data (capital totals, repayments, gap severity, records): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Rating register status (three-state ruling, owner approved): agent=mx-feature, then mx-autonomous plan and mx-feature fix-rounds=3 gates-first-pass=n.
- Browser-check fixes (Debt maturing rows, lead-less module call open, map fit): agent=mx-feature fix-rounds=1 gates-first-pass=y.
- Browser checks: 354 views (Chrome, Edge; 1024/1280/1440) on the retained TransDigm (outdated) and synthetic Northbridge, and 168 views on a fresh no-cost proof run. Deferred for the later batch (owner, "Log them later"): see PR #298 "Deferred findings".

## 2026-12-01 — Redo batch 1 review fixes

- Synthetic and offline, on `claude/redo-batch-1` at `076c8df1a` (main `ac55f5e18`): merges of `bf4375c37` and `48b185deb`, with no textual conflict. USD 0; no issuer providers ran.
- Three fix sets: stated CP-2G Coverage net leverage and interest cover must equal the publisher's calculation of the same inputs; a tightest test headroom copy is accepted with or without a leading plus (a minus must match); R06 `Lead:` lines stay out of Forecast limitations, the assumption register text and Credit Snapshot prose and debt-basis notes.
- Combined proof handoffs: 83 `Lead:` lines, none left by the Python skip, the web paragraph reader or the Forecast limitations (one-off probes, not committed).
- Quality gate against `origin/main`, import contracts, repo rules, the targeted Python files (`slow` included, `live` and `browser` left out, known failures deselected; one retained-folder test skipped), web lint, types, format, Knip, build, file gates, pinned Fallow, 4,350 forecast and report Vitest tests and the connected proof in Chrome and Edge pass. The last three cover the open items in the integration entry below. Full pytest, full Vitest and CI were not run at this head.
- Redo batch 1 notation fixes, 7f6862ce1: fidelity by hand-derived unit tests and the synthetic connected proof (Chrome and Edge); CP-2E also on the retained TransDigm FY2024 handoffs (outdated evidence); no paid run.

## 2026-12-01 — Redo batch 1 review fixes (lost or wrong data)
- Business & governance: a twelve-month capital total is a stated gap when an event that is or may be in the window is not in it; repayments are not financing. Rating register (`docs/rulings/2026-12-01-unsettled-rating-status.md`, owner approved): a status starting with a past word is past (the pattern of the store's `_PAST_RATING`, unchanged); one naming a past action elsewhere stays in its agency column marked "Not read as current"; any other is current. Evidence gaps: a written severity that no rule names, or none, counts as Minor (spec 3.2(2)).
- Scope: offline jsdom with hand-written synthetic examples and the reviewer's probes. No retained issuer handoff, browser or Impeccable check.

## 2026-12-01 — Redo batch 1 integration

- `claude/redo-batch-1` merges the heads of the Redo branches for PRs #280–#297 on main `ac55f5e18` with merge commits. The web test (`leads/written.test.tsx`, "draws its own module's other charts") and knip (`OtherCharts` had no caller) failures first found on it are fixed in `8de7853a9` and `919f26c51`. At that point the connected browser proof did not pass (stale Downside assertions, which also fail in PR #284's own CI).
- Offline on the combined tree: the Python files touched by or covering the changed source passed in 12 chunks (markers `live`, `browser` and `slow` left out, known failures deselected). Full Vitest: 11,065 passed, 23 failed; 22 timed out under host load and their three files passed alone, leaving the `written.test.tsx` failure.
- 2026-12-01 lead-less prose ruling, 5f1ba54e4: fidelity checked with hand-written synthetic examples only (jsdom); no retained issuer handoff and no browser.

## 2026-12-01 — Redo R12 · Committee decision (#296)
- From the PR body; not re-run for this entry. Scope: candidate `ce0237260` on `5a984129d`. Lint, types, formatting, Knip and build exited 0. In Vitest `src/pages/connected/report` the only failures were two that also fail on the base.
- 12 offline views (Chrome and Edge, 1024, 1280 and 1440 px, TransDigm and Northbridge) had no page errors. Navigation order, trace dialogs opening Evidence lines 94, 174, 130 and 122, focus return and no overflow passed.
- Not verified: confidence-review, rewrite-tournament, an Impeccable or visual look and the full web suite. The combined M2 checkpoint and the owner's merge approval were pending.

## 2026-12-01 — Redo R12 · Short snapshot (#297)
- From the PR body; not re-run for this entry. Scope: candidate `a9a86e913` on `ce0237260`. Lint, types, formatting, Knip and build exited 0; Vitest `report/leads` passed 1,592 tests in 93 files. The `report` folder also had two failures present on `5a984129d`.
- 12 offline views (Chrome and Edge, 1024, 1280 and 1440 px, positive and missing synthetic fixtures) checked the 7 figures, 7 trace lines, table toggle, Change screen and gap state, with a hand-computed `+14.3% YoY` change. No retained issuer handoff is stated.
- Not verified: the fallback when `changeText` returns null, non-money change forms, confidence-review, rewrite-tournament and an Impeccable critique. The combined M2 checkpoint and the owner's merge approval were pending.

## 2026-12-01 — Redo R13 · Evidence
- N-109. Clean tested code `a28cb7de40e6dc7284e53c80de34d3c7cec2b65c` on `513601859e3b5bfa85bcd7e3f32aee5b8b8f7c32`. 341 targeted tests, build, types, scoped lint and formatting, Knip, and quality gate passed. Independent review verified separation of incomparable fiscal and calendar periods and the ordering of authored dates.
- Eighteen offline Chrome and Edge views checked retained TransDigm, saved synthetic Northbridge and separate typed R07 at 1024, 1280 and 1440 px. The 4.88x CP-1 trace opens line 379 with focus restored, typed gaps use their exact published rows, Audit starts closed, and all timeline markers clear labels by 12 px in the retained fixture. No viewport overflow.
- Impeccable detector and rendered review passed. Eight Kit captures exactly matched the retained reference. Confidence and rewrite review retained authored periods and counts. A legacy Records-navigation assertion also fails on the parent. No issuer providers ran. Recheck integrated M2 and obtain the owner’s merge approval.

## 2026-12-01 — Redo R12 · Evidence validation
- N-112. Initial runtime `4bdd178f35ce0e10250a6a01c75a7b94ec2c9a17` passed 205 focused tests. Reconciled runtime `b337855effe392f76fd033cd52d7dc7cd5b44c6f` on Market #293 `4e504de924bd8098f9e720177522c66f5df1ac09` passed 160 focused tests, production build and 12 offline Chrome and Edge views at 1024, 1280 and 1440 px.
- TransDigm kept 1/1/1, the blocked decision and its exact CP-5 line 155, three open exceptions, four preserved dispositions and CP5-001's original action. Northbridge kept the unavailable clearance, exact gap and traced 0/0/1. A mixed duplicate remains uncertainty. Remediation overflow went from 61 px to zero at 1024 in both browsers.
- Sol re-review, Impeccable detector and rendered review passed. All eight Kit captures matched on repeat. The first run had 8- and 44-pixel differences in two Edge captures. The supplemental audit flags complexity and one styling finding for pre-merge disposition. No issuer providers ran. Combined M2 and owner merge approval remain pending.

## 2026-12-01 — Redo R12 · Market-implied risk
- N-108. Clean tested code `100121127155a3e9449451be9a5e8f4bf85e3510` on `d0d9a55b83bfcc8d61f80f97138a1c56ec406d2c`. Target `58c4212b4f41ba864380b59fb8323da2f5953728` adds only the Security verification record. 175 targeted tests, build, types, scoped lint and formatting, Knip, quality gate, and scoped Sol review passed.
- Twelve offline Chrome and Edge views checked TransDigm and separate typed synthetic R07 at 1024, 1280 and 1440 px. The 7.0100% and 8.9000% quotes kept exact trace values. The EUR bid and unsupported estimates kept their written gaps. Regressions cover conflicting pricing versus citation-only variation. Default text used 92.6–95.4% of the available row width with no overflow.
- Impeccable detector and rendered review passed. Eight Kit captures exactly matched the retained reference. Confidence and rewrite review kept the specific quote qualifiers, original table and trace. No issuer providers ran. Recheck on the reconciled M2 candidate and obtain the owner’s merge approval.

## 2026-12-01 — Redo R11 Forward credit model

- N-72 verified `1cdd53745` on `60d311e9b` with 601 focused tests, a production build, and 60 Chrome and Edge checks at 1024, 1280 and 1440 px. Coverage includes both declared reports, synthetic saved and written outputs, and standalone Forecast regression.
- Verified saved-output ownership, exact written figures and zero, cash years and scenarios, stress thresholds, trace focus and the 1024 px grid. Impeccable review found no new issue. Eight Kit captures matched the approved baseline. USD 0.

## 2026-12-01 — Redo R11 Forecast and Downside

- Redo N-64 through N-70 record the case control, assumptions, lender grid, written forecast, cash waterfall, stress thresholds and Downside layout. Reference `52d599558` on `c3fb7f669` passed 511 tests and 12 paired Chrome and Edge checks. Its 12 broader test failures reproduced on the base. Eight Kit captures match. USD 0.
- Forecast keeps written and calculated figures on their own bases. Downside and What breaks share compatible thresholds. The combined M2 owner review remains pending.

## 2026-12-01 — Redo R10 Fundamental credit

- Fixed ranked findings, transmission and outlook slots from tested `370d6e6ed` on `19c34c417`. The retained TransDigm and synthetic Northbridge reports passed source, keyboard and layout checks in Chrome and Edge. The eight captures match the approved Kit. Redo N-63. USD 0.

## 2026-12-01 — Redo R10

- N-76 verified Business & governance revenue mix at `5055770ce` on `b9698b811`. 96 tests and 12 offline Chrome and Edge checks covered reconciled segments, estimated end markets, YoY, written gaps and source focus. Eight Kit captures matched. USD 0. Corporate structure, capital allocation and operating-model work remains open.
- N-77 verified Capital allocation at `712e36a4f` on `d2df20412`. 100 tests and 12 offline browser checks covered the 24-month axis, exact LTM source totals, missing values, October events beyond the September cutoff, and narrow-card layout. Eight Kit captures matched. USD 0.
- N-78 verified the fixed Business & governance layout at `a30a1b8ec` on `9171b4faf`. 193 targeted tests and 12 offline Chrome and Edge views covered debt attribution, both credit lanes and exact source rows, revenue and capital regressions, gaps, focus restoration and layout. All eight Kit captures matched the reuse baseline. USD 0. Recheck the reconciled candidate before merge.
- N-79 verified the Research questions template at `d0b292ed0` on `9272b9cfd`. 191 focused tests and 14 offline Chrome and Edge views covered the retained synthesis, catalyst gaps and dates, exact traces, and a labelled synthetic answer join. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the reconciled PR target.
- N-80 verified the fixed Liquidity layout at `788e270be` on `f0eeb02a6`. 213 focused tests and 26 offline Chrome and Edge views checked exact bridge amounts, non-overlapping axis labels, written runway limits, typed zero versus gap, dates, sources, and Research regressions. Eight Kit captures matched. USD 0. Recheck the reconciled PR candidate before merge.
- N-81 verified Rates, FX & hedging at `affe0dd2d` on `aa2a0090e`. 245 focused tests and 12 offline Chrome and Edge views checked rounded figures and exact traces, comparable shocks, zero versus gap, FX geography versus currency exposure, and hedge terms and dates. Eight Kit captures matched. USD 0. Target reconciliation remains pending.
- N-82 verified Ratings & triggers at `62770e778` on `dd2cd4659`. 279 focused tests and 12 offline Chrome and Edge views checked agency columns, facility-only and historical ratings, shared-unit ladders, missing triggers, stated notches, dates and exact source rows. Eight Kit captures matched. USD 0. Target reconciliation remains pending.
- N-84 verified Source readiness at `129f6df3f` on `42d06691a`. 1,631 focused tests and 12 offline Chrome and Edge views checked the fixed slots, historical overall and area scopes, conditional and inapplicable states, exact conflict and date traces, keyboard focus and missing values. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate before merge.
- N-86 verified Legal & covenants at `c4fc76305` on `217da92a0`. 1,632 focused tests and 18 offline Chrome and Edge views checked the single x scale, independent reported and tested ratios, typed and older basket amounts and gaps, exact sources, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-88 verified Refinancing & LME at `51e35789d` on `86c89cfc6`. 1,633 focused tests and 18 offline Chrome and Edge views checked original maturity and committed-resource amounts, gaps and grouped periods, explicit typed path coordinates, legacy direction, exact traces, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-90 verified Recovery & fulcrum at `bf3856b23` on `71877d122`. 1,643 focused tests and 12 offline Chrome and Edge views checked exact class allocations, the scenario-bound fulcrum, zero and gaps, raw rows and focus, gated TransDigm, fixed slots and no viewport overflow. Eight Kit captures matched the reuse baseline. USD 0. Recheck on the integrated M2 candidate.
- N-101 verified Security selection at `d0d9a55b8` on `513601859`. 1,643 focused tests and 18 offline Chrome and Edge views covered bound reference instruments, signed deltas and scatter, split legacy fields, exact traces, fixed slots and no overflow. On Kit repeat seven captures matched exactly and the Edge 1024 flow differed by 44 pixels. The unchanged base also varied on repeat. Integrated M2 recheck remains pending.

## 2026-12-01 — Redo R07 typed handoffs

- Sources from tested `2f2e14152` on `5ade4134f`, integrated with the R06 candidate.
- Retained and synthetic browser proof covers published forecast rows, legal and credit registers, typed gaps, case identity and exact source traces. The Redo run records the scoped proof and the two browser walkthroughs at N-46 and N-47. USD 0.

## 2026-12-01 — Authored leads in ordinary report paragraphs

- PR #277 head `22dd09c5f` on base `6e3d952d7`, fixed code `b13038a8e`. 85 focused tests passed with a clean typecheck. Chrome and Edge on the exact build showed both the authored 5.0x lead and body in Records at 1024, 1280 and 1440 px.
- Both browsers also passed the existing typed and retained disclosure, Evidence-link and focus checks at those widths. The rendered review confirmed the authored claim reads before its body, with the single trace control beside it.

## 2026-12-01 — WPC-01 Bloomberg status and Windows PDF bounds

- Tested against GitHub main `91e52d37a4075a8802e0e20a4bfa3bd7b67639a0`, with candidate source SHA-256
  `4415347e8305358f64696197a75b9dece180c93050673503201552f064984bd9`. Active workspace files match the candidate.
- Bound the Coverage check to the launch configuration. macOS Chrome 158 and Edge 158 passed all four status scenarios,
  empty-root access, constant figures, no command execution or external request, and keyboard focus after the response.
  Both also passed the full synthetic connected proof. Evidence is in the local WPC-01 run directory.
- 198 Python and 46 frontend tests passed. Build, changed-file ESLint, formatting, import and quality gates passed.
  Windows-targeted mypy passed. The two native Windows kernel cases skipped on macOS. No live provider or Bloomberg ran.
- Confidence review fixed fresh-root access and keyboard focus, and checked denial before parsing and status/data separation.
  Rewrite review retained kernel job enforcement over sampling and a GET status endpoint over using run context or invoking the runner.
- The owner waived Impeccable. Windows service-account and licensed refresh evidence are pending the work-PC instructions.
- PR integration rechecked on main `68443530b02868565e05f7e929f5ec2c20e0df59`, candidate source SHA-256
  `ec58e64a7e300cebd97a46ab8bee9ae4f0e11291567c0ade481cf03682709d99`. The fix files were carried byte for byte.
  Quality, import and Win32 type checks, focused lint and formatting, and Fallow passed. 256 Python and 87 frontend
  tests passed, with two expected Windows skips. macOS Chrome and Edge each passed all four Bloomberg states
  and the synthetic intake-to-published-report workflow on the integrated build.
  The separately checksummed source handoff records the earlier tested base and remains local.

## 2026-12-01 — Fallow scans Coverage and checks report links

- Base `91e52d37a4075a8802e0e20a4bfa3bd7b67639a0`, confirmed twice against GitHub main. Tested implementation diff blob `128cb38831181a2d0e880dcebd3355794e953ef3`, browser source SHA-256 `8a161b093fe0e8151d5a19703299b0a26881c3df5e2d2226c0ec868342cc4adf`.
- Fallow 3.51.0 listed all 52 tracked Coverage TypeScript files and CI dead-code passed with zero findings. Removing the override yielded zero of 52 and failed the file-list guard. A separate probe confirmed that genuinely unused type and value exports still fail. The expanded, unfiltered comparison went from one duplicate export to zero, with 19 clone groups in each. The changed audit inherited its complexity and clone findings and warned about the `jscpd` exception, verified against its direct CI invocation.
- Quality gate and five Python import contracts passed. Web build, scoped ESLint, Prettier, knip, jscpd (2.89%) and 293 targeted Vitest tests passed. Confidence review checked imports and cycles, missing Coverage paths, the exception's scope and URL encoding with independently specified empty, ordinary and reserved-character folders.
- Offline Chrome and Edge proof followed a Coverage matrix link to the published Financial foundation page and checked the candidate bundle manifest (2/2, `run-JQa4QK`). Owner skipped Impeccable.

## 2026-11-30 — Signal issuer-match check (offline)

- Base `06802c658`; tested code `2ec7a68ef`. 567 targeted Python tests with the React
  snapshot reader enabled; 117 targeted Vitest tests; build and changed-code gate passed.
- Chrome 158 at 1024, 1280 and 1440 px: synthetic Copilot-shaped replies kept the issuer
  link, marked only doubtful matches, and showed 2 of 5 checked in Settings. Impeccable
  in-session assessment: the restrained text badge is distinct from the link, the count
  sits with issuer metadata, and neither view overflowed. Independent review is pending.
- Not verified: live Copilot quality or billing, rollout, and the separate reader/screening trials.

## 2026-11-30 — SEC filings fetched at run start (Phases A and B)

- Scope: base `origin/main` `98050ac99` (rebased from `aac499bc2`; one conflict, the imports and a neighbouring test in `EvidenceSources`, where main added a truncated, copyable SHA-256: both kept, and the fetched file's SHA-256 now uses the same control); ruling `docs/rulings/2026-11-30-public-filings-at-run-start.md`, spec `docs/superpowers/specs/2026-11-30-public-filings-at-run-start.md`. Delivered as nine stacked branches, each at most 800 changed lines without `tests/fixtures` and each passing its own gates: `feat/sec-filings-1-ruling` (181), `-2-search` (779), `-3-filings` (654, debt marks folded in from B1), `-4-fetch` (649), `-5-origins` (394), `-6-web-model` (539), `-7-web-hook` (513), `-8-web-panel` (778), `-9-web-start` (with this entry). The last one's tree is the reviewed tree (`feat/public-source-fetch` at `ef079b106`) on this base, plus a corrected module docstring, the panel's test harness moved to `publicFilingsTesting.tsx` with six of its twelve tests moved to `PublicFilings.state.test.tsx` (bodies unchanged) and that SHA-256 control. Offline only: no SEC request and no provider call was made.
- Built: `run_start.public_sources` (search, filings by the as-of date with the ruled default selection, a filing's documents with EX-99.1 releases and EX-4/EX-10 debt exhibits, one document fetched through `submissions.add_file`), its routes, the live-only desk in `react_frontend`, `signal.fetch.fetch_document` taking a declared contact, `public_origin` records kept at Submit, copied on resume and carry, and drawn on Evidence; the Documents-step panel, the review's "Fetched from the SEC" list, and the Legal & covenants fix naming the panel.
- Answer keys: retained Caesars Entertainment SEC responses from `EricMG13/SECData@30f8f968` (`tests/fixtures/sec-edgar/README.md`); the 10-K index with EX-4/EX-10 rows is derived from a retained page. Default selections as of 2026-11-30, 2026-03-11 and 2026-02-16, later-filing counts, stored names and origins are written by hand.
- Review: three independent reviews (security, web task, whole-branch adversarial) found no High and ten Medium findings, all fixed with a causal test first and re-reviewed as fixed: an origin attached to an uploaded `.jsonl` alias (now only the launcher's pinned name, with the fetched hash checked); quadratic index-page parsing (now `html.parser`, linear by the reviewer's probe); a summary allowed with a filing filed after the as-of date (now refused, rule 5); Evidence without the fetched file's SHA-256; an older 10-K anchoring the default selection when the latest one's document was not a plain name (rule 6); route-level summary, Submit, carry and resume untested (now tested, five reviewer mutations each fail a test); fetched files lost from the page's list or from Continue after an upload was removed, an Add that did not run reported as done, a lost draft (in a step or at Submit) not saying to add the filings again, an old as-of listing still offered, and a listing left stuck. Lows fixed: three SEC requests at once per desk, a 64 MB cache, exact document addresses, item codes, one match per registrant, a locked Signal store said, focus and names on the panel's controls. `rewrite-tournament` (roles run in turn, inline) on `_IndexTable` with `_index_rows` and on `evidence.fetched_origins`: the incumbents hold (each branch is load-bearing: nested tables, the first documents table only, orphan cells; the speed and memory rewrites gain nothing measurable under the 2 MB index cap).
- Gates on the last branch: `tools/quality_gate.py` 0 findings (16 files, 2,922 lines in scope); `lint-imports` 5 kept; pytest 1,882 passed across 31 affected suites (the SEC tests are split into lookups, fetch, desk and origins modules, 63 tests); web `lint`, `format:check`, `typecheck`, `unused`, `duplication` (2.89%), `test:scripts` (84/84), `test:file:gates`, full Vitest (711 files, 10,788 tests), `build`, `proof:connected` (Chrome 158.0.8127.88 and Edge 158.0.4370.45, 2/2); gitleaks 8.30.1 over the tracked files and the nine commits, no leaks (a test's filing-number and document-name pairs had matched the generic key rule through "accession"; the names are now constants). Each earlier branch: the backend ones `tools/quality_gate.py` 0 findings, `lint-imports` 5 kept and their affected suites (447, 513, 846 and 1,882 passed); the web ones `typecheck`, `lint`, `format:check`, `unused`, `duplication` and the Start and report folders' Vitest (4,104, 4,108 and 4,114 passed).
- Browser on the last branch (Playwright in Chrome 158 at 1280 × 900, live application with its SEC desk wired to a fake SEC serving the fixtures; journey scripts outside the repository): Enter in the search found CZR without sending the step; as of 2026-03-11 the 10-K of 2026-02-17 was the only suggestion, ticked; its documents marked EX-4.1 and EX-10.1 as debt documents; Add said "2 documents added." with focus and listed both stored names; an upload added and removed left both and Continue enabled; an as-of date of 2026-02-16 named both as filed after it; Change issuer cleared the result line; the review listed both under "Fetched from the SEC". Evidence (read-only preview of a fixture run with a kept origin): the Sources row showed SEC EDGAR, the filing, its date, the fetch time, the fetched file's SHA-256 (computed independently, with its Copy control) and the SEC link. No console errors beyond Chrome's own `/favicon.ico` request. Impeccable (the Start run surface brief and the cognitive-load checklist on those states): the panel's Add is secondary so Continue stays the step's one primary action, and the fetched file's SHA-256 takes the row's own truncated, copyable form; no other item failed. Live SEC, a second pass (2026-11-30, owner-requested, real www.sec.gov and data.sec.gov, the contact from `DEPLOY_WORKFLOW_SEC_USER_AGENT` in a throwaway store, no model call): `search`, `filings_of`, `documents` and `fetch_into` on Caesars (CIK 0001590895) returned the 2026-10-27 10-Q and results 8-K first, the 10-K of 2026-02-17 with 16 documents, and stored the EX-99.1 release and EX-4.1 under bare names with matching origin hashes; steps ran 0.9 to 1.2 s apart; the launcher read the release as an earnings release and EX-4.1 and EX-10.28 as unrecognised. The same flow in Chrome on the live app (search, list, EX-4.1 ticked, Add 8 selections) said "8 documents added." with no console errors. Finding: EX-10.28 is a put-call right agreement, so the badge now says "Agreement exhibit", not "Debt document". Not exercised live: a real credit agreement exhibit, and Evidence drawing a real origin.
- Not verified: the SEC's real response headers; how the launcher's `guess_kind` reads a real credit agreement or indenture fetched as an exhibit (the live test fetched a description of securities and a put-call agreement, both unrecognised, correctly); the summary refusal driven from the browser (route-tested only); Windows file names; the trace drawer (no origin drawn there). Open Lows: the three-request limit is shared by every analyst on the desk; a 404 for a missing earlier run resets the draft without saying to add the filings again; Evidence's HTML branch relies on the launcher refusing an upload named like a converted filing.

## 2026-11-30 — Final audit sweep

- Base `7ec20130b432394e216e0f86f97cf44c09cf5da9` and tested code `a1faf4d3eb329bdc8779ea091fbca284f4def185` on `codex/final-audit-sweep-2026-11-30`. The final code tree equals the Stage 2 seal. Four selected refactoring rows closed. The Coverage trial was reverted because protected matched latency could not be verified.
- Offline gates passed with 14,422 Python tests across bounded shards and one historical skip, 10,636 Vitest tests across 696 files and 98.42% merged line coverage, 84 Node script tests, five import contracts, zero changed-code findings and both Gitleaks scans clean.
- Presentation fidelity covered synthetic Forecast Path, Cash and Breaks at 1024 × 900 and 1440 × 900. The candidate preserved width floors, fractional rounding, fallback and positive-width retention. The FY2026E table showed 1.23x, 1.80x and 500. Independent Impeccable review checked chart/table switching and the source drawer. The paired detector replay found identical results on distinct clean served builds. Chrome and Edge passed the offline connected journey, with zero non-loopback page requests.
- Independent whole-branch review was CLEAN (H0/M0/L0). Private browser artifacts are `run-cY9IFx` and `run-h9ln2t`. [Sweep evidence and limits](docs/sweeps/final-audit-sweep/runs/2026-11-30/report.md).

## 2026-11-30 — Integration of four Gemini worktrees

- Approved base `7ec20130b432394e216e0f86f97cf44c09cf5da9`, tested implementation
  `8b362a89c14c3bb578ada413b3fae4e9219a8622`, tree `5368afde438e8a1e8042e76d0942bd87166396a1`.
  Reviewed initial tips were Clean-sheet `ab58847ea`, Library refinement `015049f4d`, Tier-1 scope
  `ac6d023ae` and CP-3/CP-3D `4f3a74d41`. Independent review matched the integrated files to
  their reviewed contributing tips and confirmed the expected changed paths.
- Clean-sheet preserves current account controls and offline Signal behavior. Focused synthetic
  checks cover report navigation and trace, charts and narrow-width geometry, and the Portfolio
  join. Independent review reproduced an incompatible percentage and ambiguous period accepted
  as leverage. The repair excludes these figures, retains true zero, and shows the selected
  period. Library refinement retains Compact and document scroll. Separate synthetic fidelity
  checks preserved FY2029, EUR 1,250.75m, the caveat and exact source locator, and left zero and
  negative leverage movement neutral. V-06 passed 289 frontend and 35 Python checks.
- Tier-1 synthetic checks cover 15 scoped modules, CP-L10's credit-screening scope, routing
  exclusions and blocked modules. A suffixed ID and a nested heading inside a fenced example
  falsely satisfied register presence during review. The repaired matcher rejected both.
  All 160 method hashes matched. The scheduler published the retained synthetic CP-DR response
  byte for byte with TDR.1 and TDR.3.
- CP-3D synthetic examples checked labelled mid, the selected benchmark, distinct spread
  measures, break-even inputs and unavailable yields. An unavailable selected Bund leaves the
  rates unchecked while the agreed T3E.2 UST spread still reads +200 bps. CP-3 verification
  rejected a false fulcrum shift and a stated EV of 60 against 600. It preserves `600m EUR`
  as distinct from USD 600m and checks the amount and direction independently. At USD 450m EV,
  the waterfall pays USD 20m costs, USD 300m to Term Loan B, USD 130m to Senior Notes and
  zero to equity. Synthetic Evidence records preserved the stated units and response hashes.
- The integrated offline checks passed 482 Python and 330 frontend tests, the changed-code
  gate with zero findings, static and connected production builds, Fallow with zero findings,
  and a history scan with zero leaks. The wayfinding suite passed all 11 cases when rerun
  separately after one parallel timeout. Confidence review, comparison of repair designs and
  native independent retests are recorded in the shared development run. Requested route
  was Codex Astra medium. Resolved route was independently unavailable. Paid provider calls
  were zero.
- The managed runtime denied the local listener. GitHub Actions tested the exact integrated
  tree on pull request #228 against the approved base. Run `46400879290` passed the full hosted
  checks, including the connected workflow in Chrome 158.0.8127.36 and Edge 158.0.4370.33.
  Both runs passed 10,701 web tests.
- Focused run `46402431822` served clean tree `8dc689b5a73ee0cda0a214baa9a0c74d07887816`
  on merge test commit `1dbaeb9f3f7a83110743145714387dbefc59dc84`. Its four additional
  files contain only synthetic browser proof code. Both browsers passed at 1280px and 390px
  for Calendar, CP-1, Forecast and Portfolio charts. The proof also checked the RV Book,
  the FY2027 source trace, a Library–Signal–issuer report round trip and disabled sign-in.
  Synthetic CP-3 and CP-3D records retained 65% Senior Notes recovery at USD 450m EV and a
  6.00% yield with +200 bps to the selected benchmark. No external requests reached the app.
- Independent rendered review found that a 0.04% Portfolio weight displayed as 0.0% and
  that adjacent longer labels could overlap. The repair keeps true zero distinct
  and sizes each slot for the longest label. The revised Clean-sheet tip is `89f17a79a`
  and the replayed Library tip is `550cd8e82`. Both browsers passed focused run `46407768616`
  on clean merge-test `32cab90fc1004e45e21e156ed7612c69ca19358e`, tree `de5498d9a5364a68949eafd27a6b64f7a99560ac`.
  Both 1280px and 390px captures record 7.27px clearance between adjacent 0.012345% labels.
  The chart scrolls in its frame. The document retains the viewport width.
- Independent reviewers used candidate-bound rendered captures. Browser job `141810439889`
  retained archive `15373387195` and file digests. The hosted case was synthetic.
  Impeccable reported zero findings across 16 rendered chart fragments. The review used
  captured markup and screenshots. Local permission rules prevented a live detector overlay.
  Owner merge approval is pending.

## 2026-11-30 — Administration addendum to PR 226

- Starting PR head `18b364b52`, target base `7ec20130b`. Local Chrome with stand-in identities exercised re-enable, fresh sign-in with the original role, analyst-name validation and the saved name in issuer run setup. Read-only and local device roles were checked against the screen controls and service permissions.
- Two pending proposals remained actionable with 201 approved sources. Resolving both yielded zero. Service failure showed the count as unavailable. The UI distinguishes the monthly Signal AI cap from the issuer’s per-run spending cap. Confidence review reproduced and repaired a stale pending count after Back navigation.
- Independent review reproduced two stale decisions in the pending queue. A second Admin could overwrite a completed decision, and a removed proposal’s identifier could be assigned to a new source. The repair binds each decision to the reviewed version of a still-pending proposal.
- Desktop and portrait fidelity checks covered the Administration links, account directory, name dialog and pending proposals. The narrow directory repeats the account name alongside its actions. The private D-06 ledger retains the browser captures and final candidate identity. The scope is offline and stand-in Microsoft sign-in.

## 2026-11-30 — Connected app access and Help

- Base `7ec20130b`. Eleven local browser journeys exercised first-visit registration guidance, account-menu promotion from Reader to Analyst, Analyst summary and spending cap, local Admin access to Signal Accounts, unsigned workspace settings, and Help in both app shells. A synthetic preview issuer supported opening its source drawer, Evidence page and Deliverables. No paid run or office tenant was used.
- Presentation fidelity was checked in Chrome 158 at desktop and phone widths, using the actual routes, account endpoint and Signal controls. Review corrected an approval message that promised to enable a separately blocked Submit, qualified the notification instructions for signed-in profiles and reduced wrapping in the narrow header. Direct and trailing-slash routes, refresh, keyboard navigation and unavailable preview links are covered.
- Focused frontend and HTTP tests, TypeScript, changed-file ESLint and Prettier, and the Python changed-code gate passed. The access-help coordinator ledger retains candidate-specific proof, browser captures and review disposition.

## 2026-11-30 — Local backlog reconciliation on `7ec20130b`

- Rechecked the two failing weekly-suite files from `71e13372`. A clean archive of `7ec20130b` passed all 58 focused cases on Ubuntu 24.04 x86-64 under emulation with Python 3.13.15, uv 0.12.5 and locked dev/work-pc dependencies. This covers standing portfolios and the two audit-manifest failures.
- Five GBP/CHF synthetic issuer cases passed in Chrome against the clean build of the same revision. Checks covered amounts, missing exchange rates, limitations and evidence placement. The office proxy, hosted Signal log, Sector RV refresh, reader hold, Copilot adapter and pricing regressions passed 334 focused cases.
- The local historical Sector RV fixture, README and tests matched the retained RV-01 copies byte for byte. Both replay tests passed. RV-11 keeps those files local. Licensed workbook refresh, real tenant access and paid runs remain deployment checks.

## 2026-11-30 — Connected launcher UX and submission eligibility

- Scope: D-01, branch `codex/launcher-ux`, base `7ec20130b`. Connected Documents, Purpose, review, synthetic registration and launch-guide caps. Desktop 1440 × 900 and mobile 390 × 844 in macOS Chrome 158.0.8127.88.
- Fidelity: character-by-character analyst names retain their space. Issuer fields precede the keyboard-operated optional portfolios disclosure. Comparison status is visible when folded and a refused comparison field can take focus inside it. Offline preparation, limit decisions and approval work with an empty seat catalogue. The review identifies the outstanding paid service requirement and explains preflight and draft loss.
- Public and private reviews distinguish Copilot model input from external research. Removing the research module retains the model disclosure. A fixture seat reached the USD 30 confirmation and Cancel returned to the review with zero paid submit requests.
- No-cost Chrome journeys use fresh local Northbridge proof roots. Lite remains reviewable and leaves the run registry empty. Full and the documented Structural priority Custom case reach finished Activity and the published report using canned model replies. Server checks on sealed inputs cover direct submission as well as the browser controls.
- The render review identified an ambiguous compact cap beside no-cost Submit. The compact synthetic summary now labels that figure as the paid-run cap. Purpose cards keep the module count and eligibility as separate labels. The launcher scope has targeted name, portfolio, seat, disclosure and synthetic admission tests. The changed-code quality gate passed. Exact tested candidate, browser evidence and independent critique disposition are recorded with the PR and coordinator run `launcher-ux-1130`. Verification uses offline or synthetic cases and includes no paid provider execution.

## 2026-11-29 — Weaker Modules PR 2: CP-DR Valuation Peer Pack (`TDR.6`/`TDR.7`) & `CP-1C` Dual-EV / Comparability Guards

- Base `origin/main` (`b7148c7b0`), branch `feat/weaker-modules-pr2-valuation` (ledger run `weaker-modules-pr1a-2026-11-29-r2`: `task-2-1` and `task-2-2` settled & accepted; `docs/reuse/selected-methods/`, `src/deploy_workflow/method_scripts_cp3_ev.py` [deferred to PR 3 Task 3.2], `src/deploy_workflow/research/peers.py`, `src/deploy_workflow/owners/cp1c.py`, `web_allowlist.json`, `pyproject.toml`, `uv.lock`, and `web/` untouched).
- **Task 2.1 (`weblookup.py`, `cpos_launch_prompts.py`, `cpos_launch.py`):**
  - Expanded `_TDR6_ROW` from 5 to 9 operands (`revenue`, `ebitda`, `debt`, `interest`, `ffo`, `cash`, `market_cap`, `enterprise_value`, `ev_ebitda`) with explicit `_GAP_VALUE` handling (never coerced to `0`) and numeric-boundary quote checks.
  - Added linear-time `TDR.7` precedent/completed M&A row detection and validation (`_Handoff._scan_rows`, `_unwrap_line`, `_next_tdr7_scope`, `_tdr7_row_issues`, `_tdr7_tier_issues`, `_tdr7_figure_issues`, `_figure_in_quote`, `_tdr7_none_placeholder`) covering fences, HTML comments, `<!-- table-id: ... -->` / descriptive heading / `txn_id` headers, unfetched URLs, 1-hop `TDR.2` citations, post-cutoff (`later-event`) rejection, weakest-link `trust_tier` verification against `Retained.trust_tier` (`tier1_primary`/`tier2_open`, no gap bypass), verbatim quotes, and multiple-stem unit guards.
  - Extended pre-`METHOD_MARK` `PEER_PACK_BLOCK` (+475 chars) and `PEER_READER_BLOCK` (+42 chars) with the 4 valuation operands and `TDR.7` schema while preserving all existing assertions; added `CPDR_PRIVATE_PEERS_BLOCK` wired when `peer_pack and case_kind == "private"` so private runs automatically include precedent-M&A discovery alongside public peers.
- **Task 2.2 (`method_scripts_cp1c.py`):**
  - Scoped `_series`, `T4.6`, and `T4.10` by benchmark register (`T4.8` Public Trading vs `T4.9` Precedent M&A), normalized `EV/Rev` & `TV/Rev` shorthands, em/en-dash pool labels (`—`/`–`), and `T4.9` `TV/*` ↔ `EV/*` aliases, filtered `units` via `_is_missing` (so private-borrower `Not calculable`/`Not applicable` rows do not poison `T4.6` units), resolved single usable tables when a counterpart is empty/`none`, and refused blended or unlabelled pooled `T4.6`/`T4.10` rows (`contradicted`) without breaking single-table handoffs.
  - Added pure component cross-checks (`ev_identity_outcome` for `EV = market_cap + debt - cash` and `ev_multiple_outcome` for `EV / EBITDA` with exact 4-corner rounding slack and `Not Calculable` for non-positive EBITDA) across `T4.8`/`T4.9`, `T4.3`–`T4.5`, and `upstream["CP-DR"]` `TDR.6` (strict currency & scale compatibility, embedded-unit conflict guard, unit-suffixed header matching, missing figures never coerced to `0`).
  - Enforced comparability contradictions (`T4.2` incl. 6-column canonical, `T4.5`, `T4.8`, `T4.9`, plus `TDR.5` and cross-table borrower fallback) refusing unqualified `Comparable` on IFRS 16 vs US GAAP, Adjusted vs Reported EBITDA (guarding `IFRS 16 Adjusted EBITDA`, `Adjusted EBITDA (IFRS 16)`, `AP\d+ (...)` labels, `Adj Int Coverage`, `as reported`, `Non-U.S. GAAP`, `Non-IFRS`/`Pre-IFRS 16`), and >6-calendar-month peer lag vs `CP-1` LTM/historical `Period` end (`_cp1_period_end` verified on real `CP-1` `### T4.2` fixtures, skipping forecast rows); enforced deal-scoped Tier-2 disclosure for press-reported/`tier2_open` `T4.9` deals. Extended `CP1C_NOTE` (+341 chars) and updated `INSTRUCTION_BUDGET["lite_credit_assessment"]` by exact `+858` chars (`687_407` → `688_265`; all 10 other ceilings unchanged).
- **Verification Scope (offline gates + authorized single-module live trial):**
  - Post-rebase gates: `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 finding(s)`); `uv run lint-imports` → exit 0 (`5 kept, 0 broken`); `bash tools/gitleaks_tracked.sh` & `BASE=main bash tools/gitleaks_pr_history.sh` → exit 0 (`no leaks found`); targeted pytest + Hypothesis property tests (`test_cpdr_peer_pack_valuation.py`, `test_method_scripts_cp1c.py`, `test_method_scripts_rest.py`, `test_method_scripts.py`, `test_cpos_register_scope.py`, `test_web_lookup_tools.py`, `test_cpdr_two_pass.py`, `test_repo_rules.py`, `test_quality_gate.py`, `test_cpos_launch.py`) → exit 0.
  - Mutation testing (`mutmut 3.8.1` offline in `/tmp`, `--max-children 4`): `weblookup.py` `TDR.7` functions `163/207` killed (78.7%, `_figure_in_quote` 30/32); `method_scripts_cp1c.py` core functions `198/260` killed (76.2%, `_lags_over_six_months` 23/25 = 92%, `_benchmark_source` 24/25 = 96%, `_accounting_basis` 31/33 = 94%).
  - Authorized single-module live trial (temp bundles under `/tmp/cos-live-single-modules-pr2/`, total USD 2.35 / USD 20 cap, GPT `sol-medium`): `CP-1C` (`dual-ev-cp1c`, USD 0.27) accepted on Write 1 with 9/9 `T4.6` dual-EV checks and 8/8 `T4.8` EV/multiple checks verifying `agreed` after the em-dash/`_is_missing` fixes; private `CP-DR` (`private-cpdr`, USD 0.68) fetched live SEC filings with zero private leaks and self-repaired 2 `TDR.7` quote issues on Write 2 (`0` issues).
  - Reviews & tournaments: Task 2.1 & 2.2 `mx-precise` PASS (`0H/0M/0L/0I`); post-edit `rewrite-tournament` (S1 kept incumbent; S2 adopted Challenger A); branch `confidence-review` (11 PR 2 defects fixed); whole-branch `mx-architect` `adversarial-reviewer` scoped re-review **PASS (`0H/0M/0L/0I`)**; live-found `_base_metric`/`_is_missing` fixes scoped `mx-precise` **PASS (`0H/0M/0L/0I`)**.
- Not verified: full weekly pytest suite and deselected `runs_end_to_end` / `CPOS_RETAINED_DIRECT_RUN` tests; `CP-3` `method_scripts_cp3_ev.py` dual-EV `T4.10` consumption (PR 3 Task 3.2); live Claude `opus-medium` runs (`ANTHROPIC_API_KEY` returned HTTP 401 `invalid x-api-key`) and full end-to-end Copilot runs (post-PR-4b Ruling R3).

## 2026-11-29 — Phase 5C-2: Frontend clone (`purposeReport.tsx`) & batched verified Low cleanup

- Base `origin/main` (`91c3d1f9f`), branch `fix/phase-5c2-frontend-clone-and-lows` (offline only; `682 <= 800` changed lines across 24 files, `0` added suppressions; `react_frontend/preview.py` Teams env stripping deferred per `D-03`/`R15`).
- **Changes:** Extracted `sectionParagraphs` + `ProseLines` in `purposeReport.tsx` (eliminating `dup:1fec19a7` & `dup:13e52166`); fixed duplicate prose React `key`s (`purposeReport.tsx`, `IssuerFrontPage.tsx`); fixed `useResource.ts` stale `value`/`error`/`unreachable` on `load` switch & `retry()` with opt-in `keepPreviousValue` used by `StartRun.tsx:279` (`{ keepPreviousValue: signIn }`); guarded `blob:null/...` & nested `blob:` URLs in `offline-network.mjs`; synced `StartRun.tsx` `filesRef` across `addFiles`/`discardDocument`; fixed `react_frontend/portfolio.py:_for_run` run-key match; hardened `tools/work_pc_delta.py` (symlink skip, atomic `write_pack` staging + `manifest.json` replace, missing manifest `parser.error()`); switched `Refinancing.tsx` to `unitNamer(units)`; filtered `DECISION_MODULES` in `Coverage.tsx`; annotated 6 safe `[no-trigger]` `ponytail:` markers with `trigger:` conditions.
- **Gates, browser proof & reviews:** `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run lint-imports` (`4 kept, 0 broken`); `uv run pytest` (`52 + 280` passed); `web` `lint` (`0` warnings), `format:check`, `typecheck`, `unused`, `duplication` (`3.00%`), `build`, `test:scripts` (`84/84`), `test:file:gates`, `fallow dead-code` (`0` issues), `proof:connected` (`2/2` Chrome `158.0.8127.88` & Edge `158.0.4370.45`), Vitest (`11` suites / `175` passed); live headless Google Chrome verification on `127.0.0.1:18797` verified `DECISION_MODULES` exclusion, `Refinancing` `unitNamer` disambiguation (`USD millions` vs `US$m`), and `/start` load (`0` page/API errors; screenshot `browser_evidence/slice-5c2-refinancing.png`); `gitleaks` (`0` leaks); `mx-precise` Fix Round 1 (`useResource` `keepPreviousValue` for `StartRun.auth.test.tsx`) → scoped `mx-precise` PASS (`0` findings); fresh whole-branch `mx-architect` PASS (`0H/0M/3L/5I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: Impeccable visual critique skipped per owner session ruling (`2026-11-29T13:41:48Z`); `browser` subagent `chrome_devtools` MCP `DevToolsActivePort` unavailable (live Google Chrome Playwright + `proof:connected` used instead); `copilot_adapter.py:705` and `owner_workflow.py:1266` `ponytail:` markers skipped to avoid legacy complexity scope; `react_frontend/preview.py` Teams env deferred per `D-03`; full weekly pytest/Vitest suites and Windows filesystem semantics for `work_pc_delta.py`.

## 2026-11-29 — Phase 5C-1: `M-04` `context_cites` unification into `deploy_vii`

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5c1-context-cites-unification` (offline only; `792 <= 800` raw diff lines / `602` `-B -M`, `0` added suppressions).
- **Changes:** Moved `src/deploy_workflow/context_cites.py` → `src/deploy_vii/context_cites.py` (generalized `_Walk`/`_members`/`value_offsets` with `arrays: Collection[str] = CITED_ARRAYS`), left zero-suppression `sys.modules` alias with explicit `__all__` at `src/deploy_workflow/context_cites.py`, deduplicated `src/deploy_vii/cp3_relative_value.py` against `deploy_vii.context` & `deploy_vii.context_cites` (`-127` lines deleted), and added parity/refusal tests in `tests/test_context_cites.py`.
- **Gates & reviews:** `uv run lint-imports` (`4 kept, 0 broken`, `engine-imports-nothing-above` KEPT); `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run mypy` (`6` source files incl. `cp1c`/`cp2h`/`cp3d`, `0` errors); `uv run pytest` (`64 + 163 + 77` passed); `gitleaks git --staged` (`0` leaks); `mx-precise` Fix Round 1 compacted `tests/test_context_cites.py` (`134` lines) → scoped `mx-precise` PASS (`0H/0M/0L/0I`); fresh whole-branch `mx-architect` PASS (`0H/0M/3L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`), real deeply-nested `RecursionError` without monkeypatch, and `web/` gates.

## 2026-11-29 — Phase 5B-2: Option A R17 publisher consolidation part 2 (fold `update_library.py`, drop `issuer-library` workspace pkg)

- Base `0106a5b80` (stacked on Slice `5B-1`, base `origin/main` `91c3d1f9f`), branch `refactor/phase-5b2-drop-issuer-library-pkg` (offline only; `28` files, `143+ / 768-` non-move lines with `update_library.py` detected as rename, `0` added suppressions).
- **Changes:** Moved `apps/issuer-library/update_library.py` → `src/deploy_workflow/update_library.py` (`ROOT = HERE.parents[1]`, `PACKAGED = not (ROOT / "pyproject.toml").is_file()`), left thin CLI shim at `apps/issuer-library/update_library.py` preserving `Smoke-test.ps1:13` and `cpos_launch._library_command`, deleted `apps/issuer-library/pyproject.toml` and `apps/issuer-library/credit_os/*.py` (keeping `SOURCE.md`), dropped `"issuer-library"`, `[tool.uv.workspace]`, and `[tool.uv.sources]` from `pyproject.toml`, refreshed `uv.lock` offline (`uv sync --locked --offline` removed `issuer-library`), updated `.importlinter` (dropped `credit_os` root/forbidden, registered `update_library` in Layer 3) and `tests/test_quality_gate.py`, updated `cpos_launch.py`, `react_frontend/preview.py` (typed import, removed dynamic `_LibraryPublisher`/`cast`), `tools/stress_test.py`, `apps/issuer-library/packaging/runtime.py` (`_purge_stale_credit_os`), 9 test files, `tests/test_issuer_library_packaging.py`, and `tests/test_credit_os_store.py`.
- **Gates & reviews:** `uv lock --check` (`Resolved 47 packages`); `uv run lint-imports` (`4 kept, 0 broken`); `uv run python tools/quality_gate.py --base 0106a5b80` (`0` findings); `uv run mypy` (`6` source files, `0` errors); `uv run pytest` across 22 affected suites (`2,047 + 371` passed, `1` skipped `CPOS_RETAINED_DIRECT_RUN`); `gitleaks git --staged` (`0` leaks); `mx-precise` PASS (`0H/0M/0L/3I`); `confidence-review` & post-edit `rewrite-tournament` completed; fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`0H/0M/2L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`, `tests/test_cpos_launch.py:4257`), real Windows target-host execution of `Smoke-test.ps1` / embeddable `python313._pth` / NTFS junctions, and `tools/stress_test.py` live execution.

## 2026-11-29 — Phase 5B-1: Option A R17 publisher consolidation part 1 (move `credit_os/*` into `deploy_workflow`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5b1-consolidate-credit-os` (offline only; move-only waiver for 6 relocated `credit_os` files detected as `R`/`C` by `git diff -B -M`, `125` non-move insertions, net `-2` suppressions; `pyproject.toml`, `uv.lock`, `apps/issuer-library/pyproject.toml`, `apps/issuer-library/packaging/runtime.py` untouched until `5B-2`).
- **Changes:** Moved `apps/issuer-library/credit_os/{source,evidence,handoff_fields,cashflow,store}.py` and `catalog.json` into `src/deploy_workflow/credit_os/` (updating `store.REPO = HERE.parents[2]`, identical for both repo checkout and Windows `engine/src/deploy_workflow/credit_os/store.py` bundle), left zero-suppression 6-line `sys.modules` transitional aliases in `apps/issuer-library/credit_os/*.py`, registered `credit_os` in `.importlinter` Layer 3, removed `# type: ignore[import-untyped, unused-ignore]` in `react_frontend/coverage.py` and unused `# noqa: F401` in `tests/test_cp2_scorecard.py`, updated all production/tool/script consumers (`credit_snapshot_workbook.py`, `react_frontend/{coverage,library_cards,run_metadata}.py`, `update_library.py`, `build_fixtures.py`, `stress_test.py`) and 19 test files (including `tests/test_cpos_register_scope.py:323-327`), and added causal checkout/bundle/alias-identity tests in `tests/test_credit_os_store.py`.
- **Gates & reviews:** `uv run lint-imports` (`4 kept, 0 broken`); `uv run python tools/quality_gate.py --base origin/main` (`0` findings, `260` lines in scope); `uv run mypy` (`19` files, `0` errors); `uv run pytest` across 26 affected suites (`1,865 + 94` passed); `prettier --check` on `web/src/pages/connected/report/leads/fixtures/*.json` (`0` diffs); `gitleaks git --staged` (`0` leaks); `mx-precise` PASS (`0H/0M/1L/1I`, `I001` fixed); fresh `mx-architect` caught probe-regenerated fixture JSONs (High), reverted and verified via scoped `mx-architect` re-review PASS (`0H/0M/0L`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`), Windows target-host `Smoke-test.ps1` execution (simulated via `runtime.bundle()` + `python -I`), and `pyproject.toml`/`uv.lock` workspace drop (Slice `5B-2`).

## 2026-11-29 — Phase 5A: `.importlinter` zero-ignore & `react_frontend` contract (`M-24`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-5a-importlinter-zero-ignore` (offline only; `517` changed lines `<= 800`, `0` added suppressions).
- **Changes:** Extracted Layer-5 `src/deploy_workflow/handoff_contract.py` (`HEADINGS`, `HandoffTask`, `_checked_handoff`, `_proceed`, `_unheard`, `request_fingerprint`) and `src/deploy_workflow/method_specs.py` (`ROOT`, `METHOD_MARK`, `_RULE_OPENS`, `without_notes`, `method_sections`, `_method_file`, `method_heading`, `method_text`, `_sections`, `_scoped_sections`), lowered `owners.cpos_launch_methods` to Layer 5 (staying in `owners-listed`), preserved backwards-compatible re-exports & monkeypatch hooks (`cpos_launch.method_text` -> `_sections_fn=method_sections`), removed all 3 `ignore_imports` from `.importlinter`, added `react_frontend` + `core-never-imports-react-frontend` forbidden contract, and updated `tests/test_quality_gate.py` (`_tree` copies `react_frontend/`, `_layer_members`, causal zero-ignore & reverse-import tests) and `tests/test_library_index.py:452,461,471`.
- **Gates & reviews:** `uv run lint-imports --no-cache` (`5 kept, 0 broken`, `0` ignored imports, `363` files / `1,956` deps); `uv run python tools/quality_gate.py --base origin/main` (`0` findings); `uv run pytest` across 17 affected suites (`1,675 + 130 + 324` passed, `1` skipped `CPOS_RETAINED_DIRECT_RUN`); `gitleaks` (`0` leaks); `mx-precise` PASS (`0H/0M/2L/2I`, 2 Low import-hygiene items fixed); `confidence-review` & post-edit `rewrite-tournament` completed; fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`0H/0M/3L/1I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=n`.
- Not verified: full weekly pytest suite (`@pytest.mark.live`/`@pytest.mark.browser`, `tests/test_cpos_launch.py:4257`), real Windows host `Smoke-test.ps1` execution (simulated via `python -I` layout probe), and synthetic `credit_os -> react_frontend` mutation inside `_tree()` (deferred to `5B` consolidation).

## 2026-11-29 — Phase 4C-2 relocate retired `web/fixtures/signal.json` out of static fixtures (`D-02`)

- Base Slice `4C-1` (`b7e94e957`), branch `chore/phase-4c2-delete-static-signal-fixture` (offline only, zero paid calls; pure 100% rename + test-only import updates).
- Changes: `git mv web/fixtures/signal.json web/test-fixtures/signal-scenes.json` (removing `signal.json` from `web/fixtures/` while keeping `web/scripts/duplication.mjs` untouched and preserving all 69 Signal test files / 1,296 tests), updated all 34 test-only imports under `web/src/pages/signal/`, and applied minor cleanup in `route-table.ts`, `Shell.tsx`, and `signal/test-helpers.tsx`.
- Automated gates: `npm --prefix web run lint`, `format:check`, `typecheck`, `unused` (`knip`), `duplication` (`3.00%`, `scripts/duplication.mjs` untouched), `audit` (0 vulns), `build` (`0` `signal-scenes`/`test-fixtures`/`signal.json` references in `web/dist/`), `test:scripts` (84/84), `CI=1 npm --prefix web run test:file:gates`, `npm --prefix web test` (`692/692` files, `10,549/10,549` tests; `97%` stmts / `98.41%` lines), `fallow@3.8.1 dead-code` (`0` issues), `tools/quality_gate.py --base b7e94e957` (`0` findings), `uv run lint-imports` (`4 kept, 0 broken`), `gitleaks_tracked.sh` (`no leaks`), and `tests/test_package_react_windows.py` + `tests/test_repo_rules.py` + `tests/test_signal_digest_snapshot.py` (`53 passed`) exited 0; `0` added suppressions.
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/3I`) → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/4L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=y` (escalated from `mx-scaffold` after `jscpd` gate caught `web/src` placement).
- Not verified: `npm --prefix web run proof:connected` (verified on parent `4C-1` `b7e94e957`); full Windows ZIP emission via `tools/package_react_windows.py`; full Python suite outside the 4 targeted suites.

## 2026-11-29 — Phase 4C-1 retire static `#/signal` mount (`D-02`, narrow amendment to `R10`)

- Base `origin/main` (`91c3d1f9f`), branch `refactor/phase-4c1-detach-static-signal` (offline only, zero paid calls; recorded `docs/rulings/2026-11-28-retire-static-signal-mount.md` with no `lifts:`/`configs:` — paid-run pause untouched).
- Changes: moved `SIGNAL` out of static `Shell.tsx` `ITEMS` into connected-only `SIGNAL` beside `COVERAGE`; removed `"signal"` from `SLICE_KEYS` (`data.ts`, retaining optional `LibraryData.signal` for `SignalLive`), `routeTable` (`route-table.ts`), `BARE_GROUP` (`App.tsx`), `GROUPS` (`fixture-data.mjs`), and unused `readSlice` re-export (`signal/routes.tsx`); kept all 56 shared Signal components intact; decoupled Signal component tests from static `<App>` (`SignalTestHost` in `signal/test-helpers.tsx`) and migrated `live/{group-settings,own-comments}.test.tsx` off `web/fixtures/signal.json`.
- Automated gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `npm audit` (0 vulns), `knip`, `jscpd` (2.64%), `build` (`0` `SignalPage`/`signalRoutes` occurrences in static `web/dist/assets/*.js`; `connected-assets/SignalLive-*.js` clean), `test:scripts` (84/84), `test:file:gates` (`open-from-disk.mjs` Chrome checks on `library`/`model`/`run`), `proof:connected` (2/2 Chrome & Edge), `fallow@3.8.1 dead-code` (0 issues), `tests/test_repo_rules.py` (19/19), and `80` Vitest suites (`1,503` tests) + `ConnectedApp.test.tsx`/`profile-refresh.test.tsx` (`229` tests) exited 0; `421` changed lines (`<= 800`), `0` added suppressions.
- Real-browser proof (`browser` `flash`, `1440×900`): verified static `http://127.0.0.1:18795/` rail lists only `Library`/`Model`/`Run` and `#/signal` + `#/signal/main/feed/for-you` render `"Page not found"` (`0` console/page/network errors), while connected `http://127.0.0.1:18796/signal` renders `Library`/`Coverage`/`Run activity`/`Signal` and the Signal UI cleanly (`0` console/page/network errors).
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/1I`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/4L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=0 gates-first-pass=y`.
- Not verified: Impeccable visual critique (skipped per owner session ruling 2026-11-29); full unfiltered `npm --prefix web run test` coverage aggregation; full Python suite outside `test_repo_rules.py` and `test_signal_ai_gate.py`/`test_signal_ai_ruling.py`.

## 2026-11-29 — Phase 4B Signal live frontend (`M-40`, `local: true` Entra-free UI, and offline XML upload UI)

- Base `origin/main` (`239de051f`), branch `fix/phase-4b-signal-live-frontend` (offline only, zero paid calls; pre-flight confirmed PR #193 `b7278a89a` already resolved `H-11` and `M-38`; `web/connected.html` CSP `img-src 'self'` untouched).
- Changes: fixed `SettingsPage.tsx` concurrent group visibility race (`M-40`) via functional updater + per-group `visibleSeq` ref and tightened anonymous Digests gating; added strict `local: true` Entra-free work-PC rendering in `AccountControl.tsx` and `AccountsSection.tsx` (`/auth/me`-first, positive safe-integer `id`, zero `/auth/accounts` calls); added offline RSS/Atom XML upload UI in `SourcesSection.tsx`, `actions.ts`, `writes.ts`, and `live/service.ts` (`IMPORT_MAX_BYTES = 2 MiB`, synchronous `importingRef` guard, approved non-market sources only); preloaded lazy `SignalLive` in `profile-refresh.test.tsx`.
- Automated gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `npm audit` (0 vulns), `knip`, `jscpd` (3.00%), `build`, `test:scripts` (84/84), `test:file:gates`, `proof:connected` (2/2 Chrome & Edge), `fallow@3.8.1 dead-code` (0 issues), `profile-refresh.test.tsx` (3/3), `start/loading.test.tsx`, `CustomRun.test.tsx` (34/34), `ConnectedApp.test.tsx` (228/228), and all affected Signal/auth Vitest suites (216/216) exited 0; `0` net added suppressions, `761` changed lines (`<= 800`).
- Live browser proof (`browser` `flash`, `1440×900`, Slice `4B` `web/dist` on Slice `4A` `4c3831d0e` `--local-user "Eric Green"` runtime at `http://127.0.0.1:18794/signal`): passed all 6 checks (`AccountControl` local mode, `AccountsSection` Entra-free card with `0` `/auth/accounts` calls, `HY Desk` toggled to `Members only`, `Credit Wire` same-origin PNG logo under strict CSP `img-src 'self'`, `Import feed` absent on Proposed/Market rows, end-to-end `sample-feed.xml` upload -> `200` + `"Imported 1 new (0 folded)."` + imported story rendered in Latest feed; `0` console/page/CSP errors, `0` failed requests `>= 400`).
- Reviews: `mx-precise` **PASS** (`0H/0M/0L/3I`), `mx-adversary` FAIL (`1M` `profile-refresh.test.tsx` cold lazy timeout, `3L`, `2I`) → `mx-feature` Fix Round 1 → scoped `mx-adversary` re-review **PASS** (`0H/0M/0L/1I`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/0L/4I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=n`.
- Not verified: Impeccable visual critique (skipped per owner session ruling 2026-11-29); single-pass parallel `CI=1 npm --prefix web run gates` (4 unrelated files hit Vitest worker-contention timeouts under host load 58–185 and passed serially); live external fetches or paid LLM runs.

## 2026-11-29 — Phase 4A offline local work-PC Signal mode, offline XML import, and `M-39` port consistency (`D-01`, `H-10`, `M-39`)

- Base `origin/main` (`239de051f`), branch `feat/phase-4a-offline-signal-backend` (offline only, zero paid calls; pre-flight confirmed PR #193 `b7278a89a` already resolved `H-11` and `M-38`).
- Changes: recorded `docs/rulings/2026-11-28-offline-local-work-pc-signal.md` (no `lifts:`/`configs:`; paid-run pause preserved); added `accounts.store.{validate_local_name,ensure_local_admin}` and loopback-only `--local-user`/`--accounts-dir` in `react_frontend/{__init__,__main__}.py` (refusing Entra/HTTPS/sign-in/preview/inside-root, `"local": True` in `/auth/me`); added atomic `signal.ingest.import_feed_bytes`, `signal import` CLI (`regular_open`, `O_NOFOLLOW`), and `POST /signal/api/sources/<id>/import` (`IMPORT_MAX_BODY = 2 MiB`, `_writer` auth before body read); enforced non-443 port and ASCII whitespace/control rejection across `fetch.{_locate,check_form,_redirect_url}` and `cli.py`; added deterministic `hypothesis` property tests (`tests/test_signal_properties.py`).
- Automated gates: `uv run pytest tests/test_signal_*.py tests/test_accounts_*.py tests/test_auth_*.py tests/test_react_frontend_signal.py tests/test_reference_fetch.py tests/test_repo_rules.py -q` (`2,611 passed`), `uv run lint-imports` (`4 kept, 0 broken`, `accounts` independent of `signal`), `uv run python tools/quality_gate.py --base origin/main` (`0 findings`), `gitleaks_tracked.sh` (`no leaks`), `0` net added suppressions, `790` changed lines (`<= 800`), all `12/12` reviewer probes exit `0`.
- Reviews: `mx-precise` **PASS** (`0H/0M/3L/2I`), `mx-invariants` FAIL (`1M` non-atomic import TOCTOU) & `mx-adversary` FAIL (`1M` whitespace/control in `_locate`/`_redirect_url`, `1L` `what` label) → `mx-feature` Fix Round 1 → scoped `mx-invariants` & `mx-adversary` re-reviews **PASS** (`0H/0M/0L`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/3L`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: live network fetches or paid LLM/AI calls (`CREDIT_OS_SIGNAL_AI=1`); Windows `regular_open`/ACL paths on macOS; web frontend build and live browser proof (Slice `4B`); full weekly pytest suite.

## 2026-11-29 — Phase 3C StartRun Basic-vs-Advanced visibility and Review edit parity (`M-22`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3c-startrun-basic-advanced` (offline only, zero paid calls; revised coordinator ruling preserved standing `context/1` contract and all 19 `.golden` snapshots while enforcing exact 1:1 visibility and Review edit-control parity).
- Changes: shared non-default/pinned predicates (`hasNonDefaultValuation`, `hasModuleOptions`, `hasPinnedAssumptions`, `shownAssumptionPins`) across `ContextStep.tsx`, `AssumptionFields.tsx`, `contextSummary.ts`, `valuation.ts`, `assumptions.ts`, `intake.ts`, `StartRun.tsx`, and `ReviewSheet.tsx`, plus `Review.edited` flags, `carriedAssumptionPins` (preserving uncheck UX without unmounting), and `StartRun.basicAdvanced.test.tsx`.
- Automated gates: `CI=1 npm --prefix web run gates` exit 0 (`691` test files / `10,522` Vitest tests, `eslint --max-warnings=0`, `prettier`, `tsc --noEmit`, `npm audit` 0 vulns, `knip`, `jscpd` 2.96%, `build`, `84/84` script tests, `test:file:gates`); `npm --prefix web run proof:connected` exit 0 (2/2 Chrome & Edge); `0` `.golden` rewrites, `0` net added suppressions.
- Real-browser proof + Impeccable critique (`browser` `flash`, `1440×900`, `http://127.0.0.1:18792/start` via `proof.serve`): verified plain Basic baseline (hidden in `More context`, exact 5 `Edit` controls in Review) and `Advanced`→`Basic` carried `Valuation and peers` + `Scenario assumptions` with `"Edit valuation and peers"` and `"Edit scenario assumptions"` deep-linking back (`0` console errors, `0` React warnings, `0` failed requests across 13 HTTP 200 responses, `0` markdown leaks).
- Reviews: `mx-precise` R1 FAIL (`2M`, `1L`) → `mx-feature` Fix Round 1 → `mx-precise` R1 Re-Review **PASS** (`0H/0M/0L`) → `confidence-review` & `rewrite-tournament` clean → fresh whole-branch `mx-architect` `adversarial-reviewer` **PASS** (`0H/0M/2L/3I`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: live paid LLM runs; full weekly Python pytest suite; cross-browser Safari/Firefox (covered Chrome & Edge only).

## 2026-11-29 — Phase 3 Slice 3A-2 (Auth Passcode Session Rotation, Unconfigured `serve(sign_in=True)` Guard, Coverage `_blocked` & `_stated_gaps`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3a2-auth-cards-coverage` (findings `M-33`, `M-29`, `M-30`).
- Scope: `sessions.py` + `registration.py` + `auth_routes.py` (atomic `redeem_passcode_and_rotate` under single `write_transaction`, old `token_hash` deleted + fresh 12h token minted + rotated `Set-Cookie` on `200`, unchanged session/no cookie on `401`/`403`/`429`, updated raw-HTTP auth & HTTPS `__Host-` proxy tests to verify rotation & old-token revocation), `react_frontend/__init__.py` (guard `serve(..., sign_in=True)` with `auth_config is None` before `signal_host.running` while keeping gate-only `make_server` tests valid), `library_cards.py` (`_blocked` checks `state.declared == "Blocked"` / `state.established is False` before `Bottom line`; `_candidate` `state=None`-safe), `coverage.py` (anchored possessive ReDoS-safe `_NO_GAP`, multi-line/`Basis:` `_is_no_gap_text`, placeholder/source-column `_is_no_gap_row`).
- Gates: `uv run python tools/quality_gate.py --base origin/main` exit 0 (`0` findings), `uv run lint-imports` exit 0 (`4 kept`), `256 passed` across 13 auth/coverage/cards/publication suites, `19 passed` in `test_repo_rules.py`, all 3 adversary probes exit 0 (8-thread DB & 6-thread HTTP rotation race, zero `SignalHost.recover`/`Loop.run_once` before `ValueError`, `< 0.4 ms` ReDoS), `0` net added suppressions, `<= 800` changed lines.
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0/L=0`), `mx-adversary` Round 1 FAIL (`2M/1L`) → `mx-feature` Fix Round 1 → `mx-adversary` Round 1 Re-Review PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`H=0/M=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Full weekly pytest suite, live browser Entra OIDC UI flow, frontend (`web/`) suites (no web files touched), GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-29 — Phase 3 Slice 3A-1 (Library Publication, `sha256` Default, HTTP Deadlines/Per-IP & IPv6)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3a1-server-library-network` (findings `M-15`, `M-16`, `M-17`, `M-19`; `M-18` verified already resolved on `origin/main` via `_fetch_key`, `285 passed`).
- Scope: `update_library.py` (`lstat`/junction-safe `remove_folder` propagating errors, POSIX `O_NOFOLLOW` lock, `target.is_junction()` refusal, `_check_contained_path` across `cp8_verdicts`/`handoff_zip`/`checked_bytes`, exception-safe staging cleanup), `credit_os/source.py` + `store.py` (`sha256(..., follow=False)` default, `ELOOP -> UnreadableFile`, symlink-safe `source_location`/`model_sources`), `http_base.py` + `run_start/service.py` (`per_address_limit` `16` HTTP / `None` HTTPS proxy, synchronized `connection_deadline` `2 * SOCKET_TIMEOUT`, IPv6 `AF_INET6` instance binding + RFC 5952 bracketed `hosts()` + `wildcard("[::]")`).
- Gates: `uv run python tools/quality_gate.py --base origin/main` exit 0 (`0` findings), `uv run lint-imports` exit 0 (`4 kept`), `596 passed` across `test_{update_library,credit_os_store,http_base,run_start_service}.py`, `700 passed` with `test_{credit_os_catalogue,react_publication,publication_reuse}.py`, `19 passed` in `test_repo_rules.py`, all 5 adversary probes exit 0, `0` net added suppressions, `<= 800` changed lines.
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0`), `mx-adversary` Round 1 FAIL (`3M/3L`) → `mx-feature` Fix Round 1 → `mx-adversary` Round 1 Re-Review PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh whole-branch `mx-architect` `adversarial-reviewer` PASS (`H=0/M=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Windows NTFS directory junctions / `O_TEMPORARY` publication lock (verified on macOS/POSIX); 120s real-clock deadline wait; full weekly pytest suite; GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-29 — Phase 3 Slice 3B (Coverage Analytics A–F Frontend Fixes & Live Browser Proof)

- Base `origin/main` (`71e13372e`), branch `fix/phase-3b-coverage-frontend` (findings `M-28`, `M-31`, `M-34`, `M-35`, `M-36`, `M-37`, render-phase `setOpen(null)`; `MONITOR_GROUPS`/`CheckMark` dead exports verified already un-exported on `origin/main`).
- Scope: `coverageData.ts` (`commonPeriod` excludes duplicate-period `rows.length > 1` runs), `coverage/shared.tsx` + `Find.tsx` + `publishedReport.ts` (`prose()` trims & filters `methodNote`, `FindView` renders `IN_EVIDENCE` for non-empty referenced `impact` and routes `confidence` through `prose()`, `REGISTER_CODE_IN_TEXT` adds `[Cc]alculations? [KR]\d+`), `Monitor.tsx` (chronological period union ahead of unrecognized labels like `"Thereafter"`, `defaultPeriod` from first populated measure preferring CP-1 before `debt-maturing`, 2-tier sort keeping excluded `out` rows below cohort `members`), `Patterns.tsx` (sign-aware & negative-multiple-safe Y-axis labels, `Median (computed)` row when `levelMedian || differenceMedian` with current + prior trace links, `"Two measures"` drops `computed`), `Coverage.tsx` (extracted `selectShown()` + handler `closeIfHidden()` eliminating render-phase `setOpen(null)` with 0 ESLint suppressions).
- Gates & Fidelity Scope: `CI=1 npm --prefix web run gates` exit 0 (`690` files / `10,529` Vitest tests, `eslint --max-warnings=0`, `prettier`, `tsc --noEmit`, `knip`, `jscpd` `2.96%`, `audit` 0 vulns, `build`, `84/84` scripts, `test:file:gates`), `npm --prefix web run proof:connected` exit 0 (`2/2` Chrome & Edge), `fallow dead-code` 0 issues, `gitleaks_tracked.sh` 0 leaks, `19 passed` in `test_repo_rules.py`, `0` net added suppressions, `<= 800` changed lines.
- Real-Browser & Impeccable Proof (`browser` `flash` on live `http://127.0.0.1:18791/coverage` at `1440×900`, 4 synthetic issuers + CP-3C `debt-maturing` `FY2025`/`FY2026`/`Thereafter`): verified Monitor default `FY2024`, option order `["FY2023","FY2024","FY2025","FY2026","Thereafter"]`, Cash descending cohort-above-`other unit` sort, Patterns `Median (computed)` with 3 current/2 paired & `"Two measures"` without `computed`, Find `IN_EVIDENCE` impact/confidence/methodNote redaction, Rank `M-28` repeated-row exclusion, Modules drawer close on filter (`0` console errors, `0` React warnings, `0` failed requests across 15 HTTP 200 responses); Impeccable critique confirmed clean typography/contrast/zero markdown leaks (pre-existing Monitor fold density & Patterns heat-grid overflow noted out of slice scope).
- Reviews & Ledger: `mx-precise` PASS (`H=0/M=0/L=0`), `confidence-review` & `rewrite-tournament` clean, fresh `mx-architect` Round 1 FAIL (`1M` `Monitor.tsx` CP-3C `debt-maturing` default period / `2L`) → `mx-feature` Fix Round 1 → `mx-architect` Round 1 Re-Review PASS (`H=0/M=0/L=0`). Ledger: `agent=mx-feature model=flash fix-rounds=1 gates-first-pass=y`.
- Not verified: Full weekly Python pytest suite (only `test_react_coverage.py`, `test_react_library_cards.py`, `test_repo_rules.py` ran; 0 Python source files changed); GitNexus (index-only failed on invalid UTF-8 at 85%).

## 2026-11-28 — Section-review remediation Slice 2A (`H-06`, `H-07`, `H-08`, `M-25`, `M-26`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-2a-ci-oracles-knip`; offline CI/test verification (`USD 0.00` paid calls; `375 <= 800` changed lines, `0` net added suppressions).
- Repaired `tests/model/test_gate.py` (independent 6-key `KEY_ENV_NAMES` assertion outside `os_trap`) and removed it from `tests/known-failures.txt` (updating line 4's missing-ruling note); replaced the manual file allowlist in `.github/workflows/checks.yml` with `-m "not live and not browser and not slow" $deselect tests proof/test_launcher.py` plus `fetch-depth: 0` on `fast-tests`; registered `slow` in `pyproject.toml` for the 4 workbook-heavy `test_credit_snapshot*.py` files and 8 `genuine_*` tests in `test_financial_workflow.py`; added `fetch-depth: 0` to `weekly-tests.yml` and targeted `'EricMG13/credit-os2'` in `work-pc-pack.yml`; repaired the 2 silently rotted omitted suites (`Box.origin_scheme` in `test_run_start_standing_portfolios.py`, `msal`/`fast-check` usage entries in `requirements_table.py` + `test_final_audit_tools.py`); replaced circular production-helper oracles in `test_downside_follows_forward_model.py` and `test_financial_workflow.py` with independent pure-Decimal/literal and raw-register oracles.
- Gates & reviews: `probe_checks_fast_tests_shallow_checkout.py` exit `0`, `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `2,850` passed across all 59 previously-omitted test files (`-m "not live and not browser and not slow"`), `320` passed across targeted suites, `25` passed in `test_gate.py`, `24` passed in `test_financial_workflow.py`, `confidence-review` clean (`rewrite-tournament` exempt for test/CI/config changes), `mx-precise` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=4, I=3`).
- Not verified: live GitHub Actions runner execution, full single-command run of all ~13,838 tests, remaining `@pytest.mark.slow`/`live`/`browser` tests, and the 2 remaining `known-failures.txt` entries whose ruling files do not exist in this repo.

## 2026-11-28 — Section-review remediation Slice 1C-1 (`H-02`, `M-05`, `M-07`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-1c1-cpos-locking`; synthetic/unit offline proof (`USD 0.00` paid calls; `385 <= 800` changed lines, `0` net added suppressions).
- Acquired `_single_writer(directory)` at entry of `cpos.run_live_handoffs` (before `module_width`, `recorded_web_lookup`, `HandoffExecutor`, `run_handoffs(..., _locked=True)`, `"stopped"` logging, and `_release`), inside `HandoffExecutor.__init__` (releasing on exit; adding `_locked: bool = False` for external lock holders in `__init__` and `_enter`), and in `cpos_launch.prepare` (single `context`/`directory` resolution via `_target_directory`, immediate lock on existing directories, deferred `_lock_for_write` on fresh directories so refusals write nothing); made `Budget._make_dirs` race-safe with `exist_ok=True` while preserving `FileExistsError` on non-directories and parent fsyncs.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), targeted `test_cpos_parallel.py`, `test_cpos_launch.py`, `test_handoff_loop.py`, `test_budget.py`, `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` PASS (`H=0, M=0`), `mx-invariants` PASS (`H=0, M=0`), `mx-adversary` PASS (`H=0, M=0`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=1, I=2` on `1C-1`).
- Not verified: full weekly `pytest` suite, skipped `CPOS_RETAINED_DIRECT_RUN` test (`test_cpos_launch.py:4257`), Windows `msvcrt` `.run.lock` path, multi-process OS-level contention across separate processes, and live provider execution.

## 2026-11-28 — Section-review remediation Slice 2B (`M-23`, `M-27`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-2b-gate-and-packager`; synthetic/unit offline proof (`USD 0.00` paid calls; `783 <= 800` changed lines, `0` net added suppressions).
- Hardened `tools/quality_gate.py` (`resolve_base` merge-base diffing, `_parse_error` UTF-8-sig/BOM/`SyntaxError` handling failing closed on unmodified `[syntax]` crashes and unkept parse errors, `FILE_LEVEL_CODES` row-1 retention on owned paths, `git diff -a -U0` for NUL-byte `.py` files, exact old-to-new hunk anchor mapping for deleted/replaced decorators without downstream overreach, non-blank `MOVED_RUN = 3`, and UTF-8-safe `_run` decoding); hardened `tools/package_react_windows.py` & `Run-React-Proof.cmd` (deduplicated `CP1_ANSWER_KEY`, case-insensitive & Windows-hazard path/collision checks preserving `.env.example`, symlinked `web/dist` and reserved bundle path guards, `connected.html` verification preserving CRLF in `Run-React-Proof.cmd`, and `ZipFile.testzip()` before `.zip.sha256`).
- Gates & reviews: all 7 `probe_2b_*.py` probes exit `0`, `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `81` passed across `test_quality_gate.py`, `test_package_react_windows.py`, `test_repo_rules.py`, `confidence-review` & post-edit `rewrite-tournament` (Incumbents held), `mx-precise` PASS (`H=0, M=0`), `mx-adversary` Round-3 PASS (`H=0, M=0, L=0, I=2`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: Windows host `cmd.exe` execution of `Run-React-Proof.cmd`, live `npm ci`/`npm run build` inside `package_react_windows.package()`, and full weekly `pytest` suite (`tests/test_final_audit_tools.py` has 2 pre-existing `origin/main` `KeyError: 'msal'` failures resolved in disjoint Slice 2A).

## 2026-11-28 — Section-review remediation Slice 1C-2 (`M-06`)

- Base `origin/main` (`71e13372e`), branch `fix/phase-1c2-copilot-close`; synthetic/unit offline proof (`USD 0.00` paid calls; `504 <= 800` changed lines, `0` net added suppressions).
- Synchronized `CopilotAdapter` `complete()`, `drain_compactions()`, and `release()` under `self._lock` and serialized `close()` under outer `self._close_lock` with `_stopping` / `_close_notes`; tracked in-flight `_exchanges` and mutable `call.sent` across `_exchange` -> `_run_exchange` so pre-send close/timeout settles `not_sent` (`PRE_SEND_FAILURE`, `spent == 0`) while post-send cancellation preserves `sent_unknown` (`ADAPTER_CLOSED`); added `_run_on_loop` timeout handshake, upfront `_exchanges` cancellation in `_shutdown`, bounded `_cancel_pending` fallback on `_shutdown` timeout, and `_drain_stopped_loop` before `loop.close()` (eliminating hung `complete()` calls, `Event loop is closed` callback errors, unawaited coroutine warnings, and `Task was destroyed` warnings).
- Gates & reviews: `probe_1c_round{1,2,3}.py` all exit `0` (zero warnings), `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `test_copilot_adapter.py` + `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` + `mx-invariants` + `mx-adversary` PASS (`H=0, M=0`), and fresh whole-branch `mx-architect` Round-3 adversarial review PASS (`H=0, M=0, L=1, I=1` on `1C-2`).
- Not verified: full weekly `pytest` suite, live GitHub Copilot SDK/CLI subprocess teardown (`USD 0.00` spend), and real OS thread exhaustion.

## 2026-11-28 — Section-review remediation Slice 1B-2 (`H-04`, `M-08`, `M-09`, `M-10`, `M-32`)

- Base `origin/main` (`92f408a2e`), branch `fix/phase-1b2-delivery-cp8-rec`; synthetic/unit offline proof (`USD 0.00` paid calls; `506 <= 800` changed lines, `0` added suppressions).
- Unified `changes_check` prefix/suffix currency, sign, bracket and uppercase-scale parsing (`_prefix_pattern`, `_figure_context`, ISO `_CODES` whitelist, bounded in-place lookback) so signed/bracketed currency differences catch K8 without non-currency acronym regressions; updated `markdown_delivery` (`currency` fallback to `money`, trailing `Basis:` extraction to `Fact.basis` with verbatim `raw_lines` citations), `handoff_delivery` (`hide_comments(..., strip_inline=True)` outside inline code/fences while `credit_snapshot.py` opts out via `strip_inline=False`, verbatim `Citation.quote` across `mapped_module` and `model_handoff_delivery._literal_tables`), `prose_checks.figure_issues` (`_visible` HTML-comment stripping outside findings), `changes._BRACKETED` (`(12.3%)`, `(4.5x)`), and `recommendation.valuation` (6-decimal `ROUND_HALF_UP` before `band()`, keeping `band()` and `Valuation.difference_bp` exact).
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `probe_1b2_round{1,2,3}.py` all exit `0`, `2,591` passed across 19 targeted delivery/changes/prose/recommendation/snapshot/repo-rules suites, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` PASS (`H=0, M=0`), `mx-adversary` PASS after Round-3 `mx-autonomous` → fresh `mx-feature` (`H=0, M=0, L=0, I=2`), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: full weekly `pytest` suite, `mutmut` mutation testing, GitNexus index refresh, and live/browser runs (backend-only slice).

## 2026-11-28 — Section-review remediation Slice 1B-1 (`H-03`, `H-05`, `M-11`, `M-12`, `M-13`)

- Base `origin/main` (`959b3232c`), branch `fix/phase-1b1-doc-extraction`; synthetic/unit offline proof (`USD 0.00` paid calls; `799 <= 800` changed lines, `0` added suppressions, `-1` removed `# noqa: BLE001`).
- Fixed `pdf_headers` per-column durations (`3M`/`12M`/`Year`) and BS flow-duration residue; `statement_compose` contract validation before `_checks`/OCR gate, `_validate_options` runtime `TypeError` checks, and zero-declared-column `_checks`; `docx_text` `ZIP_STORED`/`ZIP_DEFLATED`-only pre-open check and bounded 64 KiB chunk reads; `inline_xbrl` valueless HTML5 attribute `ValueError` handling; `portfolio_workbook` explicit corrupt `.xlsx` reporting across `_XLSX_ERRORS` (incl. `ZIP_BZIP2`/`ZIP_LZMA`) without touching `deploy_vii`.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), `probe_1b1_round1.py` exit `0`, `1,313+` targeted extraction/compose/workbook/launch + `274` workflow/cp1_check + `19` repo-rules tests passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held), `mx-precise` + `mx-adversary` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=0, I=3`).
- Not verified: full weekly `pytest` suite, `CPOS_RETAINED_DIRECT_RUN` skipped test (`test_cpos_launch.py:4229`), `LargeZipFile` >4 GiB live archive, GitNexus index refresh, and live/browser runs.

## 2026-11-28 — Section-review remediation Slice 1A (`H-01`, `M-01`, `M-02`, `M-03`)

- Base `origin/main` (`959b3232c`), branch `fix/phase-1a-engine-fidelity`; synthetic/unit offline proof (`USD 0.00` paid calls; `792 <= 800` changed lines, `0` added suppressions).
- Fixed sparse financing/add-back `not_applicable` vs `absent` (`NOT_SOURCED`) vs `missing`/`conflicting` (`NOT_STATED`) across `deploy_vii` adapter, kernel `registers`/`history`/`statements`, `canonical_kpis`, reconciliations, and `model_readiness`, preserving Deploy VI's `PARTLY_STATED` LTM rule for absent interims; fixed corrupt `.xlsx` fail-closed parity in `portfolio_export._WORKBOOK_ERRORS`, `_same_cell` operator/strictness, `_price_consistent` exact `half_unit` corner bounds, and explicit-zero NAV/price validation in `summary_findings`.
- Gates & reviews: `tools/quality_gate.py --base origin/main` (`0` findings), `lint-imports` (`4 kept, 0 broken`), causal probes (`probe_m01_bad_comment.py`, `probe_h01_ltm_not_applicable.py` exit `0`), `1,147+` targeted engine/export/model tests + `test_repo_rules.py` passed, `confidence-review` & post-edit `rewrite-tournament` (Incumbent held on `_resolved`, `_price_consistent`), `mx-precise` + `mx-invariants` PASS (`H=0, M=0` after 1 fix round), and fresh whole-branch `mx-architect` adversarial review PASS (`H=0, M=0, L=1, I=3`).
- Not verified: full weekly `pytest` suite, slow `genuine_*` cases in `tests/test_financial_workflow.py` (no `work/qualified-cp1-v4` archive in worktree), GitNexus incremental re-index (`Invalid UTF-8` Kuzu FTS error), mutation testing, and live/browser runs.

## 2026-11-30 — Coverage, Signal and Library desktop critique fixes

Chrome exercised the synthetic 8777 preview at 1024×900 and 1440×900 on branch `feat/clean-sheet-all-screens`, base `2947dde308cfe5031249837906d3d6723f73207c`. The active entry and all 32 served bundles matched the manifest for source fingerprint `d5b4c3e17f0ee51457277b21e1eacb68ca68e040ae2327edbea4f9afc35b5173`.

- Coverage kept FY2024 when moving from Monitor to Rank and back. Packaging selected Corvane with populated issuer detail, and an empty cohort showed no active issuer. The comparison table started at 550 and 532 px and fitted both widths. Calculations, period-specific units and trace links used the existing data path.
- Signal kept the filtered feed, original URL, scroll offset and exact comment control through opening Corvane’s four-comment thread and pressing Escape. A direct thread address still closed to its group. The second headline appeared at 672 and 646 px. Source status opened the delivered failures for Northgate Ratings and Market backdrop. The dated metrics, expanded report links and raw market diagnostics remained available.
- Library kept Atlas’s 15 October standard assessment and 12 November latest report distinct and linked to the correct editions. The reported sector labels selected Tessaly and Birch independently. The four area links fitted one line at both widths and the colour key was available beside the filters.
- Confidence review and post-edit rewrite review checked the Monitor selection/disclosure path and Signal thread origin. Keeping the feed mounted preserves its search, revealed stories and focus without serializing them. Deferred rendering of Monitor detail avoids computing hidden cohort histories. Keyboard interaction, direct links, empty results, period changes and missing data were checked against the desktop fixture and focused tests.
- Production build, TypeScript, changed-file ESLint, Prettier and 291 focused frontend tests passed. The repository Python gate reported the same 12 findings recorded before this change. Its HEAD comparison had zero changed Python lines. No provider run was involved.

## 2026-11-30 — Desktop polish for the synthetic demo on port 8777

Browser evidence covers the working tree of `feat/clean-sheet-all-screens`, based on `2947dde308cfe5031249837906d3d6723f73207c`. The served source fingerprint was `a00d2607fe545eacba359b6ac9aeefa4bfae50301a934120cc5537c97d4cd7aa`. All 32 served JS and CSS files matched the build manifest.

- Chrome rendered 46 demo routes and states at 1024, 1280 and 1440 px. All 138 had headings and fit the viewport. The Patterns grid previously extended to 1502 px at 1024. The corrected grid accommodates its chart at each desktop width. Coverage filter disclosure accepted Enter, retained the sector selection when collapsed and returned focusable controls when reopened.
- Rendered review covered the shared header, issuer report, Coverage summaries, Signal composer and sign-in/operations surfaces. The disclosure brings Monitor figures into the first viewport. The selected view, date, units, limitations and evidence controls remain legible.
- The separate local demo adapter now serves the synthetic intake template, distinct running and capped records, and issuer-specific report inputs. The Atlas deep report showed 3.55x for FY2025 and Tessaly showed 3.40x for Q3 2026. Other catalogue fixtures retained their own periods and values. An unknown report or run ID returned 404. Browser checks covered intake display and run status, without submitting an analysis.
- Frontend build, targeted ESLint, Prettier and 79 focused tests passed. The default Python gate reported 12 findings in pre-existing branch changes compared with origin/main. The check against this worktree's base found zero Python changes in scope. The demo adapter lives outside the repository.

## 2026-11-29 — Weaker Modules PR 1 (PR 1a + PR 1b): CP-DR host search, 2-pass loop, leak blocker, open fetch, subprocess PDF & Start Run disclosure

- Base `71e13372e`, branch `feat/weaker-modules-upgrade`, ledger run `weaker-modules-pr1a-2026-11-29-r2` (`task-1a-1`, `task-1a-2`, `task-1b-1`, `task-1b-2` all settled & accepted; offline only — USD 0 provider spend; `pyproject.toml`, `uv.lock`, `web/package.json`, `web/package-lock.json`, `docs/reuse/selected-methods/`, `web_allowlist.json`, and `tests/test_update_library.py` untouched).
- **Ruling R1:** Recorded `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md` (no `lifts:` or `configs:` line; preserves live-provider pause across all 10 `CONFIG_MODELS`), spec `docs/superpowers/specs/2026-11-29-weaker-modules-upgrade.md`, and plan `docs/superpowers/plans/2026-11-29-weaker-modules-upgrade.md`.
- **PR 1a (`2bc285b5d` — Task 1a.1 & Task 1a.2):**
  - Host-controlled stdlib Brave (`GET`) + Tavily (`POST` via `webfetch.post_json`, zero redirects) search client (`websearch.py`, `MAX_SEARCHES = 16`, `search_api_unconfigured` fallback), `CREDIT_OS_SEARCH_API_KEY` redaction (`redact.py`), `sec_efts_search` (`efts.sec.gov`), injectable read-only `signal_search` on `Runtime` (fail-closed UTC cutoff, `MAX_SIGNAL_SCAN = 500`), hardened `neutralise`, and universal pre-flight `check_outgoing_query` gating all 6 outbound tools with redacted `web_query_blocked` events, CSV adjacent-column splitting, numeric issuer-name allowance, `context`/`context.json` exclusion, and converted `.html.jsonl`/`.htm.jsonl`/`.docx.jsonl` stopword/stem handling.
  - Reviewed 32-domain `web_denylist.json` (zero overlap with `web_allowlist.json`), URL provenance (`discovered_urls`), Tier-1 vs Tier-2 redirect-hop denylist & public-domain checks (`host_denied`, explicit `:0` port refusal), `Retained.trust_tier` (`tier1_primary`/`tier2_open`), and isolated subprocess `pypdf` extractor (`pdf_extract.py`, `PYTHONSAFEPATH=1`, `stderr=DEVNULL`, POSIX `RLIMIT_CPU`/`RLIMIT_FSIZE`/best-effort `RLIMIT_AS` + per-page `ru_maxrss`, `≤ 5 MB`, `≤ 150` pages, `≤ 2M` chars, atomic `{sha256}.pdf.txt` sidecar, zero in-process `pypdf` import).
- **PR 1b (Task 1b.1 & Task 1b.2):**
  - Added `research/plan.py` (`ResearchPlan` Pydantic schema, `DepthTracker` with atomic `research_plan.json`/`depth_state.json`, `snapshot()`/`restore()` rollback on `read_cap`, `_step_visible_line` H1/H2/fence/comment masking, 1 dedicated `DEPTH_PUSHBACK` slot outside `MAX_WRITES = 3`).
  - Wired distinct Copilot `host_web_search` in `handoff.py`/`cpos.py`/`cpos_launch.py` (strictly separate from legacy OpenAI `hosted_search` so `_unfetched` fetch-before-cite holds and Copilot incurs USD 0 OpenAI search holds), enforced `read_cap` on `_READ_CAPPED_TOOLS`, enabled Ruling R1 `web_lookup_offered("default", "CP-DR", "private") == True`, settled started-folder `recorded_web_lookup` before `CPDR_TWO_PASS_BLOCK` on default relaunch, injected read-only `?mode=ro` + `PRAGMA query_only = ON` SQLite `make_signal_story_search` via `--signal-root` (`inbox/runs.py` → `cpos_launch.py` → `cpos.py`, UTC `date()`/`datetime()` ordering, missing-table-only LIKE fallback), and hardened `_normalise_leak_text` to a fixed point verified over all `0x110000` Unicode code points (`M*`/`C*` strip + `NFKC` + `.casefold()`).
  - Updated Start Run disclosure in `run_start/submissions.py` (`copilot_search` + typed `HostSearchSummary`, zero secret/raw-provider/module-code leakage), `web/src/pages/connected/api.ts`, and `web/src/pages/connected/start/ReviewSheet.tsx` (`LeavesTheBuilding`: `StatusBadge`, `Leaves this host`, `Stays local` with private pre-flight blocking & local Signal read-only note, full legacy/gap fallback compatibility).
- **Verification & Fidelity Scope (offline candidate build, zero paid calls):**
  - `uv run python tools/quality_gate.py --base 71e13372e` → exit 0 (`0 finding(s) in 20 changed file(s), 9275 line(s) in scope`; `lint-imports` 4/4 contracts kept); `bash tools/gitleaks_tracked.sh` & per-file `gitleaks` on new files → exit 0 (`no leaks found`); agent drift `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents` → exit 0.
  - Targeted Python suites (`972` passed across `test_cpdr_two_pass.py`, `test_cpdr_websearch.py`, `test_cpdr_open_fetch_pdf.py`, `test_web_lookup_tools.py`, `test_weblookup.py`, `test_handoff_loop.py`, `test_handoff_read_cap.py`, `test_run_start_submissions.py`, `test_repo_rules.py`, `test_quality_gate.py`; `93` passed in `test_cpos_launch.py` filtered; `1,786` passed, `1` skipped in broader `mx-precise` suite; `84` passed in `test_run_start_service.py`/`test_run_start_prior.py`).
  - Frontend gates: `npm --prefix web run typecheck`, `lint`, `format:check`, `unused` (`knip`), `duplication` (`jscpd`), `build`, `test:file:gates`, `fallow dead-code --root web --no-cache` (0 issues), and Vitest (`253` passed across `ReviewSheet*.test.tsx`, `ReviewStep.test.tsx`, `ConnectedApp.test.tsx`; `622` passed across all 45 `start/` test files).
  - Live Chrome acceptance proof & Impeccable critique (offline candidate build via `proof/serve.py` at `1280×900` with Brave Search configured, zero external network calls): verified Start Run → Review and start `"What leaves the building"` for both **Public filer** and **Private** issuer cases (`Brave Search + SEC EDGAR` badge, `Leaves this host`, `Stays local` public vs private pre-flight blocking copy, `0` stale `Yahoo Finance`/`OpenAI`/`CP-DR`/secret strings, `0` console errors, `0` failed network requests across 36 requests, `0` layout overflow).
  - Mutation testing (`mutmut 3.8.1` offline in `/tmp`): `handoff.py` leak blocker `129/135` (95.6%, 100% non-equivalent killed); `pdf_extract.py` validators `78/85` (91.8%); `research/plan.py` `376/527` (71.3%, `0` survivors on `_question_covered`).
  - Reviews & tournaments: `mx-advisor` plan critique (8H/5M/1L all accepted in Rev 2); PR 1a `mx-precise` + `mx-adversary` + `confidence-review` + `rewrite-tournament` + `mx-architect` **PASS (`0H/0M/0L/0I`)**; Task 1b.1 `mx-precise` **PASS**, `mx-invariants` **PASS**, `mx-adversary` M2-R2/M5-R2 resolved & exotic inline-backtick comment span `M2-R4` parked by owner ruling (2026-11-29); Task 1b.2 `mx-precise` **PASS (`0H/0M/0L/0I`)**; PR 1b `confidence-review` **PASS (`0` defects)**; PR 1b `rewrite-tournament` applied Challenger A on `research/plan.py` (kept incumbent on `cpos.py`); whole-branch combined PR 1 `mx-architect` `adversarial-reviewer` caught M-1 (`context`/`.html.jsonl` filename false-positive) + Low prompt wording, fixed with TDD (`/tmp/probe_pr1_arch_filename_blocker.py` exit 0), and scoped re-review **PASS (`0H/0M/0L/1I`)**.
- Not verified: live HTTPS/API calls to Brave, Tavily, SEC EDGAR, external PDF hosts, or live Copilot CLI model turns (`--live`, deferred to post-PR-4b Ruling R3); Linux kernel `RLIMIT_AS` enforcement (macOS XNU skips `RLIMIT_AS` below dyld cache; `RLIMIT_CPU`/`RLIMIT_FSIZE`/per-page `ru_maxrss` verified); Windows subprocess limits; full weekly pytest/Vitest suites; rebase/merge onto newer `origin/main` PRs #191–#193 (`239de051f`, touching `inbox/runs.py`, `run_start/submissions.py`, `VERIFICATION.md`, and `tests/test_update_library.py`).

## 2026-11-29 — Work-PC PDF/OCR stack (`pypdfium2`), Priority 1 PDF speedups, stdlib `.pptx`, and OCR benchmark

- Base `origin/main` (`239de051f`), branch `local_ocr_performance` (temporary `direct-http-testing` opt-in fully reverted before PR — zero diff on `adapter.py`, `copilot_adapter.py`, `cpos.py`, `test_adapter.py`; `docs/work-pc/WORK-PC-INIT-PROMPT.md` and `docs/audit/**` untouched).
- **Decision record & work-PC setup:** Recorded `docs/rulings/2026-11-29-work-pc-pdf-stack.md` and `docs/work-pc/WORK-PC-PDF-OCR.md` (linked from `docs/work-pc/README.md`). Pinned `pypdfium2==5.15.2` (BSD-3-Clause / Apache-2.0, zero transitive Python deps) under `[project.optional-dependencies] work-pc` in `pyproject.toml` and `uv.lock` (`uv sync --locked --extra work-pc`); core `[project] dependencies` and `apps/issuer-library/packaging/runtime.py` `PINS` remain unchanged.
- **Production PDF/OCR stack (`src/deploy_vii/pdf_text.py`, `preparation.py`, `handoff.py`):** Added single-pass `pdf_page_text` + `_has_form_xobject` and `pdf_cover_pages` (`cover_only` in `read_documents`), thread-safe `_PDFIUM_LOCK`-serialized `pypdfium2` extraction with automatic `pypdf` fallback, fail-closed encryption checks (`FPDF_GetSecurityHandlerRevision != -1`, `err_code in (4, 5)`, `is_encrypted`, `raise_pypdf_error`), strict byte/page/char/stream caps (`MAX_PDF_BYTES=50 MiB`, `MAX_PDF_PAGES=2,000`, `MAX_PDF_TEXT_CHARS=25,000,000`, `MAX_TABLE_COLS=64`, `MAX_TABLE_CELLS=20,000`), incremental-budget `lines_to_markdown`, shared `has_usable_page_text` parity across `pypdfium2`, `pypdf`, `preparation.pdf_page_text`, and `_read_pypdf_cover`, page-preserving `filter_relevant_pages`, and non-mutating `ocr_numeric_warnings` appended in `_Ocr.page()` (`section-sign-currency`, `colon-in-number`, `dot-thousands-currency`).
- **Stdlib `.pptx` & web UI (`src/deploy_workflow/pptx_text.py`, `cpos_launch.py`, `run_expectations.py`, `web/`):** Added streaming stdlib ZIP/XML `.pptx` extractor (OPC whitelist, bounded charts, 1-page-per-slide `MAX_SLIDE_CHARS=32,000`, `.importlinter` wired) and connected web support in `intake.ts`, `plain.ts`, `Calendar.tsx`, and `forecastData.ts` (`pptx?`/`jsonl?` in `FILE_NAME`).
- **Offline & authorized live benchmark evidence (`tools/ocr_benchmark*.py`, retained in scratch):** Offline root-cause fixes (`pdfplumber` `x_tolerance=1.5`, Docling `do_ocr=False` + compact Markdown tables, dot-leader table retention, Unicode dash/quote scoring). Real-PDF production `handoff._pages` with `pypdfium2==5.15.2`: TDG 10-K (160p) `0.311s`, Caesars 10-K (195p) `0.664s` (`23.6×` faster than `pypdf`, `100/100` golden recall, `83/83` negative-sign preservation, `read_documents == prepare` parity `True`). Authorized live OpenAI `sol-medium` 3-arm TDG benchmark (`CP-0..CP-1D`, `--web-lookup off`; scope caveat: `context.json` `"cutoff": "2024-09-30"` segregated the 2024-11-07 10-K as post-cutoff across all 3 arms): `pypdf-baseline` `$3.52` / `48.1m` (`14/30` golden), `pypdfium2-md` `$2.92` (`-17.1%`) / `31.9m` (`-33.6%`, `13/30`), `ocr-relevant-text` `$2.64` (`-24.9%`) / `33.2m` (`-30.9%`, `19/30`), zero CP-1 check issues across all 3 arms. No further paid calls after user confirmation.
- **Gates, browser proof & reviews (candidate `8ea2e194c`):**
  - `uv lock --check` → exit 0; `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 finding(s) in 15 changed file(s), 9776 line(s) in scope`, `0` suppressions); `quality_gate.py --checks imports` → exit 0; `gitleaks_tracked.sh` & `BASE=main gitleaks_pr_history.sh` → exit 0 (`no leaks found`).
  - Targeted Python tests: `1,273 passed, 1 skipped` (`test_pdf_text.py`, `test_pdf_reading_order_fallback.py`, `test_pdf_form_text.py`, `test_pdf_fast_detect.py`, `test_react_sources.py`, `test_ocr_benchmark.py`, `test_cpos_launch.py`, `test_repo_rules.py`); simulated non-`work-pc` fallback (`sys.modules['pypdfium2'] = None`): `146 passed, 1 skipped` (only `test_extract_pdf_pages_with_real_pypdfium2_table_cover_and_form` skipped via `pytest.importorskip`); `checks.yml` & `weekly-tests.yml` updated to `uv sync --locked --group dev --extra work-pc`.
  - Web & live browser proof: `eslint`, `prettier`, `tsc --noEmit`, `knip`, `fallow@3.8.1` (`0 issues`), `duplication` (`<= 3.0%` after deduplicating `console.warn` spy in `plain.test.ts`), `npm audit --omit=dev` (`0`), `vitest` (`691` files / `10,541` tests, `97.01%` stmts), `test:scripts` (`84/84`), `build`, `test:file:gates`, and live `npm --prefix web run proof:connected` in Google Chrome `158.0.8127.88` and Microsoft Edge `158.0.4370.45` (`2/2 pass`) all exited 0.
  - Reviews: `mx-advisor` plan critique (4 findings applied), `mx-precise` PASS on Tasks A & B, `mx-adversary` security audit PASS (`H=0/M=0`), branch `confidence-review` & post-edit `rewrite-tournament` (incumbent held), whole-branch `mx-architect` `adversarial-reviewer` (M1/M2/L1/L2 fixed across 2 rounds with TDD & probes exiting 0; final scoped re-review **PASS `H=0/M=0/L=0/I=1`**).
- Not verified: Windows work-PC native runtime (`pypdfium2==5.15.2` Windows wheel, Tesseract 5.5.0, Poppler); full weekly Python suite and `@pytest.mark.live`/`@pytest.mark.browser` tests; `tests/test_cpos_launch.py:4257` (`CPOS_RETAINED_DIRECT_RUN` unset); live Chrome rendering of a `.pptx` upload beyond Vitest/jsdom and `proof:connected` synthetic workflow; standalone `bandit`/`pip-audit` CLIs locally; GitHub Actions runner execution prior to PR push.

## 2026-11-28 — Institutional voice, prose/fidelity checks, calc verifier, and host-session provenance

- Base `origin/main` (`959b3232c`), branch `swarm_tone_analysis_reports` (owner approval 2026-11-28, items 1–4; offline only — no paid provider calls, no swarm run, `docs/reuse/selected-methods/` untouched).
- **Slice 1 (ruling + `prose_checks.py`):** Recorded `docs/rulings/2026-11-28-institutional-voice-and-prose-checks.md` (cross-referenced from `2026-11-11-reader-and-issuer-report.md`). Extended Check 8 (eighth-point 3-decimal coupons `6.375%` only with `%`, `mm` currency scale, enumerated operational units), Fidelity Check (scale-equivalent shorthand `$29.5bn` against held millions/table headers and coarser 1-decimal display rounding in reader passages only; `key_figures_issues` stays exact; non-zero never rounds to zero; non-value columns & years/dates/refs excluded from scale inference; unary minus before currency handled in `_is_amount_alone`), and Check 11 (bans legacy textbook headings `Porter's Five Forces`, `PEST`/`PESTEL`/`PESTLE`, `SWOT`, `Overall credit view` under `## Findings`).
- **Slice 2 (pre-`METHOD_MARK` prompts):** Updated `PROSE_PASSAGES`, `_VOICE_HEAD`, `CP0_BLOCK`, and `CP6A_BLOCK` and added `CP2_PROSE_SCOPE_BLOCK` (folds Steps 5A–5B substance into `Key findings`, `Business and operating leverage`, `T2.10`; bans 5A–5C/Step 13 headings) and `CP3_DESK_VIEW_BLOCK` (Conditional Desk View) strictly before `METHOD_MARK`. Recomputed `CP4_DEEP_EXECUTED_SHA256_AT_39F1803` and updated 3 exceeded `INSTRUCTION_BUDGET` ceilings (`earnings_update`, `lite_credit_assessment`, `short_snapshot`) to exact measured totals.
- **Slice 3A (`calc_checks.py` + `.importlinter`):** Added pure stdlib (`ast` + `Decimal`, zero `eval()`) `## Calculations` arithmetic verifier in `.importlinter` layer 5 wired into `cpos_launch.checker()`. Validated read-only across all 8 in-repo fixtures (0 issues) and 752 real swarm handoffs (0 crashes, 0 false positives on descriptive/chained rows, real sum/rounding/zero-truncation errors caught).
- **Slice 3B (host-session provenance):** Exposed fail-closed `run_execution_mode` in `library_index.py`, propagated `executionMode="host-session"` only for host-session runs in `update_library.py` (keeping `/connected/library` and live/synthetic snapshots byte-identical), and rendered `"Host session · no independent QA"` in `FactChips` (`ReportLibrary.tsx`) and printed purpose report `qualifiers` (`export/reportExport.tsx`) using `DESIGN.md` warning tokens (`#9A3412` on `#FFF7ED` / `#FED7AA`).
- **Verification & Fidelity Scope (offline candidate build, zero paid calls):**
  - `uv run python tools/quality_gate.py --base origin/main` → exit 0 (`0 findings`, import contracts clean).
  - Targeted Python suites: `test_prose_checks.py`, `test_citation_chips_and_fidelity.py`, `test_calc_checks.py` (539 passed after confidence-review fixes), `test_cpos_launch.py` (1,126 passed, 1 skipped), `test_cpos_register_scope.py`, `test_quality_gate.py`, `test_library_index.py`, `test_methodology_selection.py`, `test_repo_rules.py`, `test_cp2_scorecard.py`, `test_react_publication.py`, `test_react_frontend.py`, `test_react_performance.py`, `test_react_runtime_identity.py` (all exit 0).
  - Web gates: `eslint --max-warnings=0`, `prettier --check`, `tsc --noEmit`, `knip`, `duplication`, `npm run build`, `node --test "scripts/*.test.mjs"` (84/84), Vitest (6 files, 171 passed), `fallow@3.8.1 dead-code --root web --no-cache` (0 issues).
  - Real-browser proof (candidate build on isolated `/tmp/cos-host-proof` fixture with `host-session-run` + `live-control-run`): `browser` subagent verified visible warning chip on `#overview` and `#deliverables` and absence on `live-control-run` across `1440×900`, `1280×800`, `1024×768` (0 console/network errors); `docs/design/preview/check-render.cjs --widths 1440,1280,1024` exited 0 (`9/9 ok`, `no failures`); visual inspection & Impeccable critique clean.
  - Reviews: `mx-advisor` plan critique (4H/4M/2L all ruled), per-slice `mx-precise` reviews (all PASS `H=0/M=0/L=0`), branch `confidence-review` (3 confirmed edge bugs patched with TDD), post-edit `rewrite-tournament` (incumbent held), whole-branch `mx-architect` `adversarial-reviewer` (initial `H=0/M=2/L=4/I=2`: ReDoS, unary-sign double-negation, `_is_note_on` minus-currency, and `DecimalException` comments fixed with TDD; scoped re-review **PASS `H=0/M=0/L=0/I=0`**).
- Not verified: live paid LLM runs or EDGAR swarm pass against the updated prompts (explicitly excluded); `test_credit_screening_pathway.py` pre-existing byte-pin drift on `origin/main`; full weekly pytest/Vitest suites; standalone `complexipy` CLI (not installed; McCabe `C901 <= 15` checked via `tools/quality_gate.py`); cross-checking `completion["module_execution"]` against `live/calls.jsonl`.

## 2026-11-28 — Outstanding slices integration (D-06, D-07, D-08, D-09, D-09a, D-150-CI)

- PR #150 (`2fd2b9a3`) and PR #184 (`fa3301cb2`, Gemini settings, static frontend retirement, React
  Fallow cleanup) passed 4/4 GitHub CI checks and merged into `main`.
- Office HTTPS proxy (`e0df02b1` / D-06), hosted Signal logging (`7e79650c`), reporting-currency
  Chrome proof (`0a540159`, adapted after static frontend retirement), Copilot Opus `2.39`
  bytes/token + reader overrun recording (`c596d2f2` / D-08 & D-09a Option 1 keeping `1x` holds),
  per-run Sector RV Bloomberg refresh adapter (`08e23c23` / D-07), and docs reconciliation
  (`fdb7f382`) integrated cleanly on `main` (`f42427ae`, after #186).
- Combined verification (zero paid calls): `tools/quality_gate.py` 0 findings, `gitleaks_tracked.sh`
  0 leaks, 2,471+ targeted pytest passed (incl. 5/5 Chrome GBP/CHF proofs, 19/19 repo rules, 36/36
  Sector RV refresh), `web` lint/format/typecheck/unused/duplication/build and 84/84 script tests
  passed, and live Run Start browser verification confirmed non-blocking `run:sector-rv-pending-refresh`.

## 2026-11-28 — Fallow duplicate exports after PR #150, and a correction to the entry below

- PR #150 added two exports whose names other files also export, so `fallow dead-code --root web`
  reported two duplicate pairs on main `549fa926`. Renamed `changes/model.ts` `stated` to
  `statedReason` and `moduleRecordsModel.ts` `statedGap` to `statedGapLabel`, with their callers
  and tests; behaviour and the `pathway` argument are unchanged. Fallow reports 0 issues.
- Correction to the PR #184 entry below: its figures were measured on `06e1c997`, before main
  (PR #150) was merged in. On the merged code, `test:file:gates` was killed at its 300 s limit on
  macOS after `/signal/main/settings/digests` (it is not in PR CI); Vitest under full parallel
  load passed 688 of 690 files, the two timeouts being in files the PR did not change. The
  post-merge review found the passport test importing the deleted browser module (fixed in
  `fa3301cb`) and this record's early claims.

## 2026-11-28 — Gemini settings, static frontend retirement, and React Fallow cleanup

- Base `origin/main` (`06e1c997`), branch `gemini_model_settings`.
- Added Gemini/Antigravity project settings (`GEMINI.md`, `.agents/agents/mx-*.md` synced with `~/.gemini/config/agents/`, `.agents/hooks.json` + `.agents/hooks/lint_edited.py` with fail-closed validation and external-symlink rejection, `client="gemini"` in `tools/dev_ledger.py`, updated `AGENTS.md` and `docs/superpowers/specs/2026-11-27-dev-coordinator.md`), verified by `tests/test_gemini_hooks.py` (22 passed, added to PR CI `fast-tests`), `tests/test_dev_ledger.py`, `tests/test_repo_rules.py`, and `diff -rq -x 'cavecrew-*' ~/.gemini/config/agents .agents/agents`.
- Retired the outdated static issuer-library frontend (`apps/issuer-library/credit_os/web/`, 27 orphaned `tests/browser_cdp_*` / `tests/browser_probe_*` scripts, and static-only Node/browser tests and CI entries), extracted shared headless Chrome helpers (`tests/browser_helper.py`), and preserved all active Python publication/packaging/React runtime paths (`test_model_shell_browser.py` 10 passed in Chrome, `test_issuer_library_packaging.py`, `test_package_react_windows.py`, 1,717+ targeted Python tests + `test_cpos_launch.py` 1,123 passed).
- Resolved all 16 `fallow dead-code --root web` findings (plus `MONITOR_GROUPS` for `knip`) with zero inline suppressions: `fallow dead-code --root web` reports 0 issues, `knip` 0 issues, ESLint/Prettier/tsc/duplication/build passed, Vitest `594/594` files (`9,877/9,877` tests), `test:scripts` `82/82`, `test:file:gates` passed.
- Clean-tree live browser proof (`CREDIT_OS_REQUIRE_CLEAN_SOURCE=1 npm --prefix web run proof:connected` and `CREDIT_OS2_DASHBOARD_PROOF=proof-artifacts/dev-dashboard node web/scripts/dev-dashboard-proof.mjs`) runs against the clean committed candidate `HEAD` in Google Chrome `158.0.8127.88` and Microsoft Edge `158.0.4370.45`, binding `source_commit`/`gitCommit` to the exact tested commit SHA in gitignored `proof-artifacts/`.
- Quality gate (`tools/quality_gate.py --base origin/main`): 0 findings across all changed Python files; `gitleaks` passed (`no leaks found`); independent `mx-precise` review + re-review passed (0 open High/Medium/Low).
- Not verified: `tests/test_reporting_currency_proof.py` fails on a pre-existing `origin/main` CP-1 fixture check (`T4.18 Asset type must appear in exactly one column.`); live Antigravity runtime hook firing; Windows packaging execution on Windows; full weekly pytest suite.

## 2026-11-27 — Signal reservation and paid write follow-up

- Independent review of `016302d3` found a stale worker could reserve after its claim had been
  recovered and a paid write fault could allow a manual retry before the next slot. Both new
  cases failed first with two SQLite connections and fake models. The repair checks ownership in
  the transaction that reserves the call and records paid storage faults at the planned story
  mark. 163 targeted tests passed, including the request handler and recovery tests. No live call.
- Review of `9a2078f2` found that an unsettled call or an unwritten failure receipt could still
  release a manual slot early. The two follow-up regressions failed first with synthetic model
  replies and SQLite faults. The repair keeps unsettled calls held and applies the post-call
  storage recovery to failure receipts. The fallback records the original trigger and planned
  story scope. 165 targeted tests passed, including the loopback request and hosted Signal paths.
- Exact-candidate review of `891e0403` found an unsettled call could still allow another digest
  call in the same pass past the per-pass limit, and CI reported two `Coverage.detail.test.tsx`
  failures after `main` made Monitor the default Coverage view. `ai_digest.Writer.draft` now stops
  further calls for the pass on `SettlementFault` (146 targeted Signal and repo-rules tests plus
  the changed-code quality gate passed), and `Coverage.detail.test.tsx` selects `?view=matrix`
  (eslint, prettier, tsc, and 35 Coverage tests passed). No live call.
- Adversarial audit of `fdd43c3c` found `ai_call.charge` did not catch `BudgetError` from
  `exact_sum`, non-SQLite post-reserve exceptions in `ai_call._settle` bypassed `SettlementFault`,
  `Coverage.detail.test.tsx` used substring focus assertions, the claim-retention test probed at
  `CALL_BOUND` rather than past it, and unrecordable post-claim failures landed in `left_due`
  instead of `held`. All five were fixed test-first, re-verified by scoped adversarial review
  (0 findings, 573 Signal pytest tests, 36 Coverage Vitest tests, quality gate 0 findings), and
  re-proved in real Chrome and Edge (`proof:connected`). No live call.

## 2026-11-27 — Sectioned review integration against main

- Combined draft `686d9837` with main `06e1c997`. Resolved twelve conflict paths. Kept main's
  Foundation comparison rules, Colour legends and Signal claim ownership, and the draft's evidence
  filtering, pathway labels and digest failure isolation.
- Owner decisions D-04 and D-05. Refuse new manual requests during a digest claim. A failed write
  advances the story mark only through the planned scope. The 113 ownership, recovery, concurrent
  SQLite and digest scope tests passed. The browser web changes passed TypeScript and 487 focused
  tests covering Foundation and Signal forms. This evidence uses fixtures. It records no paid run.

## 2026-11-27 — Outstanding-work baseline

- On main `06e1c997`, all 190 CP-2 scorecard tests and the reported Signal run-once regression
  passed. The former is covered by the heading-plus-tag test merged in #122. Signal used pinned web
  dependencies and the signed-in loopback test app.
- The five synthetic GBP/CHF reporting-currency cases stopped during CP-1 acceptance because T4.18
  lacked the required Asset type column. Browser assertions remain pending. All three inherited
  nightly failures reproduced. Two pin missing rulings and one pins the former three-key contract.
- Draft #150 at `686d9837` had four green checks. The merge trial against `06e1c997` found twelve
  conflicts. These results establish baseline scope only.

## 2026-11-27 — Coordinator activity timeline

Live Chrome and Edge exercised rejection, same-attempt recovery, refresh and retained drafts.
The coordinating Codex chat received the native review. Claude start/stop used fixtures because Claude Code was signed out.

## 2026-11-27 — Development coordinator and dashboard

- Real Chrome and Edge on the local dashboard verified the run selector, ranked decisions,
  decision details, reply drafting and copying, worker status, and unchanged ledger state.
  Impeccable review of desktop and mobile led to a hidden-until-focused skip link and tighter
  mobile worker columns. Fixture runs and worker decisions were synthetic.
- Retained native Codex observation verified Astra medium through the ChatGPT subscription.
  An isolated worker wrote the exact fixture and was accepted with zero reserved units.
- A disposable GitHub target blocked stale, failed and wrongly attributed proof and allowed
  the repaired tested tree. Claude subscription dispatch and production merge rules need
  separate qualification. See the development coordinator rollout plan for the pilot scope.
- The review repairs cover stale approvals, mismatched task and candidate evidence, canary
  rollback, worker deadlines, and preservation of explicitly revalidated work.
- The Windows ZIP retains the independent build manifest and hashes the same archived sources
  when packaged and extracted on different hosts.

## 2026-11-27 — Foundation and Signal integration

- Ported the focused follow-up from `ecc60c58` onto `cb0a438f`. Foundation kept only the data and chart changes needed for like-for-like comparisons and the previously approved Segments and Periods cases.
- Foundation and Modules used older TransDigm CP-1 data and synthetic cases for units, zero and gaps, and like-for-like comparisons. PR review added cases for equivalent, opposing and unrecognized swap scopes, source locators in Evidence, and comparable segment sales alongside mixed EBITDA.
- Signal used synthetic DOM tests for draft ownership across Settings tabs. Two SQLite connections checked late results, recurring recovery after restart or a busy write, queued requests, and reservation ordering when a model call starts after the digest claim.
- Not verified: live issuer or provider execution and the weekly full Python suite.

## 2026-11-27 — Event timeline interaction fidelity

The synthetic EventLane suite passed all 45 tests, including a marker click that focuses its row
and hover in both directions. The change only shares the four event handlers for enter, leave,
focus and blur. The marker and row still receive their own activation callbacks.

## 2026-11-27 — Sign-in parked Low and Info batch (after slice 6)

- Scope: 19 of the 29 parked sign-in Low/Info rows still open on `main` at `f300698c`, gathered
  from the slice 1 to 6 reviews and `docs/TODO.md` item 24. Accounts: a joiner-only name is no
  name (sign-in refused, not a 500); the reserved display name ignores case and joiners;
  `open_db(create=False)` never creates a folder or `accounts.db` (read-write URI open); NFC
  before analyst-name derivation; `--accounts-dir` also after the group; one CLI helper.
  Gate: no request re-creates a deleted store (the gate and all six `auth_routes` openers; 500,
  start-up still creates); a quoted or escaped session cookie is no session; the start-up
  inside-root check survives a vanishing path and stops if the shared folder goes; one public
  denial text and role set. Run start: a signed Submit with no summary says so; a digest-less
  signed summary shows the approval error first.
- Left out, with reasons in the plan: the folder named in the missing-store message, grapheme-safe
  cuts, the gate's clock, two structural rows for the next phase sweep, in-flight demotion (plan
  ruling), older builds reading `account_id`, and the owner rows (TODO 15, 23, 25, store
  ancestors, standing portfolios, duplicate analyst names, lockout window, scrypt under the lock).
- Tests: test-first per row; simulations are labelled (a case-variant spelling on Linux CI, a
  concurrent delete, Linux `listxattr`); the 403-close and start-up-order tests characterise
  existing behaviour. The digest-less summary message's component test is its fidelity check
  (scope: the signed Review step's error text).
- Checked on macOS: the accounts, auth, React, run-start, inbox and Signal suites, 3,335 passed;
  the one failure, `test_signal_settings.py::test_run_once_now_with_stories_in_scope_writes_no_issue_and_says_why`,
  fails identically on unchanged `main` (owner). The quality gate, import contracts and the web
  lint, format, typecheck, unused, duplication and build steps exited 0.
- Reviews: plan critique (Opus 5.5 xhigh, Fable limited) 3 High and 8 Medium, applied to the
  briefs; three task reviews passed; confidence review and rewrite tournament (one CLI helper
  merged); security review 1 Medium (a test failing on Linux CI) and pre-merge review 1 Medium (a
  test plugin replacing a shared fixture in the weekly run), both fixed and re-reviewed with
  their probes exiting 0. Two fix rounds.
- Not verified: Windows (`as_uri()` read-write open), a real Linux run (simulated), the weekly
  full suite, and the Signal settings failure's cause.

## 2026-11-26 — Sign-in slice 6, run preparation and submission by profile

- Slice 6 is stacked on draft #133 at `ee4f5e9b`. With sign-in on, a Reader opens Start a run
  read-only and gets a fixed 403 on the 12 preparation and submission method/path pairs before any
  body, file or scheduler work. An Analyst or Admin prepares and submits.
- The analyst name comes from the account (given name and family initial, `Eric G`) or an Admin
  override (`POST /auth/accounts/{id}/analyst-name`, `accounts analyst-name`), never from the
  request. A name that cannot be derived refuses summary and Submit with `an Admin must set your
  analyst name`. Account-store migration 2 adds the override; migration 1 is unchanged.
- A signed-in summary binds the account and name into the issued approval, checked under the
  submission lock before sealing and again when the record is built. The accepted record stores
  `account_id`, which the activity script, connected projections and Teams cards leave out.
  Sign-in-off behaviour, the approval digest and the caps are unchanged.
- macOS runs on `c4dcc67c`: 1,260 Python tests (auth, accounts, run start, inbox, repo rules),
  4,958 connected web tests, the quality gate with zero findings, four import contracts, web lint,
  format, typecheck, unused code, duplication and build, all exit 0. Three legacy off-mode stress
  tests start six to eight threads and stay unedited (owner).
- On a local merge with `main` at `f3e13da2` (no conflicts), a signed Analyst's Custom CP-4 +
  CP-4D request was accepted at USD 9 with the CP-4B dependency and `Eric G`, and 376 run-start
  and Custom tests passed.
- Desktop fidelity used the built app, a real account store outside `--root` and the pinned MSAL
  loopback provider, in Chromium at 1024, 1280 and 1440 px. Reader saw guidance only and made no
  intake request. The Analyst had no name field, reviewed as `Eric G` and queued one run with that
  name and account. The unnameable Writer was refused, then queued as `Eric MG` after a real Admin
  override. No layout, console or HTTP findings; 399 requests, all loopback; no credential value in
  421 app log lines. The harness peaked at 11 threads against a bound of 16 for this browser proof
  only (owner, 2026-11-26).
- Reviews: task and ordering reviews with fixes (Codex session); confidence review; rewrite
  tournament kept `issued_approval` and the `StartRun` view; changed-update sweep found no defect
  and sends two structural rows (`StartRun.tsx`, `submissions.py` length) to the next phase sweep;
  `mx-adversary` passed with 1 Low and 4 Info; the pre-merge adversarial review passed on Opus 5.5
  (Fable limited) with 3 Low and 3 Info. Lows and Infos are parked for the batch after this slice.
- Not verified: draft CI, native Windows, real Entra and work-PC deployment.

## 2026-11-26 — Sign-in slice 5, browser Admin actions

- Slice 5 is stacked on draft #131 at `7fd98c58`. The new routes cover source approval and pause,
  thread, comment and group moderation, account disable and profile changes. Signal uses its
  existing request-start authorization and moderation operations. The account mutations re-read
  the enabled Admin inside the same write lock as the last-Admin guard, write and summary read.
- Reader and Analyst can inspect the signed-in Sources and Accounts views. Analyst still has the
  source proposal action. Account rows expose the safe summary and `Last recorded sign-in` from
  the newest retained `sessions.created_at`. The internal `sessions.last_used_at` also represents
  sign-in time under write-free lookup. The old Signal name editor and write are retired. The
  existing CLI retains moderation actions and authority over the AI cap.
- The real concurrent disable and demotion tests each leave one enabled Admin and deny the stale
  actor. A forced SQLite summary failure returned 500 and rolled back the write. All five Signal
  routes deny a later request after demotion and disable without changing Signal rows. The local
  MSAL credential-log test exercised passcode promotion and Admin mutation with positive access
  logging and no passcode, session or Entra credential values in the captured log.
- Browser regressions cover denial, cascade confirmation, role changes and snapshot compatibility.
  An ordinary authenticated 401 clears the held snapshot immediately. A successful passcode
  promotion queues one snapshot read on the same page. The Accounts table updates its cached
  rows across a role change and its named scroller owns the keyboard-accessible overflow.
- Targeted macOS runs passed 289 Signal and application tests, 134 account tests after the guard
  rewrite, 398 Signal web tests and 158 focused browser tests after the profile refresh fix.
  The Python gate reported zero findings and all four import contracts passed. Web lint,
  formatting, type checking, unused code and duplication checks passed.
- Precise, ordering, defensive and architecture reviews passed. GPT handled the advisor and
  architecture reviews with the owner's approval after Opus 5.5 xhigh OAuth expired. The
  confidence review and changed-update sweep closed the stale controls and layout issues. The
  rewrite tournament kept the live reducer and made the account guard's existing count explicit.
- Desktop fidelity used the built app, separate local accounts and Signal stores, and the pinned
  MSAL loopback provider. Chromium captured Sources and Accounts for Reader, Analyst and Admin at
  1024, 1280 and 1440 px. The 1024 Accounts region scrolled 124 px by keyboard to expose every
  profile trigger. The long display name, sign-in label, account profiles and blue focus treatments
  were inspected. Reader and Analyst controls matched their permissions.
- The browser promoted a Reader to Admin in the same document, changed an Analyst profile, and
  verified the deliberate last-Admin 409. It approved source 6, removed comment 4, removed thread 2
  and cascaded the remaining threads with group 1. Independent SQLite queries confirmed each
  change. The removal text accurately applies to both author and Admin actions. Browser traffic
  stayed on loopback. The expected 409 produced Chromium's resource notice.
- Not verified: draft CI, native Windows, real Entra and work-PC deployment.

## 2026-11-26 — Sign-in slice 4, Signal account identity and store upgrade

- Scope is slice 4, stacked on draft #129 at `d778e9ab` and earlier slices. Signal uses the
  application gate's Account and maps Reader, Analyst and Admin to reader, writer and owner.
  The typed cookie and `signal users add` are retired. Signed-in `POST /api/me` returns 405
  with `Allow: GET` and no cookie. All 40 formerly named routes return `401 sign in first` when
  sign-in is off, including with the retired cookie. The unsigned status and snapshot responses
  remain available. The forbidden import contract covers accounts depending on Signal.
- Signal schema v9 preserves scripts 1–8. An existing v8 store gets a verified standalone
  `signal.db.before-accounts` under the write lock. An older admitted store reaches v8 first.
  After the durable copy, children are removed before parents and version 9 is marked in that
  transaction. A fresh store gets no copy. Tests exercised overlapping openers, committed WAL
  data, invalid and stale copies, actual partial `backup()` failure, and retry after verified
  publication with the same bytes, device and inode. Earlier scripts and the v8 hash match.
- Independent before, after and backup queries verified the exact retention set, including AI
  ledger, settings, filing and market data, and `before accounts` on retained creator fields.
  The owner's approved exception removes a logo row only with its deleted news-kind proposal.
  That row remains in the verified backup. A retained foreign-key reference aborts the upgrade.
- Three broad macOS groups passed 2,459 offline tests. After the final backup comparison
  refinement, 55 focused migration, store and digest tests passed. A full loopback MSAL flow
  exercised Signal and passcode promotion, with positive log controls and no credential values
  in captured logs. The existing deny-by-default, 64 KiB body, short body, origin and visibility
  controls passed. The changed-code gate and all four import contracts passed.
- Confidence review, post-edit rewrite tournament and changed-update sweep ran. The digest
  verifies actual SQLite row IDs and metadata. Task, ordering and defensive security reviews
  passed. GPT handled advisor and pre-merge architecture after the Opus 5.5 xhigh OAuth expired,
  with owner approval. The pre-merge review confirmed the existing Unicode cleaner regressions.
- Not verified: native Windows, real Entra and HTTPS deployment, and final GitHub checks on the
  draft. This draft changes no pages. The old Signal name dialog is removed in slice 5. Live use
  depends on the work-PC sign-in rollout.

## 2026-12-01 — Redo report header and pinned Changes

- Main base `6e3d952d71914d8c3102d63231730f9fdf847eb1`. Tested local code revisions are switcher
  `a5e7a321bc72b1bcd738d6e4c6235dd36c288b29`, trajectory `51ac446c428ab6196f9a1dc698c671948444f19c`
  and header `8841e7d83102f82969ef67a9e9dcc72a9a332214` on stack base `d9b0be1c4`.
- Six browser checks opened the current report’s pinned pair with the exact CP-8 verdict. Python
  checks covered older and /4 packs, cross-pathway authorization and custom scope. N-54 records
  131 Python and 573 web passes. N-55 records 96 Python and 217 web passes and twelve browser checks
  on two synthetic publications for chronology, overflow, units, missing versus zero, and source focus.
- N-57 records 263 web tests and 36 Chrome/Edge header views at 1024, 1280 and 1440 px across Overview,
  Evidence and Deliverables. The Northbridge fixture shows `As of 31 Mar 2025`, TransDigm shows
  `As of 30 Sep 2024`, and both raw responses retain their written dates. Print-format tests passed.
- Confidence and rewrite review kept the checks at the scoped publication, reused the existing date
  formatter and retained the prior design. Quality, lint, typecheck and build passed. Impeccable
  source checks returned no findings, and assembled captures were reviewed. Metered spend was USD 0.

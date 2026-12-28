## 2026-12-08 — Shaped Credit Narrative, Impeccable & Adversarial Remediation (`restore_credit_narrative`, base `8c1b80bc0` → `2110bd556`)

- **Ledger:** pr1-1a-narrative: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr1-1a-overview-fixes: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr1-1a-tracedrawer: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr1-1b-overview: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2a-bento-frame: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr2b-modules-leads: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr2c1-cp1-foundation: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c1-cp1a-to-1d: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c2-cp2-2a-2e-0: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr2c2-cp3-4-rail: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr3-news-cal-ev-chg: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr3-forecast-cp2g: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr3-report-library-polish: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr4a-coverage-risk: `agent=mx-feature model=inherit fix-rounds=0 gates-first-pass=y`; pr4a-charts-library: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr4b-start-run: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; pr4b-activity-ops: `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`; arch-fixes (H-1/M-1/M-2/L-1..L-4): `agent=mx-feature model=inherit fix-rounds=1 gates-first-pass=y`.

## 2026-12-08 — Unified `both` sweep (`app_performance_optimization_sweep`, section `app`, base `799803503` → `33f7ba94f`, reconciled with `origin/main` `36c44d80d`)

- **Ledger:** A1: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; A2: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; A3: `agent=mx-feature model=pro fix-rounds=0 gates-first-pass=y`; B1 (incl. Recharts/Evidence & Low batch): `agent=mx-feature model=pro fix-rounds=3 gates-first-pass=n`; B2: `agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y`; B3: `agent=mx-feature model=pro fix-rounds=1 gates-first-pass=y`.

## 2026-12-08 — Last items B1b (#582): RV header search (F1, F10, AK-F9), v3 consumers, D437 Loans refresh guard

- B1.2: agent=mx-feature fix-rounds=0 gates-first-pass=y. B1.3: agent=mx-feature fix-rounds=0 gates-first-pass=y. D437 guard: agent=mx-feature fix-rounds=0 gates-first-pass=y.

## 2026-12-06 — #478 Lows 1–5 and the v2 screen PUT route (PR #490)

- **Ledger:**
  - v2 PUT route: agent=mx-feature fix-rounds=2 gates-first-pass=y (round 1 Medium: v2 skipped the v1 level rule,
    and errors lacked the spec envelope; round 2: `currentRevision`, from the owner's ruling on that Medium).
    model=sonnet effort=medium cost=subscription.

## 2026-12-05 — PR Manager Queue Resolution: 65 Original PRs + #435 + #437 (M-1–M-24)

- **Ledger (key fix-round counts):**
  - `#430` `agent=mx-feature model=pro fix-rounds=2`, `#408` `agent=mx-feature model=pro fix-rounds=2`
  - `#432` `agent=mx-feature model=pro fix-rounds=4` (M-9 authorized)
  - `#365` `agent=mx-feature model=pro fix-rounds=3` (2 pre-reconcile + 1 reconcile M1)
  - `#437` `agent=mx-feature model=pro fix-rounds=1`, `#346` `agent=mx-feature model=pro fix-rounds=1`
  - `#424` `agent=mx-feature model=pro fix-rounds=3` (`mx-autonomous` Round-3 plan + fresh `mx-feature`, plus 1-line CI `caplog` filter)

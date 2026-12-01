Written by mx-architect (Fable 5.2, high), 2026-12-01.

# S7 Module data — stage contract

Rulings: G-29 (a working-capital line so cash conversion reaches FCF; EV, equity and cash for
the capital structure; quarterly and LTM columns) and G-28's data (which period kinds a run
holds). You change what modules are asked to write and how the page reads it. You draw nothing:
S3 lays the cards out. No provider is called and no paid run is made; the new output is proved
on the no-cost proof handoffs and on fixtures. You are a session controller: you dispatch
`mx-*` agents and write no code.

Branch `design/s7-module-data`. Report `docs/superpowers/design-grill/reports/S7.md` on that
branch. Base `design/base` (`cb32b513d` when written; paths confirmed there unless marked).

## First step

1. `git fetch origin`. Confirm you started from `design/base`:
   `git merge-base --is-ancestor origin/design/base HEAD` and
   `git diff --quiet origin/design/base HEAD` both exit 0. If you started from `main`, run
   `git switch -c design/s7-module-data origin/design/base` and say so in the report.
2. Confirm the batch tip named in your start prompt (`9e5ee278e` when written) is in
   `design/base`: `git merge-base --is-ancestor <tip> origin/design/base`. That tip changed the
   Forecast "Debt maturing" chart; you touch the Forward model's contract. If the check fails,
   stop and report.
3. You are a cloud session: you load the repo's `CLAUDE.md`, `AGENTS.md` and `.claude/agents/`.
   If `gh`, a skill or a tool is missing, skip that step and name it on `Not verified:`.

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all; "Select methods using METHODOLOGY-REVIEW.md"; "Paid execution is a separate, explicit action" | session rules; how a method change is recorded |
| L3 | `METHODOLOGY-REVIEW.md` | how a selected-method revision is recorded | every contract change is recorded this way |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-28, G-29, G-13; O-9 | the rules and the open |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §3.2 items 3, 4 and 6; §1.9.5 | what modules write; the period kinds the chips take |
| L3 | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | §3.2, §1.1 | the typed output and period notation in force |
| L3 | `docs/superpowers/design-grill/03-plan.md` | §4 to §8 | landings, ownership, gates |
| L3 | `src/deploy_workflow/owners/cpos_launch_tables.py` | `COVERAGE_FIELDS` and the table checks | the typed contract you extend |
| L3 | `proof/handoffs/CP-1.md` | "T4.5 Cash flow statement", "Coverage data", "Period table" | the handoff you extend |
| L3 | `web/src/pages/connected/report/leads/foundation/foundationData.ts` | the cash ladder (`LADDER`, near line 500) | the reader you extend in Phase B |

## Dependencies and phases

**Phase A, starts at once.** The contract, the acceptance checks, the method texts, the proof
handoff, a new fixture, and one new web file of your own. It lands as **L-S7a**.

**Phase B, starts when the coordinator tells you L-S1b is on `design/base`.** S1 edits
`foundationData.ts` first (it removes the Periods card's code). Merge `origin/design/base` into
your branch, then extend the cash ladder reader. It lands as **L-S7b**. S3 waits for it.

Owner ruling and its default until ruled:

| Open | Default you build |
|---|---|
| O-9: which module writes EV and equity, on what basis, and whether it writes each class's share of EV | nothing. EV, equity and `% EV` are not added to any contract until the owner rules. Build the rest, report this as waiting, and add them in a later landing when ruled |

## Owned files

Phase A:

- `src/deploy_workflow/owners/cpos_launch_tables.py`,
  `src/deploy_workflow/credit_os/handoff_fields.py`, and their tests
  (`tests/test_cpos_launch_tables.py` and the tests your change affects)
- the module method texts for Financial foundation, Earnings changes and Forward credit model
  (their paths are not confirmed; locate them before dispatch and list them in the report)
- `METHODOLOGY-REVIEW.md` (the revision record only)
- `proof/handoffs/CP-1.md`: only the edits listed under "Permitted edits" below
- a new fixture folder under `tests/fixtures/` for the period-kinds case (name yours)
- a new file `web/src/utils/periodKinds.ts` and its test

Phase B:

- `web/src/pages/connected/report/leads/foundation/foundationData.ts` (the cash ladder's steps
  only) and its tests

## Must not touch

- Every other `proof/handoffs/*.md`. `CP-5.md` is S3's. Other sessions' answer keys read the
  proof handoffs: outside the permitted edits you change no existing value.
- Drawing code: `report/leads/foundation/CashLadder.tsx`, `ladderGeometry.ts`, `template.tsx`,
  `Foundation.tsx`, `report/Modules.tsx` and every other lead file (S3); the kit (S2); tokens
  (S1).
- `displayNumber`, `periodLabel`, `periodOrder`, `changeText`, `tone`, `basisTag`.
- The stored form of a period: CP-1's `FY2024 / 2024-09-30` cells and the Period table's
  existing columns stay as they are (acceptance and matching depend on them).
- Every file in the "must not touch until Wave 4 reports R16 done" list of `03-plan.md` §5,
  including `src/deploy_workflow/credit_os_catalogue.py` and `react_frontend/coverage*.py`.
- No launcher run against a provider. No paid execution.

## 21st.dev components

None. This session draws nothing.

## Process

### Phase A → L-S7a

1. **T1 Working capital in the contract (G-29).** `mx-feature`; `mx-precise` review.
   - `COVERAGE_FIELDS["CP-1"]` gains `working capital` (money). A module that cannot state it
     writes `Not supplied: <reason>`, as for every field.
   - Financial foundation's cash flow statement is asked for the steps of the cash conversion
     bridge, each on its own row: cash interest paid, cash taxes paid, change in working
     capital, other operating items, net cash from operating activities, capital expenditures,
     free cash flow.
   - Acceptance check (**proposed** rule; owner to confirm): where every step of a period is a
     number, EBITDA less cash interest and cash taxes, plus the change in working capital and
     other operating items, equals net cash from operating activities to within 0.5 of the
     unit, and that less capital expenditures equals free cash flow. A handoff that fails is
     rejected with the two totals named. Where a step is "Not supplied", the check does not run
     for that period and no residual is invented.
   - The Forward credit model's inputs block already lists working capital (spec §3.2 item 4);
     confirm its check requires the row or a reason, and add nothing else there.
2. **T2 Period kinds (G-28, G-29).** `mx-feature`; `mx-precise` review.
   - Financial foundation, Earnings changes and Forward credit model are asked for quarterly
     and LTM columns where the sources hold them. Each period has its kind and end date
     (`period kind` and `period end date` are already Coverage data fields). A kind the sources
     do not hold is not written; no column is padded.
   - `web/src/utils/periodKinds.ts` exports one function that returns the kinds a module's
     periods hold, as `("FY" | "LTM" | "Quarter")[]`, in that order, each once. It reads the
     written kind; where a period has no kind it reads the label through the existing period
     parser. A kind it cannot read is left out, not guessed. It imports nothing from S2. Put
     the export name in your report: S3 feeds it to `PeriodChips`.
3. **T3 Method texts and the revision record.** `mx-scaffold` where the change is a listed
   sentence; else `mx-feature`. One batched `mx-feature` review (docs). Record the
   selected-method revision as `METHODOLOGY-REVIEW.md` requires.
4. **T4 Proof handoff and fixture.** `mx-scaffold` (the values are given below). Apply the
   permitted edits to `proof/handoffs/CP-1.md`. Add the period-kinds fixture. If a web fixture
   is built from the handoff (`report/leads/fixtures/build_fixtures.py`), regenerate it and
   list every test whose expectation changed, each with G-29 named beside it.

### Phase B → L-S7b

5. **T5 Cash ladder reader.** `mx-feature`; `mx-precise` review. In `foundationData.ts` the
   ladder gains two steps between cash taxes and net cash from operating activities: "Change
   in working capital" and "Other operating items", each as written, signed as written, with
   its stated gap and reason where not supplied. The reader computes no residual and fills no
   step. Run S3's and S2's affected tests on Financial foundation to show no existing figure
   moved.

GitNexus blast radius (pasted by the coordinator before the start, if the index exists):
`COVERAGE_FIELDS`, `cashLadder`, `LADDER`, the Period table reader.

## Permitted edits to `proof/handoffs/CP-1.md`

Only these. Every other line stays byte for byte.

"T4.5 Cash flow statement" (columns `Line item | FY2023 | FY2024 | Unit | Basis | Source`; unit
`USD millions`, basis `Synthetic.`, source `annual.txt`):

| Line item | FY2023 | FY2024 | Edit |
|---|---|---|---|
| Net Cash from Operating Activities | 250 | 275 | replaces "Not supplied: synthetic" |
| Cash Taxes Paid | 45 | 60 | new row |
| Change in Working Capital | 20 | (40) | new row |
| Other Operating Items | (10) | (20) | new row |
| Capital Expenditures | (80) | (90) | new row |
| Free Cash Flow | 170 | 185 | new row |

"Coverage data": `capex` becomes 80 (FY2023) and 90 (FY2024); `FCF` becomes 170 and 185; two
new rows `working capital | FY2023 | 20 | US$m | Cash flow statement` and
`working capital | FY2024 | (40) | US$m | Cash flow statement`.

Not changed: Cash Interest Paid (125, 125); the investing, financing, net change, opening and
closing cash rows (still "Not supplied: synthetic"); EBITDA (Reported) 400 and 500; Adjusted
EBITDA (410, and "Not supplied" for FY2024); every leverage, cover, debt, cash and liquidity
figure; the Period table.

## Answer key (you write it into tests before dispatch; the implementer does not edit it)

**Contract.** `COVERAGE_FIELDS["CP-1"]["working capital"]` is the money unit. A CP-1 handoff
without a `working capital` row for a period fails the check with the field named; with
`Not supplied: no working capital line is stated` it passes.

**Reconciliation check (unit fixtures, USD millions).**

| Case | EBITDA | Interest | Taxes | Working capital | Other | Operating cash flow | Capex | FCF | Result |
|---|---|---|---|---|---|---|---|---|---|
| A | 520 | 125 | 60 | (40) | (20) | 275 | (90) | 185 | passes (520 − 125 − 60 − 40 − 20 = 275; 275 − 90 = 185) |
| B | 410 | 125 | 45 | 20 | (10) | 250 | (80) | 170 | passes (410 − 125 − 45 + 20 − 10 = 250; 250 − 80 = 170) |
| C | 520 | 125 | 60 | (40) | (20) | 300 | (90) | 210 | rejected; the message names 275 and 300 |
| D | 520 | 125 | 60 | Not supplied: not stated | (20) | 275 | (90) | 185 | the check does not run; no residual is written |

**Period kinds (unit fixtures).** Periods `FY2023`, `FY2024` → `["FY"]`. Periods `FY2024`,
`LTM Q1 2025`, `Q1 2025`, `Q4 2024` → `["FY", "LTM", "Quarter"]`. Periods `Q1 2025`, `H1 2025` →
`["Quarter"]` (a half year is not one of the three kinds). A label the parser cannot read is
left out.

**Northbridge synthetic run** (tracked handoffs after the permitted edits).

- `periodKinds` on Financial foundation returns `["FY"]`. Northbridge gains no LTM or quarterly
  period.
- The proof run still publishes: the tests that read `proof/handoffs` exit 0, changed only
  where G-29 is named.
- Financial foundation's cash conversion, FY24, read by the Phase B reader: a step "Change in
  working capital" of `($40m)`, a step "Other operating items" of `($20m)`, "Net cash from
  operating activities" `$275m`, "Capital expenditures" `($90m)`, "Free cash flow" `$185m`.
  FY23 beneath: `$20m`, `($10m)`, `$250m`, `($80m)`, `$170m`. The ladder's first level,
  adjusted EBITDA for FY24, is still "not supplied" on this run; no step is filled to make the
  bridge add up.
- Unchanged on the page: total leverage `2.80x`, net leverage `2.25x`, interest cover `4.00x`,
  cash `$275m`, undrawn `$400m`, revenue `$2,250m`, EBITDA (Reported) `$500m`, gross debt
  `$1,400m`.

## Acceptance (browser; Phase B)

On the Northbridge run, at 1440, 1280 and 1024 px (in Light, Dark and Dim once L-S1a is in):
`node docs/design/preview/check-render.cjs --widths 1440,1280,1024 --stress "/report/<run>#modules/CP-1"`
exits 0; the cash conversion card shows the steps of the key if the built card draws every
ladder step (if it does not, record that for S3 and do not edit the card); every figure in the
"unchanged" line holds; you look at the PNGs and name them in the report. The fidelity check of
`AGENTS.md` applies: each new figure drawn equals its handoff cell under spec §1.2, and the pane
shows the written value.

## Gates

`03-plan.md` §7. Per task: `timeout 300 uv run pytest <affected tests>`;
`uv run python tools/quality_gate.py`; for the web file, the affected vitest files, `typecheck`,
`lint`. Per landing: `uv run python tools/quality_gate.py --checks code` and `--checks imports`;
`uv run pytest tests/test_repo_rules.py`; the Python tests that read `proof/handoffs`
(`tests/test_cpos_launch.py`, `tests/test_cpos_launch_tables.py` and those your edit affects);
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; `gitleaks`.
Property tests (`hypothesis`) for the reconciliation check: a bridge built from random steps
passes, and the same bridge with one step changed by more than 0.5 is rejected.

## Review roles

Implementation `mx-scaffold` (T3 sentences, T4) or `mx-feature`. Task review `mx-precise`
(Opus); T3 takes the batched `mx-feature` review. `mx-adversary` on T1's reconciliation check
only: it is a calculation on money that decides whether a handoff is accepted. Never on docs,
fixtures or tests. Two Sonnet fix rounds at most, then `mx-autonomous` and a fresh `mx-feature`;
no fourth. The whole-branch review is the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s7-module-data`, pushed. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S7.md`, as its own commit at the branch tip, updated
  whenever your status changes: the method-text paths you found; the `periodKinds` export name;
  the new field names; every test whose expectation changed, with G-29 named; for L-S7a and
  L-S7b the commit range, gates with exit codes, reviews and verdicts, probe exit codes; EV and
  equity as "waiting on O-9"; ledger lines `S7-T<n> agent=<name> fix-rounds=<n>
  gates-first-pass=<y|n|n/a>`; what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. A synthetic
  proof value is labelled synthetic in the handoff, as the others are.
- No catch-all that hides a failure. A rejected handoff says why. A fail-open is allowed only
  where documented here, and it is logged.
- The answer key and the permitted-edits table are yours as controller. The implementer does
  not edit them or weaken a comparison. If one looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Keep expected values independent of production calculations (`AGENTS.md`): the tables above
  were worked by hand.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- No provider call, no paid run. No probe near an OS limit (loops ≤ 1,000).
- Every task report and the session report end with a `Not verified:` line.

Not verified: the paths of the module method texts; where the handoff acceptance checks live
beyond `cpos_launch_tables.py`; whether the built cash conversion card draws a step the reader
adds without a change to S3's files; which existing tests pin the edited CP-1 cells; that no
completed live report has this output (none is run here).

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

1. `git fetch origin`. Then, whatever branch the session started on, create yours:
   `git switch -c design/s7-module-data origin/design/base`
   Commit the report skeleton (`docs/superpowers/design-grill/reports/S7.md`, holding the line
   "Status: started") as the branch's first commit and push it:
   `git push -u origin design/s7-module-data`
   Never push `design/base` or any branch but your own. If the push is refused, stop: do no
   other work and write the refusal, word for word, in the session's final message. On a
   resume, when `origin/design/s7-module-data` already exists, switch to it and pull; do not
   create it again.
2. Confirm the tip named in your start prompt is in `design/base`:
   `git merge-base --is-ancestor <tip> origin/design/base` exits 0. The tip is the `origin/main`
   commit the coordinator merged into `design/base`: the redo batch (PR 298) merged to `main` on
   2026-12-01 as `656cc6b67`, and there is no batch branch any more. The redo
   batch changed the Forecast "Debt maturing" chart; you touch the Forward model's contract. If
   the check fails, stop and report.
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

**Phase B, starts when L-S1b has its row in the landing log (`landings.md`).** S1 edits
`foundationData.ts` first (it removes the Periods card's code). Merge `origin/design/base` into
your branch, state "merge conflicts: yes" or "merge conflicts: no", with the files, in your
report, then extend the cash ladder reader. It lands as **L-S7b**. S3 waits for it.

Owner ruling and its default until ruled:

| Open | Default you build |
|---|---|
| O-9: which module writes EV and equity, on what basis, and whether it writes each class's share of EV | nothing. EV, equity and `% EV` are not added to any contract until the owner rules. Build the rest, report this as waiting, and add them in a later landing when ruled |

Ruled (owner, 2026-12-01): the cash conversion bridge starts from Adjusted EBITDA. In a year
with no Adjusted EBITDA it starts from Reported EBITDA, labelled as Reported, and the
reconciliation check does not run for that year. The coordinator's interim rule stands until
the owner says otherwise: the check records a flag on new launches and never rejects a handoff
(T1).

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
- the output regenerated from your handoff edits, and nothing else in these places: the files
  under `web/src/pages/connected/report/leads/fixtures/` built from a handoff you edit (never
  CP-5's, which are S3's) and the entries of `report/leads/proof.fixture.ts` other than CP-5's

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

None. This session draws nothing. (The rule the other sessions follow is in
`docs/superpowers/design-grill/declared-inputs-21st.md`: no code copied, no dependency added.)

## Process

### Phase A → L-S7a

1. **T1 Working capital in the contract (G-29).** `mx-feature`; `mx-precise` review.
   - `COVERAGE_FIELDS["CP-1"]` gains `working capital` (money). A module that cannot state it
     writes `Not supplied: <reason>`, as for every field.
   - Financial foundation's cash flow statement is asked for the steps of the cash conversion
     bridge, each on its own row: cash interest paid, cash taxes paid, change in working
     capital, other operating items, net cash from operating activities, capital expenditures,
     free cash flow.
   - Reconciliation check. Basis ruled (owner, 2026-12-01): Adjusted EBITDA. Where every step
     of a period is a number, Adjusted EBITDA less cash interest and cash taxes, plus the change
     in working capital and other operating items, equals net cash from operating activities to
     within 0.5 of the unit, and that less capital expenditures equals free cash flow. The 0.5
     tolerance is still **proposed** (owner to confirm).
   - Where a step is "Not supplied", or the period states no Adjusted EBITDA, the check does not
     run for that period and no residual is invented. The check is never run on Reported
     EBITDA: in such a year the bridge is drawn from Reported, labelled (T5), and is not
     reconciled.
   - Interim rule (coordinator, 2026-12-01; it stands until the owner says otherwise): a
     failure is a recorded flag with the two totals named, never a rejection. The handoff is
     accepted and no repair is requested for it. The check runs only on a new launch's CP-1
     answer. A retained handoff, a CP-8 prior and a resume read are never checked by it, and
     are never rejected for lacking a `working capital` row or a bridge step. Before dispatch,
     locate where the launcher records its acceptance findings; the flag is recorded there and
     logged, and your report names the place.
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
   list every test whose expectation changed, each with G-29 named beside it. You own that
   regenerated output and nothing else there. In another session's test, an expectation your
   handoff edit moved is the only change you may make, with G-29 named beside the changed line;
   the coordinator tells that session at the landing.

### Phase B → L-S7b

5. **T5 Cash ladder reader.** `mx-feature`; `mx-precise` review. In `foundationData.ts` the
   ladder gains two steps between cash taxes and net cash from operating activities: "Change
   in working capital" and "Other operating items", each as written, signed as written, with
   its stated gap and reason where not supplied. The reader computes no residual and fills no
   step. The first level follows the owner's ruling: Adjusted EBITDA where the period states
   it; where it does not, Reported EBITDA as written, carried with its basis so the card's
   label says Reported (the label's drawing is S3's). Never both and never a blend; with
   neither stated the level stays the gap it is today. Run S3's and S2's affected tests on
   Financial foundation to show no existing figure moved; a first level that now reads
   Reported where it read "not supplied" is the one expected change, with G-29 named beside it.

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
`Not supplied: no working capital line is stated` it passes. That binds a new launch's answer
only.

**Retained handoff.** `tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft3-accepted.md`
(a retained, accepted TransDigm CP-1 answer written before this change; it has no
`working capital` Coverage row) is not edited and still validates: the Python tests that read
it pass unedited (`tests/test_calc_checks.py`, `tests/test_handoff_delivery_table.py`,
`tests/test_react_coverage.py`); and read as a retained handoff (an upstream handoff on a
resume, a CP-8 prior) it is not rejected for the missing row and gets no reconciliation flag.

**Reconciliation check (unit fixtures, USD millions; a new launch's answer).**

| Case | Adjusted EBITDA | Interest | Taxes | Working capital | Other | Operating cash flow | Capex | FCF | Result |
|---|---|---|---|---|---|---|---|---|---|
| A | 520 | 125 | 60 | (40) | (20) | 275 | (90) | 185 | passes (520 − 125 − 60 − 40 − 20 = 275; 275 − 90 = 185) |
| B | 410 | 125 | 45 | 20 | (10) | 250 | (80) | 170 | passes (410 − 125 − 45 + 20 − 10 = 250; 250 − 80 = 170) |
| C | 520 | 125 | 60 | (40) | (20) | 300 | (90) | 210 | flagged, not rejected; the flag names 275 and 300; the handoff is accepted |
| D | 520 | 125 | 60 | Not supplied: not stated | (20) | 275 | (90) | 185 | the check does not run; no residual is written |

Basis cases, with both EBITDA rows written (E and F are the proof handoff's own figures). The
check reads Adjusted EBITDA and never Reported, although the bridge of a year with no Adjusted
EBITDA is drawn from Reported:

| Case | Reported EBITDA | Adjusted EBITDA | Interest | Taxes | Working capital | Other | Operating cash flow | Capex | FCF | Result |
|---|---|---|---|---|---|---|---|---|---|---|
| E, Northbridge FY2024 | 500 | Not supplied | 125 | 60 | (40) | (20) | 275 | (90) | 185 | the check does not run and no flag is recorded. The bridge is drawn from Reported 500, labelled, and is not reconciled (500 − 125 − 60 − 40 − 20 = 255, not 275: run on Reported, the check would flag) |
| F, Northbridge FY2023 | 400 | 410 | 125 | 45 | 20 | (10) | 250 | (80) | 170 | passes, no flag (410 − 125 − 45 + 20 − 10 = 250; 250 − 80 = 170). On Reported it would be 240 against 250 |
| G | 410 | 400 | 125 | 45 | 20 | (10) | 250 | (80) | 170 | flagged, not rejected (400 − 125 − 45 + 20 − 10 = 240 against 250), although Reported would reconcile; the flag names 240 and 250 |

In every flagged case the handoff is accepted, no repair is requested, and the flag is in the
record and in the log. The same answers read as retained handoffs (a resume, a CP-8 prior) are
not checked.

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
  FY23 beneath: `$20m`, `($10m)`, `$250m`, `($80m)`, `$170m`. The ladder's first level for
  FY24 is Reported EBITDA `$500m`, named as Reported, because FY24 states no Adjusted EBITDA;
  for FY23 it is Adjusted EBITDA `$410m`. No step is filled and no residual is computed to make
  FY24's bridge add up. The reconciliation check does not run for FY24 and records no flag
  (case E); for FY23 it passes (case F).
- Unchanged on the page: total leverage `2.80x`, net leverage `2.25x`, interest cover `4.00x`,
  cash `$275m`, undrawn `$400m`, revenue `$2,250m`, EBITDA (Reported) `$500m`, gross debt
  `$1,400m`.

## Acceptance (browser; Phase B)

On the Northbridge run, at 1440, 1280 and 1024 px:

```bash
node docs/design/preview/check-render.cjs --out <dir> --widths 1440,1280,1024 --stress \
  [--theme <theme>] "/report/<run>#modules/CP-1"
```

`<run>` is the run in the report address that `docs/design/preview/drive-synthetic-run.cjs`
prints. Pass `--theme <theme>`, once for each of Light, Dark and Dim, only after L-S1a is on
`design/base`: the option does not exist before it. The command
exits 0; the cash conversion card shows the steps of the key if the built card draws every
ladder step (if it does not, record that for S3 and do not edit the card); every figure in the
"unchanged" line holds; you look at the PNGs and name them in the report. The fidelity check of
`AGENTS.md` applies: each new figure drawn equals its handoff cell under spec §1.2, and the pane
shows the written value. The PNGs are in `<dir>`.

## Gates

`03-plan.md` §7. Per task: `timeout 300 uv run pytest <affected tests>`;
`uv run python tools/quality_gate.py --base origin/design/base`; for the web file, the affected
vitest files, `typecheck`, `lint`. Per landing: the same quality-gate command with
`--checks code` and with `--checks imports`;
`uv run pytest tests/test_repo_rules.py`; the Python tests that read `proof/handoffs`
(`tests/test_cpos_launch.py`, `tests/test_cpos_launch_tables.py` and those your edit affects);
`npm --prefix web run gates`; `npx --yes fallow@3.51.0 dead-code --root web`; `gitleaks`.
Property tests (`hypothesis`) for the reconciliation check: a bridge built from random steps
passes, and the same bridge with one step changed by more than 0.5 is flagged and still
accepted.

## Review roles

Implementation `mx-scaffold` (T3 sentences, T4) or `mx-feature`. Task review `mx-precise`
(Opus); T3 takes the batched `mx-feature` review. `mx-adversary` on T1's reconciliation check
only: it is a calculation on money, and what the review probes is that it flags and never
rejects, reads Adjusted EBITDA only, and never runs on a retained read. Never on docs, fixtures
or tests. Two Sonnet fix rounds at most, then `mx-autonomous` and a fresh `mx-feature`;
no fourth. The whole-branch review is the coordinator's, once, on `design/base`.

## Outputs

- Commits on `design/s7-module-data`, pushed. Never rebase or force-push.
- `docs/superpowers/design-grill/reports/S7.md`, as its own commit at the branch tip, updated
  whenever your status changes: the method-text paths you found; the `periodKinds` export name;
  the new field names; every test whose expectation changed, with G-29 named; for L-S7a and
  L-S7b the commit range, gates with exit codes, reviews and verdicts, probe exit codes; EV and
  equity as "waiting on O-9"; where the reconciliation flag is recorded; the line "merge
  conflicts: yes" or "no", with the files, at the Phase B merge;
  ledger lines, each on one line:
  `S7-T<n> agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a> model=<requested>/<observed>
  effort=<requested>/<observed> wall=<minutes>m cost=<amount|subscription>` (observed is what
  the agent reported: write `unverified` where you cannot see it, never the requested value;
  cost is `subscription` on the unmetered route); what you are waiting for; and `Not verified:`.
- You cannot message the coordinator. The pushed report is how it learns your status.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. A synthetic
  proof value is labelled synthetic in the handoff, as the others are.
- No catch-all that hides a failure. A rejected handoff says why. The one documented fail-open
  is the reconciliation check: a failure is a recorded and logged flag, not a rejection (the
  interim rule of T1). No other fail-open is allowed.
- The answer key and the permitted-edits table are yours as controller. The implementer does
  not edit them or weaken a comparison. If one looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Keep expected values independent of production calculations (`AGENTS.md`): the tables above
  were worked by hand.
- Per task, run only the affected tests. The full gates run once per landing.
- Touch only owned files; report any other need.
- No provider call, no paid run. No probe near an OS limit (loops ≤ 1,000).
- Landing log. At the start and on every resume, run `git fetch origin` and read
  `git show origin/design/base:docs/superpowers/design-grill/landings.md`. A landing you wait
  for has landed when its row is there. The coordinator's message is a courtesy; the log
  decides.
- Attempts. An attempt is one dispatched agent task. At 2 hours you stop it, commit its state
  as a checkpoint whose subject starts `wip:`, push, and record it in the report (the task,
  what is left, the finding). A `wip:` commit is never cherry-picked. The next attempt first
  reverts it (subject also `wip:`), then commits the finished task as ordinary commits, so the
  landing's commits apply without it.
- Wherever you run `tools/quality_gate.py`, pass `--base origin/design/base`. Its default
  compares with `origin/main`, which here would take in all of `design/base`.
- Every task report and the session report end with a `Not verified:` line.

Not verified: the paths of the module method texts; where the handoff acceptance checks live
beyond `cpos_launch_tables.py`; whether the built cash conversion card draws a step the reader
adds without a change to S3's files; which existing tests pin the edited CP-1 cells; that no
completed live report has this output (none is run here); how the ladder's first level takes a
second row (its `LADDER` entry names `EBITDA (Adjusted)` only today) and whether the built card
draws the level's name from the reader; where the launcher records an
acceptance finding that is not a rejection, and whether a resume or CP-8 read re-runs the
Coverage data check on a retained CP-1 handoff today; no retained CP-1 fixture under
`tests/fixtures/` carries a `### Coverage data` table, so the retained-handoff key line is
pinned to the tests that read that fixture today.

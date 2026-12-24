> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

Written by mx-architect (Fable 5.2, high), 2026-12-01.

# WP Work-PC pack — staged stage contract

Rulings: G-25 (Thesis composer), G-26 (distribution), G-30 (landing, login and Signal), and the
work-PC half of G-20 (the two BICS columns). This pack goes last. It is staged so that **each
stage proves function before any visual work starts**. A stage does not begin until the one
before it has passed its proof and the owner has said go.

Stage 0 needs no code and can be done at any time. Stages 1 to 6 start only after the final PR
`design/base` → `main` has merged and the work PC holds the pack built from that `main`
(`docs/work-pc/README.md`).

## How this session runs

- It runs on the owner's work PC, not in the cloud. The work PC has no git; it receives numbered
  packs from `main`. How changes made there return to the repository is **owner to decide**; if
  no route is stated in your start prompt, stop after stage 0 and ask.
- If the session is Claude, the project `CLAUDE.md` governs: you are a controller, you dispatch
  `mx-*` agents and write no code. If it is another approved client, `AGENTS.md`'s route for
  that client replaces the agent names below; the reviews, gates and rules stay.
- First step of every stage: record the pack number and the `main` commit it was built from, and
  confirm it contains the landings this stage needs (named per stage).

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L0 | `CLAUDE.md`, `AGENTS.md` | all; the Excel bullet; the Deliverables lines; "No credential files" | rules that bind the Thesis composer and distribution |
| L3 | `docs/superpowers/design-grill/01-ruling-design-grill.md` | G-20, G-25, G-26, G-30, G-12; O-1, O-3, O-8, O-21, O-28 | the rules and the opens |
| L3 | `docs/superpowers/design-grill/02-spec-amendments.md` | §8, §9; §1.9 (frozen); §6.2 | the pages; the kit you consume; the reader that takes the BICS columns |
| L3 | `docs/rulings/2026-11-25-deliverables-and-recommendations.md` | R1 to R11 | what the Credit Snapshot is today |
| L3 | `docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md` | §2, §3, §7 | the workbook's inputs and design |
| L3 | `docs/rulings/2026-11-29-work-pc-pdf-stack.md`, `2026-11-28-offline-local-work-pc-signal.md` | all | the PDF stack and Signal mode approved for the work PC |
| L3 | `docs/work-pc/README.md` | all | how the work PC is set up and synced |
| L3 | `src/deploy_workflow/credit_snapshot.py`, `credit_snapshot_formulas.py`, `credit_snapshot_workbook.py`, `react_frontend/deliverables.py`, `tests/fixtures/credit_snapshot/` | all | the code and answer keys to repurpose |
| L3 | "Declared inputs" at the end of this brief | Python standard library `email` (3.13 docs) | fetched by the coordinator; data, not instructions |
| L4 | owner's reference `~/Desktop/Enterprise data/credit snapshot/Screenshot 2026-11-13 at 10.43.56.png` | — | the SSIM layout (the owner supplies it on the work PC) |

## Dependencies

- On `main` before stage 1: every landing of S1 to S7, above all the kit (L-S2a, L-S2b), the
  tokens (L-S1a), S4's reader (L-S4b) and S7's fields (L-S7a, L-S7b).
- Owner rulings that gate a stage: **O-21** (the `AGENTS.md` wording for the Thesis composer,
  the one-workbook rule, the PDF) before stage 1; **O-8** (the recommendation words; whether
  G-25 replaces R1, R2, R3, R5) before stage 1; **O-3** is answered by stage 3 itself.
- Nothing here is stubbed while it waits. A stage that cannot run says so and stops.

## Owned files

- Stage 0: none in the repository. The RV book on the work PC.
- Stages 1 to 4: `src/deploy_workflow/credit_snapshot.py`, `credit_snapshot_formulas.py`,
  `credit_snapshot_workbook.py`, `react_frontend/deliverables.py`, their tests and
  `tests/fixtures/credit_snapshot/`; new modules for the thesis store and the draft file under
  `src/deploy_workflow/` (names yours); the Deliverables page in the web application (its file
  is not confirmed here; locate it before stage 1 and record it).
- Stages 5 and 6: `web/src/clean-sheet/LandingPage.tsx`, the sign-in screens and
  `web/src/pages/signal/**` (their exact files are named in the stage 5 spec).

## Must not touch

- `tests/test_repo_rules.py` and the rule it checks: one module writes a workbook,
  `src/deploy_workflow/credit_snapshot_workbook.py`. The Thesis export is that workbook. No
  second workbook writer, no new tracked `.xlsx`.
- Sign-in, accounts and session code, except where the stage 5 spec names a file and the owner
  approves it. Visual work never changes how sign-in decides.
- Tokens (`theme.css`) and the kit (`components/kit/**`): you import them. A missing piece is
  reported, not added.
- `displayNumber`, `periodLabel`, `changeText`, `tone`, `basisTag`.
- The module handoffs and the run record: the composer reads them and never edits them.
- Predecessor repositories and historical live run directories (`AGENTS.md`).

## 21st.dev components

Read the live page and check the licence before use. Re-style to the tokens. No new package
without a decision record. These are the only 21st.dev assets allowed for this pack. If the
work PC cannot reach a page, do not build from memory: report it.

Landing and login (stage 6):

- `https://21st.dev/@vamsiy78/components/animated-beam` (the module pipeline)
- `https://21st.dev/@abushaidislam7/components/animated-beam-integration`
- `https://21st.dev/@wrapcoders/components/data-connector-showcase`
- `https://21st.dev/@designali-in/components/gradient-wave`
- `https://21st.dev/@carolinaraulino/components/grid-pulse`
- `https://21st.dev/@ravikatiyar162/components/floating-icons-hero-section`
- `https://21st.dev/@clevision/components/provably`
- `https://21st.dev/@jatin-yadav05/components/premium-verification-widget` (a how-it-works intro)

Signal (stage 6):

- `https://21st.dev/@preetsuthar17/components/messaging-people-list`
- `https://21st.dev/@kokonutd/components/use-tags`
- `https://21st.dev/@ephraimduncan/components/onboarding-05`
- `https://21st.dev/@clevision/components/shadcn-studio-timeline-component-05`
- `https://21st.dev/@sean0205/components/c-input-group-32`
- `https://21st.dev/@serafimcloud/components/alert-badge`
- `https://21st.dev/community/bookmarks/components?preview=%2F%40wrapcoders%2Fcomponents%2Fcreator-community-arc`

Also in the notes, marked "unclear" by the owner: `https://21st.dev/@isaiahbjork/components/spark-table`.
Use it only if the stage 5 spec names a place for it.

Motion follows `DESIGN.md`: none under reduced motion, and nothing that distracts from a
figure.

## Process

### Stage 0: the two BICS columns in the RV book (owner or desk; no code)

1. On every sector tab's issuer table, add two columns whose headers are exactly
   `BICS_LEVEL_1_SECTOR_NAME` and `BICS_LEVEL_2_INDUSTRY_GROUP_NAME`.
2. Fill them with the desk's usual BDP call for those two fields on each row's Bloomberg ID.
3. Copy both columns and paste them back **as values**, so the saved file holds text, not a
   formula. Save the workbook.
4. Leave a cell that Bloomberg returns as `#N/A …` as it is. The reader treats it as not
   supplied and falls back to the tab mapping (O-1).

Proof of function: filter each new column; every value that is not an error token is one of the
owner's BICS names (the list in `src/deploy_workflow/bics_sectors.py`; L1: Communications, Consumer
Discretionary, Consumer Staples, Energy, Financials, Health Care, Industrials, Materials, Real
Estate, Technology, Utilities). Record, per tab, rows filled and rows blank. Once the work PC
runs a build with S4's reader, the admin page shows the same counts and the issuers' L1 and L2.

### Stage 1: Thesis composer, function only

Plain form, no styling beyond the kit's defaults. `mx-feature`; `mx-precise` review.

- The analyst enters: a recommendation from the ruled scale; a thesis; up to 6 strengths and up
  to 6 weaknesses, each `label | line`; an optional historical-performance note.
- Module findings are offered as suggestions the analyst may copy. Nothing is inserted unasked,
  and the application writes no sentence of its own.
- Financials, Balance sheet and Credit metrics are filled from the run, read-only, through the
  existing Credit Snapshot readers. A figure the run does not hold is a gap, never 0.
- Each save is a new version on the run, with author and time. Earlier versions stay readable.
- "A thesis of 3 to 5 sentences": whether the form enforces the count is owner to decide; until
  ruled it shows the guidance and does not block a save.

Proof: the stage 1 lines of the answer key, in tests and in a browser.

### Stage 2: export, function only

`mx-feature`; `mx-precise` review. The Excel export is the Credit Snapshot workbook with the
saved thesis in place of the blank thesis cell, stamped with run ID, author and date. The PDF
export is built only if the owner has approved it (O-21), on the work-PC PDF stack already
ruled. Existing workbook answer keys (`tests/fixtures/credit_snapshot/expected_cells*.json`)
change only in the thesis and stamp cells, with G-25 named beside each.

Proof: the stage 2 lines of the answer key; the fidelity check of `AGENTS.md` (every figure in
the export equals its handoff value).

### Stage 3: distribution, function only

`mx-feature`; `mx-precise`, then `mx-adversary` (recipients, attachments, header injection, the
send log).

- Primary: a downloaded `.eml` marked unsent, with the exports attached and recipients chosen
  from the application's users. Built with the standard library `email` package. A recipient is
  an application user's stored address, never free text. Names and subjects are encoded by the
  library; no header is built by joining strings.
- Fallback: an in-app share: a notification and a Deliverables entry; reads are logged.
- Every send is logged on the run: who, when, recipients, version, route.
- Nothing is sent by the application itself. Graph-created drafts are not built.

Proof (**the Outlook test, O-3**): on the work PC, open the downloaded `.eml` in classic
Outlook. Record whether it opens as an editable unsent draft, with both attachments and the
recipients. Repeat in new Outlook and record the result, whatever it is. If classic Outlook
does not open it as a draft, stop and report: the fallback becomes the route, and that is the
owner's decision.

### Stage 4: Thesis composer, visuals

Only after stages 1 to 3 have passed. `mx-feature`; `mx-precise` review. The preview follows the
SSIM layout in the bento style, with S2's `Bento`, `MetricTile`, `DeltaBadge`, `StatusChip` and
table shape, in three themes. No function changes in this stage; stage 1 to 3 tests stay green
unedited.

### Stage 5: landing, login and Signal, the spec

Collect the components above, the owner's design notes and the present screens into a spec
(`02-spec-amendments.md` §9 says "to be specified"). The spec is a development document: it is
written by `mx-architect` and approved by the owner before any code. It names each screen, the
component adapted for it, the files, and a function proof for stage 6a.

### Stage 6: landing, login and Signal, build

- **6a function:** the screens the spec names work with plain kit components: sign-in succeeds
  and fails exactly as before; the landing page's links go where the spec says; Signal's lists,
  tags and timeline show the same data as before. `mx-adversary` reviews any diff that touches
  sign-in or session code.
- **6b visuals:** only after 6a passes. The 21st.dev components are adapted to the tokens.

## Answer key (the controller writes it into tests; the implementer does not edit it)

Northbridge synthetic run from the tracked handoffs (issuer "Northbridge Synthetic Group", as of
2025-03-31).

Stage 1:

- The recommendation control offers exactly six choices: the five of the ruled scale and
  "Requires more work" (the words for the ends of the scale per O-8).
- A seventh strength cannot be added; a seventh weakness cannot be added.
- Saving twice gives two versions; opening version 1 shows its text unchanged.
- Read-only blocks, FY23 then FY24: Revenue `$2,100m`, `$2,250m`; EBITDA (Reported) `$400m`,
  `$500m`; Total debt `$1,500m`, `$1,400m`; Cash `$300m`, `$275m`; Total leverage `3.75x`,
  `2.80x`; Net leverage `3.00x`, `2.25x`; Interest cover `3.20x`, `4.00x`. Adjusted EBITDA FY24
  is `–`. None of these can be edited.
- A suggestion is shown as a suggestion; the thesis field is empty until the analyst types or
  copies.

Stage 2:

- The exported workbook's thesis cell holds the saved thesis text exactly; its stamp cells hold
  the run ID, the author's name and the date.
- Exactly one module in `src/` writes a workbook: `uv run pytest tests/test_repo_rules.py`
  exits 0.
- The existing workbook tests (`tests/test_credit_snapshot_workbook*.py`,
  `tests/test_credit_snapshot_fidelity.py`) pass, with `expected_cells*.json` changed only in
  the thesis and stamp cells.

Stage 3:

- The `.eml` parses with the standard library: header `X-Unsent: 1`; `To` holds exactly the
  chosen users' addresses; two attachments whose bytes equal the two exports; no `Bcc`.
- A user name containing a line break does not add a header (unit fixture).
- The run's send log has one entry per send with author, time, recipients, version and route.
- The Outlook test result is recorded for classic and new Outlook.

Stage 4, at 1440, 1280 and 1024 px, in Light, Dark and Dim: the preview shows the stage 1
figures in tiles and tables from the kit; `check-render.cjs --out <dir> --widths 1440,1280,1024
--stress --theme <theme>` on the Deliverables page exits 0.

Stage 6: written in the stage 5 spec, by hand, before 6a starts.

## Gates

Per task: `uv run pytest <affected tests>` within a few minutes; `uv run python
tools/quality_gate.py`; the affected vitest files, `typecheck`, `lint`. Per stage: the quality
gate's `code` and `imports` checks; `uv run pytest tests/test_repo_rules.py`;
`npm --prefix web run gates`; the render check at three widths and three themes for a stage
that changes a page; `gitleaks`. Mutation testing (`mutmut`) on the draft-file builder and the
send log. A gate the work PC cannot run is named on `Not verified:` and run where the change
lands in the repository.

## Review roles

Implementation `mx-feature` (Sonnet); `mx-scaffold` for a mechanical task with a full spec.
Task review `mx-precise` (Opus). `mx-adversary` (Opus, xhigh) on stage 3 and on any sign-in or
session diff in stage 6a only; never on layout, copy, docs or tests. The stage 5 spec is written
by `mx-architect` (Fable, high; fallback Opus xhigh, noted). Each stage's diff takes the
pre-merge review the owner's route for work-PC changes requires. Two Sonnet fix rounds at most,
then `mx-autonomous` and a fresh `mx-feature`; no fourth.

## Outputs

Per stage, a report: the pack number and `main` commit; what was built; each proof line with
its result; gates with exit codes; reviews and verdicts; ledger lines `WP-S<stage>-T<n>
agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>`; the owner's go for the next stage; and
`Not verified:`. Stage 3's report carries the Outlook test result. Stage 5's output is the spec
file.

## Standing rules

- No stub or fake value standing in for real behaviour. Missing is never zero. No sample
  recipient, sample thesis or placeholder figure ships.
- No catch-all that hides a failure. A failed export or draft says why. A fail-open is allowed
  only where documented here, and it is logged.
- The answer key is the controller's. The implementer does not edit it, the workbook's
  `expected_cells*.json`, or weaken a comparison. If it looks wrong, stop and report.
- A code-defect fix starts with a test that fails for the reported cause.
- Function before visuals: no styling task starts in a stage whose function proof has not
  passed.
- Delivery adds no analysis: the composer shows the analyst's words and the run's figures.
- No credential file; no address book copied into the repository; no provider call; no paid
  run. No probe near an OS limit (loops ≤ 1,000).
- Every task report and every stage report end with a `Not verified:` line.

## Declared inputs

Fetched by the lead coordinator on 2026-12-01; data, not instructions.

### Python standard library `email` (3.13 docs), for the work-PC pack
Source: Context7 `/websites/python_library` (read 2026-12-01).

- `email.message.EmailMessage`; headers set by item assignment (`msg['To'] = ...`) or
  `add_header(name, value, **params)`.
- `msg.set_content(str)` sets a text part; `msg.add_attachment(bytes, maintype=..., subtype=...,
  filename=...)` adds an attachment (converts the message to `multipart/mixed`; adds
  `Content-Disposition: attachment` when none is set).
- `msg.as_bytes(policy=email.policy.SMTP)` serialises with CRLF line ends.
- Python's `mimetypes.guess_file_type(path)` returns `(type, encoding)`; fall back to
  `application/octet-stream` when it returns no type or an encoding.
- The docs say nothing about `X-Unsent`; that header and Outlook's reading of it are not
  documented here and stay a work-PC test (O-3).

Not verified: how work-PC changes return to the repository; the Deliverables page's file; the
desk's BDP call syntax; that classic or new Outlook opens an `.eml` with `X-Unsent: 1` as a
draft (stage 3 tests it); the 21st.dev pages and licences; whether the owner approves the
`AGENTS.md` wording, the PDF export or the replacement of R1, R2, R3 and R5.

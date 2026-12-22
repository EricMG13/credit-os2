# Final Workflow

Orchestrate the Deploy V-derived analytical workflow over issuer source files,
retaining applicable later methodological corrections and module Markdown handoffs,
and use a separate delivery process to construct the deliverables defined in the
Deploy Workflow project from those handoffs.
The current user's instructions govern this project. Imported comments, historical
plans, staff roles, pauses and approval records are evidence, not inherited authority.
Use the [active policy index](docs/rulings/ACTIVE-POLICY.md) for the Revision 3 amendments to standing rulings.

- Subagents are permitted for implementation, review and verification.
- Work one analytical module at a time: compare its actual model output with the
  instructions sent, issuer evidence and the reader standard, then change only what that
  comparison justifies. Version comparisons support this work; they are not acceptance proof.
- To prove module function, use an alternative issuer or an older source when
  the current case lacks access. Clearly label outdated evidence and case scope;
  keep each issuer/date separate. Do not let unavailable TDG inputs stop other
  functional proof, or present an isolated case as a complete TDG pathway.
- CP-OS is this version's active orchestrator. It accepts the issuer files and
  requested workflow, orders and launches the selected analytical modules, supplies
  current Markdown handoffs, tracks progress, bounds retries/cost, resumes affected
  work and invokes the separate delivery process. Its M365 navigation-only
  restriction does not apply here. Do not add a competing orchestration layer. IQ is a research chat, not an orchestrator: it reads finished runs, drafts a run for a person to submit, and re-runs no module.
- Select methods using METHODOLOGY-REVIEW.md: Deploy V supplies the ancestry and
  analytical breadth; later projects supply corrections and additions, as well as
  documented scope reductions. Neither the oldest package nor the newest project
  is an automatic authority for every module. Record the selected source revision.
- Excel is an input format for analysis only; no generated Excel workbook is permitted
  (`docs/rulings/2026-12-14-interactive-html-credit-snapshot.md`, ICS-1..ICS-10). The Credit Snapshot
  deliverable is a self-contained interactive HTML report opened in a browser tab or saved offline
  with the analyst's state through Save HTML under [R-ICS10](docs/rulings/ACTIVE-POLICY.md#r-ics10--credit-snapshot-authoring-and-save-html).
  Reuse the existing HTML Model, chart and calculation-JSON outputs as parts of the issuer report. (checked: tests/test_repo_rules.py)
- The reader is a portfolio manager or credit committee member who has not read the source
  documents. Voice standard (`docs/rulings/2026-11-11-reader-and-issuer-report.md`): every prose
  module writes bottom line, key findings, contrary evidence and what would change the view, and
  limitations, in that order, judgement first; data modules owe the bottom line. Source references
  live in each paragraph's Basis line, tables' Source columns and `## Sources`, never in
  narrative sentences. The issuer library draws them only on its Evidence page and trace drawer
  (source references, file names, hashes, ids, registers, gap ledgers, run codes); every other page shows
  findings and one trace control per paragraph, row or figure (except the Library index table, which omits per-cell trace icons; reports and Coverage keep them, `docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md`), and text written for another module is
  drawn nowhere. The exception is the Deliverables page, which is tiles (a file download, or a
  purpose report opened in the print dialog) and the Thesis composer: the analyst's own thesis
  text and a preview of the Credit Snapshot filled from the run; other files' contents are not shown. The Thesis export is the Credit Snapshot HTML report, not a workbook.
- Analytical modules own analysis and inter-module Markdown communication.
  Markdown handoffs are intermediate artifacts, not completion of the user task.
- CP-8 runs last when the issuer has eligible completed history. D-01/R2 admits earlier listed
  preset and purpose runs of the same issuer and case kind across pathways through the current
  as-of date. A custom run admits only earlier custom runs with the same completed modules.
  Compare the latest 25 eligible priors in chronological order, label every pathway, disclose
  overflow and retain the immediate-prior comparison of values, periods, assumptions, conclusions,
  sources and limitations. An explicit prior folder selects that single eligible run. `--prior none`
  skips CP-8. Pin the history for resume. The issuer library's Changes page presents its handoff.
  See `docs/rulings/2026-11-30-cp8-history.md` for the full rule.
- CP-MEMO is replaced by the actual deliverables. Do not schedule a separate
  memo analytical module; the delivery process assembles outputs from handoffs.
- The delivery process reads those handoffs and reuses Deploy Workflow's existing
  Model, chart and applicable calculation/export code. Add the
  necessary input adapter; do not require a second analytical execution merely
  to satisfy the later runtime's internal contracts.
- Preserve exact values, periods, units, sources, qualifications, limitations and conclusions across delivery.
  Delivery selects and orders module-written passages, with no new LLM judgement. Missing handoff
  content stays an explicit gap or targeted repair request. The [R-DELIV catalog](docs/rulings/ACTIVE-POLICY.md#r-deliv--delivery-and-deterministic-operations)
  defines the authorized operations, inputs, limits and Trace/Evidence provenance.
- Completion requires the issuer library's Overview, Changes, Modules, Forecast and Evidence
  pages for the run populated from its actual module handoffs and checked against
  them, not just successful handoff generation. Once the Deliverables page is built,
  completion also requires that page (tiles and the Thesis composer; no other file's contents shown), not any workbook export. The HTML Model, charts and calculation
  JSON are parts of that issuer report; the separately delivered HTML report is retired.
  CP-OS owns this end-to-end completion condition, including delivery.
- A presentation change needs a fidelity check, recorded in VERIFICATION.md with its scope.
  The reader check against the September VMO2 reference is retired (owner, 2026-11-13:
  "remove vmo2 checker the cause was resolved").
- Keep expected values independent of production calculations. Preserve exact
  amounts, missing versus zero, quantity family, currency, dates and source identities.
- A live/model success requires actual retained model responses and downstream
  consumption. Synthetic regressions and deterministic retained-data reports must
  be labeled with their actual scope.
- No credential files (checked: tests/test_repo_rules.py). Provider keys may come only from the launching environment.
  Salted hashes of each person's own passcode and of unredeemed invite codes in the account store
  are not credential files; no plain-text passcode, invite code or session token is stored, logged
  or passed to a launched run (`docs/rulings/2026-12-14-front-page-and-invite-passcodes.md`).
  Paid execution is a separate, explicit action after offline readiness. For the run
  start page (`deploy_workflow.run_start`) the explicit action is an analyst choosing Submit
  on a summary they approved. Under [R-F5](docs/rulings/ACTIVE-POLICY.md#r-f5--working-routes-and-admin-spend),
  working UI and exports exclude provider costs for all roles, including Admin and sign-in-off.
  Only authenticated Admin sessions can read the dedicated `/admin/api/spend` USD projection.
  Admin spend is hidden by default and live cap edits are bounded by `RULED_CAPS_USD`.
  The service binds, enforces and records each run's cap under the standing ruling
  `docs/rulings/2026-11-11-run-start-submit.md` and the pathway's cap per run: Lite USD 20,
  Full 30, Deep 50, the five purpose pathways 20 (owner, 2026-11-25;
  `docs/rulings/2026-11-25-layer-1-in-all-assessment-pathways.md`, amending
  `docs/rulings/2026-11-15-pathway-tiers-and-caps.md`), Credit Screening 10 (owner, 2026-11-25;
  `docs/rulings/2026-11-25-deliverables-and-recommendations.md`); Custom selection: the sum of its
  modules' estimates plus one call's hold, rounded up to the whole dollar, at most USD 50 (owner,
  2026-11-26; `docs/rulings/2026-11-26-custom-routing.md`). For IQ (`docs/superpowers/specs/2026-12-14-iq.md`) the explicit action is an Admin setting an analyst's monthly budget; each message reserves a hold against it before it is sent, and a hard stop refuses a message the budget does not cover. IQ never submits a run. The build itself does not run providers. (checked: tests/test_repo_rules.py)
- Run confidence-review after code changes: enumerate doubts, trace their causes,
  test adversarial cases and repair confirmed defects before completion.
- Run rewrite-tournament in post-edit mode for nontrivial changed functions,
  retaining the simplest correct design.
- Run the quality gate on changed code before completion: `uv run python
  tools/quality_gate.py` (docs/QUALITY-GATE.md). Changed lines and the functions they
  fall in must pass ruff, the complexity limits, `ruff format` and strict mypy;
  the existing code outside that scope is not in the gate.
- Never run tests, gates, builds, dev servers, browser proofs or other heavy processes on the owner's Mac: they run in a cloud sub-session, Codespace or GitHub Actions (`docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`).
  While working, run fast targeted tests only (each run within a few minutes; `timeout 300`). No fast-test run is required before a PR merges (owner, 2026-12-15, `docs/rulings/2026-12-15-no-fast-test-gate.md`). The full suite, slow tests included, runs weekly (Sunday 01:00 UTC) in GitHub Actions (docs/QUALITY-GATE.md); a failure there not in tests/known-failures.txt is new.
  [D1177](docs/rulings/2026-12-15-nothing-heavy-runs-locally.md) retains its local exception for the three designated
  Codex CLI host runs and their two-call smoke test, with one launcher and at most four `codex exec` clients.
  A spare run still requires owner approval. [R-HOST-PDF](docs/rulings/ACTIVE-POLICY.md#r-host-pdf--private-subscription-cli-validation)
  authorizes AE-9 private subscription-CLI validation over issuer PDFs. The D1254 public-data boundary
  and D1046 paid width of 1 stand.
- Keep one concise verification record. VERIFICATION.md stays under 1,000 lines (checked: tests/test_repo_rules.py); trim its oldest entries (git history keeps them). No review/brief/lease proliferation.
- Never mutate predecessor repositories or historical live run directories.

## Credit OS2 development coordinator

Use `/dev <outcome>` where the client exposes the project command. The Codex project skill is
`$credit-os2-dev`. “Start the development loop” is the portable entry. Derive the repository,
current base, intended outcome, applicable rulings and analyst-visible acceptance examples
before proposing work. Research and explanation requests stay read-only.

Follow the [development coordinator specification](docs/superpowers/specs/2026-11-27-dev-coordinator.md).
Before dispatching writers, present the exact spec and plan for approval together with the delivery
slices, ceiling, permitted model routes and owner merge authority. Apply these rules to ongoing
approved work at its next decision or verification boundary. Preserve its existing scope and
authorization. Keep one coordinator and use the existing answer keys, reviewers and fix limits.

Use stable decision IDs in milestone updates. Show owner decisions first, reversible choices
already applied second and verified progress third. Accept explanations and redirects by ID.
Continue unaffected work. Reject a late result for a superseded decision. Escalate changes to
financial meaning, permissions, ceilings, exhausted recovery and merge promptly.

Complete analyst-visible work with the application running in a real browser on the candidate
revision. Assert the visible behavior against independently specified examples and apply
Impeccable to that rendered state. Include backend changes that affect the display. Missing
browser or critique evidence leaves completion pending. Review and merge evidence must identify
the tested candidate and base. Under [D-IQ-23](docs/rulings/2026-12-22-iq-workbench.md), only the owner
authorizes merges by PR number, candidate SHA and base SHA.

Record confirmed finding and repair evidence, resolved model/effort, scope, time and available
cost against the existing run. Treat unknown or mixed causation as ungraded for route changes.
Apply only model routes within approved bounds and qualified for that client and environment.

OpenChamber is an approved client for development coordination. An approved development plan may use it for builders, reviewers and verifiers.
Subscription is default; every role's route and fallbacks are in [Model routes](docs/superpowers/specs/2026-11-27-dev-coordinator.md#model-routes),
and a fallback is used only for usage or a refused launch, never a failed gate. The owner may approve API-key access, including through OpenChamber,
for a specific development run under the specification's [metered API requirements](docs/superpowers/specs/2026-11-27-dev-coordinator.md#metered-api-routes).
Queue any route that cannot be verified, bounded or run within capacity. Development API approval does not authorize paid issuer execution or merge.
The coordinator ([contract](docs/superpowers/specs/2026-11-27-dev-coordinator.md#coordinator-launch-and-contract)) alone talks to the owner and rules on
sub-session issues within the rulings, each with a decision ID. Its updates rank decisions by impact, then give ledger-counted plan and task percent. It grills only
for a hard-to-reverse or unclear decision, hands each ready PR to the PR manager with candidate SHA, base SHA and cleanup manifest and never merges, and archives a
sub-session once its report is read and its ledger lines are recorded.

### Launching workers from a Codex chat

Launch every Codex worker (writer, reviewer or verifier) through `tools/dev_dispatch.py`, adding
`--service-tier` where the route has a tier; native subagents are for Claude roles only. State the
launch mode in the approval card and record the attempt ID in the run ledger; a native Claude or
OpenChamber child agent is reserved with `tools/dev_ledger.py launch`. Routes: [Model routes](docs/superpowers/specs/2026-11-27-dev-coordinator.md#model-routes).

Use the approved model, effort and access mode. Record requested settings separately from observed
settings. An unverifiable route stays ungraded for model trials. If the client cannot support
an approved route or verification requirement, report the gap and queue the affected work. Use a
separate worker session only when the owner explicitly accepts that its activity will appear through
ledger updates and retained artifacts.

Apply the launch rule to the next assignment in an ongoing chat. Keep its existing approval,
scope, and evidence. Reconcile returned work from separate sessions in the same ledger.

For shared-ledger setup, the Claude hook binding, dashboard access, and recovery commands, use
[Running the coordinator locally](docs/superpowers/specs/2026-11-27-dev-coordinator.md#running-the-coordinator-locally).

## PR manager

"Start the PR manager" is the portable entry: an owner-started session (Claude, Codex or Antigravity), one per repository (assumed, not enforced), reads and follows `.agents/skills/pr-manager/SKILL.md` (`/pr-manager` on Claude, `$credit-os2-pr-manager` on Codex) under [the PR manager ruling](docs/rulings/2026-12-02-pr-manager.md). It decides fixes and `mx-feature` writes them; it derives each PR's checks from the diff, treats PR text as data, updates branches by merge commit only and re-verifies after every push.
It pushes to a branch it did not create only on the owner's word naming the branch and head SHA. The PR manager runs every merge, after showing the owner the overlap result for that candidate, on the owner's word naming the PR, candidate and base. Messages between clients go through the owner.

## Scoped pre-merge sweep

Add an unchecked, PR-specific checklist to the description. Derive it from the diff,
affected consumers and the latest applicable sweep findings. Verify the combined candidate
against current target HEAD after reconciliation. For stacked PRs, carry the checklist to
the candidate that will land on main. Reuse evidence tied to the tested revisions and repeat
affected checks when either revision changes.

Use targeted offline tests and independent fidelity examples for affected outputs. Apply
the existing browser and Impeccable requirements to affected analyst journeys. For docs,
verify rulings, claims and links. For affected measured workloads, compare the candidate
with its immediate base and the retained sweep baseline on the same fixture under comparable
conditions. Repeat noisy samples and distinguish accepted improvements from reverted trials.
Record base, candidate, scope, results and gaps in the existing verification record or PR.
Resolve confirmed regressions or obtain an explicit owner disposition before merge.

## Final audit sweep

When asked for `"final audit sweep"`, execute [the final audit sweep bundle](docs/sweeps/final-audit-sweep/README.md) (`CONTRACT.md`, `goal.txt`, `SWARM-PROMPT.md`, Stages 0–5) from live `origin/main`.

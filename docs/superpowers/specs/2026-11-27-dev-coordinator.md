# Credit OS2 development coordinator
Revised operating specification · 27 November 2026, amended 1 and 2 December 2026 · pilot scope is software development in EricMG13/credit-os2. CP-OS continues to own paid issuer workflows. Project policy applies to the development coordinator in the initiating Claude, Codex, Gemini (Antigravity), or OpenChamber session.

Use subscription access by default for development workers and reviewers. Use the model routes
in [Model routes](#model-routes) on Codex, Claude and Antigravity when those clients are selected.
The owner may approve metered development routes,
including API-key access through OpenChamber, under [Metered API routes](#metered-api-routes).
If the approved route cannot be verified, bounded or run within capacity, queue it and report why.

## The user contract

1. Type `/dev <outcome>` or “start the development loop”. The coordinator identifies repository, checkout, remote base, active spec, relevant rulings, current behavior and intended deliverable. If several projects or decisions fit, it names the ambiguity. Read-only research, design exploration and spec requests may end with their requested output. Ordinary questions do not start writers.
2. Before building, show one spec revision and its associated plan revision together. State the intended user outcome, scope, acceptance examples, known limitations, decisions already made, delivery slices, development time/spend ceiling, each permitted route's launch mode and speed tier, and who authorizes merge. Record explicit approval of that pair. “Explain D-04” is always read-only. Approval of an earlier version cannot authorize changed product meaning or a larger budget.
3. After approval, the coordinator applies its recommended reversible choices, dispatches only independent work, verifies, fixes and seeks owner authorization for merge. It answers side questions without interrupting independent work. A material change of scope, financial meaning, permission or ceiling pauses only dependent work until the owner approves the delta. A pause from the owner stops new dispatch and checkpoints active work.
4. Use the current project’s task reviewer, fix limits and independent integrated review. Give workers the approved example, relevant context, owned scope and return destination. One writer per slice. The coordinator alone updates shared records. Preserve required reviews, exact amounts and missing-versus-zero behavior. Provider availability is checked per client and environment.
   A Codex worker with a speed tier is launched only through `tools/dev_dispatch.py
   --service-tier priority|ultrafast`; native Codex-chat subagents are for untiered routes. A
   reviewer attempt through dispatch uses a reviewer cohort, `--candidate` and a disposable
   worktree. `accept` applies only to builder attempts. Reserve an attempt launched outside
   `dev_dispatch.py` (a native Codex-chat or OpenChamber child agent, or an xloop call) with
   `tools/dev_ledger.py launch ... --role builder|reviewer`. `dev_dispatch.py` reserves its own
   attempt, including an owner-approved separate worker session's, so never reserve that attempt
   again. Xloop reviewer and inspector attempts
   use `--role reviewer`. The tier is not stored in the policy file. Use one run per approved base.
   In Codex, use native subagents for untiered routes from the coordinating chat so the owner can
   follow their work on its Sub-agents page. The approval card identifies where the owner can watch workers. Use a
   separate worker session only with the owner's approval of ledger and artifact visibility for
   that work.
   In OpenChamber, use native child agents attached to the coordinator chat when that launch
   control can enforce the approved route. Record each child's session ID and attempt ID in the
   shared ledger. A separate OpenChamber worktree session remains an option when explicitly
   approved; the card identifies how the owner will follow it and where the evidence will appear.
5. The approval card carries one line, `xloop: yes/no`, which the owner answers on the card; there
   is no separate question. An unanswered line means no. With yes, the run follows
   [xloop stage](#xloop-stage).

### Model routes

The owner approves routes on the card. Use subscription access by default. A route names the
client, model, effort, role, launch mode and speed tier. A role moves to its fallback route only
for capacity or a refused dispatch, never for a failed gate.

| Role | Route | Launch and limits |
|---|---|---|
| `mx-feature` and every fix-round writer | Codex `gpt-6.2-sol`, high, ultrafast | `dev_dispatch.py --service-tier ultrafast`; Sol always uses ultrafast. |
| `mx-scaffold` | Codex `gpt-6-luna`, medium, owner tier `fast` | `dev_dispatch.py --service-tier priority`; raw Codex commands use `-c service_tier="priority"`. |
| Terra writer, where a role needs it | Codex `gpt-6.1-terra`, effort and tier as approved on the card | Use only for the role that needs it. |
| Fallback writer | Claude Sonnet 5.5, low for scaffold and medium for feature | Use only when Codex capacity is out or Codex refuses the dispatch, never because a gate failed. |
| Task review, every code task | Codex `gpt-6.2-sol`, xhigh, ultrafast; and Claude Opus 5.5 `mx-precise`, high | Both review the same candidate. If Codex is unavailable, its review waits and the owner is asked; Opus does not replace it. |
| Sensitive diff review | Claude `mx-adversary`, Opus 5.5, xhigh | Run on sensitive diffs only. |
| Ordering and state-transition review | Claude `mx-invariants`, Opus 5.5, high | When correctness depends on interleaving. If Opus is unavailable, the work waits and the owner is asked. |
| Root cause after a failed first fix round | `mx-autonomous`, Opus 5.5, high; then a fresh Sol writer | The autonomous reviewer writes the root cause and smallest fix plan. There is no further fix round; open findings go to the owner. If Opus is unavailable, the work waits and the owner is asked. |
| Plan review with xloop yes | Codex `gpt-6.3-astra`, medium, standard | Gemini is skipped (D501). It runs today through xloop's one-model-per-vendor config; only the per-role config waits for O8 (Plan 4). |
| Plan review with xloop no | Claude `mx-advisor`, Opus 5.5, high; when Codex hosts, `/advisor` runs `.codex/agents/mx-advisor.toml`: Codex `gpt-6.3-astra`, medium, standard (D601) | Read-only plan critique. |
| xloop code inspection | Claude Opus 5.5, medium; Codex `gpt-6.3-astra`, high, standard | Takes effect with Plan 4. |
| Pre-merge review | Claude Fable 5.2 `mx-architect`, high; Codex `gpt-6.3-astra`, high, standard; Gemini `gemini-4-neon-xhigh` | Three read-only reviewers. |
| Development documents | Claude Fable 5.2 `mx-architect`, medium | If Fable usage is out, use Opus 5.5 xhigh and note the fallback in the report. |

A High or Medium finding from any pre-merge reviewer reopens review. A failed Gemini run is
reported as a gap for the owner; no substitute is used.

Astra never writes. The previous Astra generation is not admissible for anything new. Owner-selected
routes are never rolled back automatically. xloop per-role routes are pending O8 and are not live
until the owner runs O8. Records write `standard`, `fast` and `ultrafast` in `route=`; launch flags
use catalogue ids, where `fast` is `priority`.

### xloop stage

xloop is a cross-vendor review loop installed outside this repository. When the card says
`xloop: yes`, the coordinator runs it as one of its own stages; xloop adds no second coordinator,
ledger or approval, and nothing here depends on xloop being installed. Without it, or with no,
the run proceeds as before.

1. **Plan review.** When Claude hosts, Codex `gpt-6.3-astra` reviews the plan at medium effort and standard tier. When Codex hosts, Claude Opus 5.5 reviews it; when Antigravity hosts, Claude Opus 5.5 and Codex `gpt-6.3-astra` review it in parallel.
   Gemini is skipped (D501). It runs today through xloop's one-model-per-vendor config; only per-role routing waits for O8. The coordinator consolidates the findings into one
   final plan before any writer is dispatched; a final plan that differs from the approved one is a
   new plan revision and needs the owner's approval. This review replaces `/advisor` on that plan.
2. **Code inspection.** After the build, Claude or Codex, whichever did not build, inspects the
   code; Codex inspects code built by Gemini. Gemini never inspects code. The inspection runs
   before the independent integrated review and does not replace it.
3. **Ledger and ceiling.** Each xloop reviewer or inspector call is reserved and recorded in the
   shared run ledger as a reviewer attempt with its role, client, requested and observed model and
   effort, and attempt ID. It counts against the card's worker ceiling.
4. **Routes.** xloop calls use the [Model routes](#model-routes) approved on the card; per-role
   routes take effect with Plan 4 after the owner runs O8.
5. **Launch mode.** xloop's runner starts separate CLI processes (`claude -p`, `codex exec`,
   `agy -p`). The card names this launch mode and the owner accepts it per run, as for any
   separate worker session.
6. **Experiments.** xloop reviews are excluded from reviewer-route experiments unless the owner
   approves otherwise.

## What the analyst sees

The chat is the first interface. Every update begins with decisions requiring the owner, then decisions already applied that the owner can redirect, then verified milestones. Each row gives an ID, a plain-English consequence, the choice made or recommended, urgency, and evidence. IDs are stable within the run and shown with its short name outside the thread. Reply in natural language.

| Example update | Reply and effect |
|---|---|
| D-04 · Applied. Issuers with no prior period show “No prior”. A genuine zero stays visible. This follows the approved example. | “Explain D-04” returns the ruling, alternative and affected screen. Work continues. |
| D-05 · Decision needed. Two definitions of comparability change which issuers rank first. I recommend matching fiscal periods. Ranking work is paused. | “D-05 use matching fiscal periods” approves the exact delta if its replacement example, spec and plan revisions were shown with D-05. Otherwise the coordinator presents that delta once before dispatch. |
| D-06 · Applied. Sol xhigh will handle the next eligible table-parser fixes. The trial reduced rework within the approved budget. | “Change D-06 back” restores the previous route for future eligible work and identifies any active worker. |

Coalesce routine updates at verified milestones. Escalate immediately on a decision only the owner can make, exhaustion of an approved limit, or an irreversible external action. Fix a reproducible in-scope defect immediately without asking. Queue cosmetic improvements outside the accepted outcome. Preserve evidence and cancel superseded work when feasible. The local dashboard reads these same decisions and drafts replies for the coordinator chat.

## Acceptance at the product boundary

For every analyst-visible change, including backend calculation, filtering, formatting, API and data changes, launch the actual application in a real browser on the candidate revision. Drive the affected journey with representative data. Assert the visible result and interaction, capture the rendered state and have Impeccable critique that state. Record browser/version, viewport, route, fixture, expected and observed result, revision, artifact and critique disposition. Required environments come from the approved support scope. Unavailable proof keeps the feature pending and can be routed to a proven environment. A unit test, screenshot of a mock, or a passing build cannot close this gate.

Grade a declared scope at a revision as Perfect for explicit H=0/M=0/L=0, Good for H=0/M=0/L>0, Bad for any H/M, otherwise Ungraded. Record first and final grades, first detector, reproducibility, fix, verifier and whether the fix reached merge. A branch update invalidates the integrated grade. Record later escapes against the shipped revision.

## Task brief and task review prompt

- Every acceptance criterion names the test or probe that proves it. For an analyst-visible diff, the brief names the affected page and fixture.
- Rerun the brief's named tests on the candidate SHA and report each command with its exit code. A builder's claim is not evidence.
- For an analyst-visible diff, including backend changes that alter the display, build and serve the candidate and drive the affected page with the existing tooling: `npm --prefix web run proof:connected`, or for the dashboard `mkdir -p proof-artifacts/dev-dashboard/<candidate SHA>` then `CREDIT_OS2_DASHBOARD_PROOF=proof-artifacts/dev-dashboard/<candidate SHA> node web/scripts/dev-dashboard-proof.mjs`. Report `git rev-parse HEAD` equal to the candidate, each capture path with a modification time after the run started, and browser, viewport, route, fixture, expected and observed.
- Without a fresh capture for the candidate, the review says "browser proof missing" and the task is built, not done.
- Apply [docs/design/web-interface-checklist.md](../../design/web-interface-checklist.md) to the rendered pages alongside Impeccable and a11y-audit.

The completion-stage proof and Impeccable in "Acceptance at the product boundary" are unchanged; this adds the per-task check.

## Measuring and changing model routes

Collect events from the existing dispatch, review, checks and merge records. Each attempt has a run, task and attempt ID, role, task family and risk, spec/brief revision, client, requested/resolved model and effort, skill version, reviewer, candidate/merged SHA, timestamps and outcome. Record queue, active work, review, rework and human wait separately. Capture actual tokens and cost where available; mark unknowns explicitly. Keep raw source, prompts, personal data and credentials outside the metrics. The coordinator records decisions; an independent verifier confirms findings. Duplicate findings share one ID.

Evaluate builder quality by independently confirmed in-scope H/M per first-reviewed task, per-severity counts, verified closure, escaped defects and time/cost per accepted task. Evaluate reviewers by unique confirmed findings, misses on sealed holdouts and false positives. Compare within role, task family, risk, client and policy epoch. Investigate bad planning (wrong acceptance example), context (missing ruling), process (stale head, wait, tool failure) and implementation separately. A weak initial grade may mean the reviewer did its job.

Pilot defaults require owner approval with the plan. At ten eligible first reviews in a cohort, three or more tasks with implementation-attributable H/M trigger investigation. Compare incumbent and challenger on the same six withheld historical tasks, including clean controls, with identical context and blind scoring. Advance a builder challenger with at least two fewer affected tasks out of six, no challenger-only High, six accepted, independently verified outputs from each route under identical per-task attempt and time ceilings, unchanged gate coverage and median time to accepted work within 20% of incumbent. Require spend to fit the approved cap. Canary on five eligible low-risk tasks. Revert on a confirmed new High, exceeded ceiling or missing independent verification. Promotion also requires the five-task acceptance rule below. Apply it only within that project, client, environment, role, risk band and task family. Notify on trial start, switch, rollback or promotion with counts, time, cost, route and a decision ID. Wider access or budgets require approval. Thresholds are provisional operating rules, not statistical confidence claims.

## Authority, time and recovery

Use one coordinator-owned durable run record available to the executing client. Stamp each transition with run ID, event ID, decision revision, expected prior state and attempt ID. A single atomic conditional update accepts the transition once. The owner account and run must match. “Explain” has no state transition. A duplicate reply returns its previous result. A conflicting reply to an old decision shows the current choice. Bind each worker to the approved spec/plan pair and its dependencies. On redirect, pause or cancel affected writers, advance the decision revision and reject late results at integration. Reuse unaffected work after checking its assumptions. On restart reconcile leases, Git and open checks before retrying. If clients cannot share these semantics, keep one authoritative client for that run.

The approval card names a wall-clock deadline, per-attempt time limit, maximum parallel workers and monetary limit or approved unmetered route. Proposed pilot ceiling is four active workers per project, with one slot available for verification or recovery and at most two independent builders per feature. Atomically reserve headroom across concurrent runs before dispatch, including reviews, retries and model experiments. Reconcile actual usage once and release unused reservations. A missing price needs an approved upper bound or an explicitly authorized unmetered route. Expired or interrupted calls retain a conservative reservation until reconciled. At timeout cancel where supported, checkpoint the branch and try a bounded alternative only if capacity remains.

| Situation | Who acts and when |
|---|---|
| In-scope defect, stale proof, failed test, or worker timeout | Coordinator acts immediately. Verify the cause, retry or repair within the two substantive fix rounds, the second being the root-cause round, then invoke the project’s bounded escalation. Post an update when the outcome or deadline changes. |
| Routine choice with an approved default | Apply now. Include the alternative and reversal cost in the next milestone update. Show only occupied priority sections. |
| Product meaning, access, spend increase, exhausted recovery, or merge | Notify owner immediately with one recommended decision, the affected work and time remaining. Continue independent approved work. No reply leaves the question open. |
| Background improvement or duplicate Low | Queue in the existing record. Give it review time only when it changes the accepted outcome or during scheduled assessment. |

Before merge, require a fresh verifier for the declared scope, complete applicable checks and owner authorization against the candidate SHA and target base. Require proof that the browser served the candidate build, using a revision identifier and a fixture that distinguishes old and new behavior. Bind the approval to the tested integration tree. Re-evaluate on base movement or head change and verify the merged tree corresponds. Missing required proof gives an incomplete scope Ungraded for completion; any known H/M remains visible as Bad at detection. For a contract-only API change, verify its contract and record the evidence for a conclusion of no visible impact. Impeccable assesses the rendered experience; the independently specified examples establish numerical correctness.

### Metered API routes

API-key access is permitted for development coordination, implementation, review and
verification after owner approval. The approval card identifies the client, provider, model,
effort, roles, allowed data, billing mode, maximum total USD spend, maximum USD per attempt,
timeout and concurrency. Adding a route to an existing run requires approval of the delta;
subscription approval, a zero-spend cap and an attempt count do not authorize API charges.
This policy does not change a running worker's route or authorize issuer data to be sent to
an unapproved provider, paid issuer execution, deployment or merge.

Before dispatch, verify the resolved route and billing mode. Use an admission path that
atomically reserves the maximum charge against both the run and project budgets and enforces
the per-attempt bound, including retries and usage that can accrue after cancellation. Settle
once against attributable billed usage and retain the reservation until reconciled. Keep API
keys in the launching environment, never in work orders, the repository, the ledger or logs.
If billing, the route, limits or available headroom cannot be verified, queue the attempt
without switching routes.

Policy permission is not dispatch support. The current `tools/dev_ledger.py` dispatch-policy
validator does not accept OpenChamber or metered routes, and `tools/dev_dispatch.py` does not
launch metered workers. Do not omit the policy, claim a metered route is unmetered, or dispatch
outside the admission path to get around these limits. An OpenChamber coordinator may operate
the run and perform work that does not require a new unsupported dispatch; queue those
dispatches until a compatible admission and accounting path is verified.

## Route decisions in production

At task completion and on newly linked escapes, run a deterministic evaluation from the existing records. Deduplicate by event ID and distinct first-reviewed task. After ten new eligible cases in the same cohort, evaluate once per policy epoch/window. Report abandoned, unresolved, missing-identity and ungraded cases alongside the denominator. A changed reviewer, fixture, risk mix or plan revision that undermines comparability requires a fresh baseline. Missing or disputed attribution stays unknown/mixed. Record detection, diagnosis and verified closure separately. Missing outcomes on any of the last ten comparable starts hold automatic promotion until reconciled. Mark elapsed start-to-accept wall time separately from summed worker minutes. Parallel waits are counted once on the critical path. Attribute blocked time to planning, missing context, queue, provider, verification, rework or owner decision.

A blind scorer receives outputs in randomized order, a sealed oracle and the same resources. Failed, timed-out and abandoned attempts are outcomes. A failed candidate cannot earn a speed win by ending early. Freeze grades before revealing the routes. For the five-task builder canary require five completed independent first reviews, zero implementation-attributable H/M, zero known new High escapes, all applicable gates, total spend within cap, and median time to acceptance within 20% of the matched baseline. Stop on a failed criterion; hold promotion while any evidence is outstanding. Persist previous and chosen route, policy epoch, sample counts, expiry and override in the project dispatch registry. Atomically switch future eligible dispatch, check the resolved identity, and deliver one decision-ID notification through the coordinator thread. If the client cannot report the resolved route or guarantee enforcement, disable automatic promotion there. Honor an owner reversal across restarts. A later linked High escape rolls back a promoted route pending investigation. Keep at most one active experiment per cohort and require a new qualifying window before another trial.

Worked examples use synthetic values. They specify pilot behavior and carry no claim about Luna performance.

| Observations | Diagnosis and action | What the user sees |
|---|---|---|
| Four of ten comparable Sol high builder tasks have independently confirmed implementation H/M. With identical briefs, Sol xhigh has one affected case against four for high on six paired replays. Both complete all six; the xhigh route incurs no new High, takes 9 vs 10 median minutes and fits budget. Five subsequent eligible xhigh tasks meet the canary criteria. | Automatically canary, then switch this eligible builder route. Verify the next actual dispatch. One new High during the canary returns the cohort to its prior route. | “D-06 applied. Four recent fixes needed serious rework. Higher effort passed the five-task trial. Estimated cost and remaining budget are shown here. Reply ‘explain D-06’ or ‘reverse D-06’.” |
| Four tasks receive Medium findings. Three lacked the already-approved period rule in the brief; one waited for a falling-behind integration base. Same-model replay with the rule included clears the three contextual failures. | Fix brief assembly and stale-base handling, verify the next dispatch receives the rule, retain the model and report the correction. | “D-09 applied. I restored the missing period rule to the brief. Three replays now pass with the same model.” |

For reviewer experiments, score blinded detection of labeled H/M, clean-control false positives and confirmed unique defects. The builder’s first-pass grade cannot qualify a reviewer model. Pilot automation first applies to builders; reviewer route changes require a separately approved recall/false-positive target and live canary. Secure the scorecard against self-grading with read-only source events, independent confirmation and fixed thresholds per policy epoch. Keep project-scoped access and redacted event links. Retain only the fields needed for a comparison and set retention at pilot approval.


## Running the coordinator locally

Use the coordinator tools from the current approved checkout. All participating worktrees
share one absolute ledger path under the primary checkout's ignored `.superpowers/` directory.
For a standard Git worktree, the parent of `git rev-parse --path-format=absolute --git-common-dir`
is the primary checkout. Keep the database and local evidence there across session restarts.

1. Run `tools/dev_ledger.py card SPEC_FILE PLAN_FILE`. Verify the cached target against GitHub,
   inspect applicable rulings, and show the resulting document digests in the approval card.
   Include the deadline, workers, cost cap and unit, and the permitted client, model and effort.
   Once the owner approves, call `tools/dev_ledger.py --db DB approve RUN SPEC_FILE PLAN_FILE
   CAP WORKERS DEADLINE_UNIX SHOWN_SPEC_SHA256 SHOWN_PLAN_SHA256 --base BASE_SHA
   --shown-base SHOWN_BASE_SHA --dispatch-policy POLICY_FILE --shown-policy SHOWN_POLICY_SHA256`. The policy records the approved client, allowlisted
   model and effort pairs, maximum attempt duration and billing mode. The policy does not contain
   a service tier. A changed file requires
   a new approval card. Use `start` with symbolic revision names only for disposable tests.
2. At each milestone read `status RUN --text`. Record a progress update or an open question
   with `note RUN ID REVISION PAYLOAD`; the payload gives its kind (owner, applied or verified)
   and a plain-English summary. A note preserves the current writer revision. For “explain D-04”, use `explain RUN D-04` on the
   ledger that issued the decision. Translate its consequence, reason and evidence into plain
   English. Record each redirect with its expected revision and a fresh decision ID. Preserve
   the original ID in the redirect payload as `supersedes`. On restart use `recover RUN` to settle any
   terminal unmetered workers whose accounting was interrupted. Keep reservations for
   workers with unknown outcomes while checking their native session and worktree. A pause or resume uses the corresponding `action`.
   Identify the affected work when explaining why an earlier result cannot be integrated.
   To preserve an unaffected attempt during a redirect, include its exact ID in
   `revalidated_attempts` and record the verified assumptions in `reason`. Accept the result
   at the current revision. The ledger retains its original launch revision.
3. A model route needs recorded, independent outcomes for its client and task family. Feed
   completed reviews and confirmed escapes into the local coordinator at milestone boundaries.
   Show changes to the selected route with their decision IDs. A model trial, a browser journey
   and a merged change each have their own verification scope.
4. A Codex worker with a speed tier is launched only through
   `tools/dev_dispatch.py --service-tier priority|ultrafast`; native Codex-chat subagents are for
   untiered routes. A reviewer attempt through dispatch uses a reviewer cohort, `--candidate` and a
   disposable worktree. Reserve an attempt launched outside `dev_dispatch.py` (a native
   Codex-chat or OpenChamber child agent, or an xloop call) in the shared ledger before launch
   with `tools/dev_ledger.py launch ... --role builder|reviewer`. `dev_dispatch.py` reserves its
   own attempt, including the separate worker session below, so never reserve that attempt
   again. Xloop reviewer and inspector attempts
   use `--role reviewer`. Bind the worker to the approved task, revision, model and effort. Record
   its return and settle its reservation using the available evidence for the approved billing mode.
   The tier is not stored in the policy file. Use one run per approved base. For an owner-approved
   separate worker session, dispatch with
   `python tools/dev_dispatch.py --db DB --registry DB --cohort COHORT_FILE
   --run RUN --attempt ATTEMPT --revision REV --base SHA --reserve UNITS --spec SPEC_FILE
   --plan PLAN_FILE --prompt WORK_ORDER --cwd WORKTREE --client CLIENT --timeout SECONDS
   [--service-tier priority|ultrafast] [--candidate CANDIDATE_SHA]`.
   Verify the returned worker output against the approved examples. For builder attempts only,
   record acceptance with
   `python tools/dev_ledger.py --db DB accept RUN ATTEMPT REV --candidate CANDIDATE_SHA`.
5. On each independent review or confirmed escape, invoke `python tools/dev_observe.py
   --db DB record EVENTS_JSONL --evidence-root EVIDENCE_DIRECTORY --registry DB
   --route-policy ROUTE_POLICY_FILE`. Read each returned decision to the owner in plain
   English. Use the trial conditions in the approved spec to schedule eligible replay work.
   After a verified merge, record `python tools/dev_ledger.py --db DB merged RUN ATTEMPT
   CANDIDATE_SHA MERGED_SHA refs/remotes/origin/TARGET` from the checkout with the refreshed target.

Open the private dashboard with `uv run python tools/dev_dashboard.py` from a Credit OS2 checkout.
The command prints a private loopback URL. In Codex desktop, open or reuse that dashboard as a
browser tab in the coordinating chat’s right panel after establishing the run. When available,
use `open_in_codex` with `placement: "right"` and the dashboard URL for the selected run.
Select the run in the tab and keep the same tab for later updates. In clients without the panel
tool, give the owner the local link. Run lookup, refresh, decision details, and prompts use the same
ledger as the coordinator. Copy a prompt to the initiating chat to ask for an explanation or
change. Browser proof runs with `node web/scripts/dev-dashboard-proof.mjs`.
Record a substantive checkpoint with `note RUN ID REVISION` and a JSON payload containing
`kind: "progress"`, a plain-English `summary`, and the `attempt` ID when it is a worker update.
Progress notes never advance the run revision. If a native launch is rejected for an approval
mismatch, compare the current spec and plan digests with the approved card. Retry the same
attempt using the approved digests if the documents match. Otherwise obtain approval for the
changed documents before dispatch. The dashboard refreshes the worker timeline
while an owner can keep editing a decision reply.

### Following Claude workers on the shared dashboard

For an approved Claude run, reserve an attempt before spawning the native worker. Run
`python3 tools/dev_claude_activity.py bind RUN ATTEMPT SESSION_ID AGENT_TYPE` in the
Credit OS2 checkout, using the current Claude session ID and exact agent type. Assign each
concurrent attempt in that session a distinct agent type. For a custom ledger under `.superpowers`, set `CREDIT_OS2_DEV_DB` to its absolute path
before starting Claude so binding and hooks use the same file. The project hooks attach the first
start and matching return to that attempt. Use a fresh attempt for a retry. Follow Claude's
native Flightdeck pane for session details. On return, verify and settle in the coordinator as
usual. The hook timestamps are activity evidence and do not attest to model, effort, or success.
A completed hook or failed activity capture does not change worker admission or recovery.

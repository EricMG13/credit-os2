# Brief: write the IQ slice 1a implementation plan (mx-architect)

Base: `origin/main` at `a2f974b9` (the working tree of `/home/user/credit-os2`, branch `claude/nice-bell-umjuml`, equal to it).
Output: one new file, `docs/superpowers/plans/2026-12-14-iq-slice-1a.md`. Write nothing else. Do not commit.

## What to read first

1. `docs/superpowers/specs/2026-12-14-iq.md` revision 9: sections 4, 5 (the 1a records), 8, 9, 10, 11, 12, 13, 15, 16, 18.
   Section 9's table 1a-1 to 1a-19, section 11's hold table and section 10's label table are the answer key. Copy every
   expected value from them exactly; do not edit, round or weaken one.
2. `docs/superpowers/plans/2026-12-14-iq-slice-0.md` revision 9: the form to follow (header, Global constraints, Review
   focus, Answers from the code, Plan decisions, File map, Tasks with Produces/Tests/Done, Answer key to tests, Finish,
   Not verified). Slice 0 is being built in parallel in another session and is NOT on main. Its interfaces are fixed by
   that plan and are used exactly as named there.
3. `CLAUDE.md`, `AGENTS.md`, `docs/superpowers/specs/2026-11-27-dev-coordinator.md` (Model routes; Task brief and task
   review prompt; Review fixes).

## Coordinator decisions already made (record each as a plan decision, PD-1a-n, in your own words; keep the IDs)

These are the coordinator's rulings for this run (contract (b)); the plan states them and does not reopen them.

- D-1a-01 (routes in this cloud session). Codex and Gemini cannot be launched from a cloud session. Writers are Claude
  `mx-feature` (`claude-sonnet-5-5` medium, the writer chain's third entry) and `mx-scaffold`; task review slot A has no
  Claude route (Sol only, then none) and is a named gap; slot B is `mx-precise` (`claude-opus-5-5` high, slot B's first
  fallback); `mx-adversary` Opus xhigh and `mx-invariants` Opus high where the plan calls for them; plan review is
  `mx-advisor` (Opus high), a same-vendor route under rule 1's exception because the other entries cannot launch here.
  Each PR body names every gap. The owner asked for Codex writers; that gap is named too.
- D-1a-02 (one branch). This session may push only `claude/nice-bell-umjuml`. Slice 1a is therefore one PR from that
  branch, with one commit (or commit group) per task, so it can be split into the stacked PRs of spec section 16 on the
  owner's word. The PR body names the 800-line rule as not met by the single PR, with each task's line count.
- D-1a-03 (the slice 0 seam). 1a imports slice 0's names from slice 0's own module paths: `deploy_workflow.iq.store`
  (`FILE`, `SCHEMA_VERSION`, `StoreRefused` with `.reason`, `Store`), `deploy_workflow.iq.inputs` (`RunRef`, `label_for`,
  `issuers`, `issuer_of`, `latest_runs`), `react_frontend.iq` (`PREFIX`, `Off`, `Library`, `_library`, `_refusal`).
  While slice 0 is not on main, those three files exist on this branch as minimal real implementations of exactly the
  names 1a uses, with slice 0's plan signatures and the spec's behaviour, each file's docstring starting
  "Awaits slice 0:". They hold nothing 1a does not call (no topics, inputs, run marks, routes of slice 0). When a slice 0
  PR lands, main is merged in (merge commit, never rebase), slice 0's file replaces the seam file, and 1a's tests are
  run again. The PR body lists each seam name as "awaits slice 0". A seam is not a stub: each name does what the spec
  says, and a test covers it; it is a temporary copy of a fraction of slice 0.
  The 1a PR is not merge-ready until every seam file is replaced by slice 0's (the plan says so in its Done line).
- D-1a-04 (one file, version 2, backup). 1a's records live in `iq.db` (spec section 5). Slice 0 makes version 1. 1a adds
  `iq/chat_store.py` (its tables' DDL as one constant and the `ChatStore` class) and `iq/migrations.py`:
  `migrate_to_2(db, live_path)` copies the store and verifies the copy before it runs (the pattern of
  `signal/store.py:882-912`, `_backup_before_accounts`), then in one transaction adds the 1a tables and sets
  `schema_version` 2 and the 1a DDL's sha256 in `meta`. The seam `Store.__init__` creates a new file at version 2,
  migrates a version 1 file, accepts version 2 and refuses anything else with the four reasons of slice 0 PD-30. At the
  slice 0 merge, slice 0's `Store.__init__` gets `SCHEMA_VERSION = 2` and the call to `migrate_to_2` (named in the plan
  as the merge step). No `iq.db` made by this branch before that merge is kept anywhere (the branch is not merged first).
  `ChatStore(folder)` opens the same file with the account store's privacy checks (`accounts/watchlists.py:200-250`
  pattern), refuses unless it is version 2 with the 1a hash, and never creates or migrates (the `Store` does).
- D-1a-05 (money). Every amount is a `Decimal` stored as text, never a float; `nano_aiu` is stored as the reported integer's
  text (it may exceed 64 bits, `model/copilot.py` `_MAX_NANO_DIGITS`). Charges are read only by `copilot._billed_usd` and
  `copilot._request_id` (spec section 11; reuse, do not reimplement). A month is the UTC `YYYY-MM` of the server clock.
- D-1a-06 (hold). `iq/holds.py`: the authorised models are exactly the five configurations of section 11's table
  (`copilot-luna-xhigh`, `copilot-sol-medium`, `copilot-sol-high`, `copilot-opus-medium`, `copilot-opus-high`); context
  held 1,050,000 for each (Opus by D1193, applied in IQ only: `pricing.py` is not edited), output held 128,000; the rates
  are `pricing.reservation_rates(config)` (`pricing.py:351`). `worst_case_call(config) = context x top input + output x
  top output`, unrounded; `hold(config, cap, allowance) = cap x allowance x worst_case_call(config)`. A model with no row
  raises `ModelUnavailable` (reply `model_unavailable`, nothing held). The reservation service takes the worst-case-call
  function as a constructor argument so the tests can give it the key's test price of 1.00; production passes
  `worst_case_call`. 1a-12's three holds are asserted with the real function.
- D-1a-07 (reservation and stops). `iq/spend.py`, one `BEGIN IMMEDIATE` per reservation, settlement and adjustment
  (section 11). The month's total is: the settled amount of each settled hold of that month, plus each late charge in
  the month it arrived, plus `max(hold, its charges so far)` for each held or unknown hold of that month; released holds
  count nothing. A reservation is refused when an open stop exists (402 `stopped`, its cause), and when total + new hold
  is above the budget (402 `stopped`, cause "monthly budget"); that refusal opens no stop row, because nothing was spent.
  A settlement or late charge opens a stop row: "charge above its hold" when a hold's charges exceed it, "monthly budget"
  when the month's total exceeds the budget. Admin clears a stop with a reason. `GET budget`'s state word is Stopped while
  a stop is open or the analyst cannot afford one hold of their model, Warning at 80% or more, else OK.
- D-1a-08 (dollars). Section 11 says Admin sees dollars and cites `accounts/cost_visibility.py:37-41`. Since the design
  grill (AK-DG9, 16 December 2026) `may_see_costs` returns False for every account. IQ decides dollar visibility through
  `may_see_costs` exactly as the spec cites, so today no IQ reply carries a dollar figure, Admin included; the Admin page
  shows percent, state, cause and ratio (a ratio is not a price) and takes a budget as input. This is queued as an owner
  decision (does IQ's Admin budget page get an exception to AK-DG9?), reversible in one function.
- D-1a-09 (runtime). `iq/runtime.py` is the only SDK import site in IQ (section 8). One asyncio loop thread hosts IQ's
  runtime clients; one runtime client per active analyst, stopped when idle. A protocol pair (`IqClient`, `IqSession`) is
  what the runner talks to; `real_client(options)` builds it from the SDK, reusing `copilot_adapter.runtime_environment`,
  `reject_permission`, `ClientOptions` and the tool wrapping, and making a helper public only where needed with no
  behaviour change (section 16, 1a-2). Session options as section 8: `available_tools=["custom:*"]`,
  `autopilot={"continuation_enabled": False}`, `infinite_sessions={"enabled": False}`, `streaming=True`, permission
  refusal, `mode="empty"`, `base_directory` `iq-sdk/<account id>/`. The scripted runtime of the key is
  `proof/iq_scripted_runtime.py` (in `proof/`, so the browser proof can use it; never imported by `src/` or
  `react_frontend/`, a test asserts that). `make_server` gains one keyword, `iq_client_factory`, default `real_client`,
  as it already takes `provider_factory`.
- D-1a-10 (the cap). The host-authorised count is `messages.host_requests`, raised in the store in the same transaction
  that authorises the request (the first send; each tool-result release), so it survives a restart. Tool handler order:
  (1) the call belongs to the message now being sent, else hold-and-abort (cold resume); (2) count = cap: hold, abort,
  wait for the acknowledgement within the bounded release time (`copilot_adapter` `_attempt`, `:1823`), else
  `force_stop`; message `capped`; (3) count = cap - 1: release "last step: answer now" instead of data; (4) run the tool,
  raise the session label first if its result is private (section 10), release. Usage events: each one adds a charge row
  (or nothing for a stored request id); `messages.usage_events` counts distinct requests; at `cap x allowance` the host
  aborts (1a-14). Settlement as section 11 and the message-state table of section 9: settle at the exact sum only when
  idle (or stopped/capped) and every host-authorised request has a readable complete charge, no event lacked a request
  id, and the last usage does not ask for a tool call; else `unknown`, counted in full.
- D-1a-11 (events). `events` rows per session, `seq` rising by one per session, written in the transaction that changes
  the message, before any tab is offered them. `GET events?after&wait` waits on a per-session condition the writer
  notifies after commit, bounded by `wait <= 25` and the 120 s connection limit; a batch holds at most 500 events.
- D-1a-12 (who may open IQ). One function, `may_open_iq(account)`, true for `profile_type == "admin"` until slice 6
  (D1004). `POST sessions` by anyone else is 403. Every `sessions/<id>` path is 404 for anyone who is neither the owner
  nor an Admin who has logged a read with a reason (section 9: "404 for anyone else, whether or not it exists"); an Admin
  who has not is 403 (1a-9). So 1a-9's "another analyst" is 404 and its owner is an Admin; the tests mint a second Admin.
- D-1a-13 (picking an issuer). In 1a `topicIds` carry issuer keys as `inputs.issuers()` builds them (slice 0 PD-3); a
  topic's key is its issuer's key, and an issuer with no topic still has a key. Picking an issuer whose latest admitted
  run is private on a public session is 409 `label_would_rise` with the card's fixed sentence and no message saved; the
  same request with `acceptPrivate: true` raises the label in the transaction that saves the message, before the send
  (1a-7). The @ menu itself is slice 2; 1a's page has a plain issuer picker.
- D-1a-14 (read tools). The six read tools live in `react_frontend/iq_tools.py` (they read through the report routes'
  functions, `_admitted_scope`, `_run_publication`, `library_evidence`, `WatchlistStore.list_for`, and import-linter
  forbids `deploy_workflow.iq` from importing `react_frontend`); they are handed to the runtime as tool definitions, each
  declared inbound, each result carrying its label with its text. "A topic's published inputs" needs slice 0's
  `Store.snapshot` and `topic_for`: it is built at the slice 0 merge and listed as awaits slice 0. An allow-list test
  enumerates the registered tools and asserts none reaches the run summary, submit or resume routes (A5).
- D-1a-15 (docs). Spec section 15's slice 1a `AGENTS.md` text is applied by the first PR's docs task, inside existing
  bullets, adding no line; slice 1a's decision record `docs/rulings/2026-12-14-iq-chat.md` records the decisions of
  sections 8 to 11 as they bear on 1a and these coordinator decisions. Written by `mx-architect`, docs review only.
- D-1a-16 (browser proof). The proof server for 1a is `proof/iq_chat_serve.py` with the scripted runtime; 1a-1, 1a-2,
  1a-5 and 1a-10 need no library; 1a-7 needs a private run and uses slice 0's `proof/iq_seed.py` (awaits slice 0; until
  then 1a-7's browser step is reported as not run and pending).

## Plan structure required

- Task 0: pre-flight checks (as slice 0's Task 0), for the anchors this plan uses.
- Task 1 (docs, mx-architect): ruling and AGENTS.md text.
- Then one task per section 16 PR: 1a-1 schema and reservation (with the seam store and migration), 1a-2 runtime,
  1a-3 labels, files, read tools and allow-list, 1a-4 routes and the event stream (with the seam `react_frontend/iq.py`
  and `inputs.py` if not already added by an earlier task), 1a-5 chat page, 1a-6 Admin page, budget meter and browser
  proof. Split a task in two if it would pass 800 changed lines, as slice 0 did.
- For each task: agent, review slots, whether `mx-adversary`/`mx-invariants`/mutation apply (section 16: mutation on
  holds and settlement, label propagation, role checks, compare-and-set; property tests on hold arithmetic and
  label-only-rises), Consumes, Produces (exact Python signatures), the tests by name with a one-line expected value
  copied from the key, Done.
- Answer key to tests: one row per 1a-1 to 1a-19, plus the hold table (1a-12 / AH-4) and "label only rises", naming
  the tests and the browser step for each (section 16: browser 1a-1, 1a-2, 1a-5, 1a-7, 1a-10).
- Global constraints: as slice 0's, plus: no provider call and no paid run in any test or proof (the scripted runtime
  only); provider keys only from the environment, none in a file; tests run in this cloud session (the owner's Mac runs
  nothing); the standing text (no stub or fake value standing in for real behaviour; no catch-all hiding a failure unless
  documented and logged; the answer key is not edited; every report ends with `Not verified:`; a code fix starts with a
  failing test).
- Not verified: be exact about what you did not open or run.

Keep it under about 450 lines. Plain words; no new terms where the spec has one. Cite `path:line` only where you opened
the line on this base. Your report ends with `Not verified:`.

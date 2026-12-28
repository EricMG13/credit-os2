# Implementation plan: QA root-cause programme

Date: 2026-12-12. Revision 3 (D665 to D670, D-C1 to D-C16 and `/advisor` findings H1 to M12 applied).
Spec: [`docs/superpowers/specs/2026-12-12-qa-root-cause.md`](../specs/2026-12-12-qa-root-cause.md)
Base: `origin/main` at `53b6b4bbb`. One branch and one PR per slice: `qa/s<N>-<name>`.
Evidence (read-only): `.superpowers/sdd/cp6-qa-audit/`, `~/cos-live/` (historical runs, never written).
Tests: fast targeted tests only, each run inside the Bash tool's timeout (300 s). Briefs live in `.superpowers/sdd/qa-root-cause/`.

## 0. Rules for every brief and review

- No stub or fake value standing in for real behaviour. No catch-all hiding a failure unless the fail-open is documented and logged.
- Each slice starts with T0: the answer key (section 4) written as tests that fail on the slice's base for the reported cause. T1, a fresh writer, makes them pass and does not edit T0's files. A key that looks wrong goes back to the coordinator.
- Method files under `docs/reuse/selected-methods/skills/` and `manifest.json` are not touched (D-A10). A diff that touches them fails review.
- New acceptance checks run only on instructions carrying their contract marker (D-A11).
- Every report ends with a `Not verified:` line, and names each test command with its exit code.
- Gates per slice: `uv run python tools/quality_gate.py` and `uv run python tools/quality_gate.py --checks security`. No `assert` in `src/`. `cpos_launch.py` is at the gate's limits: new logic goes in new small modules, and that file gets wiring lines only.
- PR ≤ 800 changed lines. A slice that would exceed it is split by the coordinator before dispatch, not after.
- The coordinator writes no code and is the only writer of `VERIFICATION.md`, rulings and the ledger. `VERIFICATION.md` has 984 lines: every ledger write trims the oldest entries so it stays under 1,000 (D-C14).
- Low and Info findings ride with the next fix or go to `.superpowers/sdd/pr-inventory/end-batch.md`.
- Before any agent copies files: `df -h ~`; scratch is removed by its exact path.

## 1. Pre-flight (coordinator, before the first dispatch)

1. `git diff 53b6b4bbb origin/main -- src docs/reuse tools web` and re-check every line cited in the spec's root-cause table against the tip. A moved line is corrected in the brief.
2. Record the dispatch policy file. Try one no-work dispatch of each routed shape (Sol `medium` builder, Sol `xhigh` reviewer, `--service-tier ultrafast`) on the base and record what the ledger refuses and at which function. If nothing is refused, S0b is not built and the owner is told (spec, Open questions).
3. Fetch `codex exec` flag documentation into S1's brief as a declared input. Run `codex exec --help` and one no-issuer-data call with the exact flags of the spec; record the observed model, effort and tier, and a sample of the `--json` events showing file reads, token counts and compaction (D-C6, D-C9). If the events lack any of the three, stop and raise it.
4. Dump all modules' built instructions on the base (`tests/test_cpos_launch.py` `all_instructions`), for the deep, screening, `earnings_update` and `covenant_refinancing` pathways, into the brief folder. Re-count the 16 methods and the rule comments, and list every tool name the dump mentions (D-C7).
5. Confirm the origin request files D-A2 needs exist for one retained run; if not, raise it before S3.
6. List, per case of D670, the exact files D668 allows to be sent to Codex, with sha256, pathway and as-of date; the driver's brief carries the list. The Caesars and ARCC folders are read-only predecessors: copy, never write.
7. Dispatch the two key writers (D-C16): a reviewer route that builds no fix writes `.superpowers/sdd/qa-root-cause/keys/czr.md` and `arcc.md` from the filings alone, at least 30 values each with file, page or line and exact text; frozen (sha recorded) before that issuer's B0 output is read.

## 2. Slices

| Slice | Scope | Owns (files) | Depends on | Review beyond task review | Live test / browser proof |
| :--- | :--- | :--- | :--- | :--- | :--- |
| S0 | Ruling file for D653, D656 (14 registers), D659, D660, D661, D665 to D670, D-A1 to D-A14, D-C1 to D-C16; it names `2026-12-06-cp2a-downside-designation.md` as amended (D-C5); `METHODOLOGY-REVIEW.md` entry; the ninth exception in `AGENTS.md` (D667) | `docs/rulings/2026-12-12-qa-root-cause.md`, one "Amended by" line in `docs/rulings/2026-12-06-cp2a-downside-designation.md`, `METHODOLOGY-REVIEW.md`, `AGENTS.md` | Approval | Batched `mx-feature` (docs only) | None; `tests/test_repo_rules.py` passes |
| S0b | Ledger admits `service_tier` `ultrafast` for `gpt-6.2-sol`: valid and admissible at `medium`, `high`, `xhigh`; a writer route at `medium` and `high` only (D665, D-C14). Built only if pre-flight step 2 shows a refusal | `tools/dev_ledger.py` (`:649-690`), `tests/test_dev_ledger.py` | Approval | `mx-adversary` (admission and authority boundary); mutation | None |
| S1 | Host mode for every module of the three pathways; `HOST_READING` for every absent tool (D-C7); Codex driver with bundle refusal, event check, token and compaction log, 41-register variant (D-C6, D-C9, D-C13); signature scan tool | `owners/cpos_launch_host.py`, the host refusal in `owners/cpos_launch.py` (`:1780-1790`, `:1897`), `tools/host_codex_driver.py`, `tools/qa_signature_scan.py` | S0, S0b | `mx-adversary` (provider gate, subprocess, data boundary) | B0 on three issuers; browser view of B0 noted, not gated |
| S2 | Search fallback and tool text; `TOKEN_LIMITS`; oversized-prompt refusal | `model/handoff.py`, `model/copilot.py` | S0 | `mx-adversary` no | Offline only (a host session has no tool) |
| S3 | Replay refusal and origin sources; compaction disclosure record. No `cpos_launch*.py` file (D-C11) | `owners/cpos.py`, new `owners/cpos_retained_origin.py` if the origin read needs its own module | S1 | `mx-adversary` (trust boundary, run ordering); mutation | Offline replay examples |
| S4 | `present` status; gap-cell rule; false dropped-value alert; carry check; Blocked acceptance | `method_scripts_completeness.py`, `credit_os/evidence.py`, `prose_checks.py`, new `owners/cpos_launch_carry.py`, one wiring line in `cpos_launch.checker`, `web/src/pages/connected/report/ScriptChecks*`, `scriptCheckParts.tsx` | S1, S3, S5 | No | R-S4 (notice seen there); Evidence page proof |
| S5 | Visible rules, re-anchor wording without `run_id` (D-C10), corrected stop line, basis rule, scope restore, gate-register exemption, D-A7 (e) to (g) with A1, CP-4 label rule (cp3d F3), CP-DR/CP-NEWS unresolved rule, Blocked-producer notice (D-C11, D-C12) | `owners/cpos_launch_methods.py`, `owners/cpos_launch_prompts.py`, `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md`, the contract text of `method_scripts_cp4.py`, new `owners/cpos_launch_notice.py`, one wiring line in `cpos_launch.py` (`:1405`) | S0, S1, S2 | No | R-S5 and C41; Modules pages proof |
| S6 | Per-facility treatment; `rate_increase` once with its base (D-C5); row comparison; repair text; `mutmut` in dev dependencies | `owners/cpos_forecast.py`, `owners/cpos_facilities.py`, `owners/cp2g.py`, new `owners/cpos_launch_forecast_check.py`, `_downside_issues` in `cpos_launch.py`, CP-2G contract text in `cpos_launch_prompts.py`, `pyproject.toml`, `uv.lock` | S4, S5 | `mx-adversary` (money); mutation and property tests | R-S6; Forecast page proof |
| S7 | Credit Score cross-check and "to review" label | new `deploy_workflow/recommendation_review.py`, the label in the Deliverables and Overview components that draw the proposal | S5 | `mx-adversary` (money); mutation | Fixture-backed `proof:connected` capture of the label (D-C13); the finals |
| S8 | Status from handoff; every CP-6 posture value (D-C1); withheld band; audit marker; scope line; document date; compaction line | `markdown_delivery.py`, `deploy_vii/cp6_committee.py`, `deploy_vii/report_view.py`, scope sentence in `cpos_launch.py` (`:1080`), module-page and Sources components | S3, S6, S7 | No | Browser proof on R-S6's run |
| S9 | CP-5 hybrid behind a pathway flag; declared-limitation rule; audit order, resume and bounds; the re-test harness (D-C8) | `deploy_vii/registry.py`, CP-5 text in `cpos_launch_prompts.py`, planning in `cpos_launch.py`, run loop in `cpos.py`, `tools/qa_cp5_retest.py` | S3, S5, S8 | `mx-adversary` (ordering) and `mx-invariants`; mutation | R-S9; P5 re-test; Validation page proof |
| S10 | End batch of Lows only (D-C2; the campaign pre-launch check is parked there) | Named in `.superpowers/sdd/pr-inventory/end-batch.md` | S9 | No | None |
| S11 | Final runs on the three issuers; records; merge-ready report | No code | All | Pre-merge review per slice already done | F-TDG, F-CZR, F-ARCC; full browser proof |

Shared files are sequenced, never parallel: `cpos_launch.py` S1 → S5 → S4 → S6 → S8 → S9; `cpos_launch_prompts.py` S5 → S6 → S9; `cpos.py` S3 → S9; the proposal's web components S7 → S8; `cpos_launch_host.py` and the driver are S1's alone (S9's harness imports the driver's call function and edits nothing there). A slice starts from `main` once its predecessor has landed, or stacks on the predecessor's branch and carries its checklist to the candidate that lands on `main`.

Waves: (0) S0 and S0b, then S1 and the three B0 runs. (1) S2 and S3 in parallel; S5 after S2; then S4. (2) S6 with S7 beside it; S8 after both. (3) S9, S10, S11. No writer is dispatched on a route the ledger refuses; S0b itself is written and reviewed on routes the base admits.

## 3. Tasks per slice

Each code slice runs the same three steps; only the inputs differ.

- T0, answer key as tests (`tests/test_qa_s<N>_*.py`, one test per key row, named for the row). Fixtures are written by hand in the test or supplied by the coordinator under `tests/fixtures/qa_root_cause/`; T0 reports that every row fails on the slice's base, and why.
- T1, implementation by a fresh writer. Read first: the spec's contract, the cited lines, and the reviewer probes named below. Done when T0's files pass unedited, the listed existing tests pass unedited, and both gates exit 0.
- Review: task review (section 6), then the extra review of the table above.

| Slice | Existing tests that must pass unedited | Probes to re-run (copied by the coordinator from the audit scratchpad into the brief folder) |
| :--- | :--- | :--- |
| S0b | Every other test of `tests/test_dev_ledger.py`, `tests/test_dev_dispatch.py`, `tests/test_dev_route.py`; T0's rows go in the existing `tests/test_dev_ledger.py` | None |
| S1 | `tests/test_cpos_launch_host.py` except AK-05's module rows (superseded, listed in the brief), `tests/test_cpos_launch_host_hardening.py`, `tests/test_quality_gate.py`, `tests/test_repo_rules.py` | None |
| S2 | Tests of `model/handoff.py` selected by `-k search`, `tests/test_pr479_compaction_owed.py` | `probe_search_literal.py`, `D_verify_s1.py` |
| S3 | `tests/test_cpos_signal_retained_provenance.py`, `tests/test_method_scripts_replay.py` | `C_replay_sources.py` (exit 1 means fault present) |
| S4 | `tests/test_prose_checks.py`, `tests/test_method_scripts*.py`, `ScriptChecks.test.tsx` | `p2_checks.py`, `B_p6_checks.py`, `B_dropped_values.py`, `C_p1_cites.py` |
| S5 | `tests/test_cpos_register_scope.py` (rows that pin the cut list are superseded by D656 and listed in the brief; no other edit), `tests/test_method_scripts_cp4*.py`, `tests/test_cpos_launch_host*.py` | `A_p2_comments.py`, `A_p7_scope.py`, `A_p3_basis.py` |
| S6 | `tests/test_cp2g_downside_copy.py`, `tests/test_cpos_forecast_*.py`, `tests/test_sweep_p04_cp2g_*.py` | `probe_forecast_vs_handoff.py`, `probe_rate_gap.py`, `B_p9_forecast.py` |
| S7 | `tests/test_recommendation.py`, `tests/test_recommendation_qualifiers.py` | None |
| S8 | `tests/test_markdown_delivery_literal.py`, `tests/test_delivery_reader_wording.py`, `tests/test_audit_s10_delivery.py` | `probe_cp6qa_scope.py` |
| S9 | `tests/test_start_forecast_pathways.py`, registry tests selected by `-k cp5` | None |

A test listed as superseded is changed only by T0, under the coordinator's named row, never by T1.

S0 specifics. `AGENTS.md` is at its 200-line cap: the ninth exception is appended inside the existing exceptions bullet, adding no line, and cites `docs/rulings/2026-12-12-qa-root-cause.md`: the `proposed · to review` label, and a count-and-link marker of downstream audit findings, with no other module's text drawn. `uv run pytest tests/test_repo_rules.py -q` exits 0.

S0b specifics (`53b6b4bbb`). `valid_route` `:649-661` stops refusing `ultrafast` with `xhigh` for `gpt-6.2-sol`; `admissible_route` `:664-671` admits `ultrafast` for `gpt-6.2-sol`; `writer_route` `:674-684` is false for Sol `xhigh` `ultrafast`. The role is the attempt's (`builder` or `reviewer`, `:915`); `dev_dispatch.py:739-743` already picks the function by role and is not changed, nor are the metered path and the policy matcher.

S1 specifics. `HOST_MODULES` becomes the pathway's analytical modules; `MODULE_SETS["layer1-cp2"]` keeps its seven. `--prior` is accepted. `for_host` must hold for every module: `HOST_READING` covers every tool in the pre-flight tool list that a host session lacks, and T0 asserts, per tool, that no module's host instructions tell it to call that tool without the host text; a module that fails is reported, not patched around. Driver contract: section 5.

S5 specifics. Every text change is an exact replacement that fails at prepare when its source is absent or doubled (AK-27). The notice is built in `cpos_launch_notice.py` from the consumer's built instructions after S5's replacements; it rides in live and host requests alike.

S6 specifics. Fixtures: T0 edits copies of the two retained CP-2G answers under `tests/fixtures/qa_root_cause/` and lists each edit in the test's docstring (D-C5); T1 edits none. `mutmut` is added to `pyproject.toml` dev dependencies and `uv.lock` (pre-approved, no decision record). Property tests (`hypothesis`) for the schedule: a `repaid` facility's closing balance is 0 from its maturity year; total debt equals the sum of facilities each year; `rate_increase` of 0 leaves interest unchanged. Mutation testing (`mutmut`) on the changed sensitive files of S0b, S3, S6, S7 and S9; surviving mutants are killed or justified in the PR. Before S6 lands, S0b and S3 run it with `uv run --with mutmut`, editing no manifest.

S9 specifics. The flag is a pathway setting, default off; with it off, every built instruction and manifest is byte-identical to the base (diffed in review for the deep and screening pathways). `tools/qa_cp5_retest.py` (D-C8) takes `--stage1-model/-effort/-tier` and `--stage2-model/-effort/-tier`, reads the frozen handoffs as files, never calls the launcher's replay, and writes `retest-record.jsonl` in a new folder.

## 4. Answer key (writers do not edit this or its test files)

| Key | Slice | Do | Expect |
| :--- | :--- | :--- | :--- |
| AK-01 | S1 | `--config host --modules CP-4 --prior none` on the proof case | Exit 3, `Answer needed:` for the first module CP-4 requires; no refusal naming seven modules |
| AK-02 | S1 | Host launch with `--live`, `--cap 5`, `--ruling x` | Exit 2 each, the existing message; no run folder |
| AK-03 | S1 | Driver with a fake `codex` on `PATH` that prints nothing and exits 0 | Driver exits non-zero; no file at the `Answer:` path; the log names the module and "empty answer" |
| AK-04 | S1 | Driver with a fake `codex` that writes the proof's canned handoff, network guard on, provider keys unset | Launcher reaches exit 0; every file the driver created in the run folder is a printed `Answer:` path; one log line per call with module, attempt, requested and observed model, effort and tier, tokens in and out |
| AK-05 | S1 | Driver given a non-host manifest | Refused before any call |
| AK-06 | S2 | Page text with `cumulative total` then, on the next line, `return of the Aerospace & Defense Select Index`; query `cumulative total return Aerospace Index` | Starts `no phrase match; pages with all words:` and names that page |
| AK-07 | S2 | Same page, query `Aerospace & Defense Select Index` | A phrase hit, unchanged format |
| AK-08 | S2 | Query `zebra` and query `zebra crossing` on that page | `no hits` both |
| AK-09 | S2 | The `search_source` tool description | States literal phrase, case-insensitive, at most twenty, page order, and the all-words fallback |
| AK-10 | S2 | `TOKEN_LIMITS` | Holds `gpt-6.2-sol` only with a comment naming the retained body it was read from; otherwise absent |
| AK-11 | S3 | Manifest whose `sources` include a file with the sha256 of the retained CP-3 answer | `ValueError` `cpos_retained_self_source: CP-3`; nothing written |
| AK-12 | S3 | Origin request with 6 sources; replay into a run with a seventh, `TDG market quotes 2024-09-30.md` | `ValueError` `cpos_retained_sources: CP-0` naming that file |
| AK-13 | S3 | Same replay with the identical six | Accepted |
| AK-14 | S5 | Producer handoff with `module_status: Blocked` front matter, required by the consumer | The consumer's request carries one notice with the producer's title, `Blocked`, and the consumer's gate sentence exactly as its built instructions hold it after S5's replacements; a consumer with no gate sentence gets the notice saying so |
| AK-15 | S3 | A module accepted with `written_after_compaction` | The delivery input carries a compaction record for that module; without the event, none |
| AK-16 | S4 | Register with every declared column, no recomputed value | Status `present`; the Evidence summary counts it under present, not agreed |
| AK-17 | S4 | Register of five rows, one with a `Not calculable: reason` cell | The other four rows' columns are judged |
| AK-18 | S4 | `lost_values(previous, new)` where a value is in both drafts in a different cell | Not reported |
| AK-19 | S4 | Marked CP-6 instructions requiring CP-2; an answer with 26 Basis lines, none naming Fundamental credit | Rejected, issue names Fundamental credit |
| AK-20 | S4 | Same answer with one Basis line naming it | No carry issue |
| AK-21 | S4 | Consumer that received AK-14's notice; answer neither Blocked nor naming the producer's status in Limitations | Rejected; with either, accepted |
| AK-22 | S4 | AK-19's answer on unmarked instructions | No carry issue (D-A11) |
| AK-23 | S5 | Built instructions, all modules, deep and screening | No line matches the old stop line; the corrected line is present where it was |
| AK-24 | S5 | Same dump | The re-anchor rule appears as visible text, in the spec's wording, in every module that had it as a comment; the string `run_id` is in no module's re-anchor text (D-C10); no rule-bearing HTML comment remains (list from pre-flight step 4) |
| AK-25 | S5 | CP-2A, CP-2D, CP-3C, CP-6, CP-2 | The basis paragraph, once each |
| AK-26 | S5 | Scope sections | CP-2A no longer cuts T2DS.5; CP-3 not T3.1, T3.4, T3B.2, T3B.5; CP-2G not T2H.1, T2H.2, T2H.9; CP-5 not T5.2, T5.4, T5.5, T5.6, T5.7, T5.8 |
| AK-27 | S5 | A replacement whose source text is absent or present twice | `ValueError` at prepare; nothing written |
| AK-28a | S6 | The retained CP-2G answer of the audited TDG run, verbatim (`rate_increase` 0.3420, no base), on marked instructions | Rejected; the issue names the missing `rate_increase_base` and the FY2025 downside rows interest, cover, FCF, closing cash and net leverage; no forecast is published |
| AK-28b | S6 | T0's edit of that fixture: `rate_increase` 0.01895, `rate_increase_base` 1,525.1 | Accepted; FY2025 downside interest 1,554.0, cover 2.16x, FCF 614.4, closing cash 2,434.4, net leverage 6.66x; not 2,046.74, 1.64x, 121.56, 1,941.56, 6.81x |
| AK-28c | S6 | AK-28b's fixture with base 1,158; then with base 1,525.1 and `rate_increase` 0.05 | Rejected each: the first names the base against CP-2G's forward interest 1,525.1; the second names CP-2A's stressed interest 1,554.0 against 1,601.4 |
| AK-29 | S6 | T0's edit of the retained Sol 6.2 CP-2G answer: the per-facility treatment field added, the receivables facility `repaid` 2025-07-11, every other facility as that answer's text states | FY2025 debt 24,306; FY2027 downside cash 3,042; downside gross leverage 7.38x; undrawn after expiry below 1,006 by that facility's undrawn amount |
| AK-30 | S6 | An answer whose table states FY2025 debt 24,793 against Python's 24,306 | Rejected naming the row; the issue text holds no "from Python's computation" |
| AK-31 | S6 | A facility with no treatment stated | Rejected naming the facility; no default treatment assumed |
| AK-32 | S7 | D666. (a) Liquidity score Good, CP-2D runway written as 11 months. (b) Maturity profile score Strong, CP-3C maturities inside 24 months 4,000 against CP-2D liquidity 3,550.1. (c) Liquidity Good with runway 12 months; Liquidity Fair with runway 6 months; Maturity Strong with maturities 3,000 against 3,550.1; a maturity dated 25 months out | (a), (b): proposal labelled `proposed · to review`, the two figures shown; scores and recommendation unchanged. (c): no label in any of the four |
| AK-33 | S7 | CP-2D or CP-3C handoff absent | No label; one logged line saying the check did not run |
| AK-34 | S8 | Handoff with `module_status: Blocked` | Module view status Blocked; never `candidate` |
| AK-35 | S8 | `Final Sizing Posture: Requires More Work.` with a citation; then each of the six sizing postures and each of the eight action-bias values on its own line form | Call band shows the written value in all fourteen cases (D-C1) |
| AK-36 | S8 | CP-6 handoff with no posture line | Band withheld; `call_withheld` holds the reason; not "Assessment pending" with a null reason |
| AK-37 | S8 | CP-5 handoff with one critical finding on CP-4 | CP-4's module view carries a marker (count 1, critical, link target); none of CP-5's sentences |
| AK-38 | S8 | Run of 20 handoffs, 13 replayed from another model | The scope line names each writer; a host run shows the declared writer as declared |
| AK-39 | S9 | Flag off | Instructions and manifest byte-identical to base |
| AK-40 | S9 | Flag on; audited handoff that declares a limitation; audit grades it a fault | Rejected by the audit's check, naming the limitation |
| AK-41 | S8 | `Final Sizing Posture: Strong Buy.` (not a method value) | Call withheld; `call_withheld` states the unknown value; no error, never "pending" |
| AK-42 | S0b | Route `gpt-6.2-sol`, `medium` then `high`, `ultrafast` | `valid_route`, `admissible_route` and `writer_route("codex", …)` all true |
| AK-43 | S0b | Route `gpt-6.2-sol`, `xhigh`, `ultrafast` | Valid and admissible, which is what `dev_dispatch.py:739-743` asks of an attempt whose role is `reviewer` (`dev_ledger.py:915`); `writer_route` false, so a `builder` attempt is refused |
| AK-44 | S0b | `gpt-6.2-sol` on `fast`; `gpt-6-luna`, `gpt-6.1-terra` and `gpt-6.3-astra` on `ultrafast`; any model on `fast` | Refused, as on the base |
| AK-45 | S0b | A metered policy naming Sol; every default-tier route the base admits or refuses | Unchanged from the base |
| AK-46 | S9 re-test (D669) | Per-module audit stage on the frozen bundle in three arms: `gpt-6.2-sol` `medium` `ultrafast`; `gpt-6-luna` `medium` `fast`; `gpt-6-luna` `high` `fast`. Stage 2 on Sol for each. Two readers, blind to the model, score against K1–K22 | Each arm's run record (`tools/qa_cp5_retest.py`) shows the requested and observed model, effort and tier, 18 stage-1 calls and one stage-2 call on Sol, and identical prompt and bundle digests across arms. The record gives, per arm: found, partly, not found of 22; criticals raised and valid (every critical, declared-limitation rule applied); tokens in and out; wall time; and whether precision is ≥80%. The scores are frozen before the arm codes are revealed |
| AK-47 | S1 | Request block whose `Source:` names a file outside the run's pinned set (pre-flight step 6) | Driver exits non-zero before `codex` is started (the fake records no call); the log names the file |
| AK-48 | S1 | `--check-events` on saved events: one set reading only bundle paths, one with a read of `/Users/x/other.txt` | Exit 0; exit non-zero naming that path (D-C6) |
| AK-49 | S1 | Host instructions of every module, tool `search_source` | No instruction to call it stands without `HOST_READING`'s text saying the host has no such tool and to read the named files instead |
| AK-50 | S1 | Same, tool `calculate` | Same; the host text says to work the arithmetic and show it |
| AK-51 | S1 | Same, tool `read_pages` | Same |
| AK-52 | S1 | Same, tool `web_search` | Same; the host text says no web lookup is available and the gap is recorded as a live run does with web lookup off |
| AK-53 | S1 | Same, one row per other tool in the pre-flight tool list (`sec_efts_search`, `signal_search`, any further) | Same as AK-52 |
| AK-54 | S1 | Fake `codex` whose `--json` events include token counts and one compaction event | The log line carries the tokens and `compacted: true`; check L5 on that log fails naming the module (D-C9) |
| AK-55 | S1 | Driver with `--restore-all-registers` on a host run; the same option on a live launch | The scope file is written inside the new run folder; no built instruction cuts any of the 41; `git status` shows `CPOS_REGISTER_SCOPE.md` unchanged. Live launch: exit 2 (D-C13) |
| AK-56 | S2 | First prompt whose estimate exceeds the limit less the output reserve, for a listed model and for an unlisted one | Refused before any call, nothing sent; the unlisted model is judged by the lowest known limit |
| AK-57 | S5 | Built instructions of a Blocked-capable module with a cut list (CP-3) | Its gate register (T3.1) is exempt: the text says a Blocked module writes it whatever the scope cuts (D-A7(d)) |
| AK-58 | S5 | CP-2A and CP-4 built instructions | CP-2A holds no "Connection notes" section; CP-4 holds no instruction to try EDGAR when it has no lookup tool (D-A7(e), (f)) |
| AK-59 | S5 | Every module's built instructions against the registry's edges; CP-2G's | No module names as upstream a module not routed to it; CP-2G names CP-2, CP-2A and CP-2D as producers, none as a consumer, and is told to use CP-2D's bridge (A1) |
| AK-60 | S5 | CP-DR and CP-NEWS built instructions | "unresolved" is allowed only after the phrase search and the all-words search both return nothing |
| AK-61 | S5 | CP-4's built transport text; a T4C.4 incurrence row reading `Not tested: no maintenance level stated` | The text owes the label on tested maintenance rows only; the row is accepted by CP-4's script; a tested row with no label is still refused (cp3d F3) |
| AK-62 | S7 | `proof:connected` on a fixture run built to trip AK-32(a) | A capture newer than the build shows `proposed · to review` and the two figures on Overview and Deliverables (D-C13) |
| AK-63 | S8 | Delivery input with AK-15's compaction record for one module | That module's page and its delivered limitations each carry one Python-written line; other modules none |
| AK-64 | S8 | A source whose text states its date; a source that states none | Sources "Document date" shows the stated date; blank for the other, never a file time or a guess |
| AK-65 | S9 | Flag on, three modules | The request order is module, its audit, next module; the cross-module CP-5 runs last and is sent every audit |
| AK-66 | S9 | Flag on; run stopped after the second module's audit was accepted, then resumed | No accepted module or audit is requested again; the pinned history is unchanged |
| AK-67 | S9 | Flag on; an audit that fails three times; a plan whose audits' estimates exceed the pathway cap | The run stops after the third attempt as a module does; the over-cap plan is refused at planning, no cap raised |
| AK-68 | S9 | `tools/qa_cp5_retest.py` with a fake `codex`, stage 1 `gpt-6-luna` `high` `fast`, stage 2 `gpt-6.2-sol` `medium` `ultrafast`, on a three-handoff frozen fixture | Stage 1 calls carry Luna, `high`, Codex `priority`; stage 2 Sol; no launcher replay function is called; `retest-record.jsonl` has one line per call with requested and observed model, effort and tier; no dev-ledger write (D-C8) |

AK-28 and AK-29 fixtures are the forecast inputs block and the T2H tables of the two retained answers, copied by the coordinator and edited only by T0 as the rows say; the expected figures are the audit's, read from the module's own tables. AK-14 is keyed after S5's rewrite. Tiers are ledger ids (`fast` is sent to Codex as `priority`).

## 5. Driver contract (`tools/host_codex_driver.py`)

| Item | Contract |
| :--- | :--- |
| Input | The launcher command for a host run, the pinned-file list, `--model` (default `gpt-6.2-sol`), `--effort medium\|high`, `--tier default\|fast\|ultrafast` (ledger ids; `fast` is sent to Codex as `priority`, `default` sends none), `--writer` label, `--max-calls`, `--call-timeout`, `--restore-all-registers`, `--check-events` |
| Loop | Run the launcher. Exit 3: parse the request block, build the bundle, call Codex, place the answer, repeat. Exit 0: done. Exit 1 or 2: stop and report the launcher's reason |
| Bundle | A new folder outside the run folder holding `REQUEST.md` and copies of the `Method:`, `Source:` and `Handoff:` files; a named file outside the pinned set stops the driver before the call; removed by exact path after the call |
| Codex call | The spec's command, prompt on stdin, `XLOOP_CHILD=1`, no API key variable passed |
| Answer | Copied to the printed `Answer:` path only when Codex exited 0 and the file is non-empty UTF-8 |
| Failure | No retry of its own: the launcher's three attempts are the only retries. Any Codex failure stops the driver |
| Log | `driver-log.jsonl` and each call's `--json` events beside, not inside, the run folder: module, attempt, requested and observed model, effort, tier, tokens in and out, compaction, wall time, exit |
| Scope variant | `--restore-all-registers` writes the no-cut scope file into the run folder at test time; never written to the repository, never merged |
| Caps | `--max-calls` default modules × 3; `--call-timeout` default 45 minutes |

## 6. Approval card: routes, launch mode, ceiling

- Launch mode: separate CLI processes started by `tools/dev_dispatch.py --client codex`. The owner follows them through ledger updates and retained artifacts, not the Sub-agents page. Host-run Codex calls are also separate processes, started by the driver.
- Writers: Codex `gpt-6.2-sol` (the `mx-feature` role) at `ultrafast`, and `gpt-6-luna` (the `mx-scaffold` role, for a brief with a complete spec). D665 admits `ultrafast` for Sol only, so Luna runs at the `default` tier. Tier names are the ledger's: `default`, `fast`, `ultrafast`.
- Task review: `mx-precise` twice, as `gpt-6.2-sol` `xhigh` `ultrafast` and as Opus 5.5 `high`.
- Root cause after a failed first fix: `mx-autonomous` (Opus `high`) writes the smallest fix plan from the failed round and the probes; a fresh writer executes it. No line above 3 fix rounds; open findings then go to the owner.
- `mx-adversary`: S0b, S1, S3, S6, S7, S9 only. Never UI, docs or test-only diffs. The Caesars and ARCC keys are written by a reviewer route that builds no fix (Opus 5.5 `high`).
- Pre-merge, read-only, per PR: Fable `high`, Codex `gpt-6.3-astra` `high`, Gemini neon `xhigh`. Then `/code-review`; `/security-review` on S0b, S1, S3, S6, S7, S9. Each adds no round; only a High or Medium finding is acted on.
- Before each pre-merge review the coordinator runs `confidence-review`, `rewrite-tournament` and `/sweep refactoring discover changed-update` on the branch diff. S0 skips these and takes the batched `mx-feature` review.
- Route order (D665): `valid_route` refuses `ultrafast` with `xhigh` and `admissible_route` refuses every non-`default` route tier (`tools/dev_ledger.py:649-671`). S0b changes that for `gpt-6.2-sol` alone and is written and reviewed on routes the base admits. The routes above apply to every dispatch after S0b merges, or at once if pre-flight step 2 finds no refusal. A dispatch the ledger refuses is queued, never sent another way.
- Live-test calls (D-C8): every Codex call made by the driver or by `tools/qa_cp5_retest.py` is a test run, not a dispatch. It runs outside the dev ledger, so the ledger's route rules do not govern Luna's `fast` tier there, and it is logged in the run record with requested and observed model, effort and tier. D669's re-test is three arms of 18 stage-1 calls and one stage-2 call, 57 calls; the earlier trial used 22.8M input tokens (about 92% cached) and 400k output for one arm.
- `xloop:` (owner answers on the card; unanswered means no).
- Ceiling (proposed, D-C16): ten days from approval (was seven); four active workers, one slot kept for verification or recovery, at most two builders at once; 60 minutes per writer attempt, 45 per host module call; at most 14 host runs (was 10) and 1,100 Codex host calls (was 700). Planned: 11 runs (three B0, R-S4, R-S5, R-S6, R-S9, C41, three finals), at most modules × 3 calls each (66 on the deep pathway, so at most 726), plus 57 re-test calls; the three spare runs are for a rerun after a driver or Codex failure, never to pass a rule. Subscription routes only; no metered API; no provider call by the engine.
- Merge: the coordinator makes each PR merge-ready. The PR manager merges on the owner's word naming the PR, candidate and base.
- Ledger: one `agent=<name> fix-rounds=<n> gates-first-pass=<y|n|n/a>` line per task, written by the coordinator at merge, with requested and observed model and effort.

## 7. Live runs and scoring

Data rule (D668, D670): only the inputs of the three cases are sent to Codex; nothing else leaves the machine. The driver builds each bundle from the run's pinned files alone and refuses any other; L1 checks every call's events against the list from pre-flight step 6.

Run folders: `~/cos-live/qa-root-cause/<run id>/`. Cases (D670), sources copied, never modified: TDG 2024-09-30, `deep_credit_assessment`, as the audited run pinned them; Caesars, `earnings_update`, the three files of `~/Documents/final-workflow/cases/czr-2026q2-earnings-update/documents/`; ARCC, `covenant_refinancing`, `ARCC-FY2024-10K.pdf` and the legal captures of `~/Documents/final-workflow/runs/arcc-2024-001/sources/`. B0 runs on all three before any fix; R-n and C41 on TDG; finals on all three.

| Step | Who | Check |
| :--- | :--- | :--- |
| L1 | Coordinator | Driver run reaches exit 0; one completion record, `execution` `host-session`; the driver log has one line per call; `--check-events` exits 0 (no path outside the bundle in any Codex event), else the run fails and is not scored |
| L2 | Two blind readers (`mx-precise`), outputs in random order | TDG: K1–K22 each Fixed, Repeats or Not applicable, with the passage; the CP-6 list scored Right of 55; B0-TDG also beside the retained live Sol medium handoffs on K1–K22, the differences listed as host-against-live drift (D-C15). Caesars, ARCC: each key value Right, Wrong or Not written, with the passage |
| L3 | Coordinator | `tools/qa_signature_scan.py` on the run folder; counts per signature beside B0's |
| L4 | `mx-precise` | Every published Forecast row against CP-2G's tables, from the delivery JSON and from the page |
| L5 | Coordinator | Tokens and wall time per module from the driver log; a call with `compacted: true` fails L5 and that module is not scored (D-C9) |
| L6 | Recorded in `VERIFICATION.md` (trimmed to stay under 1,000 lines) | Run id, issuer, pathway, base, candidate, requested and observed model, effort and tier, scope "host session; automated checks; one run per arm" |

P5 re-test (S9, D669): the per-module audit stage on the frozen bundle in three arms, with the same handoffs, prompts and bundle: `gpt-6.2-sol` `medium` (`ultrafast`), `gpt-6-luna` `medium` and `gpt-6-luna` `high` (both on tier `fast`, sent to Codex as `priority`), run by `tools/qa_cp5_retest.py`. The cross-module stage runs on Sol for every arm. Two readers blind to the model score by the `cp5-hybrid-trial` method (key in `~/cos-live/cp5-hybrid-trial/key`, a new code-to-arm file kept from the readers): found of 22; precision as valid criticals over criticals raised, on every critical, not a sample, with a declared limitation never a valid critical; tokens; wall time. The report names the arms that meet D653's ≥80%. The route for the per-module stage is the owner's choice on those numbers; with no arm at 80% the flag stays off. C41: one TDG run with `--restore-all-registers`, compared with R-S5 on L2, L3 and L5.

Pass rule for the finals (D-C3). F-TDG: every K-fault whose cause a slice fixed is absent; the CP-6 score is at or above B0 on the 55-item list. F-CZR and F-ARCC: no key value is Wrong, and the Right count is at or above that issuer's B0. All three: a fresh `mx-precise` reviewer's sampled audit (8 claims and 3 recomputed figures per module, against the filings) finds no new High or Medium; L3's counts for carry 0-cite, presence counted as agreed and forecast row mismatch are zero; L1 and L5 pass. A failed rule goes to the owner with the run; it is not rerun to pass.

Browser proof (S4, S5, S6, S7, S8, S9, S11), per the coordinator spec: `npm --prefix web run proof:connected` on the candidate; `git rev-parse HEAD` equal to the candidate; captures newer than the run start; browser, viewport, route, fixture, expected and observed. Pages: Overview, Changes, Modules, Forecast, Evidence, Deliverables. Then Impeccable and `docs/design/web-interface-checklist.md`. Without a fresh capture the slice is built, not done.

## 8. PR checklist (each slice's PR body, unchecked)

- [ ] T0's key files unedited by T1; every row passes; each failed on the base for the reported cause
- [ ] Listed existing tests pass unedited; superseded rows named
- [ ] Both gates exit 0; no method file or `manifest.json` in the diff
- [ ] Reviewer probes re-run, exit codes listed
- [ ] Instructions diff against base attached (S5, S6, S9); flag-off byte identity (S9)
- [ ] Mutation results (S0b, S3, S6, S7, S9) and property results (S6)
- [ ] Live run recorded with base and candidate, L1 and L5 passed (S1, S4, S5, S6, S9, S11)
- [ ] Browser proof and critique recorded, or "browser proof missing" (analyst-visible slices)
- [ ] Ruling cited; ledger lines returned to the coordinator; `Not verified:` line

Not verified: no test of this plan has been written or run; the line counts per slice are estimates, and S1, S4, S5 and S8 may need splitting (S5 gained the notice, A1 and the CP-4 rule; S1 the event check and the scope variant); that Codex `--json` events carry file reads, token counts and compaction (pre-flight step 3 settles it; AK-48 and AK-54 depend on it); where the launcher reads the scope file, so how AK-55's variant reaches a host run from S1's files alone; the module lists of `earnings_update` and `covenant_refinancing`, whether they run CP-2G or CP-6, and so their call counts inside the 1,100 ceiling; the as-of dates of the Caesars and ARCC cases; which ARCC files are the legal captures beyond `legal-web-captures.json` and `legal-retrieval.json`; the 30-value key size is the architect's, not ruled; whether S0b is needed at all (`dev_dispatch.py:747` against the route field; pre-flight step 2); `uv run --with mutmut` under the dep guard; that the superseded rows of `tests/test_cpos_launch_host.py` and `tests/test_cpos_register_scope.py` are the only existing tests the changes contradict, and that `tests/test_method_scripts_cp4*.py` exists under that name; the web component file names for S7 and S8, and that their overlap is only the proposal components; that `tests/test_cpos_launch.py` exposes `all_instructions` for every pathway; that the audit's probe scripts still exist in the scratchpad; the retained CP-2G fixtures give the audit's figures when re-run, the shape of `rate_increase` in the inputs block, and AK-28c's 1,601.4 (1,525.1 × 1.05, by hand); whether the notice changes pinned instruction hashes; the retained live Sol medium handoffs for D-C15 were not opened; the exact line forms of the eight action-bias values (AK-35); the sampled-audit size is the 2026-11-17 protocol's, not ruled; that `AGENTS.md` takes the ninth exception without a new line; that Codex takes `priority` for `gpt-6-luna`; one run per arm is an observation, not a measured difference; public GitHub was not searched (changes inside existing code).

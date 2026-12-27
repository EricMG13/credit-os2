# Verification record

Keep one running record here. A pass applies only to the stated scope. Earlier verification of the
engine is in [EricMG13/final-workflow](https://github.com/EricMG13/final-workflow)'s
`VERIFICATION.md`, which also keeps the retained runs this copy leaves out.

## 2026-12-27 — Repair 9 `fast tests` failures on `iq/all` (`53f1b22e8`, run `52042271984`)

- **Scope.** Restores legacy screens/watchlists `revision`/`revisionToken` projection when `CREDIT_OS_IQ_AUTHORITY` is unset (`watchlists.py`, `screens.py`, `test_iq_save_origin_authority.py`), restores legacy non-object PUT 400 error wording (`watchlist_routes.py`), deduplicates `install.Family` by latest version in `test_iq_store_v2.py::test_r77`, and aligns `test_iq_workbench_titles.py` with `workbench_schema` v5 backup and 10-column `turn_inputs`. Zero frozen answer keys edited.
- **Evidence.** Pending GitHub Actions CI (`checks`, `iq targeted tests`, `iq-proof.yml`, and manual `fast tests` workflow dispatch) on the PR head.
- **Reviews.** Root-cause plan by mx-autonomous; initial implementation by mx-feature; Gemini pre-merge reviews (mx-precise rewrite-tournament KEEP 0H/0M, mx-autonomous confidence-review 0H/1M, mx-adversary Combined Pass 2 0H/2M/1L) plus fix round 1 closing M1 (v1 revisionToken under save authority), M2 (per-row _wire_bytes/_check_budget), L1 (literal backup filename), and CI ruff SIM118; scoped re-review pending.
- `task=IQ-ALL-FAST-TESTS-FIX agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=1 gates-first-pass=n`
- **Not verified:** GitHub Actions CI (`checks`, `fast tests`, `iq-proof.yml`), non-Gemini review seats (Claude `/code-review`, `/security-review`, `mx-architect` whole-branch seat, Codex Combined Pass 1), `/sweep refactoring discover changed-update`, and local `pr_combined_check.py` (prohibited locally).

## 2026-12-26 — Connected Research P1 Wave 1: IQ preview workspace and selection controls (PR #1410, 10A + 10B, transfer `cr-v4-p1-w1-a2b32d1f2accaa9f`)

- **Scope.** Combined integration PR #1410 on `iq/all` (`de02ed9b9`) from verified Wave 1 composed candidate `03ff1a9eb` (12 stacked slices: `10B-1`..`10B-6` + `10A-1`..`10A-4`; 70 files, +6,825/-557 lines; run `connected-research-v4-p1-w1-rev5`, 86/86 attempts settled), followed by an owner-authorized PR-manager root-cause repair pass closing H1–H3, M1–M10, L1–L10, bandit, knip, `classes.test.mjs`, legacy IQ/watchlist/screen/S12a compatibility, and `iq-proof-workbench.mjs` live streaming. Adds host-private v2, external authority sync, workbench v5 durable `inherited_history` provenance, opaque selection store and routes, Luna-only admission/execution guards, durable refusal purge, and IQ preview workspace (`BlankPicker`, `SelectionUnavailable`, collapsed rail, right panel, starter alignment, D33 polish). All three flags (`iq_workspace_preview`, `iq_preview_send_enabled`, `iq_selection_writes_enabled`) remain default OFF; frozen `chat_schema.py` and `chat_store.py` are untouched.
- **Evidence** at `03ff1a9eb` (coordinator D41 local verification; GitHub Actions CI runs on PR #1410): `quality_gate.py` 0 findings (36 changed Python files, 6,306 lines), pytest 167 passed / 7 platform skips / 0 failed (incl. sealed `AE-8`), Vitest 73/73, `tsc --noEmit`, ESLint, Prettier, 4 Vite bundles exit 0; live Chrome proof 7/7 (0 console errors) + Claude B Fable 5.2 Medium D33 Impeccable/Unslop PASS (`p1-w1-d33-fable-2`). PR #1410 root-cause repair pass checks pending GitHub Actions CI on the updated head.
- **Reviews.** `10B` (`c0745b5d1`): Codex Astra High PASS (`p1-w1-10b-recheck-astra-3`, permanent grade `Bad`, 3rd fix under `W1-RCA-D1` — flagged to owner per D610) and Claude B Opus 5.6 XHigh sensitive/invariants PASS (`p1-w1-10b-recheck-opus-3`). `10A` (`7e72893ec`): Codex Astra High PASS (`p1-w1-10a-recheck-astra`, grade `Good`/`OK`). PR-manager combined pass 2 (Gemini Neon High), `confidence-review`, and `rewrite-tournament` run on the PR diff; scoped Gemini `mx-adversary` and `mx-precise` re-reviews on the PR #1410 root-cause repair pass all PASS `0H/0M`. Named gaps: Claude `/code-review`, `/security-review`, Claude `mx-architect` whole-branch pre-merge seat, `/sweep refactoring discover changed-update`, and local `pr_combined_check.py` (prohibited locally).
- **Ledger** (`10B` above 2 fix rounds, flagged to owner under D610):
  - `task=V4-P1-W1-10A agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=n`
  - `task=V4-P1-W1-10B agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n`
- **Not verified:** GitHub Actions CI (`checks.yml`, `iq-proof.yml`, Windows/security) on the PR #1410 repair-pass head; live Chrome rendering of `BlankPicker` and `changed` 3-offer strip while `iq_selection_writes_enabled` stays default OFF; live paid execution.

## 2026-12-26 — V4-00C-offline, part 3: browser proof of the packages (#1408, on #1407)

- **Evidence** at `97d21f7be`: the [package](https://github.com/EricMG13/credit-os2/actions/runs/51893342989), [Overview with Snapshot](https://github.com/EricMG13/credit-os2/actions/runs/51893343031) and [Forecast](https://github.com/EricMG13/credit-os2/actions/runs/51893343043) proofs pass. Six packages go through the ordinary form, run and publication, first held and then shown in one process, and are compared with the frozen values. No product code changes. Reviews are those of #1407.
- `task=V4-00C-offline-3b agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=3 gates-first-pass=n`
- **Not verified:** the drawer timing check in the shared proof fails by chance on slow runners (`motion-proof-s7a.mjs:260`); it is not part of this change.

## 2026-12-26 — V4-00C-offline, part 3: six synthetic new-issue packages and what the reader sees (#1407, on #1406)

- **Scope.** Frozen rows V4-K3-01 and 04 to 17, and the last correction of parts 2 and 3 (D1672). The proof service admits only the six frozen packages. The tranche row shows status and count, and every missing call or unreadable file has a plain reason. The score average leaves every Overview reply.
- **Evidence** on #1408's commit `97d21f7be`, which contains this one: [tests](https://github.com/EricMG13/credit-os2/actions/runs/51893344265) pass, 13 cases fail on the code before the correction, and six wrong builds are caught. One older test, `test_a_source_that_is_not_a_worksheet_is_skipped_with_a_logged_reason`, fails with and without the slice. [Fast tests](https://github.com/EricMG13/credit-os2/actions/runs/51893359914) pass.
- **Page time.** A research or earnings run without a price file is now rechecked on every read ([timing](https://github.com/EricMG13/credit-os2/actions/runs/51896215363), one run, two runners): Library reply 1.2 to 1.7 ms before, 12.6 to 21.2 ms after; Overview reply over all runs 11.3 to 16.3 ms before, 22.8 to 36.1 ms after. Runs with a price file do not change. The owner accepted this for now (D1676); a faster recheck for every run type is a separate change.
- **Reviews,** parts 2 and 3 as one diff. Task reviews: Gemini and Claude pass, Astra two Medium, closed. Combined passes, ordering, sensitive with the security method, and `/code-review`: their Medium findings went to a root-cause review and the last correction. Final challenge on the corrected commit: pass, eight Low: older runs without proof of their type (D1675), the page time (D1676), two merge notes, and four for the end batch. Impeccable: nothing above P3.
- `task=V4-00C-offline-3 agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=3 gates-first-pass=n`
- **Not verified:** a real new-issue run. V4-K3-02 and V4-K3-03 stay open (C-3). A lost price file on a secondary, research or earnings run still gives no reason, as before.

## 2026-12-26 — V4-00C-offline, part 2: browser proof of the hold (#1406, on #1404)

- **Evidence** at `c64ade4da`: [the proof](https://github.com/EricMG13/credit-os2/actions/runs/51873421871) passes and fails on the old code because the spread is in the reply. With the decision off nothing is shown or sent; with it on inside the proof's own process the same run shows the frozen values. No product code changes. Reviews and fix rounds are those of #1404.
- `task=V4-00C-offline-2b agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=3 gates-first-pass=n`
- **Not verified:** nothing beyond #1404's line.

## 2026-12-26 — V4-00C-offline, part 2: deal fields of new-issue runs are held back (#1404, on #1401)

- **Scope.** Run `connected-research-v4-p0-00b-00c`. Frozen rows V4-K3-18, C6-1 to C6-4, C12-1 to C12-8, A3-1 and A3-2. One constant, `RELEASE_PRIMARY_DEALS`, is off; no setting, request or page reaches it. The Overview, the Library reply and the Credit Snapshot give a reason in place of the fields and the score. It holds only together with #1406 to #1408: later reviews of all four corrected it in #1407.
- **Evidence** at `815fe54ab`: [tests, failing on the old code for the stated causes](https://github.com/EricMG13/credit-os2/actions/runs/51870266306), checks and the Overview with Snapshot proof pass; [fast tests](https://github.com/EricMG13/credit-os2/actions/runs/51871825472) show no new failure.
- **Owner rulings.** The Snapshot answer key stays as it was and its two test files run with the decision on (D1664). The score average leaves the reply (D1667, done in #1407). Older runs that cannot prove their type: D1675.
- **Reviews.** Four task rounds by Astra, Gemini and Claude, with a root-cause review after the second. The two Medium findings left were closed in part 3 on the owner's word (D1668).
- `task=V4-00C-offline-2 agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=3 gates-first-pass=n`
- **Not verified:** a real new-issue run, which stays closed.

## 2026-12-25 — V4-00B, 2 of 2: web search can be chosen only where the server allows it (#1403, on #1402)

- **Scope.** The rest of the frozen web search example, V4-G4-01 to 47. A stale choice is dropped and does not return, and an old chat reply cannot replace a newer one after a change of chat.
- **Evidence** at `b18a03693`: [checks](https://github.com/EricMG13/credit-os2/actions/runs/51860822742) and [the Research notes proof](https://github.com/EricMG13/credit-os2/actions/runs/51860822675) pass. The 31 web search tests [fail on #1402's code](https://github.com/EricMG13/credit-os2/actions/runs/51852062272), because the control is not disabled. The fast tests are recorded under #1402.
- **Reviews.** The same as #1402, on one diff. The last test corrections close the three points of combined pass 1 and the final challenge.
- `task=V4-00B-2 agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=1 gates-first-pass=n`
- **Not verified:** a real web search. A new chat says "not enabled" until its first reply (ruling C-13), which slice 20A must settle before it turns the gate on.

## 2026-12-25 — V4-00B, 1 of 2: Snapshot and publication wording, and the server's web search answer (#1402, base `iq/all` `f4d816a4b`)

- **Scope.** Run `connected-research-v4-p0-00b-00c`. Frozen rows V4-K4-22, V4-K7-09, V4-G4-25 to 29, 44 and 45. The web search example as a whole holds only with #1403. No refusal, gate, setting or permission changes; web search stays off. `tests/test_iq_workbench_titles.py`, the W1a answer key, gains the new reply field and three stricter checks, confirmed by the owner (D1665).
- **Evidence** at `22a15e6c2`: [checks](https://github.com/EricMG13/credit-os2/actions/runs/51860823205), [IQ server tests](https://github.com/EricMG13/credit-os2/actions/runs/51860823249) and [browser proofs of Forecast and Research notes](https://github.com/EricMG13/credit-os2/actions/runs/51860823212) pass. The new [tests](https://github.com/EricMG13/credit-os2/actions/runs/51852055861) and [proofs](https://github.com/EricMG13/credit-os2/actions/runs/51852058901) fail on the base for the stated causes. The [fast tests](https://github.com/EricMG13/credit-os2/actions/runs/51865388708) pass on #1403's head, which contains this one.
- **Reviews,** both pull requests as one diff. Task: Astra, Gemini and Claude, two rounds; at the end Gemini and Claude pass, and Astra holds one Medium that is also on the base, which the owner put in a separate change (D1661). Sensitive review with the security method, combined passes 1 and 2, final challenge and `/code-review`: pass. Later commits change tests only. Impeccable on the rendered states: nothing above P3.
- `task=V4-00B-1 agent=mx-feature route=codex/gpt-6.2-sol/high/standard fix-rounds=1 gates-first-pass=n`
- **Not verified:** publication with an approved policy, and web search with its gate on in a real service. Both stay closed.

## 2026-12-25 — Connected research V4, slice V4-00C-offline, part 1: frozen synthetic inputs (data only)

- **What.** `proof/syn-k3/` holds the 20 input files of an invented new-issue loan: sources, market extracts, contexts, module answers and the edits for five variants. Nothing reads them yet. Parts 2 and 3 do.
- **Review.** Written by Claude; Codex (`gpt-6.3-astra`, high) and Gemini (`gemini-4-neon-xhigh`) recomputed or checked them and have no objection. Manifest sha256 `71dbeed7bf4fc79b81387eeb838120acb8db8231c8eacdd0bc91605e1b48dc5c`.
- `task=V4-00C-offline-1 agent=mx-adversary route=claude/claude-opus-5-6/xhigh/standard fix-rounds=2 gates-first-pass=n/a`
- **Not verified:** the unchanged proof launcher still refuses this case; part 3 admits it. The issuer, loan and figures are invented and prove nothing about a real one.

## 2026-12-25 — The Saved views focus test no longer fails by chance (#1398, one web test)

- **Cause.** `react-aria` 3.53.1 blurs and refocuses a dialog 500 ms after it opens (a VoiceOver workaround). In this test the refocus takes one animation frame, and the last check of "D1587 returns focus to Delete after Cancel while busy" looked once, so it failed when it landed in that frame. The app is right.
- **Proof on the old test.** Forcing that step just before the check [fails it](https://github.com/EricMG13/credit-os2/actions/runs/51792430108). Of 80 runs that reach the check 6 ms apart, 5 fail with the CI error, and 3 in [a second series](https://github.com/EricMG13/credit-os2/actions/runs/51793255398); with the step held back, none does.
- **Proof on the fix** at `65362ad85`. The check now waits for focus to return. The forced case and all 80 timed runs [pass](https://github.com/EricMG13/credit-os2/actions/runs/51793025224), and it still fails when the app is changed so that Delete takes the focus.
- **Review.** Codex (`gpt-6.2-sol`, xhigh): approved, no findings.
- `task=saved-views-focus agent=mx-scaffold route=claude/claude-sonnet-5-5/low/default fix-rounds=0 gates-first-pass=y`
- **Not verified:** no browser run, because no app code changes. The open D1587 point on focus after a failed delete in Chrome is untouched.

## 2026-12-25 — The AK-DG9 cost check no longer fails on a random hash (#1397, one answer-key test)

- **Cause.** The resume reply ends with a SHA-256 approval digest that changes on every run. About 1.5% of them contain `999`, the figure `test_ak_dg9_non_gpt_resume_and_cap_of_error_hide_monetary_text` looks for. The owner approved this answer-key edit.
- **Change and proof.** The test holds the digest to exactly 64 lowercase hex characters, then searches everything else as before. [Run](https://github.com/EricMG13/credit-os2/actions/runs/51788335233) at `7363200dc`: the file's 28 tests pass. With a digest forced to contain `999`, the old test fails and the new one passes. With the figure leaked into another field, or put in place of the digest, the new test fails.
- **Review.** Codex (`gpt-6.2-sol`, xhigh): approved, no findings.
- `task=ak-dg9-digest agent=mx-scaffold route=claude/claude-sonnet-5-5/low/default fix-rounds=0 gates-first-pass=y`
- **Not verified:** the full fast tests were not run, because only this test changes.

## 2026-12-25 — Coverage replies without a spend field are no longer unpacked (#1396)

- **Cause.** The R-F5 filter (#1319) decoded, copied and compared every Coverage reply, about 17 ms on each table request. [`main` against `iq/all`](https://github.com/EricMG13/credit-os2/actions/runs/51778631600) on six runners: `test_perf_budgets` passed 18 of 18 and 8 of 18. [With the filter switched off](https://github.com/EricMG13/credit-os2/actions/runs/51779735005) it passed 8 of 8.
- **Change.** A Coverage body is encoded by the server itself, so its bytes are searched for the spend key names and for `\u00` escapes, and only a body that could hold one takes the full path. Every other route is unchanged, and R-F5 still holds.
- **Timing at `2b9cf8a41`**, medians in ms for `main`, old `iq/all`, fix, on [four runners](https://github.com/EricMG13/credit-os2/actions/runs/51780350196): 150 issuers, new view 15.7, 37.0, 20.7; repeated view 8.9, 29.4, 13.1; 1,000 issuers, 95th percentile 73.7, 159.6, 74.6. `test_perf_budgets` passed 12 of 12, 4 of 12, 12 of 12. About 4 to 5 ms per request remains.
- **Tests.** The no-unpacking test fails on the old code for the measured cause. [Fast tests](https://github.com/EricMG13/credit-os2/actions/runs/51780366445) at `2b9cf8a41`: every shard passes. At `f4f70e54b`, which only adds tests: [149 affected tests pass, and all five weakened versions of the check are caught](https://github.com/EricMG13/credit-os2/actions/runs/51781469145).
- **Reviews.** Codex (`gpt-6.2-sol`, xhigh): approved, one Low. Security (`mx-adversary`): PASS, two Low. All were test gaps and are closed. Its Info notes describe bodies no Coverage handler produces (UTF-16, malformed JSON).
- `task=coverage-reply-filter agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=0 gates-first-pass=y`
- **Not verified:** no browser run, since the reply bytes do not change; timing was measured on Actions runners only.

## 2026-12-25 — Three outdated instruction expectations on `iq/all` (#1395, tests only)

- **Causes.** AK-39's fingerprints for the two pathways that hold CP-2G were not refreshed when #1385 changed CP-2G's instructions on purpose (D1620). [Comparing both revisions](https://github.com/EricMG13/credit-os2/actions/runs/51772710108) shows only CP-2G's text moved, and in `workflow.json` only its hash. The declarations test did not know that primary and secondary runs, unlike research runs, ask CP-0 for document coverage and CP-5 for a grounding review; it now expects each once and compares every other byte as before.
- **Evidence.** [Fast tests](https://github.com/EricMG13/credit-os2/actions/runs/51772894338) at `ed4935d7d`: the three tests pass. Two others failed in shard 2: `test_perf_budgets`, which also failed at the base (a real slowdown, not the runner; repaired in #1396), and `test_ak_dg9_non_gpt_resume_and_cap_of_error_hide_monetary_text`, which looks for `999` anywhere in a reply and met it inside the resume reply's approval hash (repaired in #1397). Neither reads a changed file, and neither is repaired here. Codex inspection (`gpt-6.2-sol`, xhigh): approved, no findings.
- `task=iq-all-stale-expectations agent=mx-scaffold route=claude/claude-sonnet-5-5/low/default fix-rounds=0 gates-first-pass=y`
- **Not verified:** no live model run.

## 2026-12-25 — Connected research V4, slice V4-00A: expected results accepted before any build (records only)

- **Scope.** Run `connected-research-v4-p0-00a`, base `iq/all` at `d9e1110112fe435a74e5425832b3fae1da28a9de`. The slice is nine private files of expected results and the selection interface. This entry is its versioned receipt; no code, test or configuration changed.
- **Package.** Version r5, manifest SHA-256 `bcd155a270a1fa3565294751eeeb13ed857e0a8287ff291cd63678e16a2659df`; acceptance record SHA-256 `6ea5c80ff18618c4936517b8998fc418a25ab1e1858898783c3295db5df5dc80`. Governing specification `e26f973709071007bd4f57c91c87c2a093069dc49cb1a7e5fd0f07ed03422530` and plan `0d90d0be5413cbda62b15eac8f12623d411966c45af53e5ed9161aea3c8df672`.
- **Disposition (D1634).** The owner accepted r5 with four binding conditions, three on the 10A/10B card and one on the 40D card. An independent author settles each before that card's writer starts. Codex had graded r5 for rework: two High and one Medium, which became the first three conditions, and one Low on the coverage map, not carried. Claude passed it with one Low, covered by the third.
- **Also due on the 10A/10B card.** The 44 open entries O-01 to O-44 and V4-UN-16, each before the part that needs it starts. Meeting the three conditions does not clear them.
- **Held.** Section 25 of the package's expected observations is the full list and governs. It holds: the real K3 case, and with it 00C, P0 closure and every deal field that depends on it; rows that need an issued note edition, and refusal rows whose positive control needs one (D04a), because a general refusal proves nothing about its own cause; the authorised source-row resolver and its policy; the 40D agreement-version record and replacement link; the private venue for T06; an approved feed; LL-2 and the loan method's approval; web answers with the switch on; V4-K8-34 and 35 until U-07 is also ruled on the 40B card; V4-R5-31 until 60B's app definitions and bindings exist; and V4-R5-17c and V4-R5-17p only, until the integrated 10A/10B candidate passes both reviews. AE-9 stays its own obligation.
- **Evidence at the base.** The sealed AE-1 to AE-8 answer keys are unchanged and none failed or was skipped. That [run](https://github.com/EricMG13/credit-os2/actions/runs/51737762329) as a whole failed on four other tests, recorded separately for repair. The topic-groups browser proof [passed](https://github.com/EricMG13/credit-os2/actions/runs/51703766916).
- `task=V4-00A agent=mx-adversary route=claude/claude-opus-5-6/xhigh/standard fix-rounds=4 gates-first-pass=n/a` (two ordinary corrections, then one each by owner decision: D1630, D1632)
- **Not verified:** nothing in the package was run against product code; its statements about current behaviour come from reading source, apart from the retained proofs they cite. The installed application revision is not known. No Gemini review: this run was approved for Claude and Codex only. 00B and 00C-offline are not approved.

## 2026-12-25 — Host driver fixes, separate cash tax and working capital, one file-list request (#1385, into `iq/all` at `68124a91e`)

- **Host drivers.** Claude retries, brace patterns, sandbox-blocked reads, long reads and OCR feedback each have a regression that fails on the old code for its cause. [Run](https://github.com/EricMG13/credit-os2/actions/runs/51666399932) · [inspection finding](https://github.com/EricMG13/credit-os2/actions/runs/51667963029) · [long reads](https://github.com/EricMG13/credit-os2/actions/runs/51672187083)
- **CP-2G (D1620).** The instruction asks for `cash_tax_pct_revenue` and `working_capital_pct_revenue` when CP-1 supports them, or a stated reason. The check gives one correction per answer. Affected tests, answer keys, launcher proof, web tests, types, lint and both quality gates pass on `35392c3c6`. One launch test fails there and on `28df4b7f5` alike: `test_the_declarations_change_no_instruction_byte_but_cp4s_source_gate`, out of date since the Trust Strip text. [Run](https://github.com/EricMG13/credit-os2/actions/runs/51689117567) · [same failure without the change](https://github.com/EricMG13/credit-os2/actions/runs/51684330770)
- **Pinned outputs.** The proof example `proof/handoffs/CP-2G.md` now gives both drivers. Putting its old sha256 back into the four coverage outputs reproduces their former hashes, so nothing else moved. [Run](https://github.com/EricMG13/credit-os2/actions/runs/51684330770)
- **File list.** The Evidence page could request the model file list twice when the preload settled between the tile's commit and its effect, which failed `web tests shard 2` once. The regression fails 10 of 10 on the old code; the file passes 40 of 40 under load on the fix. [Cause](https://github.com/EricMG13/credit-os2/actions/runs/51694708287) · [proof](https://github.com/EricMG13/credit-os2/actions/runs/51695765848)
- **AE-9, private, Codex only by owner decision.** Three real-document cases exit 0: primary and secondary at `7486472f8`, annual report at `32d494cf7` (one resume after the 45-minute limit). Every call stream is clean, 18 modules each, and each delivery rebuilds byte for byte. Later commits change no code those runs used, except that the first two cases predate the CP-2G contract; both declined to forecast.
- **Fidelity, annual-report case.** All nine written case-years state cash tax and working capital, equal to the calculation within 0.01, and the two sum exactly to the combined figure. The Forecast page, opened in a browser on `a17d6fcdc`, shows both drivers as percentages under the combined one and both amounts in the grid, equal to the exact forecast after rounding. Inflows are in brackets on both.
- Accepted limits: D1609 (a run begun before the OCR change can stop on resume) and D1621 (one rare correction needs a second attempt).
- `task=ae9-driver-followups agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n`
- `task=ae9-long-reads agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=0 gates-first-pass=y`
- `task=cp2g-separate-tax-wc agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=3 gates-first-pass=n` (two rounds, then the root-cause build)
- `task=evidence-file-list-race agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=0 gates-first-pass=n`
- **Not verified:** no Claude AE-9 run completed, and Provisional Terms and per-tranche proposals were not shown by a live run (D1615, D1617). The Trust Strip's evidence and grounding parts read as withheld or not assessed in all three cases. The Credit Snapshot was checked for signs only, not in a browser. No Gemini review (owner, Claude and Codex only). #1379's own route and rounds are in its session's ledger.

## P5-0 — Reconcile main into IQ

- Base `3bd6f9d3101828adf273c200cf8e28644729e8ac`; source `7be6a31ff2a3e74a5ef9f08ec733ed5a010c2b99` (#1254, #1255, #1279, #1294).
- #1294 carries the CP-1 proof pathway cap (#1287), the fail-closed Copilot timeout rule (#1288), least-privilege workflows (#1289), the host-driver child fixture fix (#1291), and the pypdf legacy configuration fix (#1293).
- `file_classifier.py` wraps `PdfReader` construction in `pypdf_reader_context()`. `tests/test_pdf_text.py` checks clean and confidential PDF classification after the `JBIG2DEC_BINARY` import-time PATH change.
- HTTP profile changes use `set_profile_type_as_sign_in_admin`, sharing the existing write transaction with the local-operator `set_profile_type_as_admin`. HTTP disable still uses the sign-in Admin guard. A dormant `LOCAL_IDENTITY_KEY` row cannot satisfy that guard.
- The ACL fixture accepts the forwarded `follow_symlinks` argument. The startup fixture supplies both built pages and a front asset. The spend fixture creates the run state directory before writing the real ledger records.
- Workflow tests confine `CI_RUNNER` to `checks.yml`, require `iq-tests.yml` and its preflight job, and check that job's hosted runner and dispatch-only condition even without job-level permissions. The workflow trigger allowlist, exact permission checks and checkout prohibition still apply.
- On round-1 head `031363b1b0187949b1b7d35ac510e3ad7d124e94`, the quality gate failed on `PLR0913` for the six-parameter profile setter. [Checks 51558606159](https://github.com/EricMG13/credit-os2/actions/runs/51558606159)
- On the original reconciliation `1f775baf55b8f83d7f37ffb1deff55732679ac7e`, fast-test shards 2, 4 and 5 failed, shard 1 passed, and shards 0, 3, 6, 7, 8 and 9 timed out. The IQ dispatch reported 1 failure and 3,729 passes. [Fast tests 51555278672](https://github.com/EricMG13/credit-os2/actions/runs/51555278672) · [IQ dispatch 51555283173](https://github.com/EricMG13/credit-os2/actions/runs/51555283173)
- `task=p5-0-reconcile-main agent=mx-feature route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=2 gates-first-pass=n/a`
- **Not verified:** Final-SHA GitHub Actions results, including the quality gate, repaired fixtures, sealed acceptance cases, all ten fast-test shards, full IQ dispatch, browser proofs and Windows compatibility. Both performance budget failures from the original reconciliation await isolated reruns.

## P0-1 — Main reconciliation into IQ

- Merged `origin/main` `e25b3dd64a4056ce3907ebef0718b6140508e9a7` (#1235, #1239, #1240, #1258, #1268) into the `iq/all` W6 tip `7008e1752817839025912bbed0b9ff6d4d469ba1` (Workbench W0 through W6, #1242 through #1266, plus the `pypdf` 7.2.0 bump on `iq/all` in #1267).
- All 15 D-IQ-13 deferred files listed in `is_frozen_drift` in `.github/workflows/iq-tests.yml` match `7008e1752`, `7fa0e10da`, and `486404dad` byte for byte.
- `.github/workflows/iq-tests.yml`, `.github/workflows/iq-proof.yml`, `web/scripts/iq-proof-*`, `tools/dev_dispatch*`, `tools/dev_ledger.py`, `tools/dev_claude_activity.py`, and `tools/dev_done_gate.py` match the W6 tip `7008e1752`. `tools/host_codex_driver.py` matches `origin/main` commit `acd63437d`, which added PDF staging.
- Actions configuration groups `checks` by ref, `iq-tests` by PR, `iq-proof` by PR or SHA and script, and `fast-tests` by SHA. The merge diff matches neither IQ workflow's PR path filters. `iq-proof` and `fast-tests` support manual dispatch.
- On `3026f132b`, `checks.yml` and the `iq-proof.yml` Workbench proof passed. [Checks run 51182948740](https://github.com/EricMG13/credit-os2/actions/runs/51182948740) · [Workbench proof run 51182993794](https://github.com/EricMG13/credit-os2/actions/runs/51182993794)
- On the same revision, only shards 4, 5, 7, and 8 of `fast-tests.yml` reported results. Those shards surfaced pre-existing baseline failures in D-IQ-13 deferred IQ tests, the `pypdf` 7.2.0 `JBIG2DEC_BINARY` shard interaction, `test_host_cp8_signal_authority_hardening.py`, and `test_iq_web_search.py`. These are tracked separately in `P0-3` and pre-existing baseline follow-ups. [Fast tests run 51182987838](https://github.com/EricMG13/credit-os2/actions/runs/51182987838)
- `task=p0-1-sync-main agent=mx-feature route=codex/gpt-6.2-sol/xhigh/ultrafast fix-rounds=0 gates-first-pass=n/a`
- **Not verified:** fast-test shards 0, 1, 2, 3, 6, and 9 timed out at 30 minutes and reported no result; live runner capacity and manual browser fidelity review on this merge.

## 2026-12-22 — Remaining #1093 split PRs integrated: PR-B (#1261), PR-G (#1260), PR-F (#1259), PR-C (#1257), PR-E (#1256)

- **Scope:** Single integration PR combining five disjoint reviewed `#1093` split PRs via merge commits (no rebase) onto `#1255` (`adb37740d`), closing originals linked after merge per `docs/rulings/2026-12-02-pr-manager.md`:
  - **PR-E (`#1256`, `5878a2f68`, items `#17, #18`):** carry identity under `_LOCK`, guarded `BaseException` cleanup & single-`_touch` rollback in `submissions.py`, `_kill_group` / `_warn_stderr` in `host_codex_driver.py` (`+385/-53` prior to 1-line format commit). Reviews: `mx-precise` + `mx-invariants` **PASS** (R1 `4a39c4570`); `ruff format` fix `5878a2f68`.
  - **PR-C (`#1257`, `799f71335`, items `#6, #7`):** barrier-guarded authority replay (`current.retain(...)`), `_writers_by_module`, partial purge keeping held/shared SHAs, additive `_record_unpurged_held`, sticky `prior_unpurged` in `cpos.py` (`+528/-45`). Reviews: `mx-precise` + `mx-adversary` (`c55d74d80`) + R2 `mx-invariants` & `mx-precise` (`799f71335`) **PASS**.
  - **PR-F (`#1259`, `919a032ef`, items `#19, #20, #22, #23`):** 34+44 disjoint bare-host TLD partition in `news_pack.py`, Fitch possessive in `email_parsers.py`, `is_period_label` alias in `statement_extract.py`, sticky header/column state in `statement_lines.py` (`+334/-17`). Reviews: R2 `mx-precise` **PASS** (`0H/0M/1L/1I`).
  - **PR-G (`#1260`, `86929c654`, items `#24–#27`, `D1559`):** `store.output_label` root attempts (rejects `\x00` and bare `.`/`..`), `_unit_text` across all 4 `_Source` readers, whole `$5.2 billion` prose clip, `regular_open` / `README.md` `O_NOFOLLOW` docs (`+387/-16`). Reviews: R2 `mx-precise` **PASS** (`0H/0M/0L/0I`).
  - **PR-B (`#1261`, `d0053052b`, items `#3, #4, #5`, `D1560`, `D1561`):** `CREDIT_OS_ACCOUNTS_DIR` notice, `LOCAL_IDENTITY_KEY` counted in `_require_admin_remains`, hardened v4 `accounts.db.before-v4` backup (`O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC`, `fstat` `(st_dev, st_ino)`, `fchmod` capped `0o600`, `TemporaryDirectory(dir=backup.parent)`, `from None`, parameterized `_has_acl(..., follow_symlinks=...)`) (`+807/-16`, 823 lines waived by owner). Reviews: `mx-invariants` (`a59057eaf`) + R2 `mx-adversary` & `mx-precise` (`d0053052b`) **PASS**.
- **Named Gaps (owner-approved):** D539 Claude seat, `pr_combined_check.py` waived (HTTP 402), `fast-tests.yml` waived (`#1257` `51123397904` hit the same 3 unrelated pre-existing failures + 6 cancellations; per `docs/rulings/2026-12-15-no-fast-test-gate.md`), `D1559`–`D1561` confirmed (no standalone ruling files), PR-B 823-line soft cap waived, live Linux POSIX ACLs & Windows runtime paths not executed on macOS.
- **Fidelity:** Each constituent PR passed `checks.yml` 14/14 individually on its exact merged SHA above; integrated head awaits `checks.yml` 14/14.
- `task=split-1093e agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=1 gates-first-pass=n` (PR #1256)
- `task=split-1093c agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=2 gates-first-pass=n` (PR #1257)
- `task=split-1093f agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=2 gates-first-pass=n` (PR #1259)
- `task=split-1093g agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=2 gates-first-pass=n` (PR #1260)
- `task=split-1093b agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=2 gates-first-pass=n` (PR #1261)

## 2026-12-22 — Restrict CI_RUNNER to same-repo PRs/dispatch (#1255; base `23f589500`)

- **Scope:** Split PR-A `#1255` from draft `#1093` (`fix/1093a-ci-runner-guard`, sensitive, items `#1`, `#30`; 2 files, `+107/-14`): replaces raw `vars.CI_RUNNER` fallback across all 8 jobs in `.github/workflows/checks.yml` with a non-fork `pull_request`/`workflow_dispatch` allowlist; hardens `tests/test_ci_scope.py` with full-document YAML parse, trigger allowlist, strict `runs-on` exact match, and recursive case-insensitive `ci_runner` sweep. Reconciled onto `origin/main` `23f589500` via merge commit (prior head `e411424ee`).
- **Reviews & Named Gaps:** `mx-precise` **PASS** (`0H/0M/1L/1I`) & `mx-adversary` **REOPEN** (`1M` substring filter) on `41f9acd06`; `mx-adversary` scoped re-review **PASS** (`0H/0M/1L/3I`, 57/58 reconstructed mutants killed) on Fix Round 1 `e411424ee`. Named gaps (owner-approved): D539 Claude seat, `pr_combined_check.py` waived (HTTP 402), `fast-tests.yml` waived (`51123392766` hit 3 unrelated pre-existing failures + 2 cancellations; per `docs/rulings/2026-12-15-no-fast-test-gate.md`), residual fork-edit workflow trust boundary.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `e411424ee` (`51108693065` att 2); reconciled merge head awaits `checks.yml` 14/14.
- `task=split-1093a agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=1 gates-first-pass=n` (PR #1255)

## 2026-12-22 — Compaction-only timeout settles unknown and holds budget (#1254; base `e25b3dd64`, D1562)

- **Scope:** Split PR-D `#1254` from draft `#1093` (`fix/1093d-compaction-timeout-hold`, sensitive, item `#8`; 2 files, `+27/-2`): `copilot_adapter.py:1625-1626` returns `None` when `not by_index` so a timed-out call reporting only compaction usage settles as unknown and keeps its budget hold; adds causal test in `tests/model/test_copilot_adapter.py`. Reconciled onto `origin/main` `1d98cb0d0` via merge commit (prior head `b12174d0d`).
- **Reviews & Named Gaps:** `mx-precise` (`0H/0M/0L/3I`) & `mx-adversary` (`0H/0M` in-diff; pre-existing out-of-diff Medium at `copilot_adapter.py:1564-1571` noted) **PASS** on `b12174d0d`. Named gaps (owner-approved): D539 Claude pre-merge seat, `pr_combined_check.py` waived (HTTP 402), `fast-tests.yml` waived (`51123386734` cancelled at 30m runner timeout; per `docs/rulings/2026-12-15-no-fast-test-gate.md`), `D1562` confirmed by owner (no standalone ruling file).
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `b12174d0d` (`51107858263`); reconciled merge head awaits `checks.yml` 14/14.
- `task=split-1093d agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=0 gates-first-pass=y` (PR #1254)

## 2026-12-22 — Bump `pypdf` `6.21.4` -> `7.2.0` for CVE-2026-150312 (PR pending; base `1d98cb0d0`)

- **Scope:** Standalone security PR (`fix/bump-pypdf-7-2-0`): bumps `pypdf` `6.21.4` -> `7.2.0` in `pyproject.toml`, `uv.lock` (only `pypdf` changed; 0 new transitive packages; wheel `upload-time` `2026-11-26T15:38:52.262Z`, 26 days old < 30 days), `apps/issuer-library/packaging/runtime.py`, and `tests/test_final_audit_tools.py`, plus `docs/rulings/2026-12-22-pypdf-7-2-0.md`. Verified all `pypdf` symbol usages across `src/`, `react_frontend/`, `tools/`, and `tests/` for 7.x compatibility.
- **Reviews & Named Gaps:** Local `pytest`/`ruff`/`mypy`/`quality_gate.py` skipped per `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`; `checks.yml` (including `security` / `pip-audit`) pending PR open.
- **Fidelity:** `uv lock --upgrade-package pypdf`, `git diff --check`, and `ast.parse` on changed Python files exited 0; live CI checks pending PR open.
- `task=bump-pypdf-720 agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=0 gates-first-pass=n/a` (PR pending)

## 2026-12-22 — Unreadable invite expiry, locked invite dialog, optional copilot_models (#1258; base `a4013a2f1`)

- **Scope:** Split PR-H `#1258` from draft `#1093` (`fix/1093h-ui-invite-admin`, items `#31`, `#32`, plus unlisted `AdminConsole.tsx` `copilot_models: undefined` fix; 4 files, `+203/-20` prior to Prettier ternary fix `e7f578211`): preserves `dc2f2c089`'s `export function readDirectory`, renders unreadable invite expiry raw (or `"Invited · Invite expiry unavailable"` as a single string inside `<Badge>`), sets `isDismissable={false}` and `isKeyboardDismissDisabled` on `InviteCode` `ModalOverlay`, and accepts omitted `copilot_models` as `{}` while still rejecting `null`.
- **Reviews & Named Gaps:** `mx-precise` on `0f418ca49` REOPEN (`1M` flex-item `Badge` split dropping space after `·`, `1L` tick-0 `waitFor`); Fix Round 1 `84600b374` `mx-precise` scoped re-review **PASS** (`0H/0M`); Prettier format fix `e7f578211` (`eslint` passed, unwrapped non-JSX ternary). Named gaps (owner-approved): D539 Claude pre-merge seat, `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), local Chrome/Impeccable waived in favor of CI web tests + 4 Chrome proof shards per `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`.
- **Fidelity:** `checks.yml` 14/14 PASS on `e7f578211` (`51115540468`); updated head with `VERIFICATION.md` awaits `checks.yml` 14/14.
- `task=split-1093h agent=mx-feature route=gemini/flash/default/unmetered fix-rounds=1 gates-first-pass=n` (PR #1258; `mx-feature` R1 fixed Badge flex split; Prettier fix `e7f578211` by `mx-scaffold`; UI-only, no `fast-tests.yml` needed)

## 2026-12-22 — PDF chip verification & hashed source registers (#1240; base `70e558d5c`, D-PDF-04, D-PDF-S1-POST-R2)

- **Scope:** `S1b` `#1240` (`fix/pdf-chips-source-register`, sensitive, 799 lines prior vs `#1239`): verifies pinned PDF `source-text/` extracts against `workflow.json` (`source_text_pins` + raw PDF SHA-256) and completion seals in `credit_os_chips.py`, parses multi-column/2-column hashed Source registers and `## Sources` fallback with conflict/shadowing gap detection, adds frozen answer key `tests/test_pdf_source_text_and_driver.py` (blob `e6997edaf`) and `tests/test_pdf_chips_hardening.py`. Retargeted to `main` after `#1239` merged and reconciled with `origin/main` `70e558d5c` via merge commit (prior head `b8c5af8f5`).
- **Reviews & Named Gaps:** Run `pdf-cli-pathways-fixes-2026-12-21-c569d0e7-r2` (`D-PDF-04`, Gemini + Codex only); split re-reviews `s1b-split-rerev-a1` (Astra high, `0H/0M`) & `s1b-split-rerev-b1-native` (Neon `mx-architect`, `0H/0M/0L/1I`) PASS on `9951cc393`; `s4-air-canada-5pdf-retest-proof` passed. Named gaps (owner-approved): D539 Claude pre-merge seat (`D-PDF-04`), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `b8c5af8f5` (`50838545663`); reconciled merge head awaits `checks.yml` 14/14.
- `task=pdf-s1b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=8 gates-first-pass=n` (PR #1240; shared S1 history `s1-fix1..4` + `s1-prfix-a1..a4` across prior runs plus `s1b-tests-a1`, >2 rounds approved under `D-PDF-OWNER-OPT-A` and PR manager approval)

## 2026-12-22 — PDF source-text staging & host driver (#1239; base `ea422bda4`, D-PDF-04, D-PDF-S1-POST-R2)

- **Scope:** `S1a` `#1239` (`fix/pdf-source-text-staging-driver`, 798 lines prior, base of S1 split): stages PDF `source-text/` extracts, pins OCR digests in `workflow.json`, bundles UTF-8 JSONL chunks for `tools/host_codex_driver.py`, and hardens Resume/driver handling (`tests/test_pdf_staging_and_driver_hardening.py`). Reconciled with `origin/main` `ea422bda4` via merge commit (prior head `6c8c3dd12`; 1-line import conflict in `cpos.py` resolved keeping `WorkflowError, _put, _put_inside`).
- **Reviews & Named Gaps:** Run `pdf-cli-pathways-fixes-2026-12-21-c569d0e7-r2` (`D-PDF-04`, Gemini + Codex only); split reviews `s1-split-rev-a1` (Astra high) & `s1-split-rev-b1-native` (Neon `mx-architect`) passed S1a `0fc24c5cd` (`0H/0M`; 1 test-only Medium was on S1b `#1240`); `s4-air-canada-5pdf-retest-proof` passed. Named gaps (owner-approved): D539 Claude pre-merge seat (`D-PDF-04`), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `6c8c3dd12` (`50838538552`); reconciled merge head awaits `checks.yml` 14/14.
- `task=pdf-s1a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=8 gates-first-pass=n` (PR #1239; shared S1 history `s1-fix1..4` + `s1-prfix-a1..a4` across prior runs plus `s1a-tests-a1`, >2 rounds approved under `D-PDF-OWNER-OPT-A` and PR manager approval)

## 2026-12-22 — Host-session signal authority sealing (#1235; base `307f3327b`, D-PDF-04)

- **Scope:** `S2` `#1235` (`fix/host-cp8-signal-authority`, sensitive, 796 lines prior): seals `<attempt>.signal_authority.json` before `<attempt>.request.json` across all host-session modules, adds confined atomic `_put_inside` in `workflow.py`, and verifies delivery seals twice inside the `SignalAuthorityRevoked` 6-tree cleanup boundary (`tests/test_host_cp8_signal_authority*.py`). Reconciled with `origin/main` `307f3327b` via merge commit (prior head `d8468f30b`).
- **Reviews & Named Gaps:** Run `pdf-cli-pathways-fixes-2026-12-21-b928f6aa` (`D-PDF-04`, Gemini + Codex only); task reviews (`s2-rerev3-a1`, `s2-rerev3-b1-native`), `confidence-review` & `rewrite-tournament` (incumbent holds), Combined Pass 1 (`s2-pr-rerev3-a1`, Astra high, `0H/0M/0L`) & Pass 2 (`s2-pr-rerev3-b1-native`, Neon `mx-architect`, `0H/0M/1L`) PASS; `s4-air-canada-5pdf-retest-proof` passed (run `c569d0e7-r2`). Named gaps (owner-approved): D539 Claude pre-merge seat (`D-PDF-04`), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `d8468f30b`; reconciled merge head awaits `checks.yml` 14/14.
- `task=pdf-s2 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=5 gates-first-pass=n` (PR #1235; `s2-fix1..3` + `s2-prfix-a1..a2` builder attempts in `dev.sqlite`, >2 rounds approved under `D-PDF-OWNER-OPT-A` and PR manager approval)

## 2026-12-22 — PDF/CLI forecast, snapshot & OCR citations (#1234; base `4d3a2a9e1`, D-PDF-01, D-PDF-02, D-PDF-04)

- **Scope:** `S3` `#1234` (`fix/forecast-snapshot-ocr-citations`, 798 lines prior): signed `tax_wc_pct_revenue` in `[-1, 1]` (`D-PDF-01`), paragraph-anchored `LAYER1_FORECAST_CHECK_PIN` (`D-PDF-02`, `docs/rulings/2026-12-21-layer1-forecast-acceptance.md`), PDF RV skip, paired register tags, and scoped OCR citations. Reconciled with `origin/main` `4d3a2a9e1` via merge commit (prior head `04c9fca11`).
- **Reviews & Named Gaps:** Run `pdf-cli-pathways-fixes-2026-12-21-b928f6aa` (`D-PDF-04`, Gemini + Codex only); Combined Pass 1 (`s3-pr-rerev3-a1`, Astra high, `0H/0M/2L`) & Pass 2 (`s3-pr-rerev3-b1-native`, Neon `mx-architect`, `0H/0M/0L`) PASS; `s4-air-canada-5pdf-retest-proof` passed (run `c569d0e7-r2`). Named gaps (owner-approved): D539 Claude pre-merge seat (`D-PDF-04`), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `04c9fca11`; reconciled merge head awaits `checks.yml` 14/14.
- `task=pdf-s3 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=6 gates-first-pass=n` (PR #1234; `s3-fix1..2` + `s3-prfix-a1..a4` builder attempts in `dev.sqlite`, >2 rounds approved under `D-PDF-OWNER-OPT-A` and PR manager approval)

## 2026-12-22 — Tavily-only web search Wave 1 (#1227; base `643263670`, D-TLS-DIFF-WAIVER, D-TLS-FIX3-APPROVED)

- **Scope:** `S1` `#1227` (`dev/tls-w1-s1`, sensitive + analyst-visible): Tavily-only host web search (`POST https://api.tavily.com/search`), complete Brave Search removal, `TAVILY_API_KEY`/`tvly-` redaction, `CREDIT_OS_TAVILY_SEARCH_DEPTH` default `"basic"`, `D-TLS-S1-NO-ECHO`, and updated Start Run / News UI disclosures (`docs/rulings/2026-12-21-tavily-only-web-search.md`). Reconciled with `origin/main` `643263670` via merge commit (prior head `238c626f8`).
- **Reviews & Named Gaps:** Run `tavily-launcher-signal-invites-w1` rev 1; dual-vendor task reviews (`s1-reva-a1`, `s1-revb-a2-native`), `mx-invariants` + `mx-adversary` (`s1-inv-a1-native`, `s1-adv-a1-native`), `mx-autonomous` RC plan, Fix Round 3 (`D-TLS-FIX3-APPROVED`), `confidence-review`, `rewrite-tournament` (incumbent holds), Combined Pass 1 & Pass 2 (`0H/0M` after Fix 3). Named gaps (owner-approved): D539 Claude pre-merge seat + built-in `/code-review`/`/security-review` (`dev_dispatch.py --client claude` refused), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `D-TLS-DIFF-WAIVER` (1,409 lines prior), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `238c626f8` (`50822767720`) + Impeccable audit of Chrome `proof:connected` screenshots; reconciled merge head awaits `checks.yml` 14/14.
- `task=tls-w1-s1 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n` (PR #1227; >2 rounds approved under `D-TLS-FIX3-APPROVED`)

## 2026-12-21 — Tavily, launcher & Signal invites Wave 1 (#1228; base `90687e702`, D-TLS-DIFF-WAIVER, D-TLS-FIX3-APPROVED)

- **Scope:** `S3` `#1228` (`dev/tls-w1-s3`, sensitive + analyst-visible): Signal schema v15 (`onboarding_mode`, `description`, visibility/onboarding triggers), 5 starter desk presets (`seed_starter_groups`), Reader self-join/leave (`POST /api/groups/{id}/join|/leave|/onboarding`, `POST /api/groups/seed-starter`), Settings › Groups opened to Readers, and live `/auth/accounts` member picker (`docs/rulings/2026-12-21-signal-onboarding-groups.md`). Reconciled with `origin/main` `90687e702` via merge commit (prior head `f85e18285`).
- **Reviews & Named Gaps:** Run `tavily-launcher-signal-invites-w1` rev 1; dual-vendor task reviews (`s3-reva-a1`, `s3-revb-a2-native`), `mx-invariants` + `mx-adversary` (`s3-inv-a1-native`, `s3-adv-a2-native`), `mx-autonomous` RC plan, Fix Round 3 (`D-TLS-FIX3-APPROVED`), `confidence-review`, `rewrite-tournament` (incumbent holds), Combined Pass 1 (`s3-pr-comb1-a2`, Astra high, 0H/0M/3L) & Pass 2 (`s3-pr-comb2-a2-native`, Neon `mx-architect`, 0H/0M/0L). Named gaps (owner-approved): D539 Claude pre-merge seat + built-in `/code-review`/`/security-review` (`dev_dispatch.py --client claude` refused), `pr_combined_check.py` waived (Codespace HTTP 402; `checks.yml` 14/14 used instead), `D-TLS-DIFF-WAIVER` (1,407 lines), `HOME` logins readable under `env -i`.
- **Fidelity:** Pre-reconciliation `checks.yml` 14/14 PASS on `f85e18285` (`50819519125`) + Impeccable audit of Chrome `proof:connected` screenshots; reconciled merge head awaits `checks.yml` 14/14.
- `task=tls-w1-s3 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=3 gates-first-pass=n` (PR #1228; >2 rounds approved under `D-TLS-FIX3-APPROVED`)

## 2026-12-21 — Cross-vendor Astra high (`/code-reviewer` + `/unslop`) & 35/35 hardening wave (`iq/all` `7fa0e10da`, base `origin/main` `c569d0e77`, cleanly mergeable onto `9655118b1`, D-IQ-12..D-IQ-15)

- **Scope:** Executed cross-vendor OpenAI Codex Astra high (`gpt-6.3-astra`, `reasoning=high`, read-only) `/code-reviewer` (6 domain shards covering all 178 merged IQ PRs) + `/unslop` visual/code polish (`#1221`, `4a2a2f548`), then under owner ruling `D-IQ-15 = Option 1` closed **all 9 High + 26 Medium (35/35)** Astra findings plus all blocking whole-branch findings across 12 file-disjoint PRs (`#1225`, `#1224`, `#1223`, `#1229`, `#1232`, `#1230`, `#1233`, `#1231`, `#1226`, `origin/main` `--merge` reconciliation `#1236` onto `c569d0e77`, `#1238`, `#1237`; 0 net new `# noqa`/`# nosec`/`# type: ignore`/`eslint-disable`). Draft PR `#978` (`iq/all` -> `main`) stays **OPEN / Draft / unmerged** pending explicit owner authorization (`D-IQ-12`), and the 15 frozen/VI-4 drift test files remain untouched (`D-IQ-13`).
- **Pre-Merge Cross-Vendor Audits (`4a2a2f548..7fa0e10da`):** Whole-branch `rewrite-tournament` (`mx-precise`: Incumbent holds on `drafts.py`, `mcp_client.py`, `install._install`/`ensure`, `private_warning._delimited_figures`, `iq_tools_s2._issuer_run_label`), `confidence-review` (`mx-autonomous`: CONFIRMED CLEAN `0H/0M` after `#1238`/`#1237`), whole-branch `adversarial-reviewer` (`mx-architect`: **PASS `0H/0M`**, closing `H-1`, `M-1`, `M-2`, `M-3`, `L-4`, `WB-2`, `WB-5`), and final cross-vendor Astra high sign-off (`gpt-6.3-astra`, read-only): **35/35 original findings CLOSED**, **0 new High**, **0 net new suppressions**, **all 5 prior whole-branch blockers (`CR4-01`, `CR5-01`, `N-01` for `4a2a2f548` v1→v2 upgrades, `N-02`, `N-03`/`N-06`) CLOSED**, with **1 scoped Medium (`N-07`)** flagged for owner disposition (stores initialized specifically on unreleased 81-minute intermediate `iq/all` commits `abefc2cea`/`09b2ce2c2`, never merged to `main` or run locally under `D-IQ-02`, are refused with `not_this_build`).
- **Combined Candidate Cloud CI & Visual Impeccable / WCAG AA (`7fa0e10da`, Draft PR `#978`):** `checks.yml` (`50842820153`) **14/14 PASS** (quality gate `ruff`/`format`/`complexity`/`mypy`, `bandit`/`pip-audit`/`npm audit`, `gitleaks`, web static/Fallow/Prettier/ESLint/TS/build, web test shards 1–4 + coverage, connected Chrome proofs 1/4–4/4); `iq-proof.yml` (`50842820150`) **PASS** with 8 refreshed live Chrome PNGs (`1b-memory.png`, `order1-overview-p2-differs.png`, `1b-admin-no-mcp.png`, `2-7-slash-at-menus.png`, `2-7-evidence-draft.png`, `2-7-plan-view-first.png`, `2-7-private-warning.png`, `1a-1-chat.png`) visually verified for Impeccable layout, zero Markdown bleed, zero IQ spending `$`/`USD`, and WCAG AA contrast; `iq-tests.yml` (`50842820287` on `ubuntu-latest`) **3,505 passed, 23 failed, 1 skipped** (3,529 collected; all 5 new `test_iq_cr*.py` suites 46/46 PASS; **0 production failures** — all 23 failures are the exact `D-IQ-13` owner-deferred frozen/VI-4 drifts).
- **Ledger (Astra unslop + 35/35 hardening + whole-branch follow-ups; details in `.superpowers/sdd/iq-all/ledger.md`):**
  - `task=iq-astra-unslop agent=codex-exec route=codex/gpt-6.3-astra/high/default fix-rounds=0 gates-first-pass=y` (#1221) · `task=iq-cr-ci agent=mx-scaffold route=gemini/gemini-4-hydrogen/low/subscription fix-rounds=0 gates-first-pass=y` (#1225) · `task=iq-cr-5 agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=0 gates-first-pass=y` (#1224) · `task=iq-cr-6b agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=0 gates-first-pass=y` (#1223) · `task=iq-cr-2 agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1229) · `task=iq-cr-4 agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1232) · `task=iq-cr-1 agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1230) · `task=iq-cr-3b agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1233) · `task=iq-cr-3a agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1231) · `task=iq-cr-6a agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=1 gates-first-pass=n` (#1226) · `task=iq-reconcile-main-2 agent=mx-scaffold route=gemini/gemini-4-hydrogen/low/subscription fix-rounds=0 gates-first-pass=y` (#1236) · `task=iq-wb-core agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=2 gates-first-pass=n` (#1238) · `task=iq-wb-http-ci agent=mx-feature route=gemini/gemini-4-carbon/high/subscription fix-rounds=2 gates-first-pass=n` (#1237)
- **Not verified & Named Gaps:** Local heavy commands prohibited (`D-IQ-02`); Draft PR `#978` held unmerged off `main` (`D-IQ-12`); 23 frozen/VI-4 test drifts deferred (`D-IQ-13`); Astra `N-07` unreleased intermediate `abefc2cea`/`09b2ce2c2` store upgrade refusal awaits explicit owner disposal ruling; `mutmut` (`G-6`), real local `library.db` (`D-IQ-07`), Windows/NTFS file locking, and live paid Copilot SDK execution not run.

## 2026-12-21 — IQ Slices 0–5 completion, `origin/main` reconciliation & PR #978 pre-merge verification (`iq/all` `486404dad`, base `origin/main` `2d6224ebb`, D-IQ-01..D-IQ-11)

- **Scope:** Completed all remaining buildable IQ slices and pre-merge hardening on `iq/all` (`#1167`, `#1170`, `#1164`, `#1183`, `#1173`, `#1179`, `#1182`, `#1176`, `#1184`, `#1186`, `#1169`, `#1178`, `#1193`, `#1194`, `#1198`, `#1199`, Slice 2 Task `2-7` `#1195`–`#1197`/`#1200`–`#1204`/`#1206`, `origin/main` reconciliation `#1210` onto `2d6224ebb`, and pre-merge hardening `#1215`, `#1217`, `#1218`, `#1219`; full per-PR ledger in coordinator `.superpowers/sdd/iq-all/ledger.md`). Combined candidate PR `#978` (`iq/all` -> `main`) stays unmerged pending explicit owner authorization.
- **Fidelity, Cloud Chrome & Visual Impeccable / WCAG AA:** Live GitHub Actions Chrome `iq-proof.yml` passed all 10 IQ browser proof scripts on candidate `486404dad` (`50765301785`, plus earlier per-slice proofs: Slice 1a `50629940026`, Slice 1a+1b `50651795966`, Slice 2 `2-7f` `#1206` `50732440383`, and `#1215` `50743037588`). Real Chrome PNG captures visually inspected for Impeccable layout, zero Markdown bleed, zero IQ spending `$`/`USD`, and WCAG AA Light/Dark/Dim contrast across Order 1 (`2-5c`, 5 PNGs) and Task `2-7` (`2-7-command-menus.png`, `2-7-workflow-plan-viewfirst.png`, `2-7-chain-step-result.png`, `2-7-private-warning.png` including `#1215` singular copy update, and `2-7-1a1-plain-chat.png`).
- **Pre-Merge Audits & Hardening (all Gemini routes per `D-IQ-01`):** Ran `confidence-review` (`mx-autonomous`), `rewrite-tournament` (`mx-architect`: 7 keep / 1 rewrite catching `PM-1`), `/sweep refactoring discover changed-update` (`mx-precise`: catching `PM-5`/`PM-6`), and whole-branch `adversarial-reviewer` (`mx-architect`: initial `0H/3M` catching `PM-2`/`PM-3`/`PM-4`). Closed all 7 Medium findings (`PM-1`–`PM-7`), `L-4`, singular warning grammar, and both `runner.py` production defects (`#9`, `#13`) across `#1215`, `#1217`, `#1218`, and `#1219` (direct-task `Runner._client_for` restoring `hosted.use(me)` idle-retirement protection and tick-1 `_start` scheduling, eliminating 4 `IndexError` regressions). Scoped whole-branch `mx-architect` re-reviews on `a0d699d08` and `486404dad` returned **PASS (`0 High, 0 Medium`)**.
- **Combined Candidate Cloud CI (`486404dad` vs `origin/main` `2d6224ebb`):** `checks.yml` (`50765301835`) **14/14 PASS** (quality gate `ruff`/`format`/`complexity`/`mypy`, `bandit`/`pip-audit`/`npm audit`, `gitleaks`, web static + shards 1–4, connected Chrome proofs 1/4–4/4); `iq-proof.yml` (`50765301785`) **10/10 PASS**; `iq-tests.yml` (`50765301851` on `ubuntu-latest`) **3,447 passed, 23 failed, 1 skipped** (`test_iq_runner_end.py` 42/42, `test_iq_runner_hardening.py` 19/19, `test_iq_runner_held.py` 10/10, `test_iq_premerge_hardening.py` 7/7 all PASS; **0 production failures** — all 23 failures triaged as 22 frozen answer-key drifts + 1 `VI-4` 0-byte WAL check, left untouched pending owner disposition).
- **Ledger (Task `2-7` + reconciliation + pre-merge hardening; all `route=gemini/gemini-4-carbon/high/subscription`):**
  - `task=2-7a agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1195) · `task=2-7b agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1196) · `task=2-7b2 agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1197) · `task=2-7b2b agent=mx-feature fix-rounds=0 gates-first-pass=y` (#1200) · `task=2-7c1 agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1202) · `task=2-7c2 agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1203) · `task=2-7d agent=mx-feature fix-rounds=0 gates-first-pass=y` (#1201) · `task=2-7e agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1204) · `task=2-7f agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1206)
  - `task=iq-reconcile-main agent=mx-feature fix-rounds=0 gates-first-pass=n` (#1210) · `task=iq-premerge-frontend agent=mx-feature fix-rounds=0 gates-first-pass=y` (#1215) · `task=iq-premerge-runner agent=mx-feature fix-rounds=0 gates-first-pass=n` (#1218) · `task=iq-premerge-backend agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1217) · `task=iq-premerge-runner2 agent=mx-feature fix-rounds=1 gates-first-pass=n` (#1219)
- **Not verified & Named Gaps:** Local heavy commands prohibited (`D-IQ-02`, `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`); cross-vendor Slot A Codex/Astra/Claude seats (`D-IQ-01` Gemini-only fallback); mutation testing `mutmut` (`G-6`); real local `library.db` `S3C-13`/`L3` check (`D-IQ-07` waived); live paid Copilot SDK execution; owner-gated holdings (`OD-1..6/8/10`, D596 Key B `<RUN>`, `#990` LL-2 / `O-1`, `O-3`/`O-6`, chat v2 Option a `1b-9a-1b`/`1b-9b`/`1b-11a-2`/`1b-11b`, `PD-27-11` `"Matching topics"`, and 22 frozen answer-key drifts + `VI-4`).

## 2026-12-21 — Main re-check fixes (#1214, #1216, #1212, #1213; base `928f6aad6`, D-02, D-03)

- **Scope:** `S1a` `#1214` (`F6`, sensitive): replaces `os.replace in os.supports_dir_fd` with `os.rename in os.supports_dir_fd` plus `O_DIRECTORY`/`O_NOFOLLOW` guards in `src/deploy_vii/execution.py` so `Execution.create` enforces `dir_fd` TOCTOU/symlink protection on Linux/macOS, with causal regression and `_cleanup_created` tests in `tests/test_sweep_engine_execution.py`.
- **Reviews & Named Gaps:** Gemini-only execution (`D-02`, run `main-recheck-fixes-2026-12-21` rev 2); `mx-precise`, `mx-adversary`, `confidence-review` (`mx-autonomous`), and Gemini Combined Pass 2 (`mx-architect` + `adversarial-reviewer`) passed (`0 High / 0 Medium`); `rewrite-tournament` skipped (+6/-2 boolean expression). Named gaps (owner-disposed): Codex Slot A, Codex Combined Pass 1, Claude `/code-review`, Claude D539 seat, Claude `mx-adversary`/`/security-review`, standalone `/sweep`, native macOS/Windows & Edge runtimes, and `HOME` logins readable under `env -i`.
- **Fidelity:** GCP Linux (`credit-os2-ci-runner`) `26 passed` (`test_sweep_engine_execution.py` + `test_execution*.py`), `quality_gate.py` 0 findings, `lint-imports` 5/5 kept; GitHub Actions `checks.yml` 14/14 PASS on `b0702d8b1` (`50742655484` #2), re-verified on `928f6aad6` via `checks.yml` and cloud `tools/pr_combined_check.py`.
- `task=s1a-f6 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=0 gates-first-pass=y` (PR #1214)
- **`S1b` `#1216` (`F7`, sensitive):** disambiguates Linux `ENOTDIR` symlinks (`_is_symlink_at`), moves `fstat`/size checks before `fdopen`, propagates genuine `OSError`s in `library_index.py`, and redacts paths across 7 callers; GCP `316 passed`, `quality_gate.py` 0, `lint-imports` 5/5, `checks.yml` 14/14 PASS on `196953f3c` (`50747763376` #1), Gemini `mx-precise`/`mx-adversary` re-audit/`confidence-review`+`rewrite-tournament`/Combined Pass 2 re-review `PASS` (`D-02` gaps & parked `M3` `test_credit_os_catalogue.py:315` in `end-batch.md`).
- `task=s1b-f7 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=2 gates-first-pass=n` (PR #1216)
- **`S2` `#1212` (`F8`, analyst-visible):** replaces case-insensitive `"[a-z]"` in `_NOT_AFTER` (`react_frontend/signal_companions.py`) with fixed-width lookbehinds preserving dot-chained initials and lowercase `p.`/`v.`/`c.` while letting standalone single-letter words end unclosed `(Source: ...` spans, with 13 regression cases (`tests/test_sweep_signal_clean_nested_parens.py`); GCP `39 passed`, `quality_gate.py` 0, `lint-imports` 5/5, `checks.yml` 14/14 PASS on `cec37553f` (`50743734239` #2) + Impeccable visual PNG audit of CI Chrome `S16a`/`S16b` artifacts, Gemini `mx-precise` re-review/`confidence-review`/Combined Pass 2 `PASS` (`rewrite-tournament` skipped: +3/-2 regex; `D-02` gaps & sibling `cp3d.py:840` in `end-batch.md`).
- `task=s2-f8 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=1 gates-first-pass=y` (PR #1212)
- **`S3` `#1213` (`F3` + `F10`, tests-only):** reuses `short_root` in 5 long-`tmp_path` test suites and relaxes `O_BINARY` flag assertion across 6 test files; GCP `158 passed` under 96-char simulated `TMPDIR`, `quality_gate.py` 0, `checks.yml` 14/14 PASS on `5abdba456` (`50742270080` #1), Gemini `mx-precise`/`confidence-review`/Combined Pass 2 `PASS` (`rewrite-tournament` skipped: tests-only; `D-02` gaps & `conftest.py:105-115` in `end-batch.md`). Prior landed merges in this batch: `#1214` (`c569d0e77`, `50811066416`, `pr_combined_check` 59 passed), `#1216` (`9655118b1`, `50819865349`, `pr_combined_check` 349 passed), and `#1212` (`50cb15522`, `50837277252` #2, `pr_combined_check` 81 passed).
- `task=s3-f3-f10 agent=mx-scaffold route=gemini/gemini-4-hydrogen/low/standard fix-rounds=0 gates-first-pass=y` (PR #1213)

## 2026-12-21 — Coverage › Screener design-grill (#1207, #1208, #1209, #1211; base `2d6224ebb`, D-CS-01, D-CS-02)

- **Scope:** four sequential PRs implementing `2026-12-21-coverage-screener` (`F-1`–`F-3`, `docs/rulings/2026-12-21-coverage-screener-design-grill.md`, zero Python backend changes, zero new dependencies): `S0` `#1207` (merged `29a5635b2`: ruling, Rev 2 spec/plan, `DESIGN.md` taste rules 3/4/31/32/35, hypothesis log, `AGENTS.md` exception 6), `S1a` `#1208` (merged `32108622a`: `ChartsCompareLens`-matched sliding-underline preset tabs, `tabs.tsx` horizontal `outline-offset-2`, `sameSort` stability, single-line `Composite rating` + latest stated agency date + portalled tooltip without `runAsOf` substitution, Sparklines removal, 5-row `design-grill-proof-s5.mjs`), `S1b-1` `#1209` (merged `87c4d9ccf`: pure `screenerHeatmap.ts` `Off`/`Relative`, quiet 32 px `Heatmap ▾` radio popover, Pastel Shading removal, `DIV_SW` token fix), and `S1b-2` `#1211` (merged `393bb228d`: `Collective` mode, lazy 410-safe `ALL_COVERAGE` cache, monotonic `revisionEpoch` + synchronous `useResource.retry()` abort, 35-column `screenerHeatmap.answerKey.test.ts`, deterministic out-of-order `AK-CS5` race tests).
- **Reviews & Named Gaps:** owner-approved Option 1 Gemini-only subscription (`dev.sqlite` run `coverage-screener-2026-12-21`, 31/31 attempts settled); `mx-advisor` plan critique, per-slice `mx-precise` + `mx-invariants` (plus `mx-autonomous` root-cause round on `S1b-2`), `confidence-review`, `rewrite-tournament` (Incumbent holds), `/sweep refactoring discover changed-update`, Gemini Combined Pass 2 (`mx-architect`), `/code-reviewer`, and scoped `mx-feature` merge re-reviews on `#1208`/`#1209`/`#1211` all passed (0 High / 0 Medium). Named gaps (owner-disposed): Claude `/code-review`, Codex Combined Pass 1, Claude D539 seat, `tools/pr_combined_check.py` (Codespaces HTTP 402; waived on green CI), Codespace-only `test:file:gates` & standalone `check-render.cjs`, pre-existing unrelated `tests/test_react_sources.py:470` in `fast-tests.yml` (`50722791377`), and `HOME` logins readable under `env -i`.
- **Fidelity:** GitHub Actions `checks.yml` 14/14 PASS on every landed PR (`#1207` `50722793369`, `#1208` `50725388793` + updated `7fdae1bce`, `#1209` `50741177112` + updated `93f333282`, `#1211` `50750112728` + updated `da8f6e9dd`), Chrome + Edge `checks.yml` GREEN on `S1a` (`50725381587`, 16/16), `S1b-1` (`50741170118`, 18/18), and `S1b-2` (`50750106219`, 18/18), visual PNG audits (`/unslop` + `/impeccable`) across Light/Dim/Dark × 1024/1280/1440 px, and live Chrome verification on built `web/dist` (0 console errors).
- `task=s0-docs agent=mx-architect route=gemini/gemini-4-neon/high/standard fix-rounds=0 gates-first-pass=y` (PR #1207)
- `task=s1a-t0 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=0 gates-first-pass=y` (PR #1208)
- `task=s1a-t1 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=1 gates-first-pass=y` (PR #1208)
- `task=s1b1-t0 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=0 gates-first-pass=y` (PR #1209)
- `task=s1b1-t1 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=1 gates-first-pass=n` (PR #1209)
- `task=s1b2-t0 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=0 gates-first-pass=y` (PR #1211)
- `task=s1b2-t1 agent=mx-feature route=gemini/gemini-4-carbon/medium/standard fix-rounds=2 gates-first-pass=n` (PR #1211)

## 2026-12-20 — React Best Practices audit Waves 1–3 (#1187, #1188, #1192, #1189, #1190, #1191, #1185; base `6425b1d98`, D-05, D-08, D-09)

- **Scope:** seven disjoint `web/`-only PRs on base `6425b1d98`: Wave 2-1 `#1187` (merged `d2abab17a`: pure `eventRecords.ts` extraction, Geist font preloads), Wave 2-2 `#1188` (merged `d45c4409d`: pure `calendarData.ts` extraction; D-09 line-9 `vi.mock` path update only in `overviewFixes.answerKey.test.tsx`), Wave 2-3 `#1192` (merged `abac78282`: lazy `NotificationsPanel` + error boundary), Wave 1A `#1189` (merged `381e5b9ae`: `GapPattern` cycle break, nav-shell memoization, `AccountControl` `AbortController`, passive scroll listeners), Wave 1B `#1190` (merged `3879096f3`: SEC public-filings `AbortSignal` + concurrency fencing), and this integration PR combining Wave 1C `#1191` (`78f0702c4`: hoisted `SignalLibraryProvider`, stable `CopyToast`, hardened `ConnectedLoadBoundary`, `uniqueKey.ts`) and Wave 3 `#1185` (`31083e745`: deferred search/filter memoization, memoized contexts, GPU spinner wrappers, React 19 `ref`, `parts.tsx` `lastWidth` guard).
- **Reviews & Named Gaps:** owner-mandated Gemini-only execution (`D-05`, `D-08`, `D-09`); `mx-advisor` plan critiques, same-vendor Gemini `mx-precise` (plus `mx-invariants` on `#1190`), `confidence-review` + `rewrite-tournament` (`mx-autonomous`), static sweep, and Gemini Combined Pass 2 (`mx-architect`; plus Gemini `security-review` on Wave 1) passed; scoped `mx-precise` merge re-reviews passed on each sequential update. Named gaps (owner-disposed): Claude `/code-review`, Codex Combined Pass 1, Claude D539 seat, Claude `mx-adversary`/`/security-review` (sensitive `#1190`, borderline `#1189`/`#1191`), `tools/pr_combined_check.py` (waived for `web/`-only diffs on green CI), Edge proofs, `pytest -m browser`, live interactive Impeccable overlay, bell-click (`#1192`), live SEC abort interleavings (`#1190`), and `HOME` logins readable under `env -i`.
- **Fidelity:** GitHub Actions `checks.yml` 14/14 PASS on every landed PR (`50634454772` att 2, `50666163667`, `50670174861`, `50690963896` att 2 after transient `connected-proof.mjs:2215` CDP navigation race, `50697941808`, plus this integration PR) and visual PNG audits of retained CI artifacts.
- `task=wave2-2a-part1 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=n/a` (PR #1187)
- `task=wave2-2b agent=mx-scaffold route=gemini/gemini-4-hydrogen/low/flash fix-rounds=0 gates-first-pass=n/a` (PR #1187)
- `task=wave2-2a-part2 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=n/a` (PR #1188)
- `task=wave2-2c agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=2 gates-first-pass=n/a` (PR #1192)
- `task=wave1-s1 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=1 gates-first-pass=n/a` (PR #1189)
- `task=wave1-s3 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=n/a` (PR #1189)
- `task=wave1-s2 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=2 gates-first-pass=n` (PR #1190)
- `task=wave1-s4 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=1 gates-first-pass=n/a` (PR #1191)
- `task=wave3-3a agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=n/a` (PR #1185)
- `task=wave3-3b agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=1 gates-first-pass=n` (PR #1185)
- `task=wave3-3c agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=1 gates-first-pass=n` (PR #1185)

## 2026-12-20 — IQ Slice 2 Task 2-5c fidelity & Batches #1–#5 (`iq/all`, D-IQ-01/D-IQ-02)

- **Scope:** Merged verified IQ PRs across Batches #1–#5 (`#1107`, `#1108`, `#1114`, `#1115`, `#1117`, `#1119`, `#1121`, `#1122`, `#1129`, `#1132`, `#1138`, `#1139`, `#1143`, `#1145`, `#1146`, `#1147`, `#1148`, `#1149`, `#1150`, `#1151`, `#1152`, `#1153`, `#1154`, `#1155`, `#1156`, `#1157`, `#1158`, `#1159`, `#1160`, `#1161`, `#1162`, `#1163`, `#1166`) onto `iq/all` (`D-IQ-01` Gemini-only routes, `D-IQ-02` GitHub Actions CI only; Slot A Codex/Astra/Claude seat and `mutmut` G-6 are named gaps).
- **2-5c (`#1146`, heads `f32daefc5`/`f467602e7`) Fidelity & Impeccable:** Dual review PASS (`mx-precise` + `mx-adversary` `0H/0M`). Live cloud Chrome `iq-proof.yml` (`50614194229` on `f32daefc5`, plus re-run on `f467602e7` after `#1142` sync) passed `web/scripts/iq-proof-order1.mjs` (`15/15` checks). All 5 real Chrome PNG captures inspected (`order1-library-marks.png`, `order1-overview-p2-differs.png`, `order1-overview-s1-agrees.png`, `order1-overview-p1-none.png`, `order1-overview-reader.png`): Library `w-20` mark slot keeps `Total lev` column alignment invariant (`0px` shift), differs amber triangle / agrees plain text / no-mark / reader 0-button invariants hold, Impeccable visual critique PASS (zero Markdown bleed, zero IQ spending `$`/`USD`), WCAG AA contrast verified across Light/Dark/Dim (`text >= 14.25:1`, `border >= 3.80:1`, amber triangle `>= 4.57:1`).
- **Not verified:** Local pytest/vitest/Playwright (`D-IQ-02` prohibits heavy local runs), mutation testing (`G-6`), and cross-vendor Slot A reviews (`D-IQ-01`).

## 2026-12-19 — IQ slice 0 ledger (iq/all)

- task=iq-s0-3 agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=3 gates-first-pass=y
- task=iq-s0-4a agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=3 gates-first-pass=y
- task=iq-s0-4b agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=3 gates-first-pass=y
- task=iq-s0-4b-2 agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=2 gates-first-pass=y
- task=iq-int-s0-anchors agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=1 gates-first-pass=y
- Note: `iq-s0-3`, `iq-s0-4a` and `iq-s0-4b` exceed 2 fix rounds; the third round was approved under D1423, D1421 and by the owner.
- task=iq-s0-lows-web agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=2 gates-first-pass=n
- task=iq-s0-lows-proof agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=1 gates-first-pass=n
- task=iq-s0-lows-tools agent=mx-feature route=claude/sonnet-5.5/medium/standard fix-rounds=1 gates-first-pass=n
- Slice 0 pre-merge review (mx-architect, Claude seat): FAIL (M1 Admin list missing "figures not checked", M2 answer-key edits, M3 refused writes offered Save), then PASS on the end-batch heads (#1098, #1099, #1100). Owner D1578: keep the three element-lookup answer-key edits under D1422; the pinned-issuers key counts the context read exactly once per mount (D1579 test-only cache reset, D1580). Codex slot A, combined passes and `/code-review` have no route in the cloud session (named gap).

## 2026-12-19 — Frontend accessibility Mediums M1–M9 (#1096, base `63cb07eb2`, D1567–D1576, D1586)

- **Scope:** the nine Medium findings of the 2026-12-19 frontend audit (ui-ux-pro-max rules, DESIGN.md wins): gap cells keep the dash and add a screen-reader reason (M1); sign-in fields marked invalid and tied to the alert only for field problems (M2); Market file and RV history status regions always mounted (M3, M4); compact activity feed in a log region (M5); inline delete confirmation for watchlists and saved views, focus to Cancel (M6); Snapshot bridge legend and signed labels in Edit, Reader and print (M7); tornado better/worse words where a bar is green or red (M8); Unread as text beside the dot (M9). Visible change outside the rows: empty handoff-table cells and blank module-record cards now draw `–` (MissingMark, DESIGN.md:28) where they drew `—` (`ReportContent.tsx:530`, `ModuleRecords.tsx:175`).
- **Answer keys:** 14 `*.a11yMediums.answerKey.test.tsx` files committed first (bcb69028f, 786cb90ec) and red on CI for missing behaviour; all pass at the merge head. The M8 panel-wide count was a key defect (textContent joins elements), fixed in the key by root cause K-rootcause-01.
- **Reviews:** per-task Opus `mx-precise` (same-vendor under D637; Codex and Gemini out of usage, D1570); slot A and combined passes are named gaps. Rulings R-A1–R-A4 (existing-test query changes; sr-only reasons). Pre-merge review, Neon slot B, combined passes, confidence-review, tournament, sweep, browser proof and Impeccable critique not run: owner "merge when green" (D1586).
- **Open Medium (owner D1587, merged as is):** after a failed Confirm delete, focus does not return to Delete in Chrome: the focus guard in `CollectionParts.tsx:64-65` cannot tell React Aria FocusScope's containment move from the user's own (B re-review, d3e4b69ce/5caf9aca3). Cancel-while-busy is affected the same way. jsdom cannot show it.
- **Fidelity:** CI web tests, static checks and the four connected browser proofs at the merge head; no rendered check of the bridge labels, tornado words, confirm row or empty-card spacing.
- task=a11y-K-answer-keys agent=mx-scaffold route=claude/sonnet/low/default fix-rounds=2 gates-first-pass=n (round 2 root cause K-rootcause-01, key defect)
- task=a11y-A-markup agent=mx-scaffold route=claude/sonnet/low/default fix-rounds=2 gates-first-pass=n
- task=a11y-B-delete-confirm agent=mx-feature route=claude/sonnet/medium/default fix-rounds=2 gates-first-pass=n (round 2 root cause B-rootcause-01, focus effect)
- task=a11y-C-snapshot-charts agent=mx-feature route=claude/sonnet/medium/default fix-rounds=0 gates-first-pass=n (only the M8 key defect failed)
## 2026-12-18/19 — Main CI fixes: #1007, #994, #1019, #1090, #1092 (owner merges)

- **Scope:** fast-tests runner variable (#1007, `a4a045c13`); `check_origin` fails closed when an account store has no sign-in routes, plus the market-match test helper (#994, `63cb07eb2`); seven failing `main` checks plus the retired-name helper (#1019, `893c5ffaf`). Checks judged on GitHub-hosted runners only; the GCP runners lack `sudo` for browser dependencies (D1536).
- **Known gap at merge:** the front-page proof's "1920x1080 sign-in frames" check failed on hosted runners (software WebGL, about 300 ms a frame); D1555 rules it is judged only on a hardware renderer (#1090).
- **Not verified:** the Python fast tests for #1019's fixes 7 and 8 (not in `checks`); review of the conflict resolutions in #994's two `main` merges, beyond targeted tests and the gate.
- `task=ci-fast-tests-runner agent=mx-scaffold route=claude/claude-sonnet-5-5/low/- fix-rounds=0 gates-first-pass=n/a` (#1007)
- `task=auth-routes-test-helpers agent=mx-feature route=claude/claude-sonnet-5-5/medium/subscription fix-rounds=1 gates-first-pass=n` (#994; mostly superseded by `6f3959933`)
- `task=check-origin-fail-closed agent=mx-feature route=claude/claude-sonnet-5-5/medium/subscription fix-rounds=2 gates-first-pass=n` (#994)
- `task=mcg-1-3 agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=y` (#1019)
- `task=mcg-4 agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=1 gates-first-pass=y` (#1019)
- `task=mcg-proof agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=y` (#1019)
- `task=mcg-msal agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=n/a` (#1019)
- `task=mcg-retired agent=mx-scaffold route=claude/claude-sonnet-5-5/low/native fix-rounds=0 gates-first-pass=n/a` (#1019)
- `task=front-frames-d1555 agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=0 gates-first-pass=y` (#1090, squash `bb8376bad`; D1555: the 17/34 ms frame budget is judged only on a hardware WebGL renderer, software samples recorded unjudged with the renderer named; after it no automated job judges the budget, since hosted runners render in SwiftShader and no workflow runs `--mode frames` on the L4)
- `task=RAILFOCUS-Q025-FLAKE agent=mx-feature route=claude/claude-sonnet-5-5/medium/default fix-rounds=0 gates-first-pass=n/a` (#1092, merged `25c9aeab8`; D1565: the rail link's click handler records the tile, so listener timing no longer matters)

## 2026-12-18 — Sweep 3 combined (#1086, base `285fe93d3`, D1453, D1542, D1543, D1549, D1551)

- **Scope:** nine Sonnet cloud area sweeps (engine, analytical, backend, signal, reports, webapp, harness-ops, tests, docs) combined by merge commits into one PR by owner instruction; over the 800-line ceiling. Backend's own fixes landed earlier as #1061 and #1076. Remaining work (analytical Q-006 root-cause fix, webapp pre-merge Lows) is stacked on `claude/sweep-3-stack` (D1551); ANALYTICAL-Q-006-r2 (`faaf60f7`) is reverted here and fails closed until then.
- **Reviews:** per-task Claude reviews in each area (same-vendor under D637; Codex and Gemini out of usage, D1474/D1484). Pre-merge review split into five sections (owner): engine PASS, web PASS, analytical/signal/tooling Mediums fixed and re-reviewed by Opus (signal PASS; analytical Medium on the r2 fix reverted here, root-cause fix PASS on the stack). `/code-review`: one wrong-figure message fixed (`calc_checks`), two pre-existing Lows parked. `/security-review`: no High or Medium. Codex and Gemini combined passes: named gap (no route).
- **Hosted:** Python gate, bandit/pip-audit/npm audit and gitleaks pass; fast tests on the GCP runners (D1487) log `test_coverage_perf_budget` at 113–119 ms under runner load (passes 5/5 at 84 ms median idle; D1542 logs it). Browser proofs: S15 Evidence › Record motion intermittent (6/6 pass on main, area heads and `e3451756`); `front-proof` 1920×1080 sign-in frame timing fails under runner load; the motion-proof S7a drawer print test passed on rerun.
- **Owner rulings recorded:** D1539, D1540 (D1541); D1545, D1546 (analytical rounds); D1547 (ENGINE-Q-003 three rounds); D1552 (ANALYTICAL-SECFIX-R1 four rounds, accepted).
- task=ENGINE-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ENGINE-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ENGINE-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=3 gates-first-pass=n (owner D1547: three rounds, each a new narrower symlink-race finding)
- task=ENGINE-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ENGINE-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=2 gates-first-pass=y
- task=ENGINE-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=2 gates-first-pass=y
- task=ENGINE-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ENGINE-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-R-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-R-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ENGINE-P-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- Fidelity (engine): Q-005 waterfall SVG byte-identical without a gap (sha256 pin); gap case Playwright screenshot viewed at 6dbf2555. Q-010/Q-011 report_view summaries headless-Chrome screenshots at be2ead50/3985161a; round 2-3 `_clip` changes unit tests only. No Impeccable (absent in cloud).
- task=ANALYTICAL-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=ANALYTICAL-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=ANALYTICAL-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=ANALYTICAL-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-017 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-018 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-019 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-020 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-021 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-022 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-023 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-024 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-025 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-026 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-027 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-028 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-029 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-030 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-031 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-032 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-033 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-034 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-035 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-036 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-037 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-039 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-Q-040 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-042 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-043 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-Q-044 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-045 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-046 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-047 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-048 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-049 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-050 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-051 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-052 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-053 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=ANALYTICAL-Q-054 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-055 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-056 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-057 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-058 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-Q-059 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-SECFIX-R1 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=4 gates-first-pass=n
- task=ANALYTICAL-PM-M1 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=ANALYTICAL-PM-L2 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-PM-L3 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-PM-L4 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-PM-D1546 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=ANALYTICAL-PM-CR1 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=SIGNAL-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=SIGNAL-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=2 gates-first-pass=n
- task=SIGNAL-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=SIGNAL-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=SIGNAL-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=SIGNAL-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=SIGNAL-Q-017 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-018 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-019 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=SIGNAL-Q-020 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=SIGNAL-Q-021 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=SIGNAL-Q-022 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=SIGNAL-Q-023 agent=mx-scaffold route=claude-cloud/sonnet/low/default fix-rounds=0 gates-first-pass=y
- task=SIGNAL-Q-024 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=SIGNAL-P-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=SIGNAL-P-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- Fidelity (Signal UI, web/src/pages/signal/ only: feed multi-term search, AI-off briefing note, settings comma round-trip, live write-timeout re-read, ThreadPanel reply draft, AI spend display without prices): proof:connected Chromium at 89cefead 23 passed, 8 failed (same 8 on base d40a32dc); vitest per changed component; Impeccable unavailable, manual DESIGN.md critique no High/Medium; not re-run at 042ded2c (no UI change).
- task=REPORTS-Q-001 agent=unknown route=claude-cloud/unknown/unknown/default fix-rounds=1 gates-first-pass=n
- task=REPORTS-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=REPORTS-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=REPORTS-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-017 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-018 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-019 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-020 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=REPORTS-Q-021 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=REPORTS-Q-022 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-023 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=REPORTS-Q-026 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- Fidelity (reports): Overview Downside/stress, Forecast liquidity and cash, Evidence search/links/retry, Records, downloads, Calendar, News, lead tiles — jsdom text and markup against independent per-finding examples, plus proof:connected on the synthetic fixture (29/31; the 2 failures also fail on base). No real-browser or Impeccable check of the changed edge states.
- task=WEBAPP-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=WEBAPP-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=WEBAPP-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-X-SIGNAL-BASE-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-X-BASE-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-X-REPORTS-Q-024 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=WEBAPP-X-REPORTS-Q-025 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=WEBAPP-TASKREVIEW-LOWS agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- Fidelity (webapp): proof:snapshot Chrome on Credit Snapshot (121 and 80 checks, no console/CSP errors); DESIGN.md critique of Evidence > Record, Start run custom picker, Run progress resume (Impeccable not installed); Playwright rail-focus check (Q-025); proof:connected 29/31 at head, 2 failures as on base d40a32dc; S15 6/6 pass on main, 0d0da66c, 4f351ea1 and e3451756 (CI failure intermittent).
- task=HARNESS-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-002 agent=mx-scaffold route=claude-cloud/sonnet/low/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-012 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-017 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-018 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-019 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-020 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-021 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-022 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-023 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-024 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-025 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-026 agent=mx-scaffold route=claude-cloud/sonnet/low/default fix-rounds=0 gates-first-pass=n
- task=HARNESS-Q-027 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-028 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=HARNESS-Q-029 agent=mx-scaffold route=claude-cloud/sonnet/low/default fix-rounds=0 gates-first-pass=n
- Fidelity (HARNESS-Q-027/Q-028, 0cb3a4a5): connected-proof.mjs checkScenarioTable expected headers include the CP-2A designation line (exact deepEqual kept); motion-proof-s9a.mjs issuer-link selector cell->rowheader (same link). Red->green in Chrome for Testing 158; test:scripts 17 and 509 passed. Not run in Edge or branded Chrome.
- task=TESTS-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- task=TESTS-Q-005 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-006 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-008 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-009 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-010 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-011 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-013 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=n
- task=TESTS-Q-014 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-015 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-016 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-017 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-018 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-020 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-022 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-023 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-024 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-025 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-Q-026 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-X-HARNESS-2 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=TESTS-R-001..007 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=TESTS-P agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n/a
- task=DOCS-Q-001 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=DOCS-Q-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- task=DOCS-Q-003 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=DOCS-Q-004 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=BACKEND-P-002 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=BACKEND-FIX1 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=1 gates-first-pass=y
- **Stack #1088** (merged `d1140f4c` on the owner's word, CI not awaited; D1551): ANALYTICAL-Q-006 root-cause fix (Opus re-review PASS) and webapp S4 Lows.
- task=ANALYTICAL-Q-006-R3-RC agent=mx-autonomous route=claude-cloud/opus/high/default fix-rounds=0 gates-first-pass=n/a
- task=ANALYTICAL-Q-006-R3 agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=n
- task=ANALYTICAL-Q-006-R3-B105 agent=mx-scaffold route=claude-cloud/sonnet/low/default fix-rounds=0 gates-first-pass=y
- task=WEBAPP-PREMERGE-S4-LOWS agent=mx-feature route=claude-cloud/sonnet/medium/default fix-rounds=0 gates-first-pass=y
- **Merges:** #1086 merged `52816cc9` at `28094fbd` on the owner's word with its CI skipped; at the earlier head `dcc18297` every failing job also failed on main (D1542).
- **Not verified:** the full suite (weekly run); Codex and Gemini review seats; Impeccable (not installed; DESIGN.md critiques instead); Edge and branded Chrome for several proof-script changes; the #1022 backend ledger lines (not returned); `market.due` with a future-dated check (end batch).
## 2026-12-18 — Main checks green on hosted runners (#1019, head `9c93809d2`, base `911851027`, D1497/D1503/D1506)

- **Scope:** test-only repairs of seven stale checks on `main` (class check reads `front-assets`; Review Edit count 6; E-RN-01 reports stub; D1020 key fixture runs are Delivered (D1503); proof expects U-15 designations and the U-14 screener row header (D1506); audit-time msal manifest). No production code.
- **Evidence:** on `0943fefa` (GitHub-hosted) web shards 1-2, static checks, ruff/mypy gate, gitleaks and audits passed. On `9c93809d` the `gcp-ci` runners failed browser installs (no passwordless sudo) and timed out web shard 1; not a code failure. Locally (Claude cloud) the three web files (35/35), `classes.test.mjs` (23/23) and the msal fixture test passed.
- task=mcg-1-3 agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=n/a
- task=mcg-4 agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=1 gates-first-pass=n/a
- task=mcg-msal agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=n/a
- task=mcg-proof agent=mx-feature route=claude/claude-sonnet-5-5/medium/native fix-rounds=0 gates-first-pass=n/a
## 2026-12-17 — AK-DG9 answer key fix (#887, merged `36697ca6e`, head `08d60c02b`, fix commits `c8f0382c0`, `7edf5c74f` on base `a2f974b92`)
- **Scope:** `react_frontend/__init__.py` `_form_template` no longer sends `run.reporting_currency` (it leaked "USD" through `/connected/context`, against the 2026-11-16 reporting-currency ruling and AK-DG9); `tests/test_react_frontend.py` mirrors it; `tests/test_no_ui_prices_answer_key.py` corrected under D1289 (valid analyst name; a reader resume expects 403 with no USD or spending-cap text). D1290: native `mx-scaffold` writers, no approved dev run existed.
- **Reviews:** `mx-precise` task review of `c8f0382c0` PASS, no findings. Not run before merge: a review of `7edf5c74f`, slot A, `/code-review`, combined passes 1 and 2, the pre-merge review.
- **Gates:** none completed on the head before merge (`checks` 49967097943 pending; fast tests 49951929823 failed at checkout, `not our ref`; 49947238884 cancelled in the queue). First evidence: fast tests 49972741190 on main `65e04873f` (pending).
- task=ak-dg9-1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=n/a
- task=ak-dg9-2 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=n/a
- Not verified: no run of `tests/test_no_ui_prices_answer_key.py` or `tests/test_react_frontend.py` has passed on any revision yet; no browser check (the front end already dropped the field in `intake.ts`).

## 2026-12-17 — IQ-only pull requests skip the web suite (#911, merged `65e04873f`, head `e2b821e6c`, base `f2946a91a`, D1332)
- **Scope:** `tools/ci_scope.py` prints `web=false` when every changed file is documentation, `src/deploy_workflow/iq/`, `tests/test_iq_*.py`, `tests/iq_*.py` or `.importlinter` (D1335). When an IQ path changes it parses the Python files under `src`, `apps`, `react_frontend` and `proof` (outside IQ) and, if any mentions IQ, IQ changes run everything; an unparseable file that mentions `iq` counts (logged). D1336: application digests hash IQ files but no skipped job tests them. `tests/test_ci_scope.py` holds the answer key.
- **Reviews:** task review slot A (Codex `gpt-6.2-sol` xhigh) FAIL, 2 Mediums; slot B (Opus, `mx-precise`) spec PASS, 1 Medium; fix round 1; scoped Opus re-review PASS (1 Low, fixed); `/code-review` 2 nits; combined pass 1 (Codex `gpt-6.3-astra` high, standard) 1 Medium, 1 Low; pre-merge Claude seat (`mx-architect`, Fable 5.2) PASS (Low L1 on `docs/QUALITY-GATE.md` parked in the end batch); fix round 2; scoped Astra re-review PASS. Combined pass 2: no route (Gemini credits out), named gap.
- **Gates:** none completed before merge (`checks` 49966373047 pending; fast tests 49966368972 cancelled in the queue). First evidence: fast tests 49972741190 on main `65e04873f` (pending).
- task=ci-scope-iq agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=2 gates-first-pass=n/a
- Not verified: `tests/test_ci_scope.py`, ruff, format, complexipy and mypy on the changed functions (no run on the head); a real IQ-only pull request's scope step showing `web=false`; no ledger run covered the dispatch (native subagents under D1332).

## 2026-12-17 — Merged-PR repairs, five slices (#955, head `52fc64ff2`, base `f42bc9a8c`, D1440)

- **Scope:** Slice 1 typed cost and source refusals and the run-page bond-price filter; Slice 2 overlaid trends mixed units and single observations; Slice 3 Library latest run, status and next event; Slice 4 Library cache keeps no source blobs; Slice 5 execution bound to the approved cap from `Prepared.plan`, explainer copy and the host ruling record. One PR by owner instruction (D1440), over the 800-line ceiling.
- **Reviews:** each slice's Codex-written answer key reviewed by Claude, then Claude task review pass (Slices 4 and 5 also `mx-adversary`; Slice 5 one fix). Combined diff: confidence-review and rewrite-tournament pass, sweep discovery 0 confirmed defects, `/code-review` (one false positive, three Lows parked), `/security-review` no findings, pre-merge Claude seat one Medium (Library search ignored the latest run) fixed and re-reviewed pass. Astra and Neon combined passes are not approved routes for this run.
- **Hosted (Claude cloud, Linux x86_64, offline, candidate `f2e4a467c`):** Library set 307 passed; cpos/custom set 1,473 passed with two `test_qa_s9c_ready.py` driver tests hanging on base too (fixed on main by #956); three `ak_dg9` activity-fallback cases fail on base too; three Slice 3 key failures (issuer name word boundary) fixed after. Red baselines: Slice 3, 4 and 5 keys fail on their key-only commits for the reported causes; the Slice 5 pathway regression fails at `fa1badf6f`. Slice 4 benchmark, 7 interleaved rounds: cold traced peak 16,388 to 14,425 KiB, latency and RSS within noise.
- task=mpr-s1 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- task=mpr-s2 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=n
- task=mpr-s3 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- task=mpr-s4 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=0 gates-first-pass=y
- task=mpr-s5 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- task=mpr-combined agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=n
- Not verified: hosted tests on head `52fc64ff2` (no fast-test run is required before merge); browser proof and Impeccable for Slices 1 to 3; the benchmark against sweep `a8da3ed30`; live or paid execution.

## 2026-12-17 — Integrated Unslop repairs (#967)

[Draft PR and landing checklist](https://github.com/EricMG13/credit-os2/pull/967). Audit baseline `3d4c38848166984b2a626ff20174f6fa535aec19`. Target `main` `f42bc9a8cc6306d6349a8eff665cd7c392c37a51`. Candidate `782cdc7e8` (tree same as `ed832921` plus one test-label line). All runs on the Google Cloud job `verify-b4-baseline-cpu`; results under `.superpowers/unslop-repairs-v1/INT-*` in the evidence folder.

- Each of the 12 slices was built against a frozen test-only answer key: the key failed on its base, passed after the repair, and the slice passed task review. Rulings U-35, U-37–U-41 cover older tests and key setup lines.
- Quality gate (Prettier, ESLint, types, Python quality) exited 0 on `d9e9373e`, `8e7f2823` and `ed832921`.
- Full web vitest on `d9e9373e` in 14 splits plus the 21 top-level files on `8e7f2823` (301 passed). The only failures are ones that also fail on `f42bc9a8`: `runLayout` ×4, `runReaderGate` ×3, `StartRun.basicAdvanced` ×1, `admin-settings` Reader ×1. C1-014 failed once under split load and passed alone. Python tests for the changed files passed (62, then 15 on `ed832921`).
- Real Chromium proofs pass: S1, S2, S3a, S3b, S4, S5a, S5b, S6, S6b, S7, S7a, S7b, S8a, S8c, S12a, S14, U12 Library names on `d1a608b4`; DG S3a-1a/1b/2, Start Run walkthrough, first start on `a2060abf`; Snapshot, front motion, purpose print (U-18-PURPOSE-A2) on `d9e9373e`; S3b, S13, S15 on `8e7f2823`; targeted front (186 checks), S16a, S16b, DG-S1, S5b on `ed832921`. On the head `744473184`, 25 of 26 browser proofs pass (S7b failed once under 26 parallel jobs and passed alone). S7a is flaky: it fails on `f42bc9a8` with the same assertion and passes on and off across every revision. S9a and QA S8b fail on `f42bc9a8` too (S8b: the cloud checkout has no `origin/main`). The full functional front proof exceeds its 525 s budget with no failed assertion.
- S16a/S16b regressed at `78e87085e` (compact Signal feed filters; exact bisect). Root cause: the removed react-aria tab panel had forced passive effects into the commit task, and the Signal rail grew with the feed. Fixed with `flushSync` on the filtered-listing commit and a viewport-bounded rail.
- Final Opus 5.5 xhigh CLI review of every slice on `8e7f2823`: approve, no High or Medium. In-diff Lows and two Impeccable items introduced by the PR were fixed on `ed832921`; the rest are in the end batch. Impeccable on rendered captures, compared with captures from `f42bc9a8`: none of the eight material items is introduced by #967.

- Ledger (this coordinator session, Claude writers):
  - task=U16-SCREENING agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=U16-17-NEWS-FORECAST agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=1 gates-first-pass=n
  - task=U14-COVERAGE-REST agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=U12-SHELL-RECOVERY agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=U12-LIBRARY-TAB agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=y
  - task=U21-SIGNAL-DASHBOARD agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=1 gates-first-pass=n
  - task=U21-SIGNAL-REST agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=1 gates-first-pass=n
  - task=U20-START-REST agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=INT-LINT-TYPES agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=S16-SIGNAL-MOTION agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=2 gates-first-pass=y
  - task=FINAL-LOWS agent=mx-feature route=claude/sonnet-5.5/medium/subscription fix-rounds=0 gates-first-pass=n
  - task=DG-S1-PROOF-LABELS agent=mx-scaffold route=claude/sonnet-5.5/low/subscription fix-rounds=0 gates-first-pass=y
**Not verified:** non-Claude final seat (owner D1446, D1449: Claude only); qualified historical HTML Model (U18-08, after merge on the work PC, D1450); U-40 conflicts and unkeyed rows U21-07, U21-10, U21-14, U21-16 (end batch, D1451); physical print; live or paid runs.

## 2026-12-17 — Credit Snapshot EBITDA bridge wording

- Edge 159 in Claude Code cloud failed the new Reader wording check on base `4f294f0bae380d2a50e6399293017ecfe8e0ee1e`, then passed it with the fix. The proof checks Reader, print media and `beforeprint` wording and preserves the exact reason in Sources. The focused Sources regression also failed on `377cab646` when the existing missing-bridge limitation appeared twice and the unrelated `unclassified` reason gained a row. It checks both Edit and Reader. The cloud session records the proof against reconciled base `3d4c38848166984b2a626ff20174f6fa535aec19`. [Cloud proof and captures](https://claude.ai/code/session_013FcaEHeyqC6Mi3gG7iTUjU)
- Not verified: browsers other than Edge, physical print output, or the full test suite.

## 2026-12-17 — Start Run draft preservation (#896)

- Start Run counts a carried-file exclusion as an input edit and uses the existing issuer-field comparison before a different-issuer reset. Cancelling preserves the draft in both reproduced cases. No draft or paid submission is created by the confirmation.
- The independent review and the scoped Chrome, Edge and test results are recorded in the [landing checklist](https://github.com/EricMG13/credit-os2/pull/896).
- **Not verified:** Live or paid issuer runs and the full weekly suite.

## 2026-12-17 — CP-5 handoff quality checks and parallel-run safeguards (#942)

- [Landing record](https://github.com/EricMG13/credit-os2/pull/942) binds the combined patch, independent reviews, cloud gates and browser artifacts to the tested target and candidate.
- Frozen probes cover late Signal revocation, ambiguous Copilot timeout accounting, hidden audit attribution and predecessor-staged resume. The browser fidelity scope is synthetic accepted output provenance, explicit checker-stop attribution and the legacy run-level stop in Chrome and Edge.
- Not verified: paid issuer execution or cleanup after the standalone process has exited on a second interrupt.

## 2026-12-17 — W3 front-page explainer (#793)

- The owner approved landing W3 through #793 under a 2,900-line cap and updating the AI chapter to say “Approve the run summary.” The Start Run ruling supplies the pathway, modules and Submit wording.
- Combined review passed on application tree `8d6e5475a96584c68c15a57e5cf81999a3649b8b` against base `d6066574`. The [landing checklist](https://github.com/EricMG13/credit-os2/pull/793) records the branded browser captures, timing comparison and affected gates.
- **Not verified:** The weekly full repository suite and browser configurations outside the scoped proof.
- W4 adds Tracing a figure, The parts, What you get, and narrow text. The [W4 landing record](https://github.com/EricMG13/credit-os2/pull/944) records Chrome and Edge browser coverage, the NVIDIA L4 comparison with main, and the scoped rendering review.
- B4 switches interactive sign-in to invite codes and personal passcodes. The [B4 landing record](https://github.com/EricMG13/credit-os2/pull/945) records migration, renewal, route and live browser checks on disposable account stores. The office rollout and physical Windows work-PC check remain separate.
- B5 adds the Admin Accounts screen for issuing invites and resets, changing profile types, and enabling or disabling an account. See the [B5 landing record](https://github.com/EricMG13/credit-os2/pull/946) for browser and scoped test coverage.
- On merged `main` `4f294f0bae380d2a50e6399293017ecfe8e0ee1e`, closing F passed 1,174 front checks per browser and 177 focused service tests. Chromium 151 and Edge 159 exercised real invites, sign-in, renewal, reset, disable, role changes and session recovery. Impeccable reviewed both sets of static captures and all 12 mock comparisons per browser. [Chromium front](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-5z9mb?project=586536784663) · [Edge front](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-rx6kt?project=586536784663) · [Chromium live](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-kdwzb?project=586536784663) · [Edge live](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-hrsbg?project=586536784663) · [Accounts](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-9bd82?project=586536784663) · [Service tests](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-kg4wq?project=586536784663)
- On the NVIDIA L4 at 1920 × 1080, all ten five-second scene samples in each browser were at or below 16.7 ms median and 16.8 ms p95, within the respective 17 ms and 34 ms limits. The pause fix matched those maxima in both browsers. [Chromium timings](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-5pxdd?project=586536784663) · [Edge timings](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-n56bh?project=586536784663) · [Timings after the fix](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-wf88f?project=586536784663)
- Closing F reproduced continuous motion without a page control in both browsers. The fix on application tree `1e6e713adce716b887f677f8b16af8b92be5b4c3` adds keyboard-operated Pause and Resume. Live sign-in passed with motion active, paused, or unavailable, and the new control passed the visual review. Both browsers passed keyboard and dialog focus checks. Form text over opaque backgrounds measured at least 4.69:1. The 17-state axe audit flagged the same five Workspace links on main and the fix. The two-second pause test passed with emulated tab visibility. **Not verified:** Native background-tab visibility, the physical Windows pilot, spoken screen-reader output, and contrast over moving canvas pixels. [Baseline reproduction](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-xhctt?project=586536784663) · [Fixed live flow](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-f8dj6?project=586536784663) · [Accessibility on main](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-p7dmh?project=586536784663) · [Accessibility after the fix](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-fncrw?project=586536784663) · [Visibility](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/verify-b4-baseline-cpu-94hcw?project=586536784663) · [Visual review captures](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-frvxw?project=586536784663)

## 2026-12-17 — Parallel host driver (#937)

- S2, S3, S4a, S4b and width two combine #862, #866, #898, #899 and #904. The source PRs carry the per-slice writer and review ledger. The owner approved up to 4,050 changed lines for the integrated stack.
- Combined architecture and defensive driver reviews passed on source head `b3e165c19`. The [landing checklist](https://github.com/EricMG13/credit-os2/pull/937) records the cloud checks and final target. Browser journeys have no changed consumer.
- **Not verified:** Linux nested sandbox enforcement, live execution on the integrated head or repeated interrupts during the documented handler-restoration window.

## 2026-12-17 — Credit Snapshot instrument names in Edit

- On `main` at `492361f4e`, Edge left a wrapped instrument name in a one-line box at 1024 px. The candidate uses content sizing for the compact fields and retains measured sizing where the style does not apply. [Baseline diagnostics](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-xnrgw?project=586536784663)
- On application tree `7d1783f64bcdbc7d63aff8730c7f271ac196e14a`, the quality gate, lint, formatting, build and 94 focused tests passed. Chrome and Edge each passed 189 unchanged standalone assertions against synthetic and retained 2024-09-30 TransDigm data at 1024, 1280 and 1440 px. Review of the 1024 px captures confirmed the long edited name, focus and reset control stayed visible and the surrounding values aligned with their columns. [Cloud proof and captures](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-j99q7?project=586536784663)
- **Not verified:** The full weekly suite and browsers outside Chrome and Edge.

## 2026-12-17 — Avoid repeat Overview tile rendering

- **Scope.** The prior verified app tree is `424f5b55f6` on Git base `a2f974b923`. Overview keeps its tile rendering stable when the entrance flag or sidebar changes. Before the change, repeated tile and trace-preview work accounted for a median 143 ms in source-mapped pre-LCP profiles. The real Chromium probe counted three calls to each of CallRow and DatesRow before and one after. Overview itself still rendered three times.
- **Matched Chromium traces.** Warm synthetic Northbridge in Codex Cloud, Chromium `156.0.8078.79`, 1440×900 at DPR 1, three serial cold navigations per route and profile. Desktop LCP medians for Coverage, Library and Overview were 436→416, 432→448 and 724→724 ms. Fast 3G with 4× CPU medians were 4,528→4,764, 4,364→4,612 and 5,968→5,836 ms. Overview candidate samples were 5,836, 5,840 and 5,836 ms, and its longest renderer task fell from 1,211.6 to 1,073.7 ms. The earlier published throttled medians were 4,680, 4,664 and 6,244 ms. Coverage and Library had longer renderer tasks in this run and did not load the changed report bundle. All 18 traces are under `memo/traces.zip`, with the fresh baseline in `final/memo-before.V549zI8B`, in the [Codex Cloud session](codex://threads/6b2323d4-b0e0-83ed-bd53-a02213143067).
- **Sample ranges and readiness.** Desktop LCP ranges were 424–440→388–472 ms for Coverage, 424–516→412–472 ms for Library, and 688–840→704–780 ms for Overview. Throttled ranges were 4,460–4,748→4,740–5,024, 4,352–4,400→4,380–4,680, and 5,924–6,060→5,836–5,840 ms. Populated readiness medians in the same route order were 419→399, 414→431 and 586→577 ms on desktop, and 4,493→4,708, 4,317→4,559 and 5,658→5,550 ms under throttling. Runner variation limits the precision of the comparison.
- **Fidelity.** Nine screenshot pairs were pixel-identical, including the narrow routes and Evidence. Keyboard trace and focus restoration, More/Less, responsive charts, the one-time tile entrance, and reduced motion passed. Both A4 paths preserved all 4,990 normalized characters. Artifacts are in `memo/verification.zip` in the [Codex Cloud session](codex://threads/6b2323d4-b0e0-83ed-bd53-a02213143067).
- **Cloud checks.** The measured app tree `9cdf43b7d4c57e2d51e2681f804273e9b8b909e7` passed the normal production build, 466 focused Vitest cases, four bundle-split checks and the scoped quality gate. With the final regression test, the before tree rendered CallRow twice at entrance and once after the review figures appeared. The candidate passed all 15 Overview tests. Confidence review checked refreshed report inputs, trace context, chart sizing and motion. The rewrite comparison kept one memoized component with the default prop comparison.
- **Final verification.** Tree `fe0dcbd58e212c1828c2a6320e75610987677f97` differs from the measured tree by the Overview test file. ESLint, Prettier and the normal build passed. All 110 comparable build files matched the measured output byte for byte, with the generated source-provenance JSON excluded. All 18 trace checksums were reverified. Claude CLI approved the code and verification record. Gate logs are in `memo-close/evidence.zip` in the [Codex Cloud session](codex://threads/6b2323d4-b0e0-83ed-bd53-a02213143067).
- **Not verified:** The full repository suite, branded Chrome proof, the Impeccable launcher, production performance and a statistically precise effect size. Gemini review remained skipped after the Codespace billing block and the owner's choice of the Claude CLI.

## 2026-12-17 — Connected Coverage, Library and Overview first paint

- **Scope.** Base `a2f974b923`, measured tree `35531044e26fb96b7ed04e648d8cb3d5a6a8a55e`. Route code and initial data now start alongside the shell. Coverage starts its default query from the metadata revision and transfers it once to the matching Monitor request. Overview reuses its parsed report entries and measures narrative overflow without changing classes during the measurement.
- **Matched Chromium traces.** Codex Cloud, Chromium `156.0.8078.79`, warmed synthetic Northbridge, 1440×900, three cold samples per route and profile at both revisions. Desktop LCP medians in Coverage, Library and Overview order were 420→408, 508→504 and 740→772 ms. With Fast 3G and 4× CPU slowdown they were 5,356→4,680, 5,544→4,664 and 7,180→6,244 ms. Coverage's throttled metadata-to-query initiation gap fell from 1,997 to 10 ms, with one initial POST in every candidate navigation. Overview's longest pre-LCP task had 17→2 layout passes in every sample. Traces are in `bench.BiZ2rUJV` and `final/bench.m8P7wBTv` in the [Codex Cloud session](codex://threads/6b2323d4-b0e0-83ed-bd53-a02213143067).
- **Fidelity.** Populated screenshots matched at 1440×900 and 390×844, as did the settled evidence drawer and Evidence destination. Chromium verified keyboard More/Less, focus restoration, and reduced motion. The A4 PDFs matched all 4,990 characters of normalized extracted text, including the full Rates, FX & hedging sentence.
- **Cloud gates.** The normal production build, 483 focused Vitest cases, four bundle-split checks, the quality gate, and the real Chromium synthetic journey passed on the measured implementation. The base failed the early-query and class-mutation regressions. Reinstating unconditional cancellation reproduced the adopted-query `AbortError`. The confidence review closed that race and checked query identity, revision recovery, session end, failed route imports, and print parity. The rewrite comparison kept the single-use preparation and existing recovery path.
- **Not verified:** Branded Chrome proof beyond its browser-brand assertion, the Impeccable launcher, the full repository suite, or production performance. The desktop differences are within the observed sample variation. Gemini review was skipped after the designated Codespace returned HTTP 402 and the owner selected the installed Claude CLI.

## 2026-12-16 — Coverage trend controls at narrow desktop widths

- Scope is Coverage → Charts & compare → Overlaid Trends, with the controls open. The browser proof measures horizontal overflow on the controls card independently of page overflow.
- Chrome on NVIDIA L4 measured 61 px of controls overflow at 1024 px in Light on #824's merge candidate `a839ca8c2`. [Baseline run](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-vplsd?project=credit-os2-ci-gpu-261216)
- Chrome and Edge on NVIDIA L4 passed the same measurement on `863fee9e6` at 1024, 1280 and 1440 px in Light, Dim and Dark. The chart, controls toggle, issuer picker, and in-card trace cases in the existing browser proof also passed. [Candidate run and captures](https://console.cloud.google.com/run/jobs/executions/details/europe-west1/gpu-preview-ci-6hnvl?project=credit-os2-ci-gpu-261216)
- **Not verified:** Browser widths below 1024 px and browsers outside the Chrome/Edge CI matrix.

## 2026-12-17 — Start a run, Library and Coverage accessibility

- **Candidate.** Plan v5 on base `a2f974b923971c94be80009493b5caf36841d349`. Web patch SHA-256 `dc1e52e7b9eb570c36c105ee984a1434cb27ba9d551304224ff441d0633d8617`. Both Codex Cloud services served the exact build manifest. Audit evidence is in `/workspace/audit/plan-v5/verified/evidence`.
- **Cloud Chrome.** Chrome 159 and Lighthouse 13.8 used the original synthetic fixtures and the default light theme. Documents, Library, Coverage Monitor and Coverage Screener all scored 100. The six non-scoring Library label mismatches fell to zero. Contrast, headings, labels and target-size checks passed. Native Chrome autofill warnings repeated in counts of 3, 5, 4 and 4.
- **Keyboard and fidelity.** Start a run exposed the same polite live region before and after inspection, updated its child on a repeated result, and restored focus after the confirmation closed. Library focus was unobscured at 1440 and 1024 px, with scroll positions of 17,515 and 17,491 px stable after a frame and 350 ms. Home, End, ArrowUp, disclosures, filters and focus leaving the grid passed. Both Coverage drawers showed a 2 px inset focus outline and restored their openers. Screener selected and cleared all 500 matching issuers with 26 rows mounted at each width. The command palette cycled focus through its two controls and supported keyboard and pointer selection. The Impeccable review compared the populated screens, run intake and drawer states against the original screenshots, control dimensions and contrast samples.
- **Tests and review.** Five focused expectations failed on the base. All 307 focused tests, the web build, changed-file ESLint and Prettier, and the pinned Python quality gate passed in Codex Cloud. The Chrome S9a Screener proof passed separately. The read-only local Claude Code inspection approved, and the Cloud probe reproduced then cleared its follow-up edge case where focus can leave before a virtual redraw. Five other empty status regions from review were outside the audit scope.
- **Connected proof.** All 23 Chrome checks passed on the same Plan v5 build in credit-os2 Codex Cloud. Chrome startup, the synthetic upload-through-report workflow, and S1 passed before the first run reached its five-minute limit. The remaining 20 passed after the resume, beginning with the S2 issuer report run-toggle check (157 s). S4 and S5a failed their first animation timing checks and passed on solo retries. Logs and result records are in `/workspace/audit/plan-v5/connected-resume`.
- **Not verified:** spoken screen-reader output and live issuer workflows.

## 2026-12-16 — Interactive Credit Snapshot ICS-10 follow-up

- **Scope.** Edit mode wraps Capital structure instrument names. Relative Value distinguishes a Mid calculated from analyst quotes from a run-derived Mid and identifies the row trace as the run baseline when quotes have been edited. Loading an older saved report drops a blank legacy quote only when its run quote is also blank. Exact Mid arithmetic and real clears retain their existing behavior.
- **Fidelity checks.** Test-only commits `550f04941`, `9834006ff` and `ce4fdc555` on base `c44b7dcbb` pin the expected results. They check retained TransDigm and synthetic Northbridge instrument names at 1024, 1280 and 1440 px before and after a name edit, single-line names after a multiline paste, Mid provenance with one or two analyst quotes, the analyst Mid label in Reader, emulated print and reopened HTML, and a saved legacy blank with and without a populated baseline.
- Not verified: the [pre-fix cloud run](https://github.com/EricMG13/credit-os2/actions/runs/49793500803), candidate CI, and candidate rendered critique are pending. The approved Codespace returned HTTP 402. The TransDigm fixture uses offline FY2024 evidence.

## 2026-12-16 — Section `app` both sweep (refactoring + optimization, branch `section_performance_optimization_sweep`, head `a8da3ed30`, base `a2bcef1fe`, `D-SW-1b`/`D-SW-2`/`D-SW-3`/`D-SW-4`)

- **Measurement revisions.** The Python clone count of three is from sealed Stage A `00233487d`. The 2.674 ms Activity median is from `c2c9c48a4`. The final `a8da3ed30` profile recorded 2.516 ms and zero state opens for that workload.
- **Scope:** Stage A (`REF-001` `70be2f79f` Python `module_outputs` provenance dedup; `REF-002` `00233487d` 11 TS/TSX clone cleanups across 12 `web/src/**` files) + Stage B (`PERF-001` `df10a90aa` `sources.py:enrich` targeted copy; `PERF-002` `7aa794292` `library.py` bulk `JOIN runs r` + content-addressed LRU + 7-predicate SQL CAS; `PERF-004` `7931e44c1` `run_activity.py` POSIX stat/descriptor-guarded cache with Windows bypass) + Stage C hardening (`c2c9c48a4`, `a8da3ed30`) + lean records (`docs/sweeps/both/runs/2026-12-16/*`). `PERF-003` (`EvidenceGaps` lazy split) blocked/deferred by synchronous answer keys (`answerKey.G6.test.tsx`, `gapReader.answerKey.test.tsx`). Folded PR slices: `REF-001` 560, `REF-002` 532, `PERF-001` 195, `PERF-002` 796, `PERF-004` 673 (all `<= 800`, 0 open-PR overlap with `#792–#809`, 0 answer-key edits, 0 new deps, USD 0 live spend).
- **Measured gains (locked 150-run fixtures vs sealed Stage A `00233487d`):** Python `jscpd` clones `10 -> 3` (`-70%`); Web `jscpd` `2.96% (1,057)` -> `2.93% (1,046)`; `get_snapshot_single_run` `26.760 -> 13.961 ms` (`-47.8%`, SIG, `deepcopy 31,160 -> 0`); `get_library` warm `47.099 -> 33.133 ms` (`-29.7%`, SIG, `SQL 168 -> 20`, peak `+2.20%` `14,608 KiB`), `get_library_cold` `363.557 -> 313.637 ms` (`-13.7%`); `get_activity_warm` `8.382 -> 2.674 ms` (`-68.1%`, SIG, `150 -> 0` state opens); isolated Coverage cold-hour peak `+0.10%` (`32,517.6 KiB`, HTTP `+0.02%`); bundle `deterministic=true` (`6,285.7 KiB` raw / `2,124.5 KiB` gz9); Chrome `scale120/report_overview` long-task `69 -> 68 ms`.
- **Reviews:** `mx-advisor` plan critique applied; `REF-001`/`REF-002`/`PERF-001` `mx-precise` PASS; `PERF-002` `mx-invariants` PASS after Round 2 (`mx-autonomous` root-cause plan); `PERF-004` Astra (`gpt-6.3-astra`, high, `default`) PASS after Round 2; whole-branch Pass 2 (`mx-architect` Gemini review seat, `confidence-review`, `rewrite-tournament` incumbent holds) `0H/0M` code findings; whole-branch Pass 1 + final scoped sign-off on `a8da3ed30` by Astra (`gpt-6.3-astra`, high, `default`): **CODE VERDICT `PASS` (`0H/0M/0L` remaining)**. Claude D539 seat (`claude -p`) unavailable (`ECONNREFUSED`, named gap).
- **Gates (sequential on Mac under owner one-off `D-SW-1b` exception, exit `0`):** `tools/quality_gate.py` & `--checks security` (`0` findings), `mypy react_frontend` (`0` issues), `lint-imports` (`5` kept), `745` targeted pytest (`+324`/`+211` re-runs on hardening heads), `eslint`, `prettier`, `tsc`, `knip`, `fallow@3.51.0`, `jscpd` (`2.93%`), `test:scripts`, `audit`, `test:file:gates`, `build`, `proof:connected` (`23/23` Chrome 159 + visual check of Overview/Activity/Coverage/Evidence), `gitleaks_tracked.sh`, `BASE=main gitleaks_pr_history.sh`, agent sync `diff -rq`.
- **Ledger:**
  - task=REF-001 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=y
  - task=REF-002 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=y
  - task=PERF-001 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=0 gates-first-pass=y
  - task=PERF-002 agent=mx-feature route=gemini/gemini-4-carbon/medium/pro fix-rounds=2 gates-first-pass=y
  - task=PERF-004 agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=2 gates-first-pass=y
  - task=STAGE-C-HARDEN agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=1 gates-first-pass=y
- **Not verified:** Hosted GitHub Actions `checks.yml` (unpushed branch per `OD-6`); full repo pytest / `@pytest.mark.slow` / `@pytest.mark.live` / full sharded Vitest coverage; native Windows `os.name == "nt"` runtime (simulated via monkeypatch); Edge/Safari/Firefox browsers; real multi-process OS WAL/directory-swap races; Claude D539 review seat (`ECONNREFUSED`); pre-existing fd leak in `src/deploy_vii/platform_io.py:123-126` (`L4`, referred to owner).

## 2026-12-16 — Interactive HTML Credit Snapshot + Credit-OS Model Controls (`interactive_credit_snapshot_html`, candidate `b85f64b63`, base `origin/main` `a2bcef1fe`, rulings `ICS-1`..`ICS-9`)

- **Scope:** Replaced generated `.xlsx` Credit Snapshot (`credit_snapshot_workbook.py` & `credit_snapshot_formulas.py` retired; `WORKBOOK_WRITERS_ALLOWED = frozenset()`) with a standalone interactive HTML Credit Snapshot (`/connected/deliverables/<folder>/credit-snapshot.html`, inline default, `?download=1` attachment, offline `file://` **Save HTML** round-trip), Hybrid v4 Unslopped + Impeccable visual design with Symbol B, and Credit-OS Model Controls (`ICS-9`: multi-column `All | Y1..Yn` horizontal-drag scrubber matrix with per-year pinning/clear and collapsible groups, toggleable `Cases` panel with illustrative `Best` upside disclosure / `Base` / `Worst` / 1-way Tornado + deterministic direction-neutral read on `Min cash` and negative multiples / 5 temporary stress presets with `Apply to Base`, 100-step atomic Undo/Redo + max-10 named checkpoints saved via `Save HTML`, RFC-4180 `.csv` export with formula-injection neutralization and UTF-8 BOM, two-step armed resets, and `ICS-D1` explicit `maturityWallMixed` / per-bucket `currency` root fix). Reconciled `origin/main` (`a2bcef1fe`) cleanly at `8425a8b4e` with zero conflicts.
- **Reviews & Confidence/Sweep:** Plan reviewed by `mx-advisor` (`12/12` rulings applied). Slice M1 (`b3ef7efac`) passed cross-vendor Claude `claude-opus-5-5` high Task Review B (R2), Claude `claude-opus-5-5` xhigh `mx-adversary`, and Gemini `mx-precise`/`mx-feature` (`knip` closure). Slice M2 (`707ae9c01`) passed Claude `claude-opus-5-5` high Task Review B and Gemini `mx-precise` (`0H / 0M`, 7 in-diff a11y/polish Lows applied). Confidence review, rewrite tournament (`modelWorkbenchReducer` and `buildScenarioLens` incumbents held), and changed-update sweep registered `0` open defects. Whole-branch pre-merge review on `8425a8b4e` → Fix Round 1 (`b85f64b63`) → scoped R5 re-review: **Claude D539 (`claude-fable-5-2` high) PASS (`0H / 0M`)** and **Gemini Combined Pass 2 (`mx-architect`) PASS (`0H / 0M`)**. Codex seats omitted as named gap per owner's Claude/Gemini-only ruling.
- **Gates & Browser Proofs (candidate `b85f64b63` / reconciled `8425a8b4e`):** `uv run lint-imports` (`5 kept, 0 broken`), `tools/quality_gate.py --base origin/main` & `--checks security` (`0` findings), Python affected suites (`831 passed` on `8425a8b4e`, `300 passed` on `b85f64b63`), `tsc --noEmit`, `eslint --max-warnings=0`, `prettier --check .`, `knip` (`0` issues), `fallow@3.51.0` (`0` snapshot issues), `jscpd` (`2.88%` < 3%), snapshot `vitest` (`474 passed`), `vite build`, `test:scripts`, `CI=1 test:file:gates` — all exit `0`. Real-browser proof: `check-render.cjs` across 27 views (`1440`/`1280`/`1024`, `full`, `no_scorecard`, `interim_adjusted`, 3-year `forecast_demo`, `no failures`, `measure(32) == 0`); 11-pass Playwright E2E (`ALL_WAVE12B_BROWSER_PROOFS_PASSED`: pointer-drag `All`/pin/clear, Undo/Redo across tabs, `Cases` Tornado + Presets, Checkpoints `Save HTML` `file://` round-trip, exact 2-round byte idempotency `1,601,743 B == 1,601,743 B`, CSV BOM download, `@media print`, live `/connected/deliverables/<folder>/credit-snapshot.html`); Impeccable visual audit fixed `V1`–`V3` (`a07ceea1c`, verified in rendered PNGs).
- **Ledger:**
  - task=ICS-M1 agent=mx-feature route=gemini/gemini-4-carbon/medium/subscription fix-rounds=2 gates-first-pass=y
  - task=ICS-M2 agent=mx-feature route=gemini/gemini-4-carbon/medium/subscription fix-rounds=0 gates-first-pass=y
  - task=ICS-V1-V3 agent=mx-feature route=gemini/gemini-4-carbon/medium/subscription fix-rounds=0 gates-first-pass=y
  - task=ICS-PM-F1 agent=mx-feature route=gemini/gemini-4-carbon/medium/subscription fix-rounds=1 gates-first-pass=y
- **Not verified:** Codex review seats (named gap per owner's Claude/Gemini-only ruling); full non-snapshot `pytest` and `vitest --coverage` corpus (runs weekly in CI per `2026-12-15-no-fast-test-gate.md`); Safari/Firefox, Windows native Excel CSV open, and physical print-to-PDF (Chromium emulated print and local macOS execution under owner's Codespaces HTTP 402 fallback); remote CI checks (branch not pushed; merge/push strictly on owner instruction).

## 2026-12-15 — CI-FP: front page browser proof in CI (#791, merged `88756ad1f`)

- **Scope:** `web/scripts/front-proof.mjs` now runs in the `web-browser` job of CI in Chrome and Edge. The first CI run failed the sweep check (the fake clock ran exactly 1.1 s and frames land on 16 ms steps); `d73e8117b` runs the clock to 1.2 s.
- **Reviews:** Gemini neon APPROVED on the second packet (the first was BLOCKED for missing evidence). Gates: 12 of 12 checks passed on the final head `d73e8117b`, including the browser proof in Chrome and Edge.
- **Ledger:** task=CI-FP agent=mx-scaffold route=claude/claude-sonnet-5-5/low fix-rounds=0 gates-first-pass=n
- **Not verified:** Windows and real graphics hardware; no checks were re-run on the merge commit `88756ad1f`.

## 2026-12-15 — B3b sign-in, invite, sign-out and Admin routes (#785, merged `fbe853812`)

- **Scope:** routes for sign-in, invite, sign-out and Admin behind the test-only switch (`passcode_routes=True`; `serve` and `__main__` never pass it). Size 1,919 lines (363 code, 106 hardening tests, rest pre-written answer keys); the PR manager accepted it as D1166 while owner D1151 (keep or split) remains open for owner disposition.
- **Reviews** (static reading only): Neon slot B APPROVED (2 Lows, 1 applied); `mx-adversary` pass (1 Low applied, 2 Info); `mx-invariants` pass (1 Low, end batch); `mx-precise` confidence review 1 Medium (chunked-reset unreachable), fixed in `22be248e9`; rewrite tournament kept the design; pre-merge `mx-architect` PASS at `22be248e9` (1 Low applied in `5fd217c28`, 3 Info); pre-merge Neon xhigh APPROVED; `/security-review` no High or Medium. `/sweep` was not run.
- **Checks:** workflow `checks.yml` run 49584748013 on `24babe3c4`: all 12 checks green (quality gate, imports, security, web). **Zero Python tests ran on any B3b revision** (none of the four `tests/test_passcode_*.py` key files, the 14 stay-green rows, `tests/test_passcode_route_hardening.py`, B3a/auth/`http_base` Python tests, or `mutmut` ran; `fast-tests.yml` runs on earlier heads never completed).
- **Ledger** (`B3b-L1`, `B3b-F1` and `B3b-L2` consolidated into `B3b-T1`, matching the PR's ledger line; `B3b-T0` (answer key on `fp/b3b-key` `ad56daf75`, 2 fix rounds in `DECISIONS.md`) stays alongside `B3b-T1`):
  - task=B3b-T0 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n/a
  - task=B3b-T1 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium fix-rounds=1 gates-first-pass=n/a
- **Not verified:** all Python tests on any B3b revision (0 Python tests run); Codex slot A and combined pass 1 (named gap, D1079); `mutmut` on `passcode_routes.py`; `/sweep`; open owner disposition D1151 (keep or split, vs PR manager D1166); HTTPS `__Host-` cookies in a real browser; the known-browser reset race, duplicate-key JSON body, and Info/spec notes in the end batch.

## 2026-12-15 — B3a staying signed in (#782, #783, #784, merged `8d67c0d56`)

- **Scope:** B3a cookies (`#782` `972fd1faa`, head `70a16caa0`), front page before sign-in (`#783` `4cc486979`, head `ec01334b7`, 803 lines D1147), and session renewal (`#784` `8d67c0d56`, head `1a6db4ccf`, 804 lines D1147/D1149), behind the test-only switch.
- **Reviews:** the three branches were reviewed as one candidate: at `423e42396`, `mx-adversary` BLOCK (H1) and `mx-invariants` BLOCK (2 Medium), fixed in round 1; at `56bf14e4d`, `mx-adversary` PASS, Gemini slot B REVISE (F1 Medium, F2/F3 Low; F1 and F3 fixed, F2 declined), and pre-merge `mx-architect` BLOCK (M1), fixed in the root-cause round; at `45da0932b`, scoped re-reviews of the root-cause fix and mutation-gap tests by Gemini APPROVED (L-01/L-02 held then applied test-only in `#784` `3881ed11b`, checked by reading), `mx-precise` PASS, and `mx-architect` M1/L2 CLOSED; `/security-review` on `#784` no High or Medium. `#783`/`#784` later merged test/config-only `e018b905b` (E501 wrap), `ec01334b7` (anchor-sources), and `3881ed11b`. Slot A and combined pass 1 are a named gap (Codex out until 20 December, D1079). Per-PR CI: all 12 checks green on `#782` (`70a16caa0`), `#783` (`ec01334b7`), and `#784` (`1a6db4ccf`).
- **Ledger** (two fix rounds, at the owner threshold of 2, not over it):
  - task=B3a agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
- **Not verified:** separate `mx-invariants` re-check after `423e42396` (later re-reviews at `45da0932b` were Gemini, `mx-precise`, and `mx-architect`); a dedicated review round for test-only `3881ed11b` (checked by reading; ran in `#784` CI); checks on merge commit `8d67c0d56`; F2 (declined); `mutmut` re-run; `/auth/me` 200 under the switch without `no-referrer` (ruled to B4); browser proof (behind test-only switch); Codex slot A and combined pass 1 (D1079).

## 2026-12-15 — Test races: E-ST-04 holdMe (#789, merged `b2e34f17a`)

- **Scope:** test-only fix in `StartRun.fieldErrors.audit.test.tsx` for the E-ST-04 `/auth/me` race (waits on the slot's own pending signal, no hard-coded read count).
- **Reviews:** Gemini `gemini-4-neon-xhigh` on `cf4c0ca8b` REVISE (1 Medium, 1 Low), fixed in `7768f93eb`, re-check APPROVED; root-cause round `7ccbd4abb` Gemini APPROVED, no findings; 12/12 checks green on `77b7e4ef4` (Edge re-run).
- **Ledger:**
  - task=B3a-races agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
- **Not verified:** nothing ran on the owner's Mac (CI was the first run); S5b Edge timing miss logged in the end batch.

## 2026-12-15 — W2 front page dot field, parts 4 and 5 (#770 `e82944d69`, #771 `99bfdc581`)

- **Scope:** the rest of task=W2 (parts 1 to 3 are recorded below); the W2 dot field is complete on main. W2-F3 (D1158): the `invalidControls` double-click test pinned to `Date.now` plus a 600 ms answer-key test (#770 `bc637db3e`, #771 `9f16c3893`); the coordinator read the diff, test-only.
- **Reviews, in order:** Gemini `gemini-4-neon-xhigh` APPROVED all five parts with five Lows: W2F-02 already fixed (the `still.ts` floors), W2F-01, 03, 04 and 05 ride with W3. A second Neon pass then raised three Mediums, fixed as W2-PM2 (`769 061a7b6df`, `770 c1c56cd1c`, `771 2f6b617f5`). A later Neon xhigh pass on the stack tip found two more Mediums (the `.dotfield` z-index transition, the proof timing a CSS transition on the fake clock), fixed in `348aaad4c` (#770) and `c82f015bc` (#771). Checks, on the heads the PR bodies name (not the merged heads): #770 12 of 12 green on `e65c70744` (run ID not in its body); #771 12 of 12 green on `85e9cb7ea` (run 49555542825).
- **Ledger:** no new W2 line (rest of task=W2).
  - task=W2-F3 agent=mx-scaffold route=claude/claude-sonnet-5-5/low fix-rounds=0 gates-first-pass=n/a
- **Not verified:** a review of the W2-PM2 fixes (none recorded); a review of the later Neon fixes `348aaad4c` and `c82f015bc` (none recorded; the third pass is from the #770 and #771 bodies, and whether it covered W2-PM2 is not stated); check results on the merged heads `e82944d69` and `99bfdc581` (the green runs above were on `e65c70744` and `85e9cb7ea`, the last heads the bodies name, not the merged heads; sources: #770 and #771 bodies); W2-F3 was read by the coordinator only, with no independent review; the z-index proof's real-time timing (the fake clock does not drive CSS transitions); real graphics cards; the symbol and dot blend (not yet drawn; comes with W3).

## 2026-12-15 — B3c: host command `accounts invite-admin` (#786, merged `69a79e800`)

- **Scope:** `src/deploy_workflow/accounts/cli.py`, first Admin and recovery, plus `tests/test_invite_admin_tty.py` from the fix round. Answer key (`tests/test_invite_admin_cli.py`, `tests/test_invite_admin_refusals.py`) written first on `fp/b3c-key`; no writer edited it. Candidate `b308a58e6` (899 lines, accepted D1150).
- **Reviews** (from the PR body; seats read the code, none ran anything): Gemini `gemini-4-neon-xhigh` slot B at `8e3a7a4cd` APPROVED, 3 Low, applied in the fix round; `mx-adversary` at `8e3a7a4cd` reopened with 2 Medium, fixed in round 1 and closed by its scoped re-review at `21488fd10` (pass, 2 Low, applied in `65c1435f9`); pre-merge `mx-architect` at `2dfd300c0` pass, 2 Low; Gemini pre-merge and combined pass 2 at `2dfd300c0` APPROVED; `/security-review` at `2dfd300c0` no findings; `/code-review` 5 nits, the in-diff ones applied after in `b14221dc3`, `d77826ebd` and `b308a58e6` with no review round. A mypy gate fix at head `bd675fb84` was not re-reviewed.
- **Tests:** no test was run before merge. The sub-session ran nothing locally, and fast-test runs 49503331545 and 49505929990 were cancelled to free the queue. The 12 jobs of workflow `checks` on `bd675fb84` all succeeded (ruff, format, complexity and mypy; connected application static checks; browser proofs in Chrome and Edge; web test shards 1 to 4; gitleaks; bandit, pip-audit and npm audit; connected application checks and tests), and none of them runs the Python tests for `cli.py` or the three `invite-admin` test files.
- **Ledger:**
  - task=B3c-T1 agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=1 gates-first-pass=n
  - task=B3c-F1 agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=0 gates-first-pass=n/a
- **Not verified:** every Python test of `accounts/cli.py` (none ran); the answer key failing on its own commit `5b9077af2` and the tty test failing on `8e3a7a4cd` (pending a cloud session that never started); `mutmut` on `cli.py` (pending); the reviewers' probes (not run); Windows and a real terminal on macOS; the `bd675fb84` gate fix (not re-reviewed); the Codex review seats (out of usage until 20 December).

## 2026-12-15 — Side fix: S1 print hold (#761, merged `26807c295`)

- **Scope:** holds the S1 glide while the print sample is taken (`web/scripts/motion-proof-s1.mjs` only).
- **Reviews:** Gemini `gemini-4-neon-xhigh` slot B (2 Medium, fixed by replacing the design), Neon re-review PASS with three Lows, pre-merge Neon PASS at `7d6b9697c`; `/code-review` 0 important, 2 nits. Fast tests passed on `7d6b9697c` (all 10 CI shards; earlier Codespace run combined 25,364 + 575 rerun).
- **Ledger** (from the side session's lines in the decision log):
  - task=S1-print-hold.write agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=1 gates-first-pass=n
  - task=S1-print-hold.lows agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y
- **Not verified:** S1 proof ran on macOS with injected delays only (CI's Linux runners aside); Codespace fast-test run was two runs combined (25,364 passed, then 575 passed on `7d6b9697c`), not one clean run; Codex slot A and combined pass 1; fast tests requirement later removed (2026-12-15).

## 2026-12-15 — Side fix: S13 page time (#776, merged `74d13172b`)

- **Scope:** times the S13 highlights proof in page time (`web/scripts/motion-proof-s13.mjs` only; clock stop, paused animations, mid-sweep hold).
- **Reviews:** Neon xhigh at `96444bf12` FAIL (2 Medium in `evidencePrint`), fixed at `f143ecfeb`; the fix was not re-reviewed by Neon. All 12 jobs of workflow `checks` succeeded on `f143ecfeb` (no fast-test jobs among them); the S13 proof ran in that run's connected browser proof jobs.
- **Ledger** (#776 gave no ledger line; agent, route and first-pass are not known, with 1 fix round at `f143ecfeb`):
  - task=S13-page-time agent=not known route=not known fix-rounds=1 gates-first-pass=not known
- **Not verified:** #776's exact original failure under injected delay and on a real CI runner; #776's cases 3 to 5 on Edge; #776's fix `f143ecfeb` (not re-reviewed by Neon); fast tests (requirement removed, 2026-12-15).

## 2026-12-15 — W2 front page dot field, parts 1 to 3 (#767 `791ffe2b8`, #768 `c9c70af50`, #769 `4386e955c`)

- **Scope:** part 1 the base, part 2 the two WebGL2 programs (dots and symbol), part 3 the `DotField` component with the still picture, lost context, hidden tab, resize and reduced motion. The five parts were reviewed as one change (parts 4 and 5, `#770` and `#771`, later merged as `e82944d69` and `99bfdc581` and are recorded above).
- **Reviews:** Gemini `gemini-4-neon-xhigh` asked for changes (1 High, 8 Medium), all fixed in part 5 (#771), then approved all five with five Lows; `mx-precise` re-check of the fixes pass (every finding closed); `mx-architect` pre-merge pass. Neon xhigh seats on the merges raised Mediums and a High (a shader `pow` of a negative base, dot phase, point size, a z-index transition, a proof timed on a fake clock), fixed in `#770` and `#771`; no Neon re-review of those fixes is recorded.
- **Checks:** workflow `checks` on `ce13a5203` (#767), `c2be36aad` (#768) and `53cd5ab62` (#769): 20 jobs each, all succeeded, including fast tests shards 0 to 9.
- **Ledger** (one line for the five parts, as the PR bodies wrote it; parts 4 and 5 add `W2-F3` above):
  - task=W2 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
- **Not verified:** real graphics cards (Edge with SwiftShader only); frame times under load; the blend, which comes with W3; the Codex seats; Neon re-review of the fixes landed in `#770` and `#771`.

## 2026-12-15 — B2 invites, passcode resets and sign-in (#753 `629e09c0b`, #754 `f9e92e503`, #755 `5b6808f1d`, #756 `3e27c1631`) and the B2e helper (#781, `9fb8ef491`)

- **Scope:** invite codes made and redeemed (B2a, B2b), passcode resets and account states (B2c), email and passcode sign-in in three steps (B2d); #781 judges an attempt once and finishes it once, and the test helper makes accounts through invites.
- **Reviews:** per the #753 to #756 bodies: a security review and an ordering review (Claude Opus; the agents are not named), Gemini (model not named) on the parts and on all four, a pre-merge review of the four (reviewer not named); no High or Medium open. Neon xhigh pre-merge on #755 at `0da5a3b7c` PASS (1 Low, 4 Info) and on #756 at `b86082282` PASS (2 Low, 2 Info). #781: Gemini `gemini-4-neon-xhigh` (task review slot B) REVISE, 1 High, 3 Medium. Accepted and fixed in fix round 1: F-01 High (finish once), F-02 Medium (judge once), and the first part of F-04 Medium (the hash computed at import). Declined: F-03 Medium (pending objects come only from `begin` in server code) and F-04's shared-salt part. No Gemini re-review of the fixes ran; the later reviews are the pre-merge seats at `0760f7366`: `mx-architect` PASS (no High or Medium) and Neon xhigh PASS, a fresh pre-merge review, not a scoped re-review of the REVISE findings; the Codex seat is a named gap.
- **Checks:** workflow `checks` on `849a3e3f8` (#753), `1d6a7e137` (#754), `0da5a3b7c` (#755) and `b86082282` (#756): 20 jobs each, all succeeded, including fast tests shards 0 to 9. #781 at `0760f7366`: 12 jobs, all succeeded, no fast-test jobs. From the #781 body (cloud sessions; the pytest command is not named): 52 files referencing the helpers, 2,426 passed on `5828ecfe7`; quality gate and its security mode exit 0 on `0760f7366`; `test_sign_in_unit`, `test_invites_unit`, `test_sign_in_flow` and `test_account_fixtures` pass. #755 and #756 bodies: the frozen answer key and unit tests pass; 275 account tests on #756.
- **Ledger** (#754 is covered by task=B2ab; the B2 lines come from the PR bodies; B2-T3 and B2e-F1 are both #781's lines, B2-T3 being the build of the helper and F1 its review fixes):
  - task=B2ab agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2c agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2d agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B2-T3 agent=mx-feature route=claude/sonnet-5.5/medium fix-rounds=0 gates-first-pass=n/a
  - task=B2e-F1 agent=mx-feature route=claude/sonnet-5.5/medium fix-rounds=1 gates-first-pass=n
- **Not verified:** Windows; real web traffic (no page or route used it when #753 to #756 merged); equal timing for known and unknown emails (read, not measured); `mutmut` after the last tests; mutants in `reset_as_admin`; the full suite and `fast_tests.sh` on #781's final head; the agents and models of the #753 to #756 security, ordering, Gemini and pre-merge reviews (not named in the PR bodies); #781's accepted Gemini fixes had no scoped Gemini re-review; F-03 and F-04's shared-salt part were declined by the coordinator, not re-judged by a reviewer; the Codex seats.

## 2026-12-15 — W1 sign-in page, five stacked parts (#747 `480e74754`, #748 `30dca8e9f`, #749 `392913ae8`, #750 `b3aee2196`, #751 `8b9530de1`)

- **Scope:** the signed-out front page in its own small bundle (1), the sign-in form (2), browser checks (3), the invite form (4), every ending of sign-in and invite leaving a usable form (5).
- **Reviews:** Gemini `gemini-4-neon-xhigh` asked for changes twice, then approved the first four parts and, separately, the fifth; `mx-architect` blocked parts 1 to 4 on one Medium (Back button) with six Lows; `/code-review` added two Mediums; after two fix rounds `mx-autonomous` traced the cause (the endings of a sign-in were never listed) and part 5 fixes them; `mx-precise` re-check of the Mediums pass (two Low). The merge seats then reported the stack PASS (`mx-architect` and Gemini), and Neon xhigh found two Mediums on #748 and #750 (Back leaves the form busy, no fetch time limit), fixed by `0997498bc` in #751 and closed by Neon xhigh PASS at `67d6dd4b2`, which carries it.
- **Checks:** workflow `checks` on `29c1f610d` (#748), `6f1d4b7fd` (#749), `ad24aa3c2` (#750) and `67d6dd4b2` (#751): 20 jobs each, all succeeded, including fast tests shards 0 to 9. #747 at `415152fcc`: 12 jobs in `checks` succeeded; the fast tests passed there as GitHub Actions `ci/fast-run`, all ten shards (the PR manager's note). #751 body: 71 unit tests, 248 browser checks none failed, 12 of 13 deliberate mistakes caught.
- **Ledger** (one line for the five parts; the third round is the owner-requested root-cause round, so the owner has been told, as the line above 2 fix rounds requires):
  - task=W1 agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=3 gates-first-pass=n
- **Not verified:** the real sign-in service (routes came later); a real 75 second wait; Back outside Edge; a screen reader; the full web and Python suites outside GitHub; whether `mx-precise`'s re-check covered `0997498bc` (not stated); the Codex seats.

## 2026-12-15 — B1 account store version 3 and passcode rules (#742 `a3cc76d1e`, #743 `79cda46ef`, #744 `9464fb5a3`, #745 `ed0b3cbfb`)

- **Scope:** store version 3 with one permanent `identity_key`, email key, passcode columns and empty tables (B1a, #742); email, length and hashing rules (B1c, #743); wrong-attempt counts (B1b, #744); known browsers and the 30-a-minute limit (B1d, #745). Entra stays the live route.
- **Reviews:** `mx-adversary` on #742 approved (3 Low fixed); `mx-invariants` approved on the counts; Gemini `gemini-4-neon-xhigh` asked for changes (#742: 2 Medium, 1 Low, two fixed and one declined; #744: 4 Medium, 2 Low, fixes re-reviewed and approved with one Low); pre-merge `mx-architect` pass on each. No Gemini re-review of #742's fixes is recorded; the `mx-architect` pass (no findings) at `814af2949` is the only later review of them.
- **Checks:** workflow `checks` on `313adc62b` (#742), `f1af609c8` (#743), `3c25eb099` (#744) and `cd99ec7c0` (#745): 20 jobs each, all succeeded, including fast tests shards 0 to 9. From the #742 and #743 bodies (pytest command not named): all 119 account test files, 2,480 passed, 47 skipped, with the hashing change on top; 226 affected tests on #742 alone. #744 and #745 bodies give no counts, only "every test for this code passes".
- **Ledger** (from the PR bodies; `B1-ci1` is the `mutmut` fix, taken from the decision log, and which of #742 to #745 carried it is not recorded):
  - task=B1a agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1c agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1b agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1d agent=mx-feature route=claude-code/claude-sonnet-5-5/medium/default fix-rounds=1 gates-first-pass=n
  - task=B1-ci1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=0 gates-first-pass=y
- **Not verified:** Windows; any SQLite other than 3.53.1; real web traffic (nothing called these yet); an old build left running during the upgrade; the test counts of #744 and #745; which PR carried `B1-ci1`; #742's Gemini fixes (no re-review); the Codex seats; CI ran on an earlier base, so no test ran on the combination with current main.

## 2026-12-15 — P0 account test helper (#739, merged `eb773bee4`)

- **Scope:** tests build accounts through one helper (the base for B1). Fix round 1 repaired `mint_account` refusing a second call for one person, which broke 7 market-match cases in CI.
- **Reviews:** Gemini `gemini-4-neon-xhigh`, one batched review of the whole diff, approved with two Low, both fixed.
- **Tests** (from the PR body; the runs were local, before the 2026-12-15 ruling): 66 affected files as one batch, twice before the last two helper commits: 1,326 passed, 46 skipped, none failed. On the final helper commit one failed, `test_coverage_perf_budget.py::test_perf_budgets` (a millisecond limit; the base fails it the same way at load 120 to 166 and both pass at normal load). After the CI fix `305c05191`: 84 files, 1,638 passed, 47 skipped. Quality gate and security checks: no findings (pytest, quality-gate and security-check commands not named in the PR body). Workflow `checks` on `305c05191`: 20 jobs all succeeded, including fast tests shards 0 to 9.
- **Ledger:**
  - task=P0 agent=mx-scaffold route=claude-code/claude-sonnet-5-5/low/default fix-rounds=1 gates-first-pass=n
- **Not verified:** the Codex seat; tests outside the 84 affected files beyond CI; the two helper fixes made after Gemini's review (the `mint_account` repair among them) were not re-reviewed; CI ran against an earlier base, so no test ran on the combination with `main`; `test_perf_budgets` failed under load here and passed in CI on `a28d4a9b1`, not re-run on the final head by hand.

## 2026-12-15 — Core figures: an interim latest period needs its year-earlier figures (#779, merged `ad2f58826`)

- **Scope:** Financial foundation's check sends a handoff back when the latest income statement (T4.4) or cash flow statement (T4.5) column is `Q1`–`Q3`, `H1` or `9M` and neither the same period a year earlier nor a `## Gaps` entry for it is present (D1121; `cpos_cp1_check.py`, `cpos_cp1_statements.py`, one sentence in `CP1_CHECK_BLOCK`). Stacked on #778 and #777.
- **Answer key:** the spec's five cases for both statements pass in the PR's tests (run on the earlier head below). Of 20 saved Financial foundation handoffs the check sends back one, r11, which did leave out Q3 2025 and 9M 2025.
- **Reviews:** task review slot A (mx-precise) and slot B (Gemini `gemini-4-neon-xhigh` via `agy -p`, the model that answered not confirmed by the client), both APPROVED, all seven Lows fixed. Four hand-applied mutants were each caught. On an earlier head (merge of `47213c501`): 8 affected test files, 2142 passed and 1 skipped; quality gate and `--checks security` 0 findings. Pre-merge at `b712ff8c1`: `mx-architect` (Fable 5.2) PASS (no High or Medium; pins `CP1_CHECK_DIGEST` and `INSTRUCTION_BUDGET` recomputed and matching, `+303` chars on nine pathways; `_year_earlier` probed on ten inputs; 1 Low on `## Gaps` wording) and Neon xhigh PASS; all 12 PR checks green (clean merge tree `9125d3d24`).
- **Ledger** (not registered in the run ledger: `tools/dev_ledger.py approve` needs an owner approval card; review seats ran directly, not through `tools/dev_dispatch.py`):
  - task=CF-1 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=n
- **Not verified:** `tools/fast_tests.sh` on `b712ff8c1` or the merge (the Actions run never started and was cancelled; requirement removed by the owner, 2026-12-15); confidence-review, rewrite-tournament, sweep discover, `/code-review`, and Codex combined pass 1; any live model run with the new sentence.

## 2026-12-15 — Lead rule stated as checked, and money style (#777, merged `7dd4a0180`; #778, merged `af483cff0`)

- **Scope:** module instructions state the Lead rule exactly as the check applies it (#777), and money in sentences is written `$3.2bn` / `$250mm` (#778, D1112). Which figures pass or fail matches main `e6b42e219` (1,998,984 cases, 0 differences); 298 saved drafts, 0 differences.
- **Reviews** (relayed by the Lead-rule session): mx-precise with fixes re-reviewed; Gemini Neon combined pass with 2 Lows fixed; `/code-review` with 2 nits fixed; a root-cause round restored 3 test asserts lost in a merge; the main-merge `_fidelity_problem` fix (currency message, unrounded cell, oracle, exact digits) re-reviewed as a pass. Codex seat a named gap. The unused `exact` parameter of `_held_only_in` is in the end batch.
- **Ledger** (relayed by the Lead-rule session as one list for both PRs, with fix rounds and first-pass given per group, not per task; tier not known, recorded in 3-part `client/model/effort` form):
  - task=LR-1 agent=mx-scaffold route=claude/claude-sonnet-5-5/low fix-rounds=2 gates-first-pass=n
  - task=LR-3 agent=mx-feature route=claude/claude-sonnet-5-5/low fix-rounds=2 gates-first-pass=n
  - task=LR-3a agent=mx-scaffold route=claude/claude-sonnet-5-5/low fix-rounds=2 gates-first-pass=n
  - task=LR-3b agent=mx-scaffold route=claude/claude-sonnet-5-5/low fix-rounds=2 gates-first-pass=n
  - task=LR-2 agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n
  - task=LR-4 agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n
  - task=LR-4a agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n
  - task=LR-5 agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n
  - task=LR-5a agent=mx-feature route=claude/claude-sonnet-5-5/medium fix-rounds=2 gates-first-pass=n
- **Not verified:** fewer refusals, until the same modules run again; `tools/fast_tests.sh` on the merged heads (requirement removed by the owner, 2026-12-15); confidence-review, rewrite-tournament and sweep on #778.

## 2026-12-15 — OCR: image pages (#759, merged `e6b42e219`)

- **Scope:** a PDF page that is mostly an image (< 200 visible chars and draws an image >= 250,000 px) is OCR'd beside its text (`src/deploy_vii/preparation.py`), keeping its own text byte-for-byte. Telenet 189-page trial: page 146 (group chart) read, every other page identical.
- **Reviews:** task review (spec, then quality): spec PASS, 1 Medium (unbounded image search on fan-out forms) and Lows fixed in round 1 (`c4dcfb7a7`), scoped re-review passed. Pre-merge `mx-architect` (Fable medium) at `c4dcfb7a7`: PASS (no High or Medium; 4 Lows in the end batch).
- **Gates:** quality gate and `--checks security` 0 findings; CI fast-test shards 0–9 and page-logic job passed on `c4dcfb7a7` (clean merge tree `5008a9ab2`).
- **Ledger** (from the PR body; written by the OCR cloud session without sub-agents):
  - task=ocr-image-pages agent=coordinator-direct route=claude-code/opus/default fix-rounds=1 gates-first-pass=n
- **Not verified:** Windows; real annual report re-run on `c4dcfb7a7`; Tesseract 5.5 (5.3.4 ran); `confidence-review`, `rewrite-tournament`, `/sweep`, combined passes 1 and 2, non-Claude pre-merge seats, and `/code-review`; weekly slow tests of `test_financial_workflow.py`; issuer library display.

## 2026-12-15 — OCR: Tesseract's second reading of every page (#760, merged `89600fa2f`)

- **Scope:** every PDF page is also read by Tesseract and compared with parser text in `second-reading.json` beside the pack, never read by a module (D1119); parser text, `pack.json` and `complete.json` remain byte-identical (tested).
- **Reviews:** task review (spec, then quality): spec PASS, 3 Mediums (appended reading-order text double-counted, European/unspaced comma figure pattern, no pack-wide limit) and Lows fixed in round 1 (`acefc25`), scoped re-review passed (`ececa31` applied 3 Lows + nit). Pre-merge `mx-architect` at `ececa3127`: PASS; Neon xhigh found 1 Medium (lost signs), fixed test-first at `7ce01c250`, re-check PASS (Lows in the end batch).
- **Gates:** quality gate and `--checks security` 0 findings (bandit B404 fixed in round 1); 163 tests passed; CI fast tests passed on `7ce01c250` (all 10 shards, `ci/fast-run`, clean merge tree `b4170cffc`).
- **Ledger** (from the PR body + Neon `7ce01c250` pre-merge fix round; written by the OCR cloud session without sub-agents):
  - task=ocr-second-reading agent=coordinator-direct route=claude-code/opus/default fix-rounds=2 gates-first-pass=n
- **Not verified:** Windows; real annual report and 5 trial PDFs; Tesseract 5.5 (5.3.4 ran); run time at default limits; CP-OS handoff hook not built and issuer library does not draw `second-reading.json` yet; `confidence-review`, `rewrite-tournament`, `/sweep`, Codex combined pass 1, and `/code-review`.

## 2026-12-15 — Codespace /tmp access-control list (#775, merged `197af3acc`)

- **Cause:** a Codespace's `/tmp` carries a default ACL; folders made there inherit it and the account store refuses them.
- **Fix:** `.devcontainer/clear-tmp-acl.py` removes it at every container start; test in `tests/test_devcontainer_config.py`. The app's check is unchanged.
- **Ledger:** written by the session, without sub-agents (effort and tier not known; recorded in 3-part `client/model/effort` form).
  - task=codespace-tmp-acl agent=session route=claude/claude-sonnet-5-5/unknown fix-rounds=0 gates-first-pass=n/a
- **Not verified:** a Codespace rebuild running the start command; no independent review.

## 2026-12-15 — fast tests run in shards (#772, merged `f885c2f85`, owner: "all fast test should be sharded")

- **Scope:** `tools/fast_tests.sh` runs 10 pytest processes, the number CI used, through the existing `PYTEST_SHARD_*` hook and fails if any shard fails; `tests/test_fast_tests_script.py` covers that.
- **Ledger:** written by the session, without sub-agents (effort and tier not known; recorded in 3-part `client/model/effort` form).
  - task=shard-fast-tests agent=session route=claude/claude-sonnet-5-5/unknown fix-rounds=0 gates-first-pass=n/a
- **Not verified:** the full 10-shard run was skipped on the owner's instruction; no independent review; CI not waited on.

## 2026-12-15 — No fast-test gate before merge (#780, merged `b2e5498be`)

- **Scope:** ruling `docs/rulings/2026-12-15-no-fast-test-gate.md` removes every pre-merge fast-test requirement (owner 2026-12-15: "remove all fast test requirements"); `AGENTS.md`, `.agents/skills/pr-manager/SKILL.md` and `docs/rulings/2026-12-15-fast-tests-outside-ci.md` updated to match.
- **Reviews & Checks:** docs and agent-prose only; no batched other-vendor review ran at merge (the docs rule requires one batched review by the other vendor); merged on head `8411af016` without CI on the owner's instruction ("merge it no ci").
- **Ledger:** written directly by the Claude Code session without sub-agents (agent, model, effort and tier not known).
  - task=no-fast-test-gate agent=not known route=not known fix-rounds=0 gates-first-pass=n/a
- **Not verified:** `tests/test_repo_rules.py` and the doc checks did not run; no independent review.

## 2026-12-15 — nothing heavy runs on the owner's Mac (#765, merged `d164ef19a`)

- **Scope:** ruling `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`; `AGENTS.md`, the PR manager skill, `docs/QUALITY-GATE.md` and the `fast_tests.sh` comment updated to match.
- **Checks:** Codespace, head `1327c527d`: `test_repo_rules`, `test_pr_combined_check`, `test_ci_scope` — 122 passed, 2 skipped, exit 0.
- **Ledger:** written directly by the Claude Code session without sub-agents (agent, model, effort and tier not known).
  - task=nothing-heavy-local agent=not known route=not known fix-rounds=0 gates-first-pass=n/a
- **Not verified:** nothing enforces the rule by machine; the 2 skipped Codespace tests; no independent review; merged on the owner's instruction without waiting for CI.

## 2026-12-15 — work-PC pack job removed (#763, merged `6d093b30e`)

- **Scope:** removes `work-pc-pack.yml`, `tools/work_pc_publish.py` and its tests; packs are now made by hand with `tools/work_pc_delta.py`; `docs/work-pc` updated; ruling `docs/rulings/2026-12-15-remove-work-pc-pack-job.md`.
- **Not verified:** no pack was generated by the new manual steps; `tools/fast_tests.sh` was not run.

## 2026-12-15 — fast tests move out of CI (#762, merged `924111d12`)

- **Scope:** `checks.yml` drops the fast-test shard, narrow and aggregate jobs; `tools/fast_tests.sh` and the ruling `docs/rulings/2026-12-15-fast-tests-outside-ci.md`; merged with `main` `8c4d89aca` (conflicts with #746 in three files).
- **Gates on the merged tree:** 313 targeted tests passed; `quality_gate.py` found 0.
- **Ledger:** no `/dev` run; written by the session, without sub-agents (effort and tier not known; recorded in 3-part `client/model/effort` form).
  - task=fast-tests-outside-ci agent=session route=claude/claude-sonnet-5-5/unknown fix-rounds=0 gates-first-pass=n
- **Not verified:** `tools/fast_tests.sh` was not run, so the full fast suite has not run on this tree. No independent review. The owner directed the merge without waiting for CI.

## 2026-12-14 — SQLite WAL Library & Coverage Migration (#717, merged `413fd2697` on 2026-12-15; `dev/migrate-coverage-library-db`, candidate `91ba6f743`, base `9fb8ef491`, merge tree `3af4cd33b`)
- **Scope:** Local SQLite WAL publication store (`src/deploy_workflow/credit_os/library_store.py`, stdlib-only, schema v1, `meta`/`runs`/`run_payloads`/`evidence_documents`/`run_cache`, UNC/Windows `GetDriveTypeW`/symlink/junction guards, bounded 128 MiB `_unpack`); incremental O(1) publisher (`update_library.py`, `store.py`, `scheduler.py`, `cpos_launch.py`) with per-run staged downloads, transactional rollback, and default `write_legacy_data_js=False` (`--legacy-data-js` opt-in); SQLite-first connected routes (`admission.py`, `library.py`, `library_evidence.py`, `run_metadata.py`, `screens.py`, `signal_companions.py`, `__init__.py`, `sources.py`, `coverage.py`, `coverage_engine/live_builder.py`, `live_market.py`) with transparent `data.js` read-only fallback, unconditional fail-closed live-only auto-bootstrap (zero writes in `read_only`/`synthetic`, dot-entry skip in empty workspaces, symlink/junction guards), single-scan `AdmissionFilter` threading, `deliverables.REVIEW` (O(1) `_run_publication` merge with PR #666), and saved-screen outage preservation; reproducible 150-run benchmark (`tools/benchmark_library_coverage_db.py`) and `tools/stress_test.py` SQLite sync.
- **Matched 150-run benchmark (`bench-before-150.json` on `0e44a8735` vs `bench-after-150.json` on `b8b7aabd0`, exact byte-identical HTTP payloads on all routes):** `data.js` opens `56 -> 0`; `state/*.json` opens `6,000 -> 600` (10.0×); `+1` publish download writes `2,265 -> 15` (151×); storage `36.3 MB -> 8.7 MB` (4.2×); `publish_plus_one` `12,365 -> 1,677 ms` (7.4×); `get_library_cold` `892 -> 379 ms` (2.4×); `get_library` `164 -> 48 ms` (3.4×); `get_evidence_search` `74 -> 4.8 ms` (15.3×); `get_snapshot_single_run` `121 -> 27 ms` (4.5×); `get_coverage_meta_warm` `149 -> 12.3 ms` (12.1×); `post_coverage_query_warm` `152 -> 7.5 ms` (20.3×); `post_coverage_query_cold_restart` `2,312 -> 296 ms` (7.8×).
- **Reviews & Dispositions:** Wave 0 `mx-advisor` folded; Wave A/B dual task reviews (`codex/gpt-6.2-sol/xhigh/ultrafast` + Antigravity `mx-precise` at `inherit`) APPROVED (root-cause `mx-autonomous` on `S3-prep` and `S1b`; `D-07` owner-accepted `S1b` `e921dd347` at 2-round cap with 3 non-blocking edge notes); Wave C switched to Gemini matrix (`D-08`) after Codex subscription limit (`Dec 20th, 2026`); `mx-precise` APPROVED `S4-cutover` (`9c5b43670`); whole-branch `mx-architect` (`adversarial-reviewer`), `mx-adversary`, and `mx-invariants` all APPROVED (`638585daf` / `3132956b3`, 0H/0M open); CI fix (`c9f29ec8f`, 69 test failures across 7 files) APPROVED by `mx-adversary` and `mx-precise` (0H/0M/0L); `origin/main` (`f49416275`) merge resolution (`27544e395`) APPROVED by `mx-precise` (0 findings, 8/8 SQLite vs legacy parity checks). PR-manager reviews (candidate `91ba6f743`, base `9fb8ef491`, merge tree `3af4cd33b`): Claude seat (`mx-architect`, Fable) re-check at `e5aa7d54a` PASS (0H/0M; closed stale index on live start and access-key IDOR fixed in `2b42931bf`; Lows L7–L9 parked); Neon xhigh ran three rounds, every High/Medium fixed test-first (`db_scoped` prior in `a901448c0`, empty-`library.db` window & run-summary overlay in `4fd4d5d1e` / `d6c55a6d9`, stale `issuerTerms` in `_current_record` in `91ba6f743`; synthetic-mode write non-issue; Neon Lows parked). Head `91ba6f743` was not re-reviewed by Neon; merged on owner's instruction ("merge 717 after the fixes", "merge 717 when green"). Named review gap: Codex PR combined pass 1 (usage limit).
- **Gates & Browser Proof (exit 0):** On pre-PR-manager head (`27544e395`): `tools/quality_gate.py --base origin/main` 0 findings; `--checks security` 0 findings (`bandit` ratchet, `pip-audit --strict`, `npm audit --omit=dev`, `bandit-baseline.json` untouched); `lint-imports` 5/5 kept; `tests/test_repo_rules.py` & `tests/test_gitleaks_tracked.py` pass; 293 CI-fix targeted tests + 984 S7/`pr_cleanup`/bootstrap/snapshot/delivery tests pass; `tools/stress_test.py --runs 12 --concurrency 8 --upload-mib 1 --swap-cycles 3 --fail-on-anomalies` 0 bad payloads; `npm --prefix web run proof:connected` 14/14 pass in Chrome 158 & Edge 159 (including S7 to-review & S3a expanding); live 150-run SQLite-only Chrome + Impeccable + a11y proof (`http://127.0.0.1:18765`, `data.js` absent) 4/4 journeys pass, 0 console/HTTP errors, 0 High/Medium UI/a11y findings. On candidate `91ba6f743` (clean merge tree `3af4cd33b` with `main` `9fb8ef491`): all 12 PR checks green in GitHub CI.
- **Ledger** (restored from #717 commits `002098061` and `f6f5f4bc0` via `4f86f36fd^1:VERIFICATION.md`; build waves recorded 1, 1, 2, 1, 2, 1, 1, 1, 2, 1, 0 fix rounds before CI/PR-manager fixes; Wave C/CI/merge routes originally wrote `gemini/mx-feature/pro/pro`, marked `not known`; whole-branch audit commits `638585daf`/`3132956b3`, 69-failure CI fix `c9f29ec8f`, `8d64fef05`, and the 4 PR-manager fix commits `2b42931bf`, `a901448c0`, `4fd4d5d1e`, `91ba6f743` spanned multiple tasks without a per-task breakdown, so per-task `fix-rounds` and unestablished `gates-first-pass` are `not known`, with `n` where CI failed):
  - task=db-s1a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s2adm agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s3prep agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s4bench agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s1b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s2a agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s2b agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s3wire agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast fix-rounds=not known gates-first-pass=not known
  - task=db-s4cutover agent=mx-feature route=not known fix-rounds=not known gates-first-pass=n
  - task=db-cifix agent=mx-feature route=not known fix-rounds=not known gates-first-pass=n
  - task=db-merge-main agent=mx-feature route=not known fix-rounds=not known gates-first-pass=not known
- **Not verified:** Native Windows host runtime (`GetDriveTypeW`, NTFS junctions/reparse points, `st_birthtime_ns`, `O_TEMPORARY` lock, `Smoke-test.ps1` in PowerShell); full weekly slow pytest suite; real 128 MiB payload allocation in `_unpack`; Codex PR pass 1 (usage limit); Neon xhigh re-review of final head `91ba6f743`; local runs of tests added in the last three PR-manager rounds (ran in GitHub CI on the PR merge ref only) and fast tests (removed 2026-12-15); parked Claude/Fable Lows L7–L9, Neon Lows, and owner-dispositioned `S1b` `D-07` edge notes.

## 2026-12-14 — Start when ready, part 3 (#732): no limit by default

- **Scope:** the default, its ruling and guide, the run page with several modules running, and the library's plan order. The owner accepted the trial below (D1120), which lifted the D1046 hold.
- **Reviews:** task reviews A and B, combined pass 2 (Gemini), `/code-review`, a security review by hand and the `mx-architect` pre-merge review, on `e1d535865` with the Resume change and `774ac1a27`. One Medium, tests only: Resume tests that assumed one module at a time. Fixed in `e036e4c99`. Combined pass 1 (Codex) did not run: named gap (D1046).
- **Ledger** (`n` where the first gate run failed or is not shown to have passed):
  - task=SWR-T4 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
  - task=SWR-T5 agent=mx-scaffold route=claude/claude-sonnet-5-5/low/standard fix-rounds=1 gates-first-pass=n
  - task=SWR-T6 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=2 gates-first-pass=n
- **Trial, 2026-12-14** (D1098: the `agy` command line on Gemini in place of Copilot; no metered charge): the real launcher at the default, Lite preset, on GoodRx (USD) and Telenet (EUR). In all four runs each module started within a second of its last upstream acceptance, with up to three at once. No run finished: the furthest had eight of ten modules accepted and Fundamental credit started. One stopped on a check refusal, three were ended by the owner. A later run reused accepted modules through the Resume code. Early runs whose prompts the client cut are not counted.
- **Merge with `f473ceace`:** no conflict. CP-5 audits (D653, off for every pathway) still run one at a time. 1,932 affected tests, the quality gate and `--checks security` pass.
  - task=SWR-T8 agent=mx-feature route=claude/claude-sonnet-5-5/medium/standard fix-rounds=0 gates-first-pass=n
- **Not verified:** Core downside and delivery in a live run above one module at a time; Copilot itself (several sessions on one seat, rate limits, real charges); the Windows runtime.

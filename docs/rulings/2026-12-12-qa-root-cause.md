# Ruling: QA root-cause programme (checks that test what they report; Codex host proof)

**Status:** Owner decisions, 2026-12-12, given in the coordinating Claude session, and the
coordinator's reversible rulings for the same programme. Recorded here by the coordinator so the
citations in code, `AGENTS.md` and `METHODOLOGY-REVIEW.md` point at a file in the repository.
**Date:** 2026-12-12
**Base:** `origin/main` at `53b6b4bbb`.
**Specification and plan:** `docs/superpowers/specs/2026-12-12-qa-root-cause.md`,
`docs/superpowers/plans/2026-12-12-qa-root-cause.md` (revision 3).

This record authorises no provider call and changes no cost cap. It authorises no paid issuer run
and selects no new method file: nothing under `docs/reuse/selected-methods/skills/` and no hash in
`manifest.json` changes (D-A10). Codex host sessions run on the subscription, and the engine makes
no provider call in them.

## Rulings this record amends

- `docs/rulings/2026-12-06-cp2a-downside-designation.md` is amended by D-C5: CP-2G's forecast
  inputs carry `rate_increase` restated over CP-2G's own forward cash interest, with
  `rate_increase_base`, and acceptance checks both. Its D1 to D3 otherwise stand.
- `docs/rulings/2026-11-13-appendix-and-routing-scope.md` and
  `docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md` are amended by D656: 14 of the 41 cut
  registers are written again (list below), and a Blocked module's gate register is exempt from
  scope cuts (D-A7(d)). The scope file itself is edited in slice S5; until that lands it reads as
  before.
- `AGENTS.md` gains a ninth exception to "Delivery adds no analysis" (D667, D-A13), below.

Decisions D679, D680, D689 and the S0b outcome were taken after the specification and plan were
approved (D673). Where they differ, this record governs and amends the specification and plan at
these points: D665/S0b (met by the base; S0b and AK-42 to AK-45 are not built), the driver's
no-retry row (D679 adds one retry for truncated reads only), the driver's bundle rule (D680
permission profile) and the ARCC case file list (D689). D702, D712, D718, D730 and D748, taken in S1,
amend the driver's Codex call and D-C6's second check as their rows below state.

## Owner decisions

D653 to D661 are recorded as the approved specification holds them; D665 to D670 are the owner's
words. None is reopened.

| ID | Decision |
| :--- | :--- |
| D653 | CP-5: hybrid (per-module audit after each module + one cross-module CP-5) behind a pathway flag; a limitation the audited module declared is never graded a fault; default stays end-of-run until a Codex re-test shows ≥80% precision of criticals. |
| D656 | Register scope: restore the 14 tied to confirmed faults (CP-2A T2DS.5; CP-3 T3.1, T3.4, T3B.2, T3B.5; CP-2G T2H.1, T2H.2, T2H.9; CP-5 T5.2, T5.4–T5.8) by default; ALSO run one Codex test case with all 41 restored to compare (quality and tokens). Needs an amending ruling file (this record). |
| D659 | Forecast: CP-2G states per facility repaid / refinanced / expires; Python follows it (also for undrawn availability after expiry); acceptance compares every published row (debt, cash, interest, FCF, leverage) between the module's tables and Python's figures. |
| D660 | Credit Score floors: keep CP-2's scores; add a check that flags a CP-2 Liquidity or Maturity profile score contradicted by CP-2D runway or CP-3C maturities, and label the proposed recommendation "to review". |
| D661 | Blocked upstream: engine adds a Blocked-producer notice quoting the consumer's own gate; acceptance refuses a consumer that neither restricts the dependent work nor declares Blocked. |
| D665 | "Add a small ledger slice first that admits Sol ultrafast (writers and xhigh review), then dispatch as you routed". Met by the base: slice S0b is not built (pre-flight step 2, below). |
| D666 | "Liquidity Strong/Good with CP-2D runway <12 months; Maturity Strong/Good with CP-3C maturities within 24 months above CP-2D's liquidity". The contradiction rule of D660. |
| D667 | "Yes: add a ninth exception line in AGENTS.md citing the new ruling (label + count-and-link marker, no other module's text drawn)". Written in S0. |
| D668 | "Yes, for this historical TDG case and the second issuer's retained inputs only; nothing else leaves the machine". The data rule for Codex host runs. |
| D669 | "also test using luna vs sol for per model cp-5" and "also compare luna at high effort". The per-module audit stage of the S9 re-test runs in three arms; the route choice for that stage goes to the owner with the numbers. |
| D670 | "TDG deep_credit_assessment; Caesars earnings_update (10-K, Q2 10-Q, release); ARCC covenant_refinancing (10-K + legal captures; the 10-K is supplied as text, D689)". Three test issuers: baselines on all three before any fix, finals on all three. D668's data rule extends to these three issuers' inputs. It replaces "ARCC or Ford Otosan". ARCC's inputs: see D689. |
| D673 | The owner approved the specification and plan at revision 3, with the plan's slices, routes, launch mode, ceiling (D-C16) and merge authority. Merges stay on the owner's word naming the PR, candidate and base. |
| D696 | (coordinator, taken) `tests/test_cpos_launch_host.py`: the AK-05 rows superseded by D-A12/D-C7 are removed and the AK-18 byte pin of `HOST_READING` is dropped; the swap property (the host paragraph replaces the live one in place) is kept, because D-C7 changes that paragraph's text. |
| D702 | Accept S1c's signature scan. Two scan gaps (a hand-deleted retry request paired with the first request; a deleted search-result text or turn 0 zeroing S1) and malformed forecast outputs are parked for the end batch and named in the S1 PR's Not verified line. |
| D712 | Live test on Codex 0.177.3: with `-s read-only` the D680 profile is ignored and a file under `/Users` was read. The driver's call carries no `-s`; the profile alone confines it and also blocks writes and network. The profile also denies `/private/var/folders` and `/var/folders`. The call starts with `--ignore-user-config`, `approval_policy="never"`, `web_search="disabled"` and apps, plugins, hooks, browser, computer use, multi-agent and the other listed features off. Amends D680. |
| D718 | The call adds `--ignore-rules` (the user's execpolicy allow rules can run commands outside the sandbox), and any `error` item in the call's events fails the call (Codex reports configuration warnings that way in `--json` mode). |
| D730 | The owner authorised one fix round beyond the two-round cap for the driver's event check. The profile also denies `/Volumes`. |
| D748 | D-C6's second check (L1) is a best-effort audit of the shell text in the call's events; the D712 profile is the enforcement of D668. Four evasions of L1 found in review (zsh `**/../`, a shell script after `sh -e -c` behind `nice` or `find -exec`, `..` through the `/etc` symlink, an output path that shares the bundle's name up to a space) reach only system files the profile leaves readable; they are parked for the end batch and named in the S1 PR's Not verified line. Amends D-C6. |
| D792 | (owner): an unverifiable shell construct in a Codex command is logged as unaudited and the call continues; positive evidence still fails the call; the permission profile is the enforcement (D748). |
| D812 | (owner): when the truncated-read retry (D679) is truncated again, the driver accepts the answer, logs `truncated_unresolved: true` on that call's record and in driver-log, and the module is excluded from scoring in that run like a compacted call (D-C9); the scorer reads the log field. |
| D822 | (owner): a path found only in a Codex command's text no longer fails the call; it is recorded as `outside_path_suspects` in the call record and driver-log, and the call continues. A call fails only on output evidence (a denied read or operation-not-permitted line under the D792 rules, or output naming a path outside the bundle) and on the existing non-text failures. |

D656's 14 registers (D-C4): CP-2A T2DS.5; CP-3 T3.1, T3.4, T3B.2, T3B.5; CP-2G T2H.1, T2H.2,
T2H.9; CP-5 T5.2, T5.4, T5.5, T5.6, T5.7, T5.8. The all-41 comparison is one Codex host run
(C41) whose scope file is written into the run folder and never merged (D-C13).

D666's rule in full: a CP-2 Liquidity score of Strong or Good is contradicted when CP-2D writes a
runway under 12 months; a CP-2 Maturity profile score of Strong or Good is contradicted when CP-3C
writes maturities inside 24 months above CP-2D's written liquidity. A contradiction labels the
proposed recommendation `proposed · to review` and shows the two figures used. No score is changed
and no recommendation is recomputed (D660).

## The ninth exception (D667)

Delivery may label a proposed recommendation "to review" when the D666 comparison finds a
contradiction, showing both figures, and may show on a module page a count of downstream audit
findings, by severity, with a link to them on the Validation & review page. It draws no other
module's text (D-A13).

## Coordinator rulings (reversible; redirect by ID)

| ID | Ruling |
| :--- | :--- |
| D-A1 | `search_source`: the tool text states that the query is matched as one literal phrase, case-insensitive, at most 20 excerpts in page order. On "no hits" for a query of two or more words the tool runs a tokenised all-words page search and returns those pages marked `all words on page, not as a phrase`. CP-DR and CP-NEWS may record "unresolved" only after both searches. |
| D-A2 | Replay: a manifest whose sources include a retained answer's own sha is refused. `RetainedHandoff` records the origin request's source set, read from the origin request file, and that set is compared; self-declared hashes prove nothing. |
| D-A3 | Checks: a presence-only check is recorded "present", never "agreed". One gap cell no longer voids a register's column check. The false "removed N sourced value" alert is fixed. |
| D-A4 | `rate_increase` is defined as the increase over CP-2G's own forward cash interest (base and check: D-C5). The repair text "restate … from Python's computation" (`src/deploy_workflow/owners/cpos_launch.py:3318-3326`) is removed. |
| D-A5 | Compaction: a module whose context was summarised is refused or disclosed, in its handoff's limitations and in delivery. `gpt-6.2-sol` is added to `TOKEN_LIMITS` from measured metadata only. |
| D-A6 | Upstream carry check: every required producer except CP-0 is cited in at least one Basis line; a Blocked producer's status is named in Limitations. |
| D-A7 | Instructions: (a) the upstream re-anchor rule is visible text, not a comment; (b) "Missing/Blocked → stop" in 16 methods is replaced by the corrected line; (c) a basis rule for ratios and thresholds in CP-2A, CP-2D, CP-3C, CP-6 and CP-2's scorecard; (d) a Blocked module's gate register is exempt from scope cuts; (e) CP-2A "Connection notes" are not sent; (f) CP-4's EDGAR instruction matches its tools; (g) methods stop naming upstreams that cannot be routed or that are inverted (D-C12). |
| D-A8 | Delivery: (a) module status from the handoff, Blocked shown Blocked, never "candidate"; (b) delivery accepts every posture value the CP-6 method defines (D-C1); (c) the call band is withheld with a reason when there is no canonical posture line; (d) module pages flag downstream audit findings; (e) the scope line names the model that wrote each handoff; (f) Sources "Document date" is filled when the document states it. |
| D-A9 | Dropped from this programme by D-C2. It read: a pre-launch check refuses campaign instructions that contain answer-key values. |
| D-A10 | Method files under `docs/reuse/selected-methods/skills/` keep their bytes and manifest hashes. Every instruction change is made where the block is sent (`src/deploy_workflow/owners/cpos_launch_methods.py`, `src/deploy_workflow/owners/cpos_launch_prompts.py`), as `trim_method` already does, the route ruling `2026-12-06-cp2a-downside-designation.md` took ("a change to its prompt and not its method"). `CPOS_REGISTER_SCOPE.md` is project-written and is edited. |
| D-A11 | Each new acceptance check runs only on instructions that carry its contract marker (the pattern of `Cash conversion contract G29 v1`). A retained run resumed on old instructions is judged as it was. |
| D-A12 | Host mode covers every module of the run's pathway. CP-DR and CP-NEWS get no web tool in a host session and record gaps as a live run does with web lookup off. `--prior` is accepted, so the Changes page can be proven. The seven-module set `layer1-cp2` stays. |
| D-A13 | D-A8(d) draws a marker only: a count by severity and a link to the Validation & review page. It draws none of CP-5's sentences on another module's page, because `AGENTS.md` says text written for another module is drawn nowhere. D667 records it, with D660's label, as the ninth exception in `AGENTS.md`. |
| D-A14 | A host run's writer is what the launching session declares (`--host-writer`), shown as "declared by the host session". The launcher cannot observe it. |
| D-C1 | Delivery accepts every value the CP-6 method defines: the six sizing postures and the eight action-bias values. An unknown value withholds the call with a stated reason, never "pending". |
| D-C2 | D-A9 (campaign pre-launch check) is dropped: the campaign files were hand-written outside the repository and no launcher exists. It is parked in the end batch. S10 is the end batch of Lows only. |
| D-C3 | Final-run pass rule: every K-fault whose cause a slice fixed is absent; a fresh reviewer's sampled audit finds no new High or Medium; the CP-6 reading score is at or above the B0 baseline on the 55-item list; the scan signatures for fixed causes (carry 0-cite, presence counted as agreed, forecast row mismatch) are zero. |
| D-C4 | D656 covers 14 register ids; "14" is stated everywhere. |
| D-C5 | (H1) CP-2G's forecast inputs block carries `rate_increase`, restated over CP-2G's own forward cash interest, and `rate_increase_base`, the forward cash interest it used. Acceptance checks that (1 + `rate_increase`) × `rate_increase_base` equals CP-2A's stressed interest within rounding, and that the base equals CP-2G's forward interest operand. This amends `docs/rulings/2026-12-06-cp2a-downside-designation.md`; S0 names it as amended. |
| D-C6 | (H2) D668 is enforced, not stated: the driver refuses a bundle file outside the run's pinned set, and check L1 scans each call's Codex `--json` events for any file path outside the bundle and fails the run. `-s read-only` stops writes, not reads. |
| D-C7 | (H3) S1 extends `HOST_READING` to every tool a host session lacks: `search_source`, `calculate`, `read_pages`, `web_search` and any other the built-instruction dump names (`sec_efts_search` and `signal_search` are named at `src/deploy_workflow/owners/cpos_launch_prompts.py:425`). One key row per tool. |
| D-C8 | (M4) S9 owns the re-test harness, with model, effort and tier set per stage. Frozen handoffs are fed as stage inputs, not through launcher replay, so the replay refusal of S3 does not apply. Live-test Codex calls are test runs, not dispatches: they run outside the dev ledger and are logged in the run record with requested and observed model and tier. |
| D-C9 | (M5) The driver logs token and compaction events from `--json`; check L5 fails a call whose context Codex compacted. |
| D-C10 | (M7) The visible re-anchor wording drops `run_id`: no handoff carries it. It keeps the datapoints and the period. |
| D-C11 | (M6, M8) Missing key rows are added (plan). S5 depends on S2. S7 lands before S8. S3 owns no `cpos_launch*.py` file: the Blocked-producer notice moves to S5, which owns the instruction text it quotes, so the quoted gate sentence is the one S5 leaves. |
| D-C12 | (M9) Into S5: CP-2G's instructions name CP-2, CP-2A and CP-2D as producers and tell it to use CP-2D's bridge (A1); CP-4's transport no longer forces a compliance label on incurrence and stress rows, which may read `Not tested: <reason>` (cp3d F3, a prompt cause). |
| D-C13 | (M10, M11) S7 has a fixture-backed `proof:connected` capture showing the label. The 41-register variant is generated by S1's driver into the run folder at test time and is never merged. |
| D-C14 | (M12, Lows; its S0b parts lapse with pre-flight step 2) S0b is restated against `tools/dev_ledger.py:649-690` and the attempt role at `:915`. S6 adds `mutmut` (pre-approved) to the dev dependencies and `uv.lock`; mutation also runs on the sensitive files of S0b, S3 and S9. Tiers are written with the ledger's ids everywhere (`default`, which the coordinator calls standard; `fast`; `ultrafast`); the driver maps `fast` to Codex `priority`. Each `VERIFICATION.md` write trims the oldest entries to stay under 1,000 lines. |
| D-C15 | Riskiest assumption (a Codex host session behaves as a live run does): B0 on TDG is also scored beside the retained live TDG handoffs of the Sol medium run on K1–K22, so host-against-live drift is measured, not assumed. |
| D-C16 | (D670) Ceiling: 14 host runs (11 planned, 3 kept for a rerun after a driver or Codex failure only), 1,100 Codex host calls, ten days. Expected values for Caesars and ARCC are written from the filings by a reviewer who did not build the fixes, and frozen before that issuer's B0 output is read. |

## Rulings taken during pre-flight

| ID | Ruling |
| :--- | :--- |
| D679 | The Codex host driver pre-splits sources into pages of at most 8 KB. Any command output above 9.5 KB counts as a truncated read. A call whose truncated span is never re-read fails and is retried once. Probe: a `cat` of about 20 KB returned UNSEEN for a middle row while Codex's event log held the full output, so the event log does not show what the model saw. For a truncated read only, this one retry stands beside the plan's driver rule of no retry of its own. |
| D680 | D668 is enforced by a Codex filesystem permission profile: the root is readable, `/Users` and `/private/tmp` are denied, and the bundle is readable. The event scan of D-C6 (check L1) stays as a second check. |
| D689 | ARCC's 10-K PDF is encrypted and `prepare()` refuses it ("Encrypted PDF: supply an authorized decrypted copy"). The ARCC case drops the PDF and uses its existing text extraction `annual-pages.txt`, plus `base-lines.txt`, `supplement-lines.txt` and the legal captures; `prepare()` accepts the folder without the PDF. Taken 2026-12-12. |

Pre-flight step 2 (dispatch routes): no route was refused, so slice S0b is not built and
`tools/dev_ledger.py` is unchanged. `tools/dev_dispatch.py` requires Sol at `ultrafast`; Codex
`model/list` shows `gpt-6.2-sol` with tiers `priority` and `ultrafast`, and `gpt-6-luna` with
`priority` only. D665 is met by the base. The specification's "Ledger admission (S0b)" contract
and answer-key rows AK-42 to AK-45 are not built.

## Limits

- Offline record only: no host run, test or model call is made by this slice.
- Each new acceptance check runs only on instructions carrying its contract marker (D-A11); a
  retained run resumed on old instructions is judged as it was.
- A host run is labelled "Host session · no independent QA" and is not live model success under
  `AGENTS.md`.
- D653's flag becomes the default only by a later owner ruling on the re-test result (D669).

## Amendment (2026-12-16 — layer-end handoff quality checks)

When D653's pathway flag enables a new hybrid run, it pins one audit per nonempty
methodology layer (`CP-5QL1` through `CP-5QL4`). Each audit reads its layer's accepted
handoffs and permitted issuer sources. It inherits their Signal authority and receives
no News Pack view, research tools or Blocked-producer notices in live execution or resume.
The final CP-5 reads every audited module and audit. Older hybrid manifests keep their
per-module instructions, pricing and serial execution. The D653 hold remains in effect.

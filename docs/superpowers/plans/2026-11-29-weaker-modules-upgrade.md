# Implementation Plan — Weaker Modules Upgrade (`CP-DR`, `CP-1C`, `CP-3`/`CP-3D`, `CP-8`)

Date: 2026-11-29 (Rev 2 — updated after `mx-advisor` critique)
Spec: `docs/superpowers/specs/2026-11-29-weaker-modules-upgrade.md`
Base: `origin/main` (`71e13372e`, PR #190)
Worktree / Branch: `feat/weaker-modules-upgrade`
Target window: Week 1 post-launch (do not merge ahead of Monday 9:00 AM deployment sprint)

---

## 0. Execution, Coordinator & Governance Rules

- **Dev-Coordinator Prerequisites (`AGENTS.md:119-123`, `GEMINI.md:19`):**
  - Present the exact Spec + Plan approval card (scope, slices, caps, permitted model routes, owner merge authority) before dispatching builders.
  - Record all task/review/gate events in the shared primary-checkout SQLite ledger `.superpowers/dev.sqlite` via `tools/dev_ledger.py` (`client="gemini"`, `unmetered=true`).
  - Write per-task briefs under `.superpowers/sdd/weaker-modules-upgrade/` (gitignored, never committed).
- **PR Size Discipline (`≤ 800` changed lines excluding fixtures/lockfiles):** Deliver as **6 focused sequential PRs** (`PR 1a`, `PR 1b`, `PR 2`, `PR 3`, `PR 4a`, `PR 4b`) so no PR breaches the line cap. No PR merges without explicit owner authorization.
- **Repo Rule Pre-Checks (`tests/test_repo_rules.py`):**
  - `VERIFICATION.md` is currently **943 lines** (CI gate requires `< 1,000` lines). Trim oldest entries at PR 1a and before any subsequent PR that would approach 1,000 lines.
  - `AGENTS.md` is currently **162 lines** (CI gate requires `< 201` lines). Keep PR 4a's CP-8 amendment concise.
- **No Paid Calls During Build:** All tasks use recorded/synthetic fixtures, fake HTTP/search transports, and fake Copilot adapters. Live proof (1 Public + 1 Private issuer) happens only after PR 4b passes offline gates and under Ruling R3.
- **Subagent Routing (`GEMINI.md` — project rules take precedence over global):**
  - `mx-scaffold` (`Model: "flash"`): mechanical fixtures, `.importlinter` entries, schema boilerplate.
  - `mx-feature` (`Model: "flash"`): **all** implementation and bug fixes (sensitive code included), plus PR drafts and scoped re-reviews of small fixes.
  - `mx-precise` (`Model: "pro"`, read-only): default per-task reviewer.
  - `mx-invariants` (`Model: "pro"`, read-only): ordering, concurrency, resume, and state-transition review (`PR 1b`, `PR 4a`).
  - `mx-adversary` (`Model: "pro"` or `"inherit"`, read-only): mandatory security review on sensitive PRs (`PR 1a`, `PR 1b`).
  - `mx-architect` (`Model: "pro"`, read-only): whole-branch `adversarial-reviewer` before each PR merge.
  - `browser` (`Model: "flash"`): live Chrome acceptance proof + Impeccable critique on every analyst-visible UI PR (`PR 1b`, `PR 3`, `PR 4b`).
- **Per-Task Brief Invariants:** No stub/fake standing in for real behaviour; no catch-all hiding failures unless documented & logged; immutable independent answer key + comparison not weakened by implementer; causal failing test first for bug fixes; closing `Not verified:` line.
- **Required Test Strength & Finish Order per PR:**
  1. `uv run python tools/quality_gate.py --base origin/main` + `tests/test_quality_gate.py` (`.importlinter`) + `tests/test_repo_rules.py`
  2. Targeted `pytest` + `hypothesis` property tests on changed deterministic financial math (`PR 2`, `PR 3`, `PR 4a`) + `mutmut` on changed sensitive security/math modules (`PR 1a`, `PR 2`, `PR 3`, `PR 4a`)
  3. Frontend gates (`npm --prefix web run typecheck / lint / format:check / unused / duplication / build` + `vitest` + `fallow`) and live Chrome + Impeccable critique on UI PRs (`PR 1b`, `PR 3`, `PR 4b`)
  4. `confidence-review` → `rewrite-tournament` (post-edit on nontrivial changed functions) → `/sweep refactoring discover changed-update` → `mx-architect` whole-branch review → coordinator updates `VERIFICATION.md` (< 1,000 lines).

---

## PR 1a — `CP-DR` Search Client, Pre-Flight Leak Blocker & Subprocess PDF/Open Fetch

**Pre-condition:** Owner confirms Ruling R1.
**Risk Class:** Sensitive security code → `mx-precise` + `mx-adversary` per task.

### Task 1a.1 — Search API Client, SEC EFTS & Universal Pre-Flight Leak Blocker
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `mx-adversary` (`pro`)
- **Files:**
  - New `src/deploy_workflow/research/websearch.py` (Brave & Tavily stdlib HTTPS via `webfetch.py`, `MAX_SEARCHES = 16`, graceful `search_api_unconfigured`)
  - Edit `src/deploy_workflow/model/redact.py` (register `CREDIT_OS_SEARCH_API_KEY`)
  - Edit `src/deploy_workflow/model/handoff.py` (upgrade `flag_search_queries` + `_flag_url` into universal pre-flight `check_outgoing_query` gating `web_search`, `sec_efts_search`, `sec_company_search`, AND `fetch_page` URLs; detect uploaded filenames/stems ≥ 2 non-stopword chars, private numeric figures including 3-digit & decimal numbers from private financial tables excluding bare years 1900–2100 and counts 0–99, and URL-encoded forms; omit raw blocked strings from `events.jsonl` and error replies)
  - Edit `src/deploy_workflow/research/weblookup.py` (add `sec_efts_search` via `efts.sec.gov/LATEST/search-index` reusing SEC User-Agent & pacing; add injectable read-only `signal_search` callback on `Runtime` — zero import of `deploy_workflow.signal`)
- **Answer key & tests (`tests/test_cpdr_websearch.py`):**
  - Independent fixture payloads for Brave, Tavily, SEC EFTS, and injected Signal callback.
  - Adversarial leak probes across all 4 outbound tools (`web_search`, `sec_efts_search`, `sec_company_search`, `fetch_page` query string): filename stem, `425`, `12.375`, `4.75`, URL-encoded `%34%32%35`, bare year `2025` (allowed), private issuer name (allowed). Assert **0 HTTP bytes sent** when blocked and **0 leaked tokens** in `events.jsonl`.
  - Unset `CREDIT_OS_SEARCH_API_KEY` → clean `search_api_unconfigured`; EFTS & Signal callback still work.
  - `mutmut` on pre-flight leak blocker predicates.

### Task 1a.2 — Open Public Fetch (URL Provenance + Redirect Denylist) & Subprocess PDF Extractor
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `mx-adversary` (`pro`)
- **Files:**
  - New `src/deploy_workflow/research/web_denylist.json` (junk/forum/social denylist)
  - New `src/deploy_workflow/research/pdf_extract.py` (isolated subprocess CLI invoked via `subprocess.run([sys.executable, "-m", "deploy_workflow.research.pdf_extract"], timeout=15)` with POSIX `RLIMIT_AS` / `RLIMIT_CPU` memory/CPU bounds; caps `MAX_PDF_BYTES = 5_000_000`, `MAX_PDF_PAGES = 150`, `MAX_TEXT_CHARS = 2_000_000`)
  - Edit `src/deploy_workflow/research/webfetch.py` & `weblookup.py`:
    - Enforce URL provenance on `fetch_page`: only URLs returned in this run by `web_search` / `sec_*` / `signal_search`, OR `web_allowlist.json` / `web_hosts`.
    - Re-check `web_denylist.json` + SSRF public-IP DNS pinning on **every redirect hop** in `webfetch.py`.
    - Repurpose `web_allowlist.json` as `trust_tier = "tier1_primary" | "tier2_open"` in `<run>/web/index.json` while keeping `load_domains()` intact (`tests/test_weblookup.py` updated cleanly).
    - Dispatch `application/pdf` bodies to subprocess `pdf_extract.py`, retaining SHA-256 + neutralised text; return `Refused("pdf_unreadable" | "pdf_timeout" | "pdf_memory_limit")` on failure.
- **Answer key & tests (`tests/test_cpdr_open_fetch_pdf.py`):**
  - Unprovenanced arbitrary URL → refused before network; redirect from allowed URL onto `127.0.0.1`, `169.254.169.254`, HTTP, or denylisted domain → refused.
  - Valid multi-page synthetic PDF → exact ground-truth extracted pages + SHA-256 retained.
  - Hostile PDF probes: > 5 MB, > 150 pages, corrupt bytes, encrypted PDF, simulated memory/timeout kill in subprocess → clean `Refused`, parent process unaffected.

---

## PR 1b — `CP-DR` Copilot Wiring, 2-Pass Loop & Start Run Disclosure UI

**Depends on:** PR 1a.
**Risk Class:** Sensitive orchestration/privacy + analyst-visible UI → `mx-precise` + `mx-invariants` + `mx-adversary` + `browser` Chrome proof + Impeccable critique.

### Task 1b.1 — Copilot Host-Search Wiring, Signal Injection & 2-Pass Persisted Depth Gate
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `mx-invariants` (`pro`) + `mx-adversary` (`pro`)
- **Files:**
  - New `src/deploy_workflow/research/plan.py` (`ResearchPlan` Pydantic schema, 4–6 diligence questions, bear-case flag, peer flag)
  - Edit `src/deploy_workflow/model/handoff.py`:
    - Add distinct `host_web_search: bool` flag (separate from legacy OpenAI `hosted_search` so `weblookup.web_handoff_issues(..., hosted_search=False)` NEVER skips `_unfetched` / URL retention checks and Copilot never charges OpenAI's `$0.16/turn` `web_search_usd`).
    - Enforce `read_cap` on `web_search` / `sec_efts_search` / `signal_search` outputs.
    - Add `write_research_plan` tool writing `<run>/live/modules/<digest>/research_plan.json`.
    - Add persisted `_DepthTracker` reconstructed from `<run>/live/modules/<digest>/` artifacts: checks every planned question has ≥ 1 read source (or logged search-attempted gap) and ≥ 1 explicit bear-case/contrary query; grants **1 dedicated depth pushback slot outside `MAX_WRITES = 3`** so format/prose repairs are not starved.
  - Edit `src/deploy_workflow/owners/cpos.py`, `cpos_launch.py`, `inbox/runs.py`:
    - Enable `host_web_search` on Copilot configs; pass `--signal-root` from `inbox/runs.py` → `cpos_launch.py` and inject read-only `?mode=ro` SQLite story callback (Layer 1/2 → Layer 4, verified by `.importlinter`).
    - Update `cpos_launch.py:1735-1739` (no OpenAI search hold on Copilot host search) and `cpos_launch.py:2429-2430` (`_web_line`).
  - Edit `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK` 2-pass `CP-DR` instructions; `docs/reuse/selected-methods/` untouched) + `docs/rulings/` (signed Ruling R1).
- **Answer key & tests (`tests/test_cpdr_two_pass.py`):**
  - Fake Copilot scripted sessions: (a) model tries to finish after 1 shallow search → 1 dedicated depth pushback with missing question IDs (confirming `MAX_WRITES = 3` remains intact for subsequent repairs); (b) model cites search snippet without `fetch_page` → rejected by `_unfetched` (`hosted_search=False`); (c) model reads sources + bear-case query → accepted; (d) resume reconstructs `research_plan.json` and `_DepthTracker` from disk deterministically; (e) concurrent WAL read-only `signal_search` against live SQLite writer succeeds without write locks.

### Task 1b.2 — Start Run External-Search Disclosure Update (`ReviewSheet.tsx`)
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `browser` (`flash`, Chrome + Impeccable)
- **Files:**
  - Edit `src/deploy_workflow/run_start/submissions.py` (`copilot_search` availability & configured Search API provider metadata)
  - Edit `web/src/pages/connected/start/ReviewSheet.tsx` (`LeavesTheBuilding` disclosure updated to state the actual configured host Search API provider + SEC EDGAR + public HTTPS fetching rather than hardcoded `"OpenAI's search"`).
- **Answer key & tests:**
  - Backend summary tests + Vitest `ReviewSheet` tests + **live Chrome acceptance proof** driving Start Run on candidate build for public and private cases + Impeccable critique on rendered state.

---

## PR 2 — `CP-DR` → `CP-1C` Valuation Peer Pack (`TDR.6` + `TDR.7`) & Comparability Guards

**Depends on:** PR 1b.
**Risk Class:** Financial arithmetic & CP-OS register contracts → `mx-precise` + `hypothesis` + `mutmut` + `mx-architect`.

### Task 2.1 — Extend CP-OS `CP-DR` Peer Pack (`TDR.6` Valuation + `TDR.7` Precedent M&A)
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`)
- **Files:**
  - Edit `src/deploy_workflow/research/weblookup.py` (`_TDR6_ROW` expanded from 5 to 9 operands: `revenue`, `ebitda`, `debt`, `interest`, `ffo`, `cash`, `market_cap`, `enterprise_value`, `ev_ebitda`; add `_TDR7_ROW` validator verifying retained source, cutoff date, trust tier, and verbatim quote). **Do NOT edit legacy `deploy_vii` `research/peers.py` or `owners/cp1c.py`.**
  - Edit `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK` `PEER_PACK_BLOCK`, `PEER_READER_BLOCK`, and auto-inclusion of precedent-M&A discovery in Pass 1 for private cases when `CP-1C` runs).
  - Update `tests/test_cpos_register_scope.py` & `tests/test_cpos_launch.py` expectations cleanly.
- **Answer key & tests (`tests/test_cpdr_peer_pack_valuation.py`):**
  - Public issuer `TDR.6` valuation rows + private issuer `TDR.7` news-sourced M&A multiples + post-cutoff deal (`later-event` rejected/flagged) + missing multiple (`Not supplied`, never `0`) + unfetched `TDR.7` URL rejected.

### Task 2.2 — `CP-1C` Dual-EV Separation, Cross-Check & Comparability Enforcement
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`)
- **Files:**
  - Edit `src/deploy_workflow/method_scripts_cp1c.py`:
    - Scope `_series` (`lines 176-195`) by benchmark table (`T4.8` vs `T4.9`); key `T4.6` / `T4.10` lookups by `(metric, benchmark_source)` so Trading vs Transaction multiples never overwrite each other; stop stripping `"trading"` asymmetrically in `_GENERIC` (`lines 470-472`).
    - Enforce separate `T4.10` Implied EV rows for `T4.8` (Public Trading) vs `T4.9` (Precedent M&A); refuse blended pools.
    - Cross-check `EV = market_cap + debt - cash` and `EV / ebitda` when all components are present for one peer/period (flagging discrepancies beyond rounding slack).
    - Enforce comparability flags in `T4.2`/`T4.5` (IFRS 16 vs US GAAP, adjusted vs reported EBITDA, fiscal period end lagging issuer `CP-1` LTM end date by > 6 months → cannot be unqualified `Comparable`) + Tier-2 source-tier note for press-reported deal multiples.
  - Edit `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK` `CP-1C` rule).
- **Answer key & tests (`tests/test_method_scripts_cp1c.py`):**
  - Causal tests: blended `T4.8+T4.9` row rejected; separate Trading + Precedent rows matching `peer_statistics.py` passed; silent IFRS/GAAP or >6-month lag marked `Comparable` rejected; private `T4.9`-only EV + Tier-2 note passed.
  - `hypothesis` property tests for `EV` identity & quantile/implied-EV monotonicity + `mutmut` on new check branches.

---

## PR 3 — `CP-3` / `CP-3D` Deterministic Math Gate, Dual-EV Recovery & Start Run RV Banner

**Depends on:** PR 2.
**Risk Class:** Financial calculation accuracy + analyst-visible UI → `mx-precise` + `hypothesis` + `mutmut` + `browser` Chrome proof + Impeccable critique + `mx-architect`.

### Task 3.1 — Wire `method_scripts_cp3d.py` (`bond_analytics.py` + `30/360` & Signed/Negative Spreads)
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`)
- **Files:**
  - New `src/deploy_workflow/method_scripts_cp3d.py` (Layer 5; add to `.importlinter` Layer 5 and import at bottom of `src/deploy_workflow/method_scripts.py`).
  - Loads untouched SHA-256-verified `bond_analytics.py` for default `ACT/365F` semiannual coupon-date non-negative instruments; adds deterministic Layer-5 `Decimal` verification for `30/360` US HY conventions, dated settlement with accrued interest, and signed/negative yields & spreads; emits explicit `Outcome(..., status="not checked", reason=...)` whenever required conventions/recovery inputs are unstated.
  - Edit `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK` `CP-3D` convention disclosure note).
- **Answer key & tests (`tests/test_method_scripts_cp3d.py`):**
  - Independent hand-computed bond fixtures: par bond (`ACT/365F`), US HY `30/360` callable bond above call price (`YTW = YTC < YTM`), distressed bond, negative-yield EUR benchmark / negative spread bond, deliberate 50 bps YTW error → rejected, unstated recovery → explicit `not checked` (never silent pass).
  - `hypothesis` property tests (price-yield inverse monotonicity, `YTW <= YTM`) + `mutmut` on `method_scripts_cp3d.py` + `.importlinter` test.

### Task 3.2 — `CP-3` Dual-EV Recovery Waterfall Rule
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`)
- **Files:**
  - Edit `src/deploy_workflow/method_scripts_cp3.py`, `src/deploy_workflow/method_scripts_cp3_ev.py` (`_t410_row` selects explicitly anchored EV row: `T4.8` Public Trading primary, else `T4.9` Precedent Transactions fallback; no `_NotChecked` collision when two populated `T4.10` rows exist), and `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK`).
  - Require an explicit `Alternative EV sensitivity` row/note whenever both `T4.8` and `T4.9` EVs exist in `CP-1C`, stating whether the alternative EV moves the fulcrum security.
- **Answer key & tests (`tests/test_method_scripts_cp3.py`, `tests/test_method_scripts_ev_copy.py`, `tests/test_cpos_launch.py`):**
  - Public+Precedent `CP-1C` upstream where Precedent EV shifts fulcrum → missing sensitivity rejected; accurate sensitivity accepted. Private Precedent-only `CP-1C` → waterfall anchored to Precedent EV accepted.

### Task 3.3 — Start Run Sector RV Pre-Submit Readiness Banner (`TODO` #26 UI Side)
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `browser` (`flash`, Chrome + Impeccable)
- **Files:**
  - Edit `src/deploy_workflow/run_start/service.py` & `submissions.py` (expose pre-Submit `sector_rv` inspection state on `/reading` and `/summary`: `replay_warning`, `maintained_refresh_pending`, `refresh_configured`, `observation_dates`; never fabricate pre-launch `refresh_time`).
  - Edit `web/src/pages/connected/start/DocumentsStep.tsx` & `ReviewStep.tsx` (render clear status banner from approved component libraries in `GEMINI.md:23`: explicit warning when test replay is selected on a live run; clear pending-refresh status for maintained formula workbook).
- **Answer key & tests:**
  - Backend `/reading` & `/summary` tests + Vitest tests + **live Chrome acceptance proof** driving Start Run with (a) replay workbook and (b) maintained formula workbook + Impeccable critique on rendered state.

---

## PR 4a — `CP-8` Multi-Run Engine (`cpos-changes/4`), Resume Pinning & Checker

**Pre-condition:** Owner confirms Ruling R2 (`AGENTS.md` CP-8 amendment & `--prior` interaction).
**Risk Class:** Ordering/resume invariants + exact `Decimal` longitudinal series → `mx-precise` + `mx-invariants` + `hypothesis` + `mutmut` + `mx-architect`.

### Task 4a.1 — `find_viable_priors`, `cpos-changes/4`, Resume Pinning & `_cp8_hold`
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `mx-invariants` (`pro`)
- **Files:**
  - Edit `src/deploy_workflow/changes.py`:
    - Add `find_viable_priors(...)` returning all admitted viable prior runs chronologically (capped at `MAX_HISTORY_RUNS = 25` with explicit `overflow_count`; corrupt/unreadable runs logged in `skipped`).
    - Emit `cpos-changes/4` (add to `PACK_SCHEMAS`, backward-compatible with `/2` and `/3`): preserve all `/3` fields + add `run_history` (using actual `CP-2` `confidence` & ruled `scorecard_avg`, never inventing an overall `CP-2` credit score), `measure_series` (exact `Decimal` strings, `null` for missing on `earnings_update`/`credit_screening`, never `0`), `limitations_history`, `overflow_count`.
  - Edit `apps/issuer-library/update_library.py` (accept `cpos-changes/4` via `PACK_SCHEMAS`).
  - Edit `src/deploy_workflow/owners/cpos.py`, `cpos_launch.py`, `cpos_custom.py`:
    - Pin full frozen `prior_runs: tuple[PriorRun, ...]` + hashes in `HandoffPlan` / `workflow.json` at launch for resume determinism; pin full raw handoffs under `prior/<module>.md` for the immediate base run only.
    - Include serialized `changes.json` bytes in `_cp8_request_bytes` (`_cp8_hold`) and update `cpos_custom.py:165-166` estimates so 25-run packs never overflow context or misprice budget holds.
- **Answer key & tests (`tests/test_changes_multi_run.py`):**
  - 4-run chronological synthetic issuer (`lite` → `earnings_update` [no `CP-1` Net Debt → `null`, not `0`] → `full` → current `full`), plus 1 corrupt run (skipped) and 1 post-`as_of` run (excluded).
  - Resume determinism probe: add a 5th completed run after launch before resuming → resumed `CP-8` still uses the exact pinned 4-run set.
  - 25-run stress fixture verifying `_cp8_hold` fits comfortably within budget and `overflow_count` triggers at run #26.
  - `hypothesis` property tests for `Decimal` pairwise deltas and missing-vs-zero invariants + backward-compatibility tests for `/2` and `/3`.

### Task 4a.2 — `CP-8` Multi-Run Prompt, `changes_check.py` & `AGENTS.md` Ruling
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`)
- **Files:**
  - Edit `src/deploy_workflow/owners/cpos_launch_prompts.py` (pre-`METHOD_MARK` `CP-8` instruction adding **`Cross-run trajectory & summary`** across all viable prior runs with explicit pathway labels).
  - Edit `src/deploy_workflow/changes_check.py`:
    - Extend `_evidence(pack)` (`lines 848-863`) to index `measure_series` and `run_history`.
    - Allow explicit dated cross-run `Basis:` citations (`Cross-run trajectory (<as_of>, <pathway>)`).
    - Enforce accounting for every run in `run_history` (no dropped viable runs) and verify cited historical figures & directions against `changes.json`.
  - Edit `AGENTS.md` (concise CP-8 amendment keeping file `< 201` lines; verify `tests/test_repo_rules.py`) + record Ruling R2 in `docs/rulings/`.
- **Answer key & tests (`tests/test_changes_check_multi_run.py`):**
  - Causal probes: omitted middle run → rejected; hallucinated historical figure → rejected; misattributed pathway scope → rejected; valid 4-run handoff → accepted. `mutmut` on new `changes_check.py` predicates.

---

## PR 4b — Connected `Changes.tsx` Longitudinal History UI

**Depends on:** PR 4a.
**Risk Class:** Analyst-visible UI → `mx-precise` + `browser` live Chrome offline-fixture proof + Impeccable critique + `mx-architect`.

### Task 4b.1 — `publishedReport.ts` & `Changes.tsx` Multi-Run Trajectory View
- **Agent:** `mx-feature` (`flash`) → Review: `mx-precise` (`pro`) + `browser` (`flash`, Chrome + Impeccable)
- **Files:**
  - Edit `web/src/pages/connected/publishedReport.ts` (`comparisonForRun` updated for `cpos-changes/4` cross-pathway base runs while preserving exact `asOf` and schema validation).
  - Edit `web/src/pages/connected/report/Changes.tsx` + new `web/src/pages/connected/report/changes/RunTrajectory.tsx` (chronological run summary + metric trajectory chart/table from approved libraries in `GEMINI.md:23`, one trace control per row/figure, zero raw run codes/hashes outside Evidence/trace drawer; full `/2` and `/3` backward compatibility).
- **Answer key & tests:**
  - Vitest tests covering `/2`, `/3`, and `/4` payloads (single-prior, 4-run multi-pathway with `null` intermediate points, and `overflow_count > 0` notice).
  - **Live Chrome acceptance proof** on candidate build using offline synthetic `cpos-changes/4` fixture (explicitly labelled offline fixture scope per `AGENTS.md:81-83`) + Impeccable critique on rendered `Changes` page.

---

## Post-PR-4b Live Verification Milestone (Separate Owner Authorization — Ruling R3)

Only after PRs 1a–4b pass every offline gate and merge:
1. **Public US Issuer Live Proof** (with ≥ 2 prior runs in the library): verifies live `CP-DR` `web_search` + `sec_efts_search` + subprocess PDF fetch, `CP-1C` `T4.8`/`T4.9`/`T4.10`, `CP-3`/`CP-3D` `bond_analytics` + recovery, and `CP-8` multi-run longitudinal synthesis end-to-end.
2. **Private Issuer Live Proof** (`case_kind: "private"`): verifies issuer name searched cleanly, zero private upload figures/filenames in outbound queries, `CP-DR` `TDR.7` precedent M&A multiples + public comps, `CP-1C` separated `T4.10` EV rows, and `CP-3` recovery with alternative-EV fulcrum sensitivity.
3. Trim oldest `VERIFICATION.md` entries if needed (`< 1,000` lines) and record exact live run scope, cost, retained response hashes, and `Not verified:`.

---

## Advisor Critique Resolution Log (2026-11-29 — `mx-advisor` on Rev 1)

| Finding | Severity | Coordinator Ruling & Applied Fix in Rev 2 |
|---|---|---|
| H1: `mx-feature` on `pro` contradicts `GEMINI.md:9`; missing `dev-coordinator` approval card & `.superpowers/dev.sqlite` ledger | High | **Accepted.** Standardized all `mx-feature` tasks to `flash` per `GEMINI.md:9` and added `dev-coordinator` approval card + `tools/dev_ledger.py` prerequisite in §0. |
| H2: In-process `pypdf` violates `weblookup.py:64-65` OOM DoS ban | High | **Accepted.** Replaced with isolated subprocess `research/pdf_extract.py` with `RLIMIT_AS`/`RLIMIT_CPU` and `subprocess.run(..., timeout=15)`. |
| H3: Leak blocker omitted `fetch_page` URLs, `sec_company_search`, `<4`-digit figures, URL-provenance, redirect denylist, and log redaction | High | **Accepted.** Gated all 4 outbound tools pre-flight, broadened figure/stem/URL-decode detection, enforced `fetch_page` URL provenance + redirect-hop denylist re-check, and redacted blocked strings from logs. |
| H4: 6 omitted files & `hosted_search=True` `_unfetched` bypass on Copilot search + `read_cap` omission | High | **Accepted.** Split `host_web_search` from legacy OpenAI `hosted_search` (preserving `_unfetched` fetch-before-cite and avoiding `$0.16`/turn OpenAI holds), applied `read_cap` to search results, and added `cpos_launch.py`, `submissions.py`, `ReviewSheet.tsx` + Chrome proof in PR 1b. |
| H5: PR 2/PR 3 targeted `deploy_vii` files (`research/peers.py`, `owners/cp3d.py`) & missed `bond_analytics.py` convention/negative-spread `ValueError` | High | **Accepted.** Targeted CP-OS's `weblookup.py` `_TDR6_ROW`/`_TDR7_ROW` (leaving `deploy_vii` `peers.py`/`cp1c.py`/`cp3d.py` untouched) and paired untouched `bond_analytics.py` with Layer-5 `Decimal` checks for `30/360` & signed spreads + explicit `"not checked"`. |
| H6: Dual `T4.10` rows break `method_scripts_cp1c.py` and `method_scripts_cp3_ev.py` | High | **Accepted.** Explicitly updated `_series`, `T4.6`/`T4.10` keying, `_GENERIC`, and `method_scripts_cp3_ev.py:_t410_row` + EV-copy tests in PR 2 & PR 3. |
| H7: PR 4 omitted `update_library.py`, `publishedReport.ts`, `HandoffPlan` resume pinning, `_cp8_hold` `changes.json` sizing, and `changes_check.py` `_evidence`/`Basis:` | High | **Accepted.** Added all 5 seams explicitly in PR 4a/4b; dropped unpinned older-run `read_pages` in favor of pinned `prior_runs` manifest + immediate base `prior/` handoffs. |
| H8: R1 missed `2026-11-13-cpdr-web-lookup.md`; R2 missed `--prior` & `AGENTS.md < 201`; `VERIFICATION.md` at 943/1000 lines | High | **Accepted.** Expanded R1 & R2, enforced `AGENTS.md < 201` check, and scheduled `VERIFICATION.md` trimming from PR 1a onward. |
| M1–M5 & L1 | Medium / Low | **Accepted.** Moved `plan.json` into executor attempt dir with dedicated `write_research_plan` tool + separate depth pushback slot; aligned Sector RV Start Run banner to pre-Submit `refresh_rv=False` timing; wired `--signal-root`; split PR 1 (`1a`/`1b`) and PR 4 (`4a`/`4b`) for ≤800-line cap; added `hypothesis` & `mutmut` gates; pinned EV cross-check / 6-month lag / null-not-zero answer keys; dropped forbidden `CP-2` `credit_score` from `run_history` and capped `MAX_SEARCHES = 16`. |

---

## Shared-Ledger Task Table (Mirrored into `.superpowers/dev.sqlite` at Dispatch)

| PR | Task | Agent | Model (`GEMINI.md`) | Reviewers / Verifiers | Status |
|---|---|---|---|---|---|
| 1a | 1a.1 Search/EFTS/Leak Blocker | `mx-feature` | `flash` | `mx-precise`, `mx-adversary` | Pending R1 + Approval |
| 1a | 1a.2 Open Fetch + Subprocess PDF | `mx-feature` | `flash` | `mx-precise`, `mx-adversary` | Pending 1a.1 |
| 1b | 1b.1 Copilot Wire + 2-Pass Loop | `mx-feature` | `flash` | `mx-precise`, `mx-invariants`, `mx-adversary` | Pending PR 1a |
| 1b | 1b.2 Start Run `ReviewSheet` Disclosure | `mx-feature` | `flash` | `mx-precise`, `browser` (Chrome + Impeccable) | Pending 1b.1 |
| 2 | 2.1 CP-OS `TDR.6` + `TDR.7` (`weblookup.py`) | `mx-feature` | `flash` | `mx-precise` | Pending PR 1b |
| 2 | 2.2 `CP-1C` Dual-EV & Comparability | `mx-feature` | `flash` | `mx-precise` | Pending 2.1 |
| 3 | 3.1 `CP-3D` `method_scripts_cp3d.py` | `mx-feature` | `flash` | `mx-precise` | Pending PR 2 |
| 3 | 3.2 `CP-3` Dual-EV Recovery Waterfall | `mx-feature` | `flash` | `mx-precise` | Pending 3.1 |
| 3 | 3.3 Start Run Sector RV Readiness Banner | `mx-feature` | `flash` | `mx-precise`, `browser` (Chrome + Impeccable) | Pending 3.2 |
| 4a | 4a.1 `CP-8` `cpos-changes/4` + Pinning | `mx-feature` | `flash` | `mx-precise`, `mx-invariants` | Pending R2 + PR 3 |
| 4a | 4a.2 `CP-8` Prompt + `changes_check.py` | `mx-feature` | `flash` | `mx-precise` | Pending 4a.1 |
| 4b | 4b.1 `Changes.tsx` Trajectory UI (Offline Proof) | `mx-feature` | `flash` | `mx-precise`, `browser` (Chrome + Impeccable) | Pending PR 4a |

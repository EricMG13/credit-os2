# Weaker Analytical Modules Upgrade (`CP-DR`, `CP-1C`, `CP-3`/`CP-3D`, `CP-8`)

Date: 2026-11-29 (Rev 2 — updated after `mx-advisor` critique)
Status: Draft for owner approval (post-Monday Week 1 delivery track; no code dispatched and no paid provider run authorised by this spec).
Base branch: `origin/main` (`71e13372e`, PR #190)
Target branch: `feat/weaker-modules-upgrade`

---

## 1. Problem Statement & Intent

Four analytical modules currently exhibit structural or operational weaknesses that degrade real-world credit output quality (especially on private issuers, non-US issuers, relative value, and longitudinal issuer monitoring):

1. **`CP-DR` (Deep Research):** Intended to operate like Gemini Deep Research — bringing verified external market, industry, regulatory, litigation, sponsor, and peer context beyond the uploaded source files. Today:
   - `cpos.py:1371` (`web_search_run`) gates hosted search on `CONFIGS[config].provider == "openai"`, and `cpos_launch.py:2429` / `submissions.py:1298` / `ReviewSheet.tsx:485` reflect OpenAI-only search. Since live runs moved to GitHub Copilot (`provider == "copilot"`), **`CP-DR` has zero web search capability**.
   - `weblookup.py` blocks every URL outside a 29-domain `web_allowlist.json` and refuses all PDFs (`weblookup.py:64-65`: `# ponytail: no PDFs; pypdf cannot be bounded on hostile input in-process`), blinding `CP-DR` to competitor IR sites, financial press, bond prospectuses, and investor presentations.
   - `CP-DR` runs in a single flat loop with no host-enforced research plan or bear-case depth gate, so models stop after 1–2 shallow reads.
   - `flag_search_queries` (`handoff.py:1259`) and `_flag_url` (`handoff.py:864`) are post-hoc detection only, not pre-flight prevention, and miss non-4+ digit private figures.
2. **`CP-1C` (Peer Benchmark):** `CP-DR`'s `PEER_PACK_BLOCK` (`cpos_launch_prompts.py:323`) and CP-OS's validator (`weblookup.py:1102, 1684-1691`) only cover five operating/debt operands (`revenue`, `ebitda`, `debt`, `interest`, `ffo`) — collecting **no valuation operands** (`cash`, `market_cap`, `enterprise_value`, `ev_ebitda`) for `T4.8` (Public Trading Comps) and **no precedent M&A multiples** for `T4.9` (Transaction Comps). Private issuers therefore lack grounded valuation inputs for `T4.10` (Implied EV), and accounting/period comparability mismatches (IFRS 16 vs US GAAP, stale FY vs LTM) are not mechanically enforced.
3. **`CP-3` & `CP-3D` (Relative Value & Market-Implied Risk):**
   - `docs/reuse/selected-methods/skills/cp-3d-market-implied-risk/scripts/bond_analytics.py` already exists (warning that YTW, OAS, and break-even default are the highest-error-rate credit calculations), yet **`CP-3D` is not wired into `src/deploy_workflow/method_scripts.py`** and `bond_analytics.py` itself only handles `ACT/365F` / semiannual / coupon-date settlement / non-negative spread.
   - `CP-3`'s recovery waterfall (`method_scripts_cp3.py`, `method_scripts_cp3_ev.py:141-151`) assumes a single `T4.10` row and breaks when `CP-1C` separates Public Trading EV from Precedent Transaction EV.
   - `sector_rv_refresh.py` is wired into the engine (`cpos_launch.py`), but Start Run lacks analyst-visible pre-Submit readiness status (replay warning vs maintained workbook pending refresh, `docs/TODO.md` #26).
4. **`CP-8` (Prior/Current Comparison):** Currently compares the current run against **only the single latest same-pathway prior run** (`changes.py:find_prior` takes `max(found)`). Analysts need `CP-8` to synthesize findings and track trajectories **across all viable prior runs** of the issuer without blowing context, budget, or schema compatibility.

---

## 2. Locked Owner Decisions (2026-11-29 Grilling)

| ID | Decision |
|---|---|
| **WM-1** | **Window & Scope:** Week 1 post-launch across sequential, ≤800-line PR slices (`PR 1a/1b: CP-DR`, `PR 2: CP-DR → CP-1C`, `PR 3: CP-3 / CP-3D`, `PR 4a/4b: CP-8`). Monday 9:00 AM remains dedicated to Signal live proof, Shell/Auth UI, and Stress testing. `CP-2G` refinancing/editable model stays in the Week 2 SQLite/Editable-Model track. |
| **WM-2** | **`CP-DR` Search Engine:** Host-controlled Python `web_search` tool using stdlib HTTPS against a pluggable Search API (Brave Search or Tavily via launching-environment key), combined with SEC EDGAR full-text search (`efts.sec.gov`) and read-only access to the local `signal.db` story archive. Zero new Python dependencies; GitHub Copilot CLI remains the sole LLM runtime. |
| **WM-3** | **`CP-DR` Fetch Policy & Sandboxed PDFs:** Allow `fetch_page` to fetch public HTTPS URLs discovered by `web_search` / `sec_*` / `signal_search` (plus `web_allowlist.json` and `web_hosts`), keeping `webfetch.py`'s SSRF public-IP DNS pinning, pinned TLS, redirect-hop re-checks against `web_denylist.json`, and size/page caps (`5 MB`/page, `40` pages / `40 MB` per run). Repurpose `web_allowlist.json` as **Tier-1 Primary/Institutional trust tags** alongside `SOURCE_TYPES`. Enable PDF text extraction strictly in an **isolated, resource-bounded subprocess** (never in-process `pypdf`, honoring `weblookup.py:64-65`). |
| **WM-4** | **`CP-DR` Depth Architecture:** Structured 2-pass loop inside `CP-DR`: Pass 1 writes locked `research_plan.json` via a dedicated `write_research_plan` tool inside the executor's attempt directory (4–6 targeted credit diligence questions beyond uploaded filings + peer targets when `CP-1C` runs); Pass 2 runs bounded iterative search/fetch/read with a **persisted host coverage & bear-case gate** refusing premature completion once until each planned question has read evidence (including ≥ 1 explicit disconfirming/bear-case query) or a logged "searched, none found" gap. |
| **WM-5** | **Private-Issuer Privacy Boundary:** Private issuers (`case_kind == "private"`) receive the same full research as public issuers, including searching the issuer's name. A **hard pre-flight leak blocker** in Python screens **all** outbound tool calls (`web_search`, `sec_efts_search`, `sec_company_search`, and `fetch_page` URLs) *before* transmission, refusing/bouncing back any call carrying uploaded filenames/stems, private numeric values (including <4-digit decimals/multiples from uploaded tables, excluding bare years 1900–2100 and trivial counts 0–99), or URL-encoded equivalents. Blocked query text is redacted/omitted from logs. |
| **WM-6** | **`CP-DR` → `CP-1C` Valuation & Comparability:** Extend CP-OS `TDR.6` (`cpos_launch_prompts.py` + `weblookup.py`) with `cash`, `market_cap`, `enterprise_value`, and `ev_ebitda`. Add **`TDR.7` Precedent / Completed M&A Transactions** so private issuers derive EV from news-reported completed deals and/or public peers. Enforce in `CP-1C` (`method_scripts_cp1c.py` + pre-`METHOD_MARK` prompt) that Public Trading EV (`T4.8`) and Precedent Transaction EV (`T4.9`) stay strictly separate rows in `T4.10` (never pooled into one blended median), with explicit IFRS/GAAP/period comparability flags and source-tier disclosure. |
| **WM-7** | **`CP-3` / `CP-3D` Hardening:** Wire `method_scripts_cp3d.py` (Layer 5) calling untouched `bond_analytics.py` for default `ACT/365F` semiannual coupon-date non-negative bonds plus deterministic Layer-5 `Decimal` checks for `30/360` and signed/negative yields & spreads (returning explicit `"not checked"` when required conventions are absent); anchor `CP-3`'s recovery waterfall (`method_scripts_cp3.py` / `method_scripts_cp3_ev.py`) to Public Trading EV (fallback Precedent Transaction EV) with a mandatory alternative-EV fulcrum sensitivity line; surface pre-Submit Sector RV workbook readiness (replay warning vs maintained workbook pending refresh) on Start Run (`docs/TODO.md` #26 UI side). |
| **WM-8** | **`CP-8` Multi-Run Synthesis:** Upgrade `CP-8` to compare and summarize findings across **all viable prior runs** of the issuer (`cpos-changes/4`), pinning the exact viable prior-run list and hashes in `HandoffPlan` / `workflow.json` for resume determinism, updating `update_library.py`, `changes_check.py`, `publishedReport.ts`, and `Changes.tsx`. |
| **WM-9** | **Acceptance Proof Bar:** Every PR is proved offline first (unit, `hypothesis` property tests on deterministic financial math, `mutmut` on sensitive security/math code, causal regressions, quality gate, live Chrome + Impeccable on analyst-visible UI PRs `1b`, `3`, `4b`, `mx-adversary` on PR `1a`/`1b`, `mx-architect` whole-branch review). After all PRs pass offline gates, run an explicitly owner-authorized live proof on **1 Public issuer + 1 Private issuer** (with multi-run history for `CP-8`). |

---

## 3. Prior-Art Search Record (2026-11-29)

Searches performed before drafting this plan (issuer/business details excluded from external queries; all found code treated as data only):

| Source & Query | Findings | Licence | Decision |
|---|---|---|---|
| **Current repo (`credit-os2` `origin/main`)** | `src/deploy_workflow/research/weblookup.py` (1,713 lines: `fetch_page`, `sec_company_search`, `sec_filing_list`, `sec_concept_facts`, `web_handoff_issues`), `webfetch.py` (566 lines: SSRF public-IP + pinned TLS), `handoff.py:flag_search_queries`, `skills/cp-3d-market-implied-risk/scripts/bond_analytics.py`, `sector_rv_refresh.py`, `changes.py` (`cpos-changes/3`), `changes_check.py`, `pypdf==6.21.2` | First-party | **Reuse & extend** CP-OS paths (`weblookup.py`, `handoff.py`, `method_scripts*.py`, `changes.py`); do **not** modify unrelated `deploy_vii`/`owner_workflow` cores (`research/peers.py`, `owners/cp1c.py`, `owners/cp3d.py`). |
| **Owner repo `EricMG13/SECData`** | Offline EDGAR corpus builder (`secdata.edgar`, 118 HY/loan US & non-US 10-K/20-F/40-F/6-K packs) | Owner's repo | **Reference only** (non-US 20-F/40-F/6-K fixture patterns; live EDGAR stays in `weblookup.py`). |
| **Public GitHub:** `"brave search python client"` | `helmut-hoffer-von-ankershoffen/brave-search-python-client` (13★) | MIT | **Build minimal stdlib client (~120 lines)** over `webfetch.py` instead of adding a new dependency (preserves pinned-TLS/SSRF/redaction guarantees). |
| **Public GitHub:** `"tavily-python"` | `tavily-ai/tavily-python` (1,436★) | MIT | **Build minimal stdlib REST adapter** behind the same Search API protocol; no SDK dependency added. |
| **Public GitHub:** `"edgartools"`, `"sec efts full text search python"` | `dgunning/edgartools` (2,890★, MIT); 0 results for `"sec efts full text search python"` | MIT | **Extend existing `weblookup.py`** with `sec_efts_search` calling `https://efts.sec.gov/LATEST/search-index` (reuses SEC User-Agent & pacing). Empty EFTS search noted under `Not verified:`. |
| **Public GitHub:** `"open_deep_research"`, `"deep research agent python"` | `langchain-ai/open_deep_research` (12.6k★, MIT), `Alibaba-NLP/DeepResearch` (20.1k★, Apache-2.0), `phuc-nt/deep-research-agent-python` (7★, MIT) | MIT / Apache-2.0 | **Adapt pattern only** (Plan → Bounded Iterative Search/Read → Gap/Contrary Check → Synthesis); copy no code and add no agent framework (`AGENTS.md` forbids a competing orchestration layer). |
| **Public GitHub:** `"bond yield to worst python"` | 0 repos returned | N/A | **Reuse repo's existing `bond_analytics.py`** via `method_scripts.load(...)` + pure `Decimal` extension in `method_scripts_cp3d.py`. Empty search recorded under `Not verified:`. |

---

## 4. Architecture & Rule Boundaries

### 4.1 `.importlinter` Layer Compliance
- `src/deploy_workflow/research/` is **Layer 4 (Analytical)** and **must never import `deploy_workflow.signal` (Layer 1 — Services)**.
  - Read-only Signal archive queries for `CP-DR` are injected via a callback on `weblookup.Runtime`, wired at Layer 1/2 (`inbox/runs.py` passes `--signal-root <root>` to `cpos_launch.py` when present; `cpos_launch.py` opens `<root>/signal/signal.db` via read-only SQLite URI `?mode=ro` with WAL visibility and returns only public story metadata: title, source, published date ≤ cutoff, link, summary — never threads, comments, or accounts).
- New engine module `src/deploy_workflow/method_scripts_cp3d.py` sits in **Layer 5 (Engine)**, registered in `.importlinter` Layer 5 and imported at the bottom of `src/deploy_workflow/method_scripts.py`.
- `src/deploy_workflow/changes.py` and `changes_check.py` sit in **Layer 3 (Delivery)**; `apps/issuer-library/update_library.py` consumes `PACK_SCHEMAS` cleanly.

### 4.2 Immutable Method Texts (`METHOD_MARK`) & Repo Rule Gates
- All new prompt instructions sit **strictly before `METHOD_MARK`** in `cpos_launch_prompts.py`. `docs/reuse/selected-methods/` (including `bond_analytics.py`) remains untouched.
- `AGENTS.md` (currently 162 lines) MUST stay `< 201` lines (`tests/test_repo_rules.py:214-216`).
- `VERIFICATION.md` (currently **943 lines**) MUST stay `< 1,000` lines (`tests/test_repo_rules.py:210-211`); trim oldest entries at PR 1a and as needed before each merge.

### 4.3 Security & Data-Integrity Invariants
- **No credential files:** Search API keys (`CREDIT_OS_SEARCH_API_KEY`, `CREDIT_OS_SEARCH_PROVIDER` ∈ `{"brave", "tavily"}`) come strictly from the launching environment, are registered in `model/redact.py` (`Redactor`), and never appear in logs, `workflow.json`, `events.jsonl`, or handoffs.
- **Pre-flight leak prevention across ALL outbound tools (WM-5):** Before every `web_search`, `sec_efts_search`, `sec_company_search`, and `fetch_page` call, Python runs `check_outgoing_query(...)`:
  - Refuses uploaded filenames / stems (≥ 2 chars excluding common English stopwords), private numeric figures from uploaded run files (including 3-digit & decimal numbers from private financial tables, excluding bare years 1900–2100 and trivial counts 0–99), and URL-encoded forms (`urllib.parse.unquote`).
  - Refused calls emit zero network bytes and return a redacted `QUERY_BLOCKED_LEAK` tool error (never echoing blocked sensitive strings into `events.jsonl` or logs).
- **Strict URL provenance, SSRF, Redirects, & Subprocess PDF Extraction (WM-3):**
  - `fetch_page` only accepts URLs that were (a) returned in this run by `web_search`, `sec_*`, or `signal_search`, OR (b) on `web_allowlist.json` / `web_hosts`.
  - Every `fetch_page` request AND **every redirect hop** in `webfetch.py` runs public-IP-only DNS pinning, HTTPS-only check, and `web_denylist.json` rejection, within `5 MB`/page and `40` pages / `40 MB` run caps.
  - **Subprocess PDF extractor (`research/pdf_extract.py`):** Invoked via `subprocess.run([sys.executable, "-m", "deploy_workflow.research.pdf_extract"], timeout=15, ...)` with POSIX `RLIMIT_AS` / `RLIMIT_CPU` memory/CPU caps (and bounded worker timeout on Windows), capping `MAX_PDF_BYTES = 5_000_000`, `MAX_PDF_PAGES = 150`, and `MAX_TEXT_CHARS = 2_000_000`. Corrupt, encrypted, or bomb PDFs return clean `Refused("pdf_unreadable" | "pdf_timeout" | "pdf_memory_limit")` without affecting the parent process.
  - All extracted HTML and PDF text passes `weblookup.neutralise(...)` and is wrapped as untrusted data.
- **Strict fetch-before-cite preservation (no `_unfetched` bypass):** Host Python `web_search` uses a **separate `host_web_search` flag**, keeping `hosted_search=False` inside `weblookup.web_handoff_issues(...)` so `CP-DR` can NEVER cite a search snippet without fetching and retaining the underlying page via `fetch_page`.
- **Context & turn bounds:** `handoff.py`'s `read_cap` applies to `web_search`, `sec_efts_search`, and `signal_search` tool outputs (not only `read_pages`), preventing context overflow on default-tier Copilot Opus (`bytes_per_token=1`). Default `MAX_SEARCHES = 16` keeps Pass 1 + search + fetch + repairs well inside `DEFAULT_MAX_TURNS = 32`.

---

## 5. Detailed Design by PR Slice

### PR 1a — `CP-DR` Core Search, Pre-Flight Leak Blocker & Subprocess PDF/Open Fetch (Backend + Security)
- `src/deploy_workflow/research/websearch.py`: stdlib HTTPS Search API client (`brave` / `tavily`) routed through `webfetch.py` pinned TLS; graceful `search_api_unconfigured` fallback when env key is absent; `MAX_SEARCHES = 16`.
- `src/deploy_workflow/research/weblookup.py` & `webfetch.py`:
  - Add `sec_efts_search` (`efts.sec.gov/LATEST/search-index`, reusing SEC User-Agent & pacing) and injectable read-only `signal_search` callback on `Runtime`.
  - Add `web_denylist.json`, URL-provenance registry (`discovered_urls` in run scope), redirect-hop denylist check in `webfetch.py`, and `trust_tier = "tier1_primary" | "tier2_open"` metadata (preserving `weblookup.load_domains()`).
- `src/deploy_workflow/research/pdf_extract.py`: isolated subprocess `pypdf` extractor with hard memory/time caps.
- `src/deploy_workflow/model/redact.py` & `handoff.py`: register `CREDIT_OS_SEARCH_API_KEY`; enforce pre-flight `check_outgoing_query` on `web_search`, `sec_efts_search`, `sec_company_search`, and `fetch_page` URLs (replacing `_flag_url`'s log-only behavior) with redacted refusal events.

### PR 1b — `CP-DR` Copilot Wiring, 2-Pass Depth Loop & Start Run Disclosure UI
- `src/deploy_workflow/research/plan.py`: Pydantic `ResearchPlan` schema (4–6 targeted questions, bear-case flag, peer flag) written via a new **`write_research_plan`** tool into `<run>/live/modules/<digest>/research_plan.json` (executor-isolated, resume-safe).
- `src/deploy_workflow/owners/cpos.py`, `cpos_launch.py`, `inbox/runs.py`, `model/handoff.py`:
  - Add separate `host_web_search` path for Copilot configs (zero OpenAI `$0.16/turn` `web_search_usd` charge; `hosted_search=False` preserved in `web_handoff_issues`; `read_cap` enforced on search results).
  - Pass `--signal-root` from `inbox/runs.py` → `cpos_launch.py` and inject read-only `?mode=ro` SQLite story reader into `weblookup.Runtime`.
  - Persisted `_DepthTracker` reconstructed from `<run>/live/modules/<digest>/` tool/plan artifacts: enforces ≥ 1 read source (or logged search-attempted gap) per planned question AND ≥ 1 explicit bear-case/contrary query, using **1 dedicated depth pushback slot separate from `MAX_WRITES = 3`** so format/prose repairs are never starved.
- `cpos_launch.py` (`_web_line`), `run_start/submissions.py` (`copilot_search`), `web/src/pages/connected/start/ReviewSheet.tsx` (`LeavesTheBuilding`): update analyst-visible external-search disclosure to accurately state the configured host Search API provider + SEC EDGAR + public HTTPS fetching (verified in Chrome + Impeccable).
- Record signed Ruling R1 in `docs/rulings/` (amending both the OpenAI web-search ruling and `docs/rulings/2026-11-13-cpdr-web-lookup.md`).

### PR 2 — `CP-DR` → `CP-1C` Valuation Peer Pack (`TDR.6` + `TDR.7`) & Comparability Guards
- **CP-OS `CP-DR` Validator & Prompt (`weblookup.py`, `cpos_launch_prompts.py`, `tests/test_cpos_register_scope.py`, `tests/test_cpos_launch.py`):**
  - Expand CP-OS `TDR.6` (`_TDR6_ROW` in `weblookup.py:1102, 1684-1691` and `PEER_PACK_BLOCK` in `cpos_launch_prompts.py:323`) from 5 to 9 operands: `revenue`, `ebitda`, `debt`, `interest`, `ffo`, **`cash`, `market_cap`, `enterprise_value`, `ev_ebitda`** (dated ≤ cutoff, verbatim quote, retained `web-*` locator). Leave legacy `deploy_vii` `research/peers.py` and `owners/cp1c.py` untouched!
  - Add **`TDR.7` Precedent / Completed M&A Transactions** (`txn_id | target | acquirer | date | deal_ev | multiple_metric | multiple_value | basis_note | source_type | trust_tier | evidence_id | locator | quote`) verified in `weblookup.py` (every row checked for retained source, cutoff date, and verbatim quote). Auto-include a precedent-M&A question in Pass 1 whenever `case_kind == "private"` and `CP-1C` runs.
- **`CP-1C` Dual-EV Separation & Comparability (`method_scripts_cp1c.py`, `cpos_launch_prompts.py`):**
  - Scope `_series` (`method_scripts_cp1c.py:176-195`) by benchmark table (`T4.8` vs `T4.9`), key `T4.6` / `T4.10` lookups by `(metric, benchmark_source)` so Trading vs Transaction multiples never overwrite each other, and fix `_GENERIC` (`lines 470-472`) so `"trading"` is preserved.
  - Enforce separate `T4.10` Implied EV rows for `T4.8` (Public Trading) vs `T4.9` (Precedent M&A) — refuse blended pools.
  - Cross-check `ev_ebitda`: accept quoted multiple verbatim, and when `market_cap`, `debt`, `cash`, and `ebitda` are all present for the same peer/period, flag material `EV = market_cap + debt - cash` inconsistencies.
  - Enforce accounting/period comparability flags in `T4.2`/`T4.5` (IFRS 16 vs US GAAP, adjusted vs reported EBITDA, fiscal period end lagging issuer `CP-1` LTM end date by > 6 months → must not be unqualified `Comparable`) and explicit source-tier disclosure for Tier-2 press deal multiples.

### PR 3 — `CP-3` / `CP-3D` Deterministic Math Gate, Dual-EV Recovery & Start Run RV Banner
- **`CP-3D` Deterministic Math Gate (`src/deploy_workflow/method_scripts_cp3d.py`, Layer 5 + `.importlinter` + `method_scripts.py`):**
  - Calls untouched SHA-256-verified `bond_analytics.py` for default `ACT/365F` semiannual coupon-date non-negative instruments.
  - Provides pure Layer-5 `Decimal` verification for `30/360` US HY conventions, accrued-interest/dated settlement, and **signed/negative yields and spreads** (where `bond_analytics.py:103-107, 154-156` raises `ValueError`), and returns explicit `Outcome(..., status="not checked", reason=...)` when required conventions are not stated in the handoff.
- **`CP-3` Dual-EV Recovery Waterfall (`method_scripts_cp3.py`, `method_scripts_cp3_ev.py:141-151`, `cpos_launch_prompts.py`):**
  - Update `_t410_row` to select the explicitly anchored EV row (`T4.8` Public Trading primary when comparable peers exist, else `T4.9` Precedent Transactions fallback for private issuers) without failing `_NotChecked` when two populated EV rows exist in `T4.10`.
  - When both `T4.8` and `T4.9` EVs exist in `CP-1C`, require an explicit `Alternative EV sensitivity` row/note stating whether the alternative EV changes the fulcrum security.
- **Start Run Sector RV Pre-Submit Readiness Banner (`run_start/service.py`, `submissions.py`, `web/src/pages/connected/start/`, `docs/TODO.md` #26 UI side):**
  - Aligned with actual pre-Submit `prepare(..., refresh_rv=False)` timing: surface `sector_rv` inspection status on `/reading` and `/summary` (`ReviewStep` / `DocumentsStep`):
    - Warning banner when the development replay workbook is selected for a live run.
    - Readiness banner when the maintained formula-bearing workbook is selected (`refresh_configured`, `observation_dates`, status `"Refresh runs automatically on Submit"` — never pretending a post-Submit `refresh_time` exists before launch; post-launch `refresh_time` stays on Run Progress / Evidence).
  - Live Chrome proof + Impeccable critique on candidate build.

### PR 4a — `CP-8` Multi-Run Engine (`cpos-changes/4`), Resume Pinning & Checker
- **Ruling R2 & `AGENTS.md` amendment (< 201 lines):** Record multi-run `CP-8` viability rule and `--prior` interaction in `docs/rulings/` and `AGENTS.md`.
- **`src/deploy_workflow/changes.py` & `apps/issuer-library/update_library.py`:**
  - Add `find_viable_priors(...)` returning all admitted viable prior runs chronologically (capped at `MAX_HISTORY_RUNS = 25` with explicit `overflow_count`, skipping corrupt/unreadable runs with logged reasons).
  - Emit `cpos-changes/4` (registered in `PACK_SCHEMAS` and accepted by `update_library.py:264-265`, backward-compatible with `/2` and `/3`): keeps all `/3` immediate-delta fields plus `run_history` (`run`, `as_of`, `pathway`, `selection`, `lead_module`, `bottom_line`, `confidence`, `scorecard_avg` from ruled code if present — never inventing a `CP-2` overall credit score — `methods_changed`, `format`), `measure_series` (exact `Decimal` strings, `null` for missing on pathways like `earnings_update`/`credit_screening` that omit `CP-1`, never `0`), `limitations_history`, and `overflow_count`.
- **Immutable Resume Pinning & Budget Hold (`cpos.py`, `cpos_launch.py`, `cpos_custom.py`):**
  - Pin the exact frozen `prior_runs` list (folder, run_id, as_of, pathway, manifest/handoff hashes) inside `HandoffPlan` / `workflow.json` at launch time so a resumed run reproduces the exact same historical set even if new runs finish mid-flight.
  - Pin full raw handoffs under `prior/<module>.md` for the immediate prior base run only (no unpinned `read_pages` calls on arbitrary older runs); include serialized `changes.json` bytes in `_cp8_request_bytes` (`_cp8_hold`) so Turn 1 stays strictly bounded even at 25 prior runs.
- **`changes_check.py` & `cpos_launch_prompts.py`:**
  - Pre-`METHOD_MARK` prompt requiring existing immediate-delta registers plus **`Cross-run trajectory & summary`** covering every run in `run_history` with pathway scope.
  - Extend `_evidence(pack)` in `changes_check.py:848-863` to index `measure_series` & `run_history`, accept explicit cross-run `Basis:` citations (`Cross-run trajectory (<as_of>, <pathway>)`), reject dropped viable runs, and reject hallucinated figures.

### PR 4b — Connected `Changes.tsx` Longitudinal History UI (Offline Fixture Chrome Proof)
- `web/src/pages/connected/publishedReport.ts` (`comparisonForRun`): add `cpos-changes/4` schema typing and cross-pathway support (preserving exact `asOf`/schema checks while displaying pathway scope when base run differs in pathway).
- `web/src/pages/connected/report/Changes.tsx` + new `web/src/pages/connected/report/changes/RunTrajectory.tsx`: render chronological run summary + metric trajectory visualization using approved design libraries (`GEMINI.md:23`), one trace control per row/figure, zero raw run codes/hashes on the working page, backward-compatible with `/2` and `/3`.
- Verified via Vitest + **live Chrome offline-fixture acceptance proof** (explicitly labelled offline fixture scope per `AGENTS.md:81-83`) + Impeccable critique.

---

## 6. Owner Rulings Required Before Dispatch

1. **R1 (Before PR 1a/1b):**
   - Confirm Search API provider (`brave` or `tavily`, supplied via `CREDIT_OS_SEARCH_API_KEY` + `CREDIT_OS_SEARCH_PROVIDER`).
   - Sign a short ruling amending *both* the OpenAI web-search ruling and `docs/rulings/2026-11-13-cpdr-web-lookup.md` to authorise: (a) host Python `web_search` + `sec_efts_search` + read-only `signal_search` on Copilot runs (public and private cases, issuer name searchable with hard pre-flight leak blocker), (b) open public HTTPS fetch with denylist & URL-provenance guard, and (c) subprocess-isolated PDF extraction.
2. **R2 (Before PR 4a/4b):**
   - Confirm multi-run `CP-8` viability rule for `AGENTS.md`: include all completed preset/purpose runs of the same `issuer_id` + `case_kind` (`as_of <= current`, up to 25 runs with overflow note), keeping `--prior none` = skip `CP-8` completely, and confirm whether `--prior <folder>` restricts `CP-8` strictly to that one run (recommended) or pins it as immediate base alongside full `run_history`, and whether custom runs stay isolated.
3. **R3 (Post-PR-4b Live Proof):**
   - Explicit one-time paid authorization after PRs 1a–4b pass all offline gates for **1 Public issuer + 1 Private issuer** live proof run (within existing pathway caps: Lite USD 20 / Full 30 / Deep 50).

---

## 7. Not Verified (Spec Stage)

- No code has been modified or tested yet on `feat/weaker-modules-upgrade`.
- Live corporate-proxy reachability of `api.search.brave.com`, `api.tavily.com`, and `efts.sec.gov` from the Work PC is unverified.
- Public GitHub searches for `"sec efts full text search python"` and `"bond yield to worst python"` returned empty results; an empty search does not prove no relevant library exists.
- Live token budgets for 2-pass `CP-DR` and 25-run `cpos-changes/4` on Copilot Opus/Sol, and concurrent read-only SQLite WAL visibility against live `react_frontend` Signal writes, remain to be verified during implementation and live proof.

# Ruling: Sealed Pre-Submit News Pack, `CP-NEWS` Issuer News module, and Report `News` tab

by: user
date: 2026-12-05

This is a decision record. It carries no `lifts:` or `configs:` line, does not lift the paid-run
pause, and changes no pathway or custom spend cap rule.

## 1. Free Sealed Pre-Submit News Pack (parallel to `2026-11-30-public-filings-at-run-start.md`)

1. Before Submit, an Analyst or Admin may preview matched local Signal + approved vendor-email
   items for the issuer over a chosen lookback window (`3M`, `6M`, `1Y` [default], `2Y`, or `Since
   prior run`, strictly `<= run as_of`), tick/untick items, and optionally attach private run-local
   `.eml` or `.json` emails.
2. Canonical bytes live at the reserved server-owned path `submission/files/_news_pack.json`
   (binding `signal_store_id` from `signal.db` `meta.store_id` plus per-item `(source_id,
   source_kind, source_url)` for every Signal-backed item, refused as a user upload filename in
   `submissions.py`, excluded from "Start from earlier run" ordinary file carry in
   `submissions.py:listing()` so ordinary issuer files carry cleanly while a fresh pack is generated
   for the new run, hashed directly into `folder_digest()`, and atomically sealed with
   `submission/files -> submission/sealed/_news_pack.json` on `seal()`). Any edit — including
   ticking/unticking a single story, changing lookback, rolling `as_of` back, or changing a
   run-local email — changes `folder_digest()` and invalidates any approved summary.
3. `owners/cpos_launch.py:_issuer_files()`, `owners/cpos.py:_dispatch()`, and
   `run_start/submissions.py:_module_task_inputs()` (both fresh launch AND resume fingerprinting)
   share one helper that strictly excludes `_news_pack.json` from all non-`CP-NEWS` modules
   (`CP-0`, `CP-DR`, etc.). On launch and resume, CP-OS preserves `<run>/inputs/news_pack_sealed.json`
   immutably (for Delivery's Trace/Evidence resolver and approval-digest verification) and derives
   `CP-NEWS`-only `<run>/inputs/news_pack_view.json` after verifying live `signal.db`
   `meta.store_id == sealed_pack.signal_store_id` AND every Signal-backed item's
   `sources(id, state, kind, url, ai_permitted, shared_excerpt_permitted)`:
   - **Run-local analyst attachments (`run_local_email`):** independent of `signal.db`; always
     retained across fresh dispatch and resume regardless of `signal.db` availability or store
     identity.
   - **Signal-backed `vendor_email` items (strict fail-closed):** if `signal.db` is absent/unreadable
     (`vendor_db_unavailable`), `meta.store_id` mismatches (`vendor_store_mismatch` — replacement
     store with colliding integer `source_id`), the source row is paused/deleted/changed `(kind,
     url)` (`vendor_source_revoked`), or `ai_permitted == 0` (`vendor_ai_disabled`), the item is
     **stripped completely** from `news_pack_view.json` (recording reader-safe `omitted_counts` and
     logging `news_pack_item_revoked`). If `ai_permitted == 1` while `shared_excerpt_permitted == 0`,
     the item retains headline/metadata ONLY with **`summary = ""`** (zero excerpt prose, recording
     `redacted_excerpt_counts["vendor_excerpt_disabled"]`).
   - **Signal-backed non-vendor public items (`regulator`, `news`, `ratings`, `research`, `filing`):**
     on a matching readable store (`live_meta.store_id == sealed_pack.signal_store_id`), verifies
     `state == 'approved'`, matching `(kind, url)`, and `(kind == 'filing' or ai_permitted == 1)`,
     emitting empty `summary = ""` for `filing` metadata and omitting revoked/paused/AI-disabled
     sources (`signal_source_revoked` / `signal_ai_disabled`). On a **missing/unreadable
     `signal.db`** (`signal_db_unavailable`) or **replacement store** (`signal_store_mismatch`),
     fails closed uniformly across ALL Signal-backed items — NEVER borrowing permissions from a
     replacement store — omitting unverified Signal-backed non-vendor items (`omitted_counts`,
     logging `news_pack_item_revoked`, and surfacing the reader-safe omission count in
     `news_pack_view.json`) while keeping run-local analyst attachments and public web/SEC search
     intact across fresh dispatch and resume. `news_pack_view.json` strips deselected items and ALL
     `display_only_url` fields.
   - **Mid-run per-turn (`T_turn`), content-persistence (`T_reply`/`T_draft`/`T_accept`), publication (`T_publish`), transitive, `RetainedHandoff`, historical `CP-8` & `run_comparison()` Signal-authority enforcement:**
     Whenever ANY module session has one or more admitted Signal-backed items — covering **ALL
     admitted Signal sources** (`vendor_email` AND non-filing open feeds `news`, `regulator`,
     `ratings`, `research`, while preserving the `filing` metadata exception where `ai_permitted`
     stays `0` and `summary == ""`!), whether directly (`CP-NEWS` from `news_pack_view.json`,
     `CP-DR` from `signal_search`), via `HandoffPlan.retained_handoffs`, transitively through an
     accepted current-run upstream handoff's persisted `<attempt>.signal_authority.json` sidecar
     (`CP-2`, `CP-2H`, `CP-3C`, `CP-5`, `CP-6`, `CP-8`), historically through prior-run
     Markdown/snapshots loaded for `CP-8` (`owners/cpos_history.py`, without mutating historical
     runs!), OR through `owners/cpos.py:run_comparison()`'s live bundle entry point (which ALSO
     enforces exact `case_kind` agreement across `request`, `prior`, and `current` in
     `_check_comparison_pair()`!) — CP-OS injects a Layer-2 read-only verifier checked across five
     explicit ordering points:
     - *Site A (loop entry in `_run_module()`, BEFORE writing `<index>.request.json`, BEFORE budget
       hold or `turn` event):* raises primary **`SignalAuthorityRevoked(RuntimeError)`** (defined in
       Layer 5 `handoff_contract.py` — NEVER subclassing Layer-2 `ModuleHalted`, which parallel
       `_report()`/`_failure()` ignore!), sending 0 bytes, taking 0 hold, emitting 0 `turn` or
       `turn_not_sent` events, and releasing the session (`adapter.release(digest)`).
     - *Site B (exclusively inside `_dispatch_look()` AFTER the `turn` event and immediately BEFORE
       `adapter.complete()` — NOT inside `_hold()`'s pre-`turn` `_last_look()`!):* performs an
       atomic SQLite WAL snapshot (`T_turn`, strictly ordered with `store._write_transaction()`
       revocation commits). Revocations committed before `T_turn` raise primary
       **`SignalAuthorityRevoked(RuntimeError)`**, releasing the open budget hold, emitting
       `turn_not_sent`, sending 0 bytes, and releasing the session.
     - *Content-persistence & publication ordering (`T_reply`, `T_draft`, `T_accept`, `T_publish`):*
       If a revocation commits strictly after `T_turn` while that single authorized turn is in
       flight, `_turn()` settles spend honestly FIRST and then verifies live authority (`T_reply`)
       **BEFORE** calling `self.log.write_raw(...)` or writing turn/tool-argument content to
       `<index>.response.json` (recording ONLY non-content audit metadata
       `{"kind": "revoked_after_dispatch", "reservation_id": call_id, "error_class": "signal_authority_revoked"}`
       and raising `SignalAuthorityRevoked` with 0 draft or response bytes written!). Live authority
       is re-checked again at the very top of `write_handoff()` **AHEAD of `_depth_pushback()`**
       (`T_draft`, preventing `depth_pushback.draft.md` or `<n>.draft.md` writes!), before
       `owners/cpos.py:_handoff()` writes outer attempt files (`T_accept`), and at the Delivery
       publication gate (`T_publish`) immediately before publishing `delivery.json` / report HTML
       into the issuer library. Any revocation between `T_reply` and `T_publish` aborts publication
       with `SignalAuthorityRevoked`, purges/unlinks ALL unpublished revoked-module content bound to
       the affected invocation digests and current-run copies across `live/modules/<module>/`,
       `live/modules/<invocation-digest>/invocation.json`, `live/raw/` (`CallLog` transcripts),
       outer `requests/<module>/<fp>/`, current-run `inputs/<sha>` (retained & comparison copies),
       AND `pending-deliveries/<uuid>/` before final rename (preserving original completed bundles,
       spend settlement, non-content audit events, and any clean sibling module's accepted handoff
       intact!), and publishes 0 bytes to the issuer library or downstream modules; any revocation
       strictly after `T_publish` leaves that already-published completed historical run immutable
       on disk (per `AGENTS.md`) and permanently blocks all future `CP-8`, `run_comparison()`,
       `RetainedHandoff`, and Resume consumption via monotonic per-source `(ai_epoch, excerpt_epoch)`
       (even if the source's permission is later re-enabled `1 -> 0 -> 1`).
     - **Unconditional provenance binding before acceptance, common-origin `RetainedHandoff` & canonical Resume verification:**
       For EVERY new response, `owners/cpos.py:_handoff()` writes `<attempt>.signal_authority.json`
       (`schema: "signal_authority/1"`, binding per-item `(ai_epoch, excerpt_epoch)`, empty
       `"items": []` or non-empty) BEFORE `<attempt>.response.md` and seals its SHA-256 into
       `<attempt>.review.json` (`"signal_authority_sha256"`) BEFORE acceptance, and seals aggregate
       `"signal_authority"` into signed `delivery.json`. `HandoffPlan.retained_handoffs`
       (`RetainedHandoff`) carries the originating `review` (binding BOTH `response_sha256` and
       `signal_authority_sha256` to one common originating attempt!) alongside `signal_authority`,
       refusing mismatched pairs or unverifiable retained inputs and copying verified originating
       sidecar bytes verbatim; any legacy pre-feature exemption requires independently verifiable
       pre-feature run origin evidence (e.g., signed pre-feature `delivery.json` lacking
       `signal_authority_schema`, `CP-NEWS`, and any module `signal_authority_sha256` — NEVER a bare
       detached path+hash pair!). Resume preview (`submissions.py:2382`), `_stage_accepted_handoffs()`,
       AND `_read_staged_handoff()` / `resume_digest_for_staged()` (`inbox/scheduler.py:322`) share
       ONE canonical digest tuple (9 elements when `signal_authority_sha256` is present, falling
       back to the exact legacy 7/8-element cash-bridge rule when absent!), hash-verifying and
       copying `1.signal_authority.json` inside `requests/<module>/<fp>/` and refusing missing,
       tampered, or spurious sidecars. Any post-`S1.3a-2` run (or `CP-NEWS` bundle) with a missing,
       truncated, or tampered sidecar fails closed; genuine pre-feature runs (verifiably completed
       before `S1.3a-2`, lacking `signal_authority_schema`, `CP-NEWS`, and any module
       `signal_authority_sha256`) are admitted as legacy empty provenance.
     In both serial and parallel (`module_width > 1`) runs, CP-OS records `SignalAuthorityRevoked`
     as the primary run failure with closed-list stop reason `signal_authority_revoked` (`#404`/`R15`),
     leaving historical run directories and comparison bundles 100% untouched.
   - **Dispatch-level `signal_search`, prompt & `DepthTracker` isolation:** `CP-NEWS` uses dedicated
     `CPNEWS_HOST_WEB_SEARCH_RULES` in `_module_system()` (never mentioning `signal_search` or
     `write_research_plan`), excludes `signal_search` and `write_research_plan`/`DepthTracker` from
     `_module_tools()` and `_init_module_tools()` (preserving `CP-DR`'s existing prompt and
     `DepthTracker` unchanged), constructs its `WebLookup(scope, runtime)` with
     `dataclasses.replace(lookup_runtime, signal_search=None)` (so `lookup.runtime.signal_search is
     None`), and passes `allow_signal_search=False` to `ModuleTools` with an explicit
     `(name == "signal_search" and not self.allow_signal_search)` refusal branch in
     `ModuleTools._dispatch()` (BEFORE `offered` / `unknown tool`) and in
     `ModuleTools.signal_search()`, returning `ERROR: signal_search is not offered to this module`
     with zero callback invocations while normal `write_handoff()` passes all applicable checks once
     registered. Preview and freezing are free (zero model calls). **Private `run_local_email`
     boundary:** raw `_news_pack.json` and raw private `run_local_email` files never enter shared
     Signal, Coverage projection, or any non-`CP-NEWS` module's `task.sources`; `CP-NEWS`'s
     synthesized Markdown handoff (analytical findings + opaque `news_pack:<id>` Basis citations,
     with zero verbatim raw email body dumps per `SKILL.md`) flows optionally to downstream modules
     within the run and eligible same-issuer/same-`case_kind` `CP-8` runs identically to handoffs
     derived from analyst-attached run PDFs.

## 2. `CP-NEWS` (`Issuer news`) module, parallel web budget & Custom pricing

1. `CP-NEWS` joins Layer 1 (running in parallel with `CP-DR`) in every preset pathway that runs
   `CP-DR`: `lite_credit_assessment`, `credit_snapshot` (Full), `deep_credit_assessment`, all five
   Purpose pathways, and `credit_screening`, and is explicitly selectable in `custom` (leaving
   `custom`'s minimal default `("CP-0", "CP-1")` unchanged). `short_snapshot` stays deactivated.
2. Pathway spend caps stay unchanged (`Lite USD 20`, `Full 30`, `Deep 50`, Purpose `20`, Screening
   `10`, Custom `<= 50`). Per `2026-11-26-custom-routing.md`, unmeasured `CP-NEWS` takes the ruled
   fallback estimate **`USD 0.51` medium / `USD 0.67` high (`measured=False`)** in
   `src/deploy_vii/contracts.py:_MODULE_ESTIMATE_USD` until live measured runs justify an update.
   Host-search tool eligibility (`model/handoff.py:host_web_search_offered`), launcher disclosures
   (`cpos_launch.py`), and Run Start disclosure (`submissions.py:1449`) all check
   `WEB_LOOKUP_MODULES = ("CP-DR", "CP-NEWS")` consistently (keeping legacy OpenAI provider-hosted
   `web_search` grant separate on `CP-DR`).
3. Amends `2026-11-29-cpdr-host-web-search-and-pdf.md` (and Dec 4 D169–D213, merged in `#430`):
   `WEB_LOOKUP_MODULES` becomes `("CP-DR", "CP-NEWS")`. Per-module search limits (`16` for `CP-DR`,
   `12` for `CP-NEWS`) are durably initialized to zero counts in `<run>/web/search_counts.json` at
   run start whenever any planned module is in `WEB_LOOKUP_MODULES` (and incremented BEFORE each
   search dispatch), with `"web_search_accounting": "search_counts/1"` stamped into post-`S2.2` run
   metadata outside `live/web/` so SEC-only zero-search runs resume cleanly while EITHER a missing
   `search_counts.json` OR deletion of the entire `live/web/` directory fails closed instead of
   resetting allowance to 0. `fetch_page()` enforces each calling module's discovery provenance
   BEFORE returning any shared cached row and `_register_retained()` registers strictly the rows
   qualified by that module (so `CP-NEWS` cannot inherit a `CP-DR`-only `signal_search` page from
   shared cache or paging tools, while shared SHA-256 body storage is preserved and independent
   qualification by both modules records each module's own `index.jsonl` row and `RunWebBudget`
   charge). `weblookup.Retained` records `pdf_text_sha256` at PDF retention (omitted when `None`
   for legacy rows, which are verified by reproducing `weblookup.py:960-966`'s exact
   `extractor -> neutralise -> _bound_pdf_text` pipeline on the SHA-verified `.pdf` bytes). BOTH
   `_read_web_dir_hashes()` and `_verify_live_web_folder()`
   (`submissions.py:1920-1960`) are updated to admit validated `search_counts.json` AND
   digest-verified paired `<sha>.pdf.txt` text sidecars bound strictly to indexed `.pdf` rows while
   strictly refusing unexpected files, tampered/orphan `.pdf.txt` sidecars, symlinks, missing
   required post-`S2.2` counters (including whole-directory loss), or malformed counters, and Resume
   invokes that verification **independently of `_collect_reusable_accepted()`'s early exits** (so
   interrupted searches prior to handoff acceptance are never lost on resume). Shared atomic
   `RunWebBudget` enforces run-wide `40` pages / `40 MB` per distinct `(module, fetch_key(url))`
   across concurrent threads and resume (body files deduplicated on disk by SHA-256), with
   nonce-suffixed temp files and one shared thread-safe `_SecPacer`.
   - *Standing grant (`2026-11-29-cpdr-host-web-search-and-pdf.md` L32–L34, verbatim):*
     "`fetch_page` may fetch public HTTPS URLs discovered in the current run by `web_search`,
     `sec_*`, or `signal_search`, plus hosts on `web_allowlist.json` and declared `--web-host` IR
     hosts."
   - *Proposed amendment by this ruling:* (a) `vendor_email` portal URLs (`stories.display_only_url`,
     `fetch_eligible = 0`) are never returned as discovered URLs by `signal_search` and are always
     refused by `fetch_page`; and (b) `CP-NEWS` is excluded from `signal_search`, so `CP-NEWS`'s
     `fetch_page` origins are public HTTPS URLs discovered by `web_search` or `sec_*`, plus hosts on
     `web_allowlist.json` and declared `--web-host` IR hosts.
4. `CP-NEWS` outbound Brave/Tavily search queries are 100% host-constructed from
   `(declared_issuer_name, approved_public_aliases, closed_credit_pillar_keywords, date_window)` —
   private run-local `.eml` prose can never enter constructed search queries. For BOTH `CP-DR` and
   `CP-NEWS`, every model-invoked outbound tool (`web_search`, `sec_company_search`,
   `sec_efts_search`, `sec_filing_list`, `sec_concept_facts`, `fetch_page`) passes `#430`
   `check_outgoing_query` (covering run-local `.eml` filenames, stems, figures, private markers, AND
   figures from any `vendor_email` or `run_local_email` text admitted via `signal_search` or
   `news_pack_view.json`) PLUS Layer-5 `intel/leak_guard.py` screening over unified
   `_protected_prose_texts` (BOTH admitted `vendor_email` prose AND private `run_local_email` prose,
   plus `BL#######` and vendor portal hosts) + `webfetch.check_url` + `display_only_url` rejection,
   preventing admitted vendor or private run-local prose from leaving through any outbound tool
   while preserving valid public queries.
5. `CP-NEWS` handoffs pass the real `cpos_launch.checker()`, `prose_checks` (H1, `Lead:`,
   `figure_issues`, `gap_severity_issues`), `web_source_issues`, and `weblookup.web_handoff_issues`:
   `## Sources` is a Markdown table listing `news_pack_view.json` with its exact SHA-256 (zero
   `display_only_url`s in model-authored `## Sources`!) and retained `web-<12 hex>` rows with
   `Source type` cells; `## Findings` opens with exact 4 H3s (`### Bottom line`, `### Key findings`,
   `### Contrary evidence and what would change the view`, `### Limitations`), followed by
   `### Credit event timeline`, `### Events: Issuer news catalysts` (exact `EVENT_HEADERS` +
   `EVENT_STATUS` + distinct physical row line numbers for `Calendar.tsx:identifiesEachRow()`), and
   `### Source coverage and gaps`. `CP-2`, `CP-2H`, `CP-3C`, `CP-5`, `CP-6`, and `CP-8` consume
   `CP-NEWS` optionally without mutating prior runs. Checker refusals emit closed-list reader-safe
   reasons (`R15`).

## 3. Report `News` tab, dynamic window label, `Overview` strip & Trace vendor hyperlinks

1. The Issuer Report adds a top-level `News` tab (`Overview | Changes | News | Modules | Forecast |
   Evidence | Deliverables | Calendar`), carrying the **actual approved lookback label** (e.g.,
   `Trailing 1Y`, `Trailing 3M`, `Trailing 2Y`, `Since prior run`), a compact frozen 3-item
   `Overview` highlight strip (strictly `<= as_of`, distinct from any live Signal strip), and
   `Events: Issuer news catalysts` on `Calendar`. Runs omitting `CP-NEWS` (e.g., `Custom` without
   `CP-NEWS`) show a designed gap state on `News`.
2. Zero module codes (`CP-NEWS`), register/row IDs, closing Bloomberg codes (`D216`), raw URLs, or
   email headers appear on `News`, `Overview`, `Calendar`, or Purpose Reports.
3. **Trace-drawer & Evidence vendor-hyperlink exception (8th `AGENTS.md` delivery exception, following Coverage PR 0A `#433` on `main`, amending `2026-11-11-reader-and-issuer-report.md` for `CP-NEWS` provenance only):** Inside the Trace drawer and `Evidence`, Delivery resolves
   opaque `news_pack:<id>` citations against `<run>/inputs/news_pack_sealed.json` to render the
   verified `display_only_url` (`https://`-only, approved portal host, tracking params stripped,
   `fetch_eligible=0`, badged `Vendor login`) as a clickable external link so colleagues open
   articles under their own vendor seat. Resolved `display_only_url` metadata stays strictly outside
   `run_comparison()`'s model-readable comparison sources (`cpos.py:1864`) and outside all Markdown
   handoffs and pages `CP-8` can request.

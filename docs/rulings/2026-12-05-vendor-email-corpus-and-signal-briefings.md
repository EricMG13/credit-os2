# Ruling: Vendor-email corpus, EU/US regulator expansion, multi-horizon market backdrop, and Signal Briefings

by: user
date: 2026-12-05

This is a decision record. It carries no `lifts:` or `configs:` line and authorizes no paid model
call. Live Signal AI remains governed strictly by `signal/ai_gate.py` and the newest signed
`docs/rulings/YYYY-MM-DD-signal-ai-pass.md` file (with `CREDIT_OS_SIGNAL_AI=1` required for the
hosted application loop and page display, while the owner's `signal ai pass` CLI remains governed
directly by `signal/ai_gate.py` without that switch, per `2026-11-25-signal-ai-pass.md`).

## 1. Vendor-email local ingestion, provenance binding & entitlement controls (amending `2026-11-28-offline-local-work-pc-signal.md`)

1. Signal adds a local-only source kind `vendor_email` created exclusively by an Admin (`role ==
   "owner"`) via `signal sources add-vendor-email --domain <domain> --name <label>` (setting unique
   canonical `url = vendor-email://<domain>`, `state = 'approved'`, `shared_excerpt_permitted = 0`,
   `ai_permitted = 0`, using `fresh_id`/`retire_id` per `D-SIG-064`). `vendor_email` sources are
   refused on legacy RSS/Atom `/import` (`_validate_import_source`), excluded from scheduled network
   polling (`_plans`), excluded from `format=1` snapshots (`format=2` only), and excluded from
   favicon/logo fetches.
2. Shared desk `vendor_email` ingest enforces explicit per-transport Admin authority: HTTP
   `POST /api/sources/{ID}/import-email` verifies `req.person.role == "owner"` (Admin) BEFORE
   reading body bytes (deferred raw body in `signal_host.py`, 404 in `read_only`/`synthetic`);
   CLI (`signal import-email`) and `--email-drop-dir` operate under the local Admin OS-user
   boundary (`0700` `--root` and `<drop_dir>/incoming/<domain>/` subdirectories owned by the
   service OS user; startup refuses group/world-writable drop directories on POSIX and requires
   current-user-only ACL on Windows). Inside the SQLite write transaction, ingest verifies
   `kind == 'vendor_email'`, `state == 'approved'`, AND that the parsed email's verified
   `From:`/`Sender:`/`Return-Path:` domain matches the destination source's bound
   `vendor-email://<domain>`.
3. Shared desk ingest accepts attested `import_envelope/1` JSON wrappers carrying `mailbox_folder`
   (in the approved whitelist excluding `SyndTrak`) and `raw_eml_b64` (exact RFC 5322 bytes parsed
   uniformly across CLI, HTTP, and drop-dir). Size limits are strictly bounded: encoded HTTP/file
   envelope `<= 2,097,152` bytes (2 MiB) and decoded RFC 5322 `.eml` `<= 1,500,000` bytes
   (`2,000,000` base64 chars, leaving `97,152` bytes for JSON metadata). Binary Outlook `.msg`
   files (`D0 CF 11 E0` or `.msg`) are refused cleanly; unattested bare `.eml` files are refused
   from shared Signal and permitted only as private run-local attachments in Run Start's News Pack.
4. Only the 11 Admin-approved sending domains across the 10 vendor families from the 2026-12-05
   Work PC inventory may be bound (`creditsightsmail.com`, `spglobal.com`, `moodys.com`,
   `fitchsolutions.com`, `fitchratings.com`, `bloomberg.net`, `rbccm.com`, `morganstanley.com`,
   `ubs.com`, `bnpparibas.com`, `mail.marquee.gs.com`).
5. `--email-drop-dir` acquires an exclusive non-blocking OS lock (`<drop_dir>/.watcher.lock`:
   `flock(LOCK_EX | LOCK_NB)` on POSIX; `CreateFileW(dwShareMode=0)` on Windows) BEFORE startup
   cleanup or polling so a second watcher never interferes with an active claim. On locked startup,
   any orphaned `.claim` file in `.claiming/` from a prior crash is immediately unlinked and logged
   as `RECOVERED_INTERRUPTED_CLAIM`. For each incoming file in `<drop_dir>/incoming/<domain>/`, the
   watcher takes exclusive ownership BEFORE inspection into private `0700` `.claiming/<uuid>.claim`
   (`dir_fd` + `O_NOFOLLOW` + `os.rename` on POSIX; single exclusive handle with
   `FILE_FLAG_OPEN_REPARSE_POINT`, `dwShareMode=0`, handle-based
   `SetFileInformationByHandle(FileRenameInfo)` and `FileDispositionInfo` on Windows) and unlinks
   rejected/quarantined claimed files immediately (zero `quarantined/` disk copy). Hard
   zero-persistence quarantine writes 0 content rows (`stories`/`story_duplicates`/`stories_fts`)
   and 0 raw text in logs/UI/Coverage projection. Rejections inside a known bound
   `incoming/<domain>/` directory (including `REJECT_MALFORMED_ENVELOPE`, `REJECT_BINARY_MSG`,
   `REJECT_OVERSIZE_*`, `QUARANTINE_*`) are attributed to that domain's `source_id` in BOTH
   `source_checks` AND `email_ingest_audit`; rejections outside a known bound domain directory
   (unknown domain dir, top-level stray file, symlink, startup orphan) are recorded with
   `source_id = NULL` in `email_ingest_audit`:
   - Private-side markers (`\bDebtdomain\b`, `\bdesk is private\b`, case-sensitive `\bLOR\b`,
     `\bMNPI\b`, `\bPrivate investor\b`);
   - `SyndTrak` folder, `From:`/`Sender:`/`Return-Path:` mismatch against the destination source's
     bound domain, nested `message/rfc822`, or `FW:`/`Fwd:`/inline forward referencing a
     non-allowlisted domain (intra-MS `@morganstanley.com`-only chains permitted for MS Special Sits).
6. Sanitization strips `To`/`Cc`/`Bcc`/`Reply-To`, S&P watchlist echoes, Bloomberg `Alert:` echoes,
   `[EXTERNAL CONTENT]` banners, salesperson PII, desk rosters, and MAR/legal footers. Attachments
   (`.blp`, PDFs, `.xlsx`) are omitted in v1 and logged as integer counts only.
7. **Per-source entitlement & data-use controls (default OFF for `vendor_email`, enforced at ingest,
   search matching, entitlement-isolated batches, final-payload serialization, stored reads, and
   atomic dispatch linearization so revocation `1 -> 0` takes effect immediately):**
   - `shared_excerpt_permitted` (default `0`): when `0`, Signal feed/snapshot APIs, UI, Coverage
     projection, News Pack, AND ALL authorized LLM consumers emit empty summary prose (`summary = ""`,
     headline + metadata + portal link only — zero excerpt prose anywhere!) AND suppress any
     excerpt-derived `story_ai.why` line (`why = None`, tracked via `story_ai.used_vendor_excerpt`).
     Flipping `shared_excerpt_permitted: 1 -> 0` atomically (inside `_write_transaction(db)`) scrubs
     `stories.summary = ''` for that source (firing `stories_au` to remove withdrawn tokens from
     `stories_fts`), invalidates excerpt-derived `story_ai` AND `issuer_story_ai` rows, increments
     monotonic `sources.excerpt_epoch` (preventing `1 -> 0 -> 1` resurrection of revoked historical
     artifacts!), and bumps `meta.policy_epoch`;
     defense-in-depth title-only FTS/LIKE matching prevents withdrawn summaries (or SEC `filing`
     summaries) from matching search queries across `feedview.py`, `cpos.py`, `briefings.py`, and
     `news_pack.py`. When `1`, sanitized summary up to **300 characters** (`feeds.SUMMARY_LIMIT`).
   - `ai_permitted` (default `0`): when `0`, `vendor_email` stories are strictly excluded from ALL
     LLM destinations (`ai_pass`, `ai_digest`, `ai_briefing`, `CP-DR` archive, and `CP-NEWS` model
     view); when `1`, title + metadata enter authorized LLM calls, and <= 300-char summary prose
     (and excerpt-derived `story_ai.why`) enters ONLY when `shared_excerpt_permitted == 1` as well.
     Flipping `ai_permitted: 1 -> 0` while `shared_excerpt_permitted == 1` **preserves stored
     `stories.summary` and `stories_fts` (keeping authorized Feed display intact)** while atomically
     deleting/invalidating BOTH vendor `story_ai` AND derived `issuer_story_ai` verdicts (preventing
     stale checked/doubted issuer matches and allowing clean reprocessing if permission returns!),
     incrementing monotonic `sources.ai_epoch`, and advancing `meta.policy_epoch` + `meta.signal_generation`
     (so warmed Coverage caches fail closed on stale vendor `why` lines).
   - **Entitlement-isolated `ai_pass` batches:** `ai_pass.batches()` partitions strictly by
     `(attempts, entitlement_bucket)` — public stories (`("public",)`) NEVER share a prompt with any
     `vendor_email` story, and each vendor batch covers ONE exact `(source_id, shared_excerpt_permitted)`
     so vendor prose can never contaminate a public story's `story_ai.why`.
   - **Atomic dispatch linearization (`T_auth`), post-call persistence gate & stored-output withdrawal:**
     `ai_pass`, `ai_digest`, and `ai_briefing` enforce their purpose-specific live `sources`
     predicate (preserving approved SEC `filing` metadata with `summary == ""` in
     `purpose = "briefing"`!) pre-prompt AND **atomically inside `ai_ledger.reserve()`'s single
     `BEGIN IMMEDIATE` transaction (`T_auth`)** serialized with `store._write_transaction()`
     revocations via SQLite's write lock: revocations committed before `T_auth` raise
     `ai_ledger.SourceRevoked` (0 `ai_usage` row/hold, 0 provider calls, `ai_switched_off = 0`, 0
     daily quota charged); if revocation commits strictly after `T_auth` while a single authorized
     call is in flight, that single call settles honestly, 0 follow-up calls are dispatched, and the
     post-call `BEGIN IMMEDIATE` persistence transaction re-checks live `sources` and discards/withholds
     revoked outputs so 0 revoked bytes reach any reader. Every stored digest issue
     (`digest_issue_vendor_refs`, withholding saved `lead`/`body` on both feed cards and digest
     detail) and stored `briefing_runs.result_json` (`briefing_run_vendor_refs`) binds its admitted
     `vendor_email` source provenance (without cascading deletes from `sources`) and withholds
     generated prose on read whenever any bound vendor source is revoked, paused, deleted, replaced,
     or loses `shared_excerpt_permitted` when `used_excerpt == 1` (while non-vendor stored issues
     and briefings remain intact).
   - Full vendor articles and raw bank axe tables are NEVER stored, redistributed, or sent to any LLM.
8. Multi-story vendor digests split into atomic stories with deterministic content-sensitive
   `item_key`s (`urn:credit-os:email:<sha16>:<idx>`, decoupled from optional `display_only_url`).
   Portal URLs are SafeLinks-unwrapped locally, stripped of tracking/personalized query params,
   restricted strictly to **`https://`** on the Admin-approved vendor portal-host allowlist, and
   stored in `stories.display_only_url` (`fetch_eligible = 0`, `stories.link = ''`; clickable under
   colleague's own seat, NEVER fetched by server or admitted to `weblookup.py` discovery or prompts).
9. **Signal → Coverage projection, cache & Signal-owned freshness boundary (amending `2026-12-05-coverage-workbench-and-rv-book.md` §4 item 4):**
   `signal/store.py` increments durable monotonic `meta.signal_generation` and `meta.policy_epoch`
   atomically on desk-wide writes (**`policy_epoch` advances on ANY downward entitlement or
   visibility change: `shared_excerpt_permitted: 1 -> 0`, `ai_permitted: 1 -> 0`, source pause,
   or source delete!**); `react_frontend/signal_host.py` remains the sole serialized
   Coverage Signal projection publisher (zero reverse `.importlinter` imports). Coverage
   (`react_frontend/coverage*.py` and `coverage_engine/`) STILL performs **zero SQLite opens,
   writes, or WAL sidecar creations** on `signal.db`. Instead, **ONLY when** a published read-only
   Coverage Signal projection, warmed `SnapshotRevision` ring entry, endpoint-response cache entry,
   or timeout-fallback payload contains one or more `vendor_email` items (`hasVendorEmail == true`),
   Coverage delegates a bounded freshness check (`SignalHost.verify_projection_freshness(store_id,
   policy_epoch)`) to **Signal's own host boundary (`react_frontend/signal_host.py`)** inside
   Coverage's existing `200 ms` internal / `<= 250 ms` monotonic caller deadline (never bypassing
   freshness verification on a cache hit or timeout fallback!). Inside `signal_host.py` (never
   creating a DB file when absent), a bounded `< 1 ms` read-only (`?mode=ro`, `PRAGMA query_only =
   ON`) query checks `meta(store_id, signal_generation, policy_epoch)`: if `SignalHost` is absent,
   `signal.db` is missing/unreadable, the check times out (`> 200 ms`), or `(store_id, policy_epoch)`
   mismatches and one bounded republish does not reconcile within budget, Coverage **fails closed
   by stripping all `vendor_email` rows** (zero revoked headlines and zero revoked summaries,
   evicting/redacting vendor-stale cached entries) with `signalState: "stale"`. Publishing
   `vendor_email` rows into Coverage remains disabled by default until Coverage PR 2C lands and
   integrated `EX-1` verifies Coverage 2C's real ring, endpoint cache, and timeout fallback. When
   `hasVendorEmail == false` (including fresh/disconnected Work PCs), zero SQLite opens occur in
   either Coverage or `SignalHost`.

## 2. Multi-horizon market backdrop & EU/US regulator feeds

1. `signal/market.py` widens `LOOKBACK` from 45 days to 400 days (amending `2026-12-02` for ECB and
   BoE series) and computes exact `Decimal` deltas on Signal's single existing Market Backdrop post
   for `Previous`, `1W`, `1M`, `3M`, `6M`, `YTD` (against latest observation `<= Dec 31` of prior
   year), and `1Y` (using `subtract_calendar_months()` clamping and latest-on-or-before baseline
   lookup), preserving backward compatibility with historical 3-column `market_posts` rows. `T10Y2Y`
   is added to `DEFAULTS` with explicit attribution `"Federal Reserve Bank of St. Louis, via FRED"`.
   `ICE_NOTICE`, `ECB_BACKDROP_NOTICE`, and `BOE_SONIA_NOTICE` stay verbatim.
2. **Owner opt-in clause (6th ICE BofA series — `BAMLC0A0CM`, US Corporate IG OAS):**
   - [ ] Keep OFF in `DEFAULTS` (default — preserves exact 5-series scope of `2026-12-02-ice-bofa-series-kept.md`).
   - [ ] Approve adding `BAMLC0A0CM` after verifying firm/ICE license terms (same single-surface
         Market Backdrop restriction and non-LLM isolation).
3. **Hard ICE/FRED isolation (unchanged from `2026-12-02-ice-bofa-series-kept.md`):** The 5 ICE
   BofA series appear **ONLY** on Signal's single existing Market Backdrop post (NOT re-displayed on
   `Briefings`), are NEVER sent to any LLM (locked by SQL CHECK `kind != 'market' OR ai_permitted = 0`),
   and are excluded by SQL predicate from `CP-DR`/`CP-NEWS` archive searches (`cpos.py`).
4. `signal/feeds.py` adds DTD-safe RSS 1.0 (`rdf:RDF` + `<dc:date>`) parsing (unlocking BIS) and
   safe date-fallback parsing (unlocking ESMA and Bundesnetzagentur). Newly added EU/US
   competition, financial, and sector regulator candidates in `docs/signal/sources.json` remain
   `candidate_unverified` until live-probed via `sources check` and individually approved by owner.

## 3. Signal Briefings (`Pulse` Discovery & `Focused Research`), Authorization & Opt-In Web Search

1. Signal adds backward-compatible server-side `?view=latest&window=&from=&to=&market=` filtering
   on `GET /api/feed` (preserving the required `view` parameter and `{cards, next_before, newest}`
   response keys with additive `{total_matching, truncated, lanes_status}`) and a `Briefings`
   workspace (`Pulse` Discovery + `Focused Research`) over `1W–1Y` / custom windows. Existing
   scheduled `Digests` remain unchanged.
2. Briefings enforce full Principal × Action × Object authorization over the shared Watchlists
   store and `Role × Action` `ScopeProvider` authorizer (Coverage Wave 2D prerequisite;
   `docs/superpowers/specs/2026-12-05-coverage-workbench.md` §4.2 & §8 PR 2D) plus
   `reference_portfolios.Store`: private briefings and private Watchlist/Fund scopes are accessible
   only to their owner (even Admin receives `404`, zero titles/counts leaked); `GET /api/briefings`,
   `GET /api/briefings/{ID}`, `POST /api/briefings/{ID}/share`, and `POST /api/briefings/{ID}/run`
   all enforce `ScopeProvider.can_read`; sharing a private-scoped briefing is refused (`400`);
   background runs re-authorize **`triggered_by`** (the calling principal) against the live shared
   authorizer before reading stories or reserving spend (revocation between queue and execution
   cancels cleanly with `cancelled_auth_revoked` and zero ledger debit).
3. Opt-in `Include public web search` (default OFF, requires `CREDIT_OS_SEARCH_API_KEY`, <= 8 calls)
   enforces explicit outbound contracts: `Pulse` is 100% host-constructed from closed public
   taxonomy labels + dates; `Focused Research` accepts structured public query fields screened by
   `intel/leak_guard.py` (blocking private watchlist/fund names, `BL#######`, email addresses,
   private markers, and stored local vendor title/summary matches, with explicit UI warning not to
   type uncatalogued private deal code names). All displayed links/citations resolve solely from the
   frozen admitted source set via Pydantic output validation (model never supplies raw URLs).

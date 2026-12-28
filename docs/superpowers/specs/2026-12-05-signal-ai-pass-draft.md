# Standing ruling amendment: Signal AI pass adds Multi-Horizon Briefings on copilot-luna-xhigh

lifts: live-provider-pause
by: user
date: YYYY-MM-DD
configs: copilot-luna-xhigh
cap_usd: 25
purposes: stories, digest, briefing

This draft becomes operative only through a dated, owner-approved ruling in `docs/rulings/`.

Amends `docs/rulings/2026-11-25-signal-ai-pass.md` (and its 2026-11-25 and 2026-11-27 amendments).

Scope: adds Signal `Briefings` (`purpose = "briefing"` — `Pulse` Discovery and `Focused Research`)
alongside `"stories"` and `"digest"` inside `react_frontend`'s hosted Signal loop and the owner's
`signal ai pass` command. No model call is made on a page view or in a request handler.

Standing grants carried forward from `2026-11-25-signal-ai-pass.md` (and its 2026-11-25 and
2026-11-27 amendments):
- For `"stories"` and `"digest"`: each call sends stories' stored titles and feed summaries (at
  most 300 characters) and, for a digest, the AI lines, sources, dates and links of the stories in
  scope and the digest's own brief; no article text, no run file, no issuer-library content.
- Hosted loop vs owner CLI precondition (`2026-11-25` amendment L75–L78, unchanged): the hosted
  application's background loop (`python -m react_frontend`) requires `CREDIT_OS_SIGNAL_AI=1` in
  its launching environment; the owner's `signal ai pass` command runs without that hosted-loop
  switch, governed by the standing ruling, monthly cap, and credentials.

New purpose grant (`purpose = "briefing"`):
- Sends only bounded story titles and summaries (at most 300 characters, strictly for approved
  sources with `ai_permitted = 1` — and for `vendor_email` sources with `shared_excerpt_permitted =
  1` as well, otherwise emitting empty summary prose `""` — plus SEC filing title/date/form
  metadata only without summary prose), source labels, dates, opaque story IDs, and the
  canonicalized public scope label — never raw vendor articles, attachments, `display_only_url`
  values, private watchlist/fund names, ICE BofA/FRED `market.py` rows, run files, or issuer-library
  content.

Additional source-entitlement restrictions applying across all purposes (`stories`, `digest`,
`briefing`):
- `vendor_email` sources default to `shared_excerpt_permitted = 0` and `ai_permitted = 0`: they
  enter no model call until the owner enables `ai_permitted = 1`; `ai_pass` isolates batches by
  entitlement bucket so vendor inputs never mix with public stories in one prompt; whenever
  `shared_excerpt_permitted = 0`, ALL final outbound payloads emit empty summary prose `""`,
  withdrawn summaries are scrubbed from `stories`/`stories_fts` and excluded from FTS/LIKE search
  matching, and excerpt-derived `story_ai.why` lines are suppressed (`why = None`, while non-vendor
  public-batch stories retain their `why` lines per `2026-11-25-signal-ai-pass.md`); already-stored
  digest issues (`digest_issue_vendor_refs`, covering feed cards and digest detail) and
  `briefing_runs.result_json` (`briefing_run_vendor_refs`) withhold affected generated prose on read
  after revocation; purpose-specific live `sources` entitlements (preserving approved SEC `filing`
  metadata with `summary == ""` in `purpose = "briefing"`) are verified atomically inside
  `ai_ledger.reserve()`'s `BEGIN IMMEDIATE` transaction (`T_auth`, raising `SourceRevoked` with 0
  hold and 0 model calls for pre-`T_auth` revocations, while post-`T_auth` in-flight revocations are
  enforced at the post-call `BEGIN IMMEDIATE` persistence gate so 0 revoked bytes become visible);
  `display_only_url` values are never sent in any prompt (`link = ""` for `vendor_email`);
  `market` rows remain permanently excluded (`ai_permitted = 0`).

Configuration and cap: `copilot-luna-xhigh` only, sharing the unchanged **USD 25 / UTC calendar
month** cap per Signal store. Removing only this newer amendment leaves the legacy
`2026-11-25-signal-ai-pass.md` active for `stories` and `digest` (while turning `briefing` off);
withdrawing all Signal AI rulings disables all three purposes.

Briefing quotas (checked atomically in `ai_usage` via one-time conditional `BriefingClaim` binding
in `ai_ledger.reserve()` enforcing the usage-ledger `owner == triggered_by` and `ai_usage_id IS NULL`, routed through
`ai_call.call()`):
- `ai_briefings_per_name`: default 5 paid calls per UTC day per account (owner-configurable 0..1,000);
- `ai_briefings_per_day`: default 50 paid calls per UTC day service-wide (owner-configurable 0..1,000);
- per pass: at most 10 briefing calls per loop tick.

All reservation, settlement, unknown-cost switch-off, claim-loss, and crash-recovery rules of
`2026-11-25-signal-ai-pass.md` apply identically to `purpose = "briefing"`. Legacy rulings lacking
the `purposes:` header authorize `stories` and `digest` only and never `briefing`.

# Standing ruling: Signal AI pass adds briefings

lifts: live-provider-pause
by: user
date: 2026-12-25
configs: copilot-luna-xhigh
cap_usd: 25
purposes: stories, digest, briefing

**D1654 question**

> Signal briefings and AI issuer matching are built but switched off: your Signal AI ruling of 25 November covers only story labels and digests. Allow them in the next release, under the same USD 25 monthly cap?

**Recommendation shown**

> Allow briefings only; add issuer matching later

**Owner's answer**

> D1653 and D1654 - your recommendation

The answer accepts that recommendation. This is now the ruling the app reads. The
[25 November ruling](2026-11-25-signal-ai-pass.md) still governs stories and digests on the same
terms. Removing this file puts that ruling back in force. It allows stories and digests and
turns briefings off. AI issuer matching still needs its own ruling with the approved public
issuer names and matching phrases.

## What a briefing sends

- Up to 40 stories. Each has an ID, source kind, title, date, source name, category, summary of
  up to 300 characters, a link and Signal's own AI line where there is one.
- The mode, scope label, markets and date window. The label names the market or the public issuer
  (whose name can be redacted). Watchlist, portfolio and fund scopes show only “Selected public issuers”
  and a count. A focused briefing includes the typed topic if it passes the outbound check.
- If public web search was chosen, each admitted web result has an ID, title, date if known,
  host name and snippet of up to 300 characters. The model sees these marked as web search results.

Filings go without a summary, link or AI line. Vendor email always goes without a link. Its
summary and AI line are sent only if that source permits excerpts. Market data is excluded.
Sources without AI permission are excluded, except for approved filings.

## When briefings run and what they can spend

Briefings run only in the application's background loop. Its launching environment needs
`CREDIT_OS_SIGNAL_AI=1`. The owner's `signal ai pass` command does not run briefings. Page views
and requests make no model calls. A request to run a briefing only puts it in the queue.
Queued requests do not expire. One made before this ruling applied runs once briefings are switched
on, oldest first, with its web search if one was chosen.
Briefings use GPT-6 Luna through the GitHub Copilot CLI, as stories and digests do.

The cap stays at USD 25 per UTC calendar month per Signal store for stories, digests and
briefings together. The owner still sets the cap in force from the command line, up to USD 25.
The app reserves the same worst case as in the 25 November ruling, USD 0.3585, before each call.
Each UTC day, one account can make up to 5 paid briefing calls and the service can make up to 50.
No command or page changes either daily limit in this release. The loop makes at most 10
briefing calls in one pass.

## Optional web search

Public web search is opt-in for each briefing and uses the Tavily key. The limit is 8 searches per run.
There is no daily search limit, and the paid briefing quotas do not cap searches: a full quota holds
runs back, but a run with nothing to summarise uses none of it. One account can have 50 runs
waiting and queue more as they finish. Each sends up to 1 search (focused) or 8 (Pulse). Tavily
charges are separate from the USD 25. Pulse searches use fixed market labels and dates.
Focused search sends Tavily the public issuer's name, using its Signal name if known. For a
watchlist, portfolio or fund, the app takes up to three distinct Signal issuer names. It uses
the first matches by name or alias in scope order. If none match, it skips search for that scope.
The query adds up to two markets, the typed topic (up to 120 characters) and the date range.
Issuer names from a private watchlist or fund can reach Tavily. The query omits the watchlist or fund name.
The app sends a focused query only if it passes the private-name and vendor-text check.
If a focused search is stopped by that check, finds nothing or fails, the briefing shows the
same words, “no usable result”. Only the server log says which it was. See the
[5 December ruling on Briefings and opt-in web search](2026-12-05-vendor-email-corpus-and-signal-briefings.md#3-signal-briefings-pulse-discovery--focused-research-authorization--opt-in-web-search)
and the [Tavily ruling](2026-12-21-tavily-only-web-search.md).

Briefings have not been tested with a live model.

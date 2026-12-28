# Tavily-only host web search

Owner decisions D-08 and D-09, approved 2026-12-21.

CP-DR, CP-NEWS and Signal AI Briefings use Tavily for host web search. The host
sends HTTPS POST requests to `api.tavily.com/search` with public-IP validation,
DNS pinning and zero redirects. The prior provider selection is superseded.
Copilot remains the sole live CP-OS model runtime. Approved SEC and public page
lookups and read-only Signal archive access retain their existing rules.

Set `TAVILY_API_KEY` in the launching environment. `CREDIT_OS_SEARCH_API_KEY`
is the fallback when the preferred key is absent or unusable. Credentials are
redacted. Leave `CREDIT_OS_SEARCH_PROVIDER` unset or set it to `tavily`.
Other values are refused. `CREDIT_OS_TAVILY_SEARCH_DEPTH` defaults to `basic`
and accepts `advanced` as an opt-in. Invalid configured depths are refused.

The host sends the reviewed domain exclusions and the research cutoff as an
upper date bound, clamping any narrower requested window against it. CP-NEWS
uses the news topic. Outbound pre-flight checks continue to block protected
source material. Search hits are leads, subject to client-side cutoff checks
and the existing rules for fetching and citing public pages.

This amends the provider and credential sections of the [CP-DR host search
ruling](2026-11-29-cpdr-host-web-search-and-pdf.md), [CP-NEWS
ruling](2026-12-05-cpnews-issuer-news-module.md) and [Signal Briefings
ruling](2026-12-05-vendor-email-corpus-and-signal-briefings.md).

# Public filings fetched at run start are source files

by: user
date: 2026-11-30

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or
`configs:` line. A fetch has no fee and makes no provider call; a real run is still a separate,
explicit paid action. No provider was called in writing it. The wording of every rule is the
drafting session's; the approval is the owner's.

## What the owner chose

Asked in the planning session of 2026-11-30, the owner chose: scope "Phases A and B"; the ruling
"Draft it for approval"; the SEC contact "Use Signal's stored contact"; the default filings
"Also earnings releases (8-K)". Shown the draft of the section "What is decided" and the plan it
belongs to, the owner answered "approved complete plan" (2026-11-30).

## What is decided

1. Before Submit, an Analyst or Admin may add an issuer's SEC filings to a submission. A fetched
   file is stored as an uploaded file is: the same name rules, size limits, reading and digest.
   The summary the analyst approves covers it.
2. The fetch is free and separate from Submit. It starts no run and calls no model.
3. Only SEC hosts are reached (`www.sec.gov`, `data.sec.gov`). The browser sends a registrant
   number and filing numbers, never an address.
4. The contact the SEC requires is the one the owner set for Signal (`signal filings contact`).
   With none set, nothing is fetched. Fetches take Signal's one-per-second slot. The feature is
   therefore available only where Signal is hosted (live mode).
5. A filing filed after the run's as-of date is not offered.
6. Offered by default: the latest annual report, each quarterly report filed after it, and each
   8-K earnings release (item 2.02) filed after it. The analyst may untick any and add others.
7. Debt documents (exhibits EX-4 and EX-10) may be fetched the same way. A fetched exhibit is the
   filed copy. Whether it counts as executed is decided as for any upload, and the Legal &
   covenants source gate is unchanged.
8. Each fetched file keeps its origin: provider, address, filing number, form, filing date, fetch
   time and SHA-256. In the issuer report, origin is drawn on Evidence only. The start page's
   review names the files fetched, with form and filing date, beside the files read.
9. Where the fetch is unavailable or fails, the analyst uploads the file. No run depends on it.

## What it does not change

The research module's in-run lookups (`2026-11-13-cpdr-web-lookup.md`) and their contact
(`DEPLOY_WORKFLOW_SEC_USER_AGENT`); the pathway caps; Submit; delivery.

## Scope

Offline only. Proof uses retained SEC responses and a fake connection. The first live fetch is
watched by the owner and recorded in `VERIFICATION.md` with its scope.

## Applied in the build (drafting session, 2026-11-30)

- Rule 8: the draft said origin is drawn "on Evidence and in the trace drawer only". The approved
  plan also puts the fetched files on the start page's review, so the rule names both places;
  the trace drawer draws no origin in this build.
- Retained SEC responses: the build's tests read the filings list and filing indexes of Caesars
  Entertainment (CIK 1590895) that the owner's `EricMG13/SECData` repository retained, not
  TransDigm's, which the plan named: no TransDigm response is retained and none was fetched.

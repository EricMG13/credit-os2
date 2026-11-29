# Ruling: CP-DR host-controlled web search, open public fetch, pre-flight leak blocker and subprocess PDF extraction

by: user
date: 2026-11-29

This is a decision record. It does not lift the paid-run pause and carries no `lifts:` or
`configs:` line. Paid execution remains a separate, explicit action after offline readiness.

This ruling amends the prior OpenAI-only web-search grant and
`docs/rulings/2026-11-13-cpdr-web-lookup.md` (which restricted `CP-DR` to a 29-domain allowlist,
default-off lookup on private cases, detection-only URL flagging, and PDF refusal).

## Owner decisions (2026-11-29)

1. **Host-controlled Python `web_search` on Copilot runs (`WM-2`, `R1`):**
   - `CP-DR` runs host-controlled Python search tools under GitHub Copilot CLI (keeping Copilot as
     the sole LLM runtime with zero new Python dependencies):
     - Pluggable Search API via stdlib HTTPS (`brave` default, `tavily` supported) configured only
       through launching-environment variables `CREDIT_OS_SEARCH_API_KEY` and
       `CREDIT_OS_SEARCH_PROVIDER` (never credential files; `CREDIT_OS_SEARCH_API_KEY` is redacted
       by `deploy_workflow.model.redact.Redactor`). If unset, `web_search` gracefully reports
       `search_api_unconfigured` while SEC EFTS and read-only local Signal archive search remain
       available.
     - SEC EDGAR full-text search (`sec_efts_search` against `efts.sec.gov`, using the existing
       `DEPLOY_WORKFLOW_SEC_USER_AGENT` and SEC pacing).
     - Read-only local `signal.db` story archive search (`signal_search`), injected at the
       orchestration/service layer without violating `.importlinter` boundaries (public story
       metadata ≤ cutoff only; never private threads, comments, or accounts).
   - Host `web_search` is separate from OpenAI's legacy hosted search (`hosted_search=False` in
     `web_handoff_issues`), so every cited URL must still be fetched and retained via `fetch_page`.
2. **Open public HTTPS fetch with URL provenance, denylist, trust tiers and subprocess PDF extraction (`WM-3`, `R1`):**
   - `fetch_page` may fetch public HTTPS URLs discovered in the current run by `web_search`,
     `sec_*`, or `signal_search`, plus hosts on `web_allowlist.json` and declared `--web-host` IR
     hosts.
   - Every fetch and every redirect hop remains subject to `webfetch.py`'s public-IP DNS pinning,
     pinned TLS, HTTPS-only default port, `web_denylist.json` rejection, and per-page/per-run byte
     and page budgets (`5 MB`/page, `40` pages / `40 MB` per run).
   - `web_allowlist.json` is retained and repurposed as a **Tier-1 Primary/Institutional** trust
     tier tag (`tier1_primary` vs `tier2_open`) alongside existing `SOURCE_TYPES`.
   - `application/pdf` responses are extracted strictly in an **isolated, resource-bounded
     subprocess** (POSIX memory/CPU `RLIMIT`s + hard timeout, `≤ 5 MB`, `≤ 150` pages,
     `≤ 2,000,000` chars), never in-process `pypdf`, resolving the OOM risk documented in
     `2026-11-13-cpdr-web-lookup.md`.
3. **Private-issuer full research with hard pre-flight leak prevention (`WM-5`, `R1`):**
   - Private cases (`case_kind == "private"`) receive the same full `CP-DR` research as public
     cases, including searching the issuer's name.
   - A hard **pre-flight leak blocker** (`check_outgoing_query`) screens every outbound
     `web_search`, `sec_efts_search`, `sec_company_search`, and `fetch_page` call *before* any
     network bytes leave the machine, refusing and bouncing back any call carrying uploaded
     filenames/stems, private numeric values from run files (excluding declared issuer-name/host
     tokens, bare years 1900–2100, and trivial counts 0–99), or URL-encoded equivalents. Refusal
     events omit raw blocked query strings.
4. **Structured 2-pass Deep Research loop (`WM-4`):**
   - `CP-DR` writes a locked `research_plan.json` (4–6 credit diligence questions beyond uploaded
     files) inside the executor's attempt directory and runs a persisted host coverage and
     bear-case gate before accepting the handoff.

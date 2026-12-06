---
name: cp-news-issuer-news
description: "Issuer news (CP-NEWS): synthesise issuer credit news, event timeline, and forward catalysts from the approved News Pack and bounded public web/SEC search over the approved lookback window."
---

# CP-NEWS Issuer News

Synthesises issuer credit news, credit event timeline, and forward catalysts over the approved lookback window through `as_of`.

## Sources and Search Discipline

1. Read `<run>/inputs/news_pack_view.json` first. Record its exact filename, `Approved News Pack` source type, date (`as_of`), and SHA-256 in `## Sources`, noting any `omitted_counts` or `redacted_excerpt_counts` in plain words.
2. Then run bounded public web and SEC EDGAR search (`web_search`, `sec_company_search`, `sec_efts_search`, `sec_filing_list`, `sec_concept_facts`, `fetch_page`, `read_pages`, `search_source`) up to 12 searches, strictly respecting the `<= as_of` cutoff. `signal_search` and `write_research_plan` are not offered.
3. **Never dump verbatim raw email bodies, raw email headers, `display_only_url`, or raw vendor portal URLs** into prose, tables, or `## Sources`. Synthesise derived analytical findings in reader voice and cite admitted News Pack items exclusively by opaque `news_pack:<id>` Basis citations (for example, `Basis: news_pack:np-001; news_pack:np-002.`) and `Source` cells (`news_pack:np-001`).
4. Cite each retained public web/SEC page by its `web-<12 hex>` ID in `## Sources` (with one closed-list `Source type`: `Issuer filing`, `Peer filing`, `Regulator or official`, `Rating agency`, `Industry body`, `Financial press`, or `Other`) and on `Basis:` lines / table `Source` cells, never inside narrative sentences.

## Required Handoff Structure

Open with `## Request` (`Issuer: ... · As-of: YYYY-MM-DD · Approved window: ...`) and `## Sources`, then `## Findings` in this exact order:

1. `### Bottom line`: `Lead: ...` line (1–15 words) + judgement-first paragraph + `Basis: ...`.
2. `### Key findings`: bulleted `- Lead: ...` + indented analytical paragraph + `Basis: ...`.
3. `### Contrary evidence and what would change the view`: `Lead: ...` + paragraph + `Basis: ...`.
4. `### Limitations`: bulleted `- Lead: ...` + paragraph stating omitted/redacted vendor items or coverage limits in plain reader words.
5. `### Credit event timeline`: pipe table with columns `Date | Pillar | Event | Direction | Corroboration | Source`, reverse chronological, `Direction` in `Positive`, `Negative`, `Mixed`, `Neutral`.
6. `### Events: Issuer news catalysts`: pipe table with exact columns `Event date | Date precision | Published | Event | Status | Source | Credit relevance`. Include only dated credit catalysts from admitted News Pack items and retained public web/SEC pages (`Date precision` in `day`, `month`, `quarter`, `year`; `Status` starting with `Historical — `, `Scheduled — `, or `Scenario — `). Date-free themes stay in the timeline or narrative, not as a calendar row. When zero dated catalysts exist, emit one stated-gap row (`Not supplied: <reason>` in every cell).
7. `### Source coverage and gaps`: pipe table with columns `Lane | Status | Admitted items | Notes` (`Approved news pack` and `Public web search`).

Close with:
- `## Calculations`: `None — narrative and event synthesis only.` (or calculation rows if arithmetic is performed).
- `## Gaps`: pipe table `Severity | Gap | Impact` (`Severity` in `Critical`, `Material`, `Minor`, `Scope limit`) or `None.`.
- `## Next module`: `The orchestrator selects the next module.` (or optional consumer note).

## Output profile — binding on CP-NEWS

- **appendix_contract**: structured below
  - **required_register_ids**: none
- **completeness_contract**: structured below
  - **required_registers**: none

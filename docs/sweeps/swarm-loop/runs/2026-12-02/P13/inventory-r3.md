# P13 inventory, round 3 (finder q3inv)

Executed offline (scratch scripts, no network, loops <= 1,000) the behaviours inventory-r1 left unexecuted, priority files first.

| Behaviour (no row by name) | Executed | Result |
|---|---|---|
| evidence.read_evidence / read_fetches / read_manifest_sha / research_retrieved / research_hashes / retrieved_text | yes | reader checks strings and shape only; a non-date `published`, non-`ev-N` `item_id`, non-hex `sha256` pass (finding P13-Q16, probe q3inv-evidence-reader-content). Other malformed rows, bad times, origin/path/url mismatch refused. Naive datetimes are read as local time by `astimezone` (code-only, not raised). |
| evidence.write_*/evidence_rows sort | yes | sorted numerically by ev-N; consistent. |
| steps.brief_issues, QUESTION_ID_MAX, tables fact ids at the 138 / 142 id bounds | yes | Fact ids at the bound construct (TDR.1/2/3, calculation ids included); consistent. |
| steps.unread_issues / research_rules / candidate_inputs / brief_view_body / research_view_body | read + partial run | consistent with docstrings. |
| tables.compose cells, totals, downstream wording | read | Info, code-only, not raised: counts carry unit "questions"/"items" even at 1 ("1 questions"); total-row downstream text "receives N of M answered questions" where M is questions received (ambiguous wording). No oracle. |
| dossier._limitations / render_dossier | read | lists limitations of gaps and the answer cell only (docstring L1); a known contrary cell's limitation is kept on the fact but not in the dossier (code-only, matches L1 literally; dropped). Cell rule and fence refusals are pre-checked by owners/cpdr._fence_issues for every model-written text, so no unrepairable DossierInvalid path found. |
| review.family_key, _family_issues, _independence_issues | read | consistent. |
| anchors.check_anchors | read | order and messages consistent with docstring. |
| plan.validate_research_plan, DepthTracker (load/restore/check_handoff, fenced and comment lines, CRLF, restart) | yes | consistent with tests T134-T154. check_handoff coverage is by id mention plus any read id (by design; tests assert it). `_is_bear_query` counts generic words ("risk", "fine", "loss") as bear-case; heuristic, no oracle. `_parse_depth_state` RecursionError escape is P13-Q03's root cause. |
| websearch.configured_provider / usable_search_key / format_search_frame / _parse_hit / WebSearchClient | yes (frame, key, provider); parse read | frame keeps one trailing `<<<END>>>` at 200 hits (9,523 chars <= cap); neutralised query; key redaction present. Nothing new. |
| pdf_extract._sanitise_reason / _parse_success / _extract_pages / _map_result | yes | no `<<<`/`>>>` survive; truncation yields exactly max_chars; flags consistent. pdf_windows.apply_job_limits: Windows-only, not executable here. |

Findings: P13-Q16 only.

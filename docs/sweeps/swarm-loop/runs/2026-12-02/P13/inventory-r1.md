# P13 inventory, round 1 (finder q1inv)

Public functions or classes of src/deploy_workflow/research/ with no row (by name) in features.csv or tests.csv, and the nearest feature. Names found by grep of both CSVs; a name inside a feature's own sentence or a test's scenario counts as mapped.

| Function or class | Nearest feature |
|---|---|
| brief.merge_questions, brief.body_sha256, brief.write_locked_brief (rebuild_brief and load_locked_brief are named) | F05 |
| contracts.receivers_for_focus | F05 / F06 |
| contracts.CutoffViolation, CommitteeReadyRefused, EvidenceFetchRefused, Dossier, EvidenceItem, Anchor models | F03 (error family) / F08 |
| evidence.research_clock, retrieved_text, evidence_rows, evidence_bytes, read_evidence, earlier_retrieved | F11 |
| evidence.fetches_bytes, write_fetches, read_fetches, write_manifest_sha, read_manifest_sha | none (fetch record and manifest-hash files) |
| intake.rejected_bytes, write_rejected | F02 (refused list) |
| peers.amount_from_quote, period_end_date, whole_figure (peer_sheet named only in a test) | F12 |
| peer_basis.period_ends, period_lengths, scales (named inside F13 prose only) | F13 |
| steps.candidate_inputs, brief_view_body, research_view_body | F06 |
| review.family_key | F07 |
| webfetch.locate_published, post_json, tls_context, system_resolver, PinnedHTTPSConnection, pinned_connection | F19 / F20 / F36 |
| weblookup.pages_from, sources_rows, names_web_source, row_cells | F22 / F30 |
| tables.TablesInvalid, dossier.DossierInvalid (DossierMismatch named once) | F09 / F10 |

Behaviours with no oracle (code-only if probed): Last-Modified date taken as the header's local calendar date without UTC conversion (locate_published); check_url has no 2,000-character cap (the ruling's cap is enforced in WebLookup only, weblookup.py:827); port 0 passes check_url.

Probing result: refuse_reserved, receivers_for_focus, period_ends, locate_published, is_public, check_url, bare_host_problem, usable_search_key, host_allowed, host_denied, is_sec_host, currencies, scales, period_lengths all behaved consistently with their docstrings and the rulings. No finding raised.

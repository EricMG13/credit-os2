# Ruling: CP-3 verbatim Basis, CP-3C/CP-2E Source Trace, non-CP-2G S6 gate, and Cycles 4–6 Mac host runs

**Status:** ruled by the owner 2026-12-31 (`D-S5-PLAN` and `"run 3 more cycles with new issuers"`, after Cycle 4 real-PDF baseline across `mcdermott-international-ltd`, `grifols-s-a`, `dye-durham-limited`, `softbank-group-corp`). **By:** owner.

## 1. S5-1 — `CP-3` Coverage data verbatim `Basis` instruction
- In `src/deploy_workflow/owners/cpos_launch_tables.py` (`coverage_instructions` for `CP-3`), replace `"Copy the row's Basis."` with `"Copy each Instrument data row's Basis verbatim into every Coverage row for that instrument (do not shorten or specialize Basis per field)."` (prompt-only alignment; `_security_coverage_issues` exact parity check is unchanged).

## 2. S5-2 — `CP-3C` & `CP-2E` `Source Trace` column-header retention
- In `src/deploy_workflow/owners/cpos_launch_tables.py`, append `" Keep each canonical register's exact `Source Trace` column header from the method (never rename it to `Source`)."` before the trailing `\n\n` in `RATE_GRID_RULE` (sent only to `CP-2E`) and `split_cell_instructions("CP-3C")` (sent only to `CP-3C`).
- `TRANSPORT_RULES`, `READER_METADATA_RULES`, `LITE_INSTRUCTIONS_AT_BASE`, `CP4_DEEP_EXECUTED_SHA256_AT_39F1803`, and register header checks remain unchanged.

## 3. S5-3 — Non-`CP-2G` pathway S6 check (`tools/qa_signature_scan.py`)
- Add `_cp2g_excluded_by_manifest(reader)` reading `workflow.json` (`optional=True`): it returns `True` only when `workflow.json` parses as a `dict` whose `"instructions"` value is a non-empty `dict` that does not contain `"CP-2G"`. Missing, empty, or corrupt `workflow.json` fails closed (`False`), with corrupt JSON logged to `reader.errors`.
- In `scan_run` and `_s6_mismatches(..., cp2g_excluded=...)`, omit the synthetic `"CP-2G"` S6 summary only when `"CP-2G" not in result`, `_cp2g_excluded_by_manifest(reader)` is `True`, and no delivery folder has `CP-2G.md` (`exists()` or `is_symlink()`). Any `CP-2G` pathway or any delivery carrying `CP-2G.md` (including a dangling symlink) continues to run S6 strictly.

## 4. Cycles 4–6 Mac host offline execution exception
- Amends [nothing heavy runs locally](2026-12-15-nothing-heavy-runs-locally.md) for Cycles 4–6 offline real-PDF verification only: `1` launcher + `<= 4` `codex exec` clients + D1119 PDF audit (`--tier ultrafast`, `$0` API spend). Automated tests, CI gates, builds, dev servers, and browser proofs continue to run only in cloud/CI or a Codespace.
